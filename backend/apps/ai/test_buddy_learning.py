"""Buddy learning from how customers respond: feedback, misses, rephrasings that teach it (personally at once, for
everyone only after review), remembered preferences, and the customer's control over what it remembers."""

import pytest
from rest_framework.test import APIClient

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.ai.models import ConversationMessage, MessageFeedback, PhraseLesson, PhraseLessonTeacher
from apps.ai.test_buddy_plans import A, chat, me, plan_card, world  # noqa: F401

pytestmark = pytest.mark.django_db
MISS = "can you please"  # only filler words: Buddy can't tell what is wanted


def new_chat(client):
    cid = client.post(f"{A}/conversations", {"mode": "man"}, format="json").json()["id"]

    def say(text):
        r = client.post(f"{A}/conversations/{cid}/messages", {"content": text}, format="json")
        assert r.status_code == 200, r.content
        return r.json()["message"]
    return say


def test_every_reply_says_whether_buddy_understood(chat):
    chat(MISS)
    chat("What can you do?")
    outcomes = list(ConversationMessage.objects.filter(role="assistant").order_by("created_at").values_list("outcome", flat=True))
    assert outcomes == ["not_understood", "answered"]
    lesson = PhraseLesson.objects.get(key=MISS)
    assert lesson.misses == 1 and lesson.meaning.lower().startswith("what can you do")


def test_a_rephrasing_teaches_buddy_for_that_customer_at_once_and_others_after_review(chat, other_customer, os_seed):
    chat(MISS)
    chat("What can you do?")
    lesson = PhraseLesson.objects.get(key=MISS)
    assert lesson.status == "candidate" and PhraseLessonTeacher.objects.get(lesson=lesson).personal
    # The same customer: Buddy now reads it the way they taught it.
    m = chat(MISS)
    assert "I’m Buddy" in m["content"]
    # Someone else: not yet — one customer can't teach everyone.
    c = APIClient()
    c.force_authenticate(other_customer)
    other = new_chat(c)
    assert "not sure what you mean" in other(MISS)["content"]
    # Review in Business OS: a limited employee can't see or approve it; operations (all CX permissions) can.
    emp = signed_in("divya.patel@click.dev")
    assert emp.get("/api/v1/os/buddy/learning").status_code == 403
    assert emp.post(f"/api/v1/os/buddy/lessons/{lesson.id}", {"decision": "approve"}, format="json").status_code == 403
    ops = signed_in("rahul.verma@click.dev")
    data = ops.get("/api/v1/os/buddy/learning").json()
    row = next(x for x in data["review"] if x["id"] == str(lesson.id))
    assert row["teachers"] == 1 and row["phrase"] == MISS and data["canManage"] is True
    r = ops.post(f"/api/v1/os/buddy/lessons/{lesson.id}", {"decision": "approve"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert "I’m Buddy" in other(MISS)["content"]
    from apps.audit.models import AuditEvent

    assert AuditEvent.objects.filter(action="cx.buddy.lesson.approve").exists()


def test_a_rejected_lesson_stops_applying_even_for_its_teacher(chat, os_seed):
    chat(MISS)
    chat("What can you do?")
    lesson = PhraseLesson.objects.get(key=MISS)
    signed_in("rahul.verma@click.dev").post(f"/api/v1/os/buddy/lessons/{lesson.id}", {"decision": "reject"}, format="json")
    assert "not sure what you mean" in chat(MISS)["content"]


def test_nothing_found_then_a_different_search_is_review_only(chat):
    chat("zzqx widgets")  # understood as a search, Click has nothing → demand signal, not a misunderstanding
    chat("What can you do?")
    lesson = PhraseLesson.objects.get(key="zzqx widgets")
    assert lesson.no_results == 1 and lesson.misses == 0
    assert not PhraseLessonTeacher.objects.get(lesson=lesson).personal
    assert "zzqx" in chat("zzqx widgets")["content"]  # not silently rewritten for the customer


def test_a_learned_phrase_never_runs_an_action_by_itself(chat, monkeypatch):
    from apps.ai import conversation

    seen = []
    monkeypatch.setattr(conversation.actions, "request", lambda *a, **k: seen.append(a) or (_ for _ in ()).throw(AssertionError("ran")))
    chat(MISS)
    chat("What can you do?")
    chat(MISS)
    assert seen == []


def test_thumbs_down_misunderstood_counts_and_lets_the_next_message_teach(auth_api, chat, other_customer):
    m = chat("show me something fun")
    r = auth_api.post(f"{A}/messages/{m['id']}/feedback", {"helpful": False, "reason": "misunderstood", "note": "my card 4111 1111 1111 1111"},
                      format="json")
    assert r.status_code == 200 and r.json() == {"helpful": False, "reason": "misunderstood"}
    fb = MessageFeedback.objects.get()
    assert "4111" not in fb.note  # redacted
    chat("What can you do?")
    lesson = PhraseLesson.objects.get(key="show me something fun")
    assert lesson.misses == 1 and lesson.meaning and PhraseLessonTeacher.objects.get(lesson=lesson).personal
    # Feedback is shown back on the message, can be changed, and only on your own replies.
    msgs = auth_api.get(f"{A}/conversations/{chat.cid}").json()["messages"]
    assert next(x for x in msgs if x["id"] == m["id"])["feedback"] == {"helpful": False, "reason": "misunderstood"}
    assert auth_api.post(f"{A}/messages/{m['id']}/feedback", {"helpful": True}, format="json").json()["helpful"] is True
    c = APIClient()
    c.force_authenticate(other_customer)
    assert c.post(f"{A}/messages/{m['id']}/feedback", {"helpful": False}, format="json").status_code == 404
    user_msg = ConversationMessage.objects.filter(role="user").first()
    assert auth_api.post(f"{A}/messages/{user_msg.id}/feedback", {"helpful": True}, format="json").status_code == 404


def test_buddy_remembers_trip_style_uses_it_and_says_so(world, chat, auth_api):
    p = plan_card(chat("Plan a 3 day trip to Chennai for 2 people from Hyderabad this weekend, economic"))
    assert p
    chat("Use a cab instead of the auto")
    r = auth_api.get(f"{A}/learning").json()
    assert r["preferences"]["trip.style"] == "economy" and r["preferences"]["ride.type"] == "cab"
    # A new trip: Buddy doesn't ask the style again — it uses what they chose and says so.
    m = chat("Plan a trip to Goa for 2 people from Hyderabad next weekend for 3 days")
    p = plan_card(m)
    assert p, m["content"]
    assert "like you chose before" in m["content"] and "Economic" in p["summary"]["style"]
    ride = next(i for i in p["items"] if i["role"] == "ride_arrival")
    if ride["options"]:
        assert ride["options"][ride["chosen"]]["id"] == "cab"
    m = chat("What do you remember about me?")
    assert "Economic" in m["content"] and "cab" in m["content"]
    m = chat("Forget what you learned about me")
    assert "forgotten" in m["content"]
    assert auth_api.get(f"{A}/learning").json()["preferences"] == {}


def test_customer_can_clear_learning_from_settings(auth_api, chat):
    chat(MISS)
    chat("What can you do?")
    assert auth_api.delete(f"{A}/learning").status_code == 204
    assert not PhraseLessonTeacher.objects.exists()
    assert "not sure what you mean" in chat(MISS)["content"]


def test_business_os_ai_reports_on_buddy_within_permissions(chat, os_seed):
    chat(MISS)
    chat("What can you do?")
    r = signed_in("rahul.verma@click.dev").post("/api/v1/os/ai", {"question": "How is Buddy doing?"}, format="json").json()
    assert r["tool"] == "buddy" and "waiting for review" in r["answer"], r
    r = signed_in("divya.patel@click.dev").post("/api/v1/os/ai", {"question": "How is Buddy doing?"}, format="json").json()
    assert r.get("denied") is True


# --- automatic learning -------------------------------------------------------------------------------------------

_n = iter(range(1, 10_000))


def customer_chat():
    from conftest import make_customer

    c = APIClient()
    c.force_authenticate(make_customer(f"learner{next(_n)}@example.com"))
    return new_chat(c)


def test_buddy_learns_by_itself_once_enough_customers_teach_the_same_meaning(db):
    from apps.ai.learning import AUTO_TEACHERS

    for _ in range(AUTO_TEACHERS - 1):
        say = customer_chat()
        say(MISS)
        say("What can you do?")
    lesson = PhraseLesson.objects.get(key=MISS)
    assert lesson.status == "candidate"  # two customers aren't enough
    stranger = customer_chat()
    assert "not sure what you mean" in stranger(MISS)["content"]
    stranger("What can you do?")  # the third, independently, teaches the same meaning
    lesson.refresh_from_db()
    assert lesson.status == "approved" and lesson.auto_approved and "learned from 3 customers" in lesson.reviewed_by
    assert "I’m Buddy" in customer_chat()(MISS)["content"]  # now everyone benefits, with no reviewer involved


def test_different_meanings_do_not_add_up_to_an_automatic_lesson(db):
    for follow_up in ["What can you do?", "Where is my order?", "Movies tonight"]:
        say = customer_chat()
        say(MISS)
        say(follow_up)
    assert PhraseLesson.objects.get(key=MISS).status == "candidate"


def test_a_learned_phrasing_that_keeps_going_wrong_retires_itself(chat, auth_api, os_seed):
    chat(MISS)
    chat("What can you do?")
    lesson = PhraseLesson.objects.get(key=MISS)
    signed_in("rahul.verma@click.dev").post(f"/api/v1/os/buddy/lessons/{lesson.id}", {"decision": "approve"}, format="json")
    for _ in range(2):  # Buddy used the phrasing and the customer said it got them wrong
        m = chat(MISS)
        auth_api.post(f"{A}/messages/{m['id']}/feedback", {"helpful": False, "reason": "misunderstood"}, format="json")
    lesson.refresh_from_db()
    assert lesson.status == "rejected" and lesson.reviewed_by.startswith("Buddy — stopped") and lesson.failed == 2
    assert "not sure what you mean" in chat(MISS)["content"]
    data = signed_in("rahul.verma@click.dev").get("/api/v1/os/buddy/learning").json()
    assert any(x["id"] == str(lesson.id) for x in data["retired"]) and data["learning"]["retired"] == 1


def test_a_reviewers_rejection_is_never_overridden_by_customers(db, os_seed):
    say = customer_chat()
    say(MISS)
    say("What can you do?")
    lesson = PhraseLesson.objects.get(key=MISS)
    signed_in("rahul.verma@click.dev").post(f"/api/v1/os/buddy/lessons/{lesson.id}", {"decision": "reject"}, format="json")
    for _ in range(3):
        s2 = customer_chat()
        s2(MISS)
        s2("What can you do?")
    lesson.refresh_from_db()
    assert lesson.status == "rejected" and not lesson.auto_approved


def test_partner_buddy_misses_reach_business_os_and_a_taught_phrasing_helps_partners(os_seed):
    from apps.partners.models import PartnerStore
    from apps.partners.test_home import make_partner
    from conftest import make_store

    partner, owner = make_partner("restaurant", "learn@buddy.test", available=True)
    PartnerStore.objects.create(partner=partner, store=make_store("Learning Kitchen"))
    r = owner.post("/api/v1/partner/assistant", {"question": "kitchen vibe check"}, format="json").json()
    assert "I can summarise today" in r["answer"]
    lesson = PhraseLesson.objects.get(surface="partner", key="kitchen vibe check")
    assert lesson.misses == 1
    ops = signed_in("rahul.verma@click.dev")
    row = next(x for x in ops.get("/api/v1/os/buddy/learning").json()["missed"] if x["id"] == str(lesson.id))
    assert row["surface"] == "partner"
    ops.post(f"/api/v1/os/buddy/lessons/{lesson.id}", {"decision": "approve", "meaning": "How's today going?"}, format="json")
    r = owner.post("/api/v1/partner/assistant", {"question": "Kitchen vibe check!"}, format="json").json()
    assert "I can summarise today" not in r["answer"] and r["answer"]
    # Partner phrasings never change how customers are read.
    assert "kitchen" in customer_chat()("kitchen vibe check")["content"].lower()


# --- connected across Click ---------------------------------------------------------------------------------------

def _partner_owner(email):
    from apps.partners.models import PartnerStore
    from apps.partners.test_home import make_partner
    from conftest import make_store

    partner, owner = make_partner("restaurant", email, available=True)
    PartnerStore.objects.create(partner=partner, store=make_store(f"Kitchen {email}"))
    return owner


def test_partners_rate_answers_and_their_rephrasing_is_suggested_for_review_only(os_seed):
    from apps.ai.learning import key
    from apps.ai.models import PartnerAnswer

    owner = _partner_owner("rate@buddy.test")
    miss = owner.post("/api/v1/partner/assistant", {"question": "kitchen vibe check"}, format="json").json()
    assert miss["id"] and "outcome" not in miss and "lesson" not in miss
    ok = owner.post("/api/v1/partner/assistant", {"question": "How's today going?"}, format="json").json()
    lesson = PhraseLesson.objects.get(surface="partner", key="kitchen vibe check")
    assert lesson.status == "candidate" and lesson.meaning == "How's today going?" and lesson.rephrased == 1
    # A suggestion only: partners aren't helped until a reviewer approves it.
    assert "I can summarise today" in owner.post("/api/v1/partner/assistant", {"question": "kitchen vibe check"}, format="json").json()["answer"]
    ops = signed_in("rahul.verma@click.dev")
    data = ops.get("/api/v1/os/buddy/learning").json()
    row = next(x for x in data["review"] if x["id"] == str(lesson.id))
    assert row["surface"] == "partner" and row["rephrased"] == 1
    assert data["partner"]["answers"] == 3 and data["partner"]["notUnderstood"] == 2

    # Ratings: only on your own answers; 👎 "didn't understand me" counts as a miss.
    r = owner.post(f"/api/v1/partner/assistant/{ok['id']}/feedback", {"helpful": False, "reason": "misunderstood"}, format="json")
    assert r.status_code == 200 and r.json() == {"helpful": False, "reason": "misunderstood"}
    assert PhraseLesson.objects.get(surface="partner", key=key("How's today going?")).misses == 1
    assert PartnerAnswer.objects.get(pk=ok["id"]).helpful is False
    other = _partner_owner("other@buddy.test")
    assert other.post(f"/api/v1/partner/assistant/{ok['id']}/feedback", {"helpful": True}, format="json").status_code == 404
    assert ops.get("/api/v1/os/buddy/learning").json()["partner"]["down"] == 1


def test_partner_feedback_retires_a_taught_phrasing_that_reads_partners_wrong(os_seed):
    owner = _partner_owner("retire@buddy.test")
    owner.post("/api/v1/partner/assistant", {"question": "kitchen vibe check"}, format="json")
    lesson = PhraseLesson.objects.get(surface="partner", key="kitchen vibe check")
    signed_in("rahul.verma@click.dev").post(f"/api/v1/os/buddy/lessons/{lesson.id}", {"decision": "approve", "meaning": "How's today going?"},
                                            format="json")
    for _ in range(2):
        a = owner.post("/api/v1/partner/assistant", {"question": "kitchen vibe check"}, format="json").json()
        owner.post(f"/api/v1/partner/assistant/{a['id']}/feedback", {"helpful": False, "reason": "misunderstood"}, format="json")
    lesson.refresh_from_db()
    assert lesson.status == "rejected" and lesson.reviewed_by.startswith("Buddy — stopped")


def test_customers_see_when_buddy_used_a_learned_phrasing(chat):
    first = chat(MISS)
    assert first["readAs"] is None
    chat("What can you do?")
    m = chat(MISS)
    assert m["readAs"] and "what can you do" in m["readAs"].lower()


def test_reviewers_are_alerted_and_the_alert_clears_itself(os_seed, chat):
    from apps.workspace import alerts

    fn = alerts.DETECTORS["buddy.learning"].fn
    assert fn(None) == []
    chat(MISS)
    chat("What can you do?")
    found = fn(None)
    assert [f.subject for f in found] == ["review"] and "waiting for review" in found[0].title and found[0].link == "/buddy"
    lesson = PhraseLesson.objects.get(key=MISS)
    signed_in("rahul.verma@click.dev").post(f"/api/v1/os/buddy/lessons/{lesson.id}", {"decision": "approve"}, format="json")
    assert fn(None) == []


def test_business_os_can_ask_what_customers_want_that_click_lacks(os_seed, chat):
    chat("zzqx widgets")
    r = signed_in("rahul.verma@click.dev").post("/api/v1/os/ai", {"question": "What are customers asking for that we don't have?"},
                                                format="json").json()
    assert r["tool"] == "demand" and "zzqx widgets" in r["answer"], r
    r = signed_in("divya.patel@click.dev").post("/api/v1/os/ai", {"question": "What are customers asking for that we don't have?"},
                                                format="json").json()
    assert r.get("denied") is True

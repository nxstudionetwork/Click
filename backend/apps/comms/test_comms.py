"""Communications: only participants read a conversation (removing someone ends access at once, admins see delivery data
not content); edits keep history and a legal hold blocks removal; announcements go draft → approval (not by the author) →
published with per-recipient delivery and acknowledgement, and emergency messages need a recorded reason; broadcasts above
the threshold need approval and are never delivered twice; nothing is sent through an unconfigured channel and "sent" is
never reported as "delivered"; templates only accept safe variables; correspondence is approved before it is sent;
meeting action items become tasks for attendees."""

import pytest
from django.core import mail
from django.test import override_settings

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.comms import core
from apps.comms.models import AnnouncementControl, Broadcast, ChannelProvider, CommTemplate, Conversation, Correspondence, Delivery, Message, MessageReport

C = "/api/v1/os/comms"
pytestmark = pytest.mark.django_db
RHEA, NAVEEN, DIVYA, ROHIT, LAKSHMI, CEO = ("rhea.kapoor@click.dev", "naveen.joshi@click.dev", "divya.patel@click.dev", "rohit.gupta@click.dev",
                                            "lakshmi.rao@click.dev", "ananya.rao@click.dev")


def ok(r, code=200):
    assert r.status_code == code, r.content
    return r.json()


def err(r, code, status=None):
    assert r.status_code == (status or r.status_code) and r.json()["error"]["code"] == code, r.content
    return r.json()


def user(email):
    from apps.users.models import User

    return User.objects.get(email=email)


def grant(org, email, key):
    from apps.access.models import Role, RoleAssignment

    RoleAssignment.objects.get_or_create(user=user(email), role=Role.objects.get(organization=org, key=key), is_active=True)


def test_conversations_access_history_and_moderation(os_seed):
    divya, rohit, lakshmi, naveen = signed_in(DIVYA), signed_in(ROHIT), signed_in(LAKSHMI), signed_in(NAVEEN)
    c = ok(divya.post(f"{C}/conversations", {"kind": "group", "name": "[TEST] Rota", "participants": [str(user(ROHIT).pk)]}, format="json"), 201)
    m = ok(divya.post(f"{C}/conversations/{c['id']}/messages", {"body": "Rota attached tomorrow", "mentions": [str(user(ROHIT).pk), str(user(LAKSHMI).pk)]},
                      format="json"), 201)
    assert m["mentions"] == [str(user(ROHIT).pk)]  # mentioning a non-member tells them nothing
    from apps.workspace.models import WorkNotification

    assert WorkNotification.objects.filter(recipient=user(ROHIT), link_path__contains=c["id"]).exists()
    assert not WorkNotification.objects.filter(recipient=user(LAKSHMI), link_path__contains=c["id"]).exists()
    err(lakshmi.get(f"{C}/conversations/{c['id']}"), "not_found", 404)
    err(lakshmi.post(f"{C}/conversations/{c['id']}/messages", {"body": "hi"}, format="json"), "not_found", 404)
    assert ok(rohit.get(f"{C}/conversations"))["results"][0]["unread"] >= 1
    r = ok(rohit.get(f"{C}/conversations/{c['id']}"))
    assert r["messages"][-1]["body"] == "Rota attached tomorrow"
    # edits keep history; only the author edits
    err(rohit.patch(f"{C}/messages/{m['id']}", {"body": "changed"}, format="json"), "permission_denied", 403)
    ok(divya.patch(f"{C}/messages/{m['id']}", {"body": "Rota attached on Friday"}, format="json"))
    msg = Message.objects.get(pk=m["id"])
    assert msg.edits[0]["body"] == "Rota attached tomorrow" and msg.edited_at
    # a legal hold blocks removing messages
    Conversation.objects.filter(pk=c["id"]).update(legal_hold=True)
    err(divya.delete(f"{C}/messages/{m['id']}"), "legal_hold", 409)
    Conversation.objects.filter(pk=c["id"]).update(legal_hold=False)
    assert divya.delete(f"{C}/messages/{m['id']}").status_code == 204
    assert ok(rohit.get(f"{C}/conversations/{c['id']}"))["messages"][-1]["body"] == "Message removed."
    # suspicious links are flagged and can be reported; moderators hide them, the original stays for audit
    bad = ok(rohit.post(f"{C}/conversations/{c['id']}/messages", {"body": "Claim: http://bit.ly/x"}, format="json"), 201)
    assert "suspicious_link" in bad["flags"]
    rep = ok(divya.post(f"{C}/messages/{bad['id']}/report", {"reason": "phishing"}, format="json"), 201)
    r = MessageReport.objects.get(number=rep["number"])
    ok(naveen.post(f"{C}/r/reports/{r.pk}/to/actioned", {"reason": "Phishing link"}, format="json"))
    assert Message.objects.get(pk=bad["id"]).hidden
    assert ok(rohit.get(f"{C}/conversations/{c['id']}"))["messages"][-1]["body"] == "Hidden by a moderator."  # others see it hidden
    assert ok(divya.get(f"{C}/conversations/{c['id']}"))["messages"][-1]["hidden"]  # the owner moderates, so still sees what was hidden
    # removing someone ends their access immediately
    assert divya.delete(f"{C}/conversations/{c['id']}/participants/{user(ROHIT).pk}").status_code == 204
    err(rohit.get(f"{C}/conversations/{c['id']}"), "not_found", 404)
    # administrators see health, not content; reading someone else's conversation needs content review
    h = ok(naveen.get(f"{C}/health"))
    assert "messages" not in h and "Rota" not in str(h)
    err(naveen.get(f"{C}/conversations/{c['id']}"), "not_found", 404)
    # direct messages are reused, not duplicated
    a = ok(divya.post(f"{C}/conversations", {"kind": "direct", "participants": [str(user(LAKSHMI).pk)]}, format="json"), 201)
    b = ok(lakshmi.post(f"{C}/conversations", {"kind": "direct", "participants": [str(user(DIVYA).pk)]}, format="json"), 201)
    assert a["id"] == b["id"]
    # AI assistance drafts, never sends
    before = Message.objects.filter(conversation_id=a["id"]).count()
    ok(lakshmi.post(f"{C}/conversations/{a['id']}/messages", {"body": "Can you send the report?"}, format="json"), 201)
    d = ok(divya.get(f"{C}/conversations/{a['id']}/draft"))
    assert d["draft"] and Message.objects.filter(conversation_id=a["id"]).count() == before + 1


def test_announcement_approval_emergency_and_delivery(os_seed):
    grant(os_seed, CEO, "comms-manager")
    rhea, ceo, divya = signed_in(RHEA), signed_in(CEO), signed_in(DIVYA)
    a = ok(rhea.post(f"{C}/announcements", {"title": "[TEST] Holiday calendar", "body": "The 2027 holiday calendar is out.", "requires_ack": True,
                                            "audience": {}}, format="json"), 201)
    assert a["status"] == "draft"
    ctrl = AnnouncementControl.objects.get(pk=a["id"])
    assert not ctrl.announcement.is_published
    err(rhea.post(f"{C}/announcements/{a['id']}/publish", {}, format="json"), "invalid_transition", 409)  # not before approval
    ok(rhea.post(f"{C}/announcements/{a['id']}/submit", {}, format="json"))
    ctrl.refresh_from_db()
    rhea.post(f"/api/v1/os/approvals/{ctrl.approval_id}/approve", {"comment": "mine"}, format="json")
    ctrl.refresh_from_db()
    assert ctrl.status == "review"  # the author can't approve their own announcement
    ok(ceo.post(f"/api/v1/os/approvals/{ctrl.approval_id}/approve", {"comment": "ok"}, format="json"))
    ctrl.refresh_from_db()
    assert ctrl.status == "approved"
    out = ok(ceo.post(f"{C}/announcements/{a['id']}/publish", {}, format="json"))
    assert out["status"] == "published" and out["recipients"] > 5 and out["delivered"] >= out["recipients"] - 1
    ds = Delivery.objects.filter(source_type="announcement", source_id=a["id"])
    assert ds.filter(channel="in_app").count() == out["recipients"] and not ds.exclude(channel="in_app").exists()
    inbox = ok(divya.get(f"{C}/home"))["inbox"]
    assert any(i.get("needsAck") and i["title"] == "[TEST] Holiday calendar" for i in inbox)
    # publishing again doesn't deliver twice
    core.enqueue(os_seed, "announcement", ctrl.pk, list(core.audience_users(os_seed, {})), title="x")
    assert Delivery.objects.filter(source_type="announcement", source_id=a["id"]).count() == ds.count()
    # emergency: immediate, mandatory, with a recorded reason — and only for emergency communicators
    err(divya.post(f"{C}/announcements", {"title": "[TEST] Fire", "body": "Evacuate", "level": "emergency"}, format="json"), "permission_denied", 403)
    err(rhea.post(f"{C}/announcements", {"title": "[TEST] Fire drill", "body": "Evacuate now", "level": "emergency", "publish_now": True}, format="json"),
        "validation_error", 400)
    e = ok(rhea.post(f"{C}/announcements", {"title": "[TEST] Flooding", "body": "Hyderabad office closed today", "level": "emergency", "publish_now": True,
                                            "reason": "Flood warning from the city"}, format="json"), 201)
    assert e["status"] == "published" and e["priority"] == "critical"
    assert Delivery.objects.filter(source_type="announcement", source_id=e["id"], mandatory=True, channel="in_app", status="delivered").exists()
    # other channels without a configured provider fail honestly instead of claiming delivery
    failed = Delivery.objects.filter(source_type="announcement", source_id=e["id"]).exclude(channel="in_app")
    assert failed.exists() and set(failed.values_list("failure", flat=True)) == {"provider_not_configured"}


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_broadcasts_templates_and_correspondence(os_seed):
    grant(os_seed, CEO, "comms-manager")
    rhea, ceo, naveen = signed_in(RHEA), signed_in(CEO), signed_in(NAVEEN)
    # templates: only safe variables; a missing value stops sending
    err(rhea.post(f"{C}/r/templates", {"name": "[TEST] Bad", "channel": "in_app", "body": "Your password is {{password}}"}, format="json"),
        "invalid_template", 400)
    t = ok(rhea.post(f"{C}/r/templates", {"name": "[TEST] Shift", "channel": "in_app", "body": "Hi {{employee_name}}, your shift starts at {{location}}."},
                     format="json"), 201)
    tpl = CommTemplate.objects.get(pk=t["id"])
    assert tpl.variables == ["employee_name", "location"]
    err(rhea.post(f"{C}/r/templates/{t['id']}/to/approved", {}, format="json"), "invalid_transition", 409)
    err(rhea.post(f"{C}/templates/{t['id']}/preview", {"values": {"employee_name": "Asha"}}, format="json"), "missing_variable", 400)
    p = ok(rhea.post(f"{C}/templates/{t['id']}/preview", {"values": {"employee_name": "Asha", "location": "Gate 2"}}, format="json"))
    assert p["body"] == "Hi Asha, your shift starts at Gate 2."
    # broadcasts: campaigns don't belong here; big audiences need approval; never delivered twice
    big = ok(rhea.post(f"{C}/r/broadcasts", {"title": "[TEST] Canteen menu", "purpose": "Weekly canteen menu", "comm_type": "internal",
                                             "body": "New menu this week", "audience": {}}, format="json"), 201)
    core.settings_for(os_seed).__class__.objects.filter(organization=os_seed).update(bulk_approval_threshold=3)
    err(rhea.post(f"{C}/r/broadcasts/{big['id']}/to/approved", {}, format="json"), "invalid_transition", 409)
    ok(rhea.post(f"{C}/r/broadcasts/{big['id']}/to/review", {}, format="json"))
    b = Broadcast.objects.get(pk=big["id"])
    ok(ceo.post(f"/api/v1/os/approvals/{b.approval_id}/approve", {"comment": "ok"}, format="json"))
    b.refresh_from_db()
    assert b.status == "approved"
    ok(rhea.post(f"{C}/r/broadcasts/{big['id']}/to/sending", {}, format="json"))
    b.refresh_from_db()
    n = Delivery.objects.filter(source_type="broadcast", source_id=str(b.pk)).count()
    assert b.status == "sent" and n == b.recipient_count > 3
    core.send_broadcast(b, user(RHEA))  # a retry of the whole send
    assert Delivery.objects.filter(source_type="broadcast", source_id=str(b.pk)).count() == n
    # correspondence: approved before sending; sending reports the real outcome
    corr = ok(naveen.post(f"{C}/r/correspondence", {"subject": "[TEST] Contract renewal", "kind": "supplier", "direction": "outgoing",
                                                    "recipient_name": "Polar Cold Chain", "recipient_address": "accounts@polar.example", "channel": "email",
                                                    "body": "Please find our renewal terms."}, format="json"), 201)
    err(naveen.post(f"{C}/r/correspondence/{corr['id']}/to/sent", {}, format="json"), "invalid_transition")
    ok(naveen.post(f"{C}/r/correspondence/{corr['id']}/to/review", {}, format="json"))
    c = Correspondence.objects.get(pk=corr["id"])
    ok(ceo.post(f"/api/v1/os/approvals/{c.approval_id}/approve", {"comment": "ok"}, format="json"))
    c.refresh_from_db()
    assert c.status == "approved"
    err(naveen.post(f"{C}/r/correspondence/{corr['id']}/to/sent", {}, format="json"), "delivery_failed", 409)  # email not configured yet
    assert not mail.outbox
    ChannelProvider.objects.filter(organization=os_seed, channel="email").update(status="active")
    Delivery.objects.filter(source_type="correspondence", source_id=corr["id"]).delete()
    ok(naveen.post(f"{C}/r/correspondence/{corr['id']}/to/sent", {}, format="json"))
    d = Delivery.objects.get(source_type="correspondence", source_id=corr["id"])
    assert d.status == "sent" and d.status != "delivered" and len(mail.outbox) == 1  # the provider gives no delivery receipts


def test_meetings_tasks_and_visibility(os_seed):
    divya, rohit, lakshmi = signed_in(DIVYA), signed_in(ROHIT), signed_in(LAKSHMI)
    m = ok(divya.post(f"{C}/r/meetings", {"title": "[TEST] Rota planning", "starts_at": "2027-01-05T10:00:00+05:30", "ends_at": "2027-01-05T11:00:00+05:30",
                                          "participants": [str(user(ROHIT).pk)]}, format="json"), 201)
    assert m["number"].startswith("MTG-")
    err(lakshmi.get(f"{C}/r/meetings/{m['id']}"), "not_found", 404)
    ok(rohit.get(f"{C}/r/meetings/{m['id']}"))
    assert Delivery.objects.filter(source_type="meeting", source_id=m["id"], recipient=user(ROHIT)).exists()
    ok(divya.patch(f"{C}/r/meetings/{m['id']}", {"notes": "We agreed on the new rota.", "action_items": [
        {"text": "Publish the rota", "owner_id": str(user(ROHIT).pk), "due": "2027-01-07"},
        {"text": "Not an attendee", "owner_id": str(user(LAKSHMI).pk)}]}, format="json"))
    err(rohit.post(f"{C}/meetings/{m['id']}/tasks", {}, format="json"), "permission_denied", 403)
    out = ok(divya.post(f"{C}/meetings/{m['id']}/tasks", {}, format="json"))
    assert len(out["created"]) == 1  # only attendees get tasks
    from apps.workflows.models import Task

    assert Task.objects.filter(assignee=user(ROHIT), source_id=m["id"]).count() == 1
    ok(divya.post(f"{C}/meetings/{m['id']}/tasks", {}, format="json"))
    assert Task.objects.filter(assignee=user(ROHIT), source_id=m["id"]).count() == 1  # not created twice
    s = ok(divya.post(f"{C}/meetings/{m['id']}/summary", {}, format="json"))
    assert s["assistance"] and s["decisions"]

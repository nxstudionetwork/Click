"""
How Buddy learns from the way customers respond — without letting anyone teach it something wrong for everyone else.

    Signals      every Buddy reply is marked answered / not_understood / no_result; customers can give a reply a
                 thumbs up or down with a reason ("didn't understand me", "wrong information", …).
    Lessons      when Buddy missed a message and the customer's next message (within 10 minutes) was understood, the
                 pair becomes a PhraseLesson: "biryani kavali ra" → "i need biryani". When Buddy plainly didn't understand
                 (or the customer said so with 👎), it helps that customer straight away; when Click merely had nothing
                 for the first phrasing (which may have been a different request), it waits for review. For everyone else it applies only after a reviewer approves it in Business OS
                 (cx.buddy.manage), who sees how many different customers taught it. Lessons only ever change how a
                 message is read — never what Buddy may do: a rewritten message never runs an action by itself.
    Automatic    once 3 different customers whom Buddy plainly missed rephrase a phrase the same way, Buddy learns it
                 for everyone by itself. Every use is counted; a learned phrasing whose replies keep missing (or that
                 customers mark 👎 "didn't understand me") retires itself — whether a person or Buddy approved it.
                 A person's rejection is final until a person changes it.
    Partner app  Partner Buddy's misses are counted too (surface "partner"), and phrasings a reviewer teaches it apply
                 to partners only.
    Preferences  what a customer told Buddy they like (trip style, per-category styles, ride type). Buddy uses them to
                 ask fewer questions and always says when it did. "What do you remember about me?" shows them;
                 "forget what you learned" (or the Buddy settings) deletes them.
    Demand       messages Buddy understood but Click had nothing for ("no_result") are counted for Business OS, so the
                 business can see what customers want that Click doesn't have yet.

Nothing here stores card numbers, OTPs or PINs: text is redacted by apps.ai.conversation before it gets here.
"""

from __future__ import annotations

import re
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from .models import BuddyPreference, ConversationMessage, MessageFeedback, PhraseLesson, PhraseLessonTeacher
from .providers import BuddyReply

REPHRASE_WINDOW = timedelta(minutes=10)
MAX_PHRASE = 200
AUTO_TEACHERS = 3  # different customers who must independently teach the same meaning before it applies to everyone
RETIRE_FAILED, RETIRE_SHARE = 2, 3  # retire a learned phrasing after ≥2 misses that are ≥ 1 in 3 of its uses
BUDDY = "Buddy"


def key(text: str) -> str:
    """The form a phrase is matched in: lower case, letters/digits/₹ only, single spaces."""
    t = re.sub(r"[^\w₹ ]+", " ", (text or "").lower())
    return re.sub(r"\s+", " ", t).strip()[:MAX_PHRASE]


def _teachable(k: str) -> bool:
    # Short enough to be a phrasing (not a story), has letters, and isn't just a number or a greeting.
    words = k.split()
    return 1 <= len(words) <= 12 and re.search(r"[^\W\d_]", k) is not None and k not in ("hi", "hello", "hey", "ok", "okay", "thanks")


# --- reading a message ------------------------------------------------------------------------------------------

def rewrite(customer, understood: str, surface: str = "customer") -> PhraseLesson | None:
    """The learned phrasing that applies to this message, if any: approved for everyone (by a reviewer or automatically),
    or taught by this customer. Each use is counted, so a phrasing that keeps going wrong retires itself (see `health`)."""
    k = key(understood)
    if not k:
        return None
    lesson = PhraseLesson.objects.filter(surface=surface, key=k).exclude(meaning="").exclude(status=PhraseLesson.Status.REJECTED).first()
    if lesson is None:
        return None
    if lesson.status == PhraseLesson.Status.APPROVED or (customer is not None and lesson.teachers.filter(customer=customer, personal=True).exists()):
        PhraseLesson.objects.filter(pk=lesson.pk).update(applied=F("applied") + 1)
        lesson.applied += 1
        return lesson
    return None


def lesson_missed(lesson: PhraseLesson | None) -> None:
    """A reply that used this phrasing missed, or the customer said it got them wrong."""
    if lesson is None:
        return
    PhraseLesson.objects.filter(pk=lesson.pk).update(failed=F("failed") + 1)
    health(PhraseLesson.objects.get(pk=lesson.pk))


def health(lesson: PhraseLesson) -> None:
    """Retire a learned phrasing that keeps reading customers wrong — whoever approved it. A reviewer can bring it back."""
    if lesson.status == PhraseLesson.Status.REJECTED:
        return
    if lesson.failed >= RETIRE_FAILED and lesson.failed * RETIRE_SHARE >= max(lesson.applied, 1):
        lesson.status, lesson.auto_approved = PhraseLesson.Status.REJECTED, False
        lesson.reviewed_by = f"{BUDDY} — stopped: {lesson.failed} of {lesson.applied} uses went wrong"
        lesson.reviewed_at = timezone.now()
        lesson.save(update_fields=["status", "auto_approved", "reviewed_by", "reviewed_at", "updated_at"])


def _maybe_auto_approve(lesson: PhraseLesson) -> None:
    """Enough different customers plainly missed by Buddy rephrased this the same way: Buddy learns it for everyone.
    Never overrides a person's decision (a rejected lesson stays rejected)."""
    if lesson.status != PhraseLesson.Status.CANDIDATE or not lesson.meaning:
        return
    want = key(lesson.meaning)
    agree = sum(1 for m in lesson.teachers.filter(personal=True).values_list("meaning", flat=True) if key(m) == want)
    if agree >= AUTO_TEACHERS:
        lesson.status, lesson.auto_approved = PhraseLesson.Status.APPROVED, True
        lesson.reviewed_by = f"{BUDDY} — learned from {agree} customers"
        lesson.reviewed_at = timezone.now()
        lesson.save(update_fields=["status", "auto_approved", "reviewed_by", "reviewed_at", "updated_at"])


# --- after a reply ----------------------------------------------------------------------------------------------

def outcome_of(reply: BuddyReply) -> str:
    return getattr(reply, "outcome", None) or "answered"


def observe(conv, prev_user: ConversationMessage | None, prev_assistant: ConversationMessage | None, understood: str, outcome: str,
            topic: str, used: PhraseLesson | None = None) -> None:
    """Called once per turn, after Buddy replied. Never raises: learning must not break a conversation."""
    try:
        with transaction.atomic():
            if used is not None and outcome != "answered":
                lesson_missed(used)
            _observe(conv, prev_user, prev_assistant, understood, outcome, topic)
    except Exception:  # pragma: no cover - defensive; logged by the caller's logger if needed
        import logging

        logging.getLogger(__name__).exception("Buddy learning failed")


def record_miss(understood: str, outcome: str, topic: str = "", surface: str = "customer") -> None:
    """Count a message Buddy didn't understand (or understood, but Click had nothing for)."""
    k = key(understood)
    if outcome not in ("not_understood", "no_result") or not _teachable(k):
        return
    lesson, _ = PhraseLesson.objects.get_or_create(surface=surface, key=k, defaults={"phrase": understood[:MAX_PHRASE], "topic": topic[:30]})
    field = "misses" if outcome == "not_understood" else "no_results"
    PhraseLesson.objects.filter(pk=lesson.pk).update(**{field: F(field) + 1}, last_seen_at=timezone.now())


def _observe(conv, prev_user, prev_assistant, understood, outcome, topic):
    now = timezone.now()
    k = key(understood)
    if outcome in ("not_understood", "no_result"):
        record_miss(understood, outcome, topic)
        return
    if outcome != "answered" or prev_user is None or prev_assistant is None:
        return
    plainly = prev_assistant.outcome == "not_understood" or MessageFeedback.objects.filter(
        message=prev_assistant, helpful=False, reason="misunderstood").exists()
    if not (plainly or prev_assistant.outcome == "no_result") or now - prev_assistant.created_at > REPHRASE_WINDOW:
        return
    from . import lang

    before = lang.normalise(prev_user.content)
    kb = key(before)
    if not _teachable(kb) or kb == k or not k:
        return
    lesson, _ = PhraseLesson.objects.get_or_create(surface="customer", key=kb, defaults={"phrase": before[:MAX_PHRASE]})
    if lesson.status == PhraseLesson.Status.CANDIDATE or not lesson.meaning:
        lesson.meaning, lesson.topic = understood[:MAX_PHRASE], topic[:30]
    lesson.last_seen_at = now
    lesson.rephrased += 1
    lesson.save(update_fields=["meaning", "topic", "last_seen_at", "rephrased", "updated_at"])
    try:
        with transaction.atomic():
            t, created = PhraseLessonTeacher.objects.get_or_create(lesson=lesson, customer=conv.customer,
                                                                   defaults={"personal": plainly, "meaning": understood[:MAX_PHRASE]})
            if not created:
                t.personal = t.personal or plainly
                t.meaning = understood[:MAX_PHRASE]
                t.save(update_fields=["personal", "meaning", "updated_at"])
    except IntegrityError:  # pragma: no cover - a concurrent duplicate
        pass
    _maybe_auto_approve(lesson)


# --- Partner Buddy --------------------------------------------------------------------------------------------

def partner_observe(user, question: str, outcome: str, lesson: PhraseLesson | None, denied: bool = False):
    """Record a Partner Buddy answer (for ratings) and learn from rephrasing. A partner's rephrasing only *suggests* a
    meaning for review in Business OS — partner phrasings never apply until a reviewer approves them."""
    from .conversation import redact
    from .models import PartnerAnswer

    q = redact(question)[:300]
    try:
        with transaction.atomic():
            prev = PartnerAnswer.objects.filter(user=user, created_at__gte=timezone.now() - REPHRASE_WINDOW).first()
            a = PartnerAnswer.objects.create(user=user, question=q, lesson=lesson, outcome="denied" if denied else outcome)
            missed = prev is not None and (prev.outcome == "not_understood" or (prev.helpful is False and prev.reason == "misunderstood"))
            kb, k = key(prev.question) if prev else "", key(q)
            if outcome == "answered" and not denied and missed and _teachable(kb) and kb != k and k:
                ls, _ = PhraseLesson.objects.get_or_create(surface="partner", key=kb, defaults={"phrase": prev.question[:MAX_PHRASE]})
                if ls.status == PhraseLesson.Status.CANDIDATE:
                    ls.meaning = q[:MAX_PHRASE]
                ls.rephrased += 1
                ls.last_seen_at = timezone.now()
                ls.save(update_fields=["meaning", "rephrased", "last_seen_at", "updated_at"])
            return a
    except Exception:  # pragma: no cover - learning must never break an answer
        import logging

        logging.getLogger(__name__).exception("Partner Buddy learning failed")
        return None


def partner_feedback(answer, helpful: bool, reason: str = ""):
    answer.helpful, answer.reason = helpful, (reason if not helpful else "")
    answer.save(update_fields=["helpful", "reason", "updated_at"])
    if not helpful and reason in ("misunderstood", "wrong_info") and answer.lesson_id:
        lesson_missed(answer.lesson)
    if not helpful and reason == "misunderstood" and not answer.lesson_id:
        record_miss(answer.question, "not_understood", surface="partner")
    return answer


# --- feedback ---------------------------------------------------------------------------------------------------

def give_feedback(customer, message: ConversationMessage, helpful: bool, reason: str = "", note: str = "") -> MessageFeedback:
    from .conversation import redact

    topic = (message.conversation.context or {}).get("topic", "")[:30]
    fb, _ = MessageFeedback.objects.update_or_create(
        message=message, defaults={"customer": customer, "helpful": helpful, "reason": "" if helpful else reason,
                                   "note": redact(note or "")[:300], "topic": topic})
    if not helpful and reason in ("misunderstood", "wrong_info") and message.lesson_id:
        lesson_missed(message.lesson)  # Buddy read them with a learned phrasing and got it wrong
    if not helpful and reason == "misunderstood":
        # Count it as a miss for the phrase the customer had used, so the next rephrasing can teach Buddy.
        asked = message.conversation.messages.filter(role="user", created_at__lte=message.created_at).order_by("-created_at").first()
        if asked is not None:
            from . import lang

            k = key(lang.normalise(asked.content))
            if _teachable(k):
                lesson, _ = PhraseLesson.objects.get_or_create(surface="customer", key=k, defaults={"phrase": lang.normalise(asked.content)[:MAX_PHRASE]})
                PhraseLesson.objects.filter(pk=lesson.pk).update(misses=F("misses") + 1, last_seen_at=timezone.now())
    return fb


# --- preferences ------------------------------------------------------------------------------------------------

def remember(customer, k: str, value) -> None:
    if customer is None or value in (None, "", {}, []):
        return
    pref, created = BuddyPreference.objects.get_or_create(customer=customer, key=k, defaults={"value": value})
    if not created:
        if isinstance(value, dict) and isinstance(pref.value, dict):
            value = {**pref.value, **value}
        pref.value, pref.times = value, pref.times + 1
        pref.save(update_fields=["value", "times", "updated_at"])


def preferences(customer) -> dict:
    if customer is None:
        return {}
    return {p.key: p.value for p in BuddyPreference.objects.filter(customer=customer)}


def forget(customer) -> int:
    n = BuddyPreference.objects.filter(customer=customer).delete()[0]
    n += PhraseLessonTeacher.objects.filter(customer=customer).delete()[0]
    return n


def describe(customer) -> list[str]:
    from .capabilities import TIER_LABEL

    p = preferences(customer)
    out = []
    if p.get("trip.style"):
        out.append(f"Trips: you usually pick {TIER_LABEL.get(p['trip.style'], p['trip.style'])}.")
    if p.get("trip.styles"):
        names = {"stay": "hotels", "travel": "travel", "local": "rides", "food": "food"}
        out.append("Per category: " + ", ".join(f"{names.get(c, c)} {TIER_LABEL.get(t, t)}" for c, t in p["trip.styles"].items()) + ".")
    if p.get("ride.type"):
        out.append(f"Rides: you prefer {p['ride.type']}.")
    n = PhraseLessonTeacher.objects.filter(customer=customer).count()
    if n:
        out.append(f"{n} way{'s' if n != 1 else ''} of saying things you taught me.")
    return out


ASK_MEMORY = re.compile(r"\b(what do you (remember|know) about me|what have you learn(ed|t)( about me)?|my (buddy )?preferences)\b")
FORGET = re.compile(r"\b(forget|clear|delete|reset)\b.{0,30}\b(learn(ed|t)|remember(ed)?|preferences?|about me|memory)\b")


def command(customer, understood: str) -> BuddyReply | None:
    t = understood.lower()
    if FORGET.search(t):
        if customer is None:
            return BuddyReply("Sign in first — I only remember things for signed-in customers.")
        forget(customer)
        return BuddyReply("Done — I’ve forgotten your preferences and the phrasings you taught me. 🧽 Your orders and bookings aren’t affected.")
    if ASK_MEMORY.search(t):
        lines = describe(customer) if customer is not None else []
        if not lines:
            return BuddyReply("I haven’t learned anything about you yet. When you tell me how you like to travel, I’ll remember it — "
                              "and you can always say “forget what you learned”.")
        return BuddyReply("Here’s what I remember: " + " ".join(lines) + " Say “forget what you learned” to clear it.",
                          actions=[{"label": "Forget it all", "prompt": "Forget what you learned about me"}])
    return None

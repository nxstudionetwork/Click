"""
Business OS: how Buddy is doing and what it is learning (Customer Experience → Buddy).

    GET  /api/v1/os/buddy/learning                 cx.buddy.view    helpfulness, outcomes, what customers asked that
                                                                    Click didn't have, recent negative feedback,
                                                                    lessons waiting for review
    POST /api/v1/os/buddy/lessons/<id>             cx.buddy.manage  {"decision": "approve" | "reject", "meaning"?}

Customers are never identified here: feedback and phrases are shown without names, and text was redacted when saved.
Approving a lesson makes Buddy read that phrase the approved way for every customer; it is audited. Buddy also
approves a lesson itself once enough different customers taught it the same meaning, and retires any learned phrasing
whose replies keep going wrong — both show here, and a reviewer can reverse either.
"""

from __future__ import annotations

from datetime import timedelta

from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from apps.access.api import OSView
from apps.audit.services import record
from apps.core.api.exceptions import DomainError

from .learning import AUTO_TEACHERS
from .models import ConversationMessage, MessageFeedback, PhraseLesson


def lesson_out(x: PhraseLesson) -> dict:
    return {"id": str(x.id), "phrase": x.phrase, "meaning": x.meaning, "topic": x.topic, "misses": x.misses, "no_results": x.no_results,
            "teachers": x.n_teachers if hasattr(x, "n_teachers") else x.teachers.count(), "status": x.status,
            "status_label": x.get_status_display(), "reviewed_by": x.reviewed_by,
            "surface": x.surface, "auto_approved": x.auto_approved, "applied": x.applied, "failed": x.failed, "rephrased": x.rephrased,
            "last_seen_at": x.last_seen_at.isoformat() if x.last_seen_at else None}


def summary(days: int = 30) -> dict:
    since = timezone.now() - timedelta(days=days)
    fb = MessageFeedback.objects.filter(created_at__gte=since)
    up, down = fb.filter(helpful=True).count(), fb.filter(helpful=False).count()
    replies = ConversationMessage.objects.filter(role="assistant", created_at__gte=since)
    outcomes = {r["outcome"] or "answered": r["n"] for r in replies.values("outcome").annotate(n=Count("id"))}
    total = sum(outcomes.values())
    reasons = dict(MessageFeedback.REASONS)
    lessons = PhraseLesson.objects.annotate(n_teachers=Count("teachers"))
    return {
        "days": days,
        "feedback": {"up": up, "down": down, "helpful_pct": round(up * 100 / (up + down)) if up + down else None,
                     "by_reason": [{"reason": r["reason"], "label": reasons.get(r["reason"], "No reason given"), "n": r["n"]}
                                   for r in fb.filter(helpful=False).values("reason").annotate(n=Count("id")).order_by("-n")],
                     "by_topic": [{"topic": r["topic"] or "general", "up": r["up"], "down": r["down"]}
                                  for r in fb.values("topic").annotate(up=Count("id", filter=Q(helpful=True)), down=Count("id", filter=Q(helpful=False)))
                                  .order_by("-down")[:8]],
                     "recent_negative": [{"at": f.created_at.isoformat(), "reason": reasons.get(f.reason, ""), "note": f.note, "topic": f.topic,
                                          "reply": f.message.content[:240]}
                                         for f in fb.filter(helpful=False).select_related("message")[:15]]},
        "outcomes": {"replies": total, "answered": outcomes.get("answered", 0), "not_understood": outcomes.get("not_understood", 0),
                     "no_result": outcomes.get("no_result", 0),
                     "understood_pct": round((total - outcomes.get("not_understood", 0)) * 100 / total) if total else None},
        "partner": _partner(since),
        "review": [lesson_out(x) for x in lessons.filter(status=PhraseLesson.Status.CANDIDATE).exclude(meaning="")
                   .order_by("-n_teachers", "-rephrased", "-last_seen_at")[:30]],
        "missed": [lesson_out(x) for x in lessons.filter(meaning="", misses__gt=0).order_by("-misses")[:15]],
        "wanted": [lesson_out(x) for x in lessons.filter(no_results__gt=0).order_by("-no_results")[:15]],
        "approved": [lesson_out(x) for x in lessons.filter(status=PhraseLesson.Status.APPROVED).order_by("-reviewed_at")[:30]],
        "retired": [lesson_out(x) for x in lessons.filter(status=PhraseLesson.Status.REJECTED, reviewed_by__startswith="Buddy").order_by("-reviewed_at")[:15]],
        "learning": {"auto_approved": lessons.filter(status=PhraseLesson.Status.APPROVED, auto_approved=True).count(),
                     "approved": lessons.filter(status=PhraseLesson.Status.APPROVED).count(),
                     "retired": lessons.filter(status=PhraseLesson.Status.REJECTED, reviewed_by__startswith="Buddy").count(),
                     "auto_threshold": AUTO_TEACHERS},
    }


def _partner(since) -> dict:
    """Partner Buddy: how often it understood members, and how they rated it. Members aren't identified."""
    from .models import PartnerAnswer

    qs = PartnerAnswer.objects.filter(created_at__gte=since)
    agg = qs.aggregate(n=Count("id"), missed=Count("id", filter=Q(outcome="not_understood")),
                       up=Count("id", filter=Q(helpful=True)), down=Count("id", filter=Q(helpful=False)))
    n, up, down = agg["n"], agg["up"], agg["down"]
    return {"answers": n, "not_understood": agg["missed"], "understood_pct": round((n - agg["missed"]) * 100 / n) if n else None,
            "up": up, "down": down, "helpful_pct": round(up * 100 / (up + down)) if up + down else None}


class LearningView(OSView):
    permissions = {"GET": "cx.buddy.view"}

    def get(self, request):
        try:
            days = max(1, min(int(request.query_params.get("days", 30)), 365))
        except ValueError:
            days = 30
        return Response({**summary(days), "can_manage": self.authz.has("cx.buddy.manage")})


class Decision(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["approve", "reject"])
    meaning = serializers.CharField(max_length=200, required=False, allow_blank=True)


class LessonView(OSView):
    permissions = {"POST": "cx.buddy.manage"}

    def post(self, request, pk):
        lesson = get_object_or_404(PhraseLesson, pk=pk)
        s = Decision(data=request.data)
        s.is_valid(raise_exception=True)
        old = {"status": lesson.status, "meaning": lesson.meaning}
        meaning = (s.validated_data.get("meaning") or "").strip() or lesson.meaning
        if s.validated_data["decision"] == "approve":
            if not meaning:
                raise DomainError("Write what this phrase means before approving it.", code="validation_error")
            lesson.status, lesson.meaning, lesson.auto_approved = PhraseLesson.Status.APPROVED, meaning[:200], False
            lesson.applied = lesson.failed = 0  # a fresh start: its track record is counted again from now
        else:
            lesson.status = PhraseLesson.Status.REJECTED
        user = request.user
        lesson.reviewed_by = (getattr(user, "full_name", "") or getattr(user, "email", "") or "")[:120]
        lesson.reviewed_at = timezone.now()
        lesson.save(update_fields=["status", "meaning", "auto_approved", "applied", "failed", "reviewed_by", "reviewed_at", "updated_at"])
        record(request, f"cx.buddy.lesson.{s.validated_data['decision']}", category="data", module="cx", resource=lesson,
               resource_label=lesson.phrase[:80], old=old, new={"status": lesson.status, "meaning": lesson.meaning})
        return Response(lesson_out(lesson))


# --- Alerts for reviewers (Home → Alerts, for people with cx.buddy.view; they resolve themselves) ---------------
def register_alerts() -> None:
    from decimal import Decimal

    from apps.workspace import alerts

    if "buddy.learning" in alerts.DETECTORS:
        return

    @alerts.detector("buddy.learning", category="support", source="Buddy", permission="cx.buddy.view")
    def _buddy_learning(org):
        found = []
        waiting = PhraseLesson.objects.filter(status=PhraseLesson.Status.CANDIDATE).exclude(meaning="").count()
        if waiting:
            found.append(alerts.Found("review", "medium" if waiting >= 10 else "low",
                                      f"{waiting} phrasing{'s' if waiting != 1 else ''} Buddy learned {'are' if waiting != 1 else 'is'} waiting for review",
                                      link="/buddy", action="Approve the ones that read customers right; reject the rest.", metric=Decimal(waiting)))
        week = timezone.now() - timedelta(days=7)
        retired = PhraseLesson.objects.filter(status=PhraseLesson.Status.REJECTED, reviewed_by__startswith="Buddy", reviewed_at__gte=week).count()
        if retired:
            found.append(alerts.Found("retired", "low", f"Buddy stopped using {retired} learned phrasing{'s' if retired != 1 else ''} this week",
                                      detail="They kept reading customers wrong.", link="/buddy?tab=retired",
                                      action="Check them; correct the meaning and bring back any worth keeping.", metric=Decimal(retired)))
        day = timezone.now() - timedelta(hours=24)
        replies = ConversationMessage.objects.filter(role="assistant", created_at__gte=day)
        n = replies.count()
        if n >= 20:
            missed = replies.filter(outcome="not_understood").count()
            pct = round((n - missed) * 100 / n)
            if pct < 80:
                found.append(alerts.Found("understanding", "high" if pct < 60 else "medium", f"Buddy understood only {pct}% of customers in the last 24 hours",
                                          detail=f"{missed} of {n} replies didn’t understand the customer.", link="/buddy?tab=missed",
                                          action="Teach Buddy the most common phrasings it missed.", metric=Decimal(pct)))
        return found

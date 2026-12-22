"""Communications in global search, Business AI, alerts and automation. Search only returns conversations you're in (or
open channels) and meetings you attend — never message text from conversations you can't read."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core
from .models import Correspondence, Delivery, Meeting, MessageReport


def _convs(ctx, q, n):
    qs = core.conversations_for(ctx).filter(Q(name__icontains=q) | Q(topic__icontains=q) | Q(number__iexact=q), status="active")
    return [{"id": str(c.pk), "title": c.name or c.number, "subtitle": f"{c.get_kind_display()}{' · external participants' if c.has_external else ''}",
             "path": f"/communications/conversations/{c.pk}"} for c in qs[:n]]


def _meetings(ctx, q, n):
    qs = core.meetings_for(ctx).filter(Q(title__icontains=q) | Q(number__iexact=q))
    return [{"id": str(m.pk), "title": f"{m.number} · {m.title}", "subtitle": f"Meeting · {timezone.localtime(m.starts_at):%d %b %Y %H:%M}",
             "path": f"/communications/meetings?open={m.pk}"} for m in qs.order_by("-starts_at")[:n]]


def _corr(ctx, q, n):
    qs = core.corr_visible(ctx, Correspondence.objects.filter(organization=ctx.organization)).filter(
        Q(subject__icontains=q) | Q(number__iexact=q) | Q(recipient_name__icontains=q))
    return [{"id": str(c.pk), "title": f"{c.number} · {c.subject}", "subtitle": f"{c.get_kind_display()} · {c.get_status_display()}",
             "path": f"/communications/correspondence?open={c.pk}"} for c in qs[:n]]


for _p in (search_mod.Provider("conversation", "Conversations", "communications.message.create", _convs),
           search_mod.Provider("meeting", "Meetings", "communications.meeting.view", _meetings),
           search_mod.Provider("correspondence", "Correspondence", "communications.correspondence.view", _corr)):
    search_mod.PROVIDERS[_p.type] = _p


def _ai_comms(ctx, q):
    items = core.inbox(ctx)
    unread = sum(i.get("count", 0) for i in items if i["type"] == "conversation")
    acks = [i["title"] for i in items if i.get("needsAck")]
    meetings = [i["title"] for i in items if i["type"] == "meeting"]
    parts = [f"You have {unread} unread message(s)"]
    if acks:
        parts.append(f"{len(acks)} announcement(s) to acknowledge ({', '.join(acks[:3])})")
    if meetings:
        parts.append(f"meetings today: {', '.join(meetings[:3])}")
    return {"answer": "; ".join(parts) + ".", "link": "/communications"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("communications", "Messages & meetings", "communications.message.create",
                ("unread", "messages", "my inbox", "meetings today", "announcement", "acknowledge", "who messaged"), _ai_comms),
]


@alerts_mod.detector("communications.delivery", category="operations", source="Communications", permission="communications.delivery.view")
def _delivery(org):
    since = timezone.now() - timedelta(hours=24)
    qs = Delivery.objects.filter(organization=org, created_at__gte=since)
    total = qs.count()
    failed = qs.filter(status__in=["failed", "bounced", "rejected"]).exclude(failure="provider_not_configured").count()
    out = []
    if total >= 20 and failed * 100 / total >= 10:
        out.append(alerts_mod.Found("failure_rate", "high", f"{failed} of {total} deliveries failed in the last 24 hours", link="/communications/health",
                                    metric=Decimal(failed)))
    stuck = Delivery.objects.filter(organization=org, status="queued", created_at__lt=timezone.now() - timedelta(hours=1)).count()
    if stuck:
        out.append(alerts_mod.Found("queue", "medium", f"{stuck} deliveries waiting more than an hour", link="/communications/deliveries?status=queued",
                                    metric=Decimal(stuck)))
    return out


@alerts_mod.detector("communications.responses", category="operations", source="Communications", permission="communications.correspondence.view")
def _responses(org):
    n = Correspondence.objects.filter(organization=org, response_required=True, responded_at__isnull=True, due_on__lt=timezone.localdate()).exclude(
        status__in=["closed", "cancelled", "responded"]).count()
    if not n:
        return []
    return [alerts_mod.Found("overdue", "medium", f"{n} correspondence response(s) overdue", link="/communications/correspondence", metric=Decimal(n))]


@alerts_mod.detector("communications.moderation", category="security", source="Communications", permission="communications.message.moderate")
def _moderation(org):
    n = MessageReport.objects.filter(organization=org, status="open").count()
    if not n:
        return []
    return [alerts_mod.Found("reports", "medium", f"{n} reported message(s) waiting for review", link="/communications/moderation", metric=Decimal(n))]


def _src_responses(org, p):
    today = timezone.localdate()
    for c in Correspondence.objects.filter(organization=org, response_required=True, responded_at__isnull=True, classification="internal",
                                           due_on__isnull=False).exclude(status__in=["closed", "cancelled", "responded"]).select_related("owner"):
        yield {"record_type": "communications.correspondence", "id": c.pk, "label": f"{c.number} · {c.subject}",
               "link": f"/communications/correspondence?open={c.pk}", "owner": c.owner,
               "fields": {"days_to_due": (c.due_on - today).days, "kind": c.kind, "status": c.status}}


def _src_meetings(org, p):
    for m in Meeting.objects.filter(organization=org, status="completed", follow_up_on__lte=timezone.localdate()).select_related("organizer"):
        open_items = [i for i in m.action_items or [] if not i.get("task_id")]
        yield {"record_type": "communications.meeting", "id": m.pk, "label": f"{m.number} · {m.title}", "link": f"/communications/meetings?open={m.pk}",
               "owner": m.organizer, "fields": {"open_actions": len(open_items)}}


try:
    from apps.automation import core as auto_core

    for _s in (auto_core.Source("communications.correspondence.response_due", "Correspondence response due", "communications",
                                "communications.correspondence.view", ("days_to_due", "kind", "status"), _src_responses),
               auto_core.Source("communications.meeting.follow_up", "Meeting follow-up due", "communications", "communications.meeting.view",
                                ("open_actions",), _src_meetings)):
        auto_core.SOURCES.setdefault(_s.key, _s)
except ImportError:
    pass

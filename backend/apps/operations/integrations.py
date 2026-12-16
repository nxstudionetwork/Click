"""Operations in global search, Business AI and alerts. AI summarises and suggests; it never reassigns, approves, closes
incidents or changes procedures."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q
from django.utils import timezone

from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core
from .models import CorrectiveAction, Incident, WorkItem


def _s_work(ctx, q, n):
    qs = core.scoped(ctx, WorkItem.objects.filter(organization=ctx.organization), "operations.task.view").filter(Q(number__iexact=q) | Q(title__icontains=q))
    return [{"id": str(w.pk), "title": f"{w.number} · {w.title}", "subtitle": f"{w.get_kind_display()} · {w.get_status_display()}", "path": f"/operations/queue?open={w.pk}"}
            for w in qs[:n]]


def _s_incidents(ctx, q, n):
    qs = Incident.objects.filter(organization=ctx.organization).filter(ctx.scope("operations.incident.view").q(unit="org_unit", owner="owner")).filter(
        Q(number__iexact=q) | Q(title__icontains=q))
    return [{"id": str(i.pk), "title": f"{i.number} · {i.title}", "subtitle": f"Incident · {i.severity} · {i.status}", "path": f"/operations/incidents?open={i.pk}"}
            for i in qs[:n]]


for _p in (search_mod.Provider("ops_work", "Operations work", "operations.task.view", _s_work),
           search_mod.Provider("ops_incident", "Incidents", "operations.incident.view", _s_incidents)):
    search_mod.PROVIDERS[_p.type] = _p


def _ai_today(ctx, q):
    d = core.daily(ctx)
    t = d["today"]
    focus = []
    if t["delayed"]:
        focus.append(f"{t['delayed']} delayed")
    if t["blocked"]:
        focus.append(f"{t['blocked']} blocked")
    if d["incidents_open"]:
        focus.append(f"{d['incidents_open']} open incidents")
    if d["tomorrow"]["capacity"]:
        focus.append(f"capacity risk tomorrow at {', '.join(c['location'] for c in d['tomorrow']['capacity'][:3])}")
    return {"answer": f"Today: {t['active']} active, {t['planned']} planned, {t['completed']} completed. Focus: {', '.join(focus) or 'nothing urgent'}. ({d['freshness']})",
            "link": "/operations/daily"}


def _ai_sla(ctx, q):
    w = core.scoped(ctx, WorkItem.objects.filter(organization=ctx.organization, status__in=core.OPEN), "operations.task.view").filter(
        sla_state__in=["at_risk", "breached"]).order_by("sla_due")[:8]
    if not w:
        return {"answer": "No SLAs at risk right now.", "link": "/operations/queue"}
    return {"answer": "SLAs at risk / breached: " + "; ".join(f"{x.number} {x.title} ({x.sla_state.replace('_', ' ')})" for x in w) + ".", "link": "/operations/queue?sla=at_risk"}


def _ai_bottlenecks(ctx, q):
    b = core.bottlenecks(ctx.organization)
    if not b:
        return {"answer": "No bottlenecks detected (no blocked work or stuck reviews).", "link": "/operations/analytics"}
    return {"answer": "Bottlenecks: " + "; ".join(f"{x['where']}: {x['why']} ({x['count']})" for x in b[:6]) + ". Suggested: unblock or reassign — a person decides.",
            "link": "/operations/analytics"}


def _ai_capa(ctx, q):
    late = CorrectiveAction.objects.filter(organization=ctx.organization, status__in=["open", "in_progress"], due_on__lt=timezone.localdate())
    if not late.exists():
        return {"answer": "No corrective actions are overdue.", "link": "/operations/inspections"}
    return {"answer": "Overdue corrective actions: " + "; ".join(f"{c.number} {c.action[:60]}" for c in late[:6]) + ".", "link": "/operations/inspections?status=open"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("ops_today", "Today's operations", "operations.overview.view", ("what is delayed", "today's operations", "focus today", "yesterday's operations"), _ai_today),
    ai_mod.Tool("ops_sla", "SLAs at risk", "operations.task.view", ("sla", "may breach", "at risk work"), _ai_sla),
    ai_mod.Tool("ops_bottlenecks", "Operational bottlenecks", "operations.analytics.view", ("bottleneck", "blocked", "stuck"), _ai_bottlenecks),
    ai_mod.Tool("ops_capa", "Overdue corrective actions", "operations.quality.view", ("corrective action", "overdue actions", "capa"), _ai_capa),
]


@alerts_mod.detector("operations.sla", category="operations", source="Operations", permission="operations.task.view")
def _sla(org):
    n = WorkItem.objects.filter(organization=org, status__in=core.OPEN, sla_state="breached").count()
    if not n:
        return []
    return [alerts_mod.Found("sla", "high", f"{n} operations past their SLA", link="/operations/queue?sla=breached", action="Escalated per the configured levels.",
                             metric=Decimal(n))]


@alerts_mod.detector("operations.incidents", category="operations", source="Operations", permission="operations.incident.view")
def _incidents(org):
    crit = Incident.objects.filter(organization=org, severity__in=["critical", "high"]).exclude(status__in=["resolved", "verified", "closed", "reviewed"]).count()
    if not crit:
        return []
    return [alerts_mod.Found("incidents", "high", f"{crit} critical / high incidents open", link="/operations/incidents?open=1", metric=Decimal(crit))]

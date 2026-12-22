"""AI & Automation in global search, Business AI and alerts. Search reads through the registers (so runs, exceptions
and requests stay limited to their owners unless you manage them); the AI tool tells you about your own automation
work; alerts surface open exceptions past their SLA, emergency stops and AI budget use."""

from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.core.api.exceptions import DomainError
from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core
from .models import AutomationException, EmergencyStop


def _qs(ctx, key):
    from .regs import REGISTRY

    try:
        return REGISTRY.qs(ctx, REGISTRY.kind(key))
    except DomainError:
        return None


def _provider(type_, label, key, perm, path, title, sub, fields):
    def run(ctx, q, n):
        qs = _qs(ctx, key)
        if qs is None:
            return []
        cond = Q(number__iexact=q)
        for f in fields:
            cond |= Q(**{f"{f}__icontains": q})
        return [{"id": str(o.pk), "title": title(o), "subtitle": sub(o), "path": path(o)} for o in qs.filter(cond)[:n]]

    return search_mod.Provider(type_, label, perm, run)


for _p in (
    _provider("ai_automation", "Automations", "automations", "ai.automation.view", lambda o: f"/ai/automations?open={o.pk}", lambda o: f"{o.number} · {o.name}",
              lambda o: f"Automation · {o.get_status_display()} · v{o.version}", ("name", "purpose")),
    _provider("ai_agent", "AI agents", "agents", "ai.agent.view", lambda o: f"/ai/agents?open={o.pk}", lambda o: f"{o.number} · {o.name}",
              lambda o: f"Agent · {o.get_status_display()}", ("name", "purpose")),
    _provider("ai_exception", "Automation exceptions", "exceptions", "ai.run.view", lambda o: f"/ai/exceptions?open={o.pk}", lambda o: f"{o.number} · {o.reason[:80]}",
              lambda o: f"Exception · {o.get_status_display()}", ("reason",)),
    _provider("ai_recommendation", "AI recommendations", "recommendations", "ai.recommendation.view", lambda o: f"/ai/recommendations?open={o.pk}",
              lambda o: f"{o.number} · {o.title}", lambda o: f"Recommendation · {o.get_status_display()}", ("title",)),
):
    search_mod.PROVIDERS[_p.type] = _p


def _ai_automation(ctx, q):
    qs = _qs(ctx, "exceptions")
    autos = _qs(ctx, "automations")
    if autos is None:
        return {"answer": "You don't have access to automations.", "link": "/ai"}
    active = autos.filter(status="active").count()
    open_ = qs.filter(status__in=["open", "escalated"]) if qs is not None else None
    tail = ""
    if open_ is not None and open_.exists():
        tail = " Open exceptions: " + "; ".join(f"{e.number} {e.automation.name} — {e.reason[:60]}" for e in open_.select_related("automation")[:3]) + "."
    return {"answer": f"Fact: {active} active automation(s) you can see, {open_.count() if open_ is not None else 0} open exception(s).{tail}",
            "link": "/ai/exceptions" if tail else "/ai/automations"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("ai_automation", "Automation status", "ai.automation.view", ("automation", "workflow run", "exception", "aex-", "auto-"), _ai_automation),
]


@alerts_mod.detector("ai.exceptions", category="operations", source="AI & Automation", permission="ai.run.manage")
def _exceptions(org):
    n = AutomationException.objects.filter(organization=org, status__in=["open", "escalated"], due_at__lt=timezone.now()).count()
    if not n:
        return []
    return [alerts_mod.Found("exceptions", "high", f"{n} automation exception(s) past their SLA", link="/ai/exceptions", metric=Decimal(n))]


@alerts_mod.detector("ai.emergency", category="security", source="AI & Automation", permission="ai.emergency.view")
def _stops(org):
    n = EmergencyStop.objects.filter(organization=org, lifted_at__isnull=True).count()
    if not n:
        return []
    return [alerts_mod.Found("stops", "high", f"{n} AI / automation emergency stop(s) in force", link="/ai/governance", metric=Decimal(n))]


@alerts_mod.detector("ai.budget", category="operations", source="AI & Automation", permission="ai.usage.view")
def _budget(org):
    s = core.settings_for(org)
    spend = core.month_spend(org)
    if not s.monthly_budget or spend < s.monthly_budget * Decimal("0.8"):
        return []
    pct = (spend / s.monthly_budget * 100).quantize(Decimal("1"))
    return [alerts_mod.Found("budget", "high" if pct >= 100 else "medium", f"AI spend is at {pct}% of this month's budget", link="/ai/usage", metric=pct)]

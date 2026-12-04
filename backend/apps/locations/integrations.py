"""Locations & Branches in global search, Business AI and alerts. Search and AI use the same scopes as the lists; AI
summarises and suggests, it never approves, closes or changes a place."""

from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core
from .models import Branch, Location


def _s_locations(ctx, q, n):
    qs = core.scoped(ctx, Location.objects.filter(organization=ctx.organization)).exclude(status="archived").filter(
        Q(code__iexact=q) | Q(name__icontains=q) | Q(city__icontains=q) | Q(postal_code=q)).select_related("location_type")
    return [{"id": str(x.pk), "title": f"{x.name} ({x.code})", "subtitle": f"{x.location_type.name} · {x.city} · {x.get_status_display()}",
             "path": f"/locations/list?open={x.pk}"} for x in qs[:n]]


def _s_branches(ctx, q, n):
    s = ctx.scope("locations.branch.view")
    qs = Branch.objects.filter(organization=ctx.organization).filter(s.q(unit="location__org_unit", owner=None) | s.q(unit="org_unit", owner=None)).filter(
        Q(code__iexact=q) | Q(name__icontains=q) | Q(location__city__icontains=q)).select_related("location").distinct()
    return [{"id": str(b.pk), "title": f"{b.name} ({b.code})", "subtitle": f"Branch · {b.location.city} · {b.get_status_display()}",
             "path": f"/locations/branches?open={b.pk}"} for b in qs[:n]]


for _p in (search_mod.Provider("location", "Locations", "locations.location.view", _s_locations),
           search_mod.Provider("branch", "Branches", "locations.branch.view", _s_branches)):
    search_mod.PROVIDERS[_p.type] = _p


def _ai_coverage(ctx, q):
    c = core.coverage(ctx)
    if not c["matrix"]:
        return {"answer": "No active locations with services yet.", "link": "/locations/coverage"}
    gaps = "; ".join(f"{g['city']}: no {', '.join(g['missing'][:3])}" for g in c["gaps"][:6]) or "no gaps in the core services"
    top = c["concentration"][0] if c["concentration"] else None
    conc = f" Most concentrated: {top['city']} ({top['share_pct']}% of locations)." if top else ""
    return {"answer": f"Coverage gaps: {gaps}.{conc} Suggestions only; a new site still goes through evaluation and approval.", "link": "/locations/coverage"}


def _ai_readiness(ctx, q):
    s = ctx.scope("locations.branch.view")
    rows = Branch.objects.filter(organization=ctx.organization, status__in=["under_setup", "ready"]).filter(s.q(unit="location__org_unit", owner=None))[:8]
    if not rows:
        return {"answer": "No branches are in setup.", "link": "/locations/branches"}
    parts = []
    for b in rows:
        r = core.readiness(b)
        parts.append(f"{b.name} {r['overall']}% ({r['level'].replace('_', ' ')}{'; ' + ', '.join(r['blockers']) if r['blockers'] else ''})")
    return {"answer": "Launch readiness: " + "; ".join(parts) + ".", "link": "/locations/branches?status=under_setup"}


def _ai_expiry(ctx, q):
    rows = [r for r in core.expiring(ctx.organization, 60) if not r["restricted"] or ctx.has("locations.security.view")]
    if not rows:
        return {"answer": "Nothing expires or falls due at your locations in the next 60 days.", "link": "/locations/compliance"}
    return {"answer": "Due soon: " + "; ".join(f"{r['name']}: {r['label']} {r['what']} in {r['days_left']} d" for r in rows[:8]) + ".", "link": "/locations/compliance"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("loc_coverage", "Coverage gaps & concentration", "locations.coverage.view", ("coverage gap", "expansion", "where should we open", "concentration"), _ai_coverage),
    ai_mod.Tool("loc_readiness", "Branch launch readiness", "locations.branch.view", ("readiness", "launch", "branch opening", "ready to open"), _ai_readiness),
    ai_mod.Tool("loc_expiry", "Location licence / lease expiry", "locations.compliance.view", ("lease expir", "licence expir", "inspection due", "permit"), _ai_expiry),
]


@alerts_mod.detector("locations.expiry", category="compliance", source="Locations & Branches", permission="locations.compliance.view")
def _expiry(org):
    rows = [r for r in core.expiring(org, 30) if not r["restricted"]]
    if not rows:
        return []
    late = sum(1 for r in rows if r["days_left"] < 0)
    return [alerts_mod.Found("expiry", "high" if late else "medium", f"{len(rows)} location licences / inspections due within 30 days", detail=f"{late} overdue",
                             link="/locations/compliance", action="Renew or inspect; restrict services that depend on them if required.", metric=Decimal(len(rows)))]


@alerts_mod.detector("locations.reopen", category="operations", source="Locations & Branches", permission="locations.branch.view")
def _reopen(org):
    n = Branch.objects.filter(organization=org, status="temporarily_closed", reopen_planned_on__lt=timezone.localdate()).count()
    if not n:
        return []
    return [alerts_mod.Found("reopen", "medium", f"{n} branches are past their planned reopening date", link="/locations/branches?status=temporarily_closed",
                             action="Reopen (through approval) or update the plan.", metric=Decimal(n))]

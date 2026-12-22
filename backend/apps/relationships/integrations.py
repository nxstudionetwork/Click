"""Partners & Suppliers in global search, Business AI, alerts and the central document store. Searches never expose
ownership, bank or tax details; external portal users never reach these providers."""

from decimal import Decimal

from django.db.models import Q

from apps.documents import access as doc_access
from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core, quality
from .models import ExternalOrganization, Relationship, RelationshipFlag


def _s_orgs(ctx, q, n):
    if ctx.scope("partners.organization.view").is_empty:
        return []
    qs = ExternalOrganization.objects.filter(organization=ctx.organization).filter(Q(legal_name__icontains=q) | Q(trading_name__icontains=q) | Q(code__iexact=q))
    return [{"id": str(o.pk), "title": f"{o} ({o.code})", "subtitle": ", ".join(r.get_kind_display() for r in o.relationships.all()[:3]) or "No relationship yet",
             "path": f"/partners/organizations?open={o.pk}"} for o in qs[:n]]


def _s_rels(ctx, q, n):
    if ctx.scope("partners.organization.view").is_empty:
        return []
    qs = Relationship.objects.filter(organization=ctx.organization).filter(Q(number__iexact=q) | Q(external__legal_name__icontains=q)).select_related("external")
    return [{"id": str(r.pk), "title": f"{r.external} · {r.get_kind_display()}", "subtitle": f"{r.number} · {r.get_status_display()}",
             "path": f"/partners/relationships?open={r.pk}"} for r in qs[:n]]


for _p in (search_mod.Provider("external_org", "Organizations", "partners.organization.view", _s_orgs),
           search_mod.Provider("relationship", "Partner & supplier relationships", "partners.organization.view", _s_rels)):
    search_mod.PROVIDERS[_p.type] = _p


@doc_access.register("partners.relationship")
def _rel_docs(ctx, resource_id, action, document=None):
    r = Relationship.objects.filter(pk=resource_id, organization=ctx.organization).first()
    if r is None:
        return False
    return ctx.has("partners.compliance.view" if action == "view" else "partners.compliance.manage")


def _ai_expiring(ctx, q):
    rows = [d for d in core.document_expiry(ctx.organization) if d["days_left"] <= 30]
    if not rows:
        return {"answer": "No partner or supplier documents expire in the next 30 days.", "link": "/partners/compliance"}
    return {"answer": "Expiring within 30 days: " + "; ".join(f"{d['organization']} — {d['type']} on {d['expires']:%d %b}" for d in rows[:8]) + ".", "link": "/partners/compliance"}


def _ai_late_suppliers(ctx, q):
    rows = []
    for r in Relationship.objects.filter(organization=ctx.organization, supplier__isnull=False, status="active").select_related("external", "supplier")[:200]:
        m = quality.measured(r, 90)
        if m.get("on_time_pct") is not None:
            rows.append((float(m["on_time_pct"]), str(r.external), m.get("spend") or 0))
    if not rows:
        return {"answer": "Not enough delivery data yet to rank suppliers.", "link": "/partners/performance"}
    rows.sort()
    return {"answer": "Lowest on-time delivery (90 days, from goods receipts): " + "; ".join(f"{n} {p:.0f}% on time, spend ₹{s:,.0f}" for p, n, s in rows[:6]) + ".",
            "link": "/partners/performance"}


def _ai_declining(ctx, q):
    out = []
    for r in Relationship.objects.filter(organization=ctx.organization, status="active", kind__in=Relationship.PARTNER_KINDS).select_related("external")[:200]:
        cards = list(r.scorecards.order_by("-created_at")[:2])
        if len(cards) == 2 and cards[0].overall is not None and cards[1].overall is not None and cards[0].overall < cards[1].overall - 5:
            out.append(f"{r.external} {cards[1].overall} → {cards[0].overall}")
    return {"answer": ("Declining partner scorecards: " + "; ".join(out[:8]) + ".") if out else "No partner scorecard dropped more than 5 points between the last two reviews.",
            "link": "/partners/performance"}


def _ai_onboarding(ctx, q):
    from .models import OnboardingCase

    rows = []
    for c in OnboardingCase.objects.filter(organization=ctx.organization, status="open").select_related("relationship__external")[:50]:
        rd = core.readiness(c.relationship)
        gaps = rd["open_items"][:2] + rd["checks"][:1] + rd["documents"][:1]
        rows.append(f"{c.relationship.external}: {', '.join(gaps) or 'ready to submit'}")
    return {"answer": ("Onboarding gaps — " + "; ".join(rows[:8]) + ".") if rows else "No onboarding in progress.", "link": "/partners/onboarding"}


def _ai_concentration(ctx, q):
    rows = quality.concentration(ctx.organization)
    if not rows:
        return {"answer": "No spend or shipment data to measure dependency yet.", "link": "/partners/analytics"}
    return {"answer": "Highest dependency: " + "; ".join(f"{x['area']}: {x['top']} {x['share_pct']}%" for x in rows[:5]) + ".", "link": "/partners/analytics"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("rel_docs", "Expiring partner / supplier documents", "partners.compliance.view", ("documents expire", "expiring documents", "licence expir"), _ai_expiring),
    ai_mod.Tool("rel_late", "Suppliers with late-delivery risk", "partners.performance.view", ("late-delivery", "late delivery", "low reliability", "high spend and low"), _ai_late_suppliers),
    ai_mod.Tool("rel_declining", "Partners with declining performance", "partners.performance.view", ("declining performance", "partners declining", "worse"), _ai_declining),
    ai_mod.Tool("rel_onboarding", "Onboarding gaps", "partners.onboarding.view", ("onboarding gap", "stuck in onboarding", "onboarding"), _ai_onboarding),
    ai_mod.Tool("rel_concentration", "Partner / supplier dependency", "partners.analytics.view", ("dependency", "dependent on", "concentration"), _ai_concentration),
]


@alerts_mod.detector("partners.documents", category="risk", source="Partners & Suppliers", permission="partners.compliance.view")
def _docs(org):
    rows = [d for d in core.document_expiry(org) if d["days_left"] <= 30]
    if not rows:
        return []
    expired = sum(1 for d in rows if d["days_left"] < 0)
    return [alerts_mod.Found("docs", "high" if expired else "medium", f"{len(rows)} partner / supplier documents expired or expiring", detail=f"{expired} already expired",
                             link="/partners/compliance", action="Request renewals; review whether activity should be restricted.", metric=Decimal(len(rows)))]


@alerts_mod.detector("partners.flags", category="risk", source="Partners & Suppliers", permission="partners.risk.view")
def _flags(org):
    n = RelationshipFlag.objects.filter(organization=org, status="open").count()
    if not n:
        return []
    return [alerts_mod.Found("flags", "medium", f"{n} relationship anomalies to review", link="/partners/risk", action="Investigate; flags are patterns, not findings.",
                             metric=Decimal(n), risk=True)]



@alerts_mod.detector("partners.missing_documents", category="risk", source="Partners & Suppliers", permission="partners.compliance.view")
def _missing_docs(org):
    from . import extras
    rows = extras.missing_documents(org)
    if not rows:
        return []
    return [alerts_mod.Found("missing", "high", f"{len(rows)} active relationships are missing a required document",
                             detail=", ".join(r["relationship"] for r in rows[:5]), link="/partners/compliance",
                             action="Collect and verify the documents; restrict the relationship if the rule requires it.", metric=Decimal(len(rows)))]

"""
The governed semantic layer. One business fact → one calculation, used by Home's Business Pulse, KPI cards, dashboards,
reports, alerts, forecasts, scenarios and AI alike (it *is* `apps.workspace.pulse.METRICS`, extended here — there is no
second set of formulas inside dashboards).

Every measure declares who may see it. Row-level security is the source module's own: measures over projects, risks,
contracts, audit findings and purchase orders read through that module's visibility rules (registers / scopes), so a
department-scoped manager gets their slice and a person without access gets nothing — through the UI, exports, the
API, schedules and AI. Platform-wide measures (GTV, Click revenue …) need an organization-wide grant.

Money is never blended. Gross transaction value ≠ Click revenue ≠ commission ≠ platform fees ≠ partner earnings; each is
its own measure from Finance's transaction breakdown (Finance stays the accounting authority).
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from apps.core.api.exceptions import DomainError
from apps.workspace import periods as periods_mod
from apps.workspace import pulse
from apps.workspace.pulse import Metric, _count, _sum

ZERO = Decimal("0")


def _breakdown(field, note):
    def run(ctx, p, unit):
        from apps.finance.models import TransactionBreakdown

        out = _sum(TransactionBreakdown.objects.filter(organization=ctx.organization).exclude(kind="stored_value"), "occurred_at", p, value_field=field)
        out["note"] = note
        return out

    return run


def _regq(ctx, module, kind):
    """A source module's register queryset for this person (its own visibility rules), or None without access."""
    from importlib import import_module

    reg = import_module(f"apps.{module}.regs").REGISTRY
    try:
        return reg.qs(ctx, reg.kind(kind))
    except DomainError:
        return None


def _none():
    return {"value": None, "previous": None, "series": [], "note": "No access to the underlying records."}


def projects_active(ctx, p, unit):
    from apps.projects.core import visible_projects

    qs = visible_projects(ctx)
    n = qs.filter(status__in=["approved", "planned", "active", "at_risk", "blocked", "on_hold"]).count()
    return {"value": n, "previous": None, "series": [], "note": "Projects you can see that are approved and not yet closed."}


def projects_at_risk(ctx, p, unit):
    from apps.projects.core import visible_projects

    qs = visible_projects(ctx)
    n = qs.filter(Q(status__in=["at_risk", "blocked"]) | Q(status="active", ends_on__lt=timezone.localdate())).count()
    return {"value": n, "previous": None, "series": [], "note": "At risk, blocked, or active past the planned end date."}


def high_risks(ctx, p, unit):
    qs = _regq(ctx, "grc", "risks")
    if qs is None:
        return _none()
    n = qs.filter(residual_level__in=["high", "critical", "very_high"]).exclude(status="closed").count()
    return {"value": n, "previous": None, "series": [], "note": "Open risks rated high or critical after controls (Risk owns the rating)."}


def audit_findings_open(ctx, p, unit):
    qs = _regq(ctx, "assurance", "findings")
    if qs is None:
        return _none()
    from apps.assurance.core import OPEN_FINDING

    new = _count(qs, "created_at", p)
    return {**new, "value": qs.filter(status__in=OPEN_FINDING).count(), "previous": None, "note": f"{new['value']} raised in the period."}


def audit_actions_overdue(ctx, p, unit):
    qs = _regq(ctx, "assurance", "actions")
    if qs is None:
        return _none()
    return {"value": qs.filter(status="overdue").count(), "previous": None, "series": []}


def contracts_expiring(ctx, p, unit):
    from apps.legal.core import visible_contracts

    today = timezone.localdate()
    n = visible_contracts(ctx).filter(ends_on__gte=today, ends_on__lte=today + timedelta(days=90)).exclude(
        status__in=["expired", "terminated", "archived", "superseded"]).count()
    return {"value": n, "previous": None, "series": [], "note": "Contracts you can see ending in the next 90 days."}


def po_spend(ctx, p, unit):
    from apps.procurement.models import PurchaseOrder

    scope = ctx.scope("procurement.order.view")
    qs = PurchaseOrder.objects.filter(organization=ctx.organization).exclude(status__in=["draft", "pending_approval", "cancelled", "rejected"])
    qs = qs.filter(scope.q(unit="org_unit", department="department", organization=None))
    out = _sum(qs, "created_at", p, value_field="total")
    out["note"] = "Committed purchase-order value (approved and later). Finance records the actual spend."
    return out


def campaign_spend(ctx, p, unit):
    from apps.marketing.models import Campaign

    qs = Campaign.objects.filter(organization=ctx.organization).exclude(status__in=["draft", "cancelled"])
    out = _sum(qs, "starts_at", p, value_field="spent")
    out["note"] = "Spend reported by Marketing for campaigns starting in the period; Finance is the accounting authority."
    return out


def at_risk_customers(ctx, p, unit):
    from apps.crm.models import CustomerHealth

    n = CustomerHealth.objects.filter(organization=ctx.organization, band="at_risk").count()
    return {"value": n, "previous": None, "series": [], "note": "Customers in the CRM 'at risk' health band (CRM scoring definition)."}


def stock_units(ctx, p, unit):
    from apps.inventory.models import StockBalance

    v = StockBalance.objects.filter(organization=ctx.organization, state="available").aggregate(s=Sum("quantity"))["s"] or ZERO
    return {"value": str(v.quantize(Decimal("0.01"))), "previous": None, "series": [], "note": "Available units across warehouses (Inventory is the source)."}


def shipments(ctx, p, unit):
    from apps.supplychain.models import Shipment

    return _count(Shipment.objects.filter(organization=ctx.organization), "created_at", p)


BI_METRICS = (
    Metric("commission", "Commission", ("finance.overview.view", "finance.commission.view"), _breakdown("commission", "Commission Click earned on partner sales."),
           "money", "/finance/platform", "Finance", description="Commission only — not GTV, not Click revenue in total."),
    Metric("platform_fees", "Platform fees", ("finance.overview.view",), _breakdown("platform_fee", "Platform fees charged to partners."), "money",
           "/finance/platform", "Finance"),
    Metric("partner_earnings", "Partner earnings", ("finance.overview.view", "finance.settlement.view"),
           _breakdown("partner_share", "What partners earned from transactions (owed to partners — not Click revenue)."), "money", "/finance/settlements",
           "Finance", description="Partner earnings ≠ Click revenue."),
    Metric("gateway_costs", "Payment gateway costs", ("finance.overview.view",), _breakdown("gateway_fee", "Gateway fees on platform payments."), "money",
           "/finance/platform", "Finance", good_when="down"),
    Metric("click_discounts", "Click-funded discounts", ("finance.overview.view",), _breakdown("discount_click", "Discounts Click paid for."), "money",
           "/finance/platform", "Finance", good_when="down"),
    Metric("tax_collected", "Taxes collected", ("finance.overview.view", "finance.tax.view"), _breakdown("tax_collected", "Tax collected on transactions."),
           "money", "/finance/platform", "Finance"),
    Metric("projects_active", "Active projects", ("projects.project.view",), projects_active, drill="/projects/list", source="Projects", org_wide=False,
           point_in_time=True),
    Metric("projects_at_risk", "Projects at risk", ("projects.project.view",), projects_at_risk, drill="/projects/list?status=at_risk", source="Projects",
           org_wide=False, point_in_time=True, good_when="down"),
    Metric("high_risks", "High & critical risks", ("risk.risk.view",), high_risks, drill="/risk/risks", source="Risk", org_wide=False, point_in_time=True,
           good_when="down"),
    Metric("audit_findings_open", "Open audit findings", ("assurance.finding.view",), audit_findings_open, drill="/assurance/findings", source="Audit",
           org_wide=False, point_in_time=True, good_when="down"),
    Metric("audit_actions_overdue", "Overdue audit actions", ("assurance.action.view",), audit_actions_overdue, drill="/assurance/actions?status=overdue",
           source="Audit", org_wide=False, point_in_time=True, good_when="down"),
    Metric("contracts_expiring", "Contracts expiring (90 days)", ("legal.contract.view",), contracts_expiring, drill="/legal/contracts", source="Legal",
           org_wide=False, point_in_time=True),
    Metric("po_spend", "Purchase-order commitments", ("procurement.order.view",), po_spend, "money", "/procurement/orders", "Procurement", org_wide=False),
    Metric("campaign_spend", "Campaign spend (reported)", ("marketing.campaign.view",), campaign_spend, "money", "/marketing/campaigns", "Marketing"),
    Metric("at_risk_customers", "Customers at risk", ("crm.customer.view",), at_risk_customers, drill="/crm/customers", source="CRM", point_in_time=True,
           good_when="down"),
    Metric("stock_units", "Available stock (units)", ("inventory.stock.view",), stock_units, drill="/inventory/stock", source="Inventory", point_in_time=True),
    Metric("shipments", "Shipments", ("supply_chain.shipment.view",), shipments, drill="/supply-chain/shipments", source="Supply chain"),
)
for _m in BI_METRICS:
    pulse.METRICS.setdefault(_m.key, _m)

DOMAIN_OF = {"gmv": "finance", "click_revenue": "finance", "commission": "finance", "platform_fees": "finance", "partner_earnings": "finance",
             "gateway_costs": "finance", "click_discounts": "finance", "tax_collected": "finance", "refunds": "finance", "failed_payments": "finance",
             "expenses": "finance", "orders": "operations", "bookings": "operations", "rides": "operations", "operational_issues": "operations",
             "customers": "customer", "at_risk_customers": "customer", "partners": "partners", "partner_apps": "partners", "open_tickets": "support",
             "headcount": "hr", "projects_active": "projects", "projects_at_risk": "projects", "high_risks": "risk", "audit_findings_open": "audit",
             "audit_actions_overdue": "audit", "contracts_expiring": "compliance", "po_spend": "procurement", "campaign_spend": "marketing",
             "stock_units": "inventory", "shipments": "supply_chain", "approvals": "executive"}
PERSONAL = {"approvals"}  # per-person by definition; never a governed organizational KPI


def measures() -> dict[str, Metric]:
    return {k: m for k, m in pulse.METRICS.items() if k not in PERSONAL}


def measure(key: str) -> Metric:
    m = measures().get(key)
    if m is None:
        raise DomainError("Unknown metric.", code="not_found", status_code=404)
    return m


def can_see(ctx, key: str) -> bool:
    m = measures().get(key)
    return bool(m and pulse.allowed(ctx, m))


def period(key: str | None, start=None, end=None):
    return periods_mod.resolve(key or "last_30_days", start=start, end=end)


def compute(ctx, key: str, per) -> dict:
    """Live calculation as this person (row-level security applies). Raises not_found without access — the caller can't
    tell a hidden metric from a missing one."""
    m = measure(key)
    if not pulse.allowed(ctx, m):
        raise DomainError("Not found.", code="not_found", status_code=404)
    r = pulse.compute(ctx, [key], per)
    return r[0] if r else {"key": key, "value": None, "error": "Couldn’t load this figure."}


def options(ctx=None):
    out = []
    for k, m in sorted(measures().items(), key=lambda kv: kv[1].label):
        out.append((k, f"{m.label} · {m.source or DOMAIN_OF.get(k, '')}"))
    return out


def snapshotable(key: str) -> bool:
    """Only platform-wide measures are materialized: a scoped measure computed once by a service identity would leak the
    organization-wide total to department-scoped readers, so those are always computed live for the reader."""
    m = measures().get(key)
    return bool(m and m.org_wide and not m.point_in_time)


def describe(key: str) -> dict:
    m = measure(key)
    return {"key": key, "label": m.label, "format": m.fmt, "source": m.source, "drill": m.drill, "description": m.description,
            "platform_wide": m.org_wide, "point_in_time": m.point_in_time, "good_when": m.good_when, "permissions": list(m.permissions),
            "domain": DOMAIN_OF.get(key, "platform")}


def now():
    return timezone.now()

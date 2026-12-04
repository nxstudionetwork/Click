"""Sales & Commerce in global search, Business AI and alerts. Search results respect the same scopes as the lists; AI
answers are recommendations with their reasons and never approve, discount or change prices."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core, insight
from .models import AfterSalesRequest, CommercialFlag, Lead, Opportunity, Quote, SalesOrder


def _s_leads(ctx, q, n):
    qs = core.scoped(ctx, Lead.objects.filter(organization=ctx.organization), "sales.lead.view").filter(
        Q(number__iexact=q) | Q(name__icontains=q) | Q(company__icontains=q))
    return [{"id": str(x.pk), "title": f"{x.company or x.name} ({x.number})", "subtitle": f"Lead · {x.get_status_display()}", "path": f"/sales/leads?open={x.pk}"}
            for x in qs[:n]]


def _s_opps(ctx, q, n):
    qs = core.scoped(ctx, Opportunity.objects.filter(organization=ctx.organization), "sales.opportunity.view").filter(
        Q(number__iexact=q) | Q(name__icontains=q)).select_related("stage")
    return [{"id": str(o.pk), "title": f"{o.name} ({o.number})", "subtitle": f"Opportunity · {o.stage.name} · ₹{o.amount}", "path": f"/sales/opportunities?open={o.pk}"}
            for o in qs[:n]]


def _s_quotes(ctx, q, n):
    qs = core.scoped(ctx, Quote.objects.filter(organization=ctx.organization), "sales.quote.view").filter(Q(number__iexact=q) | Q(customer_name__icontains=q))
    return [{"id": str(x.pk), "title": f"{x.number} v{x.version} · {x.customer_name}", "subtitle": f"Quote · {x.get_status_display()} · ₹{x.total}",
             "path": f"/sales/quotes?open={x.pk}"} for x in qs[:n]]


def _s_orders(ctx, q, n):
    qs = core.scoped(ctx, SalesOrder.objects.filter(organization=ctx.organization), "sales.order.view").filter(
        Q(number__iexact=q) | Q(account__external__legal_name__icontains=q)).select_related("account__external")
    return [{"id": str(o.pk), "title": f"{o.number} · {o.account.external.legal_name}", "subtitle": f"Sales order · {o.status} · ₹{o.total}",
             "path": f"/sales/orders?open={o.pk}"} for o in qs[:n]]


for _p in (search_mod.Provider("sales_lead", "Leads", "sales.lead.view", _s_leads),
           search_mod.Provider("sales_opportunity", "Opportunities", "sales.opportunity.view", _s_opps),
           search_mod.Provider("sales_quote", "Quotes", "sales.quote.view", _s_quotes),
           search_mod.Provider("sales_order", "Sales orders", "sales.order.view", _s_orders)):
    search_mod.PROVIDERS[_p.type] = _p


def _ai_at_risk(ctx, q):
    days = core.settings_for(ctx.organization)["stale_opportunity_days"]
    qs = core.scoped(ctx, Opportunity.objects.filter(organization=ctx.organization, status="open"), "sales.opportunity.view").filter(
        Q(stage_changed_at__lt=timezone.now() - timedelta(days=days)) | Q(expected_close__lt=timezone.localdate())).order_by("-amount")
    rows = list(qs[:8])
    if not rows:
        return {"answer": "No open opportunities look stalled or overdue.", "link": "/sales/opportunities"}
    why = lambda o: "past expected close" if o.expected_close and o.expected_close < timezone.localdate() else f"no stage change in {days}+ days"  # noqa: E731
    return {"answer": "Deals at risk: " + "; ".join(f"{o.name} ₹{o.amount} ({why(o)})" for o in rows) + ". Suggested: schedule a next step or update the close date.",
            "link": "/sales/opportunities?stale=1"}


def _ai_followups(ctx, q):
    hrs = core.settings_for(ctx.organization)["lead_response_hours"]
    qs = core.scoped(ctx, Lead.objects.filter(organization=ctx.organization, status="new", created_at__lt=timezone.now() - timedelta(hours=hrs)),
                     "sales.lead.view").order_by("-score")
    rows = list(qs[:8])
    if not rows:
        return {"answer": "Every new lead was contacted within the response time.", "link": "/sales/leads"}
    return {"answer": "Contact first (highest score): " + "; ".join(f"{x.company or x.name} (score {x.score})" for x in rows) + ".", "link": "/sales/leads?status=new"}


def _ai_economics(ctx, q):
    m = insight.marketplace(ctx.organization, {"days": 30})
    t = m["totals"]
    if not m["transactions"]:
        return {"answer": "No marketplace transactions were recorded by Finance in the last 30 days.", "link": "/sales/marketplace"}
    return {"answer": f"Last 30 days: customers paid ₹{t['gross']}; partners earned ₹{t['partner_share']}; Click revenue ₹{t['click_revenue']} "
                      f"(commission ₹{t['commission']}, fees ₹{t['platform_fee']}); take rate {m['take_rate_pct']}%. GTV is not Click revenue.",
            "link": "/sales/marketplace"}


def _ai_discounts(ctx, q):
    pend = Quote.objects.filter(organization=ctx.organization, status="pending_approval").aggregate(v=Sum("discount_total"))["v"] or 0
    high = Quote.objects.filter(organization=ctx.organization, max_discount_pct__gte=20, created_at__gte=timezone.now() - timedelta(days=30)).count()
    return {"answer": f"Quote discounts awaiting approval: ₹{pend}. Quotes with ≥ 20% discount in the last 30 days: {high}.", "link": "/sales/quotes?status=pending_approval"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("sales_at_risk", "Deals at risk", "sales.opportunity.view", ("deals at risk", "stalled", "pipeline risk", "opportunities at risk"), _ai_at_risk),
    ai_mod.Tool("sales_followups", "Leads to contact", "sales.lead.view", ("follow up", "follow-up", "leads to contact", "uncontacted"), _ai_followups),
    ai_mod.Tool("sales_economics", "Marketplace economics", "sales.marketplace.view", ("gtv", "take rate", "click revenue", "partner earnings", "commission"), _ai_economics),
    ai_mod.Tool("sales_discounts", "Discount leakage", "sales.quote.view", ("discount leakage", "discounts", "quote discount"), _ai_discounts),
]


@alerts_mod.detector("sales.refunds", category="finance", source="Sales & Commerce", permission="sales.aftersales.view")
def _refunds(org):
    pend = AfterSalesRequest.objects.filter(organization=org, status="approved", updated_at__lt=timezone.now() - timedelta(hours=48))
    n = pend.count()
    if not n:
        return []
    return [alerts_mod.Found("refunds", "medium", f"{n} approved refund requests not completed by Finance after 48 h", link="/sales/after-sales?status=approved",
                             action="Finance: execute and record the reference.", metric=Decimal(n))]


@alerts_mod.detector("sales.flags", category="risk", source="Sales & Commerce", permission="sales.risk.view")
def _flags(org):
    n = CommercialFlag.objects.filter(organization=org, status="open").count()
    if not n:
        return []
    return [alerts_mod.Found("flags", "medium", f"{n} commercial risk patterns to review", link="/sales/risk", action="Investigate; a flag is a signal, not a finding.",
                             metric=Decimal(n), risk=True)]

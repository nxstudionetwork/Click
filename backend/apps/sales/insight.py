"""Sales & Commerce read models: marketplace economics (from Finance's TransactionBreakdown — never recomputed from order
totals), commission simulator (from Finance's PartnerAgreement), pipeline forecast (labelled as forecast), targets vs
actual, analytics and the commercial customer view. All aggregation happens in the database."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db.models import Avg, Count, F, Max, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from .core import HUNDRED, ZERO, q2, scoped
from .models import Account, AfterSalesRequest, CommercialFlag, Lead, Opportunity, Promotion, Quote, SalesOrder, Subscription, Target

MONEY_FIELDS = ("gross", "merchandise", "discount_partner", "discount_click", "tax_collected", "delivery_fee", "commission", "platform_fee", "fee_tax",
                "gateway_fee", "partner_share", "click_revenue", "click_net")


def _period(params):
    today = timezone.localdate()
    try:
        days = max(1, min(int(params.get("days") or 30), 730))
    except ValueError:
        days = 30
    return today - timedelta(days=days - 1), today


def marketplace(org, params) -> dict:
    """Transaction value ≠ partner earnings ≠ Click revenue ≠ commission ≠ fees ≠ profit — each is its own column."""
    from apps.finance.models import TransactionBreakdown

    start, end = _period(params)
    qs = TransactionBreakdown.objects.filter(organization=org, occurred_at__date__gte=start, occurred_at__date__lte=end).exclude(kind="stored_value")
    if pid := params.get("partner_id"):
        qs = qs.filter(partner_id=pid)
    agg = {f: Sum(f) for f in MONEY_FIELDS}
    tot = qs.aggregate(n=Count("pk", filter=Q(kind="sale")), refunds=Count("pk", filter=Q(kind="refund")), **agg)
    by_model = [{"commercial_model": r["commercial_model"], "transactions": r["n"], **{f: r[f] or ZERO for f in MONEY_FIELDS}}
                for r in qs.values("commercial_model").annotate(n=Count("pk"), **agg).order_by("-gross")]
    by_partner = [{"partner_id": str(r["partner_id"]) if r["partner_id"] else None, "store": r["store_name"], "transactions": r["n"],
                   "gross": r["gross"] or ZERO, "partner_share": r["partner_share"] or ZERO, "commission": r["commission"] or ZERO,
                   "platform_fee": r["platform_fee"] or ZERO, "click_revenue": r["click_revenue"] or ZERO}
                  for r in qs.values("partner_id", "store_name").annotate(n=Count("pk"), gross=Sum("gross"), partner_share=Sum("partner_share"),
                                                                          commission=Sum("commission"), platform_fee=Sum("platform_fee"),
                                                                          click_revenue=Sum("click_revenue")).order_by("-gross")[:25]]
    unsettled = qs.filter(settlement_status="unsettled").aggregate(v=Sum("partner_share"))["v"] or ZERO
    t = {f: tot[f] or ZERO for f in MONEY_FIELDS}
    return {"period": {"from": start, "to": end}, "transactions": tot["n"] or 0, "refunds": tot["refunds"] or 0, "totals": t,
            "lines": [
                {"key": "gtv", "label": "Transaction value (what customers paid)", "value": t["gross"], "is_revenue": False},
                {"key": "partner_share", "label": "Partner / seller earnings", "value": t["partner_share"], "is_revenue": False},
                {"key": "commission", "label": "Commission (Click)", "value": t["commission"], "is_revenue": True},
                {"key": "platform_fee", "label": "Platform & service fees (Click)", "value": t["platform_fee"], "is_revenue": True},
                {"key": "click_revenue", "label": "Click revenue (all Click earnings)", "value": t["click_revenue"], "is_revenue": True},
                {"key": "tax", "label": "Tax collected (owed to government)", "value": t["tax_collected"] + t["fee_tax"], "is_revenue": False},
                {"key": "gateway", "label": "Payment gateway cost", "value": t["gateway_fee"], "is_revenue": False},
                {"key": "click_discount", "label": "Discounts funded by Click", "value": t["discount_click"], "is_revenue": False},
                {"key": "partner_discount", "label": "Discounts funded by partners", "value": t["discount_partner"], "is_revenue": False},
                {"key": "click_net", "label": "Click net (revenue − gateway − Click-funded discounts / refunds)", "value": t["click_net"], "is_revenue": False},
                {"key": "unsettled", "label": "Owed to partners, not yet settled", "value": unsettled, "is_revenue": False}],
            "take_rate_pct": q2(t["click_revenue"] * HUNDRED / t["gross"]) if t["gross"] else None,
            "by_model": by_model, "by_partner": by_partner,
            "source": "Finance · transaction breakdowns (posted per payment, using the partner agreement in force)"}


def commission_simulator(org, *, partner_id=None, amount=Decimal("0"), delivery_fee=Decimal("0"), discount=Decimal("0"), discount_funding="partner") -> dict:
    """What a sale of `amount` would split into under the agreement in force. Illustrative — Finance posts the real one."""
    from apps.finance.platform import agreement_for
    from apps.partners.models import Partner

    partner = Partner.objects.filter(pk=partner_id).first() if partner_id else None
    ag = agreement_for(org, partner, timezone.localdate())
    if ag is None:
        return {"agreement": None, "note": "No active partner agreement (Finance → Partner agreements)."}
    net = amount - discount
    commission = q2(net * ag.commission_pct / HUNDRED)
    platform = q2(net * ag.platform_fee_pct / HUNDRED) + ag.fixed_fee
    fee_tax = q2((commission + platform) * ag.tax_on_fees_pct / HUNDRED)
    click_disc = discount if discount_funding == "click" else (q2(discount * ag.promo_click_share_pct / HUNDRED) if discount_funding == "shared" else ZERO)
    partner_share = net - commission - platform - fee_tax + click_disc + (delivery_fee if ag.delivery_fee_to == "partner" else ZERO)
    click_rev = commission + platform + (delivery_fee if ag.delivery_fee_to == "click" else ZERO)
    return {"agreement": {"code": ag.code, "version": ag.version, "commission_pct": ag.commission_pct, "platform_fee_pct": ag.platform_fee_pct,
                          "fixed_fee": ag.fixed_fee, "tax_on_fees_pct": ag.tax_on_fees_pct, "delivery_fee_to": ag.delivery_fee_to,
                          "refund_responsibility": ag.refund_responsibility, "commercial_model": ag.commercial_model},
            "customer_pays": amount - discount + delivery_fee, "commission": commission, "platform_fee": platform, "fee_tax": fee_tax,
            "discount_by_click": click_disc, "discount_by_partner": discount - click_disc, "partner_earnings": partner_share, "click_revenue": click_rev,
            "note": "Illustration from the agreement in force. Taxes on goods, gateway cost and settlement timing are handled by Finance."}


def forecast(ctx, params) -> dict:
    """Weighted pipeline by expected close month (amount × stage probability). Labelled forecast — not actual revenue."""
    opps = scoped(ctx, Opportunity.objects.filter(organization=ctx.organization, status="open", expected_close__isnull=False), "sales.opportunity.view")
    rows = (opps.annotate(m=TruncMonth("expected_close")).values("m")
            .annotate(n=Count("pk"), pipeline=Sum("amount"), weighted=Sum(F("amount") * F("probability") / 100)).order_by("m"))
    commit = opps.filter(probability__gte=70).aggregate(v=Sum("amount"))["v"] or ZERO
    overdue = opps.filter(expected_close__lt=timezone.localdate()).aggregate(n=Count("pk"), v=Sum("amount"))
    return {"label": "Forecast (weighted pipeline) — not actual revenue",
            "months": [{"month": r["m"], "opportunities": r["n"], "pipeline": r["pipeline"] or ZERO, "weighted": q2(r["weighted"] or 0)} for r in rows],
            "commit": commit, "past_close_date": {"count": overdue["n"] or 0, "value": overdue["v"] or ZERO},
            "method": "Σ amount × stage probability, grouped by expected close month; commit = opportunities at ≥ 70% probability."}


def target_actual(t: Target) -> Decimal | None:
    org = t.organization
    if t.metric == "bookings":
        qs = Opportunity.objects.filter(organization=org, status="won", closed_at__date__gte=t.period_start, closed_at__date__lte=t.period_end)
        if t.owner_id:
            qs = qs.filter(owner_id=t.owner_id)
        if t.territory_id:
            qs = qs.filter(territory_id=t.territory_id)
        return qs.aggregate(v=Sum("amount"))["v"] or ZERO
    if t.metric == "orders":
        qs = SalesOrder.objects.filter(organization=org, created_at__date__gte=t.period_start, created_at__date__lte=t.period_end).exclude(status="cancelled")
        if t.owner_id:
            qs = qs.filter(owner_id=t.owner_id)
        if t.territory_id:
            qs = qs.filter(territory_id=t.territory_id)
        return qs.aggregate(v=Sum("total"))["v"] or ZERO
    if t.metric == "new_accounts":
        qs = Account.objects.filter(organization=org, created_at__date__gte=t.period_start, created_at__date__lte=t.period_end)
        if t.owner_id:
            qs = qs.filter(owner_id=t.owner_id)
        return Decimal(qs.count())
    from apps.finance.models import TransactionBreakdown

    if t.owner_id or t.territory_id:
        return None  # marketplace money isn't attributed to a salesperson / territory — shown as "not attributable"
    v = TransactionBreakdown.objects.filter(organization=org, occurred_at__date__gte=t.period_start, occurred_at__date__lte=t.period_end).exclude(
        kind="stored_value").aggregate(v=Sum("gross" if t.metric == "gtv" else "click_revenue"))["v"]
    return v or ZERO


def analytics(ctx, params) -> dict:
    org = ctx.organization
    start, end = _period(params)
    leads = scoped(ctx, Lead.objects.filter(organization=org, created_at__date__gte=start), "sales.lead.view")
    opps = scoped(ctx, Opportunity.objects.filter(organization=org), "sales.opportunity.view")
    closed = opps.filter(closed_at__date__gte=start, closed_at__date__lte=end)
    won, lost = closed.filter(status="won"), closed.filter(status="lost")
    quotes = Quote.objects.filter(organization=org, created_at__date__gte=start)
    sent = quotes.filter(status__in=["sent", "accepted", "rejected", "converted"]).count()
    accepted = quotes.filter(status__in=["accepted", "converted"]).count()
    cyc = [((o.closed_at.date() - o.created_at.date()).days) for o in won.only("closed_at", "created_at")[:2000]]
    by_source = list(leads.values("source").annotate(n=Count("pk"), converted=Count("pk", filter=Q(status="converted"))).order_by("-n"))
    lost_reasons = list(lost.exclude(lost_reason="").values("lost_reason").annotate(n=Count("pk")).order_by("-n")[:8])
    out = {"period": {"from": start, "to": end},
           "sales": {"leads": leads.count(), "converted": leads.filter(status="converted").count(), "won": won.count(), "lost": lost.count(),
                     "won_value": won.aggregate(v=Sum("amount"))["v"] or ZERO,
                     "win_rate_pct": q2(Decimal(won.count()) * HUNDRED / (won.count() + lost.count())) if (won.count() + lost.count()) else None,
                     "avg_deal": q2(won.aggregate(v=Avg("amount"))["v"] or 0) if won.exists() else None,
                     "avg_cycle_days": round(sum(cyc) / len(cyc), 1) if cyc else None,
                     "quote_acceptance_pct": q2(Decimal(accepted) * HUNDRED / sent) if sent else None,
                     "by_source": by_source, "lost_reasons": lost_reasons}}
    if ctx.has("operations.order.view") or ctx.has("sales.marketplace.view"):
        from apps.orders.models import Order, ReturnRequest

        o = Order.objects.filter(created_at__date__gte=start, created_at__date__lte=end)
        agg = o.aggregate(n=Count("pk"), gmv=Sum("total"), cancelled=Count("pk", filter=Q(status="cancelled")), delivered=Count("pk", filter=Q(status="delivered")),
                          discount=Sum("discount"))
        repeat = o.values("customer_id").annotate(n=Count("pk")).filter(n__gte=2).count()
        buyers = o.values("customer_id").distinct().count()
        returns = ReturnRequest.objects.filter(created_at__date__gte=start, created_at__date__lte=end).count()
        out["commerce"] = {"orders": agg["n"] or 0, "order_value": agg["gmv"] or ZERO, "avg_order_value": q2((agg["gmv"] or 0) / agg["n"]) if agg["n"] else None,
                           "cancellation_pct": q2(Decimal(agg["cancelled"]) * HUNDRED / agg["n"]) if agg["n"] else None,
                           "returns": returns, "discount_given": agg["discount"] or ZERO, "buyers": buyers,
                           "repeat_buyer_pct": q2(Decimal(repeat) * HUNDRED / buyers) if buyers else None,
                           "by_channel_note": "Customer app orders; B2B / assisted sales are in Sales orders.",
                           "top_stores": [{"store": r["store__name"], "orders": r["n"], "value": r["v"]} for r in
                                          o.values("store__name").annotate(n=Count("pk"), v=Sum("total")).order_by("-v")[:10]]}
    so = SalesOrder.objects.filter(organization=org, created_at__date__gte=start).exclude(status="cancelled")
    out["b2b"] = {"orders": so.count(), "value": so.aggregate(v=Sum("total"))["v"] or ZERO,
                  "by_channel": [{"channel": r["channel"], "orders": r["n"], "value": r["v"]} for r in so.values("channel").annotate(n=Count("pk"), v=Sum("total"))]}
    return out


def home(ctx) -> dict:
    org, now = ctx.organization, timezone.now()
    today = timezone.localdate()
    from .core import settings_for

    stale_days = settings_for(org)["stale_opportunity_days"]
    out: dict = {"cards": [], "attention": []}
    if ctx.has("sales.opportunity.view"):
        opps = scoped(ctx, Opportunity.objects.filter(organization=org), "sales.opportunity.view")
        open_ = opps.filter(status="open")
        a = open_.aggregate(n=Count("pk"), v=Sum("amount"), w=Sum(F("amount") * F("probability") / 100))
        won_m = opps.filter(status="won", closed_at__date__gte=today.replace(day=1)).aggregate(n=Count("pk"), v=Sum("amount"))
        stale = open_.filter(Q(stage_changed_at__lt=now - timedelta(days=stale_days)) | Q(stage_changed_at__isnull=True)).count()
        out["cards"] += [{"key": "pipeline", "label": "Open pipeline", "value": a["v"] or ZERO, "money": True, "sub": f"{a['n']} opportunities"},
                         {"key": "weighted", "label": "Weighted forecast", "value": q2(a["w"] or 0), "money": True, "sub": "forecast, not actual"},
                         {"key": "won", "label": "Won this month", "value": won_m["v"] or ZERO, "money": True, "sub": f"{won_m['n']} deals"}]
        if stale:
            out["attention"].append({"label": f"{stale} opportunities with no stage change in {stale_days}+ days", "link": "/sales/opportunities?stale=1", "tone": "warning"})
        out["stages"] = [{"stage": r["stage__name"], "key": r["stage__key"], "count": r["n"], "value": r["v"] or ZERO}
                         for r in open_.values("stage__name", "stage__key", "stage__sequence").annotate(n=Count("pk"), v=Sum("amount")).order_by("stage__sequence")]
    if ctx.has("sales.lead.view"):
        leads = scoped(ctx, Lead.objects.filter(organization=org), "sales.lead.view")
        new = leads.filter(status="new")
        late = new.filter(created_at__lt=now - timedelta(hours=settings_for(org)["lead_response_hours"])).count()
        out["cards"].append({"key": "leads", "label": "New leads", "value": new.count(), "sub": f"{late} waiting past response time" if late else "all within response time"})
        if late:
            out["attention"].append({"label": f"{late} new leads not contacted in time", "link": "/sales/leads?status=new", "tone": "warning"})
    if ctx.has("sales.quote.view"):
        q = Quote.objects.filter(organization=org)
        pend = q.filter(status="pending_approval").count()
        exp = q.filter(status="sent", valid_until__lte=today + timedelta(days=3), valid_until__gte=today).count()
        out["cards"].append({"key": "quotes", "label": "Quotes out with customers", "value": q.filter(status="sent").count(), "sub": f"{pend} awaiting approval"})
        if exp:
            out["attention"].append({"label": f"{exp} sent quotes expire within 3 days", "link": "/sales/quotes?status=sent", "tone": "info"})
    if ctx.has("sales.marketplace.view"):
        m = marketplace(org, {"days": 30})
        out["marketplace"] = {"gtv": m["totals"]["gross"], "partner_earnings": m["totals"]["partner_share"], "click_revenue": m["totals"]["click_revenue"],
                              "commission": m["totals"]["commission"], "fees": m["totals"]["platform_fee"], "take_rate_pct": m["take_rate_pct"],
                              "transactions": m["transactions"]}
    if ctx.has("sales.aftersales.view"):
        n = AfterSalesRequest.objects.filter(organization=org, status__in=["pending_approval", "approved"]).count()
        if n:
            out["attention"].append({"label": f"{n} cancellation / refund requests open", "link": "/sales/after-sales", "tone": "info"})
    if ctx.has("sales.risk.view"):
        n = CommercialFlag.objects.filter(organization=org, status__in=["open", "investigating"]).count()
        if n:
            out["attention"].append({"label": f"{n} commercial risk flags to review (patterns, not findings)", "link": "/sales/risk", "tone": "warning"})
    if ctx.has("sales.promotion.view"):
        out["promotions_live"] = Promotion.objects.filter(organization=org, status="active").count()
    if ctx.has("sales.subscription.view"):
        s = Subscription.objects.filter(organization=org)
        out["subscriptions"] = {"active": s.filter(status__in=["active", "trial"]).count(), "past_due": s.filter(status="past_due").count(),
                                "renewing_7d": s.filter(status="active", renews_on__lte=today + timedelta(days=7)).count()}
    return out


def customer_commercial(ctx, customer) -> dict:
    """Commercial view of one app customer (Customer / CRM shows the full 360)."""
    from apps.orders.models import Order, ReturnRequest

    o = Order.objects.filter(customer=customer)
    agg = o.exclude(status="cancelled").aggregate(n=Count("pk"), v=Sum("total"), last=Max("created_at"))
    return {"orders": agg["n"] or 0, "lifetime_value": agg["v"] or ZERO, "last_order_at": agg["last"],
            "cancelled": o.filter(status="cancelled").count(), "returns": ReturnRequest.objects.filter(customer=customer).count(),
            "subscriptions": [{"number": s.number, "plan": s.plan.name, "status": s.status} for s in Subscription.objects.filter(customer=customer).select_related("plan")],
            "after_sales": AfterSalesRequest.objects.filter(order__customer=customer).count()}

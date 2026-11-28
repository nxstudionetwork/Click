"""Sales & Commerce API (/api/v1/os/sales/*). Every list is scoped (own / team / unit / organization) by the permission
system; money is returned as exact strings (FinView)."""

from __future__ import annotations

from datetime import timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView, _csv, _page

from . import core, insight
from .models import (CHANNELS, FUNDING, Account, Activity, AfterSalesRequest, CommercialFlag, Fee, Lead, Opportunity, PipelineStage, PriceRule, Promotion,
                     Quote, SalesOrder, SalesPolicy, Subscription, SubscriptionPlan, Target, Territory)

NAV = [
    ("overview", "Overview", [("home", "Sales home", "/sales", None), ("forecast", "Forecast", "/sales/forecast", "sales.forecast.view")]),
    ("sales", "Sales", [("leads", "Leads", "/sales/leads", "sales.lead.view"), ("opps", "Opportunities & pipeline", "/sales/opportunities", "sales.opportunity.view"),
                        ("quotes", "Quotes", "/sales/quotes", "sales.quote.view"), ("orders", "Sales orders", "/sales/orders", "sales.order.view"),
                        ("accounts", "Business accounts", "/sales/accounts", "sales.account.view")]),
    ("commerce", "Commerce", [("pricing", "Pricing & fees", "/sales/pricing", "sales.pricing.view"),
                              ("promotions", "Discounts & promotions", "/sales/promotions", "sales.promotion.view"),
                              ("subscriptions", "Subscriptions", "/sales/subscriptions", "sales.subscription.view")]),
    ("marketplace", "Marketplace", [("marketplace", "Transactions & earnings", "/sales/marketplace", "sales.marketplace.view"),
                                    ("agreements", "Commission agreements (Finance)", "/finance/agreements", "finance.commission.view")]),
    ("after", "After-sales", [("aftersales", "Cancellations, returns & refunds", "/sales/after-sales", "sales.aftersales.view")]),
    ("insight", "Performance", [("targets", "Targets & territories", "/sales/targets", "sales.target.view"),
                                ("analytics", "Analytics", "/sales/analytics", "sales.analytics.view"), ("risk", "Commercial risk", "/sales/risk", "sales.risk.view")]),
    ("admin", "Administration", [("settings", "Pipeline & settings", "/sales/settings", "sales.settings.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _name(u):
    return (u.full_name or u.email) if u else None


def lead_row(x: Lead):
    return {"id": str(x.pk), "number": x.number, "name": x.name, "company": x.company, "email": x.email, "phone": x.phone, "type": x.lead_type,
            "source": x.source, "campaign": x.campaign, "interest": x.interest, "expected_value": x.expected_value, "expected_close": x.expected_close,
            "priority": x.priority, "status": x.status, "status_label": x.get_status_display(), "score": x.score, "score_reasons": x.score_reasons,
            "consent": x.consent_to_contact, "next_action": x.next_action, "owner": _name(x.owner), "owner_id": x.owner_id,
            "territory": x.territory.name if x.territory_id else None, "created_at": x.created_at, "disqualify_reason": x.disqualify_reason}


def opp_row(o: Opportunity):
    return {"id": str(o.pk), "number": o.number, "name": o.name, "account": o.account.external.legal_name if o.account_id else None,
            "account_id": str(o.account_id) if o.account_id else None, "stage": o.stage.key, "stage_label": o.stage.name, "status": o.status,
            "amount": o.amount, "probability": o.probability, "weighted": core.q2(o.amount * o.probability / 100), "expected_close": o.expected_close,
            "owner": _name(o.owner), "territory": o.territory.name if o.territory_id else None, "next_action": o.next_action,
            "commercial_model": o.commercial_model, "competitor": o.competitor, "lost_reason": o.lost_reason, "stage_changed_at": o.stage_changed_at,
            "source": o.source, "products": o.products}


def quote_row(q: Quote):
    return {"id": str(q.pk), "number": q.number, "version": q.version, "customer": q.customer_name, "status": q.status, "status_label": q.get_status_display(),
            "valid_until": q.valid_until, "total": q.total, "subtotal": q.subtotal, "tax_total": q.tax_total, "list_total": q.list_total,
            "discount_total": q.discount_total, "discount_pct": q.max_discount_pct, "discount_funding": q.discount_funding, "commercial_model": q.commercial_model,
            "seller": q.seller_kind, "fulfilment_by": q.fulfilment_by, "owner": _name(q.owner), "approval_id": str(q.approval_id) if q.approval_id else None,
            "opportunity": q.opportunity.number if q.opportunity_id else None, "account_id": str(q.account_id) if q.account_id else None}


def order_row(o: SalesOrder):
    return {"id": str(o.pk), "number": o.number, "account": o.account.external.legal_name, "account_id": str(o.account_id), "status": o.status,
            "channel": o.channel, "commercial_model": o.commercial_model, "seller": o.seller_kind, "fulfilment_by": o.fulfilment_by,
            "inventory_owner": o.inventory_owner, "total": o.total, "subtotal": o.subtotal, "tax_total": o.tax_total, "discount_total": o.discount_total,
            "discount_funding": o.discount_funding, "fulfillment": o.fulfillment.number if o.fulfillment_id else None,
            "fulfillment_status": o.fulfillment.status if o.fulfillment_id else None, "invoice_status": o.invoice.status if o.invoice_id else None,
            "invoice_number": (o.invoice.number or "draft") if o.invoice_id else None, "owner": _name(o.owner), "created_at": o.created_at,
            "quote": o.quote.number if o.quote_id else None, "credit_check": o.credit_check, "cancel_reason": o.cancel_reason}


def account_row(a: Account):
    e = a.external
    return {"id": str(a.pk), "number": a.number, "name": e.legal_name, "org_code": e.code, "external_id": str(e.pk), "city": e.city, "segment": a.segment,
            "status": a.status, "owner": _name(a.owner), "territory": a.territory.name if a.territory_id else None, "credit_limit": a.credit_limit,
            "payment_terms_days": a.payment_terms_days, "purchase_limit": a.purchase_limit}


def _filter_common(qs, p, fields=("status",)):
    for f in fields:
        if v := p.get(f):
            qs = qs.filter(**{f: v})
    if v := p.get("owner"):
        qs = qs.filter(owner_id=v)
    return qs


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        if not any(ctx.has(p) for p in ("sales.lead.view", "sales.opportunity.view", "sales.quote.view", "sales.marketplace.view", "sales.order.view")):
            ctx.require("sales.opportunity.view")
        return Response(insight.home(ctx))


class LookupsView(FinView):
    def get(self, request):
        ctx = self.authz
        if not any(ctx.has(c) for c in ("sales.lead.view", "sales.opportunity.view", "sales.quote.view", "sales.order.view", "sales.pricing.view",
                                        "sales.promotion.view", "sales.subscription.view", "sales.aftersales.view", "sales.target.view")):
            ctx.require("sales.lead.view")
        org = ctx.organization
        from apps.finance.models import TaxRule
        from apps.inventory.models import Warehouse
        from apps.partners.models import Partner

        out = {"stages": [{"key": s.key, "name": s.name, "probability": s.probability, "won": s.is_won, "lost": s.is_lost}
                          for s in PipelineStage.objects.filter(organization=org, is_active=True)],
               "territories": [{"id": str(t.pk), "name": t.name} for t in Territory.objects.filter(organization=org, is_active=True)],
               "tax_rules": [{"id": str(t.pk), "name": f"{t.name} ({t.rate}%)", "rate": t.rate} for t in TaxRule.objects.filter(organization=org, is_active=True, kind__in=["gst", "output", "sales", "vat"])]
               or [{"id": str(t.pk), "name": f"{t.name} ({t.rate}%)", "rate": t.rate} for t in TaxRule.objects.filter(organization=org, is_active=True)],
               "channels": [{"value": k, "label": v} for k, v in CHANNELS], "funding": [{"value": k, "label": v} for k, v in FUNDING],
               "sources": [{"value": s, "label": s.replace("_", " ").capitalize()} for s in Lead.SOURCES],
               "activity_kinds": [{"value": k, "label": v} for k, v in Activity.KINDS],
               "plans": [{"id": str(p.pk), "name": f"{p.name} · ₹{p.price}/{p.interval}"} for p in SubscriptionPlan.objects.filter(organization=org, is_active=True)],
               "promotion_kinds": [{"value": k, "label": v} for k, v in Promotion.KINDS], "price_rule_kinds": [{"value": k, "label": v} for k, v in PriceRule.KINDS]}
        if ctx.has("sales.quote.create") or ctx.has("sales.order.create") or ctx.has("sales.promotion.configure"):
            out["partners"] = [{"id": str(p.pk), "name": p.business_name} for p in Partner.objects.filter(status="active").order_by("business_name")[:300]]
            out["warehouses"] = [{"id": str(w.pk), "name": f"{w.code} · {w.name}"} for w in Warehouse.objects.filter(organization=org, is_active=True)] \
                if hasattr(Warehouse, "is_active") else [{"id": str(w.pk), "name": f"{w.code} · {w.name}"} for w in Warehouse.objects.filter(organization=org)]
            out["accounts"] = [{"id": str(a.pk), "name": a.external.legal_name} for a in Account.objects.filter(organization=org, status="active").select_related("external")[:500]]
        return Response(out)


# ---------------------------------------------------------------------------------------------------------------------
class LeadsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.lead.view")
        p = request.query_params
        qs = core.scoped(ctx, Lead.objects.filter(organization=ctx.organization), "sales.lead.view").select_related("owner", "territory")
        qs = _filter_common(qs, p, ("status", "source", "priority"))
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(name__icontains=q) | Q(company__icontains=q) | Q(number__iexact=q) | Q(email__iexact=q) | Q(phone__icontains=q))
        qs = qs.order_by("-score", "-created_at") if p.get("sort") == "score" else qs
        if p.get("export") == "csv":
            ctx.require("sales.lead.export")
            record(request, "sales.leads.export", category="export", module="sales")
            return _csv([{k: v for k, v in lead_row(x).items() if k != "score_reasons"} for x in qs[:20000]], "leads")
        return _page(self, qs, lead_row)

    def post(self, request):
        return Response(lead_row(core.create_lead(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class LeadDetailView(FinView):
    def _get(self, pk):
        ctx = self.authz
        ctx.require("sales.lead.view")
        return core.get(core.scoped(ctx, Lead.objects.filter(organization=ctx.organization), "sales.lead.view"), pk)

    def get(self, request, pk, action=None):
        x = self._get(pk)
        return Response({**lead_row(x), "activities": [_act(a) for a in x.activities.select_related("owner")[:100]],
                         "opportunities": [{"id": str(o.pk), "number": o.number, "name": o.name} for o in x.opportunities.all()]})

    def patch(self, request, pk):
        return Response(lead_row(core.update_lead(request, self.authz, self._get(pk), request.data)))

    def post(self, request, pk, action=None):
        x = self._get(pk)
        if action == "convert":
            return Response(opp_row(core.convert_lead(request, self.authz, x, request.data)), status=status.HTTP_201_CREATED)
        if action == "activities":
            return Response(_act(core.add_activity(request, self.authz, request.data, lead=x)), status=status.HTTP_201_CREATED)
        raise DomainError("Unknown action.", code="not_found", status_code=404)


def _act(a: Activity):
    return {"id": str(a.pk), "kind": a.kind, "subject": a.subject, "notes": a.notes, "due_at": a.due_at, "done_at": a.done_at, "outcome": a.outcome,
            "next_action": a.next_action, "owner": _name(a.owner), "at": a.created_at}


class OpportunitiesView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.opportunity.view")
        p = request.query_params
        qs = core.scoped(ctx, Opportunity.objects.filter(organization=ctx.organization), "sales.opportunity.view").select_related(
            "stage", "owner", "account__external", "territory")
        qs = _filter_common(qs, p, ("status",))
        if st := p.get("stage"):
            qs = qs.filter(stage__key=st)
        if t := p.get("territory"):
            qs = qs.filter(territory_id=t)
        if p.get("stale"):
            qs = qs.filter(status="open", stage_changed_at__lt=timezone.now() - timedelta(days=core.settings_for(ctx.organization)["stale_opportunity_days"]))
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(name__icontains=q) | Q(number__iexact=q) | Q(account__external__legal_name__icontains=q))
        if p.get("view") == "board":
            open_ = qs.filter(status="open")
            cols = []
            for s in PipelineStage.objects.filter(organization=ctx.organization, is_active=True, is_won=False, is_lost=False):
                part = open_.filter(stage=s)
                agg = part.aggregate(n=Count("pk"), v=Sum("amount"))
                cols.append({"key": s.key, "name": s.name, "probability": s.probability, "count": agg["n"], "value": agg["v"] or core.ZERO,
                             "items": [opp_row(o) for o in part.order_by("expected_close")[:50]]})
            return Response({"columns": cols})
        if p.get("export") == "csv":
            ctx.require("sales.opportunity.export")
            record(request, "sales.opportunities.export", category="export", module="sales")
            return _csv([{k: v for k, v in opp_row(o).items() if k != "products"} for o in qs[:20000]], "opportunities")
        return _page(self, qs, opp_row)

    def post(self, request):
        return Response(opp_row(core.create_opportunity(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class OpportunityDetailView(FinView):
    def _get(self, pk):
        ctx = self.authz
        ctx.require("sales.opportunity.view")
        return core.get(core.scoped(ctx, Opportunity.objects.filter(organization=ctx.organization), "sales.opportunity.view").select_related(
            "stage", "owner", "account__external"), pk)

    def get(self, request, pk, action=None):
        o = self._get(pk)
        return Response({**opp_row(o), "history": [{"from": h.from_stage, "to": h.to_stage, "amount": h.amount, "by": _name(h.actor), "at": h.created_at, "note": h.note}
                                                   for h in o.stage_history.select_related("actor")],
                         "activities": [_act(a) for a in o.activities.select_related("owner")[:100]],
                         "quotes": [quote_row(q) for q in o.quotes.select_related("owner", "opportunity")] if self.authz.has("sales.quote.view") else None,
                         "lead": o.lead.number if o.lead_id else None})

    def patch(self, request, pk):
        ctx = self.authz
        ctx.require("sales.opportunity.edit")
        o = self._get(pk)
        d = request.data
        for f in ("next_action", "competitor", "risk", "name"):
            if f in d:
                setattr(o, f, str(d[f] or "")[:200])
        if "amount" in d:
            o.amount = core.dec(d["amount"])
        if "expected_close" in d:
            o.expected_close = d["expected_close"] or None
        if "products" in d:
            o.products = d["products"] or []
        o.save()
        record(request, "sales.opportunity.changed", category="data", module="sales", resource=o, new={k: str(v) for k, v in d.items()})
        return Response(opp_row(o))

    def post(self, request, pk, action=None):
        o, d = self._get(pk), request.data
        if action == "stage":
            return Response(opp_row(core.move_stage(request, self.authz, o, str(d.get("stage") or ""), note=str(d.get("note") or ""),
                                                    lost_reason=str(d.get("lost_reason") or ""), amount=d.get("amount"))))
        if action == "activities":
            return Response(_act(core.add_activity(request, self.authz, d, opportunity=o, account=o.account)), status=status.HTTP_201_CREATED)
        raise DomainError("Unknown action.", code="not_found", status_code=404)


# ---------------------------------------------------------------------------------------------------------------------
class QuotesView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.quote.view")
        p = request.query_params
        qs = core.scoped(ctx, Quote.objects.filter(organization=ctx.organization), "sales.quote.view").select_related("owner", "opportunity")
        qs = _filter_common(qs, p, ("status",))
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(number__iexact=q) | Q(customer_name__icontains=q))
        if p.get("export") == "csv":
            ctx.require("sales.quote.export")
            record(request, "sales.quotes.export", category="export", module="sales")
            return _csv([quote_row(x) for x in qs[:20000]], "quotes")
        return _page(self, qs, quote_row)

    def post(self, request):
        if request.data.get("preview"):
            ctx = self.authz
            ctx.require("sales.quote.create")
            account = core.get(Account.objects.filter(organization=ctx.organization), request.data["account_id"]) if request.data.get("account_id") else None
            lines = core._build_lines(ctx.organization, request.data, account)
            return Response({"lines": [{**{k: v for k, v in x.items() if k != "tax_rule"}, "tax_rule": str(x["tax_rule"].pk) if x["tax_rule"] else None} for x in lines],
                             **core._totals(lines, core.dec(request.data.get("fees")), core.dec(request.data.get("delivery_charge")))})
        return Response(quote_row(core.create_quote(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class QuoteDetailView(FinView):
    def _get(self, pk):
        ctx = self.authz
        ctx.require("sales.quote.view")
        return core.get(core.scoped(ctx, Quote.objects.filter(organization=ctx.organization), "sales.quote.view").select_related("owner", "opportunity"), pk)

    def get(self, request, pk, action=None):
        q = self._get(pk)
        return Response({**quote_row(q), "terms": q.terms, "delivery_terms": q.delivery_terms, "payment_terms_days": q.payment_terms_days, "fees": q.fees,
                         "delivery_charge": q.delivery_charge, "customer_note": q.customer_note, "sent_at": q.sent_at,
                         "lines": [{"sku": ln.sku, "description": ln.description, "quantity": ln.quantity, "list_price": ln.list_price, "unit_price": ln.unit_price,
                                    "price_rule": ln.price_rule, "discount_pct": ln.discount_pct, "tax_rate": ln.tax_rate, "tax_amount": ln.tax_amount,
                                    "line_total": ln.line_total} for ln in q.lines.all()],
                         "versions": [{"id": str(v.pk), "version": v.version, "status": v.status, "total": v.total}
                                      for v in Quote.objects.filter(organization=q.organization, number=q.number).order_by("version")],
                         "orders": [{"id": str(o.pk), "number": o.number} for o in q.orders.all()]})

    def post(self, request, pk, action=None):
        ctx, q, d = self.authz, self._get(pk), request.data
        if action == "submit":
            return Response(quote_row(core.submit_quote(request, ctx, q)))
        if action in ("send", "accept", "reject", "cancel"):
            return Response(quote_row(core.quote_customer_step(request, ctx, q, action, str(d.get("note") or ""))))
        if action == "revise":
            return Response(quote_row(core.revise_quote(request, ctx, q)), status=status.HTTP_201_CREATED)
        if action == "convert":
            return Response(order_row(core.create_order(request, ctx, d, quote=q)), status=status.HTTP_201_CREATED)
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class OrdersView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.order.view")
        p = request.query_params
        qs = core.scoped(ctx, SalesOrder.objects.filter(organization=ctx.organization), "sales.order.view").select_related(
            "account__external", "owner", "fulfillment", "invoice", "quote")
        qs = _filter_common(qs, p, ("status", "channel", "commercial_model"))
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(number__iexact=q) | Q(account__external__legal_name__icontains=q))
        if p.get("export") == "csv":
            ctx.require("sales.order.export")
            record(request, "sales.orders.export", category="export", module="sales")
            return _csv([{k: v for k, v in order_row(o).items() if k != "credit_check"} for o in qs[:20000]], "sales-orders")
        return _page(self, qs, order_row)

    def post(self, request):
        return Response(order_row(core.create_order(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class OrderDetailView(FinView):
    def _get(self, pk):
        ctx = self.authz
        ctx.require("sales.order.view")
        return core.get(core.scoped(ctx, SalesOrder.objects.filter(organization=ctx.organization), "sales.order.view").select_related(
            "account__external", "owner", "fulfillment", "invoice", "quote"), pk)

    def get(self, request, pk, action=None):
        o = self._get(pk)
        ship = None
        if o.fulfillment_id and self.authz.has("supply_chain.shipment.view"):
            from apps.supplychain.models import Shipment

            s = Shipment.objects.filter(fulfillment_id=o.fulfillment_id).first()
            ship = {"number": s.number, "status": s.status, "tracking": s.tracking_number} if s else None
        return Response({**order_row(o), "shipping_address": o.shipping_address, "payment_terms_days": o.payment_terms_days, "fees": o.fees,
                         "lines": [{"sku": ln.sku, "description": ln.description, "quantity": ln.quantity, "unit_price": ln.unit_price,
                                    "discount_pct": ln.discount_pct, "tax_amount": ln.tax_amount, "line_total": ln.line_total} for ln in o.lines.all()],
                         "events": [{"from": e.from_status, "to": e.to_status, "by": _name(e.actor), "at": e.created_at, "note": e.note}
                                    for e in o.events.select_related("actor")],
                         "shipment": ship, "next": sorted(SalesOrder.FLOW.get(o.status, set()) - {"confirmed", "cancelled"}),
                         "after_sales": [{"number": r.number, "kind": r.kind, "amount": r.amount, "status": r.status} for r in o.after_sales.all()]})

    def post(self, request, pk, action=None):
        ctx, o, d = self.authz, self._get(pk), request.data
        if action == "confirm":
            return Response(order_row(core.confirm_order(request, ctx, o)))
        if action == "advance":
            return Response(order_row(core.advance_order(request, ctx, o, str(d.get("to") or ""), str(d.get("note") or ""))))
        if action == "invoice":
            return Response(order_row(core.invoice_order(request, ctx, o)))
        if action == "cancel":
            return Response(order_row(core.cancel_order(request, ctx, o, str(d.get("reason") or ""))))
        raise DomainError("Unknown action.", code="not_found", status_code=404)


# ---------------------------------------------------------------------------------------------------------------------
class AccountsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.account.view")
        p = request.query_params
        qs = core.scoped(ctx, Account.objects.filter(organization=ctx.organization), "sales.account.view").select_related("external", "owner", "territory")
        qs = _filter_common(qs, p, ("status", "segment"))
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(external__legal_name__icontains=q) | Q(number__iexact=q) | Q(external__tax_id__iexact=q))
        return _page(self, qs, account_row)

    def post(self, request):
        ctx = self.authz
        ctx.require("sales.account.create")
        d = request.data
        name = str(d.get("legal_name") or "").strip()
        if not (name or d.get("external_id")):
            raise DomainError("Name the business or choose an existing organization.", code="validation_error", details={"legalName": ["Required."]})
        ext = core.find_or_create_external(request, ctx.organization, name, d)
        if Account.objects.filter(external=ext).exists():
            raise DomainError(f"{ext.legal_name} already has an account.", code="duplicate", status_code=409,
                              details={"accountId": str(Account.objects.get(external=ext).pk)})
        a = core.ensure_account(request, ctx.organization, ext, owner=request.user, org_unit=core._home_unit(ctx),
                                territory=Territory.objects.filter(organization=ctx.organization, pk=d.get("territory_id")).first() if d.get("territory_id") else None)
        for f in ("segment",):
            if d.get(f):
                setattr(a, f, d[f])
        a.payment_terms_days = int(d.get("payment_terms_days") or a.payment_terms_days)
        a.save()
        return Response(account_row(a), status=status.HTTP_201_CREATED)


class AccountDetailView(FinView):
    def _get(self, pk):
        ctx = self.authz
        ctx.require("sales.account.view")
        return core.get(core.scoped(ctx, Account.objects.filter(organization=ctx.organization), "sales.account.view").select_related("external", "owner"), pk)

    def get(self, request, pk, action=None):
        ctx, a = self.authz, self._get(pk)
        out = {**account_row(a), "billing_address": a.billing_address, "shipping_locations": a.shipping_locations, "hold_reason": a.hold_reason,
               "contacts": [{"id": str(c.pk), "name": c.name, "designation": c.designation, "email": c.email, "phone": c.phone,
                             "roles": a.contact_roles.get(str(c.pk), [])} for c in a.external.contacts.filter(is_active=True)],
               "relationships": [{"kind": r.get_kind_display(), "status": r.status} for r in a.external.relationships.all()],
               "opportunities": [opp_row(o) for o in a.opportunities.select_related("stage", "owner", "account__external", "territory")[:50]]
               if ctx.has("sales.opportunity.view") else None,
               "quotes": [quote_row(q) for q in a.quotes.select_related("owner", "opportunity")[:50]] if ctx.has("sales.quote.view") else None,
               "orders": [order_row(o) for o in a.orders.select_related("account__external", "owner", "fulfillment", "invoice", "quote")[:50]]
               if ctx.has("sales.order.view") else None,
               "price_rules": [{"code": r.code, "name": r.name, "status": r.status} for r in a.price_rules.all()],
               "subscriptions": [{"number": s.number, "plan": s.plan.name, "status": s.status} for s in a.subscriptions.select_related("plan")]}
        if ctx.has("finance.invoice.view"):
            out["receivables"] = core.receivables(a)
        return Response(out)

    def patch(self, request, pk):
        ctx, a, d = self.authz, self._get(pk), request.data
        ctx.require("sales.account.edit")
        old = {"credit_limit": str(a.credit_limit), "payment_terms_days": a.payment_terms_days, "status": a.status}
        if ("credit_limit" in d or "payment_terms_days" in d or "purchase_limit" in d) and not (ctx.has("finance.invoice.approve") or ctx.has("sales.pricing.approve")):
            raise DomainError("Credit terms are set by Finance or a commercial approver.", code="permission_denied", status_code=403)
        for f in ("segment", "billing_address", "status", "hold_reason"):
            if f in d:
                setattr(a, f, str(d[f] or "")[:300])
        if "credit_limit" in d:
            a.credit_limit = core.dec(d["credit_limit"], "creditLimit")
        if "purchase_limit" in d:
            a.purchase_limit = core.dec(d["purchase_limit"]) if d["purchase_limit"] not in (None, "") else None
        if "payment_terms_days" in d:
            a.payment_terms_days = int(d["payment_terms_days"] or 0)
        if "contact_roles" in d:
            a.contact_roles = d["contact_roles"] or {}
        if "owner_id" in d:
            a.owner_id = d["owner_id"] or None
        a.save()
        record(request, "sales.account.changed", category="data", module="sales", resource=a, old=old, new={k: str(v) for k, v in d.items()})
        return Response(account_row(a))


# ---------------------------------------------------------------------------------------------------------------------
def rule_row(r: PriceRule):
    return {"id": str(r.pk), "code": r.code, "name": r.name, "kind": r.kind, "kind_label": r.get_kind_display(), "sku": r.sku, "category": r.category,
            "account": r.account.external.legal_name if r.account_id else None, "channel": r.channel, "city": r.city, "min_quantity": r.min_quantity,
            "method": r.method, "value": r.value, "priority": r.priority, "effective_from": r.effective_from, "effective_to": r.effective_to,
            "status": r.status, "created_by": _name(r.created_by), "approval_id": str(r.approval_id) if r.approval_id else None}


class PricingView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.pricing.view")
        rules = PriceRule.objects.filter(organization=ctx.organization).select_related("account__external", "created_by")
        if st := request.query_params.get("status"):
            rules = rules.filter(status=st)
        return Response({"rules": [rule_row(r) for r in rules[:500]],
                         "fees": [{"id": str(f.pk), "key": f.key, "name": f.name, "kind": f.get_kind_display(), "definition": f.definition, "method": f.method,
                                   "value": f.value, "paid_by": f.paid_by, "active": f.is_active} for f in Fee.objects.filter(organization=ctx.organization)]})

    def post(self, request):
        ctx, d = self.authz, request.data
        if d.get("preview"):
            ctx.require("sales.pricing.view")
            account = core.get(Account.objects.filter(organization=ctx.organization), d["account_id"]) if d.get("account_id") else None
            p, code, why = core.price_for(ctx.organization, sku=str(d.get("sku") or ""), list_price=core.dec(d.get("list_price"), "listPrice"),
                                          quantity=core.dec(d.get("quantity") or 1), account=account, channel=d.get("channel") or "", city=d.get("city") or "")
            return Response({"unit_price": p, "rule": code, "why": why})
        if d.get("retire_id"):
            ctx.require("sales.pricing.configure")
            r = core.get(PriceRule.objects.filter(organization=ctx.organization, status="active"), d["retire_id"])
            r.status = "retired"
            r.save(update_fields=["status", "updated_at"])
            record(request, "sales.price_rule.retired", category="data", module="sales", resource=r)
            return Response(rule_row(r))
        return Response(rule_row(core.submit_price_rule(request, ctx, d)), status=status.HTTP_201_CREATED)


def promo_row(p: Promotion):
    return {"id": str(p.pk), "number": p.number, "name": p.name, "kind": p.kind, "kind_label": p.get_kind_display(), "code": p.code, "method": p.method,
            "value": p.value, "max_discount": p.max_discount, "min_order": p.min_order, "funding": p.funding, "funding_label": p.get_funding_display(),
            "click_share_pct": p.click_share_pct, "partner": p.partner.business_name if p.partner_id else None, "sponsor": p.sponsor_name, "budget": p.budget,
            "spent": p.spent, "uses": p.uses, "usage_limit": p.usage_limit, "starts_at": p.starts_at, "ends_at": p.ends_at, "status": p.status,
            "eligibility": p.eligibility, "stackable": p.stackable, "approval_id": str(p.approval_id) if p.approval_id else None}


class PromotionsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.promotion.view")
        qs = Promotion.objects.filter(organization=ctx.organization).select_related("partner")
        if st := request.query_params.get("status"):
            qs = qs.filter(status=st)
        from apps.stores.models import StoreOffer

        now = timezone.now()
        offers = StoreOffer.objects.select_related("store").order_by("-created_at")
        offers = [{"store": o.store.name, "title": o.title, "description": o.description, "funding": "partner",
                   "active": bool(getattr(o, "is_active", True)) and (getattr(o, "ends_at", None) is None or o.ends_at > now)} for o in offers[:50]]
        return Response({"results": [promo_row(p) for p in qs[:500]], "partner_offers": offers,
                         "note": "Partner offers are run by partners in the partner app and funded by them; they are shown here, not copied."})

    def post(self, request):
        return Response(promo_row(core.submit_promotion(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class PromotionDetailView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        ctx.require("sales.promotion.configure")
        p = core.get(Promotion.objects.filter(organization=ctx.organization), pk)
        to = {"pause": ("active", "paused"), "resume": ("paused", "active"), "end": (None, "ended")}.get(action)
        if to is None or (to[0] and p.status != to[0]) or p.status in ("ended", "declined", "draft", "pending_approval") and action != "end":
            raise DomainError(f"Can't {action} a {p.status} promotion.", code="invalid_transition", status_code=409)
        if action == "resume" and p.ends_at <= timezone.now():
            raise DomainError("It has already ended.", code="invalid_transition", status_code=409)
        old, p.status = p.status, to[1]
        p.save(update_fields=["status", "updated_at"])
        record(request, f"sales.promotion.{action}", category="data", module="sales", resource=p, old={"status": old}, new={"status": p.status})
        return Response(promo_row(p))


def sub_row(s: Subscription):
    return {"id": str(s.pk), "number": s.number, "subscriber": s.subscriber_name, "plan": s.plan.name, "interval": s.plan.interval, "price": s.price,
            "discount": s.discount, "status": s.status, "payment_status": s.payment_status, "started_on": s.started_on, "renews_on": s.renews_on,
            "auto_renew": s.auto_renew, "cancel_reason": s.cancel_reason, "history": s.history}


class SubscriptionsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.subscription.view")
        qs = Subscription.objects.filter(organization=ctx.organization).select_related("plan")
        if st := request.query_params.get("status"):
            qs = qs.filter(status=st)
        if q := request.query_params.get("q", "").strip():
            qs = qs.filter(Q(subscriber_name__icontains=q) | Q(number__iexact=q))
        return _page(self, qs, sub_row)

    def post(self, request):
        return Response(sub_row(core.create_subscription(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class SubscriptionDetailView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        s = core.get(Subscription.objects.filter(organization=ctx.organization).select_related("plan"), pk)
        return Response(sub_row(core.subscription_step(request, ctx, s, action, str(request.data.get("note") or ""))))


# ---------------------------------------------------------------------------------------------------------------------
class MarketplaceView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.marketplace.view")
        data = insight.marketplace(ctx.organization, request.query_params)
        if request.query_params.get("export") == "csv":
            ctx.require("sales.marketplace.export")
            record(request, "sales.marketplace.export", category="export", module="sales")
            return _csv(data["by_partner"], "marketplace-by-partner")
        return Response(data)

    def post(self, request):
        ctx, d = self.authz, request.data
        ctx.require("sales.marketplace.view")
        return Response(insight.commission_simulator(ctx.organization, partner_id=d.get("partner_id") or None, amount=core.dec(d.get("amount")),
                                                     delivery_fee=core.dec(d.get("delivery_fee")), discount=core.dec(d.get("discount")),
                                                     discount_funding=d.get("discount_funding") or "partner"))


def as_row(r: AfterSalesRequest):
    return {"id": str(r.pk), "number": r.number, "kind": r.kind, "kind_label": r.get_kind_display(), "order": r.order.number if r.order_id else None,
            "sales_order": r.sales_order.number if r.sales_order_id else None, "amount": r.amount, "reason": r.reason, "responsibility": r.responsibility,
            "responsibility_label": r.get_responsibility_display(), "click_share_pct": r.click_share_pct, "status": r.status, "status_label": r.get_status_display(),
            "finance_reference": r.finance_reference, "requested_by": _name(r.requested_by), "at": r.created_at, "support_ticket": r.support_ticket,
            "approval_id": str(r.approval_id) if r.approval_id else None}


class AfterSalesView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.aftersales.view")
        p = request.query_params
        qs = AfterSalesRequest.objects.filter(organization=ctx.organization).select_related("order", "sales_order", "requested_by")
        if st := p.get("status"):
            qs = qs.filter(status=st)
        if p.get("tab") == "returns":
            from apps.orders.models import ReturnRequest

            rr = ReturnRequest.objects.select_related("item__order", "customer").order_by("-created_at")
            if st:
                rr = rr.filter(status=st)
            return _page(self, rr, lambda x: {"id": str(x.pk), "order": x.item.order.number, "item": x.item.product_name, "kind": x.kind, "reason": x.get_reason_display(),
                                              "quantity": x.quantity, "status": x.status, "refund_amount": x.refund_amount, "at": x.created_at,
                                              "customer": x.customer.customer_code})
        if p.get("tab") == "cancellations":
            from apps.orders.models import Order

            oq = Order.objects.filter(status="cancelled").select_related("store", "customer").order_by("-cancelled_at")
            return _page(self, oq, lambda o: {"id": str(o.pk), "order": o.number, "store": o.store.name, "total": o.total, "at": o.cancelled_at,
                                              "customer": o.customer.customer_code})
        return _page(self, qs, as_row)

    def post(self, request):
        return Response(as_row(core.request_after_sales(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class AfterSalesDetailView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        r = core.get(AfterSalesRequest.objects.filter(organization=ctx.organization), pk)
        if action == "complete":
            return Response(as_row(core.complete_after_sales(request, ctx, r, str(request.data.get("reference") or ""))))
        raise DomainError("Unknown action.", code="not_found", status_code=404)


# ---------------------------------------------------------------------------------------------------------------------
class TargetsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.target.view")
        rows = []
        qs = Target.objects.filter(organization=ctx.organization).select_related("owner", "territory")
        if not ctx.scope("sales.target.view").org_wide:
            qs = qs.filter(Q(owner=ctx.user) | Q(owner__isnull=True))
        for t in qs[:200]:
            actual = insight.target_actual(t)
            rows.append({"id": str(t.pk), "name": t.name, "metric": t.metric, "metric_label": t.get_metric_display(), "from": t.period_start, "to": t.period_end,
                         "owner": _name(t.owner), "territory": t.territory.name if t.territory_id else None, "target": t.amount, "actual": actual,
                         "attainment_pct": core.q2(actual * 100 / t.amount) if actual is not None and t.amount else None})
        terr = [{"id": str(x.pk), "code": x.code, "name": x.name, "cities": x.cities, "states": x.states, "owner": _name(x.owner),
                 "accounts": x.accounts.count(), "active": x.is_active} for x in Territory.objects.filter(organization=ctx.organization).select_related("owner")]
        return Response({"targets": rows, "territories": terr,
                         "note": "Actuals: won deals / sales orders / new accounts from Sales; GTV and Click revenue from Finance (organization-wide only)."})

    def post(self, request):
        ctx, d = self.authz, request.data
        ctx.require("sales.target.configure")
        if d.get("kind") == "territory":
            if not str(d.get("code") or "").strip() or not str(d.get("name") or "").strip():
                raise DomainError("Give the territory a code and name.", code="validation_error")
            t = Territory.objects.create(organization=ctx.organization, code=str(d["code"]).upper()[:20], name=str(d["name"])[:120],
                                         cities=d.get("cities") or [], states=d.get("states") or [], owner_id=d.get("owner_id") or None)
            record(request, "sales.territory.created", category="data", module="sales", resource=t)
            return Response({"id": str(t.pk)}, status=status.HTTP_201_CREATED)
        if d.get("metric") not in dict(Target._meta.get_field("metric").choices) or not d.get("period_start") or not d.get("period_end"):
            raise DomainError("Choose the metric and the period.", code="validation_error")
        amount = core.dec(d.get("amount"), "amount")
        if amount <= 0:
            raise DomainError("Enter the target amount.", code="validation_error", details={"amount": ["> 0"]})
        t = Target.objects.create(organization=ctx.organization, name=str(d.get("name") or "Target")[:150], metric=d["metric"], period_start=d["period_start"],
                                  period_end=d["period_end"], owner_id=d.get("owner_id") or None, territory_id=d.get("territory_id") or None, amount=amount)
        record(request, "sales.target.created", category="data", module="sales", resource=t, new={"metric": t.metric, "amount": amount})
        return Response({"id": str(t.pk)}, status=status.HTTP_201_CREATED)


class ForecastView(FinView):
    def get(self, request):
        self.authz.require("sales.forecast.view")
        return Response(insight.forecast(self.authz, request.query_params))


class AnalyticsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.analytics.view")
        return Response(insight.analytics(ctx, request.query_params))


class RiskView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.risk.view")
        qs = CommercialFlag.objects.filter(organization=ctx.organization)
        if st := request.query_params.get("status"):
            qs = qs.filter(status=st)
        return _page(self, qs, lambda f: {"id": str(f.pk), "kind": f.kind, "kind_label": f.get_kind_display(), "severity": f.severity, "subject": f.subject_label,
                                          "subject_type": f.subject_type, "description": f.description, "evidence": f.evidence, "status": f.status,
                                          "resolution": f.resolution, "at": f.created_at})

    def post(self, request, pk=None):
        ctx = self.authz
        ctx.require("sales.risk.manage")
        if pk is None:
            return Response({"flagged": core.detect_flags(ctx.organization)})
        f = core.get(CommercialFlag.objects.filter(organization=ctx.organization), pk)
        st = request.data.get("status")
        if st not in ("investigating", "dismissed", "confirmed", "resolved"):
            raise DomainError("Choose the outcome.", code="validation_error")
        if st in ("dismissed", "confirmed", "resolved") and not str(request.data.get("resolution") or "").strip():
            raise DomainError("Record what was found.", code="validation_error", details={"resolution": ["Required."]})
        f.status, f.resolution, f.reviewed_by = st, str(request.data.get("resolution") or "")[:500], request.user
        f.save()
        record(request, "sales.flag.reviewed", category="security", module="sales", resource=f, new={"status": st})
        return Response({"id": str(f.pk), "status": f.status})


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("sales.settings.view")
        pol, _ = SalesPolicy.objects.get_or_create(organization=ctx.organization)
        return Response({"policy": {"quote_discount_auto_pct": pol.quote_discount_auto_pct, "quote_validity_days": pol.quote_validity_days,
                                    "stale_opportunity_days": pol.stale_opportunity_days, "lead_response_hours": pol.lead_response_hours},
                         "stages": [{"id": str(s.pk), "key": s.key, "name": s.name, "sequence": s.sequence, "probability": s.probability, "won": s.is_won,
                                     "lost": s.is_lost, "active": s.is_active} for s in PipelineStage.objects.filter(organization=ctx.organization)],
                         "plans": [{"id": str(p.pk), "code": p.code, "name": p.name, "kind": p.kind, "price": p.price, "interval": p.interval,
                                    "trial_days": p.trial_days, "provider": p.provider, "active": p.is_active} for p in SubscriptionPlan.objects.filter(organization=ctx.organization)]})

    def patch(self, request):
        ctx, d = self.authz, request.data
        ctx.require("sales.settings.configure")
        pol, _ = SalesPolicy.objects.get_or_create(organization=ctx.organization)
        old = {f: str(getattr(pol, f)) for f in ("quote_discount_auto_pct", "quote_validity_days", "stale_opportunity_days", "lead_response_hours")}
        if "quote_discount_auto_pct" in d:
            v = core.dec(d["quote_discount_auto_pct"])
            if v > 50:
                raise DomainError("Auto-approval above 50% discount isn't allowed.", code="validation_error")
            pol.quote_discount_auto_pct = v
        for f in ("quote_validity_days", "stale_opportunity_days", "lead_response_hours"):
            if f in d:
                setattr(pol, f, max(1, int(d[f] or 1)))
        pol.save()
        if isinstance(d.get("stage"), dict):
            s = d["stage"]
            st, _ = PipelineStage.objects.update_or_create(organization=ctx.organization, key=str(s.get("key"))[:30], defaults={
                "name": str(s.get("name") or s.get("key"))[:60], "sequence": int(s.get("sequence") or 50), "probability": max(0, min(100, int(s.get("probability") or 0))),
                "is_won": bool(s.get("won")), "is_lost": bool(s.get("lost")), "is_active": s.get("active", True) is not False})
        if isinstance(d.get("plan"), dict):
            p = d["plan"]
            if not str(p.get("code") or "").strip():
                raise DomainError("Give the plan a code.", code="validation_error")
            SubscriptionPlan.objects.update_or_create(organization=ctx.organization, code=str(p["code"]).upper()[:20], defaults={
                "name": str(p.get("name") or p["code"])[:120], "kind": p.get("kind") or "membership", "price": core.dec(p.get("price"), "price"),
                "interval": p.get("interval") or "monthly", "trial_days": int(p.get("trial_days") or 0), "provider": p.get("provider") or "click",
                "is_active": p.get("active", True) is not False})
        record(request, "sales.settings.changed", category="configuration", module="sales", old=old, new={k: str(v) for k, v in d.items()})
        return self.get(request)

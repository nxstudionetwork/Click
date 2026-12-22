"""Measured performance, scorecards, SLAs, corrective actions, disputes, complaints (from Customer Support — read
only), anomaly flags, analytics, home and the supplier portal. Every score comes from recorded data; dimensions with
no data are blank, never guessed. Flags are patterns to investigate, never findings."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.workflows import engine

from .models import (CorrectiveAction, Dispute, ExternalOrganization, Relationship, RelationshipFlag, Scorecard, ScorecardTemplate, Sla, SlaBreach)

ZERO = Decimal("0")


def _pct(a, b):
    return round(a / b * 100, 1) if b else None


def _partner_orders(r, since):
    from apps.orders.models import Order

    return Order.objects.filter(store__partner_link__partner=r.partner, created_at__gte=since) if r.partner_id else Order.objects.none()


def measured(r: Relationship, days=90) -> dict:
    """Facts for a relationship over the period, each with its source."""
    since = timezone.now() - timedelta(days=days)
    m: dict = {"period_days": days}
    if r.partner_id:
        orders = _partner_orders(r, since)
        n = orders.count()
        m.update({"orders": n, "delivered": orders.filter(status="delivered").count(), "cancelled": orders.filter(status="cancelled").count()})
        m["cancellation_pct"] = _pct(m["cancelled"], n)
        m["fulfillment_pct"] = _pct(m["delivered"], n - orders.filter(status__in=["placed", "confirmed", "preparing", "ready", "packed", "shipped",
                                                                                 "out_for_delivery", "awaiting_payment"]).count())
        from apps.orders.models import OrderReview

        m["rating"] = OrderReview.objects.filter(order__in=orders).aggregate(a=Avg("rating"))["a"] if hasattr(OrderReview, "rating") else None
        from apps.support.models import SupportTicket

        m["complaints"] = SupportTicket.objects.filter(order__in=orders).count()
        from apps.finance.models import TransactionBreakdown

        bd = TransactionBreakdown.objects.filter(partner=r.partner, occurred_at__gte=since).aggregate(g=Sum("gross"), p=Sum("partner_share"), c=Sum("click_revenue"))
        m.update({"gtv": bd["g"] or ZERO, "partner_earnings": bd["p"] or ZERO, "click_revenue": bd["c"] or ZERO, "money_source": "Finance transaction breakdowns"})
    if r.supplier_id:
        from apps.procurement import services as proc

        sc = proc.supplier_scorecard(r.supplier)
        m.update({"supplier_scores": sc.get("scores"), "on_time_pct": sc.get("on_time_pct"),
                  "rejection_pct": sc.get("rejection_pct"), "invoice_match_pct": sc.get("invoice_match_pct"), "spend": sc.get("spend"),
                  "orders": sc.get("orders"), "on_time_source": "Procurement goods receipts vs PO dates"})
    if r.carrier_id:
        from apps.supplychain.models import DeliveryAttempt, Shipment

        ships = Shipment.objects.filter(carrier=r.carrier, created_at__gte=since)
        done = ships.filter(status="delivered", promised_at__isnull=False)
        on = sum(1 for s in done.only("delivered_at", "promised_at") if s.delivered_at <= s.promised_at)
        att = DeliveryAttempt.objects.filter(shipment__in=ships)
        m.update({"shipments": ships.count(), "on_time_pct": _pct(on, done.count()), "failed_attempt_pct": _pct(att.filter(outcome="failed").count(), att.count()),
                  "on_time_source": "Supply chain tracking events"})
    m["sla_breaches"] = SlaBreach.objects.filter(sla__relationship=r, occurred_at__gte=since).count()
    m["open_disputes"] = r.disputes.exclude(status__in=["resolved", "closed"]).count()
    m["open_corrective_actions"] = r.corrective_actions.exclude(status="closed").count()
    return m


def compute_scorecard(r: Relationship, days=90) -> Scorecard:
    tpl = ScorecardTemplate.objects.filter(organization=r.organization, side=r.side).first()
    weights = tpl.weights if tpl else {}
    m = measured(r, days)
    scores, basis = {}, {}
    if r.side == "partner":
        scores["fulfillment"] = m.get("fulfillment_pct")
        basis["fulfillment"] = "Delivered ÷ closed orders"
        scores["reliability"] = (100 - m["cancellation_pct"]) if m.get("cancellation_pct") is not None else None
        basis["reliability"] = "100 − cancellation %"
        scores["customer_experience"] = (float(m["rating"]) * 20) if m.get("rating") else None
        basis["customer_experience"] = "Average order rating × 20"
        scores["compliance"] = _compliance_score(r)
        basis["compliance"] = "Verified, unexpired required documents and passed checks"
        scores["commercial"] = None
        basis["commercial"] = "Set by the relationship owner in a review (no automatic measure)"
    elif r.side == "supplier":
        ps = m.get("supplier_scores") or {}
        scores.update({"delivery": ps.get("delivery"), "quality": ps.get("quality"), "cost": None, "reliability": ps.get("responsiveness"),
                       "compliance": _compliance_score(r)})
        basis.update({"delivery": "Procurement: receipts on or before the PO date", "quality": "Procurement: 100 − rejected %",
                      "cost": "Not measured yet (needs price benchmarks)", "reliability": "Procurement: RFQ response rate", "compliance": "Documents and checks"})
    else:
        scores.update({"on_time": m.get("on_time_pct"), "delivery_success": (100 - m["failed_attempt_pct"]) if m.get("failed_attempt_pct") is not None else None,
                       "compliance": _compliance_score(r), "cost": None})
        basis.update({"on_time": "Delivered by promise", "delivery_success": "100 − failed attempt %", "compliance": "Documents and checks", "cost": "Not measured yet"})
    known = {k: v for k, v in scores.items() if v is not None and k in weights}
    wsum = sum(weights[k] for k in known)
    overall = round(sum(Decimal(str(v)) * weights[k] for k, v in known.items()) / wsum, 1) if wsum else None
    today = timezone.localdate()
    return Scorecard.objects.create(relationship=r, period_start=today - timedelta(days=days), period_end=today,
                                    scores={k: (round(float(v), 1) if v is not None else None) for k, v in scores.items()}, basis=basis, overall=overall)


def _compliance_score(r: Relationship):
    from .core import required_checks, required_documents

    req_c, req_d = required_checks(r), required_documents(r)
    total = len(req_c) + len(req_d)
    if not total:
        return None
    ok = sum(1 for c in r.checks.filter(check_key__in=req_c, status="passed")) + \
        r.documents.filter(doc_type__in=req_d, status="verified").exclude(expires_on__lt=timezone.localdate()).values("doc_type").distinct().count()
    return round(ok / total * 100, 1)


# ---------------------------------------------------------------------------------------------------------------------
# SLAs, corrective actions, disputes
# ---------------------------------------------------------------------------------------------------------------------
def create_sla(request, ctx, r: Relationship, d: dict) -> Sla:
    ctx.require("partners.performance.manage")
    if not str(d.get("metric", "")).strip() or d.get("unit") not in ("minutes", "hours", "percent", "days"):
        raise DomainError("Choose the metric and unit.", code="validation_error")
    sla = Sla.objects.create(relationship=r, metric=str(d["metric"])[:30], target=Decimal(str(d.get("target") or 0)), unit=d["unit"],
                             direction=d.get("direction") or "max", status="pending_approval")
    sla.approval = engine.submit(request, "partners.commercial", title=f"SLA: {r.external} — {sla.metric} {sla.get_direction_display().lower()} {sla.target} {sla.unit}",
                                 org_unit=r.org_unit, resource_type="partners.sla", resource_id=str(sla.pk))
    sla.save(update_fields=["approval"])
    return sla


def record_breach(request, ctx, sla: Sla, d: dict) -> SlaBreach:
    ctx.require("partners.performance.manage")
    if sla.status != "active":
        raise DomainError("This SLA isn't active.", code="invalid_state", status_code=409)
    actual = Decimal(str(d.get("actual")))
    breached = actual > sla.target if sla.direction == "max" else actual < sla.target
    if not breached:
        raise DomainError(f"{actual} meets the target ({sla.get_direction_display().lower()} {sla.target}).", code="not_a_breach")
    b = SlaBreach.objects.create(sla=sla, actual=actual, occurred_at=timezone.now(), reference=str(d.get("reference", ""))[:80], reason=str(d.get("reason", ""))[:300],
                                 owner=request.user)
    if sla.breaches.filter(occurred_at__gte=timezone.now() - timedelta(days=30)).count() >= 3 and not sla.relationship.corrective_actions.filter(
            source="sla_breach").exclude(status="closed").exists():
        b.corrective_action = open_capa(request, ctx, sla.relationship, {"issue": f"Repeated SLA breaches on {sla.metric}", "source": "sla_breach"})
        b.save(update_fields=["corrective_action"])
    return b


CAPA_FLOW = ["open", "investigating", "action", "verifying", "closed"]


def open_capa(request, ctx, r: Relationship, d: dict) -> CorrectiveAction:
    ctx.require("partners.case.manage")
    if not str(d.get("issue", "")).strip():
        raise DomainError("Describe the issue.", code="validation_error")
    from .core import num

    c = CorrectiveAction.objects.create(organization=r.organization, number=num(r.organization, "capa"), relationship=r, issue=str(d["issue"]),
                                        source=str(d.get("source") or "other")[:40], owner_id=d.get("owner_id") or request.user.pk, due_date=d.get("due_date") or None,
                                        history=[{"status": "open", "by": request.user.full_name, "at": timezone.now().isoformat()}])
    record(request, "partners.capa.opened", category="data", module="partners", resource=r, new={"capa": c.number})
    return c


def advance_capa(request, ctx, c: CorrectiveAction, d: dict) -> CorrectiveAction:
    ctx.require("partners.case.manage")
    to = d.get("status")
    if to not in CAPA_FLOW or CAPA_FLOW.index(to) != CAPA_FLOW.index(c.status) + 1:
        raise DomainError(f"Next step after {c.get_status_display().lower()} is {CAPA_FLOW[min(CAPA_FLOW.index(c.status) + 1, 4)]}.", code="invalid_state", status_code=409)
    need = {"investigating": "investigation", "action": "root_cause", "verifying": "action", "closed": "verification"}[to]
    for f in ("investigation", "root_cause", "action", "verification"):
        if d.get(f):
            setattr(c, f, str(d[f]))
    if not getattr(c, need).strip():
        raise DomainError(f"Record the {need.replace('_', ' ')} first.", code="validation_error")
    if to == "closed" and c.owner_id == request.user.pk:
        raise DomainError("Someone other than the action owner verifies and closes it.", code="segregation_of_duties", status_code=403)
    c.status = to
    c.history = c.history + [{"status": to, "by": request.user.full_name, "at": timezone.now().isoformat()}]
    if to == "closed":
        c.closed_by = request.user
    c.save()
    return c


def open_dispute(request, ctx, r: Relationship, d: dict) -> Dispute:
    ctx.require("partners.case.manage")
    parties = d.get("parties") or ("click_partner" if r.side == "partner" else "click_supplier")
    if not str(d.get("issue", "")).strip():
        raise DomainError("Describe the dispute.", code="validation_error")
    from .core import num

    x = Dispute.objects.create(organization=r.organization, number=num(r.organization, "rel_dispute"), relationship=r, parties=parties, issue=str(d["issue"]),
                               amount=Decimal(str(d.get("amount") or 0)), evidence=d.get("evidence") or [], owner_id=d.get("owner_id") or request.user.pk)
    record(request, "partners.dispute.opened", category="data", module="partners", resource=r, new={"dispute": x.number, "amount": str(x.amount)})
    return x


def update_dispute(request, ctx, x: Dispute, d: dict) -> Dispute:
    ctx.require("partners.case.manage")
    if d.get("message"):
        x.communications = x.communications + [{"by": request.user.full_name, "at": timezone.now().isoformat(), "text": str(d["message"])[:1000]}]
    if d.get("evidence"):
        x.evidence = x.evidence + [str(d["evidence"])[:300]]
    st = d.get("status")
    if st:
        if st not in ("investigating", "proposed", "resolved", "closed"):
            raise DomainError("Unknown status.", code="validation_error")
        if st in ("resolved", "closed") and not (d.get("resolution") or x.resolution):
            raise DomainError("Record the resolution.", code="validation_error")
        x.status = st
    if d.get("resolution"):
        x.resolution = str(d["resolution"])
    if d.get("financial_impact") not in (None, ""):
        x.financial_impact = Decimal(str(d["financial_impact"]))
    x.save()
    return x


def complaints(r: Relationship, limit=100) -> list[dict]:
    """Customer complaints come from Customer Support (no second support system)."""
    if not r.partner_id:
        return []
    from apps.support.models import SupportTicket

    qs = SupportTicket.objects.filter(order__store__partner_link__partner=r.partner).select_related("order").order_by("-created_at")
    return [{"id": str(t.pk), "number": getattr(t, "number", "") or str(t.pk)[:8], "category": t.get_category_display(), "status": t.get_status_display(),
             "order": t.order.number if t.order_id else None, "at": t.created_at} for t in qs[:limit]]


# ---------------------------------------------------------------------------------------------------------------------
# Anomaly flags (investigate, never accuse)
# ---------------------------------------------------------------------------------------------------------------------
def _flag(org, kind, description, *, severity="medium", relationship=None, external=None, dedupe=""):
    try:
        with transaction.atomic():
            return RelationshipFlag.objects.create(organization=org, kind=kind, severity=severity, relationship=relationship, external=external,
                                                   description=description[:500], dedupe_key=dedupe[:160])
    except IntegrityError:
        return None


def detect(org) -> int:
    from apps.procurement.models import PurchaseOrderLine, Supplier

    from .core import _norm

    n = 0
    seen = {}
    for o in ExternalOrganization.objects.filter(organization=org).exclude(status="archived"):
        for key in ([f"tax:{o.tax_id.upper()}"] if o.tax_id else []) + [f"name:{_norm(o.legal_name)}"]:
            if key in seen:
                n += bool(_flag(org, "duplicate_organization", f"{o.code} and {seen[key].code} share a {key.split(':')[0]} — possibly the same business. "
                                f"Review before merging (never automatic).", external=o, dedupe=f"dup-{min(o.code, seen[key].code)}-{max(o.code, seen[key].code)}"))
            else:
                seen[key] = o
    banks = {}
    for s in Supplier.objects.filter(organization=org).exclude(bank_last4=""):
        k = (s.bank_last4, s.bank_ifsc)
        if k in banks and banks[k].pk != s.pk:
            n += bool(_flag(org, "duplicate_bank_account", f"{s} and {banks[k]} report the same bank account (••••{s.bank_last4}, {s.bank_ifsc}). Verify independently.",
                            severity="high", dedupe=f"bank-{min(s.code, banks[k].code)}-{max(s.code, banks[k].code)}"))
        banks[k] = s
    for r in Relationship.objects.filter(organization=org, status="active", partner__isnull=False):
        recent = _partner_orders(r, timezone.now() - timedelta(days=7)).count()
        base = _partner_orders(r, timezone.now() - timedelta(days=35)).count() - recent
        if base >= 20 and recent > (base / 4) * 3:
            n += bool(_flag(org, "order_spike", f"{r.external}: {recent} orders this week vs ~{base // 4}/week before.", relationship=r,
                            dedupe=f"spike-{r.pk}-{timezone.localdate():%G%V}"))
        m = measured(r, 30)
        if m.get("orders", 0) >= 20 and (m.get("cancellation_pct") or 0) > 25:
            n += bool(_flag(org, "unusual_cancellation", f"{r.external}: {m['cancellation_pct']}% of orders cancelled in 30 days.", relationship=r,
                            dedupe=f"cancel-{r.pk}-{timezone.localdate():%G%V}"))
        if m.get("complaints", 0) >= 5:
            n += bool(_flag(org, "repeated_complaints", f"{r.external}: {m['complaints']} complaints in 30 days.", relationship=r,
                            dedupe=f"complaints-{r.pk}-{timezone.localdate():%G%V}"))
    for r in Relationship.objects.filter(organization=org, supplier__isnull=False):
        lines = list(PurchaseOrderLine.objects.filter(order__supplier=r.supplier).exclude(sku="").order_by("sku", "order__created_at")
                     .values("sku", "unit_price", "order__number")[:2000])
        last = {}
        for ln in lines:
            prev = last.get(ln["sku"])
            if prev and prev["unit_price"] and ln["unit_price"] > prev["unit_price"] * Decimal("1.25"):
                n += bool(_flag(org, "unusual_price_change", f"{r.external}: {ln['sku']} price up {((ln['unit_price'] / prev['unit_price']) - 1) * 100:.0f}% "
                                f"({prev['order__number']} → {ln['order__number']}).", relationship=r, dedupe=f"price-{r.pk}-{ln['order__number']}-{ln['sku']}"))
            last[ln["sku"]] = ln
    from apps.finance.models import PartnerAgreement

    for a in PartnerAgreement.objects.filter(organization=org, updated_at__gte=timezone.now() - timedelta(days=7), partner__isnull=False):
        prior = PartnerAgreement.objects.filter(organization=org, partner=a.partner).exclude(pk=a.pk).order_by("-created_at").first()
        if prior and abs(a.commission_pct - prior.commission_pct) >= 5:
            r = Relationship.objects.filter(partner=a.partner).first()
            n += bool(_flag(org, "unusual_commission_change", f"Commission for {a.partner} changed {prior.commission_pct}% → {a.commission_pct}%.", relationship=r,
                            dedupe=f"comm-{a.pk}"))
    return n


# ---------------------------------------------------------------------------------------------------------------------
# Analytics & home
# ---------------------------------------------------------------------------------------------------------------------
def concentration(org) -> list[dict]:
    """Dependency: share of supplier spend per category and share of shipments per carrier."""
    out = []
    from apps.procurement.models import PurchaseOrder

    rows = PurchaseOrder.objects.filter(organization=org).exclude(status__in=["draft", "pending_approval", "cancelled"]).values("category__name", "supplier__legal_name") \
        .annotate(t=Sum("total"))
    by_cat = {}
    for r in rows:
        by_cat.setdefault(r["category__name"], []).append((r["supplier__legal_name"], r["t"] or ZERO))
    for cat, sups in by_cat.items():
        total = sum(v for _, v in sups)
        top = max(sups, key=lambda x: x[1])
        if total:
            out.append({"area": f"Spend · {cat}", "top": top[0], "share_pct": round(top[1] / total * 100, 1), "total": total, "parties": len(sups)})
    from apps.supplychain.models import Shipment

    ships = Shipment.objects.filter(organization=org, created_at__gte=timezone.now() - timedelta(days=90), carrier__isnull=False).values("carrier__name").annotate(n=Count("id"))
    tot = sum(r["n"] for r in ships)
    if tot:
        top = max(ships, key=lambda r: r["n"])
        out.append({"area": "Shipments (90 days)", "top": top["carrier__name"], "share_pct": round(top["n"] / tot * 100, 1), "total": tot, "parties": len(ships)})
    return sorted(out, key=lambda x: -x["share_pct"])


def home(ctx) -> dict:
    org = ctx.organization
    from .core import document_expiry

    rel = Relationship.objects.filter(organization=org)
    partners, suppliers = rel.filter(kind__in=Relationship.PARTNER_KINDS), rel.filter(kind__in=Relationship.SUPPLIER_KINDS)
    docs = document_expiry(org)
    from apps.procurement.models import PurchaseOrder

    open_po = PurchaseOrder.objects.filter(organization=org, status__in=["approved", "sent", "confirmed", "partially_received"])
    pulse = [
        ("orgs", "Organizations", ExternalOrganization.objects.filter(organization=org).exclude(status="archived").count(), "/partners/organizations"),
        ("partners", "Active partners", partners.filter(status="active").count(), "/partners/relationships?side=partner"),
        ("suppliers", "Active suppliers", suppliers.filter(status="active").count(), "/partners/relationships?side=supplier"),
        ("onboarding", "In onboarding", rel.filter(status__in=["application", "under_review", "approved", "onboarding"]).count(), "/partners/onboarding"),
        ("suspended", "Suspended / restricted", rel.filter(status__in=["temporarily_suspended", "restricted", "under_investigation"]).count(), "/partners/relationships"),
        ("docs_expiring", "Documents expiring ≤30 d", sum(1 for d in docs if 0 <= d["days_left"] <= 30), "/partners/compliance"),
        ("docs_expired", "Documents expired", sum(1 for d in docs if d["days_left"] < 0), "/partners/compliance"),
        ("high_risk", "High-risk relationships", rel.filter(risk_level__in=["high", "critical"]).count(), "/partners/risk"),
        ("sla", "SLA breaches (30 d)", SlaBreach.objects.filter(sla__relationship__organization=org, occurred_at__gte=timezone.now() - timedelta(days=30)).count(),
         "/partners/performance"),
        ("disputes", "Open disputes", Dispute.objects.filter(organization=org).exclude(status__in=["resolved", "closed"]).count(), "/partners/cases"),
        ("flags", "Anomaly flags", RelationshipFlag.objects.filter(organization=org, status__in=["open", "investigating"]).count(), "/partners/risk"),
        ("open_pos", "Open purchase orders", open_po.count(), "/procurement/orders"),
    ]
    return {"pulse": [{"key": k, "label": lbl, "value": v, "path": p} for k, lbl, v, p in pulse],
            "by_kind": list(rel.exclude(status__in=["terminated", "offboarded", "archived"]).values("kind").annotate(n=Count("id")).order_by("-n")),
            "concentration": concentration(org)[:6] if ctx.has("partners.analytics.view") else [],
            "my_work": {"relationships": rel.filter(owner=ctx.user).count(), "capa": CorrectiveAction.objects.filter(organization=org, owner=ctx.user).exclude(status="closed").count()}}


# ---------------------------------------------------------------------------------------------------------------------
# Supplier portal (external users see only their own organization's records)
# ---------------------------------------------------------------------------------------------------------------------
def portal_link(ctx):
    from .models import ExternalUser

    ctx.require("partners.portal.use")
    link = ExternalUser.objects.filter(user=ctx.user, is_active=True, relationship__supplier__isnull=False,
                                       relationship__status__in=["active", "restricted"]).select_related("relationship__supplier", "external").first()
    if link is None:
        raise DomainError("This account isn't linked to an active supplier.", code="forbidden", status_code=403)
    return link


def portal_orders(ctx) -> list[dict]:
    from apps.procurement.models import PurchaseOrder

    link = portal_link(ctx)
    return [{"id": str(p.pk), "number": p.number, "status": p.get_status_display(), "total": p.total, "expected": p.expected_delivery, "confirmation": p.confirmation,
             "lines": [{"description": ln.description, "sku": ln.sku, "quantity": ln.quantity, "received": ln.received_qty} for ln in p.lines.all()]}
            for p in PurchaseOrder.objects.filter(supplier=link.relationship.supplier).exclude(status__in=["draft", "pending_approval"]).prefetch_related("lines")[:200]]


def portal_confirm(request, ctx, po_id, d: dict):
    """The supplier confirms (or proposes changes to) their own PO. Changes go back to procurement, never applied silently."""
    from apps.procurement.models import PurchaseOrder
    from apps.workspace.notify import notify

    link = portal_link(ctx)
    po = PurchaseOrder.objects.filter(pk=po_id, supplier=link.relationship.supplier).first()
    if po is None:
        raise DomainError("Not found.", code="not_found", status_code=404)
    if po.status not in ("sent", "approved"):
        raise DomainError("Only orders sent to you can be confirmed.", code="invalid_state", status_code=409)
    result = d.get("result")
    if result not in ("accepted", "accepted_with_changes", "rejected", "partially_accepted"):
        raise DomainError("Choose your response.", code="validation_error")
    po.confirmation, po.confirmation_note = result, str(d.get("note", ""))[:500]
    if d.get("confirmed_delivery"):
        from django.utils.dateparse import parse_date

        po.confirmed_delivery = parse_date(str(d["confirmed_delivery"]))
    if result == "accepted":
        po.status = "confirmed"
    po.save()
    if po.created_by:
        notify(po.created_by, "business", f"{po.number}: supplier {result.replace('_', ' ')} (portal)", body=po.confirmation_note[:200],
               link=f"/procurement/orders?open={po.pk}", module="procurement")
    record(request, "partners.portal.po_confirmed", category="data", module="partners", resource=po, new={"result": result, "via": "supplier portal"})
    return po

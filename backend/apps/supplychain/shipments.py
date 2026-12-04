"""Shipment lifecycle: create (manual, from Inventory dispatches / transfers, from Procurement POs and ASNs), tracking
events (idempotent, legal transitions only), ETA changes (predictions flagged), delivery attempts with proof, failed
delivery → reattempt / return, routes and stops, logistics cost and freight invoices to Finance."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.workflows import engine
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from .models import (Asn, Carrier, DeliveryAttempt, DeliveryOtp, EtaChange, LogisticsCost, LogisticsException, Route, RouteStop, ServiceLevel, Shipment,
                     ShipmentLine, SupplyNode, TrackingEvent, Vehicle)
from .network import estimate_cost, get, num, policy, supplier_node, warehouse_node

ZERO = Decimal("0")
S = Shipment.Status
# The only legal status changes. Delivered / failed for outbound shipments only through a delivery attempt.
FLOW = {
    "draft": {"planned", "cancelled"},
    "planned": {"ready", "pickup_assigned", "picked_up", "cancelled", "exception"},
    "ready": {"pickup_assigned", "picked_up", "cancelled", "exception"},
    "pickup_assigned": {"picked_up", "ready", "cancelled", "exception"},
    "picked_up": {"in_transit", "at_hub", "out_for_delivery", "delivered", "exception", "damaged", "lost"},
    "in_transit": {"at_hub", "out_for_delivery", "delivered", "exception", "damaged", "lost"},
    "at_hub": {"in_transit", "out_for_delivery", "exception", "damaged", "lost"},
    "out_for_delivery": {"delivered", "failed", "exception", "damaged", "lost"},
    "failed": {"out_for_delivery", "in_transit", "returned", "cancelled", "exception"},
    "exception": {"in_transit", "at_hub", "out_for_delivery", "returned", "lost", "damaged", "cancelled", "picked_up"},
    "damaged": {"returned", "in_transit", "lost"},
    "delivered": set(), "cancelled": set(), "returned": set(), "lost": set(),
}
# Other modules (Orders' customer timeline, Partner App) subscribe here; Supply Chain doesn't write their records.
SHIPMENT_LISTENERS: list = []


def scope_check(ctx, code, sh: Shipment):
    ctx.require(code, unit=sh.org_unit) if sh.org_unit_id else ctx.require(code)


def sc_exception(org, kind, description, *, shipment=None, severity="medium", source=("", ""), dedupe="", due_hours=None, org_unit=None):
    if dedupe and LogisticsException.objects.filter(organization=org, dedupe_key=dedupe, status__in=["open", "in_progress"]).exists():
        return None
    try:
        with transaction.atomic():
            return LogisticsException.objects.create(organization=org, number=num(org, "scx"), kind=kind, severity=severity, shipment=shipment,
                                                     description=description[:500], source_type=source[0], source_id=str(source[1] or ""), dedupe_key=dedupe[:160],
                                                     due_at=timezone.now() + timedelta(hours=due_hours) if due_hours else None,
                                                     org_unit=org_unit or (shipment.org_unit if shipment else None))
    except IntegrityError:
        return None


def _promise(sl: ServiceLevel | None, start=None, fallback_hours=48):
    hours = sl.delivery_hours if sl else fallback_hours
    return (start or timezone.now()) + timedelta(hours=hours)


def _new(org, *, direction, source: SupplyNode, destination=None, destination_text="", reference=("", "", ""), goods_owner=("click", "Click"), operator="click",
         carrier=None, service_level=None, lines=(), user=None, promised_at=None, declared_value=ZERO, **extra) -> Shipment:
    if reference[1]:
        existing = Shipment.objects.filter(organization=org, reference_type=reference[0], reference_id=str(reference[1]), direction=direction).first()
        if existing:
            return existing
    if destination is None and not destination_text.strip():
        raise DomainError("A shipment needs a destination.", code="validation_error")
    if carrier is not None and carrier.status != "active":
        raise DomainError(f"{carrier.name} isn't an active carrier.", code="carrier_inactive", status_code=409)
    with transaction.atomic():
        sh = Shipment.objects.create(organization=org, number=num(org, "shipment"), direction=direction, source=source, destination=destination,
                                     destination_text=destination_text[:300], reference_type=reference[0], reference_id=str(reference[1]),
                                     reference_label=str(reference[2])[:80], goods_owner_kind=goods_owner[0], goods_owner_name=goods_owner[1][:150],
                                     operator_kind=operator, carrier=carrier, service_level=service_level, created_by=user,
                                     promised_at=promised_at or _promise(service_level), declared_value=declared_value,
                                     org_unit=source.org_unit or (destination.org_unit if destination else None), status="planned", **extra)
        for desc, q, item, batch in lines:
            ShipmentLine.objects.create(shipment=sh, description=str(desc)[:200], quantity=q, item=item, batch_no=batch or "")
        if carrier is not None:
            est, _why = estimate_cost(carrier, kg=sh.weight_kg, packages=sh.package_count, mode=sh.mode)
            if est is not None:
                sh.cost_estimate = est
                sh.save(update_fields=["cost_estimate"])
        TrackingEvent.objects.create(shipment=sh, event_id="created", status="planned", occurred_at=timezone.now(), source="system", user=user,
                                     note=f"Created from {reference[2] or 'manual entry'}")
    return sh


def create_shipment(request, ctx, d: dict) -> Shipment:
    org = ctx.organization
    src = get(SupplyNode.objects.filter(organization=org, is_active=True), d.get("source_id"), "Choose where it leaves from.")
    ctx.require("supply_chain.shipment.create", unit=src.org_unit) if src.org_unit_id else ctx.require("supply_chain.shipment.create")
    dst = get(SupplyNode.objects.filter(organization=org), d["destination_id"]) if d.get("destination_id") else None
    direction = d.get("direction") or "outbound"
    if direction not in Shipment.Direction.values:
        raise DomainError("Choose the direction.", code="validation_error")
    owner_kind = d.get("goods_owner_kind")
    if owner_kind not in dict(Shipment._meta.get_field("goods_owner_kind").choices):
        raise DomainError("Say who owns the goods — Click is never assumed to be the owner.", code="owner_required")
    operator = d.get("operator_kind")
    if operator not in dict(Shipment._meta.get_field("operator_kind").choices):
        raise DomainError("Say who is responsible for moving it.", code="validation_error")
    carrier = get(Carrier.objects.filter(organization=org), d["carrier_id"]) if d.get("carrier_id") else None
    sl = ServiceLevel.objects.filter(organization=org, pk=d.get("service_level_id")).first() if d.get("service_level_id") else None
    lines = [(r.get("description") or "Goods", Decimal(str(r.get("quantity") or 1)), None, r.get("batch_no", "")) for r in d.get("lines") or []]
    if any(q <= 0 for _, q, _, _ in lines):
        raise DomainError("Quantities must be positive.", code="validation_error")
    sh = _new(org, direction=direction, source=src, destination=dst, destination_text=str(d.get("destination_text", "")),
              reference=("manual", "", str(d.get("reference", ""))[:80]), goods_owner=(owner_kind, str(d.get("goods_owner_name") or owner_kind.title())),
              operator=operator, carrier=carrier, service_level=sl, lines=lines, user=request.user,
              promised_at=parse_datetime(str(d.get("promised_at") or "")) or None, declared_value=Decimal(str(d.get("declared_value") or 0)),
              weight_kg=d.get("weight_kg") or None, package_count=int(d.get("package_count") or 1), mode=str(d.get("mode", ""))[:20],
              special_handling=d.get("special_handling") or [], tracking_number=str(d.get("tracking_number", ""))[:80])
    record(request, "supply_chain.shipment.created", category="data", module="supply_chain", resource=sh,
           new={"direction": direction, "owner": owner_kind, "operator": operator, "carrier": carrier.name if carrier else None})
    return sh


# ---------------------------------------------------------------------------------------------------------------------
# Hand-offs from Inventory and Procurement (registered in apps.py)
# ---------------------------------------------------------------------------------------------------------------------
def from_inventory(doc):
    """Inventory dispatched goods (fulfillment) or shipped a transfer: create the matching shipment, once."""
    from apps.inventory.models import FulfillmentOrder, TransferOrder

    if isinstance(doc, FulfillmentOrder):
        if doc.order_id is None and not doc.destination:
            return None
        sh = _new(doc.organization, direction="outbound", source=warehouse_node(doc.warehouse), destination_text=doc.destination or "Customer address",
                  reference=("inventory.fulfillment", doc.pk, doc.reference_label or doc.number), goods_owner=(_owner_party(doc.owner), doc.owner.name),
                  operator="carrier" if doc.carrier else "click", fulfillment=doc, order=doc.order,
                  lines=[(ln.item.name, ln.dispatched_qty, ln.item, "") for ln in doc.lines.select_related("item") if ln.dispatched_qty > 0],
                  tracking_number=doc.tracking, package_count=max(doc.packages.count(), 1),
                  service_level=ServiceLevel.objects.filter(organization=doc.organization, code="STANDARD").first())
        record_event(sh, "picked_up", event_id=f"fo-dispatched-{doc.pk}", source="system", note=f"Dispatched from {doc.warehouse.code}")
        return sh
    if isinstance(doc, TransferOrder):
        sh = _new(doc.organization, direction="transfer", source=warehouse_node(doc.from_warehouse), destination=warehouse_node(doc.to_warehouse),
                  reference=("inventory.transfer", doc.pk, doc.number), goods_owner=(_owner_party(doc.owner), doc.owner.name), operator="click", transfer=doc,
                  lines=[(ln.item.name, ln.shipped_qty, ln.item, ln.batch_no) for ln in doc.lines.select_related("item")], tracking_number=doc.tracking,
                  service_level=ServiceLevel.objects.filter(organization=doc.organization, code="TRANSFER_STD").first())
        record_event(sh, "picked_up", event_id=f"to-picked-{doc.pk}", source="system", note=f"Left {doc.from_warehouse.code}")
        sh.refresh_from_db()
        record_event(sh, "in_transit", event_id=f"to-shipped-{doc.pk}", source="system", note=f"Shipped {doc.from_warehouse.code} → {doc.to_warehouse.code}")
        return sh
    return None


def _owner_party(owner) -> str:
    return {"click": "click", "partner": "partner", "consignment": "supplier", "third_party": "third_party"}[owner.kind]


def inbound_for_po(po, *, user=None) -> Shipment | None:
    """Expected inbound goods for an approved purchase order (no services). Goods belong to the supplier until delivered."""
    from apps.inventory.setup import receiving_warehouse

    if po.category.is_service:
        return None
    w = receiving_warehouse(po.organization, po)
    dest = warehouse_node(w) if w else None
    promised = timezone.make_aware(datetime.combine(po.expected_delivery, time(18, 0))) if po.expected_delivery else None
    return _new(po.organization, direction="inbound", source=supplier_node(po.supplier), destination=dest,
                destination_text="" if dest else (po.delivery_location or "Click receiving"), reference=("procurement.order", po.pk, po.number),
                goods_owner=("supplier", str(po.supplier)), operator="supplier", purchase_order=po, promised_at=promised, user=user,
                lines=[(ln.description, ln.quantity, None, "") for ln in po.lines.all()], declared_value=po.subtotal,
                service_level=ServiceLevel.objects.filter(organization=po.organization, code="INBOUND_STD").first())


def create_asn(request, ctx, d: dict) -> Asn:
    """Supplier's advance shipping notice: what's coming, when, with which carrier and tracking."""
    ctx.require("supply_chain.inbound.manage")
    from apps.procurement.models import PurchaseOrder

    po = get(PurchaseOrder.objects.filter(organization=ctx.organization, status__in=["approved", "sent", "confirmed", "partially_received"]).select_related(
        "supplier", "category", "org_unit"), d.get("purchase_order_id"), "Choose an open purchase order.")
    expected = parse_datetime(str(d.get("expected_at") or ""))
    if not expected:
        raise DomainError("Enter the expected arrival.", code="validation_error")
    lines = d.get("lines") or [{"po_line_id": str(ln.pk), "sku": ln.sku, "quantity": str(ln.quantity - ln.received_qty)} for ln in po.lines.all()]
    po_lines = {str(ln.pk): ln for ln in po.lines.all()}
    for r in lines:
        ln = po_lines.get(str(r.get("po_line_id")))
        if ln is None or Decimal(str(r.get("quantity") or 0)) <= 0 or Decimal(str(r["quantity"])) > ln.quantity - ln.received_qty:
            raise DomainError("ASN quantities must be within what is still to be received on the PO.", code="validation_error")
    with transaction.atomic():
        sh = inbound_for_po(po, user=request.user)
        if sh is None:
            raise DomainError("Service orders have no shipment.", code="validation_error")
        if hasattr(sh, "asn"):
            raise DomainError(f"{po.number} already has ASN {sh.asn.number}.", code="duplicate", status_code=409)
        carrier = get(Carrier.objects.filter(organization=ctx.organization), d["carrier_id"]) if d.get("carrier_id") else None
        sh.carrier, sh.tracking_number = carrier, str(d.get("tracking_number", ""))[:80]
        sh.package_count, sh.status = int(d.get("package_count") or sh.package_count), "ready"
        sh.operator_kind = "carrier" if carrier else "supplier"
        sh.save()
        set_eta(sh, expected, is_prediction=False, reason="Supplier ASN", user=request.user)
        asn = Asn.objects.create(organization=ctx.organization, number=num(ctx.organization, "asn"), purchase_order=po, shipment=sh, expected_at=expected,
                                 supplier_reference=str(d.get("supplier_reference", ""))[:80], lines=lines, created_by=request.user)
    record(request, "supply_chain.asn.created", category="data", module="supply_chain", resource=asn, new={"po": po.number, "expected": expected.isoformat()})
    return asn


# ---------------------------------------------------------------------------------------------------------------------
# Tracking, ETA, delivery
# ---------------------------------------------------------------------------------------------------------------------
def record_event(sh: Shipment, status: str, *, event_id: str, source: str, at=None, location="", note="", user=None, allow_delivery=False) -> TrackingEvent:
    """Idempotent: the same event id never applies twice. Only legal transitions; outbound delivery needs an attempt + proof."""
    with transaction.atomic():
        sh = Shipment.objects.select_for_update().get(pk=sh.pk)
        done = sh.events.filter(event_id=event_id).first()
        if done:
            return done
        if status == sh.status:
            raise DomainError(f"Already {sh.get_status_display().lower()}.", code="no_change", status_code=409)
        if status not in FLOW.get(sh.status, set()):
            raise DomainError(f"{sh.number} can't go from {sh.get_status_display()} to {S(status).label}.", code="invalid_transition", status_code=409)
        if status in ("delivered", "failed") and sh.direction in ("outbound", "return") and not allow_delivery:
            raise DomainError("Record deliveries through a delivery attempt (with proof).", code="attempt_required", status_code=409)
        when = at or timezone.now()
        if when > timezone.now() + timedelta(minutes=10):
            raise DomainError("Events can't be in the future.", code="validation_error")
        ev = TrackingEvent.objects.create(shipment=sh, event_id=event_id[:120], status=status, occurred_at=when, location=location[:150], source=source,
                                          note=note[:300], user=user)
        sh.status, sh.last_event_at = status, when
        if status == "picked_up" and not sh.picked_up_at:
            sh.picked_up_at = when
        if status == "delivered":
            sh.delivered_at = when
        sh.save()
        if status in ("damaged", "lost", "exception"):
            sc_exception(sh.organization, {"damaged": "damaged_shipment", "lost": "lost_shipment", "exception": "shipment_exception"}[status],
                         f"{sh.number}: {S(status).label.lower()}{(' — ' + note) if note else ''}", shipment=sh, severity="high",
                         source=("supply_chain.shipment", sh.pk), dedupe=f"{status}-{sh.pk}", due_hours=24)
    for fn in SHIPMENT_LISTENERS:
        fn(sh, ev)
    return ev


def update_status(request, ctx, sh: Shipment, d: dict) -> TrackingEvent:
    scope_check(ctx, "supply_chain.tracking.update", sh)
    key = str(d.get("idempotency_key") or d.get("event_id") or f"u-{request.user.pk}-{secrets.token_hex(6)}")
    ev = record_event(sh, d.get("status"), event_id=key, source=d.get("source") if d.get("source") in ("scan", "manual") else "manual",
                      at=parse_datetime(str(d.get("occurred_at") or "")) or None, location=str(d.get("location", "")), note=str(d.get("note", "")), user=request.user)
    record(request, "supply_chain.shipment.status", category="data", module="supply_chain", resource=sh, new={"status": ev.status, "event": ev.event_id})
    return ev


def set_eta(sh: Shipment, new_eta, *, is_prediction: bool, reason="", user=None) -> EtaChange:
    old = sh.eta
    ch = EtaChange.objects.create(shipment=sh, old_eta=old, new_eta=new_eta, is_prediction=is_prediction, reason=reason[:200], by=user)
    Shipment.objects.filter(pk=sh.pk).update(eta=new_eta, eta_is_estimate=is_prediction)
    sh.eta, sh.eta_is_estimate = new_eta, is_prediction
    slip = policy(sh.organization).eta_slip_minutes
    ref = old or sh.promised_at
    if ref and new_eta > ref + timedelta(minutes=slip):
        sc_exception(sh.organization, "eta_slip", f"{sh.number}: ETA moved to {timezone.localtime(new_eta):%d %b %H:%M} "
                     f"({'estimate' if is_prediction else 'confirmed'}). {reason}", shipment=sh, source=("supply_chain.shipment", sh.pk),
                     dedupe=f"eta-{sh.pk}-{new_eta:%Y%m%d%H}", due_hours=4)
    return ch


def change_eta(request, ctx, sh: Shipment, d: dict):
    scope_check(ctx, "supply_chain.tracking.update", sh)
    new = parse_datetime(str(d.get("eta") or ""))
    if not new:
        raise DomainError("Enter the new ETA.", code="validation_error")
    reason = str(d.get("reason", "")).strip()
    if not reason:
        raise DomainError("Say why the ETA changed (carrier update, delay reason …).", code="validation_error")
    ch = set_eta(sh, new, is_prediction=bool(d.get("is_estimate")), reason=reason, user=request.user)
    if d.get("delay_reason"):
        Shipment.objects.filter(pk=sh.pk).update(delay_reason=str(d["delay_reason"])[:40])
    record(request, "supply_chain.eta.changed", category="data", module="supply_chain", resource=sh, old={"eta": str(ch.old_eta)}, new={"eta": str(new), "reason": reason})
    return ch


def _hash(code: str, sh: Shipment) -> str:
    return hashlib.sha256(f"{sh.pk}:{code}".encode()).hexdigest()


def issue_otp(request, ctx, sh: Shipment) -> dict:
    """Delivery OTP: sent to the customer for order shipments; otherwise returned once to the dispatcher to hand to the recipient."""
    scope_check(ctx, "supply_chain.delivery.assign", sh)
    if sh.status not in ("out_for_delivery", "failed", "in_transit", "at_hub", "picked_up"):
        raise DomainError("Issue the OTP when the shipment is on its way.", code="invalid_state", status_code=409)
    code = f"{secrets.randbelow(10**6):06d}"
    DeliveryOtp.objects.update_or_create(shipment=sh, defaults={"code_hash": _hash(code, sh), "expires_at": timezone.now() + timedelta(hours=24), "tries": 0})
    record(request, "supply_chain.otp.issued", category="security", module="supply_chain", resource=sh)
    if sh.order_id:
        from apps.notifications.services import notify as notify_customer

        notify_customer(sh.order.customer, "orders", f"Delivery code for order {sh.order.number}", f"Share {code} with the delivery partner only at delivery.",
                        link_path="/account/orders")
        return {"sent_to": "customer", "code": None}
    return {"sent_to": "dispatcher", "code": code}


def attempt(request, ctx, sh: Shipment, d: dict) -> DeliveryAttempt:
    """A delivery attempt. Delivered needs proof (OTP / signature / photo per service level and value); failed needs a
    structured reason and a next step. Idempotent per client key (double taps, retries)."""
    scope_check(ctx, "supply_chain.delivery.confirm", sh)
    key = str(d.get("idempotency_key") or "")
    if key and sh.events.filter(event_id=f"att-{key}").exists():
        return sh.delivery_attempts.order_by("-number").first()
    if sh.status != "out_for_delivery":
        raise DomainError("Only shipments out for delivery can be delivered or failed.", code="invalid_state", status_code=409)
    outcome = d.get("outcome")
    pol = policy(sh.organization)
    with transaction.atomic():
        n = sh.delivery_attempts.count() + 1
        att = DeliveryAttempt(shipment=sh, number=n, outcome=outcome, by=request.user, note=str(d.get("note", ""))[:300],
                              recipient_name=str(d.get("recipient_name", ""))[:120], latitude=d.get("latitude") or None, longitude=d.get("longitude") or None)
        if outcome == "delivered":
            needed = set(sh.service_level.proof_required if sh.service_level_id else [])
            if sh.declared_value >= pol.otp_above_value:
                needed.add("otp_or_signature")
            method = d.get("proof_method") or "none"
            if method == "otp":
                otp = DeliveryOtp.objects.select_for_update().filter(shipment=sh).first()
                if otp is None or otp.expires_at < timezone.now() or otp.tries >= 5:
                    raise DomainError("No valid delivery code — issue a new one.", code="otp_invalid", status_code=409)
                if _hash(str(d.get("otp", "")).strip(), sh) != otp.code_hash:
                    otp.tries += 1
                    otp.save(update_fields=["tries"])
                    raise DomainError("That code doesn't match.", code="otp_mismatch", status_code=409)
                att.otp_verified = True
                otp.delete()
            elif method in ("signature", "photo"):
                if not d.get("proof_document_id"):
                    raise DomainError("Attach the signature / photo (uploaded to Documents).", code="proof_required")
                att.proof_document_id = d["proof_document_id"]
            if ("otp" in needed and not att.otp_verified) or ("otp_or_signature" in needed and not (att.otp_verified or method == "signature")) \
                    or ("signature" in needed and method != "signature") or ("photo" in needed and method not in ("photo", "signature")):
                raise DomainError("This delivery needs " + (" and ".join(sorted(x.replace("_", " ") for x in needed))) + " as proof.", code="proof_required")
            if not att.recipient_name:
                raise DomainError("Enter who received it.", code="validation_error")
            att.proof_method = method
            att.save()
            record_event(sh, "delivered", event_id=f"att-{key or att.pk}", source="scan" if d.get("scan") else "manual", note=f"Delivered to {att.recipient_name}",
                         user=request.user, allow_delivery=True)
        elif outcome == "failed":
            reason = d.get("failure_reason")
            if reason not in DeliveryAttempt.Failure.values:
                raise DomainError("Choose why the delivery failed.", code="validation_error")
            nxt = d.get("next_action")
            if nxt not in ("reattempt", "return", "cancel"):
                raise DomainError("Choose what happens next: reattempt, return or cancel.", code="validation_error")
            att.failure_reason, att.next_action = reason, nxt
            att.reattempt_at = parse_datetime(str(d.get("reattempt_at") or "")) or None
            att.reattempt_cost = Decimal(str(d.get("reattempt_cost") or 0))
            if nxt == "reattempt" and n >= pol.max_attempts:
                raise DomainError(f"{n} attempts made (limit {pol.max_attempts}). Return or cancel instead.", code="attempt_limit", status_code=409)
            att.save()
            record_event(sh, "failed", event_id=f"att-{key or att.pk}", source="manual", note=f"{att.get_failure_reason_display()} → {nxt}", user=request.user,
                         allow_delivery=True)
            Shipment.objects.filter(pk=sh.pk).update(attempts=n)
            if att.reattempt_cost > 0:
                LogisticsCost.objects.create(organization=sh.organization, shipment=sh, carrier=sh.carrier, kind="failed_delivery", amount=att.reattempt_cost,
                                             basis="estimate", note=f"Reattempt {n + 1}", created_by=request.user)
                if att.reattempt_cost >= pol.reattempt_cost_approval:
                    engine.submit(request, "supply_chain.reattempt", title=f"Reattempt cost {sh.number}", amount=att.reattempt_cost,
                                  description=f"{att.get_failure_reason_display()} — attempt {n}", org_unit=sh.org_unit, resource_type="supply_chain.shipment",
                                  resource_id=str(sh.pk))
            if n >= 2:
                sc_exception(sh.organization, "repeated_failed_delivery", f"{sh.number}: {n} failed attempts (last: {att.get_failure_reason_display()}).",
                             shipment=sh, severity="high", source=("supply_chain.shipment", sh.pk), dedupe=f"failed-{sh.pk}-{n}", due_hours=12)
            if nxt == "return":
                record_event(sh, "in_transit", event_id=f"rto-{att.pk}", source="system", note="Returning to origin", user=request.user)
            elif nxt == "cancel":
                record_event(sh, "cancelled", event_id=f"cancel-{att.pk}", source="system", note="Cancelled after failed delivery", user=request.user)
        else:
            raise DomainError("Choose delivered or failed.", code="validation_error")
    record(request, "supply_chain.delivery.attempt", category="data", module="supply_chain", resource=sh,
           new={"attempt": n, "outcome": outcome, "proof": att.proof_method, "reason": att.failure_reason})
    return att


def reattempt(request, ctx, sh: Shipment, d: dict):
    """Failed → out for delivery again (same shipment; never a duplicate order). New route / driver optional."""
    scope_check(ctx, "supply_chain.delivery.assign", sh)
    if sh.status != "failed":
        raise DomainError("Only failed deliveries can be reattempted.", code="invalid_state", status_code=409)
    last = sh.delivery_attempts.order_by("-number").first()
    if last and last.next_action != "reattempt":
        raise DomainError(f"The last attempt chose “{last.get_next_action_display()}”.", code="invalid_state", status_code=409)
    if d.get("driver_name") is not None:
        Shipment.objects.filter(pk=sh.pk).update(driver_name=str(d["driver_name"])[:120])
    return record_event(sh, "out_for_delivery", event_id=str(d.get("idempotency_key") or f"re-{sh.pk}-{sh.attempts}"), source="manual",
                        note=str(d.get("instructions", ""))[:300] or "Reattempt", user=request.user)


# ---------------------------------------------------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------------------------------------------------
def create_route(request, ctx, d: dict) -> Route:
    org = ctx.organization
    origin = get(SupplyNode.objects.filter(organization=org), d.get("origin_id"), "Choose where the route starts.")
    ctx.require("supply_chain.route.plan", unit=origin.org_unit) if origin.org_unit_id else ctx.require("supply_chain.route.plan")
    ships = list(Shipment.objects.filter(organization=org, pk__in=d.get("shipment_ids") or []).exclude(status__in=Shipment.TERMINAL))
    if not ships:
        raise DomainError("Add open shipments to the route.", code="validation_error")
    vehicle = get(Vehicle.objects.filter(organization=org), d["vehicle_id"]) if d.get("vehicle_id") else None
    if vehicle and vehicle.status in ("maintenance", "inactive"):
        raise DomainError(f"{vehicle.registration} is {vehicle.get_status_display().lower()}.", code="vehicle_unavailable", status_code=409)
    if vehicle and vehicle.capacity_packages and sum(s.package_count for s in ships) > vehicle.capacity_packages:
        raise DomainError(f"{vehicle.registration} carries {vehicle.capacity_packages} packages; this route has {sum(s.package_count for s in ships)}.",
                          code="over_capacity", status_code=409)
    driver_kind = d.get("driver_kind") or ""
    if driver_kind and driver_kind not in ("employee", "contractor", "partner", "carrier"):
        raise DomainError("Choose who drives (employee, contractor, partner, carrier worker).", code="validation_error")
    with transaction.atomic():
        r = Route.objects.create(organization=org, number=num(org, "route"), date=d.get("date") or timezone.localdate(), origin=origin, vehicle=vehicle,
                                 carrier_id=d.get("carrier_id") or None, driver_kind=driver_kind, driver_user_id=d.get("driver_user_id") or None,
                                 driver_partner_id=d.get("driver_partner_id") or None, driver_name=str(d.get("driver_name", ""))[:120],
                                 estimated_km=d.get("estimated_km") or None, planned_by=request.user, org_unit=origin.org_unit)
        RouteStop.objects.create(route=r, sequence=1, kind="pickup", node=origin, address=origin.address)
        for i, sh in enumerate(ships, start=2):
            RouteStop.objects.create(route=r, sequence=i, kind="return" if sh.direction == "return" else "delivery", shipment=sh, node=sh.destination,
                                     address=sh.destination_text or (sh.destination.address if sh.destination_id else ""))
            Shipment.objects.filter(pk=sh.pk).update(route=r, vehicle=vehicle, driver_name=r.driver_name, driver_partner_id=r.driver_partner_id)
            if sh.status in ("planned", "ready"):
                record_event(sh, "pickup_assigned", event_id=f"route-{r.pk}", source="system", note=f"On route {r.number}", user=request.user)
        if vehicle:
            Vehicle.objects.filter(pk=vehicle.pk).update(status="in_use")
    record(request, "supply_chain.route.created", category="data", module="supply_chain", resource=r, new={"stops": len(ships) + 1})
    return r


def stop_update(request, ctx, stop: RouteStop, action: str):
    r = stop.route
    ctx.require("supply_chain.route.assign", unit=r.org_unit) if r.org_unit_id else ctx.require("supply_chain.route.assign")
    now = timezone.now()
    with transaction.atomic():
        if action == "arrive":
            stop.arrived_at, stop.status = now, "arrived"
            if r.status == "planned":
                r.status, r.started_at = "in_progress", now
                r.save(update_fields=["status", "started_at"])
        elif action == "depart":
            stop.departed_at, stop.status = now, "done"
            if stop.kind == "pickup":
                for sh in r.shipments.filter(status__in=["pickup_assigned", "ready", "planned"]):
                    record_event(sh, "picked_up", event_id=f"route-pick-{r.pk}", source="scan", user=request.user, note=f"Picked up on {r.number}")
                    record_event(sh, "out_for_delivery" if sh.direction in ("outbound", "return") else "in_transit", event_id=f"route-out-{r.pk}",
                                 source="system", user=request.user)
        elif action == "skip":
            stop.status = "skipped"
        else:
            raise DomainError("Unknown stop action.", code="validation_error")
        stop.save()
        if not r.stops.filter(status__in=["pending", "arrived"]).exists():
            r.status, r.completed_at = "completed", now
            r.save(update_fields=["status", "completed_at"])
            if r.vehicle_id:
                Vehicle.objects.filter(pk=r.vehicle_id).update(status="available")
    return stop


# ---------------------------------------------------------------------------------------------------------------------
# Cost & freight invoices (Finance owns accounting)
# ---------------------------------------------------------------------------------------------------------------------
def add_cost(request, ctx, sh: Shipment, d: dict) -> LogisticsCost:
    scope_check(ctx, "supply_chain.cost.manage", sh)
    kind = d.get("kind")
    if kind not in LogisticsCost.Kind.values:
        raise DomainError("Choose the cost type.", code="validation_error")
    amount = Decimal(str(d.get("amount") or 0))
    if amount <= 0:
        raise DomainError("Enter an amount.", code="validation_error")
    c = LogisticsCost.objects.create(organization=sh.organization, shipment=sh, carrier=sh.carrier, kind=kind, amount=amount, basis=d.get("basis") or "actual",
                                     bearer=d.get("bearer") or "click", note=str(d.get("note", ""))[:300], created_by=request.user)
    record(request, "supply_chain.cost.added", category="data", module="supply_chain", resource=sh, new={"kind": kind, "amount": str(amount), "bearer": c.bearer})
    return c


def freight_invoice(request, ctx, carrier: Carrier, d: dict):
    """Carrier invoice → checked against the shipments' recorded costs → approval → Finance vendor bill (draft)."""
    ctx.require("supply_chain.cost.manage")
    if carrier.supplier_id is None:
        raise DomainError("This carrier has no supplier record, so Finance can't bill it. Link it in Procurement first.", code="supplier_required")
    ref = str(d.get("invoice_number", "")).strip()
    amount = Decimal(str(d.get("amount") or 0))
    if not ref or amount <= 0:
        raise DomainError("Enter the carrier's invoice number and amount.", code="validation_error")
    ships = list(Shipment.objects.filter(organization=ctx.organization, carrier=carrier, pk__in=d.get("shipment_ids") or []))
    if not ships:
        raise DomainError("Choose the shipments this invoice covers.", code="validation_error")
    expected = sum((c.amount for c in LogisticsCost.objects.filter(shipment__in=ships, carrier=carrier, finance_bill__isnull=True, bearer="click")), ZERO) \
        or sum((s.cost_estimate for s in ships), ZERO)
    variance = amount - expected
    appr = engine.submit(request, "supply_chain.freight", title=f"Freight {carrier.name} {ref}", amount=amount,
                         description=f"{len(ships)} shipments · expected ₹{expected:,.2f} · variance ₹{variance:,.2f}", resource_type="supply_chain.carrier",
                         resource_id=str(carrier.pk), metadata={"invoice_number": ref[:60], "amount": str(amount), "shipments": [str(s.pk) for s in ships],
                                                               "expected": str(expected)})
    record(request, "supply_chain.freight.submitted", category="data", module="supply_chain", resource=carrier,
           new={"invoice": ref, "amount": str(amount), "variance": str(variance)})
    return {"approval_id": str(appr.pk), "expected": expected, "variance": variance}


@on_decision("supply_chain.freight")
def _freight_decided(req, outcome):
    if outcome != "approved":
        return
    from apps.finance import services as fin

    m = req.metadata or {}
    carrier = Carrier.objects.filter(pk=req.resource_id).select_related("supplier").first()
    if carrier is None or carrier.supplier_id is None:
        return
    ships = list(Shipment.objects.filter(pk__in=m.get("shipments", [])))
    inv = fin.create_invoice(None, None, {"organization": carrier.organization, "party_name": str(carrier.supplier), "party_type": "supplier", "party_id": str(carrier.supplier_id),
                                          "supplier_invoice_number": m["invoice_number"], "terms_days": carrier.supplier.payment_terms_days,
                                          "lines": [{"description": f"Freight — {', '.join(s.number for s in ships)[:180]}", "quantity": 1,
                                                     "unit_price": m["amount"], "account_key": "freight"}]},
                             kind="vendor_bill", created_by=req.requested_by,
                             source={"module": "supply_chain", "type": "supply_chain.freight", "id": req.pk, "label": m["invoice_number"]})
    LogisticsCost.objects.filter(shipment__in=ships, carrier=carrier, finance_bill__isnull=True).update(finance_bill=inv)
    for s in ships:
        if not LogisticsCost.objects.filter(shipment=s, basis="invoice").exists():
            LogisticsCost.objects.create(organization=s.organization, shipment=s, carrier=carrier, kind="carrier_charge", basis="invoice", finance_bill=inv,
                                         amount=(Decimal(m["amount"]) / len(ships)).quantize(Decimal("0.01")), note=f"Allocated from {m['invoice_number']}")
    notify(req.requested_by, "approval_result", f"Freight invoice {m['invoice_number']} sent to Finance as {inv.number}", link="/finance/payables",
           module="supply_chain")


def sync(org) -> dict:
    """Keeps shipments in step with their source documents (idempotent): approved POs → inbound, receipts → delivered,
    transfers received → delivered, dispatches the listener missed → outbound."""
    from apps.inventory.models import FulfillmentOrder, TransferOrder
    from apps.procurement.models import PurchaseOrder

    made = closed = 0
    for po in PurchaseOrder.objects.filter(organization=org, status__in=["approved", "sent", "confirmed", "partially_received", "received", "closed"]) \
            .select_related("supplier", "category", "org_unit").prefetch_related("lines")[:2000]:
        sh = Shipment.objects.filter(organization=org, reference_type="procurement.order", reference_id=str(po.pk)).first()
        if sh is None and po.status in ("approved", "sent", "confirmed"):
            made += bool(inbound_for_po(po))
            continue
        if sh and po.status in ("received", "closed") and sh.status not in Shipment.TERMINAL:
            if sh.status in ("planned", "ready", "pickup_assigned"):
                record_event(sh, "picked_up", event_id=f"po-picked_up-{po.pk}", source="system", note="Implied by receipt")
                sh.refresh_from_db()
            if "delivered" in FLOW.get(sh.status, set()):
                record_event(sh, "delivered", event_id=f"po-delivered-{po.pk}", source="system", note=f"{po.number} received")
                closed += 1
    for t in TransferOrder.objects.filter(organization=org, status="received"):
        sh = Shipment.objects.filter(organization=org, reference_type="inventory.transfer", reference_id=str(t.pk)).first()
        if sh and sh.status in ("in_transit", "at_hub"):
            record_event(sh, "delivered", event_id=f"to-received-{t.pk}", source="system", at=t.received_at, note=f"{t.number} received")
            closed += 1
    for fo in FulfillmentOrder.objects.filter(organization=org, status="dispatched", dispatched_at__gte=timezone.now() - timedelta(days=7)):
        if not Shipment.objects.filter(organization=org, reference_type="inventory.fulfillment", reference_id=str(fo.pk)).exists():
            made += bool(from_inventory(fo))
    return {"created": made, "closed": closed}

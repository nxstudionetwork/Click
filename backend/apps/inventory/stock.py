"""The inventory ledger engine. The ONLY code that changes StockBalance.

Every change is a StockMove (immutable) + balance updates in one transaction, with:
  • idempotency — the same idempotency key never moves stock twice (network retries, double scans);
  • row locks on the balances it touches (concurrent picks / counts can't oversell or go negative);
  • ownership carried through — Click, partner, consignment and third-party stock never mix;
  • Finance postings only for Click-owned value (partner / consignment stock is never a Click asset).

Available = on hand in state "available" − active reservations. Other states (inspection, quarantine, damaged,
expired, blocked, returned, in transit, missing) are never available.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import F, Q, Sum
from django.utils import timezone

from apps.core.api.exceptions import DomainError

from .models import (Batch, InventoryItem, InventoryPolicy, Location, Reservation, SerialNumber, StockBalance, StockMove, StockOwner, StockState,
                     Warehouse)

ZERO = Decimal("0")
CENT = Decimal("0.01")
NOT_PICKABLE = ("transit", "receiving", "returns", "quarantine", "dispatch")


def dq(v, field="quantity") -> Decimal:
    try:
        d = Decimal(str(v))
    except (InvalidOperation, TypeError, ValueError):
        raise DomainError("Enter a valid quantity.", code="validation_error", details={field: ["Enter a valid quantity."]})
    if not d.is_finite():
        raise DomainError("Enter a valid quantity.", code="validation_error", details={field: ["Enter a valid quantity."]})
    return d.quantize(Decimal("0.001"))


def policy(org) -> InventoryPolicy:
    p, _ = InventoryPolicy.objects.get_or_create(organization=org, defaults={
        "expiry_alert_days": [90, 30, 7], "aging_buckets": [30, 60, 90, 180, 365], "unavailable_states": []})
    return p


def click_owner(org) -> StockOwner:
    o = StockOwner.objects.filter(organization=org, kind=StockOwner.Kind.CLICK).first()
    if o is None:
        try:
            with transaction.atomic():
                o = StockOwner.objects.create(organization=org, kind=StockOwner.Kind.CLICK, name=f"{org.name} (Click-owned)")
        except IntegrityError:
            o = StockOwner.objects.get(organization=org, kind=StockOwner.Kind.CLICK)
    return o


def area(warehouse: Warehouse, kind: str) -> Location:
    """The warehouse's operational area of a kind (receiving / staging / dispatch / quarantine / returns / transit)."""
    loc = warehouse.locations.filter(kind=kind, is_active=True).order_by("code").first()
    if loc is None:
        loc, _ = Location.objects.get_or_create(warehouse=warehouse, code=kind.upper()[:12], defaults={"kind": kind, "name": kind.title()})
    return loc


def _check_uom(item: InventoryItem, qty: Decimal):
    if item.uom.decimals == 0 and qty != qty.to_integral_value():
        raise DomainError(f"{item.uom.code} is counted in whole units for {item.sku}.", code="invalid_uom_quantity")


def _lock_balance(item, location, owner, batch_no, state, *, create=False) -> StockBalance | None:
    qs = StockBalance.objects.select_for_update().filter(item=item, location=location, owner=owner, batch_no=batch_no or "", state=state)
    b = qs.first()
    if b is None and create:
        try:
            with transaction.atomic():
                b = StockBalance.objects.create(organization=item.organization, item=item, warehouse=location.warehouse, location=location, owner=owner,
                                                batch_no=batch_no or "", state=state, quantity=ZERO, first_received_at=timezone.now())
        except IntegrityError:
            pass
        b = qs.first()
    return b


def move(org, *, kind: str, item: InventoryItem, quantity, owner: StockOwner, from_location: Location | None = None, from_state: str = "",
         to_location: Location | None = None, to_state: str = "", to_owner: StockOwner | None = None, batch_no: str = "", expiry_date=None,
         serials: list | None = None, unit_cost=None, reason_code: str = "", note: str = "", reference=("", "", ""), user=None, approval=None,
         idempotency_key: str = "", occurred_at=None) -> StockMove:
    """Post one movement. from_* None = stock entering Inventory; to_* None = stock leaving Inventory."""
    qty = dq(quantity)
    if qty <= 0:
        raise DomainError("Quantity must be more than zero.", code="validation_error")
    if from_location is None and to_location is None:
        raise DomainError("A movement needs a source or a destination.", code="validation_error")
    if item.organization_id != org.pk or owner.organization_id != org.pk:
        raise DomainError("Not found.", code="not_found", status_code=404)
    for loc in (from_location, to_location):
        if loc is not None and loc.warehouse.organization_id != org.pk:
            raise DomainError("Not found.", code="not_found", status_code=404)
    _check_uom(item, qty)
    serials = [str(s).strip() for s in (serials or []) if str(s).strip()]
    if item.track_serial and kind not in (StockMove.Kind.STATE,) and serials and len(serials) != qty:
        raise DomainError(f"{item.sku} is serial-controlled: give exactly {qty:g} serial numbers.", code="serials_required")
    if item.track_serial and not serials and kind in (StockMove.Kind.RECEIPT, StockMove.Kind.OPENING):
        raise DomainError(f"{item.sku} is serial-controlled: scan or enter the serial numbers.", code="serials_required")
    if item.track_batch and not batch_no and kind in (StockMove.Kind.RECEIPT, StockMove.Kind.OPENING):
        raise DomainError(f"{item.sku} is batch-controlled: enter the batch / lot number.", code="batch_required")
    from_state = from_state or (StockState.AVAILABLE if from_location else "")
    to_state = to_state or (StockState.AVAILABLE if to_location else "")
    pol = policy(org)
    with transaction.atomic():
        if idempotency_key:
            done = StockMove.objects.filter(organization=org, idempotency_key=idempotency_key).first()
            if done is not None:
                return done
        InventoryItem.objects.select_for_update().filter(pk=item.pk).first()  # serialize postings per SKU
        item.refresh_from_db(fields=["avg_cost"])
        cost = Decimal(str(unit_cost)) if unit_cost not in (None, "") else item.avg_cost
        now = occurred_at or timezone.now()
        if batch_no and (expiry_date or kind in (StockMove.Kind.RECEIPT, StockMove.Kind.OPENING)):
            b, created = Batch.objects.get_or_create(item=item, number=batch_no, defaults={"expiry_date": expiry_date, "received_on": timezone.localdate(),
                                                                                           "unit_cost": cost})
            if not created and expiry_date and b.expiry_date != expiry_date:
                if b.expiry_date:
                    raise DomainError(f"Batch {batch_no} already has expiry {b.expiry_date}. A batch has one expiry date.", code="batch_expiry_conflict")
                b.expiry_date = expiry_date
                b.save(update_fields=["expiry_date", "updated_at"])
        if from_location is not None:
            src = _lock_balance(item, from_location, owner, batch_no, from_state)
            have = src.quantity if src else ZERO
            if have < qty and not pol.allow_negative:
                raise DomainError(f"Only {have:g} {item.uom.code} of {item.sku} {('(batch ' + batch_no + ') ') if batch_no else ''}is {from_state.replace('_', ' ')} "
                                  f"at {from_location}.", code="insufficient_stock", status_code=409,
                                  details={"available": str(have), "requested": str(qty)})
            # Moves that take stock out of "free" (leave the warehouse, or leave the available state) may not eat into
            # reservations — except dispatch / transfer shipment, which consume their own reservation.
            reduces_free = (from_state == StockState.AVAILABLE and from_location.kind not in NOT_PICKABLE
                            and (to_location is None or to_state != StockState.AVAILABLE or to_location.kind in NOT_PICKABLE
                                 or to_location.warehouse_id != from_location.warehouse_id))
            if reduces_free and kind not in (StockMove.Kind.DISPATCH, StockMove.Kind.TRANSFER_OUT):
                reserved_here = reserved(item, from_location.warehouse, owner)
                free = available(item, from_location.warehouse, owner, lock=False)
                if reserved_here > 0 and free < qty:
                    raise DomainError(f"{item.sku}: {reserved_here:g} is reserved for orders / transfers; only {max(free, ZERO):g} is free to move.",
                                      code="stock_reserved", status_code=409)
            StockBalance.objects.filter(pk=src.pk).update(quantity=F("quantity") - qty, last_moved_at=now)
        if to_location is not None:
            dst_owner = to_owner or owner
            dst = _lock_balance(item, to_location, dst_owner, batch_no, to_state, create=True)
            upd = {"quantity": F("quantity") + qty, "last_moved_at": now}
            if expiry_date or batch_no:
                exp = expiry_date or Batch.objects.filter(item=item, number=batch_no).values_list("expiry_date", flat=True).first()
                if exp:
                    upd["expiry_date"] = exp
            StockBalance.objects.filter(pk=dst.pk).update(**upd)
        elif to_owner is not None:
            raise DomainError("An ownership transfer needs a destination location.", code="validation_error")
        mv = StockMove.objects.create(
            organization=org, kind=kind, item=item, quantity=qty, uom=item.uom.code, from_location=from_location, from_state=from_state if from_location else "",
            to_location=to_location, to_state=to_state if to_location else "", owner=owner, to_owner=to_owner, batch_no=batch_no or "", serials=serials,
            unit_cost=cost, value=(qty * cost).quantize(CENT), reason_code=reason_code[:30], note=note[:300], reference_type=reference[0][:40],
            reference_id=str(reference[1])[:64], reference_label=str(reference[2])[:80], idempotency_key=idempotency_key[:120], user=user, approval=approval,
            occurred_at=now)
        _serials(mv, item, serials, owner=to_owner or owner)
    return mv


def _serials(mv: StockMove, item, serials, owner):
    if not serials:
        return
    entry = {"move": str(mv.pk), "kind": mv.kind, "at": mv.occurred_at.isoformat(), "to": str(mv.to_location) if mv.to_location_id else None}
    if mv.from_location_id is None:  # entering stock: new serials must be unique per item
        existing = set(SerialNumber.objects.filter(item=item, serial__in=serials).exclude(status__in=["dispatched", "disposed", "lost"])
                       .values_list("serial", flat=True))
        if existing:
            raise DomainError(f"Serial numbers already in stock: {', '.join(sorted(existing))}.", code="duplicate_serial", status_code=409)
        for s in serials:
            sn = SerialNumber.objects.filter(item=item, serial=s).first()
            if sn is None:
                SerialNumber.objects.create(item=item, serial=s, batch_no=mv.batch_no, owner=owner, location=mv.to_location, history=[entry])
            else:  # returned / re-received serial
                sn.status, sn.location, sn.owner, sn.history = "returned" if mv.kind == "return_in" else "in_stock", mv.to_location, owner, sn.history + [entry]
                sn.save(update_fields=["status", "location", "owner", "history", "updated_at"])
        return
    rows = {s.serial: s for s in SerialNumber.objects.select_for_update().filter(item=item, serial__in=serials)}
    missing = [s for s in serials if s not in rows or rows[s].location_id != mv.from_location_id]
    if missing:
        raise DomainError(f"These serials aren't at {mv.from_location}: {', '.join(missing)}.", code="serial_not_here", status_code=409)
    status = {"dispatch": "dispatched", "disposal": "disposed", "supplier_return": "dispatched"}.get(mv.kind)
    if mv.to_state in ("quarantine", "damaged", "expired"):
        status = "quarantine"
    for s in serials:
        sn = rows[s]
        sn.location = mv.to_location
        sn.owner = owner
        sn.status = status or ("in_stock" if mv.to_location_id else sn.status)
        sn.history = sn.history + [entry]
        sn.save(update_fields=["location", "owner", "status", "history", "updated_at"])


# ---------------------------------------------------------------------------------------------------------------------
# Quantities
# ---------------------------------------------------------------------------------------------------------------------
def on_hand(item, *, warehouse=None, owner=None, states=(StockState.AVAILABLE,)) -> Decimal:
    qs = StockBalance.objects.filter(item=item, state__in=states)
    if warehouse is not None:
        qs = qs.filter(warehouse=warehouse)
    if owner is not None:
        qs = qs.filter(owner=owner)
    return qs.aggregate(t=Sum("quantity"))["t"] or ZERO


def reserved(item, warehouse, owner=None) -> Decimal:
    qs = Reservation.objects.filter(item=item, warehouse=warehouse, status="active")
    if owner is not None:
        qs = qs.filter(owner=owner)
    return qs.aggregate(t=Sum(F("quantity") - F("consumed_qty")))["t"] or ZERO


def available(item, warehouse, owner=None, *, lock=True) -> Decimal:
    """On hand in pickable areas (storage + staging; not receiving, returns, quarantine, dispatch or transit) − active
    reservations. Received or returned stock becomes available once it is put away."""
    pol = policy(item.organization)
    qs = StockBalance.objects.filter(item=item, warehouse=warehouse, state=StockState.AVAILABLE).exclude(location__kind__in=NOT_PICKABLE)
    if pol.unavailable_states:
        qs = qs.exclude(location__kind__in=pol.unavailable_states)
    if owner is not None:
        qs = qs.filter(owner=owner)
    return (qs.aggregate(t=Sum("quantity"))["t"] or ZERO) - reserved(item, warehouse, owner)


def reserve(org, *, item, warehouse, owner, quantity, reference, user=None, hours=None, partial=False) -> Reservation | None:
    qty = dq(quantity)
    with transaction.atomic():
        InventoryItem.objects.select_for_update().filter(pk=item.pk).first()
        free = available(item, warehouse, owner)
        if free <= 0:
            return None
        if free < qty:
            if not partial:
                raise DomainError(f"Only {free:g} {item.uom.code} of {item.sku} is free at {warehouse.code}.", code="insufficient_stock", status_code=409)
            qty = free
        h = hours if hours is not None else policy(org).reservation_hours
        return Reservation.objects.create(organization=org, item=item, warehouse=warehouse, owner=owner, quantity=qty, reference_type=reference[0],
                                          reference_id=str(reference[1]), reference_label=reference[2], created_by=user,
                                          expires_at=timezone.now() + timezone.timedelta(hours=h) if h else None)


def release(reference_type: str, reference_id, *, status: str = "released"):
    return Reservation.objects.filter(reference_type=reference_type, reference_id=str(reference_id), status="active").update(status=status,
                                                                                                                              updated_at=timezone.now())


def consume(reference_type: str, reference_id, item, quantity):
    """Dispatch consumes reservations of that reference (FIFO by creation)."""
    left = dq(quantity)
    for r in Reservation.objects.select_for_update().filter(reference_type=reference_type, reference_id=str(reference_id), item=item, status="active") \
            .order_by("created_at"):
        if left <= 0:
            break
        take = min(left, r.quantity - r.consumed_qty)
        r.consumed_qty += take
        left -= take
        if r.consumed_qty >= r.quantity:
            r.status = "consumed"
        r.save(update_fields=["consumed_qty", "status", "updated_at"])


def pick_sources(item, warehouse, owner, quantity, *, state=StockState.AVAILABLE) -> list[tuple[StockBalance, Decimal]]:
    """Where to take stock from: FEFO for expiry-sensitive items (or when configured), otherwise FIFO. Never from
    receiving, transit, dispatch, quarantine or returns areas; never expired batches."""
    rot = item.rotation if item.rotation != "default" else policy(item.organization).default_rotation
    if item.track_expiry:
        rot = "fefo"
    qs = StockBalance.objects.filter(item=item, warehouse=warehouse, owner=owner, state=state, quantity__gt=0,
                                     location__kind__in=Location.STORABLE + ("staging",))
    qs = qs.exclude(expiry_date__lt=timezone.localdate())
    qs = qs.order_by(F("expiry_date").asc(nulls_last=True), "first_received_at") if rot == "fefo" else qs.order_by("first_received_at", "expiry_date")
    out, left = [], dq(quantity)
    for b in qs.select_related("location"):
        if left <= 0:
            break
        take = min(left, b.quantity)
        out.append((b, take))
        left -= take
    return out


def suggest_putaway(item, warehouse, owner, batch_no="") -> Location | None:
    """Consolidate with the same item / owner / batch; else an empty storable location with the right temperature."""
    same = StockBalance.objects.filter(item=item, warehouse=warehouse, owner=owner, batch_no=batch_no or "", state=StockState.AVAILABLE, quantity__gt=0,
                                       location__kind__in=Location.STORABLE, location__is_active=True).select_related("location").first()
    if same:
        return same.location
    locs = warehouse.locations.filter(is_active=True, kind__in=("bin", "shelf", "rack", "aisle", "zone"))
    if item.storage != "ambient":
        locs = locs.filter(temperature=item.storage)
    else:
        locs = locs.filter(Q(temperature="") | Q(temperature="ambient"))
    if item.hazardous:
        locs = locs.filter(hazardous_allowed=True)
    occupied = StockBalance.objects.filter(warehouse=warehouse, quantity__gt=0).values_list("location_id", flat=True)
    order = {"bin": 0, "shelf": 1, "rack": 2, "aisle": 3, "zone": 4}
    for loc in sorted(locs.exclude(pk__in=occupied), key=lambda x: (order.get(x.kind, 9), x.code)):
        if not loc.allowed_item_types or item.item_type in loc.allowed_item_types:
            return loc
    return None


def update_avg_cost(item: InventoryItem, qty_in: Decimal, unit_cost: Decimal):
    """Moving weighted average of Click-owned stock (all states that are still Click's)."""
    click = click_owner(item.organization)
    with transaction.atomic():
        it = InventoryItem.objects.select_for_update().get(pk=item.pk)
        held = StockBalance.objects.filter(item=it, owner=click).exclude(state=StockState.MISSING).aggregate(t=Sum("quantity"))["t"] or ZERO
        before = max(held - qty_in, ZERO)
        total = before + qty_in
        if total > 0:
            it.avg_cost = ((before * it.avg_cost + qty_in * Decimal(str(unit_cost))) / total).quantize(Decimal("0.0001"))
            it.save(update_fields=["avg_cost", "updated_at"])
        item.avg_cost = it.avg_cost


# ---------------------------------------------------------------------------------------------------------------------
# Finance (Click-owned value only; Finance owns the ledger — we hand it balanced, idempotent postings)
# ---------------------------------------------------------------------------------------------------------------------
def post_value(org, *, kind: str, value: Decimal, source_type: str, source_id, description: str, user=None, request=None):
    """kind: loss (shrinkage / damage / expiry / write-off), gain (count surplus), cogs (Click-owned goods dispatched to a sale)."""
    from apps.finance import ledger

    value = Decimal(str(value)).quantize(CENT)
    if value <= 0:
        return None
    entity = ledger.default_entity(org)
    debit, credit = {"loss": ("inventory_loss", "inventory"), "gain": ("inventory", "inventory_loss"), "cogs": ("cogs", "inventory")}[kind]
    return ledger.post(entity, request=request, user=user, date=timezone.localdate(), description=description[:300],
                       lines=[ledger.Line(debit, debit=value), ledger.Line(credit, credit=value)], source=("inventory", source_type, str(source_id)),
                       reference=str(source_id)[:80])

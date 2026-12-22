"""Warehouse operations: fulfillment (reserve → pick → pack → dispatch), the Orders hand-off, and stock transfers
(approve → ship into transit → receive at the destination)."""

from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.workflows import engine
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from . import stock
from .models import (FulfillmentLine, FulfillmentOrder, InventoryItem, InventoryTask, Package, StockMove, StockOwner, StoreFulfillment, TransferLine,
                     TransferOrder, Warehouse)
from .setup import get, num, raise_exception, wh_scope_check

ZERO = Decimal("0")
# Supply Chain (or any carrier integration) registers here to be told when goods leave a warehouse.
DISPATCH_LISTENERS: list = []


def _ref(fo):
    return ("inventory.fulfillment", str(fo.pk), fo.number)


# ---------------------------------------------------------------------------------------------------------------------
# Fulfillment
# ---------------------------------------------------------------------------------------------------------------------
def create_fulfillment(org, *, warehouse: Warehouse, owner: StockOwner, lines: list[tuple[InventoryItem, Decimal]], reference=("", "", ""), order=None,
                       destination="", priority=3, user=None) -> FulfillmentOrder:
    """Idempotent per reference. Reserves what is free; the rest is backordered (never oversold)."""
    if reference[1]:
        existing = FulfillmentOrder.objects.filter(organization=org, reference_type=reference[0], reference_id=str(reference[1])).first()
        if existing:
            return existing
    with transaction.atomic():
        fo = FulfillmentOrder.objects.create(organization=org, number=num(org, "fulfillment"), warehouse=warehouse, owner=owner, order=order,
                                             reference_type=reference[0], reference_id=str(reference[1]), reference_label=reference[2][:80],
                                             destination=destination[:300], priority=priority)
        short = False
        for item, qty in lines:
            q = stock.dq(qty)
            r = stock.reserve(org, item=item, warehouse=warehouse, owner=owner, quantity=q, reference=_ref(fo), user=user, hours=0, partial=True)
            got = r.quantity if r else ZERO
            short = short or got < q
            FulfillmentLine.objects.create(fulfillment=fo, item=item, quantity=q, reserved_qty=got)
        fo.status = "backordered" if short else "reserved"
        fo.save(update_fields=["status", "updated_at"])
    return fo


def retry_backorder(fo: FulfillmentOrder, user=None):
    if fo.status != "backordered":
        return fo
    with transaction.atomic():
        for ln in fo.lines.select_related("item"):
            need = ln.quantity - ln.reserved_qty
            if need > 0:
                r = stock.reserve(fo.organization, item=ln.item, warehouse=fo.warehouse, owner=fo.owner, quantity=need, reference=_ref(fo), user=user,
                                  hours=0, partial=True)
                if r:
                    ln.reserved_qty += r.quantity
                    ln.save(update_fields=["reserved_qty", "updated_at"])
        if all(ln.reserved_qty >= ln.quantity for ln in fo.lines.all()):
            fo.status = "reserved"
            fo.save(update_fields=["status", "updated_at"])
    return fo


def start_picking(request, ctx, fo: FulfillmentOrder):
    """Creates pick tasks from FEFO / FIFO sources for the reserved quantities."""
    wh_scope_check(ctx, "inventory.fulfillment.pick", fo.warehouse)
    if fo.status not in ("reserved", "backordered"):
        raise DomainError("Picking can start once stock is reserved.", code="invalid_state", status_code=409)
    with transaction.atomic():
        for ln in fo.lines.select_related("item"):
            todo = ln.reserved_qty - ln.picked_qty - sum(t.quantity - t.done_qty for t in InventoryTask.objects.filter(
                reference_id=str(fo.pk), kind="pick", status="open", item=ln.item))
            for bal, take in stock.pick_sources(ln.item, fo.warehouse, fo.owner, todo):
                InventoryTask.objects.create(organization=fo.organization, kind="pick", warehouse=fo.warehouse, item=ln.item, owner=fo.owner, quantity=take,
                                             batch_no=bal.batch_no, from_location=bal.location, suggested_location=bal.location,
                                             to_location=stock.area(fo.warehouse, "staging"), reference_type="inventory.fulfillment",
                                             reference_id=str(fo.pk), reference_label=fo.number, priority=fo.priority)
        fo.status = "picking"
        fo.save(update_fields=["status", "updated_at"])
    return fo


def confirm_pick(request, ctx, task: InventoryTask, d: dict):
    """Scan-confirmed pick: the scanned location and SKU must match the task (prevents wrong-item picks)."""
    wh_scope_check(ctx, "inventory.fulfillment.pick", task.warehouse)
    if task.kind != "pick" or task.status != "open":
        raise DomainError("This pick is already closed.", code="invalid_state", status_code=409)
    scanned_loc, scanned_item = str(d.get("location_code", "")).strip().upper(), str(d.get("item_code", "")).strip().upper()
    if scanned_loc and scanned_loc not in (task.from_location.code.upper(), (task.from_location.barcode or "").upper()):
        raise DomainError(f"Wrong location: pick from {task.from_location.code}.", code="wrong_location", status_code=409)
    it = task.item
    if scanned_item and scanned_item not in (it.sku.upper(), (it.barcode or "").upper(), (it.gtin or "").upper()):
        raise DomainError(f"Wrong item: this pick is {it.sku}.", code="wrong_item", status_code=409)
    qty = stock.dq(d.get("quantity") or (task.quantity - task.done_qty))
    if qty <= 0 or qty > task.quantity - task.done_qty:
        raise DomainError(f"Pick between 1 and {task.quantity - task.done_qty:g}.", code="validation_error")
    fo = FulfillmentOrder.objects.get(pk=task.reference_id)
    with transaction.atomic():
        stock.move(ctx.organization, kind=StockMove.Kind.PICK, item=it, quantity=qty, owner=task.owner, from_location=task.from_location,
                   to_location=task.to_location, batch_no=task.batch_no, serials=d.get("serials") or [], reference=_ref(fo), user=request.user,
                   idempotency_key=str(d.get("idempotency_key") or f"pick-{task.pk}-{task.done_qty + qty}")[:120])
        task.done_qty += qty
        if task.done_qty >= task.quantity:
            task.status, task.done_by, task.done_at = "done", request.user, timezone.now()
        task.save()
        ln = fo.lines.get(item=it)
        ln.picked_qty += qty
        ln.save(update_fields=["picked_qty", "updated_at"])
        if not InventoryTask.objects.filter(reference_id=str(fo.pk), kind="pick", status="open").exists():
            fo.status = "picked"
            fo.save(update_fields=["status", "updated_at"])
    return task


def pack(request, ctx, fo: FulfillmentOrder, d: dict) -> Package:
    wh_scope_check(ctx, "inventory.fulfillment.pack", fo.warehouse)
    if fo.status not in ("picked", "packed", "picking"):
        raise DomainError("Pack after picking.", code="invalid_state", status_code=409)
    contents = d.get("contents") or [{"item_id": str(ln.item_id), "quantity": str(ln.picked_qty - ln.packed_qty)} for ln in fo.lines.all()
                                     if ln.picked_qty > ln.packed_qty]
    lines = {str(ln.item_id): ln for ln in fo.lines.all()}
    clean = []
    for c in contents:
        ln = lines.get(str(c.get("item_id")))
        q = stock.dq(c.get("quantity") or 0)
        if ln is None or q <= 0 or q > ln.picked_qty - ln.packed_qty:
            raise DomainError("Pack only what has been picked.", code="validation_error")
        clean.append((ln, q))
    if not clean:
        raise DomainError("Nothing picked is waiting to be packed.", code="invalid_state", status_code=409)
    with transaction.atomic():
        material = get(InventoryItem.objects.filter(organization=ctx.organization, item_type="packaging"), d["material_id"]) if d.get("material_id") else None
        pkg = Package.objects.create(fulfillment=fo, number=num(ctx.organization, "package"), weight_kg=d.get("weight_kg") or None,
                                     dimensions_cm=str(d.get("dimensions_cm", ""))[:40], material=material, packed_by=request.user,
                                     contents=[{"sku": ln.item.sku, "quantity": str(q)} for ln, q in clean])
        for ln, q in clean:
            ln.packed_qty += q
            ln.save(update_fields=["packed_qty", "updated_at"])
        if material is not None:  # packaging consumed from Click's own stock (tracked separately, never charged to the customer's goods)
            src = stock.pick_sources(material, fo.warehouse, stock.click_owner(ctx.organization), 1)
            if src:
                stock.move(ctx.organization, kind=StockMove.Kind.DISPATCH, item=material, quantity=1, owner=stock.click_owner(ctx.organization),
                           from_location=src[0][0].location, batch_no=src[0][0].batch_no, reason_code="packaging_used",
                           reference=_ref(fo), user=request.user, idempotency_key=f"pkgmat-{pkg.pk}")
        if all(ln.packed_qty >= ln.picked_qty and ln.picked_qty >= ln.reserved_qty for ln in fo.lines.all()):
            fo.status = "packed"
            fo.save(update_fields=["status", "updated_at"])
    return pkg


def dispatch(request, ctx, fo: FulfillmentOrder, d: dict) -> FulfillmentOrder:
    """Goods leave the warehouse: stock out of staging, reservations consumed, COGS for Click-owned goods only."""
    wh_scope_check(ctx, "inventory.fulfillment.dispatch", fo.warehouse)
    if fo.status == "dispatched":
        return fo  # retry-safe
    if fo.status != "packed":
        raise DomainError("Only packed orders can be dispatched.", code="invalid_state", status_code=409)
    if not fo.packages.exists():
        raise DomainError("Verify at least one package before dispatch.", code="invalid_state", status_code=409)
    staging = stock.area(fo.warehouse, "staging")
    with transaction.atomic():
        cogs = ZERO
        for ln in fo.lines.select_related("item"):
            q = ln.packed_qty - ln.dispatched_qty
            if q <= 0:
                continue
            left = q
            for bal in fo.warehouse.balances.filter(item=ln.item, owner=fo.owner, location=staging, state="available", quantity__gt=0):
                take = min(left, bal.quantity)
                mv = stock.move(ctx.organization, kind=StockMove.Kind.DISPATCH, item=ln.item, quantity=take, owner=fo.owner, from_location=staging,
                                batch_no=bal.batch_no, reference=_ref(fo), user=request.user, idempotency_key=f"disp-{ln.pk}-{ln.dispatched_qty + q - left}")
                cogs += mv.value
                left -= take
                if left <= 0:
                    break
            stock.consume(*_ref(fo)[:2], ln.item, q)
            ln.dispatched_qty += q
            ln.save(update_fields=["dispatched_qty", "updated_at"])
        fo.status, fo.dispatched_at, fo.dispatched_by = "dispatched", timezone.now(), request.user
        fo.carrier, fo.tracking = str(d.get("carrier", ""))[:80], str(d.get("tracking", ""))[:80]
        fo.save()
        stock.release(*_ref(fo)[:2])  # anything left reserved (short pick) goes back to free stock
        if fo.owner.is_click and cogs > 0 and fo.order_id:
            stock.post_value(ctx.organization, kind="cogs", value=cogs, source_type="inventory.fulfillment", source_id=fo.pk,
                             description=f"COGS {fo.number} ({fo.reference_label})", user=request.user, request=request)
    record(request, "inventory.dispatched", category="data", module="inventory", resource=fo, new={"carrier": fo.carrier, "tracking": fo.tracking})
    for fn in DISPATCH_LISTENERS:
        fn(fo)
    return fo


def cancel_fulfillment(request, ctx, fo: FulfillmentOrder, reason: str):
    wh_scope_check(ctx, "inventory.fulfillment.pick", fo.warehouse)
    if fo.status in ("dispatched", "cancelled"):
        raise DomainError("Already dispatched or cancelled.", code="invalid_state", status_code=409)
    with transaction.atomic():
        stock.release(*_ref(fo)[:2])
        InventoryTask.objects.filter(reference_id=str(fo.pk), status="open").update(status="cancelled")
        fo.status = "cancelled"
        fo.save(update_fields=["status", "updated_at"])
        # picked stock stays in staging (still Click's / the owner's); a put-back task returns it to storage
        for ln in fo.lines.select_related("item"):
            back = ln.picked_qty - ln.dispatched_qty
            if back > 0:
                InventoryTask.objects.create(organization=fo.organization, kind="move", warehouse=fo.warehouse, item=ln.item, owner=fo.owner, quantity=back,
                                             from_location=stock.area(fo.warehouse, "staging"),
                                             suggested_location=stock.suggest_putaway(ln.item, fo.warehouse, fo.owner),
                                             reference_type="inventory.fulfillment", reference_id=str(fo.pk), reference_label=f"{fo.number} put-back")
    record(request, "inventory.fulfillment.cancelled", category="data", module="inventory", resource=fo, new={"reason": reason[:200]})
    return fo


def sync_orders(org, since_hours: int = 72) -> dict:
    """Orders → Inventory: only stores mapped to Click-held stock. Marketplace partners fulfil their own orders."""
    from apps.orders.models import Order

    made = cancelled = unmapped = 0
    for m in StoreFulfillment.objects.filter(organization=org, is_active=True).select_related("warehouse", "owner", "store"):
        orders = Order.objects.filter(store=m.store, created_at__gte=timezone.now() - timezone.timedelta(hours=since_hours)) \
            .exclude(status="awaiting_payment").prefetch_related("items")
        for o in orders:
            fo = FulfillmentOrder.objects.filter(organization=org, reference_type="orders.order", reference_id=str(o.pk)).first()
            if o.status == "cancelled":
                if fo and fo.status not in ("dispatched", "cancelled"):
                    stock.release(*_ref(fo)[:2])
                    FulfillmentOrder.objects.filter(pk=fo.pk).update(status="cancelled")
                    cancelled += 1
                continue
            if fo:
                if fo.status == "backordered":
                    retry_backorder(fo)
                continue
            lines, missing = [], []
            for oi in o.items.all():
                it = (InventoryItem.objects.filter(organization=org, catalog_variant_id=oi.variant_id).first() if oi.variant_id else None) or \
                     InventoryItem.objects.filter(organization=org, catalog_product_id=oi.product_id, catalog_variant__isnull=True).first()
                (lines.append((it, Decimal(oi.quantity))) if it else missing.append(oi.product_name))
            if missing:
                unmapped += 1
                raise_exception(org, "order_item_unmapped", f"Order {o.number}: no inventory SKU for {', '.join(missing)[:300]}.", severity="high",
                                warehouse=m.warehouse, source=("orders.order", o.pk), dedupe=f"order-unmapped-{o.pk}")
                continue
            addr = o.delivery_address or {}
            create_fulfillment(org, warehouse=m.warehouse, owner=m.owner, lines=lines, reference=("orders.order", o.pk, o.number), order=o,
                               destination=", ".join(str(addr.get(k)) for k in ("line1", "city", "pincode") if addr.get(k)))
            made += 1
    return {"created": made, "cancelled": cancelled, "unmapped": unmapped}


# ---------------------------------------------------------------------------------------------------------------------
# Transfers
# ---------------------------------------------------------------------------------------------------------------------
def create_transfer(request, ctx, d: dict) -> TransferOrder:
    org = ctx.organization
    src = get(Warehouse.objects.filter(organization=org, status="active"), d.get("from_warehouse_id"), "Choose the source warehouse.")
    dst = get(Warehouse.objects.filter(organization=org, status="active"), d.get("to_warehouse_id"), "Choose the destination warehouse.")
    if src.pk == dst.pk:
        raise DomainError("Source and destination must differ.", code="validation_error")
    wh_scope_check(ctx, "inventory.transfer.create", src)
    reason = str(d.get("reason", "")).strip()
    if not reason:
        raise DomainError("Say why the stock is moving.", code="validation_error")
    owner = get(StockOwner.objects.filter(organization=org), d.get("owner_id")) if d.get("owner_id") else stock.click_owner(org)
    rows = d.get("lines") or []
    if not rows:
        raise DomainError("Add at least one item.", code="validation_error")
    with transaction.atomic():
        t = TransferOrder.objects.create(organization=org, number=num(org, "transfer"), from_warehouse=src, to_warehouse=dst, owner=owner, reason=reason[:300],
                                         requested_by=request.user, needed_by=d.get("needed_by") or None)
        value = ZERO
        for r in rows:
            it = get(InventoryItem.objects.filter(organization=org), r.get("item_id"), "Item not found.")
            q = stock.dq(r.get("quantity"))
            if q <= 0:
                raise DomainError("Quantities must be positive.", code="validation_error")
            free = stock.available(it, src, owner)
            if free < q:
                raise DomainError(f"Only {free:g} {it.uom.code} of {it.sku} is free at {src.code}.", code="insufficient_stock", status_code=409)
            TransferLine.objects.create(transfer=t, item=it, quantity=q, batch_no=str(r.get("batch_no", ""))[:60])
            value += q * it.avg_cost
        t.value = value.quantize(Decimal("0.01"))
        t.save(update_fields=["value", "updated_at"])
    record(request, "inventory.transfer.created", category="data", module="inventory", resource=t, new={"from": src.code, "to": dst.code, "value": str(t.value)})
    return submit_transfer(request, ctx, t)


def submit_transfer(request, ctx, t: TransferOrder) -> TransferOrder:
    pol = stock.policy(ctx.organization)
    if t.value >= pol.transfer_approval_value:
        t.approval = engine.submit(request, "inventory.transfer", title=f"Transfer {t.number}: {t.from_warehouse.code} → {t.to_warehouse.code}", amount=t.value,
                                   description=t.reason, org_unit=t.from_warehouse.org_unit, resource_type="inventory.transfer", resource_id=str(t.pk))
        t.status = "pending_approval"
        t.save(update_fields=["approval", "status", "updated_at"])
        return t
    _approve_transfer(t)
    return t


def _approve_transfer(t: TransferOrder):
    with transaction.atomic():
        for ln in t.lines.select_related("item"):
            stock.reserve(t.organization, item=ln.item, warehouse=t.from_warehouse, owner=t.owner, quantity=ln.quantity,
                          reference=("inventory.transfer", str(t.pk), t.number), hours=0)
        t.status = "approved"
        t.save(update_fields=["status", "updated_at"])


@on_decision("inventory.transfer")
def _transfer_decided(req, outcome):
    t = TransferOrder.objects.filter(pk=req.resource_id, status="pending_approval").first()
    if t is None:
        return
    if outcome == "approved":
        try:
            _approve_transfer(t)
        except DomainError as e:  # stock moved meanwhile: tell the requester instead of failing the approval
            TransferOrder.objects.filter(pk=t.pk).update(status="draft")
            notify(t.requested_by, "approval_result", f"{t.number} approved but stock is no longer free", body=str(e.detail), link="/inventory/transfers",
                   module="inventory")
            return
        notify(t.requested_by, "approval_result", f"{t.number} approved — ready to ship", link="/inventory/transfers", module="inventory")
    elif outcome in ("rejected", "cancelled"):
        TransferOrder.objects.filter(pk=t.pk).update(status="rejected" if outcome == "rejected" else "cancelled")


def ship_transfer(request, ctx, t: TransferOrder, d: dict):
    """Source stock → destination's virtual transit area (state in_transit). Not available anywhere until received."""
    wh_scope_check(ctx, "inventory.transfer.create", t.from_warehouse)
    if t.status == "in_transit":
        return t
    if t.status != "approved":
        raise DomainError("Ship approved transfers only.", code="invalid_state", status_code=409)
    transit = stock.area(t.to_warehouse, "transit")
    ref = ("inventory.transfer", str(t.pk), t.number)
    with transaction.atomic():
        stock.release(ref[0], ref[1])
        for ln in t.lines.select_related("item"):
            sources = stock.pick_sources(ln.item, t.from_warehouse, t.owner, ln.quantity)
            if ln.batch_no:
                sources = [(b, q) for b, q in sources if b.batch_no == ln.batch_no]
            if sum(q for _, q in sources) < ln.quantity:
                raise DomainError(f"Not enough {ln.item.sku} in storage at {t.from_warehouse.code} to ship.", code="insufficient_stock", status_code=409)
            for bal, take in sources:
                stock.move(ctx.organization, kind=StockMove.Kind.TRANSFER_OUT, item=ln.item, quantity=take, owner=t.owner, from_location=bal.location,
                           to_location=transit, to_state="in_transit", batch_no=bal.batch_no, reference=ref, user=request.user,
                           idempotency_key=f"to-{ln.pk}-{bal.pk}")
            ln.shipped_qty = ln.quantity
            ln.save(update_fields=["shipped_qty", "updated_at"])
        t.status, t.shipped_by, t.shipped_at = "in_transit", request.user, timezone.now()
        t.carrier, t.tracking = str(d.get("carrier", ""))[:80], str(d.get("tracking", ""))[:80]
        t.save()
    record(request, "inventory.transfer.shipped", category="data", module="inventory", resource=t)
    for fn in DISPATCH_LISTENERS:
        fn(t)
    return t


def receive_transfer(request, ctx, t: TransferOrder, d: dict):
    """Transit → destination receiving dock (available) + put-away tasks. Shortages stay visible as missing + exception."""
    wh_scope_check(ctx, "inventory.transfer.receive", t.to_warehouse)
    if t.status not in ("in_transit", "partially_received"):
        raise DomainError("Nothing in transit to receive.", code="invalid_state", status_code=409)
    transit, dock = stock.area(t.to_warehouse, "transit"), stock.area(t.to_warehouse, "receiving")
    ref = ("inventory.transfer", str(t.pk), t.number)
    rows = {str(r.get("line_id")): r for r in d.get("lines") or []}
    final = bool(d.get("final", True))
    with transaction.atomic():
        for ln in t.lines.select_related("item"):
            pending = ln.shipped_qty - ln.received_qty - ln.discrepancy_qty
            if pending <= 0:
                continue
            r = rows.get(str(ln.pk))
            got = stock.dq(r.get("received_qty")) if r and r.get("received_qty") not in (None, "") else pending
            if got < 0 or got > pending:
                raise DomainError(f"Receive between 0 and {pending:g} of {ln.item.sku}.", code="validation_error")
            for bal in t.to_warehouse.balances.filter(item=ln.item, owner=t.owner, location=transit, state="in_transit", quantity__gt=0):
                if got <= 0:
                    break
                take = min(got, bal.quantity)
                stock.move(ctx.organization, kind=StockMove.Kind.TRANSFER_IN, item=ln.item, quantity=take, owner=t.owner, from_location=transit,
                           from_state="in_transit", to_location=dock, batch_no=bal.batch_no, reference=ref, user=request.user)
                InventoryTask.objects.create(organization=t.organization, kind="putaway", warehouse=t.to_warehouse, item=ln.item, owner=t.owner, quantity=take,
                                             batch_no=bal.batch_no, from_location=dock, suggested_location=stock.suggest_putaway(ln.item, t.to_warehouse, t.owner,
                                                                                                                                bal.batch_no),
                                             reference_type="inventory.transfer", reference_id=str(t.pk), reference_label=t.number)
                ln.received_qty += take
                got -= take
            short = ln.shipped_qty - ln.received_qty - ln.discrepancy_qty
            if final and short > 0:
                for bal in t.to_warehouse.balances.filter(item=ln.item, owner=t.owner, location=transit, state="in_transit", quantity__gt=0):
                    take = min(short, bal.quantity)
                    stock.move(ctx.organization, kind=StockMove.Kind.STATE, item=ln.item, quantity=take, owner=t.owner, from_location=transit,
                               from_state="in_transit", to_location=transit, to_state="missing", batch_no=bal.batch_no, reason_code="transfer_discrepancy",
                               reference=ref, user=request.user)
                    short -= take
                    ln.discrepancy_qty += take
                    if short <= 0:
                        break
                raise_exception(t.organization, "transfer_shortage", f"{t.number}: {ln.discrepancy_qty:g} {ln.item.uom.code} of {ln.item.sku} missing on arrival.",
                                severity="high", warehouse=t.to_warehouse, item=ln.item, source=("inventory.transfer", t.pk), dedupe=f"to-short-{ln.pk}")
            ln.save(update_fields=["received_qty", "discrepancy_qty", "updated_at"])
        done = all(ln.received_qty + ln.discrepancy_qty >= ln.shipped_qty for ln in t.lines.all())
        t.status, t.received_at = ("received", timezone.now()) if done else ("partially_received", None)
        t.save(update_fields=["status", "received_at", "updated_at"])
    record(request, "inventory.transfer.received", category="data", module="inventory", resource=t, new={"status": t.status})
    return t

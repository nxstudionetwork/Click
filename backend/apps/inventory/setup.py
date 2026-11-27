"""Inventory setup and receiving: warehouses, locations, items, the Procurement receipt hand-off, put-away."""

from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger

from . import stock
from .defaults import LOCATION_AREAS
from .models import (InventoryException, InventoryItem, InventoryReceipt, InventoryReceiptLine, InventoryTask, ItemSupplier, Location, StockMove,
                     StockOwner, StockPolicy, UnitOfMeasure, Warehouse, WarehouseType)

ZERO = Decimal("0")
SERIES = {"warehouse": "WH-", "inv_receipt": "RCV-", "transfer": "TO-", "count": "CC-", "adjustment": "ADJ-", "quality": "QC-", "inv_return": "RTN-",
          "fulfillment": "FO-", "package": "PKG-", "inv_exception": "IEX-", "opening": "OB-"}


def num(org, key):
    return ledger.next_number(org, key)


def get(qs, pk, what="Not found."):
    try:
        obj = qs.filter(pk=pk).first() if pk else None
    except (ValueError, Exception):  # malformed id
        obj = None
    if obj is None:
        raise DomainError(what, code="not_found", status_code=404)
    return obj


def wh_scope_check(ctx, code, warehouse: Warehouse):
    """Warehouse access = the permission covering the warehouse's branch / region."""
    ctx.require(code, unit=warehouse.org_unit)


def raise_exception(org, kind, description, *, severity="medium", warehouse=None, item=None, source=("", ""), dedupe="", detected=True, owner=None):
    key = dedupe or ""
    if key and InventoryException.objects.filter(organization=org, dedupe_key=key, status="open").exists():
        return None
    return InventoryException.objects.create(organization=org, number=num(org, "inv_exception"), kind=kind, severity=severity, warehouse=warehouse,
                                             item=item, description=description[:500], source_type=source[0], source_id=str(source[1] or ""),
                                             detected=detected, dedupe_key=key[:160], owner=owner)


# ---------------------------------------------------------------------------------------------------------------------
# Master data
# ---------------------------------------------------------------------------------------------------------------------
def create_warehouse(request, ctx, d: dict) -> Warehouse:
    from apps.organization.models import OrgUnit

    org = ctx.organization
    unit = get(OrgUnit.objects.filter(organization=org), d.get("org_unit_id"), "Choose the branch / region this warehouse belongs to.")
    ctx.require("inventory.warehouse.create", unit=unit)
    wtype = get(WarehouseType.objects.filter(organization=org), d.get("type_id"), "Choose a warehouse type.")
    name = str(d.get("name", "")).strip()
    if not name:
        raise DomainError("Enter the warehouse name.", code="validation_error")
    ownership, operator = d.get("ownership", "click_owned"), d.get("operator", "click")
    if ownership not in Warehouse.Ownership.values or operator not in Warehouse.Operator.values:
        raise DomainError("Choose ownership and operator.", code="validation_error")
    if operator != "click" and not str(d.get("operator_name", "")).strip():
        raise DomainError("Name the partner / 3PL that operates this facility.", code="validation_error")
    with transaction.atomic():
        w = Warehouse.objects.create(organization=org, code=str(d.get("code") or "").strip().upper()[:20] or num(org, "warehouse"), name=name[:120], type=wtype,
                                     org_unit=unit, address=str(d.get("address", ""))[:300], city=str(d.get("city", ""))[:80], state=str(d.get("state", ""))[:80],
                                     manager_id=d.get("manager_id") or None, operating_hours=str(d.get("operating_hours", ""))[:120],
                                     capacity_units=d.get("capacity_units") or None, ownership=ownership, operator=operator,
                                     operator_name=str(d.get("operator_name", ""))[:150], temperature_zones=d.get("temperature_zones") or [])
        for kind, code, label in LOCATION_AREAS:
            Location.objects.create(warehouse=w, kind=kind, code=code, name=label, barcode=f"{w.code}-{code}")
    record(request, "inventory.warehouse.created", category="config", module="inventory", resource=w, new={"code": w.code, "ownership": ownership})
    return w


def create_location(request, ctx, w: Warehouse, d: dict) -> Location:
    ctx.require("inventory.warehouse.edit", unit=w.org_unit)
    kind = d.get("kind")
    if kind not in Location.STORABLE:
        raise DomainError("Choose zone, aisle, rack, shelf or bin.", code="validation_error")
    code = str(d.get("code", "")).strip().upper()
    if not code:
        raise DomainError("Enter a location code.", code="validation_error")
    if w.locations.filter(code=code).exists():
        raise DomainError(f"Location {code} already exists in {w.code}.", code="duplicate", status_code=409)
    parent = get(w.locations.all(), d.get("parent_id")) if d.get("parent_id") else None
    loc = Location.objects.create(warehouse=w, parent=parent, kind=kind, code=code[:40], name=str(d.get("name", ""))[:80], barcode=f"{w.code}-{code}"[:60],
                                  capacity_units=d.get("capacity_units") or None, temperature=d.get("temperature") or "",
                                  hazardous_allowed=bool(d.get("hazardous_allowed")), allowed_item_types=d.get("allowed_item_types") or [])
    record(request, "inventory.location.created", category="config", module="inventory", resource=loc, new={"code": str(loc)})
    return loc


ITEM_FIELDS = ("name", "item_type", "category", "brand", "barcode", "gtin", "weight_kg", "dimensions_cm", "storage", "hazardous", "shelf_life_days",
               "track_batch", "track_serial", "track_expiry", "rotation", "tax_class")


def save_item(request, ctx, d: dict, item: InventoryItem | None = None) -> InventoryItem:
    org = ctx.organization
    ctx.require("inventory.item.edit" if item else "inventory.item.create")
    from apps.catalog.models import Product, ProductVariant

    product = variant = None
    if d.get("catalog_variant_id"):
        variant = get(ProductVariant.objects.select_related("product"), d["catalog_variant_id"], "Catalog variant not found.")
        product = variant.product
    elif d.get("catalog_product_id"):
        product = get(Product.objects.all(), d["catalog_product_id"], "Catalog product not found.")
    vals = {f: d[f] for f in ITEM_FIELDS if f in d}
    if product is not None:  # the catalog is the product source of truth: take its identity, don't retype it
        vals.setdefault("name", product.name + (f" ({variant.options_key})" if variant else ""))
        vals.setdefault("barcode", product.barcode or "")
        vals.setdefault("brand", product.brand or "")
    if not item:
        sku = str(d.get("sku") or (variant.sku if variant and variant.sku else "")).strip().upper()
        if not sku:
            raise DomainError("Enter a SKU.", code="validation_error", details={"sku": ["Required."]})
        if InventoryItem.objects.filter(organization=org, sku=sku).exists():
            raise DomainError(f"SKU {sku} already exists.", code="duplicate_sku", status_code=409)
        if not str(vals.get("name", "")).strip():
            raise DomainError("Enter the item name.", code="validation_error")
        uom = get(UnitOfMeasure.objects.filter(organization=org), d.get("uom_id"), "Choose a unit of measure.")
        if product is not None and InventoryItem.objects.filter(organization=org, catalog_product=product, catalog_variant=variant).exists():
            raise DomainError("This catalog product already has an inventory SKU.", code="duplicate_sku", status_code=409)
        item = InventoryItem.objects.create(organization=org, sku=sku[:60], uom=uom, catalog_product=product, catalog_variant=variant,
                                            procurement_category_id=d.get("procurement_category_id") or None,
                                            **{k: v for k, v in vals.items() if v is not None})
        record(request, "inventory.item.created", category="config", module="inventory", resource=item, new={"sku": item.sku})
        return item
    old = {f: getattr(item, f) for f in vals}
    if item.moves.exists() and any(vals.get(f) != getattr(item, f) for f in ("track_serial", "track_batch") if f in vals):
        raise DomainError("Batch / serial control can't change once stock has moved. Create a new SKU.", code="locked_field", status_code=409)
    for k, v in vals.items():
        setattr(item, k, v)
    if "is_active" in d:
        item.is_active = bool(d["is_active"])
    item.save()
    record(request, "inventory.item.changed", category="config", module="inventory", resource=item, old={k: str(v) for k, v in old.items()},
           new={k: str(v) for k, v in vals.items()})
    return item


def set_policy(request, ctx, item: InventoryItem, d: dict) -> StockPolicy:
    ctx.require("inventory.planning.manage")
    w = get(Warehouse.objects.filter(organization=ctx.organization), d.get("warehouse_id")) if d.get("warehouse_id") else None
    vals = {k: stock.dq(d.get(k) or 0, k) for k in ("min_qty", "max_qty", "reorder_point", "safety_stock")}
    if vals["max_qty"] and vals["max_qty"] < vals["min_qty"]:
        raise DomainError("Maximum can't be below minimum.", code="validation_error")
    pol, _ = StockPolicy.objects.update_or_create(item=item, warehouse=w, defaults={**vals, "lead_time_days": int(d.get("lead_time_days") or 7),
                                                                                 "preferred_supplier_id": d.get("preferred_supplier_id") or None})
    record(request, "inventory.policy.changed", category="config", module="inventory", resource=item, new={k: str(v) for k, v in vals.items()})
    return pol


def link_supplier(request, ctx, item, d):
    ctx.require("inventory.item.edit")
    from apps.procurement.models import Supplier

    sup = get(Supplier.objects.filter(organization=ctx.organization), d.get("supplier_id"), "Supplier not found.")
    link, _ = ItemSupplier.objects.update_or_create(item=item, supplier=sup, defaults={
        "supplier_sku": str(d.get("supplier_sku", ""))[:60], "lead_time_days": d.get("lead_time_days") or None, "moq": d.get("moq") or None,
        "is_preferred": bool(d.get("is_preferred"))})
    return link


def owner_for(ctx, d) -> StockOwner:
    org = ctx.organization
    if d.get("owner_id"):
        return get(StockOwner.objects.filter(organization=org), d["owner_id"], "Owner not found.")
    return stock.click_owner(org)


def create_owner(request, ctx, d) -> StockOwner:
    ctx.require("inventory.settings.configure")
    kind = d.get("kind")
    if kind not in ("partner", "consignment", "third_party"):
        raise DomainError("Choose partner, consignment or third-party.", code="validation_error")
    if not str(d.get("agreement_reference", "")).strip():
        raise DomainError("Reference the agreement that gives Click custody of this stock.", code="validation_error")
    o = StockOwner.objects.create(organization=ctx.organization, kind=kind, name=str(d.get("name", ""))[:150] or "Owner",
                                  partner_id=d.get("partner_id") or None, supplier_id=d.get("supplier_id") or None,
                                  agreement_reference=str(d["agreement_reference"])[:120], ownership_transfer_rule=str(d.get("ownership_transfer_rule", ""))[:200])
    record(request, "inventory.owner.created", category="config", module="inventory", resource=o, new={"kind": kind, "name": o.name})
    return o


# ---------------------------------------------------------------------------------------------------------------------
# Receiving
# ---------------------------------------------------------------------------------------------------------------------
def receiving_warehouse(org, po) -> Warehouse | None:
    qs = Warehouse.objects.filter(organization=org, status="active")
    if po.org_unit_id:
        w = qs.filter(org_unit=po.org_unit).order_by("code").first()
        if w:
            return w
    return stock.policy(org).default_receiving_warehouse or qs.order_by("code").first()


def resolve_item(org, sku: str, supplier=None) -> InventoryItem | None:
    sku = (sku or "").strip()
    if not sku:
        return None
    it = InventoryItem.objects.filter(organization=org, is_active=True).filter(Q(sku__iexact=sku) | Q(barcode=sku) | Q(gtin=sku)).first()
    if it is None and supplier is not None:
        link = ItemSupplier.objects.filter(item__organization=org, supplier=supplier, supplier_sku__iexact=sku).select_related("item").first()
        it = link.item if link else None
    return it


def from_procurement(grn, inv_lines):
    """Procurement → Inventory hand-off (registered in procurement.services.INVENTORY_RECEIVERS). Idempotent per GRN."""
    org = grn.organization
    po = grn.order
    w = receiving_warehouse(org, po)
    if w is None:
        raise_exception(org, "receipt_no_warehouse", f"{grn.number} ({po.number}) has inventory lines but no active warehouse exists.", severity="high",
                        source=("procurement.grn", grn.pk), dedupe=f"grn-nowh-{grn.pk}")
        return
    with transaction.atomic():
        rc, created = InventoryReceipt.objects.get_or_create(organization=org, source_type="procurement.grn", source_id=str(grn.pk), defaults={
            "number": num(org, "inv_receipt"), "warehouse": w, "source": "purchase", "source_label": f"{grn.number} · {po.number}", "supplier": po.supplier,
            "received_by": grn.received_by})
        if not created:
            return
        click = stock.click_owner(org)
        for rl in inv_lines:
            ln = rl.order_line
            accepted = rl.received_qty - rl.rejected_qty - rl.damaged_qty
            item = resolve_item(org, ln.sku, po.supplier)
            InventoryReceiptLine.objects.create(receipt=rc, item=item, description=ln.description[:200], sku_reference=ln.sku, source_line_id=str(rl.pk),
                                                quantity=accepted, unit_cost=ln.unit_price, batch_no=rl.batch or "", serials=rl.serials or [], owner=click)
    post_ready_lines(None, rc)


def _line_ready(ln: InventoryReceiptLine) -> str:
    it = ln.item
    if it is None:
        return "SKU not mapped"
    if it.track_batch and not ln.batch_no:
        return "batch number needed"
    if it.track_expiry and not ln.expiry_date and not (ln.batch_no and it.batches.filter(number=ln.batch_no, expiry_date__isnull=False).exists()):
        return "expiry date needed"
    if it.track_serial and len(ln.serials or []) != ln.quantity:
        return f"{ln.quantity:g} serial numbers needed"
    return ""


def post_ready_lines(user, rc: InventoryReceipt):
    """Post every complete line to the receiving dock and create its put-away task; flag the rest for details."""
    dock = stock.area(rc.warehouse, "receiving")
    pending = []
    for ln in rc.lines.filter(posted=False).select_related("item", "item__uom", "owner"):
        why = _line_ready(ln)
        if why:
            pending.append(f"{ln.description}: {why}")
            continue
        with transaction.atomic():
            mv = stock.move(rc.organization, kind=StockMove.Kind.RECEIPT, item=ln.item, quantity=ln.quantity, owner=ln.owner, to_location=dock,
                            batch_no=ln.batch_no, expiry_date=ln.expiry_date, serials=ln.serials, unit_cost=ln.unit_cost,
                            reference=("inventory.receipt", rc.pk, rc.number), user=user or rc.received_by, idempotency_key=f"rcv-line-{ln.pk}")
            if ln.owner.is_click:
                stock.update_avg_cost(ln.item, ln.quantity, ln.unit_cost)
            ln.posted = True
            ln.save(update_fields=["posted", "updated_at"])
            InventoryTask.objects.create(organization=rc.organization, kind="putaway", warehouse=rc.warehouse, item=ln.item, owner=ln.owner,
                                         quantity=ln.quantity, batch_no=ln.batch_no, from_location=dock, from_state="available",
                                         suggested_location=stock.suggest_putaway(ln.item, rc.warehouse, ln.owner, ln.batch_no),
                                         reference_type="inventory.receipt", reference_id=str(rc.pk), reference_label=rc.number, priority=2)
        del mv
    rc.status = "mapping" if pending else ("putaway" if rc.warehouse.tasks.filter(kind="putaway", status="open", reference_id=str(rc.pk)).exists()
                                           else "completed")
    rc.save(update_fields=["status", "updated_at"])
    if pending:
        raise_exception(rc.organization, "receipt_details_missing", f"{rc.number}: " + "; ".join(pending)[:450], warehouse=rc.warehouse,
                        source=("inventory.receipt", rc.pk), dedupe=f"rcv-details-{rc.pk}")
    return pending


def complete_line(request, ctx, ln: InventoryReceiptLine, d: dict):
    rc = ln.receipt
    wh_scope_check(ctx, "inventory.receipt.receive", rc.warehouse)
    if ln.posted:
        raise DomainError("This line is already received.", code="invalid_state", status_code=409)
    if d.get("item_id"):
        ln.item = get(InventoryItem.objects.filter(organization=ctx.organization, is_active=True), d["item_id"], "SKU not found.")
    if "batch_no" in d:
        ln.batch_no = str(d.get("batch_no") or "").strip()[:60]
    if d.get("expiry_date"):
        ln.expiry_date = parse_date(str(d["expiry_date"]))
    if "serials" in d:
        ln.serials = [str(s).strip() for s in d.get("serials") or [] if str(s).strip()]
    ln.save()
    record(request, "inventory.receipt.line_completed", category="data", module="inventory", resource=rc, new={"line": ln.description, "sku": ln.item.sku if ln.item else None})
    pending = post_ready_lines(request.user, rc)
    if not pending:
        InventoryException.objects.filter(organization=ctx.organization, dedupe_key=f"rcv-details-{rc.pk}", status="open").update(
            status="resolved", resolution="Details completed", resolved_by=request.user)
    return rc


def complete_task(request, ctx, task: InventoryTask, d: dict) -> InventoryTask:
    """Put-away / move: stock goes from the task's source to the chosen location. Overriding the suggestion needs a reason."""
    perm = {"putaway": "inventory.receipt.putaway", "move": "inventory.stock.move", "replenish": "inventory.stock.move"}.get(task.kind)
    if perm is None:
        raise DomainError("Pick tasks are completed from the fulfillment order.", code="invalid_state", status_code=409)
    wh_scope_check(ctx, perm, task.warehouse)
    if task.status != "open":
        raise DomainError("This task is already closed.", code="invalid_state", status_code=409)
    loc = get(task.warehouse.locations.filter(is_active=True), d.get("location_id"), "Scan or choose the destination location.")
    if loc.kind not in Location.STORABLE + ("staging",):
        raise DomainError("Put stock away into a storage location.", code="validation_error")
    reason = str(d.get("override_reason", "")).strip()
    if task.suggested_location_id and loc.pk != task.suggested_location_id and not reason:
        raise DomainError(f"The suggested location is {task.suggested_location.code}. Give a reason to use {loc.code} instead.", code="override_reason_required")
    if loc.temperature and task.item.storage != "ambient" and loc.temperature != task.item.storage:
        raise DomainError(f"{task.item.sku} needs {task.item.storage} storage; {loc.code} is {loc.temperature}.", code="storage_mismatch")
    if task.item.hazardous and not loc.hazardous_allowed:
        raise DomainError(f"{loc.code} isn't approved for hazardous goods.", code="storage_mismatch")
    qty = stock.dq(d.get("quantity") or (task.quantity - task.done_qty))
    if qty <= 0 or qty > task.quantity - task.done_qty:
        raise DomainError(f"Put away between 1 and {task.quantity - task.done_qty:g}.", code="validation_error")
    with transaction.atomic():
        stock.move(ctx.organization, kind=StockMove.Kind.PUTAWAY if task.kind == "putaway" else StockMove.Kind.MOVE, item=task.item, quantity=qty,
                   owner=task.owner, from_location=task.from_location, from_state=task.from_state, to_location=loc, batch_no=task.batch_no,
                   serials=d.get("serials") or [], reference=(task.reference_type, task.reference_id, task.reference_label), user=request.user,
                   note=reason, idempotency_key=str(d.get("idempotency_key") or f"task-{task.pk}-{task.done_qty + qty}")[:120])
        task.done_qty += qty
        if task.done_qty >= task.quantity:
            task.status, task.done_by, task.done_at = "done", request.user, timezone.now()
        task.to_location, task.override_reason = loc, reason[:200]
        task.save()
        if task.reference_type == "inventory.receipt" and task.status == "done":
            rc = InventoryReceipt.objects.filter(pk=task.reference_id).first()
            if rc and not rc.lines.filter(posted=False).exists() and not InventoryTask.objects.filter(reference_id=str(rc.pk), kind="putaway", status="open").exists():
                InventoryReceipt.objects.filter(pk=rc.pk).update(status="completed")
    return task


def internal_move(request, ctx, d: dict):
    w = get(Warehouse.objects.filter(organization=ctx.organization), d.get("warehouse_id"))
    wh_scope_check(ctx, "inventory.stock.move", w)
    item = get(InventoryItem.objects.filter(organization=ctx.organization), d.get("item_id"))
    src = get(w.locations.all(), d.get("from_location_id"))
    dst = get(w.locations.filter(is_active=True), d.get("to_location_id"))
    if src.kind in ("transit", "quarantine") or dst.kind in ("transit", "quarantine"):
        raise DomainError("Use the quarantine / transfer workflows for those areas.", code="validation_error")
    return stock.move(ctx.organization, kind=StockMove.Kind.MOVE, item=item, quantity=d.get("quantity"), owner=owner_for(ctx, d), from_location=src,
                      to_location=dst, batch_no=str(d.get("batch_no", "")), serials=d.get("serials") or [], note=str(d.get("note", ""))[:300],
                      user=request.user, idempotency_key=str(d.get("idempotency_key", ""))[:120], reference=("inventory.move", "", "Internal move"))

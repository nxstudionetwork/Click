"""/api/v1/os/inventory/* — Inventory & Warehouse. Every list is filtered by the warehouses the caller's scope covers
(a warehouse belongs to a branch / region); values appear only with inventory.valuation.view."""

from __future__ import annotations

from django.db.models import Q, Sum
from rest_framework import status
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView, _csv, _page
from apps.organization.models import OrgUnit

from . import insight, setup, stock
from .models import (InventoryItem, InventoryReceipt, InventoryReceiptLine, InventoryTask, Location, ReasonCode, StockBalance, StockMove, StockOwner,
                     UnitOfMeasure, Warehouse, WarehouseType)

NAV = [
    ("overview", "Overview", [("home", "Inventory home", "/inventory", None), ("exceptions", "Alerts & exceptions", "/inventory/exceptions", "inventory.exception.view"),
                              ("analytics", "Analytics", "/inventory/analytics", "inventory.analytics.view")]),
    ("stock", "Product & stock", [("items", "Items / SKUs", "/inventory/items", "inventory.item.view"), ("stock", "Stock by SKU & location", "/inventory/stock",
                                                                                                          "inventory.stock.view"),
                                  ("ledger", "Stock ledger", "/inventory/ledger", "inventory.stock.view"),
                                  ("partner", "Partner-owned stock", "/inventory/partner-stock", "inventory.partner_stock.view")]),
    ("warehousing", "Warehousing", [("warehouses", "Warehouses & locations", "/inventory/warehouses", "inventory.warehouse.view")]),
    ("operations", "Warehouse operations", [("receiving", "Receiving & put-away", "/inventory/receiving", "inventory.receipt.view"),
                                            ("fulfillment", "Picking, packing & dispatch", "/inventory/fulfillment", "inventory.fulfillment.view"),
                                            ("transfers", "Transfers & in transit", "/inventory/transfers", "inventory.transfer.view"),
                                            ("operator", "Operator (scan)", "/inventory/operator", "inventory.receipt.putaway|inventory.fulfillment.pick|inventory.count.count")]),
    ("control", "Inventory control", [("counts", "Cycle counts", "/inventory/counts", "inventory.count.view"),
                                      ("adjustments", "Adjustments & opening", "/inventory/adjustments", "inventory.adjustment.view"),
                                      ("quality", "Quarantine & damage", "/inventory/quality", "inventory.quality.view"),
                                      ("expiry", "Expiry", "/inventory/expiry", "inventory.quality.view"),
                                      ("returns", "Returns", "/inventory/returns", "inventory.return.view")]),
    ("planning", "Planning & value", [("replenishment", "Replenishment", "/inventory/replenishment", "inventory.planning.view"),
                                      ("valuation", "Valuation & reconciliation", "/inventory/valuation", "inventory.valuation.view")]),
    ("admin", "Administration", [("settings", "Inventory settings", "/inventory/settings", "inventory.settings.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def warehouses_for(ctx, code):
    """None = all (organization-wide); otherwise the warehouses whose branch the scope covers."""
    s = ctx.require(code)
    if s.org_wide:
        return None
    return list(Warehouse.objects.filter(organization=ctx.organization).filter(s.q(unit="org_unit", organization="organization")))


def wf(qs, whs, field="warehouse"):
    return qs if whs is None else qs.filter(**{f"{field}__in": [w.pk for w in whs]})


def item_row(i: InventoryItem):
    return {"id": str(i.pk), "sku": i.sku, "name": i.name, "type": i.item_type, "type_label": i.get_item_type_display(), "category": i.category,
            "uom": i.uom.code, "barcode": i.barcode, "gtin": i.gtin, "storage": i.storage, "batch": i.track_batch, "serial": i.track_serial,
            "expiry": i.track_expiry, "abc": i.abc_class, "catalog": bool(i.catalog_product_id), "active": i.is_active}


def bal_row(b: StockBalance, value=False):
    r = {"id": str(b.pk), "item_id": str(b.item_id), "sku": b.item.sku, "name": b.item.name, "warehouse": b.warehouse.code, "location": b.location.code, "location_id": str(b.location_id),
         "location_kind": b.location.kind, "owner": b.owner.name, "owner_kind": b.owner.kind, "batch": b.batch_no, "expiry": b.expiry_date, "state": b.state,
         "quantity": b.quantity, "uom": b.item.uom.code, "received": b.first_received_at, "last_moved": b.last_moved_at}
    if value and b.owner.kind == "click":
        r["value"] = (b.quantity * b.item.avg_cost).quantize(stock.CENT)
    return r


def move_row(m: StockMove, value=False):
    r = {"id": str(m.pk), "at": m.occurred_at, "kind": m.kind, "kind_label": m.get_kind_display(), "sku": m.item.sku, "quantity": m.quantity, "uom": m.uom,
         "from": str(m.from_location) if m.from_location_id else None, "from_state": m.from_state, "to": str(m.to_location) if m.to_location_id else None,
         "to_state": m.to_state, "owner": m.owner.name, "to_owner": m.to_owner.name if m.to_owner_id else None, "batch": m.batch_no, "serials": m.serials,
         "reason": m.reason_code, "note": m.note, "reference": m.reference_label, "reference_type": m.reference_type,
         "user": m.user.full_name if m.user_id else "System", "approved": bool(m.approval_id), "journal": m.journal.number if m.journal_id else None}
    if value:
        r["unit_cost"], r["value"] = m.unit_cost, m.value
    return r


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        out = [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
               if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]
        return Response({"sections": out})


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        if not ctx.has_module("inventory"):
            raise DomainError("You don't have inventory access.", code="forbidden", status_code=403)
        whs = None if ctx.scope("inventory.stock.view").org_wide else (warehouses_for(ctx, "inventory.stock.view") if ctx.has("inventory.stock.view") else [])
        return Response(insight.home(ctx, whs))


def _supplier_qs(org):
    from apps.procurement.models import Supplier

    return Supplier.objects.filter(organization=org, status="active").order_by("legal_name")[:500]


class LookupsView(FinView):
    def get(self, request):
        ctx = self.authz
        if not ctx.has_module("inventory"):
            raise DomainError("You don't have inventory access.", code="forbidden", status_code=403)
        org = ctx.organization
        whs = Warehouse.objects.filter(organization=org, status="active")
        return Response({
            "warehouses": [{"id": str(w.pk), "code": w.code, "name": w.name} for w in whs],
            "uoms": [{"id": str(u.pk), "code": u.code, "name": u.name} for u in UnitOfMeasure.objects.filter(organization=org)],
            "types": [{"id": str(t.pk), "code": t.code, "name": t.name} for t in WarehouseType.objects.filter(organization=org)],
            "owners": [{"id": str(o.pk), "name": o.name, "kind": o.kind} for o in StockOwner.objects.filter(organization=org)],
            "reasons": [{"code": r.code, "label": r.label, "applies": r.applies_to, "evidence": r.requires_evidence}
                        for r in ReasonCode.objects.filter(organization=org, is_active=True)],
            "items": [{"id": str(i.pk), "sku": i.sku, "name": i.name, "uom": i.uom.code, "batch": i.track_batch, "serial": i.track_serial,
                       "expiry": i.track_expiry, "type": i.item_type}
                      for i in InventoryItem.objects.filter(organization=org, is_active=True).select_related("uom")[:2000]],
            "item_types": [{"value": v, "label": lbl} for v, lbl in InventoryItem.ItemType.choices],
            "suppliers": [{"id": str(x.pk), "name": str(x)} for x in _supplier_qs(org)] if ctx.has("inventory.return.create") or ctx.has("inventory.quality.manage") else [],
            "units": [{"id": str(u.pk), "name": u.name, "code": u.code} for u in OrgUnit.objects
                      .filter(organization=org, is_active=True).order_by("path")] if ctx.has("inventory.warehouse.create") else [],
            "states": [{"value": v, "label": lbl} for v, lbl in StockBalance._meta.get_field("state").choices],
        })


# --- items -----------------------------------------------------------------------------------------------------------
class ItemsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("inventory.item.view")
        qs = InventoryItem.objects.filter(organization=ctx.organization).select_related("uom")
        p = request.query_params
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(sku__icontains=q) | Q(name__icontains=q) | Q(barcode=q) | Q(gtin=q))
        if t := p.get("type"):
            qs = qs.filter(item_type=t)
        if p.get("active") != "all":
            qs = qs.filter(is_active=True)
        if p.get("export") == "csv":
            ctx.require("inventory.stock.export")
            record(request, "inventory.items.export", category="export", module="inventory")
            return _csv([item_row(i) for i in qs[:50000]], "inventory-items")
        return _page(self, qs, item_row)

    def post(self, request):
        i = setup.save_item(request, self.authz, request.data)
        return Response(item_row(i), status=status.HTTP_201_CREATED)


class ItemDetailView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        ctx.require("inventory.item.view")
        i = setup.get(InventoryItem.objects.filter(organization=ctx.organization).select_related("uom", "catalog_product"), pk)
        whs = warehouses_for(ctx, "inventory.stock.view") if ctx.has("inventory.stock.view") else []
        bals = wf(StockBalance.objects.filter(item=i, quantity__gt=0), whs).select_related("item", "item__uom", "warehouse", "location", "owner")
        value = ctx.has("inventory.valuation.view")
        click = stock.click_owner(ctx.organization)
        per_wh = []
        for w in wf(Warehouse.objects.filter(organization=ctx.organization, status="active"), whs, "pk"):
            oh = stock.on_hand(i, warehouse=w, owner=click)
            if oh or i.policies.filter(warehouse=w).exists():
                per_wh.append({"warehouse": w.code, "warehouse_id": str(w.pk), "on_hand": oh, "reserved": stock.reserved(i, w, click),
                               "available": stock.available(i, w, click), "inbound": insight.inbound(i, w)})
        return Response({
            **item_row(i), "brand": i.brand, "weight_kg": i.weight_kg, "dimensions_cm": i.dimensions_cm, "hazardous": i.hazardous,
            "shelf_life_days": i.shelf_life_days, "rotation": i.rotation, "tax_class": i.tax_class,
            "catalog_product": {"id": str(i.catalog_product_id), "name": i.catalog_product.name, "store": i.catalog_product.store.name} if i.catalog_product_id else None,
            "avg_cost": i.avg_cost if value else None, "balances": [bal_row(b, value) for b in bals[:500]], "by_warehouse": per_wh,
            "policies": [{"id": str(p.pk), "warehouse": p.warehouse.code if p.warehouse_id else "All", "min": p.min_qty, "max": p.max_qty,
                          "reorder_point": p.reorder_point, "safety_stock": p.safety_stock, "lead_time_days": p.lead_time_days,
                          "supplier": str(p.preferred_supplier) if p.preferred_supplier_id else None} for p in i.policies.select_related("warehouse", "preferred_supplier")],
            "suppliers": [{"supplier": str(s.supplier), "supplier_sku": s.supplier_sku, "lead_time_days": s.lead_time_days, "moq": s.moq, "preferred": s.is_preferred}
                          for s in i.suppliers.select_related("supplier")],
            "batches": [{"number": b.number, "expiry": b.expiry_date, "received": b.received_on} for b in i.batches.order_by("expiry_date")[:100]],
            "serials": [{"serial": s.serial, "status": s.status, "location": str(s.location) if s.location_id else None} for s in i.serials.select_related("location", "location__warehouse")[:200]],
            "forecast": insight.forecast(i),
            "recent_moves": [move_row(m, value) for m in wf(StockMove.objects.filter(item=i), whs, "to_location__warehouse")
                             .select_related("item", "from_location__warehouse", "to_location__warehouse", "owner", "to_owner", "user", "journal")[:30]]
            if whs is None else [move_row(m, value) for m in StockMove.objects.filter(item=i).filter(
                Q(from_location__warehouse__in=whs) | Q(to_location__warehouse__in=whs)).select_related(
                "item", "from_location__warehouse", "to_location__warehouse", "owner", "to_owner", "user", "journal")[:30]],
        })

    def patch(self, request, pk):
        ctx = self.authz
        i = setup.get(InventoryItem.objects.filter(organization=ctx.organization), pk)
        return Response(item_row(setup.save_item(request, ctx, request.data, i)))

    def post(self, request, pk, action):
        ctx = self.authz
        i = setup.get(InventoryItem.objects.filter(organization=ctx.organization), pk)
        if action == "policy":
            setup.set_policy(request, ctx, i, request.data)
        elif action == "supplier":
            setup.link_supplier(request, ctx, i, request.data)
        else:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        return Response({"ok": True})


# --- stock & ledger ----------------------------------------------------------------------------------------------------
class StockView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.stock.view")
        p = request.query_params
        qs = wf(StockBalance.objects.filter(organization=ctx.organization, quantity__gt=0), whs) \
            .select_related("item", "item__uom", "warehouse", "location", "owner")
        if w := p.get("warehouse"):
            qs = qs.filter(warehouse_id=w)
        if it := p.get("item"):
            qs = qs.filter(item_id=it)
        if s := p.get("state"):
            qs = qs.filter(state=s)
        if o := p.get("owner_kind"):
            qs = qs.filter(owner__kind=o)
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(item__sku__icontains=q) | Q(item__name__icontains=q) | Q(location__code__iexact=q) | Q(batch_no__iexact=q))
        value = ctx.has("inventory.valuation.view")
        if p.get("group") == "sku":
            rows = qs.values("item_id", "item__sku", "item__name", "item__uom__code", "owner__kind", "state").annotate(qty=Sum("quantity")).order_by("item__sku")
            data = [{"item_id": str(r["item_id"]), "sku": r["item__sku"], "name": r["item__name"], "uom": r["item__uom__code"], "owner_kind": r["owner__kind"],
                     "state": r["state"], "quantity": r["qty"]} for r in rows[:5000]]
            return _csv(data, "stock-by-sku") if p.get("export") == "csv" and ctx.require("inventory.stock.export") else Response({"results": data})
        if p.get("export") == "csv":
            ctx.require("inventory.stock.export")
            record(request, "inventory.stock.export", category="export", module="inventory")
            return _csv([bal_row(b, value) for b in qs[:100000]], "stock")
        return _page(self, qs.order_by("item__sku", "location__code"), lambda b: bal_row(b, value))


class LedgerView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.stock.view")
        qs = StockMove.objects.filter(organization=ctx.organization).select_related("item", "from_location__warehouse", "to_location__warehouse", "owner",
                                                                                  "to_owner", "user", "journal")
        if whs is not None:
            qs = qs.filter(Q(from_location__warehouse__in=whs) | Q(to_location__warehouse__in=whs))
        p = request.query_params
        if it := p.get("item"):
            qs = qs.filter(item_id=it)
        if k := p.get("kind"):
            qs = qs.filter(kind=k)
        if ref := p.get("reference"):
            qs = qs.filter(Q(reference_label__icontains=ref) | Q(reference_id=ref))
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(item__sku__icontains=q) | Q(batch_no__iexact=q) | Q(serials__contains=[q]))
        value = ctx.has("inventory.valuation.view")
        if p.get("export") == "csv":
            ctx.require("inventory.stock.export")
            record(request, "inventory.ledger.export", category="export", module="inventory")
            return _csv([move_row(m, value) for m in qs[:100000]], "stock-ledger")
        return _page(self, qs, lambda m: move_row(m, value))


class MovesView(FinView):
    def post(self, request):
        m = setup.internal_move(request, self.authz, request.data)
        return Response(move_row(m), status=status.HTTP_201_CREATED)


# --- warehouses --------------------------------------------------------------------------------------------------------
def wh_row(w: Warehouse):
    return {"id": str(w.pk), "code": w.code, "name": w.name, "type": w.type.name, "branch": w.org_unit.name, "city": w.city, "ownership": w.ownership,
            "ownership_label": w.get_ownership_display(), "operator": w.operator, "operator_label": w.get_operator_display(), "operator_name": w.operator_name,
            "manager": w.manager.full_name if w.manager_id else None, "capacity": w.capacity_units, "status": w.status,
            "units": w.balances.filter(quantity__gt=0).exclude(location__kind="transit").aggregate(t=Sum("quantity"))["t"] or 0}


class WarehousesView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.warehouse.view")
        qs = wf(Warehouse.objects.filter(organization=ctx.organization), whs, "pk").select_related("type", "org_unit", "manager")
        return Response({"results": [wh_row(w) for w in qs]})

    def post(self, request):
        return Response(wh_row(setup.create_warehouse(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class WarehouseDetailView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        w = setup.get(Warehouse.objects.filter(organization=ctx.organization).select_related("type", "org_unit", "manager"), pk)
        ctx.require("inventory.warehouse.view", unit=w.org_unit)
        occ = {r["location_id"]: r["u"] for r in w.balances.filter(quantity__gt=0).values("location_id").annotate(u=Sum("quantity"))}
        return Response({**wh_row(w), "address": w.address, "state": w.state, "operating_hours": w.operating_hours,
                         "locations": [{"id": str(loc.pk), "code": loc.code, "kind": loc.kind, "name": loc.name, "parent": str(loc.parent_id) if loc.parent_id else None,
                                        "barcode": loc.barcode, "capacity": loc.capacity_units, "temperature": loc.temperature, "hazardous": loc.hazardous_allowed,
                                        "active": loc.is_active, "units": occ.get(loc.pk, 0)} for loc in w.locations.order_by("code")]})

    def post(self, request, pk, action=None):
        ctx = self.authz
        w = setup.get(Warehouse.objects.filter(organization=ctx.organization), pk)
        if action == "locations":
            loc = setup.create_location(request, ctx, w, request.data)
            return Response({"id": str(loc.pk), "code": loc.code}, status=status.HTTP_201_CREATED)
        raise DomainError("Unknown action.", code="not_found", status_code=404)

    def patch(self, request, pk):
        ctx = self.authz
        w = setup.get(Warehouse.objects.filter(organization=ctx.organization), pk)
        ctx.require("inventory.warehouse.edit", unit=w.org_unit)
        old = {"status": w.status, "capacity": str(w.capacity_units), "manager": str(w.manager_id)}
        for f in ("name", "address", "city", "state", "operating_hours", "status"):
            if f in request.data:
                setattr(w, f, str(request.data[f])[:300])
        if "capacity_units" in request.data:
            w.capacity_units = request.data["capacity_units"] or None
        if "manager_id" in request.data:
            w.manager_id = request.data["manager_id"] or None
        w.save()
        record(request, "inventory.warehouse.changed", category="config", module="inventory", resource=w, old=old,
               new={"status": w.status, "capacity": str(w.capacity_units), "manager": str(w.manager_id)})
        return Response(wh_row(w))


# --- receiving & tasks -------------------------------------------------------------------------------------------------
def receipt_row(rc: InventoryReceipt, full=False):
    r = {"id": str(rc.pk), "number": rc.number, "warehouse": rc.warehouse.code, "source": rc.get_source_display(), "source_label": rc.source_label,
         "supplier": str(rc.supplier) if rc.supplier_id else None, "status": rc.status, "status_label": rc.get_status_display(), "created_at": rc.created_at}
    if full:
        r["lines"] = [{"id": str(ln.pk), "description": ln.description, "sku_reference": ln.sku_reference, "item": ln.item.sku if ln.item_id else None,
                       "item_id": str(ln.item_id) if ln.item_id else None, "quantity": ln.quantity, "batch": ln.batch_no, "expiry": ln.expiry_date,
                       "serials": ln.serials, "posted": ln.posted, "missing": setup._line_ready(ln) if not ln.posted else ""}
                      for ln in rc.lines.select_related("item")]
        r["putaway"] = [task_row(t) for t in InventoryTask.objects.filter(reference_id=str(rc.pk), kind="putaway").select_related(
            "item", "from_location", "suggested_location", "to_location", "warehouse")]
    return r


def task_row(t: InventoryTask):
    return {"id": str(t.pk), "kind": t.kind, "kind_label": t.get_kind_display(), "warehouse": t.warehouse.code, "sku": t.item.sku, "name": t.item.name,
            "item_barcode": t.item.barcode, "quantity": t.quantity, "done": t.done_qty, "batch": t.batch_no,
            "from": t.from_location.code if t.from_location_id else None, "suggested": t.suggested_location.code if t.suggested_location_id else None,
            "suggested_id": str(t.suggested_location_id) if t.suggested_location_id else None, "to": t.to_location.code if t.to_location_id else None,
            "reference": t.reference_label, "status": t.status, "priority": t.priority, "override_reason": t.override_reason}


class ReceiptsView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.receipt.view")
        qs = wf(InventoryReceipt.objects.filter(organization=ctx.organization), whs).select_related("warehouse", "supplier")
        if s := request.query_params.get("status"):
            qs = qs.filter(status=s)
        expected = []
        if request.query_params.get("expected") == "1":
            from apps.procurement.models import PurchaseOrderLine

            for ln in PurchaseOrderLine.objects.filter(order__organization=ctx.organization, is_inventory=True,
                                                       order__status__in=["approved", "sent", "confirmed", "partially_received"]).select_related("order", "order__supplier",
                                                                                                                                                 "order__org_unit")[:300]:
                w = setup.receiving_warehouse(ctx.organization, ln.order)
                if whs is not None and w not in whs:
                    continue
                expected.append({"po": ln.order.number, "supplier": str(ln.order.supplier), "description": ln.description, "sku": ln.sku,
                                 "mapped": bool(setup.resolve_item(ctx.organization, ln.sku, ln.order.supplier)), "ordered": ln.quantity,
                                 "received": ln.received_qty, "pending": ln.quantity - ln.received_qty, "expected": ln.order.expected_delivery,
                                 "warehouse": w.code if w else None})
            return Response({"results": expected})
        return _page(self, qs, receipt_row)


class ReceiptDetailView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        rc = setup.get(InventoryReceipt.objects.filter(organization=ctx.organization).select_related("warehouse", "supplier"), pk)
        ctx.require("inventory.receipt.view", unit=rc.warehouse.org_unit)
        return Response(receipt_row(rc, full=True))


class ReceiptLineView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        ln = setup.get(InventoryReceiptLine.objects.filter(receipt__organization=ctx.organization).select_related("receipt", "receipt__warehouse"), pk)
        rc = setup.complete_line(request, ctx, ln, request.data)
        return Response(receipt_row(rc, full=True))


class TasksView(FinView):
    def get(self, request):
        ctx = self.authz
        codes = [c for c in ("inventory.receipt.putaway", "inventory.fulfillment.pick", "inventory.stock.move") if ctx.has(c)]
        if not codes:
            raise DomainError("You don't have warehouse task access.", code="forbidden", status_code=403)
        whs = set()
        all_ = False
        for c in codes:
            w = warehouses_for(ctx, c)
            all_ = all_ or w is None
            whs |= set(w or [])
        qs = InventoryTask.objects.filter(organization=ctx.organization, status=request.query_params.get("status", "open"))
        qs = qs if all_ else qs.filter(warehouse__in=whs)
        if k := request.query_params.get("kind"):
            qs = qs.filter(kind=k)
        if w := request.query_params.get("warehouse"):
            qs = qs.filter(warehouse_id=w)
        if request.query_params.get("mine") == "1":
            qs = qs.filter(Q(assigned_to=request.user) | Q(assigned_to__isnull=True))
        return _page(self, qs.select_related("item", "warehouse", "from_location", "suggested_location", "to_location"), task_row)


class TaskActionView(FinView):
    def post(self, request, pk, action):
        from . import operations

        ctx = self.authz
        t = setup.get(InventoryTask.objects.filter(organization=ctx.organization).select_related("item", "item__uom", "warehouse", "from_location",
                                                                                                "suggested_location", "to_location", "owner"), pk)
        if action == "complete":
            t = setup.complete_task(request, ctx, t, request.data)
        elif action == "pick":
            t = operations.confirm_pick(request, ctx, t, request.data)
        elif action == "assign":
            setup.wh_scope_check(ctx, "inventory.stock.move" if t.kind != "pick" else "inventory.fulfillment.pick", t.warehouse)
            t.assigned_to_id = request.data.get("user_id") or request.user.pk
            t.save(update_fields=["assigned_to", "updated_at"])
        else:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        return Response(task_row(t))


class ScanView(FinView):
    """Operator scan: resolve a barcode to an item, location, task or document (only within the caller's warehouses)."""

    def get(self, request):
        ctx = self.authz
        if not ctx.has_module("inventory"):
            raise DomainError("You don't have inventory access.", code="forbidden", status_code=403)
        code = request.query_params.get("code", "").strip()
        if not code:
            raise DomainError("Scan or type a code.", code="validation_error")
        org = ctx.organization
        out = {"code": code, "matches": []}
        it = InventoryItem.objects.filter(organization=org).filter(Q(sku__iexact=code) | Q(barcode=code) | Q(gtin=code)).first()
        if it:
            out["matches"].append({"type": "item", "id": str(it.pk), "label": f"{it.sku} · {it.name}"})
        loc = Location.objects.filter(warehouse__organization=org).filter(Q(barcode__iexact=code) | Q(code__iexact=code)).select_related("warehouse").first()
        if loc and ctx.can("inventory.stock.view", unit=loc.warehouse.org_unit):
            out["matches"].append({"type": "location", "id": str(loc.pk), "label": str(loc),
                                   "stock": [bal_row(b) for b in loc.balances.filter(quantity__gt=0).select_related("item", "item__uom", "warehouse", "location", "owner")[:50]]})
        from .models import FulfillmentOrder, SerialNumber, TransferOrder

        for model, typ, path in ((FulfillmentOrder, "fulfillment", "/inventory/fulfillment"), (TransferOrder, "transfer", "/inventory/transfers"),
                                 (InventoryReceipt, "receipt", "/inventory/receiving")):
            doc = model.objects.filter(organization=org, number__iexact=code).first()
            if doc:
                out["matches"].append({"type": typ, "id": str(doc.pk), "label": doc.number, "path": f"{path}?open={doc.pk}"})
        sn = SerialNumber.objects.filter(item__organization=org, serial=code).select_related("item", "location").first()
        if sn:
            out["matches"].append({"type": "serial", "id": str(sn.pk), "label": f"{sn.item.sku} #{sn.serial} · {sn.get_status_display()}",
                                   "location": str(sn.location) if sn.location_id else None})
        return Response(out)

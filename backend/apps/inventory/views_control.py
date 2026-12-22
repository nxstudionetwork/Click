"""/api/v1/os/inventory/* — fulfillment, transfers, counts, adjustments, quality, returns, planning, value, analytics,
exceptions and settings."""

from __future__ import annotations

from decimal import Decimal

from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView, _csv, _page

from . import control, insight, operations, setup, stock
from .models import (CycleCount, FulfillmentOrder, InventoryException, InventoryItem, QualityCase, ReasonCode, ReturnOrder, StockAdjustment,
                     StockBalance, StockOwner, StoreFulfillment, TransferOrder, UomConversion, UnitOfMeasure, Warehouse, WarehouseType)
from .views import bal_row, task_row, warehouses_for, wf


# --- fulfillment ---------------------------------------------------------------------------------------------------------
def fo_row(f: FulfillmentOrder, full=False):
    r = {"id": str(f.pk), "number": f.number, "warehouse": f.warehouse.code, "owner": f.owner.name, "owner_kind": f.owner.kind, "reference": f.reference_label,
         "order": f.order.number if f.order_id else None, "destination": f.destination, "status": f.status, "status_label": f.get_status_display(),
         "priority": f.priority, "carrier": f.carrier, "tracking": f.tracking, "dispatched_at": f.dispatched_at, "created_at": f.created_at}
    if full:
        r["lines"] = [{"id": str(ln.pk), "item_id": str(ln.item_id), "sku": ln.item.sku, "name": ln.item.name, "quantity": ln.quantity, "reserved": ln.reserved_qty,
                       "picked": ln.picked_qty, "packed": ln.packed_qty, "dispatched": ln.dispatched_qty} for ln in f.lines.select_related("item")]
        r["packages"] = [{"number": p.number, "weight": p.weight_kg, "dimensions": p.dimensions_cm, "contents": p.contents,
                          "packed_by": p.packed_by.full_name if p.packed_by_id else None} for p in f.packages.select_related("packed_by")]
        from .models import InventoryTask

        r["picks"] = [task_row(t) for t in InventoryTask.objects.filter(reference_id=str(f.pk), kind="pick").select_related(
            "item", "warehouse", "from_location", "suggested_location", "to_location")]
    return r


class FulfillmentView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.fulfillment.view")
        qs = wf(FulfillmentOrder.objects.filter(organization=ctx.organization), whs).select_related("warehouse", "owner", "order")
        st = request.query_params.get("status", "active")
        qs = qs.exclude(status__in=["dispatched", "cancelled"]) if st == "active" else (qs if st == "all" else qs.filter(status=st))
        return _page(self, qs, fo_row)

    def post(self, request):
        ctx = self.authz
        if request.data.get("sync"):
            ctx.require("inventory.fulfillment.pick")
            return Response(operations.sync_orders(ctx.organization))
        w = setup.get(Warehouse.objects.filter(organization=ctx.organization), request.data.get("warehouse_id"), "Choose a warehouse.")
        setup.wh_scope_check(ctx, "inventory.fulfillment.pick", w)
        lines = [(setup.get(InventoryItem.objects.filter(organization=ctx.organization), r.get("item_id")), stock.dq(r.get("quantity")))
                 for r in request.data.get("lines") or []]
        if not lines or any(q <= 0 for _, q in lines):
            raise DomainError("Add items with positive quantities.", code="validation_error")
        purpose = str(request.data.get("purpose", "")).strip()
        if not purpose:
            raise DomainError("Say what this issue is for (internal use, event, branch supply …).", code="validation_error")
        f = operations.create_fulfillment(ctx.organization, warehouse=w, owner=setup.owner_for(ctx, request.data), lines=lines,
                                          reference=("inventory.manual", "", purpose[:80]), destination=str(request.data.get("destination", "")), user=request.user)
        record(request, "inventory.fulfillment.created", category="data", module="inventory", resource=f, new={"purpose": purpose})
        return Response(fo_row(f, True), status=status.HTTP_201_CREATED)


class FulfillmentDetailView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        f = setup.get(FulfillmentOrder.objects.filter(organization=ctx.organization).select_related("warehouse", "owner", "order"), pk)
        ctx.require("inventory.fulfillment.view", unit=f.warehouse.org_unit)
        return Response(fo_row(f, True))

    def post(self, request, pk, action):
        ctx = self.authz
        f = setup.get(FulfillmentOrder.objects.filter(organization=ctx.organization).select_related("warehouse", "owner", "order"), pk)
        if action == "pick":
            operations.start_picking(request, ctx, f)
        elif action == "pack":
            operations.pack(request, ctx, f, request.data)
        elif action == "dispatch":
            operations.dispatch(request, ctx, f, request.data)
        elif action == "cancel":
            operations.cancel_fulfillment(request, ctx, f, str(request.data.get("reason", "")))
        elif action == "retry":
            setup.wh_scope_check(ctx, "inventory.fulfillment.pick", f.warehouse)
            operations.retry_backorder(f, request.user)
        else:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        f.refresh_from_db()
        return Response(fo_row(f, True))


# --- transfers -----------------------------------------------------------------------------------------------------------
def to_row(t: TransferOrder):
    return {"id": str(t.pk), "number": t.number, "from": t.from_warehouse.code, "to": t.to_warehouse.code, "owner": t.owner.name, "reason": t.reason,
            "status": t.status, "status_label": t.get_status_display(), "value": t.value, "requested_by": t.requested_by.full_name, "shipped_at": t.shipped_at,
            "received_at": t.received_at, "carrier": t.carrier, "tracking": t.tracking, "needed_by": t.needed_by,
            "approval_id": str(t.approval_id) if t.approval_id else None,
            "lines": [{"id": str(ln.pk), "sku": ln.item.sku, "name": ln.item.name, "quantity": ln.quantity, "shipped": ln.shipped_qty, "received": ln.received_qty,
                       "missing": ln.discrepancy_qty, "batch": ln.batch_no} for ln in t.lines.select_related("item")]}


class TransfersView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.transfer.view")
        qs = TransferOrder.objects.filter(organization=ctx.organization).select_related("from_warehouse", "to_warehouse", "owner", "requested_by")
        if whs is not None:
            qs = qs.filter(Q(from_warehouse__in=whs) | Q(to_warehouse__in=whs))
        if s := request.query_params.get("status"):
            qs = qs.filter(status=s)
        return _page(self, qs, to_row)

    def post(self, request):
        return Response(to_row(operations.create_transfer(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class TransferActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        t = setup.get(TransferOrder.objects.filter(organization=ctx.organization).select_related("from_warehouse", "to_warehouse", "owner"), pk)
        if action == "ship":
            operations.ship_transfer(request, ctx, t, request.data)
        elif action == "receive":
            operations.receive_transfer(request, ctx, t, request.data)
        elif action == "cancel":
            setup.wh_scope_check(ctx, "inventory.transfer.create", t.from_warehouse)
            if t.status not in ("draft", "approved", "pending_approval"):
                raise DomainError("Shipped transfers can't be cancelled; receive them.", code="invalid_state", status_code=409)
            stock.release("inventory.transfer", t.pk)
            t.status = "cancelled"
            t.save(update_fields=["status", "updated_at"])
        else:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        t.refresh_from_db()
        return Response(to_row(t))


# --- counts ----------------------------------------------------------------------------------------------------------------
def count_row(c: CycleCount, ctx=None, full=False):
    r = {"id": str(c.pk), "number": c.number, "warehouse": c.warehouse.code, "kind": c.get_kind_display(), "blind": c.blind, "status": c.status,
         "status_label": c.get_status_display(), "assigned_to": c.assigned_to.full_name if c.assigned_to_id else None, "due": c.due_date,
         "lines": c.lines.count(), "counted": c.lines.filter(counted_qty__isnull=False).count(), "variance_value": c.variance_value,
         "approval_id": str(c.approval_id) if c.approval_id else None}
    if full:
        show = not c.blind or c.status not in ("counting",) and ctx.has("inventory.count.approve") or (ctx.has("inventory.count.approve") and c.status != "counting")
        rows, _ = control.count_summary(c)
        r["detail"] = [{"id": str(ln.pk), "sku": ln.item.sku, "name": ln.item.name, "location": ln.location.code, "batch": ln.batch_no, "owner": ln.owner.kind,
                        "system": ln.system_qty if show else None, "counted": ln.counted_qty, "recount": ln.recount_qty,
                        "variance": var if show else None, "variance_value": v if show and ctx.has("inventory.valuation.view") else None,
                        "needs_recount": c.status == "review" and ln.recount_qty is None and bool(ln.system_qty) and ln.counted_qty is not None
                        and abs(ln.counted_qty - ln.system_qty) / ln.system_qty * 100 > stock.policy(c.organization).count_recount_pct}
                       for ln, var, v in rows]
        r["blind_hidden"] = not show
    return r


class CountsView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.count.view")
        qs = wf(CycleCount.objects.filter(organization=ctx.organization), whs).select_related("warehouse", "assigned_to").order_by("-created_at")
        return _page(self, qs, count_row)

    def post(self, request):
        c = control.create_count(request, self.authz, request.data)
        return Response(count_row(c, self.authz, True), status=status.HTTP_201_CREATED)


class CountDetailView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        c = setup.get(CycleCount.objects.filter(organization=ctx.organization).select_related("warehouse", "assigned_to"), pk)
        ctx.require("inventory.count.view", unit=c.warehouse.org_unit)
        return Response(count_row(c, ctx, True))

    def post(self, request, pk, action):
        ctx = self.authz
        c = setup.get(CycleCount.objects.filter(organization=ctx.organization).select_related("warehouse"), pk)
        if action == "record":
            control.record_counts(request, ctx, c, request.data.get("lines") or [])
        elif action == "submit":
            control.submit_count(request, ctx, c)
        else:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        c.refresh_from_db()
        return Response(count_row(c, ctx, True))


# --- adjustments, opening, ownership --------------------------------------------------------------------------------------
def adj_row(a: StockAdjustment, value=True):
    return {"id": str(a.pk), "number": a.number, "warehouse": a.warehouse.code, "sku": a.item.sku, "location": a.location.code, "owner": a.owner.name,
            "batch": a.batch_no, "state": a.state, "delta": a.delta, "before": a.before_qty, "after": a.after_qty, "value": a.value if value else None,
            "reason": a.reason_code, "note": a.note, "evidence": a.evidence, "status": a.status, "requested_by": a.requested_by.full_name,
            "count": a.count.number if a.count_id else None, "approval_id": str(a.approval_id) if a.approval_id else None, "created_at": a.created_at}


class AdjustmentsView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.adjustment.view")
        qs = wf(StockAdjustment.objects.filter(organization=ctx.organization), whs).select_related("warehouse", "item", "location", "owner", "requested_by", "count")
        if s := request.query_params.get("status"):
            qs = qs.filter(status=s)
        v = ctx.has("inventory.valuation.view")
        if request.query_params.get("export") == "csv":
            ctx.require("inventory.stock.export")
            return _csv([adj_row(a, v) for a in qs[:50000]], "adjustments")
        return _page(self, qs, lambda a: adj_row(a, v))

    def post(self, request):
        ctx = self.authz
        kind = request.data.get("kind")
        if kind == "opening":
            return Response(control.request_opening(request, ctx, request.data), status=status.HTTP_201_CREATED)
        if kind == "ownership":
            a = control.request_ownership_change(request, ctx, request.data)
            return Response({"approval_id": str(a.pk), "reference": a.reference}, status=status.HTTP_201_CREATED)
        return Response(adj_row(control.request_adjustment(request, ctx, request.data)), status=status.HTTP_201_CREATED)


# --- quality & expiry ---------------------------------------------------------------------------------------------------------
def qc_row(c: QualityCase):
    return {"id": str(c.pk), "number": c.number, "kind": c.kind, "kind_label": c.get_kind_display(), "warehouse": c.warehouse.code, "sku": c.item.sku,
            "name": c.item.name, "location": c.location.code, "owner": c.owner.name, "batch": c.batch_no, "quantity": c.quantity, "value": c.value,
            "reason": c.reason_code, "note": c.note, "evidence": c.evidence, "decision": c.decision, "decision_label": c.get_decision_display() if c.decision else "",
            "inspection": c.inspection_notes, "status": c.status, "status_label": c.get_status_display(), "opened_by": c.opened_by.full_name,
            "approval_id": str(c.approval_id) if c.approval_id else None, "created_at": c.created_at}


class QualityView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.quality.view")
        qs = wf(QualityCase.objects.filter(organization=ctx.organization), whs).select_related("warehouse", "item", "location", "owner", "opened_by")
        st = request.query_params.get("status", "active")
        qs = qs.filter(status__in=["open", "pending_approval", "rejected"]) if st == "active" else (qs if st == "all" else qs.filter(status=st))
        return _page(self, qs.order_by("-created_at"), qc_row)

    def post(self, request):
        return Response(qc_row(control.open_case(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class QualityDecideView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        c = setup.get(QualityCase.objects.filter(organization=ctx.organization).select_related("warehouse", "item", "location", "owner"), pk)
        return Response(qc_row(control.decide_case(request, ctx, c, request.data)))


class ExpiryView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.quality.view")
        days = int(request.query_params.get("days") or 30)
        today = timezone.localdate()
        qs = wf(StockBalance.objects.filter(organization=ctx.organization, quantity__gt=0, expiry_date__isnull=False, expiry_date__lte=today + timezone.timedelta(days=days)),
                whs).exclude(state__in=["missing"]).select_related("item", "item__uom", "warehouse", "location", "owner").order_by("expiry_date")
        rows = [{**bal_row(b, ctx.has("inventory.valuation.view")), "days_left": (b.expiry_date - today).days} for b in qs[:1000]]
        return Response({"results": rows, "buckets": {"expired": sum(1 for r in rows if r["days_left"] < 0), "7": sum(1 for r in rows if 0 <= r["days_left"] <= 7),
                                                     "30": sum(1 for r in rows if 7 < r["days_left"] <= 30)}})


# --- returns -------------------------------------------------------------------------------------------------------------------
def ret_row(r: ReturnOrder):
    return {"id": str(r.pk), "number": r.number, "kind": r.kind, "kind_label": r.get_kind_display(), "warehouse": r.warehouse.code, "owner": r.owner.name,
            "supplier": str(r.supplier) if r.supplier_id else None, "po": r.purchase_order.number if r.purchase_order_id else None, "reason": r.reason,
            "status": r.status, "status_label": r.get_status_display(), "value": r.value, "approval_id": str(r.approval_id) if r.approval_id else None,
            "lines": [{"id": str(ln.pk), "sku": ln.item.sku, "name": ln.item.name, "quantity": ln.quantity, "received": ln.received_qty, "batch": ln.batch_no,
                       "condition": ln.condition, "decision": ln.decision} for ln in r.lines.select_related("item")], "created_at": r.created_at}


class ReturnsView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.return.view")
        qs = wf(ReturnOrder.objects.filter(organization=ctx.organization), whs).select_related("warehouse", "owner", "supplier", "purchase_order").order_by("-created_at")
        if k := request.query_params.get("kind"):
            qs = qs.filter(kind=k)
        return _page(self, qs, ret_row)

    def post(self, request):
        return Response(ret_row(control.create_return(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class ReturnActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        r = setup.get(ReturnOrder.objects.filter(organization=ctx.organization).select_related("warehouse", "owner", "supplier"), pk)
        fn = {"receive": control.receive_return, "inspect": control.inspect_return, "dispatch": control.dispatch_supplier_return}.get(action)
        if fn is None:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        fn(request, ctx, r, request.data)
        r.refresh_from_db()
        return Response(ret_row(r))


# --- owners -----------------------------------------------------------------------------------------------------------------------
class OwnersView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("inventory.stock.view")
        return Response({"results": [{"id": str(o.pk), "kind": o.kind, "kind_label": o.get_kind_display(), "name": o.name, "agreement": o.agreement_reference,
                                      "transfer_rule": o.ownership_transfer_rule, "partner": str(o.partner) if o.partner_id else None,
                                      "supplier": str(o.supplier) if o.supplier_id else None}
                                     for o in StockOwner.objects.filter(organization=ctx.organization).select_related("partner", "supplier")]})

    def post(self, request):
        o = setup.create_owner(request, self.authz, request.data)
        return Response({"id": str(o.pk)}, status=status.HTTP_201_CREATED)


# --- planning, value, analytics -------------------------------------------------------------------------------------------------------
class ReplenishmentView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.planning.view")
        return Response({"results": insight.replenishment(ctx.organization, whs), "formula": "suggested = max − (available + inbound) when position ≤ reorder point"})

    def post(self, request):
        """Turn suggestions into a purchase request (Procurement, approval applies) or a transfer (Inventory)."""
        ctx = self.authz
        ctx.require("inventory.planning.manage")
        d = request.data
        if d.get("action") == "transfer":
            return Response({"transfer": operations.create_transfer(request, ctx, d).number}, status=status.HTTP_201_CREATED)
        from apps.procurement import services as proc
        from apps.procurement.models import ProcurementCategory

        rows = d.get("lines") or []
        items = {str(i.pk): i for i in InventoryItem.objects.filter(organization=ctx.organization, pk__in=[r.get("item_id") for r in rows])}
        if not rows or len(items) != len({r.get("item_id") for r in rows}):
            raise DomainError("Choose the suggestions to order.", code="validation_error")
        cat = next((i.procurement_category for i in items.values() if i.procurement_category_id), None) or \
            ProcurementCategory.objects.filter(organization=ctx.organization, is_inventory=True).first()
        if cat is None:
            raise DomainError("Map these items to a procurement category first.", code="validation_error")
        pr = proc.create_pr(request, ctx, {
            "title": d.get("title") or f"Replenishment — {', '.join(i.sku for i in list(items.values())[:3])}", "category_id": str(cat.pk), "request_type": "goods",
            "justification": d.get("justification") or "Stock at or below reorder point (Inventory replenishment suggestion).",
            "lines": [{"description": items[r["item_id"]].name, "sku": items[r["item_id"]].sku, "quantity": str(r.get("quantity")),
                       "uom": items[r["item_id"]].uom.code, "estimated_unit_cost": str(items[r["item_id"]].avg_cost or 0)} for r in rows]})
        record(request, "inventory.replenishment.requested", category="data", module="inventory", resource=pr, new={"lines": len(rows)})
        return Response({"purchase_request": pr.number, "id": str(pr.pk)}, status=status.HTTP_201_CREATED)


class ValuationView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.valuation.view")
        data = insight.valuation(ctx.organization, whs)
        if request.query_params.get("export") == "csv":
            ctx.require("inventory.valuation.export")
            record(request, "inventory.valuation.export", category="export", module="inventory", sensitive=True)
            return _csv(data["lines"], "inventory-valuation")
        if whs is None:
            data["reconciliation"] = insight.reconciliation(ctx.organization)
        return Response(data)


class PartnerStockView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("inventory.partner_stock.view")
        return Response({"results": insight.partner_stock(ctx.organization, request.query_params.get("q", "").strip()),
                         "note": "Partner-managed figures from the catalog. Partner-owned: never Click inventory or Click asset value."})


class AnalyticsView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.analytics.view")
        data = insight.analytics(ctx.organization, whs, int(request.query_params.get("days") or 90))
        if not ctx.has("inventory.valuation.view"):
            for k in ("click_inventory_value", "shrinkage_value"):
                data[k] = None
            data["aging"] = []
        if sec := request.query_params.get("export"):
            ctx.require("inventory.analytics.export")
            rows = data.get(request.query_params.get("section", "slow_moving")) or []
            return _csv(rows if isinstance(rows, list) else [], f"inventory-{request.query_params.get('section', 'report')}") if sec == "csv" else Response(data)
        return Response(data)


# --- exceptions & settings --------------------------------------------------------------------------------------------------------
class ExceptionsView(FinView):
    def get(self, request):
        ctx = self.authz
        whs = warehouses_for(ctx, "inventory.exception.view")
        qs = InventoryException.objects.filter(organization=ctx.organization)
        if whs is not None:
            qs = qs.filter(Q(warehouse__in=whs) | Q(warehouse__isnull=True))
        st = request.query_params.get("status", "open")
        qs = qs if st == "all" else qs.filter(status=st)
        if k := request.query_params.get("kind"):
            qs = qs.filter(kind=k)
        return _page(self, qs.select_related("warehouse", "item", "owner"), lambda x: {
            "id": str(x.pk), "number": x.number, "kind": x.kind, "kind_label": x.kind.replace("_", " ").capitalize(), "severity": x.severity,
            "warehouse": x.warehouse.code if x.warehouse_id else None, "sku": x.item.sku if x.item_id else None, "description": x.description,
            "detected": x.detected, "status": x.status, "resolution": x.resolution, "created_at": x.created_at})

    def post(self, request):
        ctx = self.authz
        ctx.require("inventory.exception.manage")
        return Response({"flagged": insight.detect(ctx.organization), "expired": control.expire_batches(ctx.organization)})


class ExceptionActionView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        x = setup.get(InventoryException.objects.filter(organization=ctx.organization), pk)
        if x.warehouse_id:
            ctx.require("inventory.exception.manage", unit=x.warehouse.org_unit)
        else:
            ctx.require("inventory.exception.manage")
        res = str(request.data.get("resolution", "")).strip()
        if len(res) < 5:
            raise DomainError("Record what was found and done.", code="validation_error")
        x.status = "dismissed" if request.data.get("dismiss") else "resolved"
        x.resolution, x.resolved_by = res[:500], request.user
        x.save(update_fields=["status", "resolution", "resolved_by", "updated_at"])
        record(request, "inventory.exception.resolved", category="data", module="inventory", resource=x, new={"status": x.status})
        return Response({"ok": True})


POLICY_FIELDS = ("adjustment_approval_value", "adjustment_approval_qty", "transfer_approval_value", "count_recount_pct", "expiry_alert_days", "aging_buckets",
                 "reservation_hours", "default_rotation", "counter_not_approver", "receiver_not_adjuster", "slow_moving_days", "dead_stock_days")


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("inventory.settings.view")
        org = ctx.organization
        p = stock.policy(org)
        return Response({
            "policy": {**{f: getattr(p, f) for f in POLICY_FIELDS}, "default_receiving_warehouse_id": str(p.default_receiving_warehouse_id or "")},
            "uoms": [{"id": str(u.pk), "code": u.code, "name": u.name, "kind": u.kind, "decimals": u.decimals} for u in UnitOfMeasure.objects.filter(organization=org)],
            "conversions": [{"id": str(c.pk), "item": c.item.sku if c.item_id else "All items", "from": c.from_uom.code, "to": c.to_uom.code, "factor": c.factor,
                             "active": c.is_active} for c in UomConversion.objects.filter(organization=org).select_related("item", "from_uom", "to_uom")],
            "reasons": [{"code": r.code, "label": r.label, "applies": r.applies_to, "evidence": r.requires_evidence, "active": r.is_active}
                        for r in ReasonCode.objects.filter(organization=org)],
            "warehouse_types": [{"code": t.code, "name": t.name} for t in WarehouseType.objects.filter(organization=org)],
            "store_mappings": [{"store": m.store.name, "warehouse": m.warehouse.code, "owner": m.owner.name, "active": m.is_active}
                               for m in StoreFulfillment.objects.filter(organization=org)
                               .select_related("store", "warehouse", "owner")],
        })

    def patch(self, request):
        ctx = self.authz
        ctx.require("inventory.settings.configure")
        p = stock.policy(ctx.organization)
        old = {f: str(getattr(p, f)) for f in POLICY_FIELDS}
        for f in POLICY_FIELDS:
            if f in request.data:
                setattr(p, f, request.data[f])
        if "default_receiving_warehouse_id" in request.data:
            p.default_receiving_warehouse = Warehouse.objects.filter(organization=ctx.organization, pk=request.data["default_receiving_warehouse_id"]).first() \
                if request.data["default_receiving_warehouse_id"] else None
        p.full_clean(exclude=["organization"])
        p.save()
        record(request, "inventory.settings.changed", category="config", module="inventory", resource=p, old=old, new={f: str(getattr(p, f)) for f in POLICY_FIELDS})
        return Response({"ok": True})

    def post(self, request):
        """Master data: unit conversions, reason codes, warehouse types and store → warehouse fulfillment mappings (all audited)."""
        ctx = self.authz
        ctx.require("inventory.settings.configure")
        org, d = ctx.organization, request.data
        kind = d.get("kind")
        if kind == "conversion":
            f = setup.get(UnitOfMeasure.objects.filter(organization=org), d.get("from_uom_id"))
            t = setup.get(UnitOfMeasure.objects.filter(organization=org), d.get("to_uom_id"))
            factor = Decimal(str(d.get("factor") or 0))
            if factor <= 0 or f.pk == t.pk:
                raise DomainError("Give two different units and a positive factor.", code="validation_error")
            item = InventoryItem.objects.filter(organization=org, pk=d.get("item_id")).first() if d.get("item_id") else None
            UomConversion.objects.filter(organization=org, item=item, from_uom=f, to_uom=t, is_active=True).update(is_active=False)  # history kept
            obj = UomConversion.objects.create(organization=org, item=item, from_uom=f, to_uom=t, factor=factor)
        elif kind == "reason":
            obj, _ = ReasonCode.objects.update_or_create(organization=org, code=str(d.get("code", "")).strip()[:30] or "other", defaults={
                "label": str(d.get("label", ""))[:80], "applies_to": d.get("applies_to") or ["adjustment"], "requires_evidence": bool(d.get("requires_evidence")),
                "is_active": d.get("is_active", True) is not False})
        elif kind == "warehouse_type":
            obj, _ = WarehouseType.objects.get_or_create(organization=org, code=str(d.get("code", "")).strip()[:20], defaults={"name": str(d.get("name", ""))[:60]})
        elif kind == "store_mapping":
            from apps.stores.models import Store

            store = setup.get(Store.objects.all(), d.get("store_id"), "Store not found.")
            w = setup.get(Warehouse.objects.filter(organization=org), d.get("warehouse_id"))
            owner = setup.owner_for(ctx, d)
            if not str(d.get("confirmation", "")).strip():
                raise DomainError("Confirm the commercial basis: Click holds this store's goods (Click-owned, consignment or fulfillment service).",
                                  code="validation_error")
            obj, _ = StoreFulfillment.objects.update_or_create(store=store, defaults={"organization": org, "warehouse": w, "owner": owner, "is_active": True})
        else:
            raise DomainError("Unknown setting.", code="validation_error")
        record(request, f"inventory.settings.{kind}", category="config", module="inventory", resource=obj, new={k: str(v) for k, v in d.items()})
        return Response({"id": str(obj.pk)}, status=status.HTTP_201_CREATED)

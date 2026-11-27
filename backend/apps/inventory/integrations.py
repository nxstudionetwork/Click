"""Inventory plugs into the shared registries: global search, Business AI, alerts and the central document store.
Every provider filters by the caller's warehouse scope; values only for valuation viewers."""

from decimal import Decimal

from django.db.models import Count, Q
from django.utils import timezone

from apps.documents import access as doc_access
from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import insight
from .models import (CycleCount, FulfillmentOrder, InventoryException, InventoryItem, InventoryReceipt, QualityCase, ReturnOrder, SerialNumber,
                     StockAdjustment, StockBalance, TransferOrder, Warehouse)

ZERO = Decimal("0")


def _whs(ctx, code):
    s = ctx.scope(code)
    if s.is_empty:
        return []
    return None if s.org_wide else list(Warehouse.objects.filter(organization=ctx.organization).filter(s.q(unit="org_unit", organization="organization")))


def _f(qs, whs, field="warehouse"):
    return qs if whs is None else qs.filter(**{f"{field}__in": [w.pk for w in whs]})


# --- search ---------------------------------------------------------------------------------------------------------
def _s_items(ctx, q, n):
    if ctx.scope("inventory.item.view").is_empty:
        return []
    qs = InventoryItem.objects.filter(organization=ctx.organization).filter(Q(sku__iexact=q) | Q(name__icontains=q) | Q(barcode=q) | Q(gtin=q))
    return [{"id": str(i.pk), "title": f"{i.sku} · {i.name}", "subtitle": i.get_item_type_display(), "path": f"/inventory/items?open={i.pk}"} for i in qs[:n]]


def _s_warehouses(ctx, q, n):
    whs = _whs(ctx, "inventory.warehouse.view")
    if whs == []:
        return []
    qs = _f(Warehouse.objects.filter(organization=ctx.organization).filter(Q(code__iexact=q) | Q(name__icontains=q) | Q(city__icontains=q)), whs, "pk")
    return [{"id": str(w.pk), "title": f"{w.code} · {w.name}", "subtitle": f"{w.get_ownership_display()} · {w.city}", "path": f"/inventory/warehouses?open={w.pk}"}
            for w in qs[:n]]


def _s_docs(ctx, q, n):
    out = []
    for model, code, path, label in ((TransferOrder, "inventory.transfer.view", "/inventory/transfers", "Transfer"),
                                     (FulfillmentOrder, "inventory.fulfillment.view", "/inventory/fulfillment", "Fulfillment"),
                                     (InventoryReceipt, "inventory.receipt.view", "/inventory/receiving", "Receipt"),
                                     (CycleCount, "inventory.count.view", "/inventory/counts", "Count"),
                                     (ReturnOrder, "inventory.return.view", "/inventory/returns", "Return"),
                                     (StockAdjustment, "inventory.adjustment.view", "/inventory/adjustments", "Adjustment")):
        whs = _whs(ctx, code)
        if whs == []:
            continue
        qs = model.objects.filter(organization=ctx.organization, number__iexact=q)
        if whs is not None:
            qs = qs.filter(from_warehouse__in=whs) | qs.filter(to_warehouse__in=whs) if model is TransferOrder else qs.filter(warehouse__in=whs)
        out += [{"id": str(x.pk), "title": f"{x.number}", "subtitle": f"{label} · {x.get_status_display()}", "path": f"{path}?open={x.pk}"} for x in qs[:n]]
    if FulfillmentOrder.objects.filter(organization=ctx.organization, order__number__iexact=q).exists() and _whs(ctx, "inventory.fulfillment.view") != []:
        whs = _whs(ctx, "inventory.fulfillment.view")
        out += [{"id": str(f.pk), "title": f"{f.number} (order {q})", "subtitle": f.get_status_display(), "path": f"/inventory/fulfillment?open={f.pk}"}
                for f in _f(FulfillmentOrder.objects.filter(organization=ctx.organization, order__number__iexact=q), whs)[:n]]
    return out[:n]


def _s_batches(ctx, q, n):
    whs = _whs(ctx, "inventory.stock.view")
    if whs == []:
        return []
    out = [{"id": str(b.pk), "title": f"{b.item.sku} batch {b.batch_no}", "subtitle": f"{b.quantity:g} {b.get_state_display()} at {b.location}",
            "path": f"/inventory/stock?q={b.batch_no}"} for b in _f(StockBalance.objects.filter(organization=ctx.organization, batch_no__iexact=q, quantity__gt=0),
                                                                   whs).select_related("item", "location", "location__warehouse")[:n]]
    out += [{"id": str(s.pk), "title": f"{s.item.sku} serial {s.serial}", "subtitle": s.get_status_display(), "path": f"/inventory/ledger?q={s.serial}"}
            for s in SerialNumber.objects.filter(item__organization=ctx.organization, serial__iexact=q).select_related("item")[:n]
            if whs is None or (s.location_id and s.location.warehouse in whs)]
    return out[:n]


for _p in (
    search_mod.Provider("inventory_item", "Inventory items", "inventory.item.view", _s_items),
    search_mod.Provider("warehouse", "Warehouses", "inventory.warehouse.view", _s_warehouses),
    search_mod.Provider("inventory_doc", "Inventory documents", "inventory.stock.view", _s_docs),
    search_mod.Provider("batch_serial", "Batches & serials", "inventory.stock.view", _s_batches),
):
    search_mod.PROVIDERS[_p.type] = _p


# --- documents ----------------------------------------------------------------------------------------------------------
def _doc_rule(model, view_code, edit_code, wh_attr="warehouse"):
    def rule(ctx, resource_id, action, document=None):
        obj = model.objects.filter(pk=resource_id, organization=ctx.organization).first()
        if obj is None:
            return False
        w = getattr(obj, wh_attr)
        return ctx.can(view_code if action == "view" else edit_code, unit=w.org_unit)
    return rule


doc_access.register("inventory.quality")(_doc_rule(QualityCase, "inventory.quality.view", "inventory.quality.manage"))
doc_access.register("inventory.adjustment")(_doc_rule(StockAdjustment, "inventory.adjustment.view", "inventory.adjustment.create"))
doc_access.register("inventory.count")(_doc_rule(CycleCount, "inventory.count.view", "inventory.count.count"))
doc_access.register("inventory.return")(_doc_rule(ReturnOrder, "inventory.return.view", "inventory.return.receive"))
doc_access.register("inventory.transfer")(_doc_rule(TransferOrder, "inventory.transfer.view", "inventory.transfer.create", "from_warehouse"))
doc_access.register("inventory.receipt")(_doc_rule(InventoryReceipt, "inventory.receipt.view", "inventory.receipt.receive"))


# --- Business AI (reads only; it can't adjust, transfer, write off or change ownership) ------------------------------------
def _ai_stockout(ctx, q):
    rows = [r for r in insight.replenishment(ctx.organization, _whs(ctx, "inventory.planning.view")) if r["days_of_cover"] is not None and r["days_of_cover"] <= 14]
    if not rows:
        return {"answer": "No SKU with a reorder rule is projected to run out within 14 days (based on the last 28 days of dispatches — an estimate).",
                "link": "/inventory/replenishment"}
    return {"answer": "Likely to stock out within 14 days (estimate from recent dispatches): " + "; ".join(
        f"{r['sku']} at {r['warehouse']} — {r['days_of_cover']} days of cover, {r['inbound']:g} inbound" for r in rows[:8]) + ".", "link": "/inventory/replenishment"}


def _ai_slow(ctx, q):
    a = insight.analytics(ctx.organization, _whs(ctx, "inventory.analytics.view"))
    rows = a["dead_stock"] + a["slow_moving"]
    if not rows:
        return {"answer": "No slow-moving or dead Click-owned stock right now.", "link": "/inventory/analytics"}
    show_value = ctx.has("inventory.valuation.view")
    return {"answer": "Stock that hasn't moved: " + "; ".join(f"{r['sku']} — {r['idle_days']} days idle, {r['quantity']:g} units" +
                                                            (f", ₹{r['value']:,.0f}" if show_value else "") for r in rows[:8]) + ".", "link": "/inventory/analytics"}


def _ai_expiry(ctx, q):
    today = timezone.localdate()
    qs = _f(StockBalance.objects.filter(organization=ctx.organization, quantity__gt=0, state="available", expiry_date__lte=today + timezone.timedelta(days=30)),
            _whs(ctx, "inventory.quality.view")).select_related("item", "warehouse").order_by("expiry_date")
    if not qs.exists():
        return {"answer": "Nothing available expires within 30 days.", "link": "/inventory/expiry"}
    return {"answer": "Expiring within 30 days: " + "; ".join(f"{b.item.sku} batch {b.batch_no or '—'} ({b.quantity:g}) at {b.warehouse.code} on {b.expiry_date:%d %b}"
                                                            for b in qs[:8]) + ".", "link": "/inventory/expiry"}


def _ai_excess(ctx, q):
    rows = [r for r in insight.replenishment(ctx.organization) if r["transfer_options"]]
    over = insight.analytics(ctx.organization, _whs(ctx, "inventory.analytics.view"))["overstock"]
    if not over:
        return {"answer": "No warehouse holds stock above its maximum level.", "link": "/inventory/analytics"}
    return {"answer": "Above maximum: " + "; ".join(f"{r['sku']} at {r['warehouse']} (+{r['excess']:g})" for r in over[:8]) +
                      (f". Transfer could cover {len(rows)} replenishment need(s) instead of buying." if rows else "."), "link": "/inventory/replenishment"}


def _ai_adjustments(ctx, q):
    n = InventoryException.objects.filter(organization=ctx.organization, kind="unusual_adjustments", status="open").count()
    week = StockAdjustment.objects.filter(organization=ctx.organization, status="posted", created_at__gte=timezone.now() - timezone.timedelta(days=7))
    return {"answer": f"{week.count()} adjustments posted in the last 7 days ({week.filter(delta__lt=0).count()} reductions). {n} pattern(s) flagged for review — "
                      f"patterns, not findings.", "link": "/inventory/adjustments"}


def _ai_value(ctx, q):
    v = insight.valuation(ctx.organization, _whs(ctx, "inventory.valuation.view"))
    others = ", ".join(f"{r['units']:g} units {r['owner_kind'].replace('_', ' ')}" for r in v["not_click_owned"]) or "none"
    return {"answer": f"Click-owned inventory is worth ₹{v['total']:,.0f} at moving average cost. Not Click's (no value counted): {others}.",
            "link": "/inventory/valuation"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("inv_stockout", "Stockout risk", "inventory.planning.view", ("stock out", "stockout", "run out", "running out"), _ai_stockout),
    ai_mod.Tool("inv_slow", "Slow-moving & dead stock", "inventory.analytics.view", ("not moved", "slow moving", "slow-moving", "dead stock", "hasn't moved"), _ai_slow),
    ai_mod.Tool("inv_expiry", "Expiring stock", "inventory.quality.view", ("expire", "expiring", "expiry"), _ai_expiry),
    ai_mod.Tool("inv_excess", "Excess stock", "inventory.analytics.view", ("excess stock", "overstock", "too much stock"), _ai_excess),
    ai_mod.Tool("inv_adjustments", "Unusual adjustments", "inventory.adjustment.view", ("unusual adjustment", "stock adjustments", "adjustments this week"), _ai_adjustments),
    ai_mod.Tool("inv_value", "Inventory value", "inventory.valuation.view", ("inventory value", "inventory worth", "stock value"), _ai_value),
]


# --- alerts -------------------------------------------------------------------------------------------------------------
@alerts_mod.detector("inventory.exceptions", category="operations", source="Inventory", permission="inventory.exception.view")
def _exceptions(org):
    rows = list(InventoryException.objects.filter(organization=org, status="open", severity__in=["high", "critical"]).values("kind").annotate(n=Count("id")))
    total = InventoryException.objects.filter(organization=org, status="open", severity__in=["high", "critical"]).count()
    if not total:
        return []
    return [alerts_mod.Found("inv", "critical" if InventoryException.objects.filter(organization=org, status="open", severity="critical").exists() else "high",
                             f"{total} high-priority inventory exceptions", detail=", ".join(r["kind"].replace("_", " ") for r in rows[:4]),
                             link="/inventory/exceptions", action="Assign an owner and resolve each one.", metric=Decimal(total))]


@alerts_mod.detector("inventory.expiring", category="operations", source="Inventory", permission="inventory.quality.view")
def _expiring(org):
    today = timezone.localdate()
    n = StockBalance.objects.filter(organization=org, quantity__gt=0, state="available", expiry_date__gte=today, expiry_date__lte=today + timezone.timedelta(days=7)).count()
    if not n:
        return []
    return [alerts_mod.Found("exp7", "medium", f"{n} stock batches expire within 7 days", link="/inventory/expiry",
                             action="Sell first (FEFO), transfer, return to supplier or plan disposal.", metric=Decimal(n))]


@alerts_mod.detector("inventory.putaway_backlog", category="operations", source="Inventory", permission="inventory.receipt.view")
def _putaway(org):
    from .models import InventoryTask

    old = InventoryTask.objects.filter(organization=org, kind="putaway", status="open", created_at__lt=timezone.now() - timezone.timedelta(hours=24)).count()
    if not old:
        return []
    return [alerts_mod.Found("putaway", "medium", f"{old} put-away tasks older than 24 hours", link="/inventory/receiving",
                             action="Received stock isn't pickable until it is put away.", metric=Decimal(old))]


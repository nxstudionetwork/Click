"""Planning, valuation and analytics. Every figure says where it comes from; forecasts are labelled estimates.

Formulas (shown in the UI):
  available            = on hand (state available, storage / staging) − active reservations
  inventory position   = available + inbound (open PO lines with this SKU not yet received + transfers in transit)
  replenishment qty    = max − position   (when position ≤ reorder point; max = reorder point + safety stock if no max)
  daily demand (actual)= units dispatched in the last 28 days ÷ 28
  days of cover        = available ÷ daily demand
  turnover (annual)    = Click-owned COGS (dispatch value) last 365 days ÷ current Click-owned inventory value
  stock accuracy       = counted lines with no variance ÷ counted lines (last 90 days)
  shrinkage            = Click-owned value lost through negative adjustments, write-offs and disposals in the period
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, F, Q, Sum
from django.utils import timezone

from . import stock
from .models import (CountLine, CycleCount, FulfillmentOrder, InventoryException, InventoryItem, InventoryReceipt, InventoryTask, QualityCase,
                     Reservation, StockAdjustment, StockBalance, StockMove, StockPolicy, TransferOrder, Warehouse)
from .setup import raise_exception

ZERO = Decimal("0")
CENT = Decimal("0.01")


def _wh_filter(qs, warehouses, field="warehouse"):
    return qs if warehouses is None else qs.filter(**{f"{field}__in": [w.pk for w in warehouses]})


def inbound(item, warehouse=None) -> Decimal:
    from apps.procurement.models import PurchaseOrderLine

    po = PurchaseOrderLine.objects.filter(order__organization=item.organization, sku__iexact=item.sku,
                                          order__status__in=["approved", "sent", "confirmed", "partially_received"]) \
        .aggregate(t=Sum(F("quantity") - F("received_qty")))["t"] or ZERO
    tr = StockBalance.objects.filter(item=item, state="in_transit")
    if warehouse is not None:
        tr = tr.filter(warehouse=warehouse)
    return max(po, ZERO) + (tr.aggregate(t=Sum("quantity"))["t"] or ZERO)


def daily_demand(item, warehouse=None, days=28) -> Decimal:
    qs = StockMove.objects.filter(item=item, kind="dispatch", occurred_at__gte=timezone.now() - timedelta(days=days)).exclude(reason_code="packaging_used")
    if warehouse is not None:
        qs = qs.filter(from_location__warehouse=warehouse)
    return ((qs.aggregate(t=Sum("quantity"))["t"] or ZERO) / days).quantize(Decimal("0.001"))


def replenishment(org, warehouses=None) -> list[dict]:
    """Suggestions only — a person turns them into a purchase request or transfer (approvals apply)."""
    click = stock.click_owner(org)
    out = []
    pols = StockPolicy.objects.filter(item__organization=org, item__is_active=True).select_related("item", "item__uom", "warehouse", "preferred_supplier")
    for p in pols:
        whs = [p.warehouse] if p.warehouse_id else list(_wh_filter(Warehouse.objects.filter(organization=org, status="active"), warehouses, "pk"))
        for w in whs:
            if warehouses is not None and w not in warehouses:
                continue
            if not p.warehouse_id and StockPolicy.objects.filter(item=p.item, warehouse=w).exists():
                continue  # the warehouse-specific rule wins
            avail = stock.available(p.item, w, click)
            inc = inbound(p.item, w)
            position = avail + inc
            if position > p.reorder_point:
                continue
            target = p.max_qty or (p.reorder_point + p.safety_stock)
            qty = max(target - position, ZERO)
            if qty <= 0:
                continue
            excess = []
            for other in Warehouse.objects.filter(organization=org, status="active").exclude(pk=w.pk):
                op = StockPolicy.objects.filter(item=p.item, warehouse=other).first() or p
                spare = stock.available(p.item, other, click) - (op.max_qty or op.reorder_point + op.safety_stock)
                if spare > 0:
                    excess.append({"warehouse": other.code, "warehouse_id": str(other.pk), "spare": spare})
            dd = daily_demand(p.item, w)
            out.append({"item_id": str(p.item_id), "sku": p.item.sku, "name": p.item.name, "uom": p.item.uom.code, "warehouse": w.code, "warehouse_id": str(w.pk),
                        "available": avail, "inbound": inc, "reorder_point": p.reorder_point, "safety_stock": p.safety_stock, "max": p.max_qty,
                        "suggested_qty": qty, "daily_demand": dd, "days_of_cover": (avail / dd).quantize(Decimal("0.1")) if dd else None,
                        "lead_time_days": p.lead_time_days, "preferred_supplier": str(p.preferred_supplier) if p.preferred_supplier_id else None,
                        "estimated_cost": (qty * p.item.avg_cost).quantize(CENT), "transfer_options": excess,
                        "urgent": bool(dd and avail / dd < p.lead_time_days)})
    return sorted(out, key=lambda r: (not r["urgent"], r["sku"]))


def forecast(item, warehouse=None, horizon=30) -> dict:
    """Simple, explainable estimate: recent daily average with a 28 vs 90 day trend. Labelled as an estimate."""
    d28, d90 = daily_demand(item, warehouse, 28), daily_demand(item, warehouse, 90)
    est = d28 if d28 else d90
    click = stock.click_owner(item.organization)
    avail = stock.available(item, warehouse, click) if warehouse else stock.on_hand(item, owner=click)
    stockout = (timezone.localdate() + timedelta(days=int(avail / est))) if est and avail > 0 else None
    return {"basis": "actual dispatches (last 28 / 90 days)", "is_estimate": True, "daily_28": d28, "daily_90": d90,
            "trend": "rising" if d90 and d28 > d90 * Decimal("1.2") else ("falling" if d90 and d28 < d90 * Decimal("0.8") else "steady"),
            "forecast_units": (est * horizon).quantize(Decimal("0.1")), "horizon_days": horizon, "available": avail, "projected_stockout": stockout,
            "confidence": "low" if StockMove.objects.filter(item=item, kind="dispatch").count() < 10 else "medium"}


def valuation(org, warehouses=None) -> dict:
    """Click-owned value only. Partner / consignment / third-party quantities are listed separately with no value."""
    click = stock.click_owner(org)
    base = _wh_filter(StockBalance.objects.filter(organization=org, quantity__gt=0), warehouses)
    rows = base.filter(owner=click).exclude(state="missing").values("item_id", "item__sku", "item__name", "item__avg_cost", "warehouse__code") \
        .annotate(qty=Sum("quantity"))
    lines, total = [], ZERO
    for r in rows:
        v = (r["qty"] * r["item__avg_cost"]).quantize(CENT)
        total += v
        lines.append({"sku": r["item__sku"], "name": r["item__name"], "warehouse": r["warehouse__code"], "quantity": r["qty"], "unit_cost": r["item__avg_cost"],
                      "value": v})
    others = [{"owner_kind": r["owner__kind"], "owner_name": r["owner__name"], "units": r["units"], "skus": r["skus"]}
              for r in base.exclude(owner=click).values("owner__kind", "owner__name").annotate(units=Sum("quantity"), skus=Count("item", distinct=True))]
    return {"method": "Moving weighted average (Click-owned stock only)", "total": total, "lines": sorted(lines, key=lambda x: -x["value"]),
            "not_click_owned": others, "note": "Physical quantities are Inventory's; accounting value and postings are Finance's."}


def reconciliation(org) -> dict:
    from apps.finance import ledger

    inv = valuation(org)["total"]
    try:
        gl = ledger.key_balance(ledger.default_entity(org), "inventory")
    except Exception:  # no mapping yet
        gl = None
    return {"inventory_value": inv, "ledger_balance": gl, "difference": (inv - gl) if gl is not None else None,
            "explanation": "Stock receipts are valued when the supplier bill is posted in Finance (inventory account); losses, gains and COGS are "
                           "posted by Inventory. Differences usually mean goods received but not yet billed, or bills for goods not yet received.",
            "pending_receipts": InventoryReceipt.objects.filter(organization=org, status="mapping").count()}


def partner_stock(org, q="", limit=100) -> list[dict]:
    """Marketplace stock: partner-managed figures in the catalog. Read-only, partner-owned, never valued as Click's."""
    from apps.catalog.models import Product

    qs = Product.objects.filter(stock_quantity__isnull=False, is_active=True).select_related("store")
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(store__name__icontains=q))
    mapped = set(InventoryItem.objects.filter(organization=org, catalog_product__isnull=False).values_list("catalog_product_id", flat=True))
    return [{"product": p.name, "store": p.store.name, "city": p.store.city, "units": p.stock_quantity, "available": p.is_available,
             "owner": "Partner-owned", "held_by_click": p.pk in mapped} for p in qs.order_by("store__name", "name")[:limit]]


def analytics(org, warehouses=None, days=90) -> dict:
    now = timezone.now()
    since = now - timedelta(days=days)
    click = stock.click_owner(org)
    pol = stock.policy(org)
    bal = _wh_filter(StockBalance.objects.filter(organization=org, quantity__gt=0), warehouses)
    moves = StockMove.objects.filter(organization=org, occurred_at__gte=since)
    if warehouses is not None:
        moves = moves.filter(Q(from_location__warehouse__in=warehouses) | Q(to_location__warehouse__in=warehouses))
    val = valuation(org, warehouses)["total"]
    cogs365 = StockMove.objects.filter(organization=org, kind="dispatch", owner=click, occurred_at__gte=now - timedelta(days=365)) \
        .exclude(reason_code="packaging_used").aggregate(t=Sum("value"))["t"] or ZERO
    loss = moves.filter(owner=click).filter(Q(kind="disposal") | Q(kind__in=["adjustment", "count"], to_location__isnull=True)).aggregate(t=Sum("value"))["t"] or ZERO
    counted = CountLine.objects.filter(count__organization=org, count__status="completed", count__completed_at__gte=since, counted_qty__isnull=False)
    if warehouses is not None:
        counted = counted.filter(count__warehouse__in=warehouses)
    n_counted = counted.count()
    exact = sum(1 for ln in counted if ln.final_qty == ln.system_qty)
    aging = defaultdict(lambda: ZERO)
    edges = sorted(pol.aging_buckets or [30, 60, 90, 180, 365])
    for b in bal.filter(owner=click).exclude(state="missing").values("first_received_at", "quantity", "item__avg_cost"):
        age = (now - b["first_received_at"]).days if b["first_received_at"] else 0
        label = next((f"≤{e}" for e in edges if age <= e), f">{edges[-1]}")
        aging[label] += (b["quantity"] * b["item__avg_cost"]).quantize(CENT)
    last_out = dict(StockMove.objects.filter(organization=org, kind__in=["dispatch", "transfer_out", "pick"]).values("item_id")
                    .annotate(last=models_max()).values_list("item_id", "last"))
    slow, dead = [], []
    for it in InventoryItem.objects.filter(organization=org, is_active=True, balances__quantity__gt=0, balances__owner=click).distinct():
        last = last_out.get(it.pk)
        idle = (now - last).days if last else None
        if idle is None and it.created_at < now - timedelta(days=pol.slow_moving_days):
            idle = (now - it.created_at).days
        if idle is not None:
            qty = stock.on_hand(it, owner=click, states=("available",))
            row = {"sku": it.sku, "name": it.name, "idle_days": idle, "quantity": qty, "value": (qty * it.avg_cost).quantize(CENT)}
            if idle >= pol.dead_stock_days:
                dead.append(row)
            elif idle >= pol.slow_moving_days:
                slow.append(row)
    stockouts, overstock = [], []
    for p in StockPolicy.objects.filter(item__organization=org, warehouse__isnull=False).select_related("item", "warehouse"):
        if warehouses is not None and p.warehouse not in warehouses:
            continue
        a = stock.available(p.item, p.warehouse, click)
        if a <= 0:
            stockouts.append({"sku": p.item.sku, "warehouse": p.warehouse.code})
        elif p.max_qty and a > p.max_qty:
            overstock.append({"sku": p.item.sku, "warehouse": p.warehouse.code, "excess": a - p.max_qty})
    util = []
    for w in _wh_filter(Warehouse.objects.filter(organization=org, status="active"), warehouses, "pk"):
        units = w.balances.filter(quantity__gt=0).exclude(location__kind="transit").aggregate(t=Sum("quantity"))["t"] or ZERO
        util.append({"warehouse": w.code, "name": w.name, "units": units, "capacity": w.capacity_units,
                     "utilization_pct": round(float(units / w.capacity_units * 100), 1) if w.capacity_units else None})
    fo = FulfillmentOrder.objects.filter(organization=org, dispatched_at__gte=since)
    if warehouses is not None:
        fo = fo.filter(warehouse__in=warehouses)
    hours = [(f.dispatched_at - f.created_at).total_seconds() / 3600 for f in fo.only("dispatched_at", "created_at")[:2000]]
    return {
        "period_days": days, "click_inventory_value": val, "turnover": round(float(cogs365 / val), 2) if val else None,
        "stock_accuracy_pct": round(exact / n_counted * 100, 1) if n_counted else None, "counted_lines": n_counted, "shrinkage_value": loss,
        "aging": [{"bucket": k, "value": v} for k, v in sorted(aging.items(), key=lambda kv: (kv[0][0] == ">", int(kv[0].strip("≤>"))))],
        "slow_moving": sorted(slow, key=lambda r: -r["value"])[:50], "dead_stock": sorted(dead, key=lambda r: -r["value"])[:50],
        "stockouts": stockouts[:100], "overstock": overstock[:100], "utilization": util,
        "movement_counts": list(moves.values("kind").annotate(n=Count("id"), units=Sum("quantity")).order_by("-n")),
        "avg_fulfillment_hours": round(sum(hours) / len(hours), 1) if hours else None, "abc": abc_classes(org, apply=False)[:200],
        "definitions": __doc__.split("Formulas (shown in the UI):")[1].strip(),
    }


def models_max():
    from django.db.models import Max

    return Max("occurred_at")


def abc_classes(org, apply=True) -> list[dict]:
    """A = top 80% of 90-day consumption value, B = next 15%, C = rest (items with no consumption are C)."""
    rows = list(StockMove.objects.filter(organization=org, kind="dispatch", occurred_at__gte=timezone.now() - timedelta(days=90))
                .exclude(reason_code="packaging_used").values("item_id", "item__sku").annotate(v=Sum("value")).order_by("-v"))
    total = sum((r["v"] for r in rows), ZERO)
    run, out = ZERO, []
    for r in rows:
        run += r["v"]
        share = run / total if total else 1
        cls = "A" if share <= Decimal("0.8") or not out else ("B" if share <= Decimal("0.95") else "C")
        out.append({"item_id": r["item_id"], "sku": r["item__sku"], "value": r["v"], "class": cls})
    if apply:
        InventoryItem.objects.filter(organization=org).update(abc_class="C")
        for cls in "AB":
            InventoryItem.objects.filter(pk__in=[r["item_id"] for r in out if r["class"] == cls]).update(abc_class=cls)
    return out


def detect(org) -> int:
    """Exception detectors (flags for review, never silent fixes)."""
    n = 0
    today = timezone.localdate()
    for b in StockBalance.objects.filter(organization=org, state="available", quantity__gt=0, expiry_date__lt=today).select_related("item", "warehouse"):
        n += bool(raise_exception(org, "expired_available", f"{b.item.sku} batch {b.batch_no or '—'} expired {b.expiry_date} but is available at {b.warehouse.code}.",
                                  severity="critical", warehouse=b.warehouse, item=b.item, dedupe=f"exp-avail-{b.pk}"))
    for t in TransferOrder.objects.filter(organization=org, status="in_transit", shipped_at__lt=timezone.now() - timedelta(days=7)):
        n += bool(raise_exception(org, "transfer_delayed", f"{t.number} has been in transit since {t.shipped_at:%d %b}.", severity="high",
                                  warehouse=t.to_warehouse, source=("inventory.transfer", t.pk), dedupe=f"to-late-{t.pk}"))
    for rc in InventoryReceipt.objects.filter(organization=org, status="mapping", created_at__lt=timezone.now() - timedelta(days=1)):
        n += bool(raise_exception(org, "receipt_stuck", f"{rc.number} ({rc.source_label}) is waiting for SKU / batch details for over a day.",
                                  warehouse=rc.warehouse, source=("inventory.receipt", rc.pk), dedupe=f"rcv-stuck-{rc.pk}"))
    week = timezone.now() - timedelta(days=7)
    for row in StockAdjustment.objects.filter(organization=org, status="posted", delta__lt=0, created_at__gte=week).values("requested_by_id") \
            .annotate(c=Count("id"), v=Sum("value")).filter(c__gte=3):
        n += bool(raise_exception(org, "unusual_adjustments", f"{row['c']} negative adjustments (₹{row['v']:,.0f}) by the same person in 7 days. Review the "
                                  f"evidence — a pattern, not a finding.", severity="medium", dedupe=f"adj-pattern-{row['requested_by_id']}-{today:%G%V}"))
    Reservation.objects.filter(organization=org, status="active", expires_at__lt=timezone.now()).update(status="expired")
    for r in replenishment(org):
        if r["urgent"]:
            n += bool(raise_exception(org, "stockout_risk", f"{r['sku']} at {r['warehouse']}: {r['days_of_cover']} days of cover vs {r['lead_time_days']}-day lead time.",
                                      severity="high", dedupe=f"stockout-{r['item_id']}-{r['warehouse_id']}"))
    return n


def home(ctx, warehouses=None) -> dict:
    org = ctx.organization
    click = stock.click_owner(org)
    bal = _wh_filter(StockBalance.objects.filter(organization=org, quantity__gt=0), warehouses)
    by_state = {r["state"]: r["u"] for r in bal.values("state").annotate(u=Sum("quantity"))}
    tasks = _wh_filter(InventoryTask.objects.filter(organization=org, status="open"), warehouses)
    fos = _wh_filter(FulfillmentOrder.objects.filter(organization=org), warehouses)
    today = timezone.localdate()
    reserved = _wh_filter(Reservation.objects.filter(organization=org, status="active"), warehouses).aggregate(t=Sum(F("quantity") - F("consumed_qty")))["t"] or ZERO
    exp_soon = bal.filter(state="available", expiry_date__gte=today, expiry_date__lte=today + timedelta(days=30)).count()
    items = InventoryItem.objects.filter(organization=org)
    out = {
        "inventory": [
            {"key": "skus", "label": "Total SKUs", "value": items.count(), "path": "/inventory/items"},
            {"key": "active_skus", "label": "Active SKUs (in stock)", "value": bal.values("item").distinct().count(), "path": "/inventory/stock"},
            {"key": "units", "label": "Units on hand", "value": sum(by_state.values(), ZERO), "path": "/inventory/stock"},
            {"key": "available", "label": "Available", "value": by_state.get("available", ZERO) - reserved, "path": "/inventory/stock"},
            {"key": "reserved", "label": "Reserved", "value": reserved, "path": "/inventory/fulfillment"},
            {"key": "in_transit", "label": "In transit", "value": by_state.get("in_transit", ZERO), "path": "/inventory/transfers"},
            {"key": "quarantine", "label": "Quarantine / inspection", "value": by_state.get("quarantine", ZERO) + by_state.get("inspection", ZERO) + by_state.get("returned", ZERO),
             "path": "/inventory/quality"},
            {"key": "damaged", "label": "Damaged", "value": by_state.get("damaged", ZERO), "path": "/inventory/quality"},
            {"key": "expired", "label": "Expired", "value": by_state.get("expired", ZERO), "path": "/inventory/quality"},
            {"key": "expiring", "label": "Batches expiring ≤30 days", "value": exp_soon, "path": "/inventory/expiry"},
        ],
        "warehouse": [
            {"key": "warehouses", "label": "Active warehouses", "value": _wh_filter(Warehouse.objects.filter(organization=org, status="active"), warehouses, "pk").count(),
             "path": "/inventory/warehouses"},
            {"key": "putaway", "label": "Put-away pending", "value": tasks.filter(kind="putaway").count(), "path": "/inventory/receiving"},
            {"key": "receipts", "label": "Receipts needing details", "value": _wh_filter(InventoryReceipt.objects.filter(organization=org, status="mapping"),
                                                                                        warehouses).count(), "path": "/inventory/receiving"},
            {"key": "picking", "label": "Picking pending", "value": tasks.filter(kind="pick").count(), "path": "/inventory/fulfillment"},
            {"key": "packing", "label": "Packing pending", "value": fos.filter(status="picked").count(), "path": "/inventory/fulfillment"},
            {"key": "dispatch", "label": "Dispatch pending", "value": fos.filter(status="packed").count(), "path": "/inventory/fulfillment"},
            {"key": "backorders", "label": "Backordered", "value": fos.filter(status="backordered").count(), "path": "/inventory/fulfillment"},
            {"key": "transfers", "label": "Transfers in progress", "value": TransferOrder.objects.filter(organization=org, status__in=["approved", "in_transit",
                                                                                                                                      "partially_received"]).count(),
             "path": "/inventory/transfers"},
            {"key": "counts", "label": "Counts open", "value": _wh_filter(CycleCount.objects.filter(organization=org, status__in=["counting", "review"]), warehouses).count(),
             "path": "/inventory/counts"},
            {"key": "quality", "label": "Quality cases open", "value": _wh_filter(QualityCase.objects.filter(organization=org, status__in=["open", "pending_approval"]),
                                                                                  warehouses).count(), "path": "/inventory/quality"},
        ],
        "exceptions": list(InventoryException.objects.filter(organization=org, status="open").values("kind").annotate(n=Count("id")).order_by("-n")[:8]),
        "my_work": {
            "tasks": tasks.filter(Q(assigned_to=ctx.user) | Q(assigned_to__isnull=True)).count(),
            "counts": CycleCount.objects.filter(organization=org, status__in=["counting", "review"], assigned_to=ctx.user).count(),
            "adjustments_waiting": StockAdjustment.objects.filter(organization=org, status="pending_approval", requested_by=ctx.user).count(),
        },
        "ownership": [{"kind": r["owner__kind"], "units": r["u"]} for r in bal.values("owner__kind").annotate(u=Sum("quantity"))],
    }
    if ctx.has("inventory.valuation.view"):
        out["click_value"] = valuation(org, warehouses)["total"]
    return out

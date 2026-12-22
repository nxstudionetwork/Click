"""Planning, risk, exceptions, KPIs and the control tower. Actuals and estimates are always labelled separately;
scenarios are simulations; nothing here buys, moves or changes stock (people act through Procurement / Inventory).

KPI formulas (shown in the UI):
  on-time delivery     = delivered shipments with delivered_at ≤ promised_at ÷ delivered shipments with a promise
  OTIF                 = on time AND no damage / loss / shortage exception on the shipment ÷ delivered shipments
  first-attempt success= outbound deliveries done on attempt 1 ÷ outbound deliveries
  failed delivery rate = failed attempts ÷ all attempts
  supplier on-time     = goods receipts on or before the PO's expected date ÷ goods receipts (Procurement data)
  supplier fill rate   = quantity received ÷ quantity ordered on closed / received POs
  average delivery time= mean(delivered_at − picked_up_at), hours
  ETA variance         = mean(|delivered_at − last ETA|), minutes, where an ETA existed
  SLA breach rate      = delivered after promise, or still open past promise ÷ shipments with a promise
  cost per shipment    = recorded logistics cost (actual + invoice; Click-borne) ÷ shipments created in the period
  return rate          = return shipments ÷ outbound shipments
  perfect order        = OTIF and delivered on the first attempt
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from .models import Carrier, DeliveryAttempt, LogisticsCost, LogisticsException, PlanRun, Scenario, SensorReading, Shipment, SupplyRisk, Vehicle
from .network import num, policy
from .shipments import sc_exception

ZERO = Decimal("0")
OPEN = ["planned", "ready", "pickup_assigned", "picked_up", "in_transit", "at_hub", "out_for_delivery", "failed", "exception", "damaged"]


def _scope(qs, units):
    return qs if units is None else qs.filter(Q(org_unit__in=units) | Q(org_unit__isnull=True, source__org_unit__in=units))


# ---------------------------------------------------------------------------------------------------------------------
# Supply planning (uses Inventory quantities and Procurement inbound; recommends, never acts)
# ---------------------------------------------------------------------------------------------------------------------
def supply_plan(org, horizon=30, user=None, save=False) -> dict:
    from apps.inventory import insight, stock
    from apps.inventory.models import ItemSupplier, StockPolicy, Warehouse

    click = stock.click_owner(org)
    lines = []
    for p in StockPolicy.objects.filter(item__organization=org, item__is_active=True, warehouse__isnull=False).select_related("item", "warehouse", "preferred_supplier"):
        w = p.warehouse
        actual = insight.daily_demand(p.item, w, 28)
        est = (actual * horizon).quantize(Decimal("0.1"))
        avail = stock.available(p.item, w, click)
        reserved = stock.reserved(p.item, w, click)
        inbound = insight.inbound(p.item, w)
        gap = est + p.safety_stock - (avail + inbound)
        source, detail = None, ""
        if gap > 0:
            spare = []
            for other in Warehouse.objects.filter(organization=org, status="active").exclude(pk=w.pk):
                op = StockPolicy.objects.filter(item=p.item, warehouse=other).first()
                extra = stock.available(p.item, other, click) - ((op.reorder_point + op.safety_stock) if op else ZERO)
                if extra > 0:
                    spare.append((other.code, extra))
            if spare:
                source, detail = "transfer", f"{spare[0][0]} has {spare[0][1]:g} spare"
            else:
                if p.preferred_supplier_id:
                    sup_name = str(p.preferred_supplier)
                else:
                    link = ItemSupplier.objects.filter(item=p.item).order_by("-is_preferred").select_related("supplier").first()
                    sup_name = str(link.supplier) if link else "no supplier on record"
                source, detail = "purchase", f"{sup_name} · lead time {p.lead_time_days} d"
        lines.append({"sku": p.item.sku, "name": p.item.name, "warehouse": w.code, "actual_daily": actual, "forecast_units": est, "available": avail,
                      "reserved": reserved, "inbound": inbound, "safety_stock": p.safety_stock, "gap": max(gap, ZERO), "recommended_qty": max(gap, ZERO),
                      "source": source, "source_detail": detail, "lead_time_days": p.lead_time_days})
    method = (f"Forecast = actual average daily dispatch (last 28 days) × {horizon} days — an estimate. Gap = forecast + safety stock − "
              "(available + inbound). Recommendations only: act through Inventory replenishment / Procurement.")
    out = {"horizon_days": horizon, "method": method, "is_estimate": True, "lines": sorted(lines, key=lambda r: -r["gap"])}
    if save:
        run = PlanRun.objects.create(organization=org, number=num(org, "plan"), horizon_days=horizon, method=method, created_by=user,
                                     lines=[{k: str(v) if isinstance(v, Decimal) else v for k, v in r.items()} for r in lines])
        out["number"] = run.number
    return out


def run_scenario(org, kind: str, inputs: dict, user=None) -> Scenario:
    """What-if simulations on current data. Every result is labelled a simulation."""
    from apps.inventory.models import ItemSupplier, StockPolicy, Warehouse

    res: dict = {"label": "Simulation — not a forecast commitment", "generated_at": timezone.now().isoformat()}
    if kind == "demand_change":
        pct = Decimal(str(inputs.get("percent") or 0))
        base = supply_plan(org, int(inputs.get("horizon") or 30))
        short = []
        for ln in base["lines"]:
            f = ln["forecast_units"] * (1 + pct / 100)
            gap = f + ln["safety_stock"] - (ln["available"] + ln["inbound"])
            if gap > 0:
                short.append({"sku": ln["sku"], "warehouse": ln["warehouse"], "shortage": str(gap.quantize(Decimal("0.1"))), "source": ln["source"]})
        res.update({"summary": f"Demand {pct:+}% → {len(short)} SKU / location combinations short.", "shortages": short,
                    "actions": ["Raise purchase requests early for long lead-time items", "Rebalance spare stock between warehouses"]})
    elif kind == "supplier_unavailable":
        from apps.procurement.models import PurchaseOrder, Supplier

        sup = Supplier.objects.filter(organization=org, pk=inputs.get("supplier_id")).first()
        if sup is None:
            raise ValueError("supplier")
        pos = PurchaseOrder.objects.filter(organization=org, supplier=sup, status__in=["approved", "sent", "confirmed", "partially_received"])
        items = StockPolicy.objects.filter(item__organization=org, preferred_supplier=sup).select_related("item")
        alts = {}
        for p in items:
            alts[p.item.sku] = [str(x.supplier) for x in ItemSupplier.objects.filter(item=p.item).exclude(supplier=sup).select_related("supplier")]
        res.update({"summary": f"{sup} unavailable: {pos.count()} open POs (₹{(pos.aggregate(t=Sum('total'))['t'] or 0):,.0f}) at risk; "
                               f"{items.count()} SKUs depend on it as preferred supplier.",
                    "open_pos": [p.number for p in pos[:50]], "alternatives": alts,
                    "single_source": [k for k, v in alts.items() if not v],
                    "actions": ["Qualify a second supplier for single-source SKUs", "Check safety stock covers the requalification lead time"]})
    elif kind == "warehouse_capacity":
        w = Warehouse.objects.filter(organization=org, pk=inputs.get("warehouse_id")).first()
        if w is None:
            raise ValueError("warehouse")
        pct = Decimal(str(inputs.get("percent") or 90))
        units = w.balances.filter(quantity__gt=0).exclude(location__kind="transit").aggregate(t=Sum("quantity"))["t"] or ZERO
        cap = w.capacity_units or ZERO
        limit = cap * pct / 100
        res.update({"summary": (f"{w.code} holds {units:g} of {cap:g} units. At {pct}% it can take {max(limit - units, ZERO):g} more."
                                if cap else f"{w.code} has no capacity configured — set it to simulate."),
                    "headroom_units": str(max(limit - units, ZERO)) if cap else None,
                    "alternatives": [{"warehouse": o.code, "free": str(((o.capacity_units or 0) - (o.balances.filter(quantity__gt=0).aggregate(t=Sum("quantity"))["t"] or 0)))}
                                     for o in Warehouse.objects.filter(organization=org, status="active").exclude(pk=w.pk) if o.capacity_units],
                    "actions": ["Move slow-moving stock out", "Divert inbound to warehouses with headroom"]})
    elif kind == "cost_change":
        pct = Decimal(str(inputs.get("percent") or 0))
        base = LogisticsCost.objects.filter(organization=org, bearer="click", created_at__gte=timezone.now() - timedelta(days=30)).aggregate(t=Sum("amount"))["t"] or ZERO
        res.update({"summary": f"Last 30 days logistics cost ₹{base:,.0f}; with {pct:+}% it would be ₹{base * (1 + pct / 100):,.0f} (impact ₹{base * pct / 100:,.0f}).",
                    "base": str(base), "impact": str((base * pct / 100).quantize(Decimal('0.01')))})
    elif kind == "carrier_failure":
        c = Carrier.objects.filter(organization=org, pk=inputs.get("carrier_id")).first()
        if c is None:
            raise ValueError("carrier")
        active = Shipment.objects.filter(organization=org, carrier=c, status__in=OPEN)
        alts = [x.name for x in Carrier.objects.filter(organization=org, status="active").exclude(pk=c.pk)
                if not c.service_areas or set(x.service_areas or []) & set(c.service_areas or []) or not x.service_areas]
        res.update({"summary": f"{c.name} fails: {active.count()} open shipments affected; {len(alts)} alternative carrier(s) serve overlapping areas.",
                    "affected": [s.number for s in active[:100]], "alternatives": alts,
                    "actions": ["Reassign pending pickups", "Notify customers of revised ETAs (marked as estimates)"]})
    else:
        raise ValueError("kind")
    return Scenario.objects.create(organization=org, number=num(org, "scenario"), kind=kind, inputs=inputs, result=res, created_by=user)


# ---------------------------------------------------------------------------------------------------------------------
# Risk & detectors
# ---------------------------------------------------------------------------------------------------------------------
def _risk(org, category, title, description, *, probability, impact, **links):
    if SupplyRisk.objects.filter(organization=org, title=title, status__in=["open", "mitigating"]).exists():
        return 0
    SupplyRisk.objects.create(organization=org, number=num(org, "risk"), category=category, title=title[:200], description=description, probability=probability,
                              impact=impact, detected=True, **links)
    return 1


def detect_risks(org) -> int:
    from apps.inventory.models import ItemSupplier, StockPolicy, Warehouse

    n = 0
    since = timezone.now() - timedelta(days=30)
    ships = Shipment.objects.filter(organization=org, created_at__gte=since, carrier__isnull=False)
    total = ships.count()
    for row in ships.values("carrier_id", "carrier__name").annotate(c=Count("id")):
        if total >= 10 and row["c"] / total >= 0.6:
            n += _risk(org, "carrier_dependency", f"Carrier dependency: {row['carrier__name']}",
                       f"{row['c']} of {total} shipments in 30 days ({row['c'] * 100 // total}%) use one carrier.", probability=3, impact=4,
                       carrier_id=row["carrier_id"])
    for p in StockPolicy.objects.filter(item__organization=org).select_related("item").distinct():
        if ItemSupplier.objects.filter(item=p.item).count() == 1:
            n += _risk(org, "single_source", f"Single-source item: {p.item.sku}", "Only one supplier on record for a stocked item.", probability=2, impact=3)
    for w in Warehouse.objects.filter(organization=org, status="active", capacity_units__isnull=False):
        units = w.balances.filter(quantity__gt=0).exclude(location__kind="transit").aggregate(t=Sum("quantity"))["t"] or ZERO
        if w.capacity_units and units / w.capacity_units >= Decimal("0.85"):
            n += _risk(org, "warehouse_capacity", f"Warehouse near capacity: {w.code}", f"{units:g} of {w.capacity_units:g} units used.", probability=4, impact=3)
    soon = timezone.localdate() + timedelta(days=30)
    for c in Carrier.objects.filter(organization=org, status="active", insurance_expiry__isnull=False, insurance_expiry__lte=soon):
        n += _risk(org, "compliance", f"Carrier insurance expiring: {c.name}", f"Insurance expires {c.insurance_expiry}.", probability=4, impact=2, carrier=c)
    return n


def detect(org) -> int:
    """Exceptions for review. Responsible party is left for a person to set — never blamed automatically."""
    now = timezone.now()
    pol = policy(org)
    n = 0
    for sh in Shipment.objects.filter(organization=org, status__in=OPEN, promised_at__lt=now).exclude(status="planned", direction="inbound").select_related("org_unit")[:500]:
        n += bool(sc_exception(org, "sla_breach", f"{sh.number} ({sh.reference_label or sh.get_direction_display()}) is past its promised time "
                               f"{timezone.localtime(sh.promised_at):%d %b %H:%M} and is {sh.get_status_display().lower()}.", shipment=sh, severity="high",
                               source=("supply_chain.shipment", sh.pk), dedupe=f"sla-{sh.pk}", due_hours=8))
    for sh in Shipment.objects.filter(organization=org, direction="inbound", status__in=["planned", "ready", "pickup_assigned"],
                                      promised_at__lt=now - timedelta(days=pol.inbound_grace_days)):
        n += bool(sc_exception(org, "supplier_late", f"{sh.reference_label}: goods from {sh.goods_owner_name} not yet dispatched / received "
                               f"({(now - sh.promised_at).days} days past expected).", shipment=sh, source=("supply_chain.shipment", sh.pk),
                               dedupe=f"inb-late-{sh.pk}", due_hours=24))
    silent = now - timedelta(hours=pol.tracking_silence_hours)
    for sh in Shipment.objects.filter(organization=org, status__in=["picked_up", "in_transit", "at_hub"], last_event_at__lt=silent):
        n += bool(sc_exception(org, "missing_tracking", f"{sh.number}: no tracking update for {int((now - sh.last_event_at).total_seconds() // 3600)} hours.",
                               shipment=sh, source=("supply_chain.shipment", sh.pk), dedupe=f"silent-{sh.pk}-{now:%Y%m%d}", due_hours=6))
    for r in SensorReading.objects.filter(kind="temperature", at__gte=now - timedelta(days=1), shipment__organization=org).select_related("shipment"):
        sh = r.shipment
        if r.value is not None and ((sh.temperature_min is not None and r.value < sh.temperature_min) or (sh.temperature_max is not None and r.value > sh.temperature_max)):
            n += bool(sc_exception(org, "temperature", f"{sh.number}: {r.value}°C from {r.device} outside {sh.temperature_min}–{sh.temperature_max}°C.", shipment=sh,
                                   severity="critical", source=("supply_chain.reading", r.pk), dedupe=f"temp-{sh.pk}-{r.at:%Y%m%d%H}", due_hours=2))
    for v in Vehicle.objects.filter(organization=org, status__in=["available", "in_use"], insurance_expiry__lt=timezone.localdate()):
        n += bool(sc_exception(org, "vehicle_compliance", f"Vehicle {v.registration}: insurance expired {v.insurance_expiry}.", severity="high",
                               dedupe=f"veh-ins-{v.pk}"))
    try:  # stockout risk is Inventory's calculation; surfaced here for the control tower
        from apps.inventory.insight import replenishment

        for r in replenishment(org):
            if r["urgent"]:
                n += bool(sc_exception(org, "stockout_risk", f"{r['sku']} at {r['warehouse']}: {r['days_of_cover']} days of cover vs {r['lead_time_days']}-day lead time "
                                       "(estimate).", source=("inventory.item", r["item_id"]), dedupe=f"so-{r['item_id']}-{r['warehouse_id']}", due_hours=24))
    except Exception:  # noqa: BLE001 — Inventory not set up yet
        pass
    return n


# ---------------------------------------------------------------------------------------------------------------------
# KPIs, control tower, home
# ---------------------------------------------------------------------------------------------------------------------
def kpis(org, units=None, days=30) -> dict:
    since = timezone.now() - timedelta(days=days)
    base = _scope(Shipment.objects.filter(organization=org, created_at__gte=since), units)
    delivered = base.filter(status="delivered", promised_at__isnull=False)
    on_time = delivered.filter(delivered_at__lte=models_f("promised_at"))
    bad = set(LogisticsException.objects.filter(organization=org, kind__in=["damaged_shipment", "lost_shipment", "shortage"]).values_list("shipment_id", flat=True))
    otif = [s for s in on_time.only("pk") if s.pk not in bad]
    outbound_done = base.filter(direction="outbound", status="delivered")
    first = outbound_done.annotate(a=Count("delivery_attempts")).filter(a__lte=1)
    attempts = DeliveryAttempt.objects.filter(shipment__in=base)
    times = [(s.delivered_at - s.picked_up_at).total_seconds() / 3600 for s in base.filter(status="delivered", picked_up_at__isnull=False)[:5000]]
    eta_var = [abs((s.delivered_at - s.eta).total_seconds()) / 60 for s in base.filter(status="delivered", eta__isnull=False)[:5000]]
    promised = base.filter(promised_at__isnull=False)
    breached = promised.filter(Q(status="delivered", delivered_at__gt=models_f("promised_at")) | Q(status__in=OPEN, promised_at__lt=timezone.now()))
    cost = LogisticsCost.objects.filter(shipment__in=base, bearer="click", basis__in=["actual", "invoice"]).aggregate(t=Sum("amount"))["t"] or ZERO
    from apps.procurement.models import GoodsReceipt, PurchaseOrderLine

    grns = GoodsReceipt.objects.filter(organization=org, received_on__gte=since.date()).select_related("order")
    g_total = grns.count()
    g_on = sum(1 for g in grns if g.order.expected_delivery and g.received_on <= g.order.expected_delivery)
    pol = PurchaseOrderLine.objects.filter(order__organization=org, order__status__in=["received", "closed"], order__updated_at__gte=since)
    ordered = pol.aggregate(t=Sum("quantity"))["t"] or ZERO
    received = pol.aggregate(t=Sum("received_qty"))["t"] or ZERO
    pct = lambda a, b: round(a / b * 100, 1) if b else None  # noqa: E731
    n_del, n_out = delivered.count(), base.filter(direction="outbound").count()
    return {
        "period_days": days, "shipments": base.count(),
        "on_time_pct": pct(on_time.count(), n_del), "otif_pct": pct(len(otif), base.filter(status="delivered").count()),
        "first_attempt_pct": pct(first.count(), outbound_done.count()), "failed_delivery_pct": pct(attempts.filter(outcome="failed").count(), attempts.count()),
        "supplier_on_time_pct": pct(g_on, g_total), "supplier_fill_pct": pct(float(received), float(ordered)) if ordered else None,
        "avg_delivery_hours": round(sum(times) / len(times), 1) if times else None, "eta_variance_min": round(sum(eta_var) / len(eta_var)) if eta_var else None,
        "sla_breach_pct": pct(breached.count(), promised.count()), "cost_per_shipment": (cost / base.count()).quantize(Decimal("0.01")) if base.count() else None,
        "logistics_cost": cost, "return_rate_pct": pct(base.filter(direction="return").count(), n_out),
        "perfect_order_pct": pct(sum(1 for s in first if s.pk in {x.pk for x in otif}), outbound_done.count()),
        "definitions": __doc__.split("KPI formulas (shown in the UI):")[1].strip(),
    }


def models_f(name):
    from django.db.models import F

    return F(name)


def control_tower(org, units=None) -> dict:
    now = timezone.now()
    open_ = _scope(Shipment.objects.filter(organization=org, status__in=OPEN), units).select_related("carrier", "source", "destination", "org_unit")
    late = open_.filter(promised_at__lt=now)
    at_risk = open_.filter(promised_at__gte=now, promised_at__lte=now + timedelta(hours=4)).exclude(status="out_for_delivery") | \
        open_.filter(eta__gt=models_f("promised_at"), promised_at__gte=now)
    by_status = Counter(open_.values_list("status", flat=True))
    by_region = Counter((name or "Unassigned") for name in open_.values_list("org_unit__name", flat=True)[:5000])
    row = lambda s: {"id": str(s.pk), "number": s.number, "direction": s.direction, "status": s.status, "status_label": s.get_status_display(),  # noqa: E731
                     "from": s.source.code, "to": s.destination.code if s.destination_id else s.destination_text[:40], "carrier": s.carrier.name if s.carrier_id else None,
                     "promised": s.promised_at, "eta": s.eta, "eta_is_estimate": s.eta_is_estimate, "reference": s.reference_label}
    exc = LogisticsException.objects.filter(organization=org, status__in=["open", "in_progress"])
    if units is not None:
        exc = exc.filter(Q(org_unit__in=units) | Q(org_unit__isnull=True))
    return {"now": now, "open": open_.count(), "by_status": dict(by_status), "by_region": dict(by_region), "late": [row(s) for s in late[:50]],
            "at_risk": [row(s) for s in at_risk.distinct()[:50]], "exceptions": list(exc.values("kind", "severity").annotate(n=Count("id")).order_by("-n")[:12]),
            "note": "Positions come from recorded tracking events and scans only — no live GPS or traffic feed is connected."}


def home(ctx, units=None) -> dict:
    org = ctx.organization
    today = timezone.localdate()
    base = _scope(Shipment.objects.filter(organization=org), units)
    open_ = base.filter(status__in=OPEN)
    pulse = [
        ("inbound", "Inbound shipments", open_.filter(direction="inbound").count(), "/supply-chain/inbound"),
        ("outbound", "Outbound shipments", open_.filter(direction="outbound").count(), "/supply-chain/shipments?direction=outbound"),
        ("transit", "In transit", open_.filter(status__in=["picked_up", "in_transit", "at_hub"]).count(), "/supply-chain/shipments?status=in_transit"),
        ("ofd", "Out for delivery", open_.filter(status="out_for_delivery").count(), "/supply-chain/delivery"),
        ("today", "Due today", open_.filter(promised_at__date=today).count(), "/supply-chain/control-tower"),
        ("delivered", "Delivered today", base.filter(status="delivered", delivered_at__date=today).count(), "/supply-chain/shipments?status=delivered"),
        ("late", "Delayed (past promise)", open_.filter(promised_at__lt=timezone.now()).count(), "/supply-chain/control-tower"),
        ("failed", "Failed deliveries", open_.filter(status="failed").count(), "/supply-chain/delivery"),
        ("returns", "Returns in transit", open_.filter(direction="return").count(), "/supply-chain/returns"),
        ("pickup", "Pickup pending", open_.filter(status__in=["ready", "pickup_assigned"]).count(), "/supply-chain/shipments?status=pickup_assigned"),
        ("supplier_late", "Supplier delays", LogisticsException.objects.filter(organization=org, kind="supplier_late", status__in=["open", "in_progress"]).count(),
         "/supply-chain/exceptions?kind=supplier_late"),
        ("critical", "Critical exceptions", LogisticsException.objects.filter(organization=org, severity="critical", status__in=["open", "in_progress"]).count(),
         "/supply-chain/exceptions"),
    ]
    risks = SupplyRisk.objects.filter(organization=org, status__in=["open", "mitigating"])
    return {"pulse": [{"key": k, "label": lbl, "value": v, "path": p} for k, lbl, v, p in pulse],
            "kpis": kpis(org, units, 30) if ctx.has("supply_chain.analytics.view") else None,
            "risks": [{"number": r.number, "title": r.title, "severity": r.severity, "score": r.score} for r in sorted(risks, key=lambda r: -r.score)[:6]]
            if ctx.has("supply_chain.risk.view") else [],
            "my_work": {"exceptions": LogisticsException.objects.filter(organization=org, owner=ctx.user, status__in=["open", "in_progress"]).count()}}

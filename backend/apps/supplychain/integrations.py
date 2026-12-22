"""Supply Chain plugs into global search, Business AI, alerts and the central document store (scoped by the
shipment's origin branch / region; customer addresses never appear in search or AI answers)."""

from decimal import Decimal

from django.db.models import Count, Q
from django.utils import timezone

from apps.documents import access as doc_access
from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import planning
from .models import Carrier, DeliveryAttempt, LogisticsException, Route, Shipment, SupplyRisk


def _units(ctx, code):
    s = ctx.scope(code)
    if s.is_empty:
        return []
    if s.org_wide:
        return None
    from apps.organization.models import OrgUnit

    q = Q(pk__in=[])
    for p in s.unit_paths:
        q |= Q(path__startswith=p)
    return list(OrgUnit.objects.filter(organization=ctx.organization).filter(q).values_list("pk", flat=True))


def _sc(qs, units):
    return qs if units is None else qs.filter(org_unit_id__in=units)


def _s_shipments(ctx, q, n):
    u = _units(ctx, "supply_chain.shipment.view")
    if u == []:
        return []
    qs = _sc(Shipment.objects.filter(organization=ctx.organization).filter(Q(number__iexact=q) | Q(tracking_number__iexact=q) | Q(reference_label__iexact=q)
                                                                         | Q(order__number__iexact=q) | Q(purchase_order__number__iexact=q)), u)
    return [{"id": str(s.pk), "title": f"{s.number} · {s.get_direction_display()}", "subtitle": f"{s.get_status_display()} · {s.reference_label}",
             "path": f"/supply-chain/shipments?open={s.pk}"} for s in qs[:n]]


def _s_carriers(ctx, q, n):
    if ctx.scope("supply_chain.carrier.view").is_empty:
        return []
    return [{"id": str(c.pk), "title": c.name, "subtitle": f"{c.get_kind_display()} · {c.get_status_display()}", "path": "/supply-chain/carriers"}
            for c in Carrier.objects.filter(organization=ctx.organization).filter(Q(name__icontains=q) | Q(code__iexact=q))[:n]]


def _s_routes(ctx, q, n):
    u = _units(ctx, "supply_chain.route.view")
    if u == []:
        return []
    return [{"id": str(r.pk), "title": f"{r.number} · {r.date:%d %b}", "subtitle": f"{r.get_status_display()} · {r.vehicle.registration if r.vehicle_id else 'no vehicle'}",
             "path": "/supply-chain/routes"} for r in _sc(Route.objects.filter(organization=ctx.organization).filter(Q(number__iexact=q) | Q(vehicle__registration__iexact=q)), u)[:n]]


for _p in (search_mod.Provider("shipment", "Shipments", "supply_chain.shipment.view", _s_shipments),
           search_mod.Provider("carrier", "Carriers", "supply_chain.carrier.view", _s_carriers),
           search_mod.Provider("route", "Routes", "supply_chain.route.view", _s_routes)):
    search_mod.PROVIDERS[_p.type] = _p


@doc_access.register("supply_chain.shipment")
def _shipment_docs(ctx, resource_id, action, document=None):
    s = Shipment.objects.filter(pk=resource_id, organization=ctx.organization).first()
    if s is None:
        return False
    code = "supply_chain.shipment.view" if action == "view" else "supply_chain.delivery.confirm"
    return ctx.can(code, unit=s.org_unit) if s.org_unit_id else ctx.has(code)


@doc_access.register("supply_chain.carrier")
def _carrier_docs(ctx, resource_id, action, document=None):
    return Carrier.objects.filter(pk=resource_id, organization=ctx.organization).exists() and ctx.has(
        "supply_chain.carrier.view" if action == "view" else "supply_chain.carrier.manage")


# --- Business AI (reads only; it can't reroute, reassign, change carriers or confirm deliveries) -------------------------
def _ai_miss_sla(ctx, q):
    tower = planning.control_tower(ctx.organization, _units(ctx, "supply_chain.overview.view"))
    rows = tower["late"] + tower["at_risk"]
    if not rows:
        return {"answer": "No open shipment is past or close to its promised time.", "link": "/supply-chain/control-tower"}
    return {"answer": "Most likely to miss SLA (from recorded tracking, not live GPS): " + "; ".join(
        f"{r['number']} ({r['status_label']}, promised {timezone.localtime(r['promised']):%d %b %H:%M})" for r in rows[:8]) + ".", "link": "/supply-chain/control-tower"}


def _ai_supplier_delays(ctx, q):
    rows = LogisticsException.objects.filter(organization=ctx.organization, kind="supplier_late", created_at__gte=timezone.now() - timezone.timedelta(days=30)) \
        .values("shipment__goods_owner_name").annotate(n=Count("id")).order_by("-n")
    if not rows:
        return {"answer": "No supplier delays recorded in the last 30 days.", "link": "/supply-chain/inbound"}
    return {"answer": "Supplier delays (30 days): " + "; ".join(f"{r['shipment__goods_owner_name']} — {r['n']}" for r in rows[:8]) + ".", "link": "/supply-chain/inbound"}


def _ai_risks(ctx, q):
    rows = sorted(SupplyRisk.objects.filter(organization=ctx.organization, status__in=["open", "mitigating"]), key=lambda r: -r.score)[:6]
    if not rows:
        return {"answer": "No open supply chain risks are registered.", "link": "/supply-chain/risk"}
    return {"answer": "Biggest risks: " + "; ".join(f"{r.title} ({r.severity}, score {r.score})" for r in rows) + ".", "link": "/supply-chain/risk"}


def _ai_carriers(ctx, q):
    k = planning.kpis(ctx.organization, None, 30)
    best = []
    for c in Carrier.objects.filter(organization=ctx.organization, status="active"):
        ships = Shipment.objects.filter(carrier=c, created_at__gte=timezone.now() - timezone.timedelta(days=30))
        if ships.exists():
            fails = DeliveryAttempt.objects.filter(shipment__in=ships, outcome="failed").count()
            best.append((c.name, ships.count(), fails))
    if not best:
        return {"answer": "Not enough carrier activity in the last 30 days to compare.", "link": "/supply-chain/analytics"}
    return {"answer": "Carriers (30 days, shipments / failed attempts): " + "; ".join(f"{n} {s}/{f}" for n, s, f in best) +
                      f". Overall on-time {k['on_time_pct'] if k['on_time_pct'] is not None else '—'}%.", "link": "/supply-chain/analytics"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("sc_sla", "Shipments at risk", "supply_chain.overview.view", ("miss their sla", "miss sla", "likely to be late", "late shipments", "delayed shipments"), _ai_miss_sla),
    ai_mod.Tool("sc_supplier_delays", "Supplier delays", "supply_chain.inbound.view", ("suppliers caused", "supplier delays", "late suppliers"), _ai_supplier_delays),
    ai_mod.Tool("sc_risks", "Supply chain risks", "supply_chain.risk.view", ("supply chain risk", "biggest risks", "supply risk"), _ai_risks),
    ai_mod.Tool("sc_carriers", "Carrier performance", "supply_chain.analytics.view", ("carrier performance", "best carrier", "cost-effective carrier", "which carrier"), _ai_carriers),
]


@alerts_mod.detector("supply_chain.late", category="operations", source="Supply Chain", permission="supply_chain.overview.view")
def _late(org):
    n = Shipment.objects.filter(organization=org, status__in=planning.OPEN, promised_at__lt=timezone.now()).count()
    if not n:
        return []
    return [alerts_mod.Found("late", "high" if n > 10 else "medium", f"{n} shipments past their promised time", link="/supply-chain/control-tower",
                             action="Update ETAs (mark estimates), contact carriers and customers.", metric=Decimal(n))]


@alerts_mod.detector("supply_chain.critical", category="risk", source="Supply Chain", permission="supply_chain.exception.view")
def _critical(org):
    n = LogisticsException.objects.filter(organization=org, severity__in=["critical", "high"], status__in=["open", "in_progress"]).count()
    if not n:
        return []
    return [alerts_mod.Found("crit", "high", f"{n} high-priority logistics exceptions", link="/supply-chain/exceptions", action="Assign an owner to each.",
                             metric=Decimal(n))]

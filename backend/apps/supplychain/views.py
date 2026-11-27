"""/api/v1/os/supply-chain/* — Supply Chain & Logistics. Shipments are scoped by the branch / region of their origin
node; customer addresses are masked for people without delivery access."""

from __future__ import annotations

from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView, _csv, _page

from . import network, planning, shipments as svc
from .models import (Asn, Carrier, LogisticsCost, LogisticsException, PlanRun, Route, RouteStop, Scenario, ServiceLevel, Shipment, SupplyNode, SupplyRisk,
                     TransportMode, Vehicle)

NAV = [
    ("overview", "Overview", [("home", "Command center", "/supply-chain", None), ("tower", "Control tower", "/supply-chain/control-tower", "supply_chain.overview.view"),
                              ("exceptions", "Alerts & exceptions", "/supply-chain/exceptions", "supply_chain.exception.view"),
                              ("network", "Network", "/supply-chain/network", "supply_chain.overview.view")]),
    ("planning", "Planning", [("plan", "Demand & supply plan", "/supply-chain/planning", "supply_chain.plan.view"),
                              ("scenarios", "Scenarios", "/supply-chain/scenarios", "supply_chain.plan.view"),
                              ("risk", "Supply chain risk", "/supply-chain/risk", "supply_chain.risk.view")]),
    ("movement", "Movement", [("inbound", "Inbound & ASN", "/supply-chain/inbound", "supply_chain.inbound.view"),
                              ("shipments", "Shipments", "/supply-chain/shipments", "supply_chain.shipment.view"),
                              ("routes", "Routes", "/supply-chain/routes", "supply_chain.route.view"),
                              ("delivery", "Last-mile delivery", "/supply-chain/delivery", "supply_chain.delivery.view"),
                              ("returns", "Returns in transit", "/supply-chain/returns", "supply_chain.returns.view"),
                              ("mobile", "Mobile delivery", "/supply-chain/mobile", "supply_chain.delivery.confirm")]),
    ("partners", "Carriers & cost", [("carriers", "Carriers, vehicles & rates", "/supply-chain/carriers", "supply_chain.carrier.view"),
                                     ("cost", "Logistics cost & freight", "/supply-chain/cost", "supply_chain.cost.view")]),
    ("insight", "Insight", [("analytics", "KPIs & analytics", "/supply-chain/analytics", "supply_chain.analytics.view")]),
    ("admin", "Administration", [("settings", "Logistics settings", "/supply-chain/settings", "supply_chain.settings.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def units_for(ctx, code):
    """None = all; otherwise the org units the permission covers (branch / region scope)."""
    s = ctx.require(code)
    if s.org_wide:
        return None
    from apps.organization.models import OrgUnit

    return list(OrgUnit.objects.filter(organization=ctx.organization).filter(_unit_q(s)))


def _unit_q(s):
    q = Q(pk__in=[])
    for p in s.unit_paths:
        q |= Q(path__startswith=p)
    return q


def scoped(qs, units, field="org_unit"):
    return qs if units is None else qs.filter(**{f"{field}__in": [u.pk for u in units]})


def _mask(addr: str) -> str:
    return (addr.split(",")[-1].strip() if addr and "," in addr else ("•••" if addr else "")) or "•••"


def sh_row(s: Shipment, ctx=None):
    show_addr = ctx is None or ctx.has("supply_chain.delivery.view")
    return {"id": str(s.pk), "number": s.number, "direction": s.direction, "direction_label": s.get_direction_display(), "status": s.status,
            "status_label": s.get_status_display(), "from": s.source.code, "from_name": s.source.name,
            "to": s.destination.code if s.destination_id else None, "to_name": s.destination.name if s.destination_id else (s.destination_text if show_addr else _mask(s.destination_text)),
            "reference": s.reference_label, "reference_type": s.reference_type, "owner_kind": s.goods_owner_kind, "owner": s.goods_owner_name,
            "operator_kind": s.operator_kind, "carrier": s.carrier.name if s.carrier_id else None, "tracking": s.tracking_number, "packages": s.package_count,
            "promised": s.promised_at, "eta": s.eta, "eta_is_estimate": s.eta_is_estimate, "delivered_at": s.delivered_at, "attempts": s.attempts,
            "late": bool(s.promised_at and s.status not in Shipment.TERMINAL and s.promised_at < timezone.now()),
            "responsible": s.responsible_party, "route": s.route.number if s.route_id else None, "created_at": s.created_at}


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        if not ctx.has_module("supply_chain"):
            raise DomainError("You don't have supply chain access.", code="forbidden", status_code=403)
        units = units_for(ctx, "supply_chain.shipment.view") if ctx.has("supply_chain.shipment.view") else []
        return Response(planning.home(ctx, units))


class LookupsView(FinView):
    def get(self, request):
        ctx = self.authz
        if not ctx.has_module("supply_chain"):
            raise DomainError("You don't have supply chain access.", code="forbidden", status_code=403)
        org = ctx.organization
        from apps.procurement.models import PurchaseOrder, Supplier

        return Response({
            "nodes": [{"id": str(n.pk), "code": n.code, "name": n.name, "kind": n.kind} for n in SupplyNode.objects.filter(organization=org, is_active=True)],
            "carriers": [{"id": str(c.pk), "name": c.name, "status": c.status} for c in Carrier.objects.filter(organization=org)],
            "service_levels": [{"id": str(s.pk), "code": s.code, "name": s.name, "direction": s.direction} for s in ServiceLevel.objects.filter(organization=org, is_active=True)],
            "modes": [{"code": m.code, "name": m.name} for m in TransportMode.objects.filter(organization=org)],
            "vehicles": [{"id": str(v.pk), "registration": v.registration, "kind": v.kind, "status": v.status} for v in Vehicle.objects.filter(organization=org)],
            "suppliers": [{"id": str(s.pk), "name": str(s)} for s in Supplier.objects.filter(organization=org, status="active")[:500]] if ctx.has("supply_chain.carrier.manage")
            or ctx.has("supply_chain.inbound.manage") or ctx.has("supply_chain.plan.manage") else [],
            "open_pos": [{"id": str(p.pk), "number": p.number, "supplier": str(p.supplier)} for p in PurchaseOrder.objects.filter(
                organization=org, status__in=["approved", "sent", "confirmed", "partially_received"]).select_related("supplier")[:300]] if ctx.has("supply_chain.inbound.manage") else [],
            "failure_reasons": [{"value": v, "label": lbl} for v, lbl in svc.DeliveryAttempt.Failure.choices],
            "statuses": [{"value": v, "label": lbl} for v, lbl in Shipment.Status.choices],
            "flow": {k: sorted(v) for k, v in svc.FLOW.items()},
        })


# --- shipments ------------------------------------------------------------------------------------------------------
class ShipmentsView(FinView):
    def get(self, request):
        ctx = self.authz
        code = "supply_chain.returns.view" if request.query_params.get("direction") == "return" and not ctx.has("supply_chain.shipment.view") else "supply_chain.shipment.view"
        units = units_for(ctx, code)
        qs = scoped(Shipment.objects.filter(organization=ctx.organization), units).select_related("source", "destination", "carrier", "route")
        p = request.query_params
        for f in ("direction", "status", "carrier"):
            if v := p.get(f):
                qs = qs.filter(**({"carrier_id": v} if f == "carrier" else {f: v}))
        if p.get("open") == "1":
            qs = qs.filter(status__in=planning.OPEN)
        if p.get("late") == "1":
            qs = qs.filter(status__in=planning.OPEN, promised_at__lt=timezone.now())
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(number__iexact=q) | Q(tracking_number__iexact=q) | Q(reference_label__icontains=q) | Q(order__number__iexact=q))
        if p.get("export") == "csv":
            ctx.require("supply_chain.shipment.export")
            record(request, "supply_chain.shipments.export", category="export", module="supply_chain")
            return _csv([sh_row(s, ctx) for s in qs[:50000]], "shipments")
        return _page(self, qs, lambda s: sh_row(s, ctx))

    def post(self, request):
        return Response(sh_row(svc.create_shipment(request, self.authz, request.data), self.authz), status=status.HTTP_201_CREATED)


class ShipmentDetailView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        s = network.get(Shipment.objects.filter(organization=ctx.organization).select_related("source", "destination", "carrier", "route", "service_level", "vehicle"), pk)
        svc.scope_check(ctx, "supply_chain.shipment.view", s)
        return Response({
            **sh_row(s, ctx), "mode": s.mode, "vehicle": s.vehicle.registration if s.vehicle_id else None, "driver": s.driver_name, "weight_kg": s.weight_kg,
            "declared_value": s.declared_value, "special_handling": s.special_handling, "service_level": s.service_level.name if s.service_level_id else None,
            "delay_reason": s.delay_reason, "cost_estimate": s.cost_estimate if ctx.has("supply_chain.cost.view") else None,
            "lines": [{"description": ln.description, "quantity": ln.quantity, "batch": ln.batch_no, "sku": ln.item.sku if ln.item_id else None}
                      for ln in s.lines.select_related("item")],
            "events": [{"status": e.status, "label": e.get_status_display(), "at": e.occurred_at, "location": e.location, "source": e.source, "note": e.note,
                        "by": e.user.full_name if e.user_id else "System"} for e in s.events.select_related("user")],
            "eta_changes": [{"old": c.old_eta, "new": c.new_eta, "estimate": c.is_prediction, "reason": c.reason, "at": c.created_at} for c in s.eta_changes.order_by("created_at")],
            "attempts": [{"number": a.number, "outcome": a.outcome, "reason": a.get_failure_reason_display() if a.failure_reason else "", "proof": a.proof_method,
                          "otp_verified": a.otp_verified, "recipient": a.recipient_name, "next": a.next_action, "at": a.created_at,
                          "by": a.by.full_name if a.by_id else None} for a in s.delivery_attempts.select_related("by").order_by("number")],
            "costs": [{"kind": c.get_kind_display(), "amount": c.amount, "basis": c.basis, "bearer": c.bearer, "bill": c.finance_bill.number if c.finance_bill_id else None}
                      for c in s.costs.select_related("finance_bill")] if ctx.has("supply_chain.cost.view") else [],
            "exceptions": [{"number": x.number, "kind": x.kind, "severity": x.severity, "status": x.status, "description": x.description} for x in s.exceptions.all()],
            "readings": [{"kind": r.kind, "value": r.value, "at": r.at, "device": r.device} for r in s.readings.order_by("-at")[:50]],
            "next_statuses": sorted(svc.FLOW.get(s.status, set())),
        })

    def post(self, request, pk, action):
        ctx = self.authz
        s = network.get(Shipment.objects.filter(organization=ctx.organization).select_related("source", "destination", "carrier", "service_level", "order"), pk)
        out = {}
        if action == "status":
            svc.update_status(request, ctx, s, request.data)
        elif action == "eta":
            svc.change_eta(request, ctx, s, request.data)
        elif action == "otp":
            out = svc.issue_otp(request, ctx, s)
        elif action == "attempt":
            svc.attempt(request, ctx, s, request.data)
        elif action == "reattempt":
            svc.reattempt(request, ctx, s, request.data)
        elif action == "cost":
            svc.add_cost(request, ctx, s, request.data)
        elif action == "responsible":
            svc.scope_check(ctx, "supply_chain.exception.manage", s)
            party = request.data.get("responsible_party")
            if party not in dict(Shipment._meta.get_field("responsible_party").choices) or not str(request.data.get("reason", "")).strip():
                raise DomainError("Choose the responsible party and record why (evidence-based).", code="validation_error")
            old = s.responsible_party
            Shipment.objects.filter(pk=s.pk).update(responsible_party=party, delay_reason=str(request.data.get("delay_reason") or s.delay_reason)[:40])
            record(request, "supply_chain.responsibility.set", category="data", module="supply_chain", resource=s, old={"party": old},
                   new={"party": party, "reason": str(request.data["reason"])[:300]})
        else:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        s.refresh_from_db()
        return Response({**sh_row(s, ctx), **out})


class EventIngestView(FinView):
    """Carrier / partner integration endpoint: idempotent by event id; legal transitions only (no fake tracking)."""

    def post(self, request):
        ctx = self.authz
        d = request.data
        s = Shipment.objects.filter(organization=ctx.organization).filter(Q(number=d.get("shipment")) | Q(tracking_number=d.get("tracking_number") or "-")).first()
        if s is None:
            raise DomainError("Shipment not found.", code="not_found", status_code=404)
        svc.scope_check(ctx, "supply_chain.tracking.update", s)
        if not str(d.get("event_id", "")).strip():
            raise DomainError("event_id is required (it makes retries safe).", code="validation_error")
        from django.utils.dateparse import parse_datetime

        ev = svc.record_event(s, d.get("status"), event_id=f"ext-{d['event_id']}", source="carrier", at=parse_datetime(str(d.get("occurred_at") or "")) or None,
                              location=str(d.get("location", "")), note=str(d.get("note", "")), user=request.user)
        if d.get("reading"):
            from .models import SensorReading

            r = d["reading"]
            SensorReading.objects.get_or_create(shipment=s, reading_id=str(r.get("id") or d["event_id"]), defaults={
                "kind": r.get("kind") or "temperature", "value": r.get("value"), "device": str(r.get("device") or "integration")[:80],
                "latitude": r.get("latitude"), "longitude": r.get("longitude"), "at": ev.occurred_at})
        return Response({"event": ev.event_id, "status": ev.status})


# --- inbound / ASN, routes ------------------------------------------------------------------------------------------
class AsnView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("supply_chain.inbound.view")
        return Response({"results": [{"id": str(a.pk), "number": a.number, "po": a.purchase_order.number, "supplier": str(a.purchase_order.supplier),
                                      "shipment": a.shipment.number, "shipment_id": str(a.shipment_id), "expected": a.expected_at, "status": a.shipment.get_status_display(),
                                      "lines": a.lines} for a in Asn.objects.filter(organization=ctx.organization).select_related("purchase_order__supplier", "shipment")[:300]]})

    def post(self, request):
        a = svc.create_asn(request, self.authz, request.data)
        return Response({"id": str(a.pk), "number": a.number, "shipment": a.shipment.number}, status=status.HTTP_201_CREATED)


def route_row(r: Route):
    return {"id": str(r.pk), "number": r.number, "date": r.date, "origin": r.origin.code, "carrier": r.carrier.name if r.carrier_id else None,
            "vehicle": r.vehicle.registration if r.vehicle_id else None, "driver": r.driver_name, "driver_kind": r.driver_kind, "status": r.status,
            "estimated_km": r.estimated_km,
            "stops": [{"id": str(s.pk), "sequence": s.sequence, "kind": s.kind, "shipment": s.shipment.number if s.shipment_id else None,
                       "address": s.address or (s.node.name if s.node_id else ""), "status": s.status, "arrived": s.arrived_at, "departed": s.departed_at}
                      for s in r.stops.select_related("shipment", "node")]}


class RoutesView(FinView):
    def get(self, request):
        ctx = self.authz
        units = units_for(ctx, "supply_chain.route.view")
        return _page(self, scoped(Route.objects.filter(organization=ctx.organization), units).select_related("origin", "carrier", "vehicle"), route_row)

    def post(self, request):
        return Response(route_row(svc.create_route(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class StopActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        stop = network.get(RouteStop.objects.filter(route__organization=ctx.organization).select_related("route"), pk)
        svc.stop_update(request, ctx, stop, action)
        return Response(route_row(stop.route))


# --- network & carriers ---------------------------------------------------------------------------------------------
class NetworkView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("supply_chain.overview.view")
        from apps.inventory.models import Warehouse

        for w in Warehouse.objects.filter(organization=ctx.organization, status="active", sc_node__isnull=True):
            network.warehouse_node(w)  # every Inventory warehouse appears in the network (referenced, not copied)
        nodes = SupplyNode.objects.filter(organization=ctx.organization).select_related("warehouse", "supplier", "partner")
        lanes = Shipment.objects.filter(organization=ctx.organization, status__in=planning.OPEN).values("source__code", "destination__code", "direction") \
            .annotate(n=Sum("package_count"))
        return Response({"nodes": [{"id": str(n.pk), "code": n.code, "name": n.name, "kind": n.kind, "kind_label": n.get_kind_display(), "owner": n.owner_kind,
                                    "operator": n.operator_kind, "operator_name": n.operator_name, "city": n.city, "capacity": n.capacity_per_day,
                                    "warehouse": n.warehouse.code if n.warehouse_id else None, "supplier": str(n.supplier) if n.supplier_id else None,
                                    "active": n.is_active} for n in nodes],
                         "lanes": [{"from": x["source__code"], "to": x["destination__code"] or "customers", "direction": x["direction"], "packages": x["n"]} for x in lanes]})

    def post(self, request):
        n = network.create_node(request, self.authz, request.data)
        return Response({"id": str(n.pk), "code": n.code}, status=status.HTTP_201_CREATED)


def carrier_row(c: Carrier, ctx):
    return {"id": str(c.pk), "code": c.code, "name": c.name, "kind": c.kind, "kind_label": c.get_kind_display(), "status": c.status,
            "supplier": str(c.supplier) if c.supplier_id else None, "partner": str(c.partner) if c.partner_id else None, "modes": c.modes,
            "areas": c.service_areas, "contact": c.contact_name, "insurance_expiry": c.insurance_expiry, "capacity": c.daily_capacity,
            "integration": c.tracking_integration or "Manual / scan updates",
            "rate_cards": [{"name": r.name, "zone": r.zone or "Any", "mode": r.mode, "base": r.base, "per_km": r.per_km, "per_kg": r.per_kg,
                            "per_package": r.per_package, "minimum": r.minimum, "fuel_pct": r.fuel_surcharge_pct, "valid_from": r.valid_from}
                           for r in c.rate_cards.filter(is_active=True)] if ctx.has("supply_chain.cost.view") else [],
            "open_shipments": c.shipments.filter(status__in=planning.OPEN).count()}


class CarriersView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("supply_chain.carrier.view")
        return Response({"results": [carrier_row(c, ctx) for c in Carrier.objects.filter(organization=ctx.organization).select_related("supplier", "partner")],
                         "vehicles": [{"id": str(v.pk), "registration": v.registration, "kind": v.kind, "owner": v.owner_kind, "carrier": v.carrier.name if v.carrier_id else None,
                                       "capacity_kg": v.capacity_kg, "status": v.status, "insurance_expiry": v.insurance_expiry, "cold": v.temperature_controlled}
                                      for v in Vehicle.objects.filter(organization=ctx.organization).select_related("carrier")]})

    def post(self, request):
        ctx = self.authz
        if request.data.get("kind_of") == "vehicle":
            v = network.create_vehicle(request, ctx, request.data)
            return Response({"id": str(v.pk)}, status=status.HTTP_201_CREATED)
        return Response(carrier_row(network.create_carrier(request, ctx, request.data), ctx), status=status.HTTP_201_CREATED)


class CarrierActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        c = network.get(Carrier.objects.filter(organization=ctx.organization), pk)
        if action == "rate-card":
            network.add_rate_card(request, ctx, c, request.data)
        elif action == "status":
            network.set_carrier_status(request, ctx, c, request.data.get("status"), str(request.data.get("reason", "")))
        elif action == "freight-invoice":
            return Response(svc.freight_invoice(request, ctx, c, request.data), status=status.HTTP_201_CREATED)
        else:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        c.refresh_from_db()
        return Response(carrier_row(c, ctx))


class CostView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("supply_chain.cost.view")
        qs = LogisticsCost.objects.filter(organization=ctx.organization).select_related("shipment", "carrier", "finance_bill").order_by("-created_at")
        rows = [{"id": str(c.pk), "shipment": c.shipment.number if c.shipment_id else None, "carrier": c.carrier.name if c.carrier_id else None, "kind": c.get_kind_display(),
                 "amount": c.amount, "basis": c.basis, "bearer": c.bearer, "bill": c.finance_bill.number if c.finance_bill_id else None, "note": c.note, "at": c.created_at}
                for c in qs[:500]]
        by_kind = list(qs.filter(bearer="click").values("kind").annotate(total=Sum("amount")).order_by("-total"))
        by_carrier = list(qs.filter(bearer="click").values("carrier__name").annotate(total=Sum("amount")).order_by("-total"))
        if request.query_params.get("export") == "csv":
            ctx.require("supply_chain.analytics.export")
            return _csv(rows, "logistics-cost")
        return Response({"results": rows, "by_kind": by_kind, "by_carrier": [{"carrier": r["carrier__name"] or "—", "total": r["total"]} for r in by_carrier],
                         "note": "Operational cost data. Accounting happens in Finance (approved freight invoices become vendor bills)."})


# --- control tower, planning, risk, exceptions, analytics, settings --------------------------------------------------
class ControlTowerView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response(planning.control_tower(ctx.organization, units_for(ctx, "supply_chain.overview.view")))


class PlanView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("supply_chain.plan.view")
        data = planning.supply_plan(ctx.organization, int(request.query_params.get("horizon") or 30))
        data["history"] = [{"number": p.number, "at": p.created_at, "horizon": p.horizon_days, "lines": len(p.lines)} for p in PlanRun.objects.filter(organization=ctx.organization).order_by("-created_at")[:10]]
        return Response(data)

    def post(self, request):
        ctx = self.authz
        ctx.require("supply_chain.plan.manage")
        data = planning.supply_plan(ctx.organization, int(request.data.get("horizon") or 30), user=request.user, save=True)
        record(request, "supply_chain.plan.saved", category="data", module="supply_chain", resource_type="supply_chain.plan", resource_id=data["number"])
        return Response(data, status=status.HTTP_201_CREATED)


class ScenariosView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("supply_chain.plan.view")
        return Response({"results": [{"id": str(s.pk), "number": s.number, "kind": s.get_kind_display(), "inputs": s.inputs, "result": s.result, "at": s.created_at}
                                     for s in Scenario.objects.filter(organization=ctx.organization).order_by("-created_at")[:30]]})

    def post(self, request):
        ctx = self.authz
        ctx.require("supply_chain.plan.manage")
        try:
            s = planning.run_scenario(ctx.organization, request.data.get("kind"), request.data.get("inputs") or {}, user=request.user)
        except ValueError as e:
            raise DomainError(f"Check the scenario inputs ({e}).", code="validation_error")
        return Response({"id": str(s.pk), "number": s.number, "result": s.result}, status=status.HTTP_201_CREATED)


def risk_row(r: SupplyRisk):
    return {"id": str(r.pk), "number": r.number, "category": r.category, "title": r.title, "description": r.description, "probability": r.probability, "impact": r.impact,
            "score": r.score, "severity": r.severity, "owner": r.owner.full_name if r.owner_id else None, "mitigation": r.mitigation, "status": r.status, "detected": r.detected}


class RisksView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("supply_chain.risk.view")
        return Response({"results": sorted([risk_row(r) for r in SupplyRisk.objects.filter(organization=ctx.organization).exclude(status="closed").select_related("owner")],
                                           key=lambda r: -r["score"])})

    def post(self, request):
        ctx = self.authz
        ctx.require("supply_chain.risk.manage")
        d = request.data
        if d.get("detect"):
            return Response({"detected": planning.detect_risks(ctx.organization)})
        p, i = int(d.get("probability") or 3), int(d.get("impact") or 3)
        if not (1 <= p <= 5 and 1 <= i <= 5) or not str(d.get("title", "")).strip():
            raise DomainError("Give a title, and probability / impact from 1 to 5.", code="validation_error")
        r = SupplyRisk.objects.create(organization=ctx.organization, number=network.num(ctx.organization, "risk"), category=str(d.get("category") or "other")[:30],
                                      title=str(d["title"])[:200], description=str(d.get("description", "")), probability=p, impact=i, owner_id=d.get("owner_id") or request.user.pk,
                                      mitigation=str(d.get("mitigation", "")))
        record(request, "supply_chain.risk.created", category="data", module="supply_chain", resource=r, new={"score": r.score})
        return Response(risk_row(r), status=status.HTTP_201_CREATED)


class RiskDetailView(FinView):
    def patch(self, request, pk):
        ctx = self.authz
        ctx.require("supply_chain.risk.manage")
        r = network.get(SupplyRisk.objects.filter(organization=ctx.organization), pk)
        old = risk_row(r)
        for f in ("mitigation", "status", "description"):
            if f in request.data:
                setattr(r, f, request.data[f])
        for f in ("probability", "impact"):
            if f in request.data:
                setattr(r, f, max(1, min(5, int(request.data[f]))))
        r.save()
        record(request, "supply_chain.risk.changed", category="data", module="supply_chain", resource=r, old={"status": old["status"], "score": old["score"]},
               new={"status": r.status, "score": r.score})
        return Response(risk_row(r))


class ExceptionsView(FinView):
    def get(self, request):
        ctx = self.authz
        units = units_for(ctx, "supply_chain.exception.view")
        qs = LogisticsException.objects.filter(organization=ctx.organization)
        if units is not None:
            qs = qs.filter(Q(org_unit__in=[u.pk for u in units]) | Q(org_unit__isnull=True))
        st = request.query_params.get("status", "active")
        qs = qs.filter(status__in=["open", "in_progress"]) if st == "active" else (qs if st == "all" else qs.filter(status=st))
        if k := request.query_params.get("kind"):
            qs = qs.filter(kind=k)
        return _page(self, qs.select_related("shipment", "owner"), lambda x: {
            "id": str(x.pk), "number": x.number, "kind": x.kind, "kind_label": x.kind.replace("_", " ").capitalize(), "severity": x.severity, "description": x.description,
            "shipment": x.shipment.number if x.shipment_id else None, "shipment_id": str(x.shipment_id) if x.shipment_id else None, "responsible": x.get_responsible_party_display(),
            "owner": x.owner.full_name if x.owner_id else None, "due": x.due_at, "status": x.status, "resolution": x.resolution, "notes": x.notes, "at": x.created_at})

    def post(self, request):
        ctx = self.authz
        ctx.require("supply_chain.exception.manage")
        return Response({"synced": svc.sync(ctx.organization), "flagged": planning.detect(ctx.organization)})


class ExceptionActionView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        x = network.get(LogisticsException.objects.filter(organization=ctx.organization), pk)
        ctx.require("supply_chain.exception.manage", unit=x.org_unit) if x.org_unit_id else ctx.require("supply_chain.exception.manage")
        d = request.data
        if d.get("note"):
            x.notes = x.notes + [{"by": request.user.full_name, "at": timezone.now().isoformat(), "text": str(d["note"])[:500]}]
        if d.get("assign"):
            x.owner_id, x.status = d.get("owner_id") or request.user.pk, "in_progress"
        if d.get("responsible_party") in dict(LogisticsException._meta.get_field("responsible_party").choices):
            x.responsible_party = d["responsible_party"]
        if d.get("resolve"):
            if len(str(d.get("resolution", "")).strip()) < 5:
                raise DomainError("Record what was found and done.", code="validation_error")
            x.status, x.resolution = "dismissed" if d.get("dismiss") else "resolved", str(d["resolution"])[:500]
        x.save()
        record(request, "supply_chain.exception.updated", category="data", module="supply_chain", resource=x, new={"status": x.status, "responsible": x.responsible_party})
        return Response({"ok": True})


class AnalyticsView(FinView):
    def get(self, request):
        ctx = self.authz
        units = units_for(ctx, "supply_chain.analytics.view")
        days = int(request.query_params.get("days") or 30)
        data = planning.kpis(ctx.organization, units, days)
        from django.db.models import Count

        since = timezone.now() - timezone.timedelta(days=days)
        base = scoped(Shipment.objects.filter(organization=ctx.organization, created_at__gte=since), units)
        data["by_carrier"] = []
        for c in Carrier.objects.filter(organization=ctx.organization):
            cs = base.filter(carrier=c)
            n = cs.count()
            if not n:
                continue
            dl = cs.filter(status="delivered", promised_at__isnull=False)
            data["by_carrier"].append({"carrier": c.name, "shipments": n, "on_time_pct": round(dl.filter(delivered_at__lte=planning.models_f("promised_at")).count() / dl.count() * 100, 1) if dl.count() else None,
                                       "failed": svc.DeliveryAttempt.objects.filter(shipment__in=cs, outcome="failed").count(),
                                       "cost": LogisticsCost.objects.filter(shipment__in=cs, bearer="click").aggregate(t=Sum("amount"))["t"] or 0})
        data["by_status"] = list(base.values("status").annotate(n=Count("id")).order_by("-n"))
        data["failure_reasons"] = list(svc.DeliveryAttempt.objects.filter(shipment__in=base, outcome="failed").values("failure_reason").annotate(n=Count("id")).order_by("-n"))
        data["responsibility"] = list(base.exclude(responsible_party="").values("responsible_party").annotate(n=Count("id")))
        if request.query_params.get("export") == "csv":
            ctx.require("supply_chain.analytics.export")
            return _csv(data["by_carrier"], "carrier-performance")
        return Response(data)


class SettingsView(FinView):
    FIELDS = ("default_delivery_hours", "max_attempts", "otp_above_value", "reattempt_cost_approval", "eta_slip_minutes", "tracking_silence_hours", "inbound_grace_days",
              "planner_not_approver")

    def get(self, request):
        ctx = self.authz
        ctx.require("supply_chain.settings.view")
        p = network.policy(ctx.organization)
        return Response({"policy": {f: getattr(p, f) for f in self.FIELDS},
                         "service_levels": [{"id": str(s.pk), "code": s.code, "name": s.name, "direction": s.direction, "pickup_hours": s.pickup_hours,
                                             "delivery_hours": s.delivery_hours, "proof": s.proof_required, "carrier": s.carrier.name if s.carrier_id else "Any"}
                                            for s in ServiceLevel.objects.filter(organization=ctx.organization).select_related("carrier")],
                         "modes": [{"code": m.code, "name": m.name, "max_kg": m.max_weight_kg} for m in TransportMode.objects.filter(organization=ctx.organization)],
                         "failure_reasons": [{"value": v, "label": lbl} for v, lbl in svc.DeliveryAttempt.Failure.choices]})

    def patch(self, request):
        ctx = self.authz
        ctx.require("supply_chain.settings.configure")
        p = network.policy(ctx.organization)
        old = {f: str(getattr(p, f)) for f in self.FIELDS}
        for f in self.FIELDS:
            if f in request.data:
                setattr(p, f, request.data[f])
        p.full_clean(exclude=["organization"])
        p.save()
        record(request, "supply_chain.settings.changed", category="config", module="supply_chain", resource=p, old=old, new={f: str(getattr(p, f)) for f in self.FIELDS})
        return Response({"ok": True})

    def post(self, request):
        ctx = self.authz
        ctx.require("supply_chain.settings.configure")
        d = request.data
        if d.get("kind") == "service_level":
            obj, _ = ServiceLevel.objects.update_or_create(organization=ctx.organization, code=str(d.get("code", "")).strip().upper()[:24] or "SL", defaults={
                "name": str(d.get("name", ""))[:80], "direction": d.get("direction") or "outbound", "pickup_hours": int(d.get("pickup_hours") or 4),
                "delivery_hours": int(d.get("delivery_hours") or 48), "proof_required": d.get("proof_required") or [], "carrier_id": d.get("carrier_id") or None})
        elif d.get("kind") == "mode":
            obj, _ = TransportMode.objects.get_or_create(organization=ctx.organization, code=str(d.get("code", "")).strip().lower()[:20], defaults={
                "name": str(d.get("name", ""))[:60], "max_weight_kg": d.get("max_weight_kg") or None})
        else:
            raise DomainError("Unknown setting.", code="validation_error")
        record(request, f"supply_chain.settings.{d.get('kind')}", category="config", module="supply_chain", resource=obj, new={k: str(v) for k, v in d.items()})
        return Response({"id": str(obj.pk)}, status=status.HTTP_201_CREATED)

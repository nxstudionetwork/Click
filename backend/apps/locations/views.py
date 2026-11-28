"""Locations & Branches API (/api/v1/os/locations/*). Every list and detail is scoped by the permission system; restricted
details (safety, lease / property documents, restricted facilities) need locations.security.view."""

from __future__ import annotations

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView, _csv, _page

from . import core
from .models import (OWNERSHIP, AssetLink, Blackout, Branch, Checklist, ComplianceItem, DuplicateLocation, Facility, GeoArea, Holiday, LifecycleRequest, Location,
                     LocationEvent, LocationLink, LocationRisk, LocationService, LocationType, ManagerAssignment, Schedule, SiteCandidate)

NAV = [
    ("overview", "Overview", [("home", "Locations home", "/locations", None), ("network", "Network & map", "/locations/network", "locations.location.view"),
                              ("requests", "Requests & approvals", "/locations/requests", "locations.location.view")]),
    ("master", "Master", [("locations", "Locations", "/locations/list", "locations.location.view"), ("branches", "Branches", "/locations/branches", "locations.branch.view")]),
    ("coverage", "Coverage", [("coverage", "Services & coverage", "/locations/coverage", "locations.coverage.view")]),
    ("control", "Control", [("compliance", "Compliance & expiry", "/locations/compliance", "locations.compliance.view"),
                            ("quality", "Duplicates & data quality", "/locations/quality", "locations.location.edit")]),
    ("insight", "Insight", [("analytics", "Analytics", "/locations/analytics", "locations.analytics.view")]),
    ("admin", "Administration", [("settings", "Types, areas & holidays", "/locations/settings", "locations.settings.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _name(u):
    return (u.full_name or u.email) if u else None


def loc_row(x: Location):
    return {"id": str(x.pk), "code": x.code, "name": x.name, "type": x.location_type.name, "type_key": x.location_type.key, "category": x.location_type.category,
            "status": x.status, "status_label": x.get_status_display(), "ownership": x.ownership, "ownership_label": x.get_ownership_display(),
            "city": x.city, "state": x.state, "postal_code": x.postal_code, "latitude": x.latitude, "longitude": x.longitude, "is_temporary": x.is_temporary,
            "operator": str(x.operator_partner) if x.operator_partner_id else (str(x.operator_org) if x.operator_org_id else None),
            "branches": x.branch_count if hasattr(x, "branch_count") else None, "linked": [k for k in ("warehouse", "supply_node", "partner_location", "store")
                                                                                            if getattr(x, k + "_id")]}


def br_row(b: Branch):
    return {"id": str(b.pk), "code": b.code, "name": b.name, "type": b.branch_type, "status": b.status, "status_label": b.get_status_display(),
            "location": b.location.code, "location_id": str(b.location_id), "location_name": b.location.name, "city": b.location.city,
            "customer_status": b.customer_status, "operational_status": b.operational_status, "commercial_status": b.commercial_status,
            "lifecycle_stage": b.lifecycle_stage, "opened_at": b.opened_at, "expected_launch": b.expected_launch, "is_temporary": b.is_temporary,
            "temporary_until": b.temporary_until, "org_unit": b.org_unit.code if b.org_unit_id else None}


def _scoped_locs(ctx, code="locations.location.view"):
    return core.scoped(ctx, Location.objects.filter(organization=ctx.organization), code).select_related("location_type", "operator_partner", "operator_org")


def _scoped_branches(ctx):
    s = ctx.scope("locations.branch.view")
    return Branch.objects.filter(organization=ctx.organization).filter(s.q(unit="location__org_unit", owner=None) | s.q(unit="org_unit", owner=None)).select_related(
        "location", "org_unit").distinct()


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("locations.location.view")
        locs, brs = _scoped_locs(ctx), _scoped_branches(ctx)
        out = {"locations": {r["status"]: r["n"] for r in locs.values("status").annotate(n=Count("pk"))},
               "branches": {r["status"]: r["n"] for r in brs.values("status").annotate(n=Count("pk"))},
               "by_ownership": {r["ownership"]: r["n"] for r in locs.values("ownership").annotate(n=Count("pk"))},
               "pending_requests": LifecycleRequest.objects.filter(organization=ctx.organization, status="pending").count(), "attention": []}
        if ctx.has("locations.compliance.view"):
            exp = [e for e in core.expiring(ctx.organization, 30) if not e["restricted"] or ctx.has("locations.security.view")]
            out["expiring"] = exp[:10]
            if exp:
                out["attention"].append({"label": f"{len(exp)} licences / inspections / leases expire or fall due within 30 days", "link": "/locations/compliance", "tone": "warning"})
        temp = brs.filter(status="temporarily_closed", reopen_planned_on__lt=timezone.localdate()).count()
        if temp:
            out["attention"].append({"label": f"{temp} temporarily closed branches are past their planned reopening", "link": "/locations/branches?status=temporarily_closed",
                                     "tone": "warning"})
        setup = brs.filter(status__in=["under_setup", "ready"])
        out["launching"] = [{**br_row(b), "readiness": core.readiness(b)} for b in setup[:8]]
        return Response(out)


class LookupsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("locations.location.view")
        org = ctx.organization
        from apps.access.models import OSAccount
        from apps.finance.models import CostCenter
        from apps.organization.models import OrgUnit
        from apps.partners.models import Partner

        return Response({
            "types": [{"id": str(t.pk), "key": t.key, "name": t.name, "category": t.category} for t in LocationType.objects.filter(organization=org, is_active=True)],
            "ownership": [{"value": k, "label": v} for k, v in OWNERSHIP],
            "services": [{"value": k, "label": v} for k, v in LocationService.SERVICES],
            "geo_areas": [{"id": str(g.pk), "name": g.name, "level": g.level, "path": g.path} for g in GeoArea.objects.filter(organization=org)[:2000]],
            "units": [{"id": str(u.pk), "name": f"{u.name} ({u.get_unit_type_display()})"} for u in OrgUnit.objects.filter(organization=org, is_active=True)],
            "cost_centers": [{"id": str(c.pk), "name": f"{c.code} · {c.name}"} for c in CostCenter.objects.filter(organization=org)[:500]],
            "locations": [{"id": str(x.pk), "name": f"{x.code} · {x.name}"} for x in _scoped_locs(ctx).exclude(status__in=["archived", "decommissioned"])[:1000]],
            "branches": [{"id": str(b.pk), "name": f"{b.code} · {b.name}"} for b in _scoped_branches(ctx).exclude(status__in=["archived", "closed"])[:1000]],
            "people": [{"id": str(a.user_id), "name": a.user.full_name or a.user.email} for a in OSAccount.objects.filter(
                organization=org, kind="employee", user__is_active=True).select_related("user")[:500]] if ctx.has("locations.location.edit") or ctx.has("locations.branch.manage") else [],
            "partners": [{"id": str(p.pk), "name": p.business_name} for p in Partner.objects.filter(
                status="active").order_by("business_name")[:300]] if ctx.has("locations.location.create") else [],
        })


class LocationsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("locations.location.view")
        p = request.query_params
        qs = _scoped_locs(ctx).annotate(branch_count=Count("branches"))
        for f, col in (("status", "status"), ("ownership", "ownership"), ("type", "location_type__key"), ("category", "location_type__category"), ("city", "city__iexact"),
                       ("state", "state__iexact")):
            if v := p.get(f):
                qs = qs.filter(**{col: v})
        if v := p.get("service"):
            qs = qs.filter(services__service=v, services__is_active=True)
        if p.get("archived") != "1":
            qs = qs.exclude(status="archived")
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(code__iexact=q) | Q(name__icontains=q) | Q(city__icontains=q) | Q(postal_code=q) | Q(branches__code__iexact=q)).distinct()
        if p.get("map") == "1":
            pts = qs.exclude(latitude__isnull=True)[:5000]
            return Response({"results": [{"id": str(x.pk), "code": x.code, "name": x.name, "lat": x.latitude, "lng": x.longitude, "status": x.status, "type": x.location_type.name,
                                          "category": x.location_type.category, "radius_km": x.service_radius_km,
                                          "partner": x.ownership.startswith("partner")} for x in pts],
                             "without_coordinates": qs.filter(latitude__isnull=True).count()})
        if p.get("export") == "csv":
            ctx.require("locations.location.export")
            record(request, "locations.export", category="export", module="locations")
            return _csv([{k: v for k, v in loc_row(x).items() if k != "linked"} for x in qs[:20000]], "locations")
        return _page(self, qs, loc_row)

    def post(self, request):
        ctx, d = self.authz, request.data
        if d.get("check"):
            ctx.require("locations.location.create")
            problems = core.validate_address(ctx.organization, d)
            geo = None
            if d.get("geocode") and not problems:
                from apps.geo import providers

                q = ", ".join(str(d.get(k)) for k in ("address_line1", "area", "city", "state", "postal_code") if d.get(k))
                hits = providers.search(q, limit=1) if providers.geocoder_enabled() else []
                geo = {"lat": hits[0].lat, "lng": hits[0].lng, "label": getattr(hits[0], "label", "")} if hits else None
            return Response({"problems": problems, "duplicates": core.duplicates(ctx.organization, d), "geocoded": geo})
        return Response(loc_row(core.create_location(request, ctx, d)), status=status.HTTP_201_CREATED)


def _sched(s: Schedule):
    return {"id": str(s.pk), "purpose": s.purpose, "kind": s.kind, "weekly": s.weekly, "valid_from": s.valid_from, "valid_to": s.valid_to,
            "branch": s.branch.code if s.branch_id else None}


def _svc(s: LocationService):
    return {"id": str(s.pk), "service": s.service, "label": s.get_service_display(), "active": s.is_active, "starts_on": s.starts_on, "ends_on": s.ends_on,
            "capacity": s.capacity, "service_area": s.service_area, "restrictions": s.restrictions, "required_compliance": s.required_compliance,
            "branch": s.branch.code if s.branch_id else None, "partner": str(s.partner) if s.partner_id else None}


def _mgr(m: ManagerAssignment):
    today = timezone.localdate()
    return {"id": str(m.pk), "user": _name(m.user), "role": m.role, "role_label": m.get_role_display(), "kind": m.kind, "starts_on": m.starts_on, "ends_on": m.ends_on,
            "current": m.starts_on <= today and (m.ends_on is None or m.ends_on >= today), "reason": m.reason}


def _comp(ctx, c: ComplianceItem):
    hidden = c.restricted and not ctx.has("locations.security.view")
    return {"id": str(c.pk), "kind": c.kind, "label": c.get_kind_display(), "reference": "restricted" if hidden else c.reference, "expires_on": c.expires_on,
            "next_due_on": c.next_due_on, "status": c.status, "restricted": c.restricted, "document_id": None if hidden else (str(c.document_id) if c.document_id else None),
            "recorded_by": _name(c.recorded_by), "reviewed_by": _name(c.reviewed_by), "note": "" if hidden else c.note}


def _event(e: LocationEvent):
    return {"at": e.created_at, "kind": e.kind, "summary": e.summary, "by": _name(e.actor), "old": e.old, "new": e.new, "branch": e.branch.code if e.branch_id else None}


def performance(ctx, loc: Location) -> dict:
    """Operational indicators read from source modules (never financial profitability here)."""
    out = {}
    since = timezone.now() - timedelta(days=30)
    if loc.store_id and (ctx.has("operations.order.view") or ctx.has("sales.customer.view")):
        from apps.orders.models import Order

        o = Order.objects.filter(store_id=loc.store_id, created_at__gte=since)
        out["orders_30d"] = o.count()
        out["cancelled_30d"] = o.filter(status="cancelled").count()
    if loc.warehouse_id and ctx.has("inventory.overview.view"):
        from apps.inventory.models import FulfillmentOrder

        f = FulfillmentOrder.objects.filter(warehouse_id=loc.warehouse_id, created_at__gte=since)
        out["fulfillments_30d"] = f.count()
        out["dispatched_30d"] = f.filter(status="dispatched").count()
    try:
        from apps.operations.models import Incident

        out["incidents_open"] = Incident.objects.filter(location=loc).exclude(status__in=["closed", "resolved"]).count()
    except Exception:
        pass
    cap = loc.capacity or {}
    out["capacity"] = cap
    downtime = Blackout.objects.filter(location=loc, starts_at__gte=since)
    out["blackouts_30d"] = downtime.count()
    return out


class LocationDetailView(FinView):
    def _get(self, pk, code="locations.location.view"):
        ctx = self.authz
        ctx.require("locations.location.view")
        return core.get(_scoped_locs(ctx, code), pk)

    def get(self, request, pk, action=None):
        ctx, x = self.authz, self._get(pk)
        if action == "impact":
            return Response(core.closure_impact(ctx, x))
        if action == "serviceability":
            return Response(core.serviceability(x, request.query_params.get("service") or "", postal_code=request.query_params.get("postal_code", ""),
                                                city=request.query_params.get("city", "")))
        if action:
            raise DomainError("Unknown view.", code="not_found", status_code=404)
        sec = ctx.has("locations.security.view")
        today = timezone.localdate()
        out = {**loc_row(x), "display_name": x.display_name, "address": {f: getattr(x, f) for f in core.ADDRESS_FIELDS}, "landmark": x.landmark, "area": x.area,
               "district": x.district, "timezone": x.timezone, "locale": x.locale, "phone": x.phone, "email": x.email, "contacts": x.contacts,
               "geo_area": str(x.geo_area) if x.geo_area_id else None, "business_unit": str(x.business_unit) if x.business_unit_id else None,
               "org_unit": str(x.org_unit) if x.org_unit_id else None, "owner": _name(x.owner), "effective_from": x.effective_from, "closed_on": x.closed_on,
               "capabilities": x.capabilities, "accessibility": x.accessibility, "safety": x.safety if sec else None, "capacity": x.capacity,
               "coverage": {"radius_km": x.service_radius_km, "postcodes": x.service_postcodes, "cities": x.service_cities, "polygon": bool(x.service_polygon)},
               "cost_center": str(x.cost_center) if x.cost_center_id else None, "profit_center": x.profit_center, "temporary_until": x.temporary_until,
               "closure_plan": x.closure_plan, "notes": x.notes, "version": x.version, "source": x.source, "merged_into": x.merged_into.code if x.merged_into_id else None,
               "branches_full": [br_row(b) for b in x.branches.select_related("location", "org_unit")],
               "services": [_svc(s) for s in x.services.select_related("branch", "partner")],
               "schedules": [_sched(s) for s in x.schedules.select_related("branch")],
               "today_hours": core.hours_on(x, today),
               "holidays": [{"date": h.date, "name": h.name, "scope": h.scope, "closed": h.closed} for h in Holiday.objects.filter(
                   Q(location=x) | Q(location__isnull=True, organization=x.organization), date__gte=today)[:15]],
               "blackouts": [{"id": str(b.pk), "kind": b.kind, "service": b.service, "from": b.starts_at, "to": b.ends_at, "reason": b.reason}
                             for b in x.blackouts.filter(Q(ends_at__isnull=True) | Q(ends_at__gte=timezone.now()))],
               "facilities": [{"id": str(f.pk), "kind": f.kind, "name": f.name, "parent": f.parent.name if f.parent_id else None, "capacity": f.capacity}
                              for f in x.facilities.select_related("parent") if sec or not f.restricted],
               "assets": [{"label": a.label, "fixed_asset": str(a.fixed_asset) if a.fixed_asset_id else None, "since": a.since} for a in x.assets.select_related("fixed_asset")]
               if ctx.has("finance.asset.view") or ctx.has("technology.asset.view") or sec else None,
               "links": [{"id": str(lk.pk), "kind": lk.get_kind_display(), "party": lk.party_name or str(lk.external or lk.business_unit or lk.other_location or "Click"),
                          "party_type": lk.party_type, "purpose": lk.purpose, "services": lk.services, "from": lk.starts_on, "to": lk.ends_on} for lk in x.links.all()],
               "compliance": [_comp(ctx, c) for c in x.compliance.select_related("recorded_by", "reviewed_by")] if ctx.has("locations.compliance.view") else None,
               "managers": [_mgr(m) for m in x.managers.select_related("user")],
               "risks": [{"id": str(r.pk), "kind": r.kind, "level": r.level, "reason": r.reason, "status": r.status} for r in x.risks.all()],
               "requests": [{"id": str(r.pk), "number": r.number, "kind": r.get_kind_display(), "status": r.status, "at": r.created_at} for r in x.requests.all()[:20]],
               "timeline": [_event(e) for e in x.events.select_related("actor", "branch")[:80]],
               "performance": performance(ctx, x)}
        if x.warehouse_id and ctx.has("inventory.overview.view"):
            out["inventory_link"] = {"warehouse": x.warehouse.code, "name": x.warehouse.name, "note": "Stock, zones and bins are managed in Inventory & Warehouse."}
        return Response(out)

    def patch(self, request, pk):
        return Response(loc_row(core.update_location(request, self.authz, self._get(pk), request.data)))

    def post(self, request, pk, action=None):
        ctx, x, d = self.authz, self._get(pk), request.data
        if action == "services":
            return Response(_svc(core.set_service(request, ctx, x, d)))
        if action == "schedules":
            return Response(_sched(core.set_schedule(request, ctx, x, d)))
        if action == "holidays":
            ctx.require("locations.hours.manage")
            h = Holiday.objects.create(organization=ctx.organization, location=x, scope="location", date=d.get("date"), name=str(d.get("name") or "Closed")[:120],
                                       closed=d.get("closed", True) is not False, hours=d.get("hours") or [])
            core.emit(ctx.organization, "HolidayAdded", f"{h.name} on {h.date}", location=x, actor=request.user)
            return Response({"id": str(h.pk)}, status=status.HTTP_201_CREATED)
        if action == "blackouts":
            ctx.require("locations.service.manage")
            if d.get("kind") not in dict(Blackout._meta.get_field("kind").choices) or not str(d.get("reason") or "").strip() or not d.get("starts_at"):
                raise DomainError("Kind, start and reason are required.", code="validation_error")
            b = Blackout.objects.create(organization=ctx.organization, location=x, service=d.get("service") or "", kind=d["kind"], starts_at=d["starts_at"],
                                        ends_at=d.get("ends_at") or None, reason=str(d["reason"])[:300], created_by=request.user)
            core.emit(ctx.organization, "ServiceBlackout", f"{b.get_kind_display()}{' · ' + b.service if b.service else ''}: {b.reason}", location=x, actor=request.user)
            return Response({"id": str(b.pk)}, status=status.HTTP_201_CREATED)
        if action == "facilities":
            ctx.require("locations.location.edit")
            f = Facility.objects.create(organization=ctx.organization, location=x, kind=d.get("kind") or "area", name=str(d.get("name") or "Area")[:120],
                                        parent_id=d.get("parent_id") or None, capacity=str(d.get("capacity") or "")[:60], restricted=bool(d.get("restricted")))
            return Response({"id": str(f.pk)}, status=status.HTTP_201_CREATED)
        if action == "links":
            ctx.require("locations.location.edit")
            if d.get("kind") not in dict(LocationLink.KINDS) or d.get("party_type") not in dict(LocationLink._meta.get_field("party_type").choices):
                raise DomainError("Choose the relationship and party type.", code="validation_error")
            lk = LocationLink.objects.create(organization=ctx.organization, location=x, kind=d["kind"], party_type=d["party_type"],
                                             business_unit_id=d.get("business_unit_id") or None, external_id=d.get("external_id") or None,
                                             other_location_id=d.get("other_location_id") or None, party_name=str(d.get("party_name") or "")[:150],
                                             purpose=str(d.get("purpose") or "")[:200], responsibility=str(d.get("responsibility") or "")[:200], services=d.get("services") or [],
                                             access=str(d.get("access") or "")[:200], starts_on=d.get("starts_on") or None, ends_on=d.get("ends_on") or None)
            core.emit(ctx.organization, "RelationshipAdded", f"{lk.get_kind_display()} {lk.party_name or lk.party_type}", location=x, actor=request.user)
            return Response({"id": str(lk.pk)}, status=status.HTTP_201_CREATED)
        if action == "assets":
            ctx.require("locations.location.edit")
            a = AssetLink.objects.create(organization=ctx.organization, location=x, label=str(d.get("label") or "Asset")[:150], fixed_asset_id=d.get("fixed_asset_id") or None,
                                         facility_id=d.get("facility_id") or None, since=d.get("since") or timezone.localdate())
            return Response({"id": str(a.pk)}, status=status.HTTP_201_CREATED)
        if action == "compliance":
            return Response(_comp(ctx, core.add_compliance(request, ctx, x, d)), status=status.HTTP_201_CREATED)
        if action == "managers":
            return Response(_mgr(core.assign_manager(request, ctx, d, location=x)), status=status.HTTP_201_CREATED)
        if action == "risks":
            ctx.require("locations.location.edit")
            r = LocationRisk.objects.create(organization=ctx.organization, location=x, kind=d.get("kind") or "infrastructure", level=d.get("level") or "medium",
                                            reason=str(d.get("reason") or "")[:300], source="manual", owner=request.user)
            return Response({"id": str(r.pk)}, status=status.HTTP_201_CREATED)
        if action == "change":
            kind = d.get("kind")
            if kind not in ("address_change", "ownership_change", "coverage_change", "status_change"):
                raise DomainError("Choose the change.", code="validation_error")
            ctx.require("locations.location.edit" if kind != "coverage_change" else "locations.coverage.manage")
            prop = d.get("proposed") or {}
            if kind == "address_change":
                probs = core.validate_address(ctx.organization, {**{f: getattr(x, f) for f in core.ADDRESS_FIELDS}, **prop})
                if probs:
                    raise DomainError(" ".join(probs), code="invalid_address", details={"address": probs})
            if kind == "ownership_change" and prop.get("ownership") not in dict(OWNERSHIP):
                raise DomainError("Choose the new ownership.", code="validation_error")
            if kind == "status_change" and prop.get("status") not in dict(Location.Status.choices):
                raise DomainError("Choose the new status.", code="validation_error")
            impact = core.closure_impact(ctx, x) if kind in ("address_change", "status_change") else {}
            req = core.submit_request(request, ctx, kind, location=x, reason=str(d.get("reason") or ""), proposed=prop, effective_on=d.get("effective_on") or None)
            req.impact = impact or req.impact
            req.save(update_fields=["impact", "updated_at"])
            return Response({"id": str(req.pk), "number": req.number, "impact": req.impact}, status=status.HTTP_201_CREATED)
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class BranchesView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("locations.branch.view")
        p = request.query_params
        qs = _scoped_branches(ctx)
        for f in ("status", "branch_type"):
            if v := p.get(f):
                qs = qs.filter(**{f: v})
        if v := p.get("city"):
            qs = qs.filter(location__city__iexact=v)
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(code__iexact=q) | Q(name__icontains=q) | Q(location__city__icontains=q) | Q(managers__user__full_name__icontains=q)).distinct()
        if p.get("export") == "csv":
            ctx.require("locations.location.export")
            record(request, "locations.branches.export", category="export", module="locations")
            return _csv([br_row(b) for b in qs[:20000]], "branches")
        return _page(self, qs, br_row)

    def post(self, request):
        return Response(br_row(core.propose_branch(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class BranchDetailView(FinView):
    def _get(self, pk):
        ctx = self.authz
        ctx.require("locations.branch.view")
        return core.get(_scoped_branches(ctx), pk)

    def get(self, request, pk, action=None):
        ctx, b = self.authz, self._get(pk)
        if action == "impact":
            return Response(core.closure_impact(ctx, b.location, b))
        if action:
            raise DomainError("Unknown view.", code="not_found", status_code=404)
        from apps.people.models import Employee

        lists = {c.kind: {"id": str(c.pk), "status": c.status, "items": c.items} for c in b.checklists.all()}
        out = {**br_row(b), "proposal": b.proposal, "capacity": b.capacity, "phone": b.phone, "email": b.email, "notes": b.notes, "status_reason": b.status_reason,
               "temp_closed_on": b.temp_closed_on, "reopen_planned_on": b.reopen_planned_on, "closed_on": b.closed_on,
               "relocated_from": b.relocated_from.code if b.relocated_from_id else None, "consolidated_into": b.consolidated_into.code if b.consolidated_into_id else None,
               "consolidated_from": [x.code for x in b.consolidated_from.all()], "readiness": core.readiness(b), "checklists": lists,
               "managers": [_mgr(m) for m in b.managers.select_related("user")], "services": [_svc(s) for s in b.services.select_related("branch", "partner")],
               "schedules": [_sched(s) for s in Schedule.objects.filter(location=b.location).select_related("branch")],
               "candidates": core.evaluate(b), "requests": [{"id": str(r.pk), "number": r.number, "kind": r.get_kind_display(), "status": r.status, "reason": r.reason,
                                                             "impact": r.impact, "at": r.created_at} for r in b.requests.all()[:20]],
               "timeline": [_event(e) for e in b.events.select_related("actor", "branch")[:80]],
               "location_detail": {"code": b.location.code, "name": b.location.name, "status": b.location.status, "city": b.location.city,
                                   "address": ", ".join(x for x in (b.location.address_line1, b.location.area, b.location.city) if x)}}
        if b.org_unit_id and (ctx.has("people.employee.view")):
            out["employees"] = Employee.objects.filter(org_unit=b.org_unit).count()
        return Response(out)

    def post(self, request, pk, action=None):
        ctx, b, d = self.authz, self._get(pk), request.data
        if action == "managers":
            return Response(_mgr(core.assign_manager(request, ctx, d, branch=b)), status=status.HTTP_201_CREATED)
        if action == "checklist":
            c = core.get(Checklist.objects.filter(branch=b), d.get("checklist_id"))
            return Response({"items": core.check_item(request, ctx, c, str(d.get("key")), str(d.get("status")), str(d.get("evidence") or "")).items})
        if action == "candidates":
            ctx.require("locations.branch.create")
            c = SiteCandidate.objects.create(organization=ctx.organization, branch=b, name=str(d.get("name") or "Candidate")[:150], address=str(d.get("address") or "")[:300],
                                             city=str(d.get("city") or "")[:80], scores={k: max(0, min(5, int(v))) for k, v in (d.get("scores") or {}).items()},
                                             cost_reference=str(d.get("cost_reference") or "")[:120], risks=str(d.get("risks") or "")[:300],
                                             expected_utilization_pct=d.get("expected_utilization_pct") or None)
            return Response({"id": str(c.pk)}, status=status.HTTP_201_CREATED)
        if action == "launch":
            r = core.request_launch(request, ctx, b)
            return Response({"number": r.number, "status": r.status}, status=status.HTTP_201_CREATED)
        if action in ("temporary_closure", "reopen", "permanent_closure", "relocation", "consolidation"):
            ctx.require("locations.branch.manage")
            allowed = {"temporary_closure": ("active",), "reopen": ("temporarily_closed", "suspended", "renovation"),
                       "permanent_closure": ("active", "temporarily_closed", "suspended", "consolidating"), "relocation": ("active", "temporarily_closed"),
                       "consolidation": ("active", "temporarily_closed")}[action]
            if b.status not in allowed:
                raise DomainError(f"Not possible while the branch is {b.get_status_display().lower()}.", code="invalid_state", status_code=409)
            prop = {}
            if action == "temporary_closure":
                prop["reopen_on"] = d.get("reopen_on") or None
            if action == "relocation":
                new = core.get(Location.objects.filter(organization=ctx.organization, status__in=core.LIVE), d.get("location_id"))
                if new.pk == b.location_id:
                    raise DomainError("Choose a different site.", code="validation_error")
                prop["location_id"] = str(new.pk)
            if action == "consolidation":
                into = core.get(Branch.objects.filter(organization=ctx.organization, status="active").exclude(pk=b.pk), d.get("into_branch_id"))
                prop["into_branch_id"] = str(into.pk)
            r = core.submit_request(request, ctx, action, branch=b, reason=str(d.get("reason") or ""), proposed=prop, effective_on=d.get("effective_on") or None)
            return Response({"number": r.number, "impact": r.impact}, status=status.HTTP_201_CREATED)
        if action == "archive":
            ctx.require("locations.branch.approve")
            if b.status not in ("closed", "decommissioning", "consolidating") or (b.checklists.filter(kind="closing").exclude(status="complete").exists()):
                raise DomainError("Archive only after closure and a complete closing checklist.", code="invalid_state", status_code=409)
            b.status = "archived"
            b.save(update_fields=["status", "updated_at"])
            core.emit(ctx.organization, "BranchArchived", f"{b.code} archived (history kept)", branch=b, actor=request.user)
            return Response(br_row(b))
        if action == "complete_closure":
            ctx.require("locations.branch.manage")
            if b.status != "decommissioning" or b.checklists.filter(kind="closing").exclude(status="complete").exists():
                raise DomainError("Finish the closing checklist first.", code="checklist_incomplete", status_code=409)
            b.status = "closed"
            b.save(update_fields=["status", "updated_at"])
            core.emit(ctx.organization, "BranchClosed", f"{b.code} closed", branch=b, actor=request.user)
            return Response(br_row(b))
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class RequestsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("locations.location.view")
        qs = LifecycleRequest.objects.filter(organization=ctx.organization).select_related("location", "branch", "requested_by", "decided_by")
        if st := request.query_params.get("status"):
            qs = qs.filter(status=st)
        return _page(self, qs, lambda r: {"id": str(r.pk), "number": r.number, "kind": r.kind, "kind_label": r.get_kind_display(), "status": r.status,
                                          "location": r.location.code if r.location_id else None, "branch": r.branch.code if r.branch_id else None, "reason": r.reason,
                                          "proposed": r.proposed, "impact": r.impact, "requested_by": _name(r.requested_by), "decided_by": _name(r.decided_by),
                                          "approval_id": str(r.approval_id) if r.approval_id else None, "at": r.created_at})


class ComplianceView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("locations.compliance.view")
        days = int(request.query_params.get("days") or 90)
        rows = [r for r in core.expiring(ctx.organization, days) if not r["restricted"] or ctx.has("locations.security.view")]
        pending = ComplianceItem.objects.filter(organization=ctx.organization, status="recorded").select_related("location", "recorded_by")
        return Response({"expiring": rows, "to_review": [{**_comp(ctx, c), "location": c.location.code} for c in pending[:200]]})

    def post(self, request, pk, action):
        ctx = self.authz
        c = core.get(ComplianceItem.objects.filter(organization=ctx.organization), pk)
        if action not in ("verify", "reject"):
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        return Response(_comp(ctx, core.review_compliance(request, ctx, c, action == "verify", str(request.data.get("note") or ""))))


class QualityView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("locations.location.edit")
        dups = DuplicateLocation.objects.filter(organization=ctx.organization, status="open").select_related("keep", "duplicate")
        return Response({"rows": core.data_quality(ctx.organization),
                         "duplicates": [{"id": str(x.pk), "keep": {"id": str(x.keep_id), "code": x.keep.code, "name": x.keep.name, "city": x.keep.city},
                                         "duplicate": {"id": str(x.duplicate_id), "code": x.duplicate.code, "name": x.duplicate.name, "city": x.duplicate.city},
                                         "reasons": x.reasons} for x in dups[:200]]})

    def post(self, request, pk=None, action=None):
        ctx = self.authz
        if pk is None:
            ctx.require("locations.location.edit")
            return Response({"found": core.detect_duplicates(ctx.organization), "linked": core.link_existing(ctx.organization) if request.data.get("link_existing") else None})
        dup = core.get(DuplicateLocation.objects.filter(organization=ctx.organization), pk)
        if action == "merge":
            return Response(loc_row(core.merge(request, ctx, dup, request.data.get("keep_id") or dup.keep_id)))
        if action == "not-duplicate":
            ctx.require("locations.location.edit")
            dup.status, dup.reviewed_by = "not_duplicate", request.user
            dup.save(update_fields=["status", "reviewed_by", "updated_at"])
            return Response({"status": dup.status})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class NetworkView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("locations.location.view")
        return Response({"tree": core.network(ctx)})


class CoverageView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("locations.coverage.view")
        if svc := request.query_params.get("service"):
            loc = core.get(_scoped_locs(ctx), request.query_params.get("location"))
            return Response(core.serviceability(loc, svc, postal_code=request.query_params.get("postal_code", ""), city=request.query_params.get("city", "")))
        return Response(core.coverage(ctx))


class AnalyticsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("locations.analytics.view")
        org = ctx.organization
        since = timezone.now() - timedelta(days=365)
        ev = LocationEvent.objects.filter(organization=org, created_at__gte=since)
        locs, brs = _scoped_locs(ctx), _scoped_branches(ctx)
        return Response({
            "locations_by_type": list(locs.values("location_type__name").annotate(n=Count("pk")).order_by("-n")),
            "locations_by_city": list(locs.exclude(status="archived").values("city").annotate(n=Count("pk")).order_by("-n")[:20]),
            "branches_by_status": list(brs.values("status").annotate(n=Count("pk"))),
            "branches_by_city": list(brs.values("location__city").annotate(n=Count("pk")).order_by("-n")[:20]),
            "openings_12m": ev.filter(kind="BranchOpened").count(), "closures_12m": ev.filter(kind="BranchClosed").count(),
            "relocations_12m": ev.filter(kind="BranchRelocated").count(), "services_enabled": LocationService.objects.filter(organization=org, is_active=True).count(),
            "blackouts_30d": Blackout.objects.filter(organization=org, starts_at__gte=timezone.now() - timedelta(days=30)).count(),
            "coverage": core.coverage(ctx), "data_quality": core.data_quality(org),
            "note": "Operational and network figures only. Financial results per location come from Finance."})


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("locations.settings.view")
        pol = core.policy(ctx.organization)
        return Response({"types": [{"id": str(t.pk), "key": t.key, "name": t.name, "category": t.category, "active": t.is_active}
                                   for t in LocationType.objects.filter(organization=ctx.organization)],
                         "geo_areas": [{"id": str(g.pk), "code": g.code, "name": g.name, "level": g.level, "parent": g.parent.name if g.parent_id else None,
                                        "postal_prefixes": g.postal_prefixes} for g in GeoArea.objects.filter(organization=ctx.organization).select_related("parent")],
                         "holidays": [{"id": str(h.pk), "date": h.date, "name": h.name, "scope": h.scope, "state": h.state}
                                      for h in Holiday.objects.filter(organization=ctx.organization, location__isnull=True, date__gte=timezone.localdate())[:100]],
                         "evaluation_weights": pol.evaluation_weights, "duplicate_radius_m": pol.duplicate_radius_m, "expiry_alert_days": pol.expiry_alert_days,
                         "readiness_template": pol.readiness_template, "closing_template": pol.closing_template})

    def post(self, request):
        ctx, d = self.authz, request.data
        ctx.require("locations.settings.configure")
        what = d.get("what")
        if what == "type":
            t, _ = LocationType.objects.update_or_create(organization=ctx.organization, key=str(d.get("key"))[:40], defaults={
                "name": str(d.get("name") or d.get("key"))[:80], "category": d.get("category") or "other", "is_active": d.get("active", True) is not False})
            return Response({"id": str(t.pk)})
        if what == "geo":
            if d.get("level") not in dict(GeoArea._meta.get_field("level").choices) or not d.get("code") or not d.get("name"):
                raise DomainError("Level, code and name are required.", code="validation_error")
            g, _ = GeoArea.objects.update_or_create(organization=ctx.organization, code=str(d["code"]).upper()[:30], defaults={
                "level": d["level"], "name": str(d["name"])[:120], "parent_id": d.get("parent_id") or None, "postal_prefixes": d.get("postal_prefixes") or []})
            return Response({"id": str(g.pk)})
        if what == "holiday":
            if d.get("scope") not in ("country", "state", "company") or not d.get("date"):
                raise DomainError("Scope and date are required.", code="validation_error")
            h = Holiday.objects.create(organization=ctx.organization, date=d["date"], name=str(d.get("name") or "Holiday")[:120], scope=d["scope"],
                                       state=str(d.get("state") or "")[:80])
            return Response({"id": str(h.pk)})
        if what == "policy":
            pol = core.policy(ctx.organization)
            if "evaluation_weights" in d:
                pol.evaluation_weights = {str(k): max(0, int(v)) for k, v in (d["evaluation_weights"] or {}).items()}
            if "duplicate_radius_m" in d:
                pol.duplicate_radius_m = max(5, int(d["duplicate_radius_m"]))
            pol.save()
            record(request, "locations.settings.changed", category="configuration", module="locations", new={k: str(v) for k, v in d.items()})
            return Response({"ok": True})
        raise DomainError("Unknown setting.", code="validation_error")

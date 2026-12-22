"""Locations & Branches services: stable codes, validation (postal code / coordinates / hours), geocoding through the
platform geo service, duplicates and controlled merge, linking existing warehouses / supply nodes / org-unit branches,
lifecycle requests through the approval engine (someone else approves), readiness, serviceability, closure impact,
manager assignments with history, compliance with separation of duties, data quality and the network view."""

from __future__ import annotations

import math
import re
from datetime import date as Date
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.workflows import engine
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from .models import (OWNERSHIP, Blackout, Branch, Checklist, ComplianceItem, DuplicateLocation, GeoArea, Holiday, LifecycleRequest, Location, LocationEvent,
                     LocationPolicy, LocationService, LocationType, ManagerAssignment, Schedule)

EVENTS: list = []  # subscribers(event, payload): LocationCreated, BranchOpened, ServiceEnabled, OperatingHoursChanged …
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
ADDRESS_FIELDS = ("address_line1", "address_line2", "landmark", "area", "city", "district", "state", "country", "postal_code", "latitude", "longitude")
LIVE = ("active", "restricted")


def get(qs, pk):
    obj = qs.filter(pk=pk).first()
    if obj is None:
        raise DomainError("Not found.", code="not_found", status_code=404)
    return obj


def policy(org) -> LocationPolicy:
    from .defaults import CLOSING, EVALUATION, READINESS

    p, created = LocationPolicy.objects.get_or_create(organization=org)
    if created or not p.readiness_template:
        p.evaluation_weights = p.evaluation_weights or EVALUATION
        p.readiness_template, p.closing_template = READINESS, CLOSING
        p.expiry_alert_days = p.expiry_alert_days or [90, 60, 30, 7]
        p.save()
    return p


def emit(org, kind, summary, *, location=None, branch=None, actor=None, old=None, new=None):
    e = LocationEvent.objects.create(organization=org, location=location or (branch.location if branch else None), branch=branch, kind=kind, summary=summary[:300],
                                     old=old or {}, new=new or {}, actor=actor)
    for fn in EVENTS:
        try:
            fn(kind, {"location": str(e.location_id) if e.location_id else None, "branch": str(branch.pk) if branch else None})
        except Exception:
            pass
    return e


def scoped(ctx, qs, code="locations.location.view"):
    return qs.filter(ctx.scope(code).q(unit="org_unit", owner="owner"))


def _city_code(city: str) -> str:
    letters = re.sub(r"[^A-Za-z]", "", city or "").upper()
    return (letters[:3] or "GEN")


def next_code(org, kind: str, city: str) -> str:
    cc = _city_code(city)
    key = f"{'loc' if kind == 'location' else 'br'}-{cc}"
    ledger.SERIES.setdefault(key, f"{'LOC' if kind == 'location' else 'BR'}-{cc}-")
    return ledger.next_number(org, key)


# ---------------------------------------------------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------------------------------------------------
def validate_address(org, d: dict) -> list[str]:
    """Returns problems (empty = valid). Structured address only; postal code checked against the geographic master."""
    out = []
    pc = str(d.get("postal_code") or "").strip()
    country = str(d.get("country") or "IN").upper()
    if country == "IN" and pc and not re.fullmatch(r"[1-9]\d{5}", pc):
        out.append("Postal code must be a 6-digit Indian PIN code.")
    lat, lng = d.get("latitude"), d.get("longitude")
    if (lat in (None, "")) != (lng in (None, "")):
        out.append("Give both latitude and longitude, or neither.")
    if lat not in (None, ""):
        try:
            la, lo = float(lat), float(lng)
            if not (-90 <= la <= 90 and -180 <= lo <= 180):
                out.append("Coordinates are out of range.")
            elif country == "IN" and not (6 <= la <= 37.5 and 68 <= lo <= 97.5):
                out.append("Coordinates are outside India.")
        except (TypeError, ValueError):
            out.append("Coordinates must be numbers.")
    if d.get("geo_area_id"):
        ga = GeoArea.objects.filter(organization=org, pk=d["geo_area_id"]).first()
        if ga is None:
            out.append("Unknown geographic area.")
        elif pc and ga.postal_prefixes and not any(pc.startswith(p) for p in ga.postal_prefixes):
            out.append(f"PIN {pc} doesn't belong to {ga.name}.")
        elif d.get("state"):
            codes = [x for x in ga.path.strip("/").split("/") if x]
            st = GeoArea.objects.filter(organization=org, code__in=codes, level="state").first()
            if st and st.name.lower() != str(d["state"]).strip().lower():
                out.append(f"{ga.name} is in {st.name}, not {d['state']}.")
    if not str(d.get("city") or "").strip():
        out.append("City is required.")
    return out


def validate_weekly(weekly: dict) -> None:
    if not isinstance(weekly, dict):
        raise DomainError("Hours must be a weekly table.", code="validation_error")
    for day, spans in weekly.items():
        if day not in DAYS or not isinstance(spans, list):
            raise DomainError(f"Unknown day “{day}”.", code="validation_error")
        last = None
        for span in spans:
            if not (isinstance(span, (list, tuple)) and len(span) == 2 and all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(x)) for x in span)):
                raise DomainError(f"{day}: use HH:MM–HH:MM.", code="validation_error")
            if span[0] >= span[1]:
                raise DomainError(f"{day}: closing must be after opening.", code="validation_error")
            if last and span[0] < last:
                raise DomainError(f"{day}: time ranges overlap.", code="validation_error")
            last = span[1]


def haversine_m(a_lat, a_lng, b_lat, b_lng) -> float:
    r = 6371000
    p1, p2 = math.radians(float(a_lat)), math.radians(float(b_lat))
    dp, dl = p2 - p1, math.radians(float(b_lng) - float(a_lng))
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def duplicates(org, d: dict, exclude=None) -> list[dict]:
    """Possible duplicates by address, coordinates, name, phone (same organization, same type). Review only — never merged."""
    radius = policy(org).duplicate_radius_m
    qs = Location.objects.filter(organization=org).exclude(status="archived").exclude(merged_into__isnull=False)
    if exclude:
        qs = qs.exclude(pk=exclude)
    name, phone, pc, addr = _norm(d.get("name")), _norm(d.get("phone")), str(d.get("postal_code") or ""), _norm(d.get("address_line1"))
    cand = qs.filter(Q(city__iexact=d.get("city") or "") | Q(postal_code=pc) | Q(phone=d.get("phone") or "~"))[:500]
    out = []
    for o in cand:
        why = []
        if name and _norm(o.name) == name:
            why.append("same name")
        if phone and _norm(o.phone) == phone:
            why.append("same phone")
        if addr and pc and _norm(o.address_line1) == addr and o.postal_code == pc:
            why.append("same address")
        if d.get("latitude") not in (None, "") and o.latitude is not None:
            dist = haversine_m(d["latitude"], d["longitude"], o.latitude, o.longitude)
            if dist <= radius:
                why.append(f"{int(dist)} m apart")
        if why and (d.get("location_type_id") in (None, "", str(o.location_type_id)) or len(why) > 1):
            out.append({"id": str(o.pk), "code": o.code, "name": o.name, "why": why})
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Locations
# ---------------------------------------------------------------------------------------------------------------------
LOC_FIELDS = ("name", "display_name", "landmark", "area", "district", "state", "city", "address_line1", "address_line2", "postal_code", "phone", "email",
              "timezone", "locale", "notes", "profit_center", "closure_plan")


def create_location(request, ctx, d: dict) -> Location:
    ctx.require("locations.location.create")
    if not str(d.get("name") or "").strip():
        raise DomainError("Name the location.", code="validation_error", details={"name": ["Required."]})
    lt = get(LocationType.objects.filter(organization=ctx.organization, is_active=True), d.get("location_type_id"))
    if d.get("ownership") not in dict(OWNERSHIP):
        raise DomainError("Say who owns / operates it — a location is not automatically Click's.", code="validation_error", details={"ownership": ["Required."]})
    if d["ownership"].startswith("partner") and not (d.get("operator_partner_id") or d.get("operator_org_id")):
        raise DomainError("Name the partner who owns / operates it.", code="validation_error", details={"operatorPartnerId": ["Required."]})
    problems = validate_address(ctx.organization, d)
    if problems:
        raise DomainError(" ".join(problems), code="invalid_address", details={"address": problems})
    dups = duplicates(ctx.organization, d)
    if dups and not d.get("confirm_not_duplicate"):
        raise DomainError("This place may already exist.", code="possible_duplicate", status_code=409, details={"duplicates": dups})
    if d.get("is_temporary") and not d.get("temporary_until"):
        raise DomainError("A temporary site needs an end date.", code="validation_error", details={"temporaryUntil": ["Required."]})
    vals = {f: str(d.get(f) or "")[:300] for f in LOC_FIELDS if f in d}
    with transaction.atomic():
        loc = Location.objects.create(organization=ctx.organization, code=next_code(ctx.organization, "location", d.get("city")), location_type=lt,
                                      ownership=d["ownership"], operator_partner_id=d.get("operator_partner_id") or None, operator_org_id=d.get("operator_org_id") or None,
                                      latitude=d.get("latitude") or None, longitude=d.get("longitude") or None, country=str(d.get("country") or "IN")[:2].upper(),
                                      geo_area_id=d.get("geo_area_id") or None, parent_id=d.get("parent_id") or None,
                                      business_unit_id=d.get("business_unit_id") or None, org_unit_id=d.get("org_unit_id") or (ctx.employee.org_unit_id if ctx.employee else None),
                                      owner_id=d.get("owner_id") or request.user.pk, capabilities=d.get("capabilities") or lt.default_capabilities,
                                      accessibility=d.get("accessibility") or {}, capacity=d.get("capacity") or {}, is_temporary=bool(d.get("is_temporary")),
                                      temporary_until=d.get("temporary_until") or None, created_by=request.user, status="pending_approval",
                                      cost_center_id=d.get("cost_center_id") or None, **vals)
        req = submit_request(request, ctx, "location_approval", location=loc, reason=str(d.get("reason") or f"New {lt.name.lower()}"), proposed={"code": loc.code})
        loc.approval = req.approval
        loc.save(update_fields=["approval", "updated_at"])
    emit(ctx.organization, "LocationCreated", f"{loc.code} created ({lt.name}, {loc.get_ownership_display()})", location=loc, actor=request.user)
    record(request, "locations.location.created", category="data", module="locations", resource=loc, new={"code": loc.code, "ownership": loc.ownership})
    return loc


def update_location(request, ctx, loc: Location, d: dict) -> Location:
    """Non-controlled fields change directly (versioned in the timeline). Address, ownership, coverage and status go
    through a change request instead."""
    ctx.require("locations.location.edit")
    controlled = [f for f in (*ADDRESS_FIELDS, "ownership", "operator_partner_id", "service_radius_km", "service_postcodes", "service_cities", "service_polygon",
                              "status") if f in d]
    if controlled:
        raise DomainError(f"{', '.join(controlled)} change through a change request (approved by someone else).", code="change_request_required", status_code=409)
    old = {}
    for f in ("name", "display_name", "phone", "email", "timezone", "locale", "notes", "profit_center", "closure_plan", "landmark"):
        if f in d and getattr(loc, f) != d[f]:
            old[f] = getattr(loc, f)
            setattr(loc, f, str(d[f] or "")[:300])
    for f in ("capabilities", "accessibility", "capacity", "contacts"):
        if f in d:
            old[f] = getattr(loc, f)
            setattr(loc, f, d[f] or ({} if f != "capabilities" else []))
    if "safety" in d:
        ctx.require("locations.security.view")
        old["safety"], loc.safety = "(restricted)", d["safety"] or {}
    for f in ("cost_center_id", "owner_id", "responsible_team_id", "business_unit_id", "parent_id"):
        if f in d:
            old[f] = str(getattr(loc, f) or "")
            setattr(loc, f, d[f] or None)
    if not old:
        return loc
    loc.version += 1
    loc.save()
    emit(ctx.organization, "LocationUpdated", f"Updated: {', '.join(old)}", location=loc, actor=request.user, old={k: str(v) for k, v in old.items()},
         new={k: str(d.get(k)) for k in old})
    record(request, "locations.location.changed", category="data", module="locations", resource=loc, old={k: str(v) for k, v in old.items()})
    return loc


# ---------------------------------------------------------------------------------------------------------------------
# Lifecycle requests — someone other than the requester approves; applying is automatic on approval
# ---------------------------------------------------------------------------------------------------------------------
POLICY_FOR = {"location_approval": "locations.location", "branch_proposal": "locations.branch", "launch": "locations.launch",
              "temporary_closure": "locations.closure", "reopen": "locations.closure", "permanent_closure": "locations.closure",
              "relocation": "locations.change", "consolidation": "locations.change", "address_change": "locations.change",
              "ownership_change": "locations.change", "coverage_change": "locations.change", "status_change": "locations.change"}


def submit_request(request, ctx, kind, *, location=None, branch=None, reason="", proposed=None, effective_on=None) -> LifecycleRequest:
    if not reason.strip():
        raise DomainError("Give the reason.", code="validation_error", details={"reason": ["Required."]})
    target = branch or location
    open_ = LifecycleRequest.objects.filter(organization=ctx.organization, kind=kind, location=location, branch=branch, status="pending").first()
    if open_:
        raise DomainError(f"{open_.number} is already waiting for approval.", code="duplicate_request", status_code=409)
    req = LifecycleRequest.objects.create(organization=ctx.organization, number=ledger.next_number(ctx.organization, "location_request"), kind=kind,
                                          location=location or (branch.location if branch else None), branch=branch, proposed=proposed or {},
                                          reason=reason[:5000], effective_on=effective_on, requested_by=request.user)
    if kind in ("permanent_closure", "relocation", "consolidation") and (branch or location):
        req.impact = closure_impact(ctx, req.location, branch)
    if kind == "address_change":
        req.previous = {f: str(getattr(location, f) or "") for f in ADDRESS_FIELDS}
    req.approval = engine.submit(request, POLICY_FOR[kind], title=f"{req.get_kind_display()}: {target}", description=reason[:300],
                                 org_unit=(branch.org_unit if branch and branch.org_unit_id else (req.location.org_unit if req.location else None)),
                                 resource_type="locations.request", resource_id=str(req.pk))
    req.save(update_fields=["approval", "impact", "previous", "updated_at"])
    record(request, "locations.request.submitted", category="data", module="locations", resource=req, new={"kind": kind, "number": req.number})
    return req


def _decider(req):
    step = req.steps.filter(status="approved").order_by("-sequence").first()
    return step.decided_by if step else None


def _decided(approval, outcome):
    req = LifecycleRequest.objects.filter(pk=approval.resource_id).select_related("location", "branch").first()
    if req is None or req.status != "pending":
        return
    req.decided_by = _decider(approval)
    if outcome != "approved":
        req.status = "rejected"
        req.save(update_fields=["status", "decided_by", "updated_at"])
        if req.kind == "location_approval" and req.location and req.location.status == "pending_approval":
            req.location.status = "planned"
            req.location.save(update_fields=["status", "updated_at"])
        if req.requested_by:
            notify(req.requested_by, "locations.request", f"{req.number} {req.get_kind_display().lower()} rejected", link="/locations/requests", module="locations")
        return
    with transaction.atomic():
        req.status = "approved"
        apply_request(req)
        req.status, req.applied_at = "applied", timezone.now()
        req.save(update_fields=["status", "decided_by", "applied_at", "updated_at"])
    if req.requested_by:
        notify(req.requested_by, "locations.request", f"{req.number} {req.get_kind_display().lower()} approved", link="/locations/requests", module="locations")


for _key in set(POLICY_FOR.values()):
    on_decision(_key)(_decided)


def apply_request(req: LifecycleRequest):
    org, loc, br, p, who = req.organization, req.location, req.branch, req.proposed, req.decided_by
    today = timezone.localdate()
    if req.kind == "location_approval":
        loc.status, loc.approved_by, loc.effective_from = "active", who, loc.effective_from or today
        loc.save(update_fields=["status", "approved_by", "effective_from", "updated_at"])
        emit(org, "LocationApproved", f"{loc.code} approved and active", location=loc, actor=who)
    elif req.kind == "branch_proposal":
        br.status, br.lifecycle_stage = "under_setup", "setup"
        br.save(update_fields=["status", "lifecycle_stage", "updated_at"])
        ensure_checklist(br, "readiness")
        emit(org, "BranchApproved", f"{br.code} proposal approved — setup begins", branch=br, actor=who)
    elif req.kind == "launch":
        br.status, br.lifecycle_stage, br.opened_at, br.opened_by = "active", "active", timezone.now(), who
        br.customer_status = "open" if br.branch_type in ("retail", "service", "pickup", "popup", "regional") else "na"
        br.operational_status, br.commercial_status = "operating", "selling" if br.customer_status == "open" else "not_selling"
        br.save()
        if br.org_unit_id and not br.org_unit.is_active:
            br.org_unit.is_active = True
            br.org_unit.save(update_fields=["is_active"])
        emit(org, "BranchOpened", f"{br.code} opened", branch=br, actor=who, new={"readiness": p.get("readiness")})
    elif req.kind == "temporary_closure":
        br.status, br.temp_closed_on, br.reopen_planned_on = "temporarily_closed", req.effective_on or today, p.get("reopen_on") or None
        br.customer_status, br.operational_status, br.status_reason = "closed", "down", req.reason[:300]
        br.save()
        emit(org, "BranchClosed", f"{br.code} temporarily closed", branch=br, actor=who, new={"until": str(br.reopen_planned_on)})
    elif req.kind == "reopen":
        br.status, br.temp_closed_on, br.reopen_planned_on, br.status_reason = "active", None, None, ""
        br.customer_status = "open" if br.branch_type != "office" else "na"
        br.operational_status = "operating"
        br.save()
        emit(org, "BranchReopened", f"{br.code} reopened", branch=br, actor=who)
    elif req.kind == "permanent_closure":
        br.status, br.closed_on, br.customer_status, br.operational_status, br.commercial_status = "decommissioning", req.effective_on or today, "closed", "down", "not_selling"
        br.lifecycle_stage = "closure"
        br.save()
        LocationService.objects.filter(branch=br).update(is_active=False, ends_on=br.closed_on)
        ensure_checklist(br, "closing")
        emit(org, "BranchClosed", f"{br.code} closing — closing checklist started (each module owns its step)", branch=br, actor=who)
    elif req.kind == "relocation":
        new_loc = Location.objects.get(pk=p["location_id"])
        old_loc = br.location
        br.relocated_from, br.location, br.status = old_loc, new_loc, "relocating"
        br.save()
        ensure_checklist(br, "relocation")
        emit(org, "BranchRelocated", f"{br.code}: {old_loc.code} → {new_loc.code} (history keeps the old site)", branch=br, actor=who,
             old={"location": old_loc.code}, new={"location": new_loc.code})
    elif req.kind == "consolidation":
        target = Branch.objects.get(pk=p["into_branch_id"])
        br.consolidated_into, br.status, br.closed_on = target, "consolidating", req.effective_on or today
        br.save()
        emit(org, "BranchConsolidated", f"{br.code} consolidated into {target.code} (identity preserved)", branch=br, actor=who)
    elif req.kind == "address_change":
        old = {f: str(getattr(loc, f) or "") for f in ADDRESS_FIELDS}
        for f in ADDRESS_FIELDS:
            if f in p:
                setattr(loc, f, p[f] if p[f] not in ("",) else (None if f in ("latitude", "longitude") else ""))
        loc.version += 1
        loc.save()
        emit(org, "LocationUpdated", "Address changed (approved)", location=loc, actor=who, old=old, new={f: str(p[f]) for f in p if f in ADDRESS_FIELDS})
    elif req.kind == "ownership_change":
        old = {"ownership": loc.ownership, "operator_partner": str(loc.operator_partner_id or "")}
        loc.ownership, loc.operator_partner_id, loc.operator_org_id = p["ownership"], p.get("operator_partner_id") or None, p.get("operator_org_id") or None
        loc.version += 1
        loc.save()
        emit(org, "LocationUpdated", f"Ownership → {loc.get_ownership_display()}", location=loc, actor=who, old=old, new={"ownership": loc.ownership})
    elif req.kind == "coverage_change":
        old = {f: getattr(loc, f) for f in ("service_radius_km", "service_postcodes", "service_cities", "service_polygon")}
        for f in old:
            if f in p:
                setattr(loc, f, p[f])
        loc.version += 1
        loc.save()
        emit(org, "CoverageChanged", "Service coverage changed", location=loc, actor=who, old={k: str(v) for k, v in old.items()}, new={k: str(p.get(k)) for k in old})
    elif req.kind == "status_change":
        old = loc.status
        loc.status, loc.status_reason = p["status"], req.reason[:300]
        if p["status"] in ("closed", "decommissioned"):
            loc.closed_on = req.effective_on or today
        loc.save()
        kind = {"active": "LocationActivated", "closed": "LocationClosed", "restricted": "LocationSuspended", "unavailable": "LocationSuspended"}.get(p["status"], "LocationUpdated")
        emit(org, kind, f"Status {old} → {loc.status}", location=loc, actor=who, old={"status": old}, new={"status": loc.status})


# ---------------------------------------------------------------------------------------------------------------------
# Branches
# ---------------------------------------------------------------------------------------------------------------------
def propose_branch(request, ctx, d: dict) -> Branch:
    ctx.require("locations.branch.create")
    if not str(d.get("name") or "").strip():
        raise DomainError("Name the branch.", code="validation_error", details={"name": ["Required."]})
    loc = get(Location.objects.filter(organization=ctx.organization), d.get("location_id"))
    if loc.status in ("closed", "decommissioned", "archived"):
        raise DomainError("That location is closed; it can't take new branches.", code="closed_location", status_code=409)
    if d.get("branch_type") not in dict(Branch._meta.get_field("branch_type").choices):
        raise DomainError("Choose the branch type.", code="validation_error")
    if d.get("branch_type") == "popup" and not d.get("temporary_until"):
        raise DomainError("A pop-up branch needs an end date.", code="validation_error", details={"temporaryUntil": ["Required."]})
    proposal = {k: d.get(k) for k in ("purpose", "target_area", "expected_demand", "required_services", "required_capacity", "staff_reference", "equipment_reference",
                                      "inventory_reference", "investment_reference", "operating_model", "partner_involvement", "risks", "justification") if d.get(k)}
    if not proposal.get("justification"):
        raise DomainError("Give the business justification.", code="validation_error", details={"justification": ["Required."]})
    with transaction.atomic():
        br = Branch.objects.create(organization=ctx.organization, code=next_code(ctx.organization, "branch", loc.city), name=str(d["name"])[:150], location=loc,
                                   branch_type=d["branch_type"], business_unit_id=d.get("business_unit_id") or loc.business_unit_id, org_unit_id=d.get("org_unit_id") or None,
                                   is_temporary=d["branch_type"] == "popup", temporary_until=d.get("temporary_until") or None, proposal=proposal,
                                   expected_launch=d.get("expected_launch") or None, capacity=d.get("capacity") or {}, created_by=request.user)
        submit_request(request, ctx, "branch_proposal", branch=br, reason=proposal["justification"])
    emit(ctx.organization, "BranchCreated", f"{br.code} proposed at {loc.code}", branch=br, actor=request.user)
    return br


def ensure_checklist(br: Branch, kind: str) -> Checklist:
    c = Checklist.objects.filter(branch=br, kind=kind).first()
    if c:
        return c
    pol = policy(br.organization)
    tpl = pol.closing_template if kind == "closing" else pol.readiness_template
    if kind == "relocation":
        tpl = [{"key": k, "category": "Relocation", "label": label, "owner_module": m, "required": True} for k, label, m in (
            ("new_site_ready", "New site ready", "locations"), ("customer_comm", "Customers informed", "marketing"), ("cutover", "Cutover done", "operations"),
            ("inventory_moved", "Stock transferred", "inventory"), ("old_site_closed", "Old site closure", "locations"))]
    items = [{**i, "status": "pending", "evidence": "", "by": None, "at": None} for i in tpl]
    return Checklist.objects.create(organization=br.organization, branch=br, location=br.location, kind=kind, items=items)


def check_item(request, ctx, c: Checklist, key: str, status: str, evidence: str) -> Checklist:
    ctx.require("locations.branch.manage")
    if status not in ("done", "na", "failed", "pending"):
        raise DomainError("Unknown status.", code="validation_error")
    item = next((i for i in c.items if i["key"] == key), None)
    if item is None:
        raise DomainError("Unknown item.", code="not_found", status_code=404)
    if status == "done" and item.get("required") and not evidence.strip():
        raise DomainError("Required items need evidence (a note, photo or document reference).", code="evidence_required", details={"evidence": ["Required."]})
    if status == "na" and item.get("required"):
        raise DomainError("A required item can't be marked not applicable.", code="validation_error")
    item.update(status=status, evidence=evidence[:500], by=str(request.user), at=timezone.now().isoformat())
    c.status = "complete" if all(i["status"] in ("done", "na") for i in c.items if i.get("required")) else "open"
    c.save(update_fields=["items", "status", "updated_at"])
    return c


def readiness(br: Branch) -> dict:
    c = Checklist.objects.filter(branch=br, kind="readiness").first()
    cats = {}
    for i in (c.items if c else []):
        k = cats.setdefault(i["category"], {"done": 0, "total": 0, "failed": 0})
        if i.get("required"):
            k["total"] += 1
            k["done"] += i["status"] in ("done", "na")
            k["failed"] += i["status"] == "failed"
    scores = {k: round(v["done"] * 100 / v["total"]) if v["total"] else 100 for k, v in cats.items()}
    overall = round(sum(scores.values()) / len(scores)) if scores else 0
    failed = sum(v["failed"] for v in cats.values())
    approved = LifecycleRequest.objects.filter(branch=br, kind="launch", status="applied").exists()
    level = "approved_for_launch" if approved else "ready" if overall == 100 and not failed else "ready_with_conditions" if overall >= 85 and not failed \
        else "at_risk" if overall >= 50 else "not_ready"
    mgr = current_managers(branch=br)
    blockers = [] if mgr else ["No branch manager assigned"]
    if not LocationService.objects.filter(branch=br).exists() and br.branch_type != "office":
        blockers.append("No services configured")
    if not Schedule.objects.filter(location=br.location).exists():
        blockers.append("No operating hours")
    return {"categories": scores, "overall": overall, "level": level, "failed_items": failed, "blockers": blockers, "checklist_id": str(c.pk) if c else None}


def request_launch(request, ctx, br: Branch) -> LifecycleRequest:
    ctx.require("locations.branch.manage")
    if br.status not in ("under_setup", "ready"):
        raise DomainError("Only a branch in setup can be launched.", code="invalid_state", status_code=409)
    r = readiness(br)
    if r["level"] not in ("ready", "ready_with_conditions") or r["blockers"]:
        raise DomainError("The branch isn't ready: " + "; ".join(r["blockers"] or [f"readiness {r['overall']}% ({r['level']})"]), code="not_ready",
                          status_code=409, details=r)
    br.status = "ready"
    br.save(update_fields=["status", "updated_at"])
    return submit_request(request, ctx, "launch", branch=br, reason=f"Readiness {r['overall']}% — {r['level']}", proposed={"readiness": r})


# ---------------------------------------------------------------------------------------------------------------------
# Managers, services, hours
# ---------------------------------------------------------------------------------------------------------------------
def current_managers(*, branch=None, location=None, on: Date | None = None):
    on = on or timezone.localdate()
    qs = ManagerAssignment.objects.filter(starts_on__lte=on).filter(Q(ends_on__isnull=True) | Q(ends_on__gte=on))
    qs = qs.filter(branch=branch) if branch else qs.filter(location=location, branch__isnull=True)
    return list(qs.select_related("user"))


def assign_manager(request, ctx, d: dict, *, branch=None, location=None) -> ManagerAssignment:
    ctx.require("locations.branch.manage" if branch else "locations.location.edit")
    from apps.users.models import User

    user = User.objects.filter(pk=d.get("user_id"), os_account__organization=ctx.organization).first()
    if user is None:
        raise DomainError("Choose a Business OS user (HR remains the employee record).", code="validation_error", details={"userId": ["Not found."]})
    role, kind = d.get("role") or "branch_manager", d.get("kind") or "primary"
    if role not in dict(ManagerAssignment.ROLES) or kind not in ("primary", "acting", "backup"):
        raise DomainError("Unknown role.", code="validation_error")
    start = Date.fromisoformat(str(d.get("starts_on") or timezone.localdate().isoformat()))
    end = Date.fromisoformat(str(d["ends_on"])) if d.get("ends_on") else None
    if kind == "acting" and end is None:
        raise DomainError("An acting assignment needs an end date (it expires automatically).", code="validation_error", details={"endsOn": ["Required."]})
    if end and end < start:
        raise DomainError("End must be after start.", code="validation_error")
    holder = branch.location if branch else location
    if holder.status in ("closed", "decommissioned", "archived") or (branch and branch.status in ("closed", "archived")):
        raise DomainError("A closed place can't take new assignments.", code="closed_location", status_code=409)
    with transaction.atomic():
        if kind == "primary":
            prev = ManagerAssignment.objects.filter(branch=branch, location=None if branch else location, role=role, kind="primary", ends_on__isnull=True)
            olds = [str(m.user) for m in prev]
            prev.update(ends_on=start - timedelta(days=1) if start > timezone.localdate() else timezone.localdate())
        else:
            olds = []
        m = ManagerAssignment.objects.create(organization=ctx.organization, branch=branch, location=None if branch else location, user=user, role=role, kind=kind,
                                             starts_on=start, ends_on=end, reason=str(d.get("reason") or "")[:300], assigned_by=request.user)
    emit(ctx.organization, "ManagerChanged", f"{m.get_kind_display()} {m.get_role_display().lower()}: {user}", location=location, branch=branch, actor=request.user,
         old={"previous": olds}, new={"user": str(user), "until": str(end or "")})
    notify(user, "locations.manager", f"You are {m.get_kind_display().lower()} {m.get_role_display().lower()} of {branch or location}", link="/locations", module="locations")
    return m


def set_service(request, ctx, loc: Location, d: dict) -> LocationService:
    ctx.require("locations.service.manage")
    svc = d.get("service")
    if svc not in dict(LocationService.SERVICES):
        raise DomainError("Unknown service.", code="validation_error")
    active = bool(d.get("is_active"))
    if active and loc.status not in LIVE:
        raise DomainError("Services can only be enabled at an active location.", code="inactive_location", status_code=409)
    s, created = LocationService.objects.get_or_create(organization=ctx.organization, location=loc, service=svc)
    was = s.is_active
    for f in ("capacity", "service_area", "required_resources", "required_compliance"):
        if f in d:
            setattr(s, f, d[f] or ({} if f in ("capacity", "service_area") else []))
    s.restrictions = str(d.get("restrictions") or s.restrictions)[:300]
    s.branch_id = d.get("branch_id") or s.branch_id
    s.partner_id = d.get("partner_id") or s.partner_id
    s.starts_on = d.get("starts_on") or s.starts_on or (timezone.localdate() if active else None)
    s.ends_on = d.get("ends_on") or None
    s.is_active = active
    s.save()
    if was != active:
        emit(ctx.organization, "ServiceEnabled" if active else "ServiceDisabled", f"{s.get_service_display()} {'enabled' if active else 'disabled'}", location=loc,
             actor=request.user)
    return s


def set_schedule(request, ctx, loc: Location, d: dict) -> Schedule:
    ctx.require("locations.hours.manage")
    validate_weekly(d.get("weekly") or {})
    sch = Schedule.objects.filter(organization=ctx.organization, location=loc, branch_id=d.get("branch_id") or None, purpose=d.get("purpose") or "general",
                                  kind=d.get("kind") or "standard").first()
    old = sch.weekly if sch else {}
    if sch is None:
        sch = Schedule(organization=ctx.organization, location=loc, branch_id=d.get("branch_id") or None, purpose=d.get("purpose") or "general", kind=d.get("kind") or "standard")
    sch.weekly, sch.valid_from, sch.valid_to = d["weekly"], d.get("valid_from") or None, d.get("valid_to") or None
    sch.save()
    emit(ctx.organization, "OperatingHoursChanged", f"{sch.purpose} hours ({sch.kind}) changed", location=loc, actor=request.user, old=old, new=sch.weekly)
    return sch


def hours_on(loc: Location, day: Date, purpose="general") -> list | None:
    """The hours that apply on a date (special/seasonal before standard; holidays close). None = no schedule."""
    hol = Holiday.objects.filter(organization=loc.organization, date=day).filter(Q(location=loc) | Q(scope="company") | Q(scope="country") |
                                                                                Q(scope="state", state__iexact=loc.state)).first()
    if hol:
        return [] if hol.closed else hol.hours
    qs = Schedule.objects.filter(location=loc, purpose__in=[purpose, "general"]).filter(Q(valid_from__isnull=True) | Q(valid_from__lte=day)).filter(
        Q(valid_to__isnull=True) | Q(valid_to__gte=day))
    rank = {"special": 0, "holiday": 1, "seasonal": 2, "standard": 3}
    best = sorted(qs, key=lambda s: (rank.get(s.kind, 9), 0 if s.purpose == purpose else 1))
    return best[0].weekly.get(DAYS[day.weekday()], []) if best else None


def serviceability(loc: Location, service: str, at=None, *, postal_code="", city="") -> dict:
    """Can this location provide this service now (or at `at`)? Each check is reported — a service is never exposed just
    because the location exists."""
    import zoneinfo

    at = at or timezone.now()
    local = at.astimezone(zoneinfo.ZoneInfo(loc.timezone or "Asia/Kolkata"))
    checks = []
    s = LocationService.objects.filter(location=loc, service=service).first()
    checks.append(("location_active", loc.status in LIVE, f"Location {loc.get_status_display().lower()}"))
    checks.append(("service_enabled", bool(s and s.is_active and (not s.ends_on or s.ends_on >= local.date()) and (not s.starts_on or s.starts_on <= local.date())),
                   "Service enabled at this location" if s else "Service not configured here"))
    hrs = hours_on(loc, local.date(), purpose=service)
    hm = local.strftime("%H:%M")
    checks.append(("open_now", hrs is not None and any(a <= hm < b for a, b in hrs), "Within operating hours" if hrs else "Closed or no hours set"))
    bl = Blackout.objects.filter(location=loc, starts_at__lte=at).filter(Q(ends_at__isnull=True) | Q(ends_at__gt=at)).filter(Q(service="") | Q(service=service)).first()
    checks.append(("no_blackout", bl is None, f"{bl.get_kind_display()}: {bl.reason}" if bl else "No blackout"))
    br_closed = Branch.objects.filter(location=loc, status__in=["temporarily_closed", "suspended", "closed"], services__service=service).exists()
    checks.append(("branch_open", not br_closed, "Branch temporarily closed" if br_closed else "Branch open"))
    if s and s.required_compliance:
        valid = set(ComplianceItem.objects.filter(location=loc, status="verified").filter(Q(expires_on__isnull=True) | Q(expires_on__gte=local.date()))
                    .values_list("kind", flat=True))
        miss = [k for k in s.required_compliance if k not in valid]
        checks.append(("compliance", not miss, f"Missing / expired: {', '.join(miss)}" if miss else "Compliance valid"))
    if s and s.partner_id:
        checks.append(("partner_active", s.partner.status == "active", f"Partner {s.partner.status}"))
    if postal_code or city:
        area = (s.service_area if s and s.service_area else {}) or {"postcodes": loc.service_postcodes, "cities": loc.service_cities}
        ok = (postal_code and postal_code in (area.get("postcodes") or [])) or (city and city.lower() in [c.lower() for c in (area.get("cities") or [])])
        checks.append(("covers_area", bool(ok), "Area covered" if ok else "Outside the service area"))
    return {"service": service, "location": loc.code, "at": local.isoformat(), "available": all(c[1] for c in checks),
            "checks": [{"key": k, "ok": ok, "detail": why} for k, ok, why in checks]}


# ---------------------------------------------------------------------------------------------------------------------
# Compliance (creator ≠ reviewer), impact, quality, linking existing places
# ---------------------------------------------------------------------------------------------------------------------
def add_compliance(request, ctx, loc: Location, d: dict) -> ComplianceItem:
    ctx.require("locations.compliance.manage")
    if d.get("kind") not in dict(ComplianceItem.KINDS):
        raise DomainError("Choose the document kind.", code="validation_error")
    c = ComplianceItem.objects.create(organization=ctx.organization, location=loc, kind=d["kind"], reference=str(d.get("reference") or "")[:80],
                                      issued_on=d.get("issued_on") or None, expires_on=d.get("expires_on") or None, next_due_on=d.get("next_due_on") or None,
                                      document_id=d.get("document_id") or None, responsible_id=d.get("responsible_id") or request.user.pk,
                                      restricted=d["kind"] in ("lease", "property") or bool(d.get("restricted")), recorded_by=request.user, note=str(d.get("note") or "")[:300])
    emit(ctx.organization, "ComplianceRecorded", f"{c.get_kind_display()} recorded", location=loc, actor=request.user)
    return c


def review_compliance(request, ctx, c: ComplianceItem, approve: bool, note="") -> ComplianceItem:
    ctx.require("locations.compliance.review")
    if c.recorded_by_id == request.user.pk:
        raise DomainError("Someone other than the person who recorded it reviews it.", code="segregation_of_duties", status_code=403)
    if approve and c.expires_on and c.expires_on < timezone.localdate():
        raise DomainError("It has expired.", code="expired", status_code=409)
    c.status, c.reviewed_by, c.note = ("verified" if approve else "rejected"), request.user, note[:300] or c.note
    c.save(update_fields=["status", "reviewed_by", "note", "updated_at"])
    return c


def expiring(org, days=90) -> list[dict]:
    today = timezone.localdate()
    qs = ComplianceItem.objects.filter(organization=org).exclude(status="rejected").filter(
        Q(expires_on__lte=today + timedelta(days=days)) | Q(next_due_on__lte=today + timedelta(days=days))).select_related("location")
    out = []
    for c in qs[:500]:
        when = min(x for x in (c.expires_on, c.next_due_on) if x)
        out.append({"id": str(c.pk), "location": c.location.code, "location_id": str(c.location_id), "name": c.location.name, "kind": c.kind,
                    "label": c.get_kind_display(), "date": when, "days_left": (when - today).days, "what": "expires" if when == c.expires_on else "due",
                    "restricted": c.restricted})
    return sorted(out, key=lambda r: r["days_left"])


def closure_impact(ctx, loc: Location, br: Branch | None = None) -> dict:
    """What depends on this place, read from the owning modules. Never closes anything by itself."""
    out = {"services": [s.get_service_display() for s in LocationService.objects.filter(location=loc, is_active=True)], "branches": []}
    out["branches"] = [b.code for b in loc.branches.exclude(status__in=["closed", "archived"])]
    if loc.warehouse_id:
        from apps.inventory.models import StockBalance

        out["inventory_lines"] = StockBalance.objects.filter(location__warehouse_id=loc.warehouse_id, quantity__gt=0).count()
        from apps.inventory.models import FulfillmentOrder

        out["open_fulfillments"] = FulfillmentOrder.objects.filter(warehouse_id=loc.warehouse_id).exclude(status__in=["dispatched", "cancelled"]).count()
    if loc.supply_node_id or loc.warehouse_id:
        from apps.supplychain.models import Shipment

        node = loc.supply_node_id or getattr(getattr(loc.warehouse, "sc_node", None), "pk", None)
        out["shipments_in_flight"] = Shipment.objects.filter(Q(source_id=node) | Q(destination_id=node)).exclude(
            status__in=["delivered", "cancelled", "returned"]).count() if node else 0
    unit = br.org_unit if br and br.org_unit_id else None
    if unit is not None:
        from apps.people.models import Employee

        out["employees_assigned"] = Employee.objects.filter(org_unit=unit).exclude(status__in=["exited", "terminated"]).count() if hasattr(Employee, "status") else \
            Employee.objects.filter(org_unit=unit).count()
        from apps.procurement.models import PurchaseOrder

        out["open_purchase_orders"] = PurchaseOrder.objects.filter(org_unit=unit).exclude(status__in=["closed", "cancelled", "received"]).count()
    if loc.store_id:
        from apps.orders.models import Order

        out["open_orders"] = Order.objects.filter(store_id=loc.store_id).exclude(status__in=["delivered", "cancelled"]).count()
    out["partners"] = [str(loc.operator_partner)] if loc.operator_partner_id else []
    out["contracts"] = ComplianceItem.objects.filter(location=loc, kind="lease").exclude(status="rejected").count()
    alt = Location.objects.filter(organization=loc.organization, city__iexact=loc.city, status="active").exclude(pk=loc.pk)
    out["alternatives"] = [{"code": a.code, "name": a.name} for a in alt[:5]]
    return out


def data_quality(org) -> list[dict]:
    today = timezone.localdate()
    L = Location.objects.filter(organization=org).exclude(status="archived")
    rows = [("invalid_postal", "Invalid PIN code", L.filter(country="IN").exclude(postal_code="").exclude(postal_code__regex=r"^[1-9][0-9]{5}$").count()),
            ("no_coordinates", "No coordinates", L.filter(latitude__isnull=True).count()),
            ("no_area", "Not placed in the geographic hierarchy", L.filter(geo_area__isnull=True).count()),
            ("no_unit", "No organizational unit", L.filter(org_unit__isnull=True).count()),
            ("no_hours", "Active without operating hours", L.filter(status="active").annotate(n=Count("schedules")).filter(n=0).count()),
            ("dup_open", "Possible duplicates to review", DuplicateLocation.objects.filter(organization=org, status="open").count()),
            ("closed_assignments", "Closed places with open manager assignments", ManagerAssignment.objects.filter(
                Q(location__status__in=["closed", "decommissioned"]) | Q(branch__status__in=["closed", "archived"])).filter(
                Q(ends_on__isnull=True) | Q(ends_on__gte=today)).count()),
            ("inactive_service", "Services enabled at a non-active place", LocationService.objects.filter(organization=org, is_active=True).exclude(
                location__status__in=LIVE).count()),
            ("expired_temp", "Temporary sites past their end date", L.filter(is_temporary=True, temporary_until__lt=today).exclude(
                status__in=["closed", "decommissioned"]).count())]
    return [{"key": k, "label": lbl, "count": n} for k, lbl, n in rows]


def detect_duplicates(org) -> int:
    made = 0
    for loc in Location.objects.filter(organization=org).exclude(status="archived").exclude(merged_into__isnull=False)[:3000]:
        for m in duplicates(org, {"name": loc.name, "phone": loc.phone, "postal_code": loc.postal_code, "address_line1": loc.address_line1, "city": loc.city,
                                  "latitude": loc.latitude, "longitude": loc.longitude, "location_type_id": str(loc.location_type_id)}, exclude=loc.pk):
            a, b = sorted([str(loc.pk), m["id"]])
            if not DuplicateLocation.objects.filter(Q(keep_id=a, duplicate_id=b) | Q(keep_id=b, duplicate_id=a)).exists():
                DuplicateLocation.objects.create(organization=org, keep_id=a, duplicate_id=b, reasons=m["why"])
                made += 1
    return made


def merge(request, ctx, dup: DuplicateLocation, keep_id) -> Location:
    """Controlled merge: the duplicate is archived and points at the kept record (IDs and history preserved). Branches,
    services, schedules and links move; nothing is deleted."""
    ctx.require("locations.location.approve")
    if dup.status != "open":
        raise DomainError("Already reviewed.", code="invalid_state", status_code=409)
    keep, other = (dup.keep, dup.duplicate) if str(dup.keep_id) == str(keep_id) else (dup.duplicate, dup.keep)
    if other.created_by_id == request.user.pk and keep.created_by_id == request.user.pk:
        raise DomainError("Someone other than the creator of both records confirms the merge.", code="segregation_of_duties", status_code=403)
    with transaction.atomic():
        moved = {"branches": Branch.objects.filter(location=other).update(location=keep),
                 "services": LocationService.objects.filter(location=other).exclude(service__in=keep.services.values("service")).update(location=keep),
                 "schedules": Schedule.objects.filter(location=other).update(location=keep)}
        for f in ("warehouse", "supply_node", "partner_location", "store"):
            if getattr(other, f + "_id") and not getattr(keep, f + "_id"):
                setattr(keep, f + "_id", getattr(other, f + "_id"))
                setattr(other, f + "_id", None)
        other.status, other.merged_into = "archived", keep
        other.save()
        keep.save()
        dup.status, dup.reviewed_by = "merged", request.user
        dup.save(update_fields=["status", "reviewed_by", "updated_at"])
    emit(ctx.organization, "LocationMerged", f"{other.code} merged into {keep.code}", location=keep, actor=request.user, new=moved)
    record(request, "locations.location.merged", category="data", module="locations", resource=keep, new={"from": other.code, **moved})
    return keep


def link_existing(org) -> dict:
    """Create the place master for places that already exist elsewhere (warehouses, supply nodes, org-unit branch sites)
    once; afterwards those modules stay the owner of their own records."""
    from apps.inventory.models import Warehouse
    from apps.organization.models import OrgUnit

    types = {t.key: t for t in LocationType.objects.filter(organization=org)}
    made = {"warehouses": 0, "branches": 0}
    for w in Warehouse.objects.filter(organization=org, place__isnull=True):
        t = types.get("fulfillment_center" if "fulfil" in (w.type.name or "").lower() else "warehouse") or types.get("warehouse")
        if t is None:
            continue
        own = {"click": "click_operated", "partner": "partner_operated"}.get(getattr(w, "operator", "click"), "click_operated")
        Location.objects.create(organization=org, code=next_code(org, "location", w.city), name=w.name, location_type=t, org_unit=w.org_unit, city=w.city, state=w.state,
                                country=w.country or "IN", address_line1=w.address[:200], ownership=own, status="active", warehouse=w, source="linked:inventory",
                                effective_from=timezone.localdate(), owner=w.manager)
        made["warehouses"] += 1
    for u in OrgUnit.objects.filter(organization=org, unit_type="branch", branch_record__isnull=True):
        t = types.get("regional_office") or types.get("corporate_office")
        loc = Location.objects.filter(organization=org, org_unit=u).first() or Location.objects.create(
            organization=org, code=next_code(org, "location", u.city or u.name), name=f"{u.name} office", location_type=t, org_unit=u, city=u.city or "",
            timezone=u.timezone or "Asia/Kolkata", ownership="click_leased", status="active", source="linked:organization", effective_from=timezone.localdate())
        Branch.objects.create(organization=org, code=next_code(org, "branch", u.city or u.name), name=u.name, location=loc, org_unit=u, branch_type="regional",
                              status="active" if u.is_active else "closed", customer_status="na", operational_status="operating", lifecycle_stage="active",
                              opened_at=timezone.now())
        if u.manager_id:
            ManagerAssignment.objects.create(organization=org, branch=Branch.objects.get(org_unit=u), user_id=u.manager_id, role="branch_manager", kind="primary",
                                             starts_on=timezone.localdate(), reason="Linked from the organization hierarchy")
        made["branches"] += 1
    return made


def network(ctx) -> list[dict]:
    """Country → state → city → location → branch → services, for places the viewer may see."""
    tree = {}
    locs = scoped(ctx, Location.objects.filter(organization=ctx.organization).exclude(status="archived")).select_related("location_type").prefetch_related(
        "branches", "services")
    for loc in locs[:5000]:
        c = tree.setdefault(loc.country, {}).setdefault(loc.state or "—", {}).setdefault(loc.city or "—", [])
        c.append({"id": str(loc.pk), "code": loc.code, "name": loc.name, "type": loc.location_type.name, "status": loc.status, "ownership": loc.ownership,
                  "branches": [{"id": str(b.pk), "code": b.code, "name": b.name, "status": b.status} for b in loc.branches.all()],
                  "services": [s.service for s in loc.services.all() if s.is_active]})
    return [{"country": k, "states": [{"state": s, "cities": [{"city": ci, "locations": ls} for ci, ls in sorted(cs.items())]} for s, cs in sorted(v.items())]}
            for k, v in sorted(tree.items())]


def coverage(ctx) -> dict:
    """Service × city matrix and gaps (cities with locations but a service nowhere active)."""
    rows = LocationService.objects.filter(organization=ctx.organization, is_active=True, location__status__in=LIVE).values("service", "location__city").annotate(
        n=Count("pk"))
    m = {}
    for r in rows:
        m.setdefault(r["location__city"] or "—", {})[r["service"]] = r["n"]
    cities = sorted(set(Location.objects.filter(organization=ctx.organization, status__in=LIVE).values_list("city", flat=True)))
    services = [k for k, _ in LocationService.SERVICES]
    gaps = [{"city": c, "missing": [s for s in ("delivery", "customer_support", "returns", "food_pickup", "parcel_dropoff") if s not in m.get(c, {})]} for c in cities]
    per_city = Location.objects.filter(organization=ctx.organization, status__in=LIVE).values("city").annotate(n=Count("pk")).order_by("-n")
    total = sum(r["n"] for r in per_city) or 1
    conc = [{"city": r["city"], "locations": r["n"], "share_pct": round(r["n"] * 100 / total, 1)} for r in per_city[:10]]
    return {"matrix": [{"city": c, "services": m.get(c, {})} for c in cities], "services": services, "gaps": [g for g in gaps if g["missing"]], "concentration": conc}


def evaluate(br: Branch) -> list[dict]:
    weights = policy(br.organization).evaluation_weights
    tot = sum(weights.values()) or 1
    out = []
    for c in br.candidates.all():
        score = sum(Decimal(str(c.scores.get(k, 0))) * w for k, w in weights.items()) / tot
        out.append({"id": str(c.pk), "name": c.name, "city": c.city, "scores": c.scores, "weighted": round(float(score) * 20, 1), "cost_reference": c.cost_reference,
                    "risks": c.risks, "expected_utilization_pct": c.expected_utilization_pct, "selected": c.selected})
    return sorted(out, key=lambda r: -r["weighted"])

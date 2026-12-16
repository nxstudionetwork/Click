"""
Parcel mode of Click Partner (parcel partners, couriers, delivery agencies and delivery riders): deliveries with a
full detail view (timeline, contacts, package, proof), PIN-verified pickup and delivery, delivery preferences that
matching respects, and earnings & performance from real deliveries.

Actions reuse the existing parcel workflow (services.partner_accept / partner_step through the Home provider), so the
Customer App's tracking, notifications and payments behave exactly as before.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.utils import timezone

from apps.core.api.exceptions import DomainError

from . import services
from .models import ACTIVE_STATUSES, ParcelJobOffer, ParcelOrder, ParcelPartnerPrefs, ParcelService, ParcelStatus as S, ParcelVehicle

HISTORY = [S.DELIVERED, S.FAILED, S.CANCELLED]


def _prov(partner):
    """The partner's Home provider (ParcelsProvider), built the same way Partner Home builds it."""
    from apps.partners.workspace import provider_for

    return provider_for(partner)


def require_parcel(user):
    from apps.partners.services import configuration_for, require_owned_partner

    partner = require_owned_partner(user)
    if not partner.is_onboarded:
        raise DomainError("Finish setting up your Partner profile first.", code="onboarding_incomplete", status_code=409)
    if configuration_for(partner.category)["home"].get("mode") != "parcel":
        raise DomainError("Delivery tools are for parcel and delivery partners.", code="not_parcel", status_code=403)
    return partner


def deliveries(partner, view: str = "requests", q: str = "", page: int = 1) -> dict:
    prov = _prov(partner)
    jobs = ParcelOrder.objects.filter(partner=partner)
    counts = {"requests": prov._offers().count(), "active": jobs.filter(status__in=ACTIVE_STATUSES).count(),
              "history": jobs.filter(status__in=HISTORY).count()}
    size, page = 20, max(1, page)
    has_more = False
    if view == "requests" and not q:
        items = [prov._offer_item(o) for o in prov._offers()[:30]]
    elif view == "active" and not q:
        items = [prov._job_item(p) for p in prov._jobs().filter(status__in=ACTIVE_STATUSES).order_by("assigned_at")]
    else:
        qs = prov._jobs().filter(status__in=HISTORY) if not q else prov._jobs()
        if q.strip():
            qs = qs.filter(Q(number__icontains=q.strip()) | Q(drop_label__icontains=q.strip()) | Q(pickup_label__icontains=q.strip()))
        qs = qs.order_by("-updated_at")
        rows = list(qs[(page - 1) * size: page * size + 1])
        has_more = len(rows) > size
        items = [prov._job_item(p) for p in rows[:size]]
    return {"views": [{"key": "requests", "label": "Requests", "count": counts["requests"]},
                      {"key": "active", "label": "Active", "count": counts["active"]},
                      {"key": "history", "label": "History", "count": counts["history"]}],
            "results": [i.as_dict() for i in items], "page": page, "has_more": has_more,
            "available": partner.is_available}


def detail(partner, pk) -> dict:
    prov = _prov(partner)
    p = prov._jobs().filter(pk=pk).first()
    offer = None
    if p is None:  # a request offered to this partner (not yet accepted)
        offer = ParcelJobOffer.objects.filter(partner=partner, parcel_id=pk, response="pending", parcel__status=S.SEARCHING).select_related("parcel").first()
        if offer is None:
            raise DomainError("That delivery wasn't found.", code="not_found", status_code=404)
        p = offer.parcel
    item = prov._offer_item(offer) if offer else prov._job_item(p)
    mine = offer is None
    stops = [{"position": s.position, "label": s.label, "address": s.address, "name": s.contact_name if mine else "",
              "phone": s.contact_phone if mine else "", "instructions": s.instructions, "done": bool(s.completed_at)}
             for s in p.stops.all().order_by("position")]
    return {
        "item": item.as_dict(), "number": p.number, "status": p.status, "status_label": p.get_status_display(), "offer": offer is not None,
        "service": p.service.name, "vehicle": p.vehicle.name,
        "pickup": {"label": p.pickup_label, "address": p.pickup_address, "name": p.pickup_name if mine else "",
                   "phone": p.pickup_phone if mine else services.mask_phone(p.pickup_phone), "instructions": p.pickup_instructions,
                   "lat": float(p.pickup_lat), "lng": float(p.pickup_lng)},
        "drop": {"label": p.drop_label, "address": p.drop_address, "name": p.drop_name if mine else "",
                 "phone": p.drop_phone if mine else services.mask_phone(p.drop_phone), "alt_phone": p.drop_alt_phone if mine else "",
                 "instructions": p.drop_instructions, "lat": float(p.drop_lat), "lng": float(p.drop_lng)},
        "stops": stops,
        "package": {"category": p.category.label, "size": p.get_size_display(), "weight_kg": f"{p.weight_kg:.1f}",
                    "dimensions": f"{p.length_cm}×{p.width_cm}×{p.height_cm} cm" if p.length_cm and p.width_cm and p.height_cm else "",
                    "declared_value": f"{p.declared_value:.2f}" if p.declared_value is not None else None, "notes": p.package_notes},
        "trip": {"distance_km": f"{p.distance_km:.1f}", "duration_minutes": p.duration_minutes,
                 "scheduled_for": p.scheduled_for.isoformat() if p.scheduled_for else None,
                 "deliver_by": p.deliver_by.isoformat() if p.deliver_by else None},
        "payment": {"method": p.payment_method, "cash_to_collect": f"{p.total:.2f}" if p.payment_method == "cash" else None,
                    "total": f"{p.total:.2f}"},
        "pin_needed": {"pickup": p.status == S.AT_PICKUP, "delivery": p.status in (S.IN_TRANSIT, S.ARRIVING)},
        "proofs": [{"kind": x.get_kind_display(), "method": x.method, "at": x.created_at.isoformat()} for x in p.proofs.order_by("created_at")],
        "timeline": services.timeline(p),
        "failure_reason": p.failure_reason, "cancel_reason": p.cancel_reason,
    }


def act(partner, pk, action: str, payload: dict, actor) -> dict:
    _prov(partner).perform("parcel", str(pk), action, payload or {}, actor)
    if action == "decline":
        return {"declined": True}
    return detail(partner, pk)


# --- delivery preferences --------------------------------------------------------------------------------------

def _prefs(partner) -> ParcelPartnerPrefs:
    obj, _ = ParcelPartnerPrefs.objects.get_or_create(partner=partner)
    return obj


def prefs_view(partner) -> dict:
    from .matching import vehicle_type_of

    p = _prefs(partner)
    vtype = vehicle_type_of(partner)
    vehicles = [v for v in ParcelVehicle.objects.filter(is_active=True) if not vtype or vtype in v.vehicle_type_list]
    return {"radius_km": str(p.radius_km), "services": p.services, "max_weight_kg": str(p.max_weight_kg) if p.max_weight_kg is not None else None,
            "accept_cash": p.accept_cash, "accept_stops": p.accept_stops,
            "service_choices": [{"value": s.code, "label": s.name, "hint": s.description} for s in ParcelService.objects.filter(is_active=True)],
            "vehicle_type": vtype, "vehicle_max_kg": str(max((v.max_weight_kg for v in vehicles), default=0)),
            "vehicles": [{"name": v.name, "max_weight_kg": str(v.max_weight_kg)} for v in vehicles]}


def update_prefs(partner, data: dict) -> dict:
    p = _prefs(partner)
    errors = {}
    if "radius_km" in data:
        try:
            r = Decimal(str(data["radius_km"]))
            if not Decimal("1") <= r <= Decimal("25"):
                raise InvalidOperation
            p.radius_km = r
        except (InvalidOperation, ValueError):
            errors["radiusKm"] = ["Choose 1–25 km."]
    if "services" in data:
        valid = set(ParcelService.objects.values_list("code", flat=True))
        chosen = [s for s in (data.get("services") or []) if s in valid]
        p.services = chosen
    if "max_weight_kg" in data:
        v = data.get("max_weight_kg")
        if v in (None, ""):
            p.max_weight_kg = None
        else:
            try:
                w = Decimal(str(v))
                if not Decimal("0.5") <= w <= Decimal("5000"):
                    raise InvalidOperation
                p.max_weight_kg = w
            except (InvalidOperation, ValueError):
                errors["maxWeightKg"] = ["Enter a weight from 0.5 kg."]
    for k in ("accept_cash", "accept_stops"):
        if k in data:
            setattr(p, k, bool(data[k]))
    if errors:
        raise DomainError("Please check the highlighted fields.", code="validation_error", details=errors)
    p.save()
    # Requests that no longer fit stop showing; new ones follow the preferences.
    from .matching import prefs_allow

    for o in ParcelJobOffer.objects.filter(partner=partner, response="pending", parcel__status=S.SEARCHING).select_related("parcel__service"):
        if not prefs_allow(partner, o.parcel, float(o.distance_km), p):
            o.response = "expired"
            o.save(update_fields=["response", "updated_at"])
    return prefs_view(partner)


# --- earnings & performance ------------------------------------------------------------------------------------

def performance(partner, days: int = 30) -> dict:
    days = days if days in (1, 7, 30, 90) else 30
    now = timezone.now()
    start = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    jobs = ParcelOrder.objects.filter(partner=partner, assigned_at__gte=start)
    delivered = list(jobs.filter(status=S.DELIVERED))
    failed = jobs.filter(status=S.FAILED).count()
    cancelled = jobs.filter(status=S.CANCELLED).count()
    total = sum((p.total for p in delivered), Decimal("0"))
    cash = sum((p.total for p in delivered if p.payment_method == "cash"), Decimal("0"))
    on_time = [p for p in delivered if p.deliver_by]
    on_time_ok = sum(1 for p in on_time if p.delivered_at and p.delivered_at <= p.deliver_by)
    pick = [(p.picked_up_at - p.assigned_at).total_seconds() / 60 for p in delivered if p.picked_up_at and p.assigned_at]
    drop = [(p.delivered_at - p.picked_up_at).total_seconds() / 60 for p in delivered if p.delivered_at and p.picked_up_at]
    offers = ParcelJobOffer.objects.filter(partner=partner, created_at__gte=start)
    answered = offers.exclude(response="pending")
    accepted = answered.filter(response="accepted").count()
    by_day = {}
    for i in range(days):
        d = (start + timedelta(days=i)).date()
        by_day[d] = [0, Decimal("0")]
    for p in delivered:
        d = timezone.localtime(p.delivered_at).date() if p.delivered_at else None
        if d in by_day:
            by_day[d][0] += 1
            by_day[d][1] += p.total
    finished = len(delivered) + failed
    return {
        "days": days, "currency": "INR",
        "delivered": len(delivered), "failed": failed, "cancelled": cancelled,
        "value": f"{total:.2f}", "cash_collected": f"{cash:.2f}", "paid_via_click": f"{(total - cash):.2f}",
        "distance_km": f"{sum((p.distance_km for p in delivered), Decimal('0')):.1f}",
        "on_time_rate": round(on_time_ok * 100 / len(on_time), 1) if on_time else None,
        "success_rate": round(len(delivered) * 100 / finished, 1) if finished else None,
        "acceptance_rate": round(accepted * 100 / answered.count(), 1) if answered.exists() else None,
        "avg_pickup_minutes": round(sum(pick) / len(pick)) if pick else None,
        "avg_delivery_minutes": round(sum(drop) / len(drop)) if drop else None,
        "by_day": [{"date": d.isoformat(), "deliveries": v[0], "value": f"{v[1]:.2f}"} for d, v in by_day.items()],
        "recent": [{"number": p.number, "route": f"{p.pickup_label} → {p.drop_label}", "value": f"{p.total:.2f}", "payment": p.payment_method,
                    "at": p.delivered_at.isoformat() if p.delivered_at else None}
                   for p in sorted(delivered, key=lambda x: x.delivered_at or now, reverse=True)[:10]],
        "note": "Value is what customers paid for the deliveries. Cash is what you collected at pickup; the rest was paid to Click. "
                "Click commission and payouts are in Payments & Wallet.",
    }

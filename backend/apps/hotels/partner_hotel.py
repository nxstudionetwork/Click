"""
Hotel mode of Click Partner: rooms & rates, the availability calendar, reservations (check-in with room assignment,
check-out, pay at property, no-show, property cancellation, room moves), housekeeping, offers and insights.

Everything works on the same records customers book in Click. Hotels (RoomType, RatePlan, RoomInventory, HotelBooking),
so a change here is what the next customer sees. Rules that protect guests are enforced here:
- the rooms or units for a night can never go below what's already booked (no double booking);
- a property-initiated cancellation always refunds the guest in full; a no-show follows the policy agreed at booking;
- offers created here stay hidden until Click approves them.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.core.api.exceptions import ConflictError, DomainError

from . import booking as bk
from . import engine
from .models import (BookingStatus as S, HotelBooking, HotelOffer, HotelProperty, HotelRoom, RatePlan, RoomInventory, RoomType,
                     StatusEvent)

ROOM_FIELDS = ("name", "room_class", "beds", "max_adults", "max_children", "max_occupancy", "size_sqm", "view", "description",
               "total_units", "is_active")
RATE_FIELDS = ("name", "meal_plan", "refundable", "free_cancel_days", "cancel_fee_percent", "payment", "price", "weekend_price",
               "extra_adult_price", "min_nights", "is_active")


def require_hotel(user) -> HotelProperty:
    from apps.partners.services import require_owned_partner

    partner = require_owned_partner(user)
    if not partner.is_onboarded:
        raise DomainError("Finish setting up your Partner profile first.", code="onboarding_incomplete", status_code=409)
    from apps.partners.services import configuration_for

    if configuration_for(partner.category)["home"].get("mode") != "hotel":
        raise DomainError("Hotel tools are for hotel and stay partners.", code="not_hotel", status_code=403)
    p = HotelProperty.objects.filter(partner=partner).select_related("partner").first()
    if p is None:
        raise DomainError("Your Click. Hotels property isn’t set up yet. Click connects it after verification.", code="not_connected",
                          status_code=409)
    return p


def _err(field: str, msg: str):
    raise DomainError("Please check the highlighted fields.", code="validation_error", details={field: [msg]})


def _int(data, key, lo=0, hi=10000, required=False):
    v = data.get(key)
    if v in (None, ""):
        if required:
            _err(key, "This is required.")
        return None
    try:
        v = int(v)
    except (TypeError, ValueError):
        _err(key, "Enter a whole number.")
    if not lo <= v <= hi:
        _err(key, f"Enter {lo}–{hi}.")
    return v


def _money(data, key, required=False, lo=Decimal("1")):
    v = data.get(key)
    if v in (None, ""):
        if required:
            _err(key, "Enter a price.")
        return None
    try:
        v = Decimal(str(v)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        _err(key, "Enter an amount.")
    if v < lo or v > Decimal("1000000"):
        _err(key, f"Enter an amount from ₹{lo}.")
    return v


# --- booked units (the guard against double booking) -------------------------------------------------------------

def booked_by_night(room: RoomType, dates: list[date]) -> dict[date, int]:
    used = {d: 0 for d in dates}
    if not dates:
        return used
    qs = engine._live_holds(HotelBooking.objects.filter(room_type=room, check_in__lte=dates[-1], check_out__gt=dates[0]))
    for b in qs.only("check_in", "check_out", "rooms"):
        for d in dates:
            if b.check_in <= d < b.check_out:
                used[d] += b.rooms
    return used


def _max_future_booked(room: RoomType) -> int:
    t = engine.today()
    last = HotelBooking.objects.filter(room_type=room, status__in=[S.CONFIRMED, S.PENDING_PAYMENT], check_out__gt=t).order_by("-check_out").first()
    if last is None:
        return 0
    dates = [t + timedelta(days=i) for i in range((last.check_out - t).days)]
    return max(booked_by_night(room, dates).values(), default=0)


# --- rooms & rates -----------------------------------------------------------------------------------------------

def _rate_dict(r: RatePlan) -> dict:
    return {"id": str(r.id), "name": r.name, "meal_plan": r.meal_plan, "meal_plan_label": r.get_meal_plan_display(), "refundable": r.refundable,
            "free_cancel_days": r.free_cancel_days, "cancel_fee_percent": r.cancel_fee_percent, "payment": r.payment,
            "payment_label": r.get_payment_display(), "price": f"{r.price:.2f}",
            "weekend_price": f"{r.weekend_price:.2f}" if r.weekend_price is not None else None,
            "extra_adult_price": f"{r.extra_adult_price:.2f}", "min_nights": r.min_nights, "is_active": r.is_active,
            "policy": engine.policy_text(r.refundable, None, r.cancel_fee_percent) if not r.refundable or not r.free_cancel_days
            else f"Free cancellation until {r.free_cancel_days} day{'s' if r.free_cancel_days != 1 else ''} before check-in"}


def _room_dict(r: RoomType) -> dict:
    return {"id": str(r.id), "name": r.name, "room_class": r.room_class, "room_class_label": r.get_room_class_display(), "beds": r.beds,
            "max_adults": r.max_adults, "max_children": r.max_children, "max_occupancy": r.max_occupancy, "size_sqm": r.size_sqm,
            "view": r.view, "description": r.description, "total_units": r.total_units, "is_active": r.is_active,
            "rooms_listed": r.physical_rooms.filter(is_active=True).count(),
            "rates": [_rate_dict(x) for x in r.rates.all().order_by("price")]}


def rooms_view(p: HotelProperty) -> dict:
    return {"property": {"id": str(p.id), "name": p.partner.business_name, "check_in_time": p.check_in_time.strftime("%H:%M"),
                         "check_out_time": p.check_out_time.strftime("%H:%M"), "is_listed": p.is_listed},
            "room_types": [_room_dict(r) for r in p.rooms.all().prefetch_related("rates").order_by("position", "name")],
            "choices": {"room_class": [{"value": v, "label": label} for v, label in RoomType.RoomClass.choices],
                        "meal_plan": [{"value": v, "label": label} for v, label in RatePlan.Meal.choices],
                        "payment": [{"value": v, "label": label} for v, label in RatePlan.Payment.choices]}}


def _clean_room(data: dict, room: RoomType | None) -> dict:
    out = {}
    if room is None or "name" in data:
        name = " ".join(str(data.get("name", "")).split())
        if len(name) < 2:
            _err("name", "Name the room type, e.g. Deluxe King.")
        out["name"] = name[:100]
    if room is None or "room_class" in data:
        if data.get("room_class") not in RoomType.RoomClass.values:
            _err("roomClass", "Choose the room category.")
        out["room_class"] = data["room_class"]
    if room is None or "beds" in data:
        beds = str(data.get("beds", "")).strip()
        if not beds:
            _err("beds", "Describe the beds, e.g. 1 King bed.")
        out["beds"] = beds[:80]
    for key, lo, hi in (("max_adults", 1, 20), ("max_children", 0, 10), ("max_occupancy", 1, 30), ("total_units", 1, 1000)):
        if room is None or key in data:
            v = _int(data, key, lo, hi, required=key != "max_children")
            out[key] = v if v is not None else 0
    if "size_sqm" in data:
        out["size_sqm"] = _int(data, "size_sqm", 5, 2000)
    for key, n in (("view", 60), ("description", 400)):
        if key in data:
            out[key] = str(data.get(key) or "").strip()[:n]
    if "is_active" in data:
        out["is_active"] = bool(data["is_active"])
    adults = out.get("max_adults", room.max_adults if room else 1)
    occ = out.get("max_occupancy", room.max_occupancy if room else adults)
    if occ < adults:
        _err("maxOccupancy", "Total guests can’t be fewer than the adults allowed.")
    return out


@transaction.atomic
def save_room(p: HotelProperty, data: dict, room_id=None) -> dict:
    room = RoomType.objects.select_for_update().filter(property=p, pk=room_id).first() if room_id else None
    if room_id and room is None:
        raise DomainError("That room type wasn't found.", code="not_found", status_code=404)
    fields = _clean_room(data, room)
    if room is not None and "total_units" in fields:
        booked = _max_future_booked(room)
        if fields["total_units"] < booked:
            _err("totalUnits", f"{booked} rooms of this type are already booked on some nights. Keep at least {booked}.")
    if room is not None and fields.get("is_active") is False and _max_future_booked(room) > 0:
        raise ConflictError("This room type has upcoming bookings. Close future dates in the calendar instead.", code="has_bookings")
    if room is None:
        if RoomType.objects.filter(property=p, name__iexact=fields["name"]).exists():
            raise ConflictError("You already have a room type with that name.", code="duplicate")
        room = RoomType.objects.create(property=p, position=p.rooms.count(), **fields)
    else:
        for k, v in fields.items():
            setattr(room, k, v)
        room.save()
    return _room_dict(room)


def _clean_rate(data: dict, rate: RatePlan | None) -> dict:
    out = {}
    if rate is None or "name" in data:
        name = " ".join(str(data.get("name", "")).split())
        if len(name) < 2:
            _err("name", "Name the rate, e.g. Room only, flexible.")
        out["name"] = name[:80]
    if rate is None or "meal_plan" in data:
        if data.get("meal_plan", "room_only") not in RatePlan.Meal.values:
            _err("mealPlan", "Choose a meal plan.")
        out["meal_plan"] = data.get("meal_plan", "room_only")
    if rate is None or "payment" in data:
        if data.get("payment", "pay_now") not in RatePlan.Payment.values:
            _err("payment", "Choose how guests pay.")
        out["payment"] = data.get("payment", "pay_now")
    if rate is None or "price" in data:
        out["price"] = _money(data, "price", required=True)
    if "weekend_price" in data:
        out["weekend_price"] = _money(data, "weekend_price")
    if "extra_adult_price" in data:
        out["extra_adult_price"] = _money(data, "extra_adult_price", lo=Decimal("0")) or Decimal("0")
    if rate is None or "refundable" in data:
        out["refundable"] = bool(data.get("refundable", True))
    if "free_cancel_days" in data:
        out["free_cancel_days"] = _int(data, "free_cancel_days", 0, 60)
    if rate is None or "cancel_fee_percent" in data:
        out["cancel_fee_percent"] = _int(data, "cancel_fee_percent", 0, 100) if data.get("cancel_fee_percent") not in (None, "") else 100
    if rate is None or "min_nights" in data:
        out["min_nights"] = _int(data, "min_nights", 1, 30) or 1
    if "is_active" in data:
        out["is_active"] = bool(data["is_active"])
    if out.get("refundable") is False:
        out["free_cancel_days"], out["cancel_fee_percent"] = None, 100
    return out


def save_rate(p: HotelProperty, data: dict, room_id=None, rate_id=None) -> dict:
    if rate_id:
        rate = RatePlan.objects.filter(pk=rate_id, room_type__property=p).select_related("room_type").first()
        if rate is None:
            raise DomainError("That rate wasn't found.", code="not_found", status_code=404)
        for k, v in _clean_rate(data, rate).items():
            setattr(rate, k, v)
        rate.save()  # bookings keep the price and policy they were made with (snapshotted on HotelBooking)
        return _room_dict(rate.room_type)
    room = RoomType.objects.filter(property=p, pk=room_id).first()
    if room is None:
        raise DomainError("That room type wasn't found.", code="not_found", status_code=404)
    RatePlan.objects.create(room_type=room, **_clean_rate(data, None))
    return _room_dict(room)


# --- calendar ----------------------------------------------------------------------------------------------------

def _base_price(room: RoomType, d: date) -> Decimal | None:
    rates = [r for r in room.rates.all() if r.is_active]
    if not rates:
        return None
    r = min(rates, key=lambda x: x.price)
    return r.weekend_price if r.weekend_price is not None and d.weekday() in (4, 5) else r.price


def calendar(p: HotelProperty, start: date | None = None, days: int = 14) -> dict:
    start = max(start or engine.today(), engine.today() - timedelta(days=7))
    days = max(1, min(days, 62))
    dates = [start + timedelta(days=i) for i in range(days)]
    rows = []
    totals = {d: [0, 0] for d in dates}
    for room in p.rooms.filter(is_active=True).prefetch_related("rates").order_by("position", "name"):
        inv = {i.date: i for i in room.inventory.filter(date__in=dates)}
        used = booked_by_night(room, dates)
        nights = []
        for d in dates:
            i = inv.get(d)
            units = i.units if i is not None and i.units is not None else room.total_units
            closed = bool(i and i.closed)
            base = _base_price(room, d)
            price = i.price_override if i is not None and i.price_override is not None else base
            free = 0 if closed else max(0, units - used[d])
            totals[d][0] += units if not closed else 0
            totals[d][1] += used[d]
            nights.append({"date": d.isoformat(), "units": units, "booked": used[d], "free": free, "closed": closed,
                           "price": f"{price:.2f}" if price is not None else None, "overridden": bool(i and i.price_override is not None)})
        rows.append({"room_id": str(room.id), "name": room.name, "total_units": room.total_units, "nights": nights})
    return {"start": start.isoformat(), "days": days, "today": engine.today().isoformat(), "rooms": rows,
            "occupancy": [{"date": d.isoformat(), "percent": round(b * 100 / u) if u else None} for d, (u, b) in totals.items()]}


@transaction.atomic
def set_calendar(p: HotelProperty, data: dict) -> dict:
    room = RoomType.objects.select_for_update().filter(property=p, pk=data.get("room_id")).first()
    if room is None:
        raise DomainError("Choose a room type.", code="validation_error", details={"roomId": ["Choose a room type."]})
    try:
        start, end = date.fromisoformat(str(data.get("start"))), date.fromisoformat(str(data.get("end", data.get("start"))))
    except ValueError:
        _err("start", "Choose valid dates.")
    if end < start or (end - start).days > 366:
        _err("end", "Choose a date range of up to a year.")
    if start < engine.today():
        _err("start", "Past nights can’t be changed.")
    dates = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    weekdays = data.get("weekdays")  # optional [0..6] (Mon=0) to change only some days of the week
    if isinstance(weekdays, list) and weekdays:
        dates = [d for d in dates if d.weekday() in {int(w) for w in weekdays if str(w).isdigit()}]
    units = _int(data, "units", 0, 1000) if "units" in data and data["units"] not in (None, "") else None
    reset_units = "units" in data and data["units"] in (None, "")
    price = _money(data, "price") if "price" in data and data["price"] not in (None, "") else None
    reset_price = "price" in data and data["price"] in (None, "")
    used = booked_by_night(room, dates)
    if units is not None:
        clash = [d for d in dates if used[d] > units]
        if clash:
            _err("units", f"{used[clash[0]]} rooms are already booked on {clash[0]:%d %b}. You can’t set fewer than that.")
    for d in dates:
        inv, _ = RoomInventory.objects.get_or_create(room_type=room, date=d)
        if units is not None or reset_units:
            inv.units = units
        if "closed" in data:
            inv.closed = bool(data["closed"])  # existing bookings stay; closing only stops new ones
        if price is not None or reset_price:
            inv.price_override = price
        inv.save()
    return calendar(p, start, min(max(len(dates), 14), 62))


# --- reservations ------------------------------------------------------------------------------------------------

VIEWS = {"arrivals": "Arriving today", "in_house": "In house", "departures": "Leaving today", "upcoming": "Upcoming",
         "past": "Past stays", "cancelled": "Cancelled & no-shows"}


def _actions(b: HotelBooking, t: date) -> list[dict]:
    a = []
    if b.status == S.CONFIRMED and not b.checked_in_at:
        if b.check_in <= t < b.check_out:
            a.append({"key": "check_in", "label": "Check in", "style": "primary"})
        if b.check_in < t:
            a.append({"key": "no_show", "label": "Mark no-show", "style": "secondary",
                      "confirm": "The guest didn’t arrive. The booking is closed under its cancellation policy."})
        if b.check_in >= t:
            a.append({"key": "assign_room", "label": "Assign room", "style": "secondary"})
            a.append({"key": "cancel", "label": "Cancel booking", "style": "danger", "needs_reason": True,
                      "confirm": "The guest gets a full refund and is notified. Frequent cancellations affect your listing."})
    if b.status == S.CONFIRMED and b.checked_in_at:
        if b.payment_status == HotelBooking.PaymentStatus.AT_PROPERTY:
            a.append({"key": "paid_at_property", "label": "Payment collected", "style": "primary", "confirm": f"Confirm you collected ₹{b.total:,.2f}."})
        a.append({"key": "assign_room", "label": "Move room", "style": "secondary"})
        a.append({"key": "check_out", "label": "Check out", "style": "secondary" if a else "primary", "confirm": "Confirm the guest has checked out."})
    return a


def _booking_dict(b: HotelBooking, t: date, detail: bool = False) -> dict:
    state = ("in_house" if b.status == S.CONFIRMED and b.checked_in_at else "arriving" if b.status == S.CONFIRMED and b.check_in == t
             else "no_show" if b.status == S.CANCELLED and b.cancel_reason.startswith("No-show") else b.status)
    label = {"in_house": "In house", "arriving": "Arriving today", "no_show": "No-show"}.get(state, b.get_status_display())
    out = {"id": str(b.id), "number": b.number, "guest": b.guest_name, "phone": b.guest_phone, "room_type": b.room_name,
           "room_number": b.hotel_room.number if b.hotel_room_id else None, "check_in": b.check_in.isoformat(), "check_out": b.check_out.isoformat(),
           "nights": b.nights, "rooms": b.rooms, "adults": b.adults, "children": b.children, "rate": b.rate_name,
           "meal_plan": b.get_meal_plan_display(), "total": f"{b.total:.2f}", "payment_status": b.payment_status,
           "payment_label": b.get_payment_status_display(), "status": state, "status_label": label,
           "special_requests": b.special_requests, "actions": _actions(b, t)}
    if detail:
        out |= {"email": b.guest_email, "other_guests": b.other_guests, "nightly": b.nightly, "room_total": f"{b.room_total:.2f}",
                "discount": f"{b.discount:.2f}", "offer": b.offer_title, "tax": f"{b.tax:.2f}", "refunded": f"{b.refunded:.2f}",
                "refundable": b.refundable, "free_cancel_until": b.free_cancel_until.isoformat() if b.free_cancel_until else None,
                "cancel_fee_percent": b.cancel_fee_percent, "cancel_reason": b.cancel_reason, "room_type_id": str(b.room_type_id),
                "checked_in_at": b.checked_in_at.isoformat() if b.checked_in_at else None, "booked_at": b.created_at.isoformat(),
                "history": [{"to": e.to, "note": e.note, "at": e.created_at.isoformat()} for e in b.events.order_by("created_at")]}
    return out


def reservations(p: HotelProperty, view: str = "", q: str = "", day: str = "", page: int = 1) -> dict:
    t = engine.today()
    qs = HotelBooking.objects.filter(property=p).exclude(status__in=[S.FAILED]).select_related("hotel_room")
    live = qs.filter(status=S.CONFIRMED)
    counts = {"arrivals": live.filter(check_in=t, checked_in_at__isnull=True).count(),
              "in_house": live.filter(checked_in_at__isnull=False).count(), "departures": live.filter(check_out=t).count(),
              "upcoming": qs.filter(status__in=[S.CONFIRMED, S.PENDING_PAYMENT], check_in__gt=t).count()}
    filt = {"arrivals": Q(status=S.CONFIRMED, check_in=t, checked_in_at__isnull=True),
            "in_house": Q(status=S.CONFIRMED, checked_in_at__isnull=False),
            "departures": Q(status=S.CONFIRMED, check_out=t),
            "upcoming": Q(status__in=[S.CONFIRMED, S.PENDING_PAYMENT], check_in__gt=t),
            "past": Q(status=S.COMPLETED), "cancelled": Q(status=S.CANCELLED)}.get(view)
    if filt is not None:
        qs = qs.filter(filt)
    if q.strip():
        qs = qs.filter(Q(number__icontains=q.strip()) | Q(guest_name__icontains=q.strip()) | Q(guest_phone__icontains=q.strip()))
    if day:
        try:
            d = date.fromisoformat(day)
            qs = qs.filter(check_in__lte=d, check_out__gt=d)
        except ValueError:
            pass
    order = "check_in" if view in ("arrivals", "upcoming", "in_house", "departures") else "-check_in"
    size, page = 20, max(1, page)
    total = qs.count()
    rows = qs.order_by(order)[(page - 1) * size: page * size]
    return {"views": [{"key": k, "label": v, "count": counts.get(k)} for k, v in VIEWS.items()],
            "results": [_booking_dict(b, t) for b in rows], "page": page, "total": total, "has_more": page * size < total}


def reservation(p: HotelProperty, pk) -> dict:
    b = HotelBooking.objects.filter(property=p, pk=pk).select_related("hotel_room").first()
    if b is None:
        raise DomainError("That reservation wasn't found.", code="not_found", status_code=404)
    free_rooms = [{"id": str(r.id), "number": r.number, "status": r.status, "status_label": r.get_status_display()}
                  for r in _assignable(b)]
    return {**_booking_dict(b, engine.today(), detail=True), "assignable_rooms": free_rooms}


def _occupied_room_ids(p: HotelProperty, exclude: HotelBooking | None = None) -> set:
    qs = HotelBooking.objects.filter(property=p, status=S.CONFIRMED, checked_in_at__isnull=False, hotel_room__isnull=False)
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    return set(qs.values_list("hotel_room_id", flat=True))


def _assignable(b: HotelBooking):
    busy = _occupied_room_ids(b.property, exclude=b)
    return [r for r in HotelRoom.objects.filter(property=b.property, room_type=b.room_type, is_active=True).exclude(status="out_of_order")
            if r.id not in busy]


def _note_guest(b: HotelBooking, title: str, body: str) -> None:
    bk._note(b, title, body)


@transaction.atomic
def act(p: HotelProperty, pk, action: str, payload: dict, actor=None) -> dict:
    from apps.payments.models import Payment, PaymentMethod
    from apps.wallet import services as wallet

    b = HotelBooking.objects.select_for_update(of=("self",)).select_related("property__partner", "customer", "hotel_room").filter(property=p, pk=pk).first()
    if b is None:
        raise DomainError("That reservation wasn't found.", code="not_found", status_code=404)
    t = engine.today()
    allowed = {a["key"] for a in _actions(b, t)}
    if action not in allowed:
        raise ConflictError("That isn’t possible for this reservation right now.", code="invalid_transition")

    def room_from_payload(required: bool):
        rid = payload.get("room_id")
        if not rid:
            if required:
                _err("roomId", "Choose a room.")
            return None
        room = next((r for r in _assignable(b) if str(r.id) == str(rid)), None)
        if room is None:
            _err("roomId", "That room isn’t free for this guest. Choose another.")
        return room

    if action == "check_in":
        room = room_from_payload(required=False)
        if room is not None and room.status == HotelRoom.Status.DIRTY:
            _err("roomId", f"Room {room.number} still needs cleaning.")
        b.checked_in_at = timezone.now()
        if room is not None:
            b.hotel_room = room
        b.save(update_fields=["checked_in_at", "hotel_room", "updated_at"])
        StatusEvent.objects.create(booking=b, to=S.CONFIRMED, note=f"Checked in{f' to room {room.number}' if room else ''}")
    elif action == "assign_room":
        room = room_from_payload(required=True)
        old = b.hotel_room
        b.hotel_room = room
        b.save(update_fields=["hotel_room", "updated_at"])
        if old and b.checked_in_at and old.id != room.id:
            old.status = HotelRoom.Status.DIRTY
            old.save(update_fields=["status", "updated_at"])
        StatusEvent.objects.create(booking=b, to=S.CONFIRMED, note=f"Room {room.number} assigned" + (f" (moved from {old.number})" if old else ""))
    elif action == "paid_at_property":
        Payment.objects.create(hotel_booking=b, method=PaymentMethod.PAY_AT_VENUE, amount=b.total, currency=b.currency, status=Payment.Status.CAPTURED)
        b.payment_status = HotelBooking.PaymentStatus.PAID
        b.save(update_fields=["payment_status", "updated_at"])
        StatusEvent.objects.create(booking=b, to=S.CONFIRMED, note="Paid at the property")
    elif action == "check_out":
        if b.payment_status == HotelBooking.PaymentStatus.AT_PROPERTY:
            raise ConflictError("Record the payment first.", code="not_paid")
        room = b.hotel_room
        bk.check_out(b)
        if room is not None:
            room.status = HotelRoom.Status.DIRTY
            room.save(update_fields=["status", "updated_at"])
    elif action in ("no_show", "cancel"):
        reason = " ".join(str(payload.get("reason", "")).split())
        if action == "cancel" and len(reason) < 5:
            _err("reason", "Tell the guest why, in a few words.")
        if action == "cancel":
            refund = b.total if b.payment_status in (HotelBooking.PaymentStatus.PAID, HotelBooking.PaymentStatus.PARTLY_REFUNDED) else Decimal("0")
        else:  # no-show: the policy agreed at booking decides what's kept
            fee = engine.money(b.total * (b.cancel_fee_percent if b.refundable else 100) / 100)
            refund = engine.money(b.total - fee) if b.payment_status == HotelBooking.PaymentStatus.PAID else Decimal("0")
        if refund > 0:
            payment = b.payments.filter(status=Payment.Status.CAPTURED).first()
            if payment is None:
                raise ConflictError("The payment for this booking wasn’t found. Contact Click support.", code="payment_missing")
            wallet.refund(b.customer, refund, payment, f"Hotel booking {b.number} {'cancelled by the property' if action == 'cancel' else 'no-show'}")
            if refund == b.total:
                payment.status = Payment.Status.REFUNDED
                payment.save(update_fields=["status", "updated_at"])
            b.refunded = refund
            b.payment_status = HotelBooking.PaymentStatus.REFUNDED if refund == b.total else HotelBooking.PaymentStatus.PARTLY_REFUNDED
        elif b.payment_status in (HotelBooking.PaymentStatus.PENDING, HotelBooking.PaymentStatus.AT_PROPERTY):
            b.payment_status = HotelBooking.PaymentStatus.NOT_CHARGED
        b.status, b.cancelled_at, b.hold_expires_at = S.CANCELLED, timezone.now(), None
        b.cancel_reason = (f"No-show{f': {reason}' if reason else ''}" if action == "no_show" else f"Cancelled by the property: {reason}")[:200]
        b.save(update_fields=["status", "cancelled_at", "cancel_reason", "refunded", "payment_status", "hold_expires_at", "updated_at"])
        StatusEvent.objects.create(booking=b, to=S.CANCELLED, note=b.cancel_reason)
        if action == "cancel":
            _note_guest(b, "Your hotel cancelled the booking", f"{p.partner.business_name} couldn’t host your stay: {reason}. "
                        + (f"₹{refund:,.2f} is back in your Click. Wallet." if refund else "Nothing was charged."))
        else:
            _note_guest(b, "Marked as no-show", f"You didn’t arrive at {p.partner.business_name}. "
                        + (f"₹{refund:,.2f} was refunded under the booking’s policy." if refund else "The booking’s policy applied."))
    b.refresh_from_db()
    return {**_booking_dict(b, t, detail=True), "assignable_rooms": []}


# --- housekeeping (physical rooms) -------------------------------------------------------------------------------

def housekeeping(p: HotelProperty) -> dict:
    occupied = _occupied_room_ids(p)
    t = engine.today()
    arriving = set(HotelBooking.objects.filter(property=p, status=S.CONFIRMED, check_in=t, checked_in_at__isnull=True, hotel_room__isnull=False)
                   .values_list("hotel_room_id", flat=True))
    rooms = list(HotelRoom.objects.filter(property=p, is_active=True).select_related("room_type"))
    out = [{"id": str(r.id), "number": r.number, "floor": r.floor, "room_type": r.room_type.name, "room_type_id": str(r.room_type_id),
            "status": r.status, "status_label": r.get_status_display(), "note": r.note, "occupied": r.id in occupied,
            "arriving_today": r.id in arriving} for r in rooms]
    summary = {s: sum(1 for x in out if x["status"] == s) for s in HotelRoom.Status.values}
    return {"rooms": out, "summary": summary | {"occupied": len(occupied & {r.id for r in rooms})},
            "statuses": [{"value": v, "label": label} for v, label in HotelRoom.Status.choices],
            "room_types": [{"id": str(r.id), "name": r.name, "total_units": r.total_units, "listed": r.physical_rooms.filter(is_active=True).count()}
                           for r in p.rooms.filter(is_active=True)]}


def add_rooms(p: HotelProperty, data: dict) -> dict:
    room_type = RoomType.objects.filter(property=p, pk=data.get("room_type_id")).first()
    if room_type is None:
        _err("roomTypeId", "Choose the room type.")
    numbers = [n.strip()[:10] for n in str(data.get("numbers", "")).replace(";", ",").split(",") if n.strip()]
    if not numbers:
        _err("numbers", "Enter room numbers, e.g. 101, 102, 103.")
    if len(numbers) > 200:
        _err("numbers", "Add up to 200 rooms at a time.")
    existing = set(HotelRoom.objects.filter(property=p, number__in=numbers).values_list("number", flat=True))
    if existing:
        _err("numbers", f"Already added: {', '.join(sorted(existing))}.")
    if room_type.physical_rooms.filter(is_active=True).count() + len(numbers) > room_type.total_units:
        _err("numbers", f"{room_type.name} has {room_type.total_units} rooms for sale. Increase that first, or add fewer room numbers.")
    HotelRoom.objects.bulk_create([HotelRoom(property=p, room_type=room_type, number=n, floor=str(data.get("floor", ""))[:10]) for n in numbers])
    return housekeeping(p)


def update_room(p: HotelProperty, pk, data: dict) -> dict:
    r = HotelRoom.objects.filter(property=p, pk=pk).first()
    if r is None:
        raise DomainError("That room wasn't found.", code="not_found", status_code=404)
    if "status" in data:
        if data["status"] not in HotelRoom.Status.values:
            _err("status", "Choose a status.")
        r.status = data["status"]
    if "note" in data:
        r.note = str(data["note"] or "")[:200]
    if data.get("remove"):
        if r.id in _occupied_room_ids(p):
            raise ConflictError("A guest is in this room.", code="occupied")
        r.is_active = False
    r.save()
    return housekeeping(p)


# --- offers ------------------------------------------------------------------------------------------------------

def _offer_state(o: HotelOffer) -> tuple[str, str]:
    now = timezone.now()
    if o.review_status == "pending":
        return "pending", "Waiting for Click review"
    if o.review_status == "rejected":
        return "rejected", "Not approved"
    if o.ends_at <= now:
        return "ended", "Ended"
    if o.paused_by_partner:
        return "paused", "Paused"
    if o.starts_at > now:
        return "scheduled", "Scheduled"
    return "live", "Live"


def offers(p: HotelProperty) -> dict:
    rows = []
    for o in HotelOffer.objects.filter(property=p).order_by("-created_at"):
        state, label = _offer_state(o)
        rows.append({"id": str(o.id), "title": o.title, "kind": o.kind, "kind_label": o.get_kind_display(), "percent": o.percent,
                     "max_discount": f"{o.max_discount:.2f}" if o.max_discount else None, "min_nights": o.min_nights, "code": o.code,
                     "min_days_ahead": o.min_days_ahead, "max_days_ahead": o.max_days_ahead,
                     "starts_at": o.starts_at.isoformat(), "ends_at": o.ends_at.isoformat(), "state": state, "state_label": label,
                     "review_note": o.review_note, "used": HotelBooking.objects.filter(property=p, offer_title=o.title, status__in=[S.CONFIRMED, S.COMPLETED]).count()})
    return {"offers": rows, "kinds": [{"value": v, "label": label} for v, label in HotelOffer.Kind.choices]}


def create_offer(p: HotelProperty, data: dict) -> dict:
    from django.utils.dateparse import parse_datetime

    title = " ".join(str(data.get("title", "")).split())
    if len(title) < 4:
        _err("title", "Give the offer a clear title.")
    if data.get("kind") not in HotelOffer.Kind.values:
        _err("kind", "Choose the offer type.")
    pct = _int(data, "percent", 5, 60, required=True)
    code = str(data.get("code", "")).strip().upper()[:20]
    if data["kind"] == "coupon" and len(code) < 4:
        _err("code", "Coupons need a code of at least 4 characters.")
    start = parse_datetime(str(data.get("starts_at") or "")) or timezone.now()
    end = parse_datetime(str(data.get("ends_at") or ""))
    if end is None:
        _err("endsAt", "Choose when the offer ends.")
    start, end = (start if timezone.is_aware(start) else timezone.make_aware(start)), (end if timezone.is_aware(end) else timezone.make_aware(end))
    if end <= max(start, timezone.now()) or end - start > timedelta(days=365):
        _err("endsAt", "End it after it starts, within a year.")
    HotelOffer.objects.create(property=p, title=title[:100], kind=data["kind"], percent=pct, max_discount=_money(data, "max_discount"),
                              min_nights=_int(data, "min_nights", 1, 30) or 1, min_days_ahead=_int(data, "min_days_ahead", 0, 365),
                              max_days_ahead=_int(data, "max_days_ahead", 0, 365), code=code if data["kind"] == "coupon" else "",
                              starts_at=start, ends_at=end, is_active=False, review_status="pending", created_by_partner=True)
    return offers(p)


def set_offer_paused(p: HotelProperty, pk, paused: bool) -> dict:
    o = HotelOffer.objects.filter(property=p, pk=pk).first()
    if o is None:
        raise DomainError("That offer wasn't found.", code="not_found", status_code=404)
    if o.review_status != "approved":
        raise ConflictError("Click hasn’t approved this offer yet.", code="not_approved")
    o.paused_by_partner, o.is_active = paused, not paused
    o.save(update_fields=["paused_by_partner", "is_active", "updated_at"])
    return offers(p)


def review_offer(o: HotelOffer, approve: bool, note: str = "") -> None:
    from apps.partners.notifications import notify_partner

    o.review_status, o.review_note = ("approved" if approve else "rejected"), note[:200]
    o.is_active = approve and not o.paused_by_partner
    o.save(update_fields=["review_status", "review_note", "is_active", "updated_at"])
    if o.property_id:
        notify_partner(o.property.partner, "account", f"Offer {'approved' if approve else 'not approved'}: {o.title}",
                       "Guests can use it now." if approve else (note or "Edit the terms and create it again."), "/hotel/offers")


# --- insights ----------------------------------------------------------------------------------------------------

def insights(p: HotelProperty, days: int = 30) -> dict:
    days = days if days in (7, 30, 90) else 30
    t = engine.today()
    start = t - timedelta(days=days)
    dates = [start + timedelta(days=i) for i in range(days)]
    stays = HotelBooking.objects.filter(property=p, status__in=[S.CONFIRMED, S.COMPLETED], check_in__lt=t, check_out__gt=start)
    room_nights_sold, revenue = 0, Decimal("0")
    by_day = {d: [0, Decimal("0")] for d in dates}
    by_room: dict[str, list] = {}
    for b in stays:
        prices = {x["date"]: Decimal(str(x["price"])) for x in (b.nightly or [])}
        for d in dates:
            if b.check_in <= d < b.check_out:
                room_nights_sold += b.rooms
                amount = prices.get(d.isoformat(), b.room_total / max(b.nights, 1)) * b.rooms
                revenue += amount
                by_day[d][0] += b.rooms
                by_day[d][1] += amount
                by_room.setdefault(b.room_name, [0, Decimal("0")])
                by_room[b.room_name][0] += b.rooms
                by_room[b.room_name][1] += amount
    capacity = 0
    for room in p.rooms.filter(is_active=True):
        inv = {i.date: i for i in room.inventory.filter(date__in=dates)}
        for d in dates:
            i = inv.get(d)
            if i is not None and i.closed:
                continue
            capacity += i.units if i is not None and i.units is not None else room.total_units
    made = HotelBooking.objects.filter(property=p, created_at__date__gte=start).exclude(status=S.FAILED)
    agg = made.aggregate(n=Count("id"), cancelled=Count("id", filter=Q(status=S.CANCELLED)),
                         no_shows=Count("id", filter=Q(status=S.CANCELLED, cancel_reason__startswith="No-show")))
    lead = [x for x in ((b.check_in - timezone.localtime(b.created_at).date()).days for b in made.only("check_in", "created_at")) if x >= 0]
    los = [b.nights for b in made.only("nights")]
    reviews = p.reviews.filter(created_at__date__gte=start) if hasattr(p, "reviews") else []
    return {
        "days": days, "currency": "INR",
        "occupancy": round(room_nights_sold * 100 / capacity, 1) if capacity else None,
        "adr": f"{(revenue / room_nights_sold):.2f}" if room_nights_sold else None,
        "revpar": f"{(revenue / capacity):.2f}" if capacity else None,
        "room_revenue": f"{revenue:.2f}", "room_nights": room_nights_sold, "capacity": capacity,
        "bookings": agg["n"], "cancelled": agg["cancelled"], "no_shows": agg["no_shows"],
        "cancellation_rate": round(agg["cancelled"] * 100 / agg["n"], 1) if agg["n"] else None,
        "avg_lead_days": round(sum(lead) / len(lead), 1) if lead else None, "avg_stay_nights": round(sum(los) / len(los), 1) if los else None,
        "rating": {"average": str(p.rating_average), "count": p.rating_count, "recent": len(reviews) if not isinstance(reviews, list) else 0},
        "by_day": [{"date": d.isoformat(), "rooms": v[0], "revenue": f"{v[1]:.2f}"} for d, v in by_day.items()],
        "by_room_type": sorted([{"name": k, "room_nights": v[0], "revenue": f"{v[1]:.2f}"} for k, v in by_room.items()],
                               key=lambda x: -Decimal(x["revenue"])),
        "note": "Room revenue is the nightly room price of confirmed and completed stays (taxes excluded). Commission is in Payments.",
    }

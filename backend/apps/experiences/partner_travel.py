"""
Travel mode of Click Partner for tour, activity and package providers (and every partner selling tickets through
Click. Bookings): packages with a day-by-day itinerary, inclusions and exclusions, pickup points, running days, time
slots, capacity and prices per traveller type; closures; trips by day with the traveller manifest; bookings, entry
check-in, provider cancellations with full refunds; photos, offers, reviews and insights.

Everything works on the rows the Customer App books against (apps.experiences: Attraction, Offering, Price, Closure,
ExperienceBooking, ExperienceOffer, AttractionImage), so a price, slot or closure change reaches customers at once, and
capacity is always counted from real bookings (booking.used_units), the same way the customer checkout counts it.
"""

from __future__ import annotations

import re
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from apps.core.api.exceptions import ConflictError, DomainError

from . import booking as bk
from .models import (ACTIVE, Attraction, AttractionImage, BookingStatus as S, Closure, ExperienceBooking, ExperienceOffer,
                     ExperienceReview, Offering, Price)

PAGE = 25
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
TRAVEL_KINDS = ["tour", "package", "activity"]
MAX_PHOTOS = 20


def _err(field, msg):
    raise DomainError("Please check the highlighted fields.", code="validation_error", details={field: [msg]})


def _money(v, field, lo=Decimal("0"), hi=Decimal("500000")):
    try:
        v = Decimal(str(v)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError):
        _err(field, "Enter an amount.")
    if v < lo or v > hi:
        _err(field, f"Enter an amount between ₹{lo:,.0f} and ₹{hi:,.0f}.")
    return v


def _int(v, field, lo, hi, blank_ok=False):
    if blank_ok and v in (None, ""):
        return None
    try:
        n = int(v)
    except (TypeError, ValueError):
        _err(field, "Enter a number.")
    if not lo <= n <= hi:
        _err(field, f"Enter a number from {lo} to {hi}.")
    return n


def _texts(v, field, limit, size=160) -> list[str]:
    out = []
    for x in v or []:
        x = str(x).strip()[:size]
        if x and x.lower() not in {o.lower() for o in out}:
            out.append(x)
    if len(out) > limit:
        _err(field, f"Up to {limit} items.")
    return out


def require_provider(user, place_id=None):
    from apps.partners.services import configuration_for, require_owned_partner

    partner = require_owned_partner(user)
    if not partner.is_onboarded:
        raise DomainError("Finish setting up your Partner profile first.", code="onboarding_incomplete", status_code=409)
    if configuration_for(partner.category)["home"].get("mode") != "experiences":
        raise DomainError("These tools are for tour, activity and ticketed-place partners.", code="not_travel", status_code=403)
    places = Attraction.objects.filter(provider=partner).order_by("name")
    place = places.filter(pk=place_id).first() if place_id else places.first()
    if place is None:
        raise DomainError("Your listing isn’t on Click yet. Click connects it after verification.", code="not_connected", status_code=409)
    return partner, place


def _is_travel(partner) -> bool:
    return partner.partner_type.slug == "travel"


# --- packages (offerings) -------------------------------------------------------------------------------------

def _prices(o) -> list[dict]:
    return [{"visitor": p.visitor, "label": p.label or p.get_visitor_display(), "note": p.note, "amount": f"{p.amount:.2f}", "units": p.units}
            for p in o.prices.all()]


def _upcoming_units(o) -> int:
    return (ExperienceBooking.objects.filter(offering=o, status=S.CONFIRMED, visit_date__gte=bk.today())
            .aggregate(u=Sum("units"))["u"] or 0)


def _offering_item(o) -> dict:
    prices = [p.amount for p in o.prices.all()]
    return {
        "id": str(o.id), "kind": o.kind, "kindLabel": o.get_kind_display(), "name": o.name, "description": o.description,
        "bookingModel": o.booking_model, "durationMinutes": o.duration_minutes, "days": o.days, "dayLabels": [WEEKDAYS[d] for d in sorted(o.days or [])],
        "slotTimes": o.slot_times, "capacity": o.capacity, "maxPerBooking": o.max_per_booking, "isActive": o.is_active,
        "fromPrice": f"{min(prices):.2f}" if prices else None, "upcomingBooked": _upcoming_units(o),
        "itineraryDays": len(o.itinerary or []), "pickupPoints": len(o.pickup_points or []),
    }


def listings(partner, place) -> dict:
    offerings = list(place.offerings.prefetch_related("prices"))
    return {
        "place": {"id": str(place.id), "name": place.name, "kindLabel": place.get_kind_display(), "city": place.city, "area": place.area,
                  "bookable": place.bookable, "isOpen": partner.is_available, "rating": f"{place.rating_average:.1f}" if place.rating_count else None,
                  "ratingCount": place.rating_count, "photos": place.images.count(),
                  "policy": {"refundable": place.refundable, "freeCancelHours": place.free_cancel_hours, "cancelFeePercent": place.cancel_fee_percent}},
        "travel": _is_travel(partner),
        "kinds": [{"value": v, "label": l} for v, l in Offering.Kind.choices if not _is_travel(partner) or v in TRAVEL_KINDS],
        "visitors": [{"value": v, "label": l} for v, l in Price.Visitor.choices],
        "offerings": [_offering_item(o) for o in offerings],
        "closures": [{"id": str(c.id), "date": c.date.isoformat(), "reason": c.reason}
                     for c in place.closures.filter(date__gte=bk.today()).order_by("date")],
    }


def _schedule(o, days=14) -> list[dict]:
    """Per day and slot: booked / capacity, as the customer checkout counts them."""
    out = []
    for i in range(days):
        d = bk.today() + timedelta(days=i)
        state = bk.day_state(o, d)
        slots = []
        if state == "open":
            times = [bk._t(s) for s in o.slot_times] if o.booking_model == Offering.Model.SLOT else [None]
            for t in times:
                used = bk.used_units(o, d, t)
                slots.append({"time": t.strftime("%H:%M") if t else None, "booked": used, "left": max(0, o.capacity - used)})
        out.append({"date": d.isoformat(), "state": state, "slots": slots})
    return out


def listing(place, offering_id) -> dict:
    o = place.offerings.prefetch_related("prices").filter(pk=offering_id).first()
    if o is None:
        raise DomainError("Package not found.", code="not_found", status_code=404)
    return {**_offering_item(o), "includes": o.includes, "excludes": o.excludes, "itinerary": o.itinerary, "pickupPointList": o.pickup_points,
            "minAge": o.min_age, "requirements": o.requirements, "taxPercent": f"{o.tax_percent:.1f}", "bookAheadDays": o.book_ahead_days,
            "prices": _prices(o), "schedule": _schedule(o)}


def _slot_times(v) -> list[str]:
    out = []
    for s in v or []:
        s = str(s).strip()[:5]
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", s):
            _err("slotTimes", f"“{s}” isn’t a time (use HH:MM).")
        if s not in out:
            out.append(s)
    if len(out) > 12:
        _err("slotTimes", "Up to 12 start times.")
    return sorted(out)


def _future_conflicts(o, capacity, days, slot_times, model) -> list[str]:
    """Upcoming confirmed bookings the new schedule would strand (a removed day or slot) or overbook (capacity)."""
    rows = (ExperienceBooking.objects.filter(offering=o, status__in=ACTIVE, visit_date__gte=bk.today())
            .filter(Q(status=S.CONFIRMED) | Q(hold_expires_at__gt=timezone.now()))
            .values("visit_date", "slot_time").annotate(u=Sum("units")))
    bad = []
    for r in rows:
        d, t = r["visit_date"], r["slot_time"]
        label = f"{d:%d %b}" + (f" {t:%H:%M}" if t else "")
        if d.weekday() not in days:
            bad.append(f"{label} (day removed)")
        elif model == Offering.Model.SLOT and (t is None or t.strftime("%H:%M") not in slot_times):
            bad.append(f"{label} (time removed)")
        elif model == Offering.Model.TICKET and t is not None:
            bad.append(f"{label} (time slots removed)")
        elif r["u"] > capacity:
            bad.append(f"{label} ({r['u']} booked)")
    return sorted(bad)


@transaction.atomic
def save_listing(partner, place, data: dict, offering_id=None) -> dict:
    o = None
    if offering_id:
        o = Offering.objects.select_for_update().filter(attraction=place, pk=offering_id).first()
        if o is None:
            raise DomainError("Package not found.", code="not_found", status_code=404)
        if set(data) <= {"is_active"}:
            o.is_active = bool(data.get("is_active"))
            o.save(update_fields=["is_active", "updated_at"])
            return listing(place, o.id)

    def val(k, default=None):
        return data[k] if k in data else (getattr(o, k) if o is not None else default)

    allowed = [v for v, _ in Offering.Kind.choices if not _is_travel(partner) or v in TRAVEL_KINDS]
    kind = val("kind", "tour")
    if kind not in allowed:
        _err("kind", "Choose what you’re selling.")
    name = str(val("name", "") or "").strip()[:120]
    if len(name) < 3:
        _err("name", "Name the package customers will see.")
    if place.offerings.filter(name__iexact=name).exclude(pk=o.pk if o else None).exists():
        _err("name", "You already have a package with this name.")
    model = val("booking_model", Offering.Model.SLOT)
    if model not in Offering.Model.values:
        _err("bookingModel", "Choose fixed start times or any time that day.")
    days = sorted({int(d) for d in (val("days", []) or []) if str(d).isdigit() and 0 <= int(d) <= 6})
    if not days:
        _err("days", "Choose the days it runs.")
    slots = _slot_times(val("slot_times", [])) if model == Offering.Model.SLOT else []
    if model == Offering.Model.SLOT and not slots:
        _err("slotTimes", "Add at least one start time.")
    capacity = _int(val("capacity", None), "capacity", 1, 5000)
    max_per = _int(val("max_per_booking", 10), "maxPerBooking", 1, 50)
    if max_per > capacity:
        _err("maxPerBooking", "Can’t be more than the capacity.")
    itinerary = []
    for i, step in enumerate(val("itinerary", []) or []):
        title = str((step or {}).get("title") or "").strip()[:80]
        detail = str((step or {}).get("detail") or "").strip()[:600]
        if not title and not detail:
            continue
        if not title:
            _err("itinerary", f"Step {i + 1} needs a title.")
        itinerary.append({"title": title, "detail": detail})
    if len(itinerary) > 30:
        _err("itinerary", "Up to 30 steps.")
    fields = dict(
        kind=kind, name=name, description=str(val("description", "") or "").strip()[:400], booking_model=model, days=days, slot_times=slots,
        capacity=capacity, max_per_booking=max_per, includes=_texts(val("includes", []), "includes", 20),
        excludes=_texts(val("excludes", []), "excludes", 20), itinerary=itinerary,
        pickup_points=_texts(val("pickup_points", []), "pickupPoints", 12, 120),
        duration_minutes=_int(val("duration_minutes", None), "durationMinutes", 15, 60 * 24 * 30, blank_ok=True),
        min_age=_int(val("min_age", None), "minAge", 0, 99, blank_ok=True),
        requirements=str(val("requirements", "") or "").strip()[:200],
        book_ahead_days=_int(val("book_ahead_days", 60), "bookAheadDays", 1, 365),
        tax_percent=_money(val("tax_percent", 0), "taxPercent", Decimal("0"), Decimal("28")),
        is_active=bool(val("is_active", True)),
    )
    if o is not None:
        bad = _future_conflicts(o, capacity, days, slots, model)
        if bad:
            raise ConflictError("Customers have booked dates this change would drop or overbook: " + ", ".join(bad[:6]) + ("…" if len(bad) > 6 else "")
                                + ". Keep those, or cancel those bookings first.", code="bookings_affected", details={"dates": bad})
        for k, v in fields.items():
            setattr(o, k, v)
        o.save()
    else:
        o = Offering.objects.create(attraction=place, position=place.offerings.count(), **fields)
    if "prices" in data or not o.prices.exists():
        _save_prices(o, data.get("prices") or [])
    return listing(place, o.id)


def _save_prices(o, rows) -> None:
    seen, out = set(), []
    for r in rows:
        v = (r or {}).get("visitor")
        if v not in Price.Visitor.values or v in seen:
            _err("prices", "Each traveller type once.")
        seen.add(v)
        out.append(Price(offering=o, visitor=v, label=str(r.get("label") or "").strip()[:60], note=str(r.get("note") or "").strip()[:100],
                         amount=_money(r.get("amount"), f"price_{v}", Decimal("0"), Decimal("500000")),
                         units=_int(r.get("units", 0 if v == "infant" else 4 if v == "family" else 1), "prices", 0, 10), position=len(out)))
    if not out:
        _err("prices", "Add at least one price.")
    if all(p.units == 0 for p in out):
        _err("prices", "At least one price must use a place.")
    o.prices.all().delete()
    Price.objects.bulk_create(out)


# --- closures -------------------------------------------------------------------------------------------------

@transaction.atomic
def add_closure(place, data: dict) -> dict:
    d = parse_date(str(data.get("date") or ""))
    if d is None or d < bk.today():
        _err("date", "Choose today or a later date.")
    if Closure.objects.filter(attraction=place, date=d).exists():
        _err("date", "You’re already closed that day.")
    reason = str(data.get("reason") or "").strip()[:120]
    booked = list(ExperienceBooking.objects.select_for_update().filter(attraction=place, visit_date=d, status=S.CONFIRMED))
    if booked and not data.get("cancel_bookings"):
        raise ConflictError(f"{len(booked)} booking{'s' if len(booked) != 1 else ''} on {d:%d %b}. Closing cancels and refunds "
                            f"{'them' if len(booked) != 1 else 'it'} in full.", code="bookings_affected", details={"bookings": len(booked)})
    if booked and len(reason) < 4:
        _err("reason", "Tell customers why you’re closed.")
    Closure.objects.create(attraction=place, date=d, reason=reason)
    for b in booked:
        _provider_cancel(b, reason or "Closed that day")
    return {"cancelled": len(booked)}


def remove_closure(place, closure_id) -> None:
    c = Closure.objects.filter(attraction=place, pk=closure_id, date__gte=bk.today()).first()
    if c is None:
        raise DomainError("Closure not found.", code="not_found", status_code=404)
    c.delete()


# --- bookings -------------------------------------------------------------------------------------------------

def _bookings_qs(place):
    return ExperienceBooking.objects.filter(attraction=place).exclude(status__in=[S.PENDING_PAYMENT, S.FAILED]).select_related("offering")


def _start(b):
    return bk.starts_at(b.visit_date, b.slot_time, b.attraction)


def _refund_label(b) -> dict | None:
    if b.status != S.CANCELLED:
        return None
    if b.refunded:
        return {"status": "refunded", "label": "Refunded" if b.refunded == b.total else "Partly refunded", "amount": f"{b.refunded:.2f}"}
    return {"status": "none", "label": "No refund" if b.payment_status == ExperienceBooking.PaymentStatus.PAID else "Nothing was charged", "amount": "0.00"}


def _booking_item(b) -> dict:
    now = timezone.now()
    start = _start(b)
    upcoming = b.status == S.CONFIRMED and start > now
    return {
        "id": str(b.id), "number": b.number, "title": b.offering.name, "offeringId": str(b.offering_id), "date": b.visit_date.isoformat(),
        "slot": b.slot_time.strftime("%H:%M") if b.slot_time else None, "startsAt": start.isoformat(), "travellers": b.visitors,
        "lines": [{"label": ln.get("label") or ln.get("visitor"), "qty": ln.get("qty")} for ln in b.lines],
        "lead": b.lead_name, "phone": b.lead_phone if b.status == S.CONFIRMED else "", "pickup": b.pickup_point, "names": b.visitor_names,
        "total": f"{b.total:.2f}", "status": b.status, "statusLabel": b.get_status_display(), "paymentLabel": b.get_payment_status_display(),
        "checkedInAt": b.checked_in_at.isoformat() if b.checked_in_at else None, "cancelledAt": b.cancelled_at.isoformat() if b.cancelled_at else None,
        "cancelReason": b.cancel_reason, "cancelledBy": "You" if b.cancelled_by_provider else ("Customer" if b.cancelled_at else ""),
        "refund": _refund_label(b), "canCancel": upcoming and not b.checked_in_at,
        "canCheckIn": b.status == S.CONFIRMED and not b.checked_in_at and b.visit_date == bk.today(),
    }


VIEWS = [("today", "Today"), ("upcoming", "Upcoming"), ("completed", "Completed"), ("cancelled", "Cancelled")]


def _view(qs, view):
    t = bk.today()
    if view == "today":
        return qs.filter(visit_date=t)
    if view == "upcoming":
        return qs.filter(status=S.CONFIRMED, visit_date__gt=t)
    if view == "completed":
        return qs.filter(Q(status=S.COMPLETED) | Q(status=S.CONFIRMED, visit_date__lt=t))
    if view == "cancelled":
        return qs.filter(status=S.CANCELLED)
    return qs


def bookings(place, view="today", q="", page=1) -> dict:
    base = _bookings_qs(place)
    counts = {k: _view(base, k).count() for k, _ in VIEWS}
    view = view if view in counts else "today"
    qs = _view(base, view)
    q = (q or "").strip()
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(lead_name__icontains=q) | Q(lead_phone__icontains=q) | Q(entry_code__iexact=q)
                       | Q(offering__name__icontains=q))
    asc = view in ("today", "upcoming")
    page = max(1, int(page or 1))
    total = qs.count()
    rows = qs.order_by(*(("visit_date", "slot_time") if asc else ("-visit_date", "-slot_time")))[(page - 1) * PAGE: page * PAGE]
    return {"views": [{"key": k, "label": l, "count": counts[k]} for k, l in VIEWS], "results": [_booking_item(b) for b in rows],
            "page": page, "total": total, "hasMore": page * PAGE < total}


def booking_detail(place, booking_id) -> dict:
    b = _bookings_qs(place).prefetch_related("events").filter(pk=booking_id).first()
    if b is None:
        raise DomainError("Booking not found.", code="not_found", status_code=404)
    return {**_booking_item(b), "email": b.lead_email if b.status == S.CONFIRMED else "", "subtotal": f"{b.subtotal:.2f}",
            "discount": f"{b.discount:.2f}", "offer": b.offer_title, "tax": f"{b.tax:.2f}",
            "policy": bk.policy_text(b.refundable, b.free_cancel_until, b.cancel_fee_percent),
            "timeline": [{"label": e.get_to_display() + (f" · {e.note}" if e.note else ""), "at": e.created_at.isoformat()} for e in b.events.all()]
                        + ([{"label": "Checked in", "at": b.checked_in_at.isoformat()}] if b.checked_in_at else [])}


def _provider_cancel(b, reason: str) -> None:
    """The provider cancels: the customer always gets everything back, whatever the booking's own policy says."""
    from apps.payments.models import Payment
    from apps.wallet import services as wallet

    refund = Decimal("0")
    if b.payment_status == ExperienceBooking.PaymentStatus.PAID and b.total > 0:
        payment = b.payments.filter(status=Payment.Status.CAPTURED).first()
        if payment is None:
            raise ConflictError(f"The payment for {b.number} wasn’t found. Contact support.", code="payment_missing")
        refund = b.total
        wallet.refund(b.customer, refund, payment, f"Booking {b.number} cancelled by {b.attraction.name}")
        payment.status = Payment.Status.REFUNDED
        payment.save(update_fields=["status", "updated_at"])
        b.payment_status = ExperienceBooking.PaymentStatus.REFUNDED
    b.refunded = refund
    b.status, b.cancelled_at, b.cancel_reason, b.cancelled_by_provider, b.hold_expires_at = S.CANCELLED, timezone.now(), reason[:200], True, None
    b.save(update_fields=["status", "cancelled_at", "cancel_reason", "cancelled_by_provider", "refunded", "payment_status", "hold_expires_at", "updated_at"])
    bk._event(b, S.CANCELLED, f"Cancelled by {b.attraction.name}: {reason}")
    bk._note(b, f"{b.attraction.name} cancelled your booking",
             f"{b.title}: {reason}." + (f" ₹{refund:,.2f} is back in your Click. Wallet." if refund else ""))


@transaction.atomic
def cancel_booking(place, booking_id, data: dict) -> dict:
    reason = str(data.get("reason") or "").strip()
    if len(reason) < 4:
        _err("reason", "Tell the customer why.")
    b = ExperienceBooking.objects.select_for_update().select_related("attraction", "customer", "offering").filter(attraction=place, pk=booking_id).first()
    if b is None:
        raise DomainError("Booking not found.", code="not_found", status_code=404)
    if b.status != S.CONFIRMED:
        raise ConflictError(f"This booking is {b.get_status_display().lower()}.", code="not_cancellable")
    if b.checked_in_at or _start(b) <= timezone.now():
        raise ConflictError("The trip has started; this booking can’t be cancelled now.", code="not_cancellable")
    _provider_cancel(b, reason)
    return booking_detail(place, b.id)


def check_in(partner, place, data: dict) -> dict:
    raw = str(data.get("code") or "").strip().upper()
    if len(raw) < 6:
        _err("code", "Enter the 8-character entry code or the booking number.")
    if raw.startswith("BKG-"):
        b = ExperienceBooking.objects.filter(attraction__provider=partner, number=raw).first()
        if b is None:
            return {"valid": False, "code": "not_found", "message": "No booking with this number.", "booking": None}
        raw = b.entry_code or ""
    try:
        b = bk.check_in(partner, raw)
    except DomainError as e:  # ConflictError is a DomainError
        found = ExperienceBooking.objects.select_related("offering", "attraction").filter(attraction__provider=partner, entry_code=raw).first()
        return {"valid": False, "code": e.error_code, "message": str(e.detail), "booking": _booking_item(found) if found else None}
    b = ExperienceBooking.objects.select_related("offering", "attraction").get(pk=b.pk)
    return {"valid": True, "code": "valid", "message": f"Checked in · {b.visitors} traveller{'s' if b.visitors != 1 else ''}.", "booking": _booking_item(b)}


# --- trips by day (manifest) ----------------------------------------------------------------------------------

def trips(place, day: str | None = None) -> dict:
    d = parse_date(day or "") or bk.today()
    out = []
    for o in place.offerings.filter(is_active=True).prefetch_related("prices"):
        state = bk.day_state(o, d) if d >= bk.today() else ("open" if d.weekday() in (o.days or []) else "not_running")
        times = [bk._t(s) for s in o.slot_times] if o.booking_model == Offering.Model.SLOT else [None]
        rows = list(ExperienceBooking.objects.filter(offering=o, visit_date=d, status__in=[S.CONFIRMED, S.COMPLETED]).select_related("offering", "attraction"))
        if state != "open" and not rows:
            continue
        for t in times:
            here = [b for b in rows if b.slot_time == t]
            if state != "open" and not here:
                continue
            pickups = defaultdict(int)
            for b in here:
                pickups[b.pickup_point or "Meet at start"] += b.visitors
            booked = sum(b.units for b in here)
            out.append({"offeringId": str(o.id), "title": o.name, "kindLabel": o.get_kind_display(), "time": t.strftime("%H:%M") if t else None,
                        "startsAt": bk.starts_at(d, t, place).isoformat(), "capacity": o.capacity, "booked": booked,
                        "travellers": sum(b.visitors for b in here), "checkedIn": sum(b.visitors for b in here if b.checked_in_at),
                        "closed": state == "closed", "pickups": [{"point": k, "travellers": v} for k, v in sorted(pickups.items())],
                        "bookings": [_booking_item(b) for b in sorted(here, key=lambda x: (x.pickup_point, x.lead_name))]})
    out.sort(key=lambda x: (x["time"] or "00:00", x["title"]))
    closure = place.closures.filter(date=d).first()
    return {"date": d.isoformat(), "closed": closure.reason or "Closed" if closure else None, "trips": out,
            "summary": {"trips": len([x for x in out if x["booked"]]), "travellers": sum(x["travellers"] for x in out),
                        "checkedIn": sum(x["checkedIn"] for x in out)}}


# --- photos ---------------------------------------------------------------------------------------------------

def _photo(img) -> dict:
    from django.core.files.storage import default_storage

    small = (img.renditions or {}).get("320")
    return {"id": str(img.id), "url": img.url, "thumb": default_storage.url(small) if small else img.url, "caption": img.caption, "position": img.position}


def photos(place) -> dict:
    return {"photos": [_photo(i) for i in place.images.all()], "max": MAX_PHOTOS}


@transaction.atomic
def add_photo(place, upload, caption: str = "") -> dict:
    from django.core.files.storage import default_storage

    from apps.catalog.images import encode_renditions

    if upload is None:
        _err("file", "Choose a photo.")
    if place.images.count() >= MAX_PHOTOS:
        raise ConflictError(f"Up to {MAX_PHOTOS} photos. Remove one first.", code="too_many_photos")
    renditions, w, h = encode_renditions(upload, f"experiences/{place.id}/{uuid.uuid4().hex}")
    largest = renditions[str(max(int(k) for k in renditions))] if renditions else None
    AttractionImage.objects.create(attraction=place, url=default_storage.url(largest), renditions=renditions, caption=caption.strip()[:140],
                                   credit=place.name[:140], position=place.images.count())
    return photos(place)


@transaction.atomic
def update_photo(place, photo_id, data: dict) -> dict:
    img = place.images.filter(pk=photo_id).first()
    if img is None:
        raise DomainError("Photo not found.", code="not_found", status_code=404)
    if "caption" in data:
        img.caption = str(data.get("caption") or "").strip()[:140]
        img.save(update_fields=["caption", "updated_at"])
    if data.get("make_cover"):
        rest = [i for i in place.images.exclude(pk=img.pk)]
        img.position = 0
        img.save(update_fields=["position", "updated_at"])
        for n, i in enumerate(rest, start=1):
            if i.position != n:
                i.position = n
                i.save(update_fields=["position", "updated_at"])
    return photos(place)


def remove_photo(place, photo_id) -> dict:
    from apps.catalog.images import delete_files

    img = place.images.filter(pk=photo_id).first()
    if img is None:
        raise DomainError("Photo not found.", code="not_found", status_code=404)
    if not img.renditions:
        raise ConflictError("This photo was added by Click. Ask support to change it.", code="not_yours")
    delete_files(img)
    img.delete()
    return photos(place)


# --- offers, policy, reviews ----------------------------------------------------------------------------------

def _offer(o, used) -> dict:
    now = timezone.now()
    state = "paused" if not o.is_active else "ended" if o.ends_at <= now else "scheduled" if o.starts_at > now else "live"
    return {"id": str(o.id), "title": o.title, "code": o.code, "percent": o.percent, "maxDiscount": f"{o.max_discount:.2f}" if o.max_discount else None,
            "minAmount": f"{o.min_amount:.2f}", "startsAt": o.starts_at.isoformat(), "endsAt": o.ends_at.isoformat(), "isActive": o.is_active,
            "state": state, "uses": used.get(o.title, 0)}


def offers(place) -> dict:
    used = dict(ExperienceBooking.objects.filter(attraction=place, status__in=[S.CONFIRMED, S.COMPLETED]).exclude(offer_title="")
                .values("offer_title").annotate(n=Count("id")).values_list("offer_title", "n"))
    return {"offers": [_offer(o, used) for o in ExperienceOffer.objects.filter(attraction=place).order_by("-created_at")],
            "note": "Your offers apply only to your listing and you fund the discount. Without a code they apply automatically."}


@transaction.atomic
def save_offer(place, data: dict, offer_id=None) -> dict:
    if offer_id:
        o = ExperienceOffer.objects.filter(attraction=place, pk=offer_id).first()
        if o is None:
            raise DomainError("Offer not found.", code="not_found", status_code=404)
        o.is_active = bool(data.get("is_active"))
        o.save(update_fields=["is_active", "updated_at"])
        return offers(place)
    title = str(data.get("title") or "").strip()[:100]
    if len(title) < 3:
        _err("title", "Name the offer.")
    code = re.sub(r"[^A-Z0-9]", "", str(data.get("code") or "").upper())[:20]
    if code and ExperienceOffer.objects.filter(code__iexact=code, is_active=True, ends_at__gt=timezone.now()).exists():
        _err("code", "This code is already in use.")
    pct = _int(data.get("percent"), "percent", 5, 50)
    now = timezone.now()
    ends = parse_datetime(str(data.get("ends_at") or "")) or (datetime.combine(d, datetime.max.time()) if (d := parse_date(str(data.get("ends_at") or ""))) else None)
    if ends is None:
        _err("endsAt", "Choose when the offer ends.")
    if timezone.is_naive(ends):
        ends = timezone.make_aware(ends, bk.tz())
    if ends <= now or ends > now + timedelta(days=90):
        _err("endsAt", "Offers can run up to 90 days.")
    ExperienceOffer.objects.create(attraction=place, group=place.group, title=title, code=code, percent=pct,
                                   max_discount=_money(data["max_discount"], "maxDiscount", Decimal("10"), Decimal("50000")) if data.get("max_discount") else None,
                                   min_amount=_money(data.get("min_amount") or 0, "minAmount"), starts_at=now, ends_at=ends, is_active=True)
    return offers(place)


def save_policy(place, data: dict) -> dict:
    place.refundable = bool(data.get("refundable", place.refundable))
    place.free_cancel_hours = _int(data.get("free_cancel_hours", place.free_cancel_hours), "freeCancelHours", 0, 720)
    place.cancel_fee_percent = _int(data.get("cancel_fee_percent", place.cancel_fee_percent), "cancelFeePercent", 0, 100)
    place.save(update_fields=["refundable", "free_cancel_hours", "cancel_fee_percent", "updated_at"])
    return {"refundable": place.refundable, "freeCancelHours": place.free_cancel_hours, "cancelFeePercent": place.cancel_fee_percent,
            "text": bk.policy_text(place.refundable, timezone.now() if place.free_cancel_hours else None, place.cancel_fee_percent),
            "note": "Applies to new bookings. Existing bookings keep the policy they were booked under."}


def reviews(place) -> dict:
    rows = ExperienceReview.objects.filter(attraction=place, is_published=True).select_related("booking__offering", "customer__user")[:100]
    dist = {n: 0 for n in range(1, 6)}
    for r in ExperienceReview.objects.filter(attraction=place, is_published=True).values("rating").annotate(n=Count("id")):
        dist[r["rating"]] = r["n"]
    return {"average": f"{place.rating_average:.1f}" if place.rating_count else None, "count": place.rating_count,
            "distribution": [{"stars": s, "count": dist[s]} for s in range(5, 0, -1)],
            "reviews": [{"id": str(r.id), "rating": r.rating, "comment": r.comment, "title": r.booking.offering.name,
                         "name": (r.customer.user.full_name or "Traveller").split()[0], "at": r.created_at.isoformat()} for r in rows]}


# --- insights -------------------------------------------------------------------------------------------------

def insights(place, days=30) -> dict:
    days = days if days in (7, 30, 90) else 30
    t = bk.today()
    lo = t - timedelta(days=days - 1)
    qs = ExperienceBooking.objects.filter(attraction=place, visit_date__gte=lo, visit_date__lte=t)
    done = qs.filter(status__in=[S.CONFIRMED, S.COMPLETED])
    agg = done.aggregate(n=Count("id"), v=Sum("visitors"), u=Sum("units"), rev=Sum("total"), ci=Count("id", filter=Q(checked_in_at__isnull=False)))
    cancelled = qs.filter(status=S.CANCELLED).aggregate(n=Count("id"), by_you=Count("id", filter=Q(cancelled_by_provider=True)), ref=Sum("refunded"))
    closed = set(place.closures.filter(date__gte=lo, date__lte=t).values_list("date", flat=True))
    per = []
    total_cap = 0
    for o in place.offerings.all():
        slots = max(1, len(o.slot_times)) if o.booking_model == Offering.Model.SLOT else 1
        cap = sum(o.capacity * slots for i in range(days) if (d := lo + timedelta(days=i)).weekday() in (o.days or []) and d not in closed)
        total_cap += cap
        r = done.filter(offering=o).aggregate(n=Count("id"), v=Sum("visitors"), u=Sum("units"), rev=Sum("total"))
        per.append({"title": o.name, "bookings": r["n"], "travellers": r["v"] or 0, "revenue": f"{r['rev'] or 0:.2f}",
                    "occupancy": round((r["u"] or 0) * 100 / cap, 1) if cap else None})
    weekday = [0] * 7
    for r in done.values("visit_date").annotate(v=Sum("visitors")):
        weekday[r["visit_date"].weekday()] += r["v"]
    lead = [max(0, (b.visit_date - timezone.localtime(b.created_at, bk.tz()).date()).days) for b in done.only("visit_date", "created_at")[:500]]
    n = agg["n"] or 0
    return {
        "days": days, "bookings": n, "travellers": agg["v"] or 0, "revenue": f"{agg['rev'] or 0:.2f}",
        "avgBooking": f"{(agg['rev'] or 0) / n:.2f}" if n else None, "occupancy": round((agg["u"] or 0) * 100 / total_cap, 1) if total_cap else None,
        "checkInRate": round(agg["ci"] * 100 / n) if n else None, "cancelled": cancelled["n"], "cancelledByYou": cancelled["by_you"],
        "refunded": f"{cancelled['ref'] or 0:.2f}", "avgLeadDays": round(sum(lead) / len(lead), 1) if lead else None,
        "packages": sorted(per, key=lambda x: -Decimal(x["revenue"])), "weekdays": [{"day": WEEKDAYS[i], "travellers": weekday[i]} for i in range(7)],
        "rating": f"{place.rating_average:.1f}" if place.rating_count else None, "ratingCount": place.rating_count,
        "note": "From trips dated in this period (confirmed and completed bookings). Revenue is what customers paid, before refunds of cancelled bookings.",
    }

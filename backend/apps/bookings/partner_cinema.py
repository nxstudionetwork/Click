"""
Cinema mode of Click Partner (cinema halls, theatres, show venues): show schedule and creation, screens and seat
layouts, bookings, ticket entry, cancellations and refunds, food & drinks, offers and insights.

Everything works on the same rows the Customer App books against (apps.bookings: Event, Screen, Show, Booking,
BookedSeat, SeatHold, ConcessionItem, ShowOffer), so a show the venue creates is bookable at once, a seat the venue
blocks can no longer be sold, and a cancellation refunds customers through the shared payments flow. Titles (movies
and live shows) come from Click's catalogue; venues schedule them, they don't invent them.

Show state shown to the venue: scheduled -> selling -> almost_full -> full -> running -> completed, or cancelled.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.core import signing
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from apps.core.api.exceptions import ConflictError, DomainError

from .models import BookedSeat, Booking, ConcessionItem, Event, HeldSeat, Screen, Show, ShowOffer, Venue

CLEANUP = timedelta(minutes=15)  # gap kept free on a screen between two shows
DEFAULT_RUNTIME = 150
MAX_AHEAD_DAYS = 60
ALMOST_FULL = 80
PAGE = 25
STATE_LABELS = {"scheduled": "Scheduled", "selling": "Selling", "almost_full": "Almost full", "full": "Full",
                "running": "Running", "completed": "Completed", "cancelled": "Cancelled"}


def _tz():
    from apps.partners.workspace.base import BUSINESS_TZ

    return BUSINESS_TZ


def _local(dt):
    return timezone.localtime(dt, _tz())


def _today():
    return _local(timezone.now()).date()


def _err(field, msg):
    raise DomainError("Please check the highlighted fields.", code="validation_error", details={field: [msg]})


def _money(v, field, lo=Decimal("0"), hi=Decimal("100000")):
    try:
        v = Decimal(str(v)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError):
        _err(field, "Enter an amount.")
    if v < lo or v > hi:
        _err(field, f"Enter an amount between ₹{lo:,.0f} and ₹{hi:,.0f}.")
    return v


def _int(v, field, lo, hi, msg=None):
    try:
        n = int(v)
    except (TypeError, ValueError):
        _err(field, msg or "Enter a number.")
    if not lo <= n <= hi:
        _err(field, msg or f"Enter a number from {lo} to {hi}.")
    return n


def _split(v: str) -> list[str]:
    return [x.strip() for x in (v or "").split(",") if x.strip()]


def require_cinema(user, venue_id=None):
    from apps.partners.services import configuration_for, require_owned_partner

    partner = require_owned_partner(user)
    if not partner.is_onboarded:
        raise DomainError("Finish setting up your Partner profile first.", code="onboarding_incomplete", status_code=409)
    if configuration_for(partner.category)["home"].get("mode") != "cinema":
        raise DomainError("Cinema tools are for cinema and show venue partners.", code="not_cinema", status_code=403)
    venues = Venue.objects.filter(partner_link__partner=partner).order_by("name")
    venue = venues.filter(pk=venue_id).first() if venue_id else venues.first()
    if venue is None:
        raise DomainError("Your venue isn’t listed on Click yet. Click connects it after verification.", code="not_connected", status_code=409)
    return partner, venue


# --- shows ---------------------------------------------------------------------------------------------------

def _runtime(show) -> int:
    return show.event.duration_minutes or DEFAULT_RUNTIME


def _ends(show):
    return show.starts_at + timedelta(minutes=_runtime(show))


def _state(show, sold: int, cap: int, now=None) -> str:
    now = now or timezone.now()
    if show.status == Show.Status.CANCELLED:
        return "cancelled"
    if now >= _ends(show):
        return "completed"
    if now >= show.starts_at:
        return "running"
    if cap and sold >= cap:
        return "full"
    if cap and sold * 100 >= cap * ALMOST_FULL:
        return "almost_full"
    return "selling" if sold else "scheduled"


def _show_stats(show_ids) -> dict:
    """show id -> {sold, checked_in, revenue, food, bookings} from active seats and confirmed bookings."""
    out = {sid: {"sold": 0, "checked_in": 0, "revenue": Decimal("0"), "food": Decimal("0"), "bookings": 0} for sid in show_ids}
    for r in BookedSeat.objects.filter(show_id__in=show_ids, is_active=True).values("show_id").annotate(n=Count("id")):
        out[r["show_id"]]["sold"] = r["n"]
    for r in (Booking.objects.filter(show_id__in=show_ids, status=Booking.Status.CONFIRMED).values("show_id")
              .annotate(rev=Sum("subtotal"), food=Sum("concessions_total"), n=Count("id"))):
        o = out[r["show_id"]]
        o.update(revenue=r["rev"] or Decimal("0"), food=r["food"] or Decimal("0"), bookings=r["n"])
    for r in (BookedSeat.objects.filter(show_id__in=show_ids, is_active=True, booking__checked_in_at__isnull=False)
              .values("show_id").annotate(n=Count("id"))):
        out[r["show_id"]]["checked_in"] = r["n"]
    return out


def _prices(show) -> list[dict]:
    if show.screen_ref_id:
        names = show.screen_ref.tier_names()
        used = []
        for r in show.screen_ref.layout.get("rows", []):
            if r["tier"] not in used:
                used.append(r["tier"])
        return [{"tier": t, "name": names.get(t, t.title()), "price": f"{Decimal(str(show.tier_prices.get(t, show.price))):.2f}"} for t in used]
    out = [{"tier": "standard", "name": "Standard", "price": f"{show.price:.2f}"}]
    if show.premium_rows:
        out.append({"tier": "premium", "name": "Premium", "price": f"{show.premium_price:.2f}"})
    return out


def _show_item(s, st: dict, now=None) -> dict:
    cap = s.capacity
    state = _state(s, st["sold"], cap, now)
    return {
        "id": str(s.id), "title": s.event.title, "eventId": str(s.event_id), "poster": s.event.poster_url,
        "certification": s.event.certification, "screen": s.screen_ref.name if s.screen_ref_id else s.screen,
        "screenId": str(s.screen_ref_id) if s.screen_ref_id else None, "startsAt": s.starts_at.isoformat(), "endsAt": _ends(s).isoformat(),
        "runtime": _runtime(s), "language": s.language, "format": s.format, "state": state, "stateLabel": STATE_LABELS[state],
        "sold": st["sold"], "capacity": cap, "available": max(0, cap - st["sold"]), "checkedIn": st["checked_in"],
        "occupancy": round(st["sold"] * 100 / cap) if cap else 0, "revenue": f"{st['revenue']:.2f}", "food": f"{st['food']:.2f}",
        "bookings": st["bookings"], "prices": _prices(s), "cancelReason": s.cancel_reason,
        "editable": state in ("scheduled", "selling", "almost_full", "full"),
    }


def _venue_shows(venue):
    return Show.objects.filter(venue=venue).select_related("event", "screen_ref")


def schedule(venue, partner, start: str | None = None, days=1, screen_id=None) -> dict:
    d = parse_date(start or "") or _today()
    days = max(1, min(int(days or 1), 14))
    tz = _tz()
    lo = datetime.combine(d, datetime.min.time(), tz)
    hi = lo + timedelta(days=days)
    qs = _venue_shows(venue).filter(starts_at__gte=lo, starts_at__lt=hi)
    if screen_id:
        qs = qs.filter(screen_ref_id=screen_id)
    shows = list(qs.order_by("starts_at"))
    stats = _show_stats([s.id for s in shows])
    now = timezone.now()
    items = [_show_item(s, stats[s.id], now) for s in shows]
    live = [i for i in items if i["state"] != "cancelled"]
    return {
        "venue": {"id": str(venue.id), "name": venue.name, "locality": venue.locality, "isOpen": partner.is_available},
        "from": d.isoformat(), "days": days, "shows": items,
        "screens": [{"id": str(x.id), "name": x.name} for x in venue.screens.all()],
        "summary": {"shows": len(live), "sold": sum(i["sold"] for i in live), "capacity": sum(i["capacity"] for i in live),
                    "revenue": f"{sum(Decimal(i['revenue']) for i in live):.2f}"},
    }


def _parse_start(v):
    dt = parse_datetime(str(v or ""))
    if dt is None:
        _err("startsAt", "Choose a date and start time.")
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, _tz())
    return dt


def _clash(screen, starts, runtime, exclude=None):
    """Another live show on this screen overlapping [start, end + cleanup)."""
    end = starts + timedelta(minutes=runtime)
    near = (Show.objects.filter(screen_ref=screen, status=Show.Status.SCHEDULED, starts_at__lt=end + CLEANUP,
                                starts_at__gt=starts - timedelta(hours=8)).select_related("event"))
    if exclude is not None:
        near = near.exclude(pk=exclude.pk)
    for o in near:
        if o.starts_at < end + CLEANUP and _ends(o) + CLEANUP > starts:
            return o
    return None


def _tier_prices(screen, rows) -> dict:
    used = {r["tier"] for r in screen.layout.get("rows", [])}
    names = screen.tier_names()
    given = {}
    for r in rows or []:
        if isinstance(r, dict) and r.get("tier") in used:
            given[r["tier"]] = _money(r.get("price"), f"price_{r['tier']}", Decimal("50"), Decimal("5000"))
    missing = [names.get(t, t) for t in used if t not in given]
    if missing:
        _err("prices", f"Set a ticket price for {', '.join(sorted(missing))}.")
    return given


@transaction.atomic
def save_show(venue, data: dict, show_id=None) -> dict:
    show = None
    if show_id:
        show = Show.objects.select_for_update(of=("self",)).select_related("event", "screen_ref").filter(venue=venue, pk=show_id).first()
        if show is None:
            raise DomainError("Show not found.", code="not_found", status_code=404)
        st = _show_stats([show.id])[show.id]
        if _state(show, st["sold"], show.capacity) in ("cancelled", "running", "completed"):
            raise ConflictError("This show can’t be changed any more.", code="show_locked")
        has_bookings = st["sold"] > 0 or HeldSeat.objects.filter(show=show, hold__expires_at__gt=timezone.now()).exists()
    else:
        has_bookings = False

    if show is not None and has_bookings:
        # Customers already hold tickets: only prices for seats not yet sold can change (sold seats keep their price).
        changed = [f for f, k, cur in (("eventId", "event_id", show.event_id), ("screenId", "screen_id", show.screen_ref_id),
                                       ("language", "language", show.language), ("format", "format", show.format))
                   if data.get(k) not in (None, "") and str(data[k]) != str(cur or "")]
        if data.get("starts_at") and _parse_start(data["starts_at"]) != show.starts_at:
            changed.append("startsAt")
        if changed:
            raise ConflictError("Customers have booked this show. You can change prices for unsold seats, or cancel the show "
                                "(everyone is refunded).", code="show_has_bookings", details={c: ["Locked: customers have booked."] for c in changed})
        if "prices" in data:
            prices = _tier_prices(show.screen_ref, data.get("prices")) if show.screen_ref_id else None
            if prices:
                show.tier_prices = {k: f"{v:.2f}" for k, v in prices.items()}
                show.price, show.premium_price = min(prices.values()), max(prices.values())
                show.save(update_fields=["tier_prices", "price", "premium_price", "updated_at"])
        return show_detail(venue, show.id)

    event = _catalogue(venue).filter(pk=data.get("event_id") or (show.event_id if show else None)).first()
    if event is None:
        _err("eventId", "Choose a title from Click’s catalogue.")
    screen = venue.screens.filter(pk=data.get("screen_id") or (show.screen_ref_id if show else None)).first()
    if screen is None:
        _err("screenId", "Choose a screen.")
    starts = _parse_start(data.get("starts_at") or (show.starts_at.isoformat() if show else None))
    now = timezone.now()
    if starts < now + timedelta(minutes=30):
        _err("startsAt", "Shows must start at least 30 minutes from now.")
    if starts > now + timedelta(days=MAX_AHEAD_DAYS):
        _err("startsAt", f"You can schedule up to {MAX_AHEAD_DAYS} days ahead.")
    if event.release_date and _local(starts).date() < event.release_date:
        _err("startsAt", f"{event.title} releases on {event.release_date:%d %b %Y}.")
    formats = _split(screen.formats)
    fmt = str(data.get("format") or (show.format if show else "") or (formats[0] if formats else "2D")).strip()
    if formats and fmt not in formats:
        _err("format", f"{screen.name} plays {', '.join(formats)}.")
    langs = _split(event.languages)
    lang = str(data.get("language") or (show.language if show else "") or (langs[0] if langs else "")).strip()
    if langs and lang not in langs:
        _err("language", f"{event.title} is available in {', '.join(langs)}.")
    prices = _tier_prices(screen, data.get("prices") if "prices" in data or show is None else
                          [{"tier": k, "price": v} for k, v in (show.tier_prices or {}).items()])
    runtime = event.duration_minutes or DEFAULT_RUNTIME
    other = _clash(screen, starts, runtime, exclude=show)
    if other:
        raise ConflictError(f"{screen.name} is busy: {other.event.title} at {_local(other.starts_at):%I:%M %p} "
                            f"(ends {_local(_ends(other)):%I:%M %p}, plus {int(CLEANUP.total_seconds() // 60)} min cleaning).",
                            code="screen_busy", details={"startsAt": ["This screen is busy at that time."]})
    rows = screen.layout.get("rows", [])
    fields = dict(event=event, venue=venue, screen_ref=screen, screen=screen.name, starts_at=starts, language=lang, format=fmt,
                  rows=max(1, min(26, len(rows))), seats_per_row=max(1, min(40, max((int(r["seats"]) for r in rows), default=1))),
                  premium_rows=0, price=min(prices.values()), premium_price=max(prices.values()),
                  tier_prices={k: f"{v:.2f}" for k, v in prices.items()})
    if show is None:
        show = Show.objects.create(**fields)
    else:
        for k, v in fields.items():
            setattr(show, k, v)
        show.save()
    return show_detail(venue, show.id)


@transaction.atomic
def cancel_show(venue, show_id, data: dict) -> dict:
    """The venue cancels a show: every confirmed booking is cancelled and refunded in full, and customers are told why."""
    from apps.notifications.models import NotificationCategory
    from apps.notifications.services import notify
    from apps.payments.services import settle_on_cancel

    reason = str(data.get("reason") or "").strip()[:200]
    if len(reason) < 4:
        _err("reason", "Tell customers why the show is cancelled.")
    show = Show.objects.select_for_update(of=("self",)).select_related("event").filter(venue=venue, pk=show_id).first()
    if show is None:
        raise DomainError("Show not found.", code="not_found", status_code=404)
    if show.status == Show.Status.CANCELLED:
        raise ConflictError("This show is already cancelled.", code="show_cancelled")
    if timezone.now() >= _ends(show):
        raise ConflictError("This show has already finished.", code="show_finished")
    now = timezone.now()
    show.status, show.cancelled_at, show.cancel_reason = Show.Status.CANCELLED, now, reason
    show.save(update_fields=["status", "cancelled_at", "cancel_reason", "updated_at"])
    HeldSeat.objects.filter(show=show).delete()
    n = 0
    for b in Booking.objects.select_for_update().filter(show=show, status=Booking.Status.CONFIRMED).select_related("customer"):
        _cancel(b, "venue", reason, now)
        settle_on_cancel(b.payments.all(), b.customer, f"booking {b.reference}")
        notify(b.customer, NotificationCategory.BOOKINGS, f"Show cancelled: {show.event.title}",
               f"{venue.name} cancelled the {_local(show.starts_at):%d %b, %I:%M %p} show: {reason}. You’ll get a full refund.",
               f"/tickets/{b.id}")
        n += 1
    out = show_detail(venue, show.id)
    out["refunded"] = n
    return out


def _cancel(b, by, reason, now):
    b.status, b.cancelled_at, b.cancelled_by, b.cancel_reason = Booking.Status.CANCELLED, now, by, reason
    b.save(update_fields=["status", "cancelled_at", "cancelled_by", "cancel_reason", "updated_at"])
    b.seats.update(is_active=False)


def _seat_rows(show, sold: dict, held: set) -> list[dict]:
    """The seat map as the venue sees it: sold / checked in / held / blocked / available, row by row."""
    out = []
    if show.screen_ref_id:
        layout_rows = show.screen_ref.layout.get("rows", [])
    else:
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        layout_rows = [{"row": letters[i], "seats": show.seats_per_row,
                        "tier": "premium" if i >= show.rows - show.premium_rows else "standard"} for i in range(show.rows)]
    for r in layout_rows:
        seats = []
        for n in range(1, int(r["seats"]) + 1):
            label = f"{r['row']}{n}"
            if n in r.get("unavailable", []):
                state = "blocked"
            elif label in sold:
                state = "checked_in" if sold[label] else "sold"
            elif label in held:
                state = "held"
            else:
                state = "available"
            seats.append({"n": n, "label": label, "state": state, "accessible": n in r.get("accessible", [])})
        out.append({"row": r["row"], "tier": r["tier"], "gaps": r.get("gaps", []), "seats": seats})
    return out


def show_detail(venue, show_id) -> dict:
    show = _venue_shows(venue).filter(pk=show_id).first()
    if show is None:
        raise DomainError("Show not found.", code="not_found", status_code=404)
    st = _show_stats([show.id])[show.id]
    item = _show_item(show, st)
    sold = {s.label: s.booking.checked_in_at is not None
            for s in BookedSeat.objects.filter(show=show, is_active=True).select_related("booking")}
    held = set(HeldSeat.objects.filter(show=show, hold__expires_at__gt=timezone.now()).values_list("label", flat=True))
    bookings = _bookings_qs(venue).filter(show=show).order_by("-created_at")[:200]
    tiers = show.screen_ref.tier_names() if show.screen_ref_id else {"standard": "Standard", "premium": "Premium"}
    return {**item, "seatMap": _seat_rows(show, sold, held), "held": len(held),
            "tiers": [{"code": k, "name": v} for k, v in tiers.items()], "bookingList": [_booking_item(b) for b in bookings]}


# --- bookings -------------------------------------------------------------------------------------------------

def _bookings_qs(venue):
    return (Booking.objects.filter(show__venue=venue).select_related("show__event", "show__screen_ref", "customer__user")
            .prefetch_related("seats", "payments"))


def _first_name(b) -> str:
    name = (b.customer.user.full_name or "").split()
    return name[0] if name else "Customer"


def _refund(b) -> dict | None:
    if b.status != Booking.Status.CANCELLED:
        return None
    ps = list(b.payments.all())
    refunded = sum((p.amount for p in ps if p.status == "refunded"), Decimal("0"))
    if refunded:
        return {"status": "refunded", "label": "Refunded", "amount": f"{refunded:.2f}"}
    if any(p.status == "captured" for p in ps):
        return {"status": "pending", "label": "Refund pending", "amount": f"{b.total:.2f}"}
    return {"status": "none", "label": "Nothing was charged", "amount": "0.00"}


def _payment(b) -> dict:
    p = next(iter(sorted(b.payments.all(), key=lambda x: x.created_at)), None)
    if p is None:
        return {"status": "none", "label": "No payment"}
    return {"status": p.status, "label": p.get_status_display(), "method": p.get_method_display()}


def _booking_item(b) -> dict:
    seats = [s.label for s in b.seats.all()]
    show = b.show
    now = timezone.now()
    return {
        "id": str(b.id), "reference": b.reference, "title": show.event.title, "showId": str(show.id),
        "screen": show.screen_ref.name if show.screen_ref_id else show.screen, "startsAt": show.starts_at.isoformat(),
        "seats": seats, "tickets": len(seats), "amount": f"{b.subtotal:.2f}", "food": f"{b.concessions_total:.2f}",
        "total": f"{b.total:.2f}", "status": b.status, "statusLabel": b.get_status_display(), "customer": _first_name(b),
        "payment": _payment(b), "checkedInAt": b.checked_in_at.isoformat() if b.checked_in_at else None,
        "cancelledAt": b.cancelled_at.isoformat() if b.cancelled_at else None, "cancelledBy": b.get_cancelled_by_display() if b.cancelled_by else "",
        "cancelReason": b.cancel_reason, "refund": _refund(b), "createdAt": b.created_at.isoformat(),
        "canCancel": b.status == Booking.Status.CONFIRMED and now < show.starts_at and show.status == Show.Status.SCHEDULED,
    }


BOOKING_VIEWS = [("today", "Today"), ("upcoming", "Upcoming"), ("completed", "Completed"), ("cancelled", "Cancelled"), ("refunded", "Refunded")]


def _view_filter(qs, view):
    now = timezone.now()
    tz = _tz()
    lo = datetime.combine(_today(), datetime.min.time(), tz)
    confirmed = qs.filter(status=Booking.Status.CONFIRMED)
    if view == "today":
        return qs.filter(show__starts_at__gte=lo, show__starts_at__lt=lo + timedelta(days=1))
    if view == "upcoming":
        return confirmed.filter(show__starts_at__gt=now)
    if view == "completed":
        return confirmed.filter(show__starts_at__lte=now)
    if view == "cancelled":
        return qs.filter(status=Booking.Status.CANCELLED)
    if view == "refunded":
        return qs.filter(status=Booking.Status.CANCELLED, payments__status="refunded").distinct()
    return qs


def bookings(venue, view="today", q="", page=1) -> dict:
    base = _bookings_qs(venue)
    counts = {k: _view_filter(base, k).count() for k, _ in BOOKING_VIEWS}
    qs = _view_filter(base, view if view in counts else "today")
    q = (q or "").strip()
    if q:
        seat = q.upper().replace(" ", "")
        qs = qs.filter(Q(reference__icontains=q) | Q(show__event__title__icontains=q) | Q(customer__user__full_name__istartswith=q)
                       | Q(show__screen_ref__name__iexact=q) | Q(seats__label=seat[:4])).distinct()
    order = "show__starts_at" if view in ("today", "upcoming") else "-show__starts_at"
    page = max(1, int(page or 1))
    total = qs.count()
    rows = qs.order_by(order, "-created_at")[(page - 1) * PAGE: page * PAGE]
    return {"views": [{"key": k, "label": l, "count": counts[k]} for k, l in BOOKING_VIEWS], "results": [_booking_item(b) for b in rows],
            "page": page, "total": total, "hasMore": page * PAGE < total}


def booking_detail(venue, booking_id) -> dict:
    b = _bookings_qs(venue).prefetch_related("concessions").filter(pk=booking_id).first()
    if b is None:
        raise DomainError("Booking not found.", code="not_found", status_code=404)
    item = _booking_item(b)
    timeline = [{"label": "Booked", "at": b.created_at.isoformat()}]
    p = next(iter(sorted(b.payments.all(), key=lambda x: x.created_at)), None)
    if p is not None and p.status in ("captured", "refunded"):
        timeline.append({"label": f"Paid · {p.get_method_display()}", "at": p.created_at.isoformat()})
    if b.checked_in_at:
        timeline.append({"label": "Entered the venue", "at": b.checked_in_at.isoformat()})
    if b.cancelled_at:
        timeline.append({"label": f"Cancelled by {(b.get_cancelled_by_display() or 'customer').lower()}", "at": b.cancelled_at.isoformat()})
        if item["refund"] and item["refund"]["status"] == "refunded":
            timeline.append({"label": f"Refunded ₹{Decimal(item['refund']['amount']):,.2f}", "at": p.updated_at.isoformat() if p else b.cancelled_at.isoformat()})
    return {**item, "foodItems": [{"name": c.name, "quantity": c.quantity, "total": f"{c.line_total:.2f}"} for c in b.concessions.all()],
            "convenienceFee": f"{b.convenience_fee:.2f}", "tax": f"{b.tax:.2f}", "discount": f"{b.discount:.2f}", "offer": b.offer_title,
            "timeline": sorted(timeline, key=lambda x: x["at"])}


@transaction.atomic
def cancel_booking(venue, booking_id, data: dict) -> dict:
    """The venue cancels one booking before the show (full refund, customer told why)."""
    from apps.notifications.models import NotificationCategory
    from apps.notifications.services import notify
    from apps.payments.services import settle_on_cancel

    reason = str(data.get("reason") or "").strip()[:200]
    if len(reason) < 4:
        _err("reason", "Tell the customer why their booking is cancelled.")
    b = Booking.objects.select_for_update().select_related("show__event", "customer").filter(show__venue=venue, pk=booking_id).first()
    if b is None:
        raise DomainError("Booking not found.", code="not_found", status_code=404)
    if b.status != Booking.Status.CONFIRMED:
        raise ConflictError("This booking is already cancelled.", code="booking_not_cancellable")
    if timezone.now() >= b.show.starts_at:
        raise ConflictError("The show has started; this booking can’t be cancelled now.", code="booking_not_cancellable")
    if b.checked_in_at:
        raise ConflictError("This customer has already entered.", code="booking_not_cancellable")
    _cancel(b, "venue", reason, timezone.now())
    settle_on_cancel(b.payments.all(), b.customer, f"booking {b.reference}")
    notify(b.customer, NotificationCategory.BOOKINGS, f"Booking cancelled: {b.show.event.title}",
           f"{venue.name} cancelled {b.reference}: {reason}. You’ll get a full refund.", f"/tickets/{b.id}")
    return booking_detail(venue, b.id)


# --- ticket entry ---------------------------------------------------------------------------------------------

REF = re.compile(r"^BKG-[A-Z0-9]{8}$")


def _invalid(code, message, b=None):
    return {"valid": False, "code": code, "message": message, "booking": _booking_item(b) if b else None}


@transaction.atomic
def check_in(venue, data: dict) -> dict:
    """Scan (signed Click. ticket) or type (booking ID) a ticket: VALID records entry once; anything else is INVALID with why."""
    from .engagement import TICKET_PREFIX, TICKET_SALT

    raw = str(data.get("code") or "").strip()[:600]
    if not raw:
        _err("code", "Scan or enter a ticket code.")
    show_id = data.get("show_id") or None
    qs = Booking.objects.select_for_update(of=("self",)).select_related("show__event", "show__screen_ref", "customer__user")
    b = None
    if REF.match(raw.upper()):
        b = qs.filter(reference=raw.upper()).first()
    else:
        token = raw[len(TICKET_PREFIX):] if raw.startswith(TICKET_PREFIX) else raw
        try:
            payload = signing.loads(token, salt=TICKET_SALT)
        except signing.BadSignature:
            return _invalid("not_a_ticket", "This isn’t a valid Click. ticket.")
        b = qs.filter(pk=payload.get("b"), reference=payload.get("r")).first()
    if b is None:
        return _invalid("not_found", "No booking with this code.")
    if b.show.venue_id != venue.id:
        return _invalid("other_venue", "This ticket is for another venue.")
    if b.status != Booking.Status.CONFIRMED:
        refund = _refund(b)
        return _invalid("cancelled", "This booking was cancelled" + (" and refunded." if refund and refund["status"] == "refunded" else "."), b)
    show = b.show
    if show.status == Show.Status.CANCELLED:
        return _invalid("show_cancelled", "This show was cancelled.", b)
    if show_id and str(show.id) != str(show_id):
        return _invalid("wrong_show", f"This ticket is for {show.event.title} at {_local(show.starts_at):%I:%M %p, %d %b}.", b)
    now = timezone.now()
    if now < show.starts_at - timedelta(hours=3):
        return _invalid("too_early", f"Entry opens 3 hours before the show ({_local(show.starts_at):%I:%M %p, %d %b}).", b)
    if now > _ends(show):
        return _invalid("expired", "This show has finished; the ticket has expired.", b)
    if b.checked_in_at:
        return _invalid("already_used", f"Already entered at {_local(b.checked_in_at):%I:%M %p}.", b)
    b.checked_in_at = now
    b.save(update_fields=["checked_in_at", "updated_at"])
    b.refresh_from_db()
    return {"valid": True, "code": "valid", "message": f"Entry confirmed · {len(b.seats.filter(is_active=True))} seat(s).",
            "booking": _booking_item(_bookings_qs(venue).get(pk=b.pk))}


# --- screens & seat layouts -----------------------------------------------------------------------------------

def _screen_item(sc, upcoming: int) -> dict:
    idx = sc.seat_index()
    names = sc.tier_names()
    by_tier = {}
    for s in idx.values():
        if not s["unavailable"]:
            by_tier[s["tier"]] = by_tier.get(s["tier"], 0) + 1
    return {"id": str(sc.id), "name": sc.name, "formats": _split(sc.formats), "sound": sc.sound,
            "capacity": sum(by_tier.values()), "blocked": sum(1 for s in idx.values() if s["unavailable"]),
            "accessible": sum(1 for s in idx.values() if s["accessible"]),
            "tiers": [{"code": c, "name": names.get(c, c), "seats": by_tier.get(c, 0)} for c in names] or
                     [{"code": c, "name": c.title(), "seats": n} for c, n in by_tier.items()],
            "layout": sc.layout, "upcomingShows": upcoming}


def screens(venue) -> dict:
    now = timezone.now()
    up = dict(Show.objects.filter(venue=venue, status=Show.Status.SCHEDULED, starts_at__gt=now)
              .values("screen_ref_id").annotate(n=Count("id")).values_list("screen_ref_id", "n"))
    return {"screens": [_screen_item(s, up.get(s.id, 0)) for s in venue.screens.all()],
            "formats": ["2D", "3D", "IMAX", "4DX", "ScreenX", "Live"]}


def _clean_layout(data) -> dict:
    tiers_in = data.get("tiers") or []
    tiers, codes = [], []
    for t in tiers_in:
        code = re.sub(r"[^a-z0-9_]", "", str(t.get("code") or str(t.get("name") or "").lower().replace(" ", "_")))[:10]
        name = str(t.get("name") or "").strip()[:30]
        if not code or not name or code in codes:
            _err("tiers", "Each seat category needs a unique name.")
        codes.append(code)
        tiers.append({"code": code, "name": name})
    if not tiers:
        _err("tiers", "Add at least one seat category.")
    rows_in = data.get("rows") or []
    if not 1 <= len(rows_in) <= 26:
        _err("rows", "A screen has 1 to 26 rows.")
    rows, seen = [], set()
    for r in rows_in:
        label = str(r.get("row") or "").strip().upper()
        if not re.fullmatch(r"[A-Z]{1,2}", label) or label in seen:
            _err("rows", f"Row names must be unique letters (got “{label or '—'}”).")
        seen.add(label)
        seats = _int(r.get("seats"), "rows", 1, 40, f"Row {label}: 1 to 40 seats.")
        tier = str(r.get("tier") or "")
        if tier not in codes:
            _err("rows", f"Row {label}: choose a seat category.")

        def nums(key, hi):
            out = sorted({int(x) for x in (r.get(key) or []) if str(x).isdigit() and 1 <= int(x) <= hi})
            return out

        rows.append({"row": label, "tier": tier, "seats": seats, "gaps": nums("gaps", seats - 1),
                     "unavailable": nums("unavailable", seats), "accessible": nums("accessible", seats)})
    used = {r["tier"] for r in rows}
    return {"rows": rows, "tiers": [t for t in tiers if t["code"] in used] or tiers}


@transaction.atomic
def save_screen(venue, data: dict, screen_id=None) -> dict:
    sc = None
    if screen_id:
        sc = Screen.objects.select_for_update().filter(venue=venue, pk=screen_id).first()
        if sc is None:
            raise DomainError("Screen not found.", code="not_found", status_code=404)
    name = str(data.get("name") if "name" in data else (sc.name if sc else "")).strip()[:40]
    if not name:
        _err("name", "Name the screen, e.g. Audi 1.")
    if venue.screens.filter(name__iexact=name).exclude(pk=sc.pk if sc else None).exists():
        _err("name", "Another screen has this name.")
    formats = data.get("formats") if "formats" in data else _split(sc.formats if sc else "")
    formats = [str(f).strip()[:10] for f in (formats or []) if str(f).strip()][:6]
    if not formats:
        _err("formats", "Choose at least one format.")
    sound = str(data.get("sound") if "sound" in data else (sc.sound if sc else "")).strip()[:40]
    layout = _clean_layout(data["layout"]) if "layout" in data else (sc.layout if sc else None)
    if layout is None:
        _err("layout", "Add the seat layout.")
    if sc is not None and "layout" in data:
        # Seats customers already hold tickets for must stay sellable in every upcoming show.
        probe = Screen(layout=layout)
        idx = probe.seat_index()
        sold = (BookedSeat.objects.filter(show__screen_ref=sc, show__starts_at__gt=timezone.now(), is_active=True)
                .values_list("label", flat=True).distinct())
        lost = sorted({l for l in sold if l not in idx or idx[l]["unavailable"]})
        if lost:
            raise ConflictError(f"Customers have booked {', '.join(lost[:8])}{'…' if len(lost) > 8 else ''} in upcoming shows. "
                                "Keep those seats, or cancel those bookings first.", code="seats_booked", details={"seats": lost})
    if sc is None:
        sc = Screen.objects.create(venue=venue, name=name, formats=", ".join(formats), sound=sound, layout=layout)
    else:
        sc.name, sc.formats, sc.sound, sc.layout = name, ", ".join(formats), sound, layout
        sc.save()
        Show.objects.filter(screen_ref=sc).update(screen=name)
    return screens(venue)


# --- titles, food, offers -------------------------------------------------------------------------------------

def _catalogue(venue):
    """Titles this venue may schedule: cinemas screen movies; theatres, arenas and clubs also host live events."""
    qs = Event.objects.filter(status__in=[Event.Status.NOW_SHOWING, Event.Status.COMING_SOON])
    return qs.filter(kind=Event.Kind.MOVIE) if venue.kind == Venue.Kind.CINEMA else qs


def titles(venue) -> dict:
    now = timezone.now()
    here = dict(Show.objects.filter(venue=venue, status=Show.Status.SCHEDULED, starts_at__gt=now)
                .values("event_id").annotate(n=Count("id")).values_list("event_id", "n"))
    events = _catalogue(venue).order_by("status", "-release_date", "title")
    return {"titles": [{"id": str(e.id), "title": e.title, "kind": e.kind, "status": e.status, "statusLabel": e.get_status_display(),
                        "poster": e.poster_url, "languages": _split(e.languages), "genres": _split(e.genres), "certification": e.certification,
                        "runtime": e.duration_minutes, "releaseDate": e.release_date.isoformat() if e.release_date else None,
                        "cast": e.cast, "upcomingHere": here.get(e.id, 0)} for e in events],
            "note": "Titles come from Click’s catalogue so customers see the same details everywhere. To add a title, contact Click support."}


def _food_item(c) -> dict:
    return {"id": str(c.id), "name": c.name, "description": c.description, "category": c.category, "categoryLabel": c.get_category_display(),
            "price": f"{c.price:.2f}", "isVeg": c.is_veg, "isAvailable": c.is_available}


def food(venue) -> dict:
    sold = dict(Booking.objects.filter(show__venue=venue, status=Booking.Status.CONFIRMED, created_at__gte=timezone.now() - timedelta(days=30))
                .values("concessions__item_id").annotate(n=Sum("concessions__quantity")).values_list("concessions__item_id", "n"))
    return {"items": [{**_food_item(c), "sold30d": sold.get(c.id) or 0} for c in ConcessionItem.objects.filter(venue=venue)],
            "categories": [{"value": v, "label": l} for v, l in ConcessionItem.Category.choices]}


def save_food(venue, data: dict, item_id=None) -> dict:
    c = None
    if item_id:
        c = ConcessionItem.objects.filter(venue=venue, pk=item_id).first()
        if c is None:
            raise DomainError("Item not found.", code="not_found", status_code=404)
    if c is not None and set(data) <= {"is_available"}:
        c.is_available = bool(data.get("is_available"))
        c.save(update_fields=["is_available", "updated_at"])
        return food(venue)
    name = str(data.get("name") or "").strip()[:80]
    if not name:
        _err("name", "Name the item.")
    if ConcessionItem.objects.filter(venue=venue, name__iexact=name).exclude(pk=c.pk if c else None).exists():
        _err("name", "You already sell an item with this name.")
    cat = data.get("category")
    if cat not in ConcessionItem.Category.values:
        _err("category", "Choose a category.")
    fields = dict(name=name, description=str(data.get("description") or "").strip()[:160], category=cat,
                  price=_money(data.get("price"), "price", Decimal("10"), Decimal("5000")), is_veg=bool(data.get("is_veg", True)),
                  is_available=bool(data.get("is_available", True)))
    if c is None:
        ConcessionItem.objects.create(venue=venue, **fields)
    else:
        for k, v in fields.items():
            setattr(c, k, v)
        c.save()
    return food(venue)


def _offer_item(o, used: dict) -> dict:
    now = timezone.now()
    live = o.is_active and (o.starts_at is None or o.starts_at <= now) and (o.ends_at is None or o.ends_at > now)
    state = "live" if live else "paused" if not o.is_active else "ended" if o.ends_at and o.ends_at <= now else "scheduled"
    u = used.get(o.id, {})
    return {"id": str(o.id), "title": o.title, "description": o.description, "discountType": o.discount_type, "value": f"{o.discount_value:.2f}",
            "maxDiscount": f"{o.max_discount:.2f}" if o.max_discount is not None else None, "minSeats": o.min_seats,
            "minAmount": f"{o.min_amount:.2f}", "event": o.event.title if o.event_id else None, "eventId": str(o.event_id) if o.event_id else None,
            "paymentMethod": o.payment_method, "startsAt": o.starts_at.isoformat() if o.starts_at else None,
            "endsAt": o.ends_at.isoformat() if o.ends_at else None, "isActive": o.is_active, "state": state,
            "uses": u.get("n", 0), "discountGiven": f"{u.get('d') or 0:.2f}"}


def offers(venue) -> dict:
    used = {r["offer_id"]: r for r in Booking.objects.filter(show__venue=venue, status=Booking.Status.CONFIRMED, offer__isnull=False)
            .values("offer_id").annotate(n=Count("id"), d=Sum("discount"))}
    return {"offers": [_offer_item(o, used) for o in ShowOffer.objects.filter(venue=venue).select_related("event")],
            "note": "Your offers apply only to your shows and are funded by you; customers see them when they pick seats."}


@transaction.atomic
def save_offer(venue, data: dict, offer_id=None) -> dict:
    o = None
    if offer_id:
        o = ShowOffer.objects.select_for_update().filter(venue=venue, pk=offer_id).first()
        if o is None:
            raise DomainError("Offer not found.", code="not_found", status_code=404)
        if set(data) <= {"is_active"}:
            o.is_active = bool(data.get("is_active"))
            o.save(update_fields=["is_active", "updated_at"])
            return offers(venue)
    title = str(data.get("title") or "").strip()[:80]
    if len(title) < 3:
        _err("title", "Give the offer a short name customers will see.")
    kind = data.get("discount_type")
    if kind not in ShowOffer.DiscountType.values:
        _err("discountType", "Choose percent or flat off.")
    value = (_money(data.get("value"), "value", Decimal("5"), Decimal("50")) if kind == "percent"
             else _money(data.get("value"), "value", Decimal("10"), Decimal("500")))
    cap = _money(data["max_discount"], "maxDiscount", Decimal("10"), Decimal("1000")) if data.get("max_discount") not in (None, "") else None
    event = None
    if data.get("event_id"):
        event = _catalogue(venue).filter(pk=data["event_id"]).first()
        if event is None:
            _err("eventId", "Choose a title from the catalogue.")
    now = timezone.now()
    starts = _parse_start(data["starts_at"]) if data.get("starts_at") else now
    ends = _parse_start(data.get("ends_at")) if data.get("ends_at") else None
    if ends is None or ends <= starts:
        _err("endsAt", "Choose when the offer ends.")
    if ends > now + timedelta(days=MAX_AHEAD_DAYS):
        _err("endsAt", f"Offers can run up to {MAX_AHEAD_DAYS} days.")
    fields = dict(title=title, description=str(data.get("description") or "").strip()[:200], discount_type=kind, discount_value=value,
                  max_discount=cap, min_seats=_int(data.get("min_seats") or 1, "minSeats", 1, 10),
                  min_amount=_money(data.get("min_amount") or 0, "minAmount", Decimal("0"), Decimal("10000")),
                  event=event, starts_at=starts, ends_at=ends, is_active=True)
    if o is None:
        ShowOffer.objects.create(venue=venue, **fields)
    else:
        for k, v in fields.items():
            setattr(o, k, v)
        o.save()
    return offers(venue)


# --- insights -------------------------------------------------------------------------------------------------

BANDS = [("morning", "Morning", 0, 12), ("afternoon", "Afternoon", 12, 16), ("evening", "Evening", 16, 20), ("night", "Night", 20, 24)]


def insights(venue, days=30) -> dict:
    days = days if days in (7, 30, 90) else 30
    now = timezone.now()
    shows = list(_venue_shows(venue).filter(starts_at__gte=now - timedelta(days=days), starts_at__lt=now, status=Show.Status.SCHEDULED))
    stats = _show_stats([s.id for s in shows])
    sold = sum(stats[s.id]["sold"] for s in shows)
    cap = sum(s.capacity for s in shows)
    revenue = sum((stats[s.id]["revenue"] for s in shows), Decimal("0"))
    food_rev = sum((stats[s.id]["food"] for s in shows), Decimal("0"))
    checked = sum(stats[s.id]["checked_in"] for s in shows)
    all_b = Booking.objects.filter(show__venue=venue, created_at__gte=now - timedelta(days=days)).aggregate(
        n=Count("id"), c=Count("id", filter=Q(status=Booking.Status.CANCELLED)),
        offers=Count("id", filter=Q(status=Booking.Status.CONFIRMED, offer__isnull=False)),
        disc=Sum("discount", filter=Q(status=Booking.Status.CONFIRMED)))

    def pct(a, b):
        return round(a * 100 / b) if b else None

    by_title, by_band, by_screen = {}, {k: [0, 0, 0] for k, *_ in BANDS}, {}
    for s in shows:
        st = stats[s.id]
        t = by_title.setdefault(s.event.title, {"title": s.event.title, "shows": 0, "sold": 0, "capacity": 0, "revenue": Decimal("0")})
        t["shows"] += 1
        t["sold"] += st["sold"]
        t["capacity"] += s.capacity
        t["revenue"] += st["revenue"]
        h = _local(s.starts_at).hour
        band = next(k for k, _, lo, hi in BANDS if lo <= h < hi)
        by_band[band][0] += 1
        by_band[band][1] += st["sold"]
        by_band[band][2] += s.capacity
        name = s.screen_ref.name if s.screen_ref_id else s.screen or "Screen"
        sc = by_screen.setdefault(name, [0, 0, 0])
        sc[0] += 1
        sc[1] += st["sold"]
        sc[2] += s.capacity
    top = sorted(by_title.values(), key=lambda x: (-x["revenue"], -x["sold"]))[:8]
    return {
        "days": days, "shows": len(shows), "ticketsSold": sold, "occupancy": pct(sold, cap), "ticketRevenue": f"{revenue:.2f}",
        "foodRevenue": f"{food_rev:.2f}", "avgTicket": f"{(revenue / sold):.2f}" if sold else None,
        "foodPerTicket": f"{(food_rev / sold):.2f}" if sold else None, "checkInRate": pct(checked, sold),
        "bookings": all_b["n"], "cancellationRate": pct(all_b["c"], all_b["n"]),
        "offerBookings": all_b["offers"], "offerDiscount": f"{all_b['disc'] or 0:.2f}",
        "titles": [{"title": t["title"], "shows": t["shows"], "sold": t["sold"], "occupancy": pct(t["sold"], t["capacity"]),
                    "revenue": f"{t['revenue']:.2f}"} for t in top],
        "bands": [{"key": k, "label": l, "shows": by_band[k][0], "occupancy": pct(by_band[k][1], by_band[k][2])} for k, l, *_ in BANDS],
        "screens": [{"name": n, "shows": v[0], "occupancy": pct(v[1], v[2])} for n, v in sorted(by_screen.items())],
        "note": "From shows that have already started and their confirmed bookings. Ticket revenue excludes Click’s convenience fee.",
    }

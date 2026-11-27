"""
Services mode of Click Partner (electricians, plumbers, carpenters, cleaners, technicians, beauty, manpower, ...):
jobs with a full job screen (structured quotes and hours), the services and prices the professional offers, weekly
working hours and days off, portfolio photos, and performance from real bookings.

Everything is the same data customers book against in Click. Services: ProviderService (what you do), ProviderJobPrice
(your price; the catalogue price applies otherwise), ProviderAvailability + ProviderTimeOff (when you can be booked).
Job steps reuse lifecycle.accept / step / complete through the Home provider.
"""

from __future__ import annotations

from datetime import date, time, timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone

from apps.core.api.exceptions import ConflictError, DomainError

from . import engine
from .models import (ACTIVE, BookingStatus as S, ProviderAvailability, ProviderJobPrice, ProviderPortfolio, ProviderProfile, ProviderService,
                     ProviderTimeOff, ServiceBooking, ServiceCategory, ServiceJob, ServiceJobOffer, ServiceQuote, ServiceReview)

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
HISTORY = [S.PAID, S.CANCELLED, S.COMPLETED, S.UNASSIGNED]


def require_provider(user):
    from apps.partners.services import configuration_for, require_owned_partner

    partner = require_owned_partner(user)
    if not partner.is_onboarded:
        raise DomainError("Finish setting up your Partner profile first.", code="onboarding_incomplete", status_code=409)
    if configuration_for(partner.category)["home"].get("mode") != "services":
        raise DomainError("Service tools are for service partners.", code="not_services", status_code=403)
    pro = ProviderProfile.objects.filter(partner=partner).select_related("category").first()
    if pro is None:
        raise DomainError("Your Click Services profile isn’t set up yet. Click sets it up after verification.", code="not_connected", status_code=409)
    return partner, pro


def _err(field, msg):
    raise DomainError("Please check the highlighted fields.", code="validation_error", details={field: [msg]})


def _prov(partner):
    from apps.partners.workspace import provider_for

    return provider_for(partner)


# --- jobs --------------------------------------------------------------------------------------------------------

def jobs(partner, pro, view: str = "requests", q: str = "", page: int = 1) -> dict:
    prov = _prov(partner)
    mine = ServiceBooking.objects.filter(provider=pro)
    counts = {"requests": prov._offers().count(), "active": mine.filter(status__in=[s for s in ACTIVE if s != S.REQUESTED]).count()
              + mine.filter(status=S.COMPLETED).count(), "history": mine.filter(status__in=[S.PAID, S.CANCELLED]).count()}
    size, page, has_more = 20, max(1, page), False
    if view == "requests" and not q:
        items = [prov._offer_item(o) for o in prov._offers()[:30]]
    elif view == "active" and not q:
        rows = prov._jobs().filter(status__in=[*[s for s in ACTIVE if s != S.REQUESTED], S.COMPLETED]).order_by("scheduled_start", "accepted_at")
        items = [prov._job_item(b) for b in rows]
    else:
        qs = prov._jobs().filter(status__in=[S.PAID, S.CANCELLED]) if not q else prov._jobs()
        if q.strip():
            qs = qs.filter(Q(number__icontains=q.strip()) | Q(job__name__icontains=q.strip()))
        rows = list(qs.order_by("-updated_at")[(page - 1) * size: page * size + 1])
        has_more = len(rows) > size
        items = [prov._job_item(b) for b in rows[:size]]
    return {"views": [{"key": "requests", "label": "Requests", "count": counts["requests"]},
                      {"key": "active", "label": "Jobs", "count": counts["active"]},
                      {"key": "history", "label": "History", "count": counts["history"]}],
            "results": [i.as_dict() for i in items], "page": page, "has_more": has_more, "available": partner.is_available}


def job_detail(partner, pro, pk) -> dict:
    prov = _prov(partner)
    b = prov._jobs().filter(pk=pk).first()
    offer = None
    if b is None:
        offer = ServiceJobOffer.objects.filter(provider=pro, booking_id=pk, response="pending", booking__status=S.REQUESTED).select_related("booking").first()
        if offer is None:
            raise DomainError("That job wasn't found.", code="not_found", status_code=404)
        b = offer.booking
    item = prov._offer_item(offer) if offer else prov._job_item(b)
    mine = offer is None
    addr = b.address or {}
    customer = b.customer.user
    return {
        "item": item.as_dict(), "number": b.number, "status": b.status, "status_label": b.get_status_display(), "offer": offer is not None,
        "job": {"name": b.job.name, "category": b.category.name, "pricing": b.pricing, "pricing_label": b.get_pricing_display(),
                "includes": b.job.includes, "excludes": b.job.excludes, "duration_minutes": b.job.duration_minutes, "min_hours": b.job.min_hours},
        "customer": {"name": (customer.full_name or "Customer").split()[0] if not mine else (customer.full_name or "Customer"),
                     "phone": (customer.phone or "") if mine and b.status in ACTIVE else ""},
        "address": {"label": addr.get("label", ""), "line": ", ".join(x for x in [addr.get("line1"), addr.get("line2"), addr.get("landmark")] if x) if mine else "",
                    "area": addr.get("city", "") or addr.get("area", ""), "lat": float(b.lat), "lng": float(b.lng)},
        "description": b.description, "mode": b.mode,
        "scheduled_start": b.scheduled_start.isoformat() if b.scheduled_start else None, "scheduled_end": b.scheduled_end.isoformat() if b.scheduled_end else None,
        "pricing": {"unit_price": f"{b.unit_price:.2f}" if b.unit_price is not None else None, "hours": b.hours,
                    "inspection_fee": f"{b.inspection_fee:.2f}" if b.inspection_fee else None,
                    "agreed": f"{b.agreed_amount:.2f}" if b.agreed_amount is not None else None,
                    "billed_hours": str(b.billed_hours) if b.billed_hours is not None else None,
                    "discount": f"{b.discount:.2f}", "tax": f"{b.tax:.2f}", "total": f"{b.total:.2f}" if b.total is not None else None,
                    "payment_method": b.payment_method},
        "quotes": [{"amount": f"{x.amount:.2f}", "note": x.note, "status": x.status, "status_label": x.get_status_display(),
                    "at": x.created_at.isoformat()} for x in b.quotes.order_by("-created_at")] if mine else [],
        "needs": {"quote": any(a.key == "quote" for a in item.actions), "hours": b.status == S.IN_PROGRESS and b.pricing == "hourly"},
        "timeline": [{"to": e.to_status, "note": e.note, "at": e.created_at.isoformat()} for e in b.events.order_by("created_at")],
        "cancel_reason": b.cancel_reason,
    }


def act(partner, pro, pk, action: str, payload: dict, actor) -> dict:
    _prov(partner).perform("service", str(pk), action, payload or {}, actor)
    if action == "decline":
        return {"declined": True}
    return job_detail(partner, pro, pk)


# --- services & prices -------------------------------------------------------------------------------------------

def _allowed_categories(partner, pro):
    """Service categories this partner type may offer (the catalogue maps partner categories to service categories)."""
    slug = partner.category.slug
    cats = [c for c in ServiceCategory.objects.filter(is_active=True) if slug in [x.strip() for x in (c.partner_categories or "").split(",") if x.strip()]]
    if pro.category not in cats:
        cats.insert(0, pro.category)
    return cats


def services_view(partner, pro) -> dict:
    offered = set(pro.services.values_list("category_id", flat=True))
    own = {x.job_id: x.price for x in pro.prices.all()}
    cats = []
    for c in _allowed_categories(partner, pro):
        jobs_ = []
        for j in c.jobs.filter(is_active=True).order_by("position", "name"):
            mine = own.get(j.id)
            jobs_.append({"id": str(j.id), "name": j.name, "pricing": j.pricing, "pricing_label": j.get_pricing_display(),
                          "catalog_price": f"{j.price:.2f}" if j.price is not None else None, "own_price": f"{mine:.2f}" if mine else None,
                          "price_label": engine.price_label(j.pricing, mine or j.price), "duration_minutes": j.duration_minutes,
                          "instant": j.instant, "schedulable": j.schedulable, "min_hours": j.min_hours})
        cats.append({"id": str(c.id), "name": c.name, "profession": c.profession, "offered": c.id in offered, "primary": c.id == pro.category_id,
                     "jobs": jobs_})
    return {"categories": cats, "instant_enabled": pro.instant_enabled, "quote_jobs": pro.quote_jobs,
            "note": "Your price replaces Click’s catalogue price for new bookings. Quote jobs are priced after you inspect."}


@transaction.atomic
def set_service(partner, pro, category_id, offered: bool) -> dict:
    cat = next((c for c in _allowed_categories(partner, pro) if str(c.id) == str(category_id)), None)
    if cat is None:
        raise DomainError("You can’t offer that service on Click.", code="not_allowed", status_code=403)
    if offered:
        ProviderService.objects.get_or_create(provider=pro, category=cat)
    else:
        if cat.id == pro.category_id:
            raise ConflictError("This is your main profession. Change it through Click support.", code="primary_category")
        if ServiceBooking.objects.filter(provider=pro, category=cat, status__in=ACTIVE).exists():
            raise ConflictError("You have open jobs in this service. Finish them first.", code="has_jobs")
        ProviderService.objects.filter(provider=pro, category=cat).delete()
    return services_view(partner, pro)


def set_price(partner, pro, job_id, price) -> dict:
    job = ServiceJob.objects.filter(pk=job_id, is_active=True, category__in=[c.id for c in _allowed_categories(partner, pro)]).first()
    if job is None:
        raise DomainError("That service wasn't found.", code="not_found", status_code=404)
    if job.pricing == ServiceJob.Pricing.QUOTE:
        raise ConflictError("Quote jobs are priced after inspection.", code="quote_job")
    if price in (None, ""):
        ProviderJobPrice.objects.filter(provider=pro, job=job).delete()  # back to Click's catalogue price
    else:
        try:
            p = Decimal(str(price)).quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            _err("price", "Enter an amount.")
        if p <= 0 or p > Decimal("200000"):
            _err("price", "Enter an amount above ₹0.")
        if job.price and p > job.price * 3:
            _err("price", f"Keep it within 3× Click’s price (₹{job.price * 3:,.0f}) so customers aren’t surprised.")
        ProviderJobPrice.objects.update_or_create(provider=pro, job=job, defaults={"price": p})
    return services_view(partner, pro)


def set_flags(partner, pro, data: dict) -> dict:
    for k in ("instant_enabled", "quote_jobs"):
        if k in data:
            setattr(pro, k, bool(data[k]))
    pro.save(update_fields=["instant_enabled", "quote_jobs", "updated_at"])
    return services_view(partner, pro)


# --- hours & days off --------------------------------------------------------------------------------------------

def schedule_view(pro) -> dict:
    t = timezone.localdate()
    return {"hours": [{"weekday": i, "day": WEEKDAYS[i], "slots": [{"starts_at": h.starts_at.strftime("%H:%M"), "ends_at": h.ends_at.strftime("%H:%M")}
                                                                  for h in pro.hours.all() if h.weekday == i]} for i in range(7)],
            "time_off": [{"id": str(o.id), "starts_on": o.starts_on.isoformat(), "ends_on": o.ends_on.isoformat(), "reason": o.reason}
                         for o in pro.time_off.filter(ends_on__gte=t)],
            "upcoming": ServiceBooking.objects.filter(provider=pro, status__in=ACTIVE, scheduled_start__date__gte=t).count()}


def _t(v, field):
    try:
        hh, mm = str(v).split(":")[:2]
        return time(int(hh), int(mm))
    except (ValueError, TypeError):
        _err(field, "Use a time like 09:00.")


@transaction.atomic
def set_hours(pro, data: dict) -> dict:
    """{hours: [{weekday, slots: [{startsAt, endsAt}]}]} replaces the weekly hours."""
    rows = []
    for d in data.get("hours") or []:
        wd = int(d.get("weekday", -1))
        if not 0 <= wd <= 6:
            _err("hours", "Unknown day.")
        slots = []
        for s in d.get("slots") or []:
            a, b = _t(s.get("starts_at"), "hours"), _t(s.get("ends_at"), "hours")
            if b <= a:
                _err("hours", f"{WEEKDAYS[wd]}: the end must be after the start.")
            if any(a < y and b > x for x, y in slots):
                _err("hours", f"{WEEKDAYS[wd]}: times overlap.")
            slots.append((a, b))
        rows += [ProviderAvailability(provider=pro, weekday=wd, starts_at=a, ends_at=b) for a, b in slots]
    pro.hours.all().delete()
    ProviderAvailability.objects.bulk_create(rows)
    return schedule_view(pro)


def add_time_off(pro, data: dict) -> dict:
    try:
        a, b = date.fromisoformat(str(data.get("starts_on"))), date.fromisoformat(str(data.get("ends_on") or data.get("starts_on")))
    except ValueError:
        _err("startsOn", "Choose the dates.")
    if a < timezone.localdate():
        _err("startsOn", "Choose today or a later date.")
    if b < a or (b - a).days > 90:
        _err("endsOn", "Choose an end on or after the start, up to 90 days.")
    clash = ServiceBooking.objects.filter(provider=pro, status__in=ACTIVE, scheduled_start__date__gte=a, scheduled_start__date__lte=b).count()
    if clash:
        raise ConflictError(f"You have {clash} booked job{'s' if clash > 1 else ''} on those days. Finish or reschedule them first.", code="has_jobs")
    ProviderTimeOff.objects.create(provider=pro, starts_on=a, ends_on=b, reason=str(data.get("reason") or "")[:120])
    return schedule_view(pro)


def remove_time_off(pro, pk) -> dict:
    ProviderTimeOff.objects.filter(provider=pro, pk=pk).delete()
    return schedule_view(pro)


# --- portfolio ---------------------------------------------------------------------------------------------------

def portfolio_view(pro) -> dict:
    from django.core.files.storage import default_storage

    def url(x):
        r = x.renditions or {}
        return default_storage.url(r[str(max(int(k) for k in r))]) if r else ""

    return {"photos": [{"id": str(x.id), "url": url(x), "caption": x.caption, "category": x.category.name if x.category_id else ""}
                       for x in pro.portfolio.select_related("category").order_by("position", "-created_at")], "max": 24}


def add_photo(pro, upload, caption: str = "", category_id=None) -> dict:
    from .media import store

    if upload is None:
        raise DomainError("Choose a photo.", code="file_required")
    if pro.portfolio.count() >= 24:
        raise ConflictError("You can show up to 24 photos. Remove one first.", code="too_many")
    item = ProviderPortfolio(provider=pro, caption=str(caption or "")[:160], position=pro.portfolio.count(),
                             category=ServiceCategory.objects.filter(pk=category_id).first() if category_id else None)
    store(item, upload, f"providers/{pro.id}/portfolio")
    item.save()
    return portfolio_view(pro)


def remove_photo(pro, pk) -> dict:
    from django.core.files.storage import default_storage

    x = pro.portfolio.filter(pk=pk).first()
    if x is not None:
        for path in (x.renditions or {}).values():
            default_storage.delete(path)
        x.delete()
    return portfolio_view(pro)


# --- performance -------------------------------------------------------------------------------------------------

def performance(pro, days: int = 30) -> dict:
    days = days if days in (1, 7, 30, 90) else 30
    start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    done = ServiceBooking.objects.filter(provider=pro, status__in=[S.COMPLETED, S.PAID], completed_at__gte=start)
    value = done.aggregate(v=Sum("total"))["v"] or Decimal("0")
    cash = done.filter(payment_method="cash").aggregate(v=Sum("total"))["v"] or Decimal("0")
    offers = ServiceJobOffer.objects.filter(provider=pro, created_at__gte=start).exclude(response="pending")
    accepted = offers.filter(response="accepted").count()
    quotes = ServiceQuote.objects.filter(booking__provider=pro, created_at__gte=start).exclude(status="pending")
    q_ok = quotes.filter(status="approved").count()
    cancelled = ServiceBooking.objects.filter(provider=pro, status=S.CANCELLED, cancelled_at__gte=start).count()
    reviews = ServiceReview.objects.filter(provider=pro, status="published", created_at__gte=start)
    r = reviews.aggregate(avg=Avg("overall"), n=Count("id"))
    by_day = {(start + timedelta(days=i)).date(): [0, Decimal("0")] for i in range(days)}
    for b in done.only("completed_at", "total"):
        d = timezone.localtime(b.completed_at).date()
        if d in by_day:
            by_day[d][0] += 1
            by_day[d][1] += b.total or 0
    by_service = list(done.values("job__name").annotate(n=Count("id"), v=Sum("total")).order_by("-v")[:6])
    return {"days": days, "currency": "INR", "completed": done.count(), "value": f"{value:.2f}", "cash": f"{cash:.2f}",
            "paid_via_click": f"{(value - cash):.2f}", "cancelled": cancelled,
            "acceptance_rate": round(accepted * 100 / offers.count(), 1) if offers.exists() else None,
            "quote_approval_rate": round(q_ok * 100 / quotes.count(), 1) if quotes.exists() else None,
            "rating": {"overall": str(pro.rating_average), "count": pro.rating_count, "period_average": round(r["avg"], 1) if r["avg"] else None,
                       "period_count": r["n"]},
            "recent_reviews": [{"stars": x.overall, "comment": x.comment, "at": x.created_at.isoformat()} for x in reviews.order_by("-created_at")[:5]],
            "by_day": [{"date": d.isoformat(), "jobs": v[0], "value": f"{v[1]:.2f}"} for d, v in by_day.items()],
            "by_service": [{"name": x["job__name"], "jobs": x["n"], "value": f"{(x['v'] or 0):.2f}"} for x in by_service],
            "note": "Value is what customers paid for completed jobs (tax included). Commission and payouts are in Payments & Wallet."}

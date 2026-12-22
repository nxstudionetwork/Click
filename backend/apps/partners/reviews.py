"""
GET /partner/reviews — every customer rating of this partner, whatever its type, in one read-only list.

Reviews come from each service's own table (orders, rides, stays, visits, services, events). Partners can read them,
filter them and see the trend; they can never edit, hide or delete one. Moderation is Click's (Business OS).
Customers appear by first name only. Cinema ratings belong to the film title, not the venue, so they aren't here.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from .models import Partner

PAGE = 20


def _published(model, qs):
    names = {f.name for f in model._meta.get_fields()}
    if "is_published" in names:
        qs = qs.filter(is_published=True)
    if "status" in names:
        qs = qs.exclude(status="hidden")
    return qs


def _sources(partner: Partner):
    """(label, queryset, rating getter (1–5), comment getter, what was reviewed) per service this partner sells."""
    from apps.eventhub.models import EventReview
    from apps.experiences.models import ExperienceReview
    from apps.hotels.models import HotelReview
    from apps.orders.models import OrderReview
    from apps.professionals.models import ServiceReview
    from apps.rides.models import RideRating

    yield ("Orders", _published(OrderReview, OrderReview.objects.filter(store__partner_link__partner=partner)).select_related("customer__user", "order"),
           lambda r: r.rating, lambda r: r.comment, lambda r: f"Order {r.order.number}")
    yield ("Rides", RideRating.objects.filter(driver=partner).select_related("ride"),
           lambda r: r.stars, lambda r: r.comment, lambda r: "Ride")
    yield ("Stays", _published(HotelReview, HotelReview.objects.filter(property__partner=partner)).select_related("customer__user"),
           lambda r: max(1, min(5, round(r.overall / 2))), lambda r: r.comment, lambda r: "Stay")
    yield ("Visits & trips", _published(ExperienceReview, ExperienceReview.objects.filter(attraction__provider=partner))
           .select_related("customer__user", "booking__offering"),
           lambda r: r.rating, lambda r: r.comment, lambda r: r.booking.offering.name if r.booking_id else "Visit")
    yield ("Services", _published(ServiceReview, ServiceReview.objects.filter(provider__partner=partner)).select_related("customer__user"),
           lambda r: r.overall, lambda r: r.comment, lambda r: "Service job")
    yield ("Events", _published(EventReview, EventReview.objects.filter(provider__partner=partner)).select_related("customer__user"),
           lambda r: r.overall, lambda r: r.comment, lambda r: "Event")


def _name(r) -> str:
    customer = getattr(r, "customer", None)
    full = getattr(getattr(customer, "user", None), "full_name", "") if customer else ""
    return (full or "Customer").split()[0]


def partner_reviews(partner: Partner, *, days: int | None = None, stars: int | None = None, with_comment: bool = False,
                    page: int = 1) -> dict:
    now = timezone.now()
    since = now - timedelta(days=days) if days in (7, 30, 90, 365) else None
    rows = []
    for label, qs, rating, comment, about in _sources(partner):
        for r in qs.order_by("-created_at")[:1000]:
            rows.append({"source": label, "rating": int(rating(r)), "comment": (comment(r) or "").strip(), "about": about(r),
                         "name": _name(r), "at": r.created_at, "id": f"{label[:1].lower()}-{r.pk}"})
    rows.sort(key=lambda x: x["at"], reverse=True)

    # Summary and trend are over every review; filters only narrow the list.
    total = len(rows)
    dist = {s: 0 for s in range(1, 6)}
    for x in rows:
        dist[x["rating"]] += 1
    avg = (Decimal(sum(x["rating"] for x in rows)) / total).quantize(Decimal("0.1")) if total else None
    trend = []
    for i in range(5, -1, -1):
        start = (now.replace(day=1) - timedelta(days=31 * i)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end = (start + timedelta(days=32)).replace(day=1)
        month = [x["rating"] for x in rows if start <= x["at"] < end]
        trend.append({"month": start.strftime("%b"), "count": len(month),
                      "average": f"{sum(month) / len(month):.1f}" if month else None})
    recent = [x for x in rows if x["at"] >= now - timedelta(days=30)]
    by_source = {}
    for x in rows:
        by_source.setdefault(x["source"], []).append(x["rating"])

    listed = [x for x in rows if (since is None or x["at"] >= since) and (stars is None or x["rating"] == stars)
              and (not with_comment or x["comment"])]
    page = max(1, page)
    chunk = listed[(page - 1) * PAGE: page * PAGE]
    return {
        "average": f"{avg}" if avg is not None else None, "count": total,
        "last_30_days": {"count": len(recent), "average": f"{sum(x['rating'] for x in recent) / len(recent):.1f}" if recent else None},
        "distribution": [{"stars": s, "count": dist[s]} for s in range(5, 0, -1)],
        "by_source": [{"source": k, "count": len(v), "average": f"{sum(v) / len(v):.1f}"} for k, v in by_source.items()],
        "trend": trend,
        "reviews": [{**x, "at": x["at"].isoformat()} for x in chunk],
        "matching": len(listed), "page": page, "has_more": page * PAGE < len(listed),
    }

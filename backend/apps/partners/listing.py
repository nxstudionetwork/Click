"""
Partner ↔ customer listing: the customer-facing record a partner operates (a Store, a Venue, a Hotels property, a
Services profile, an Events profile, a bus operator), created when Click approves the partner's verification.

Click is the mediator: the partner owns the business and its offerings; these rows are how the Customer App finds them.
Every record starts hidden from customers and becomes visible the way its service already defines:

  restaurant / shop / pharmacy  Store in DRAFT → goes live the first time the partner opens with at least one item
  services / manpower           Services profile → listed while the partner can operate and is available
  cinema / theatre              Venue → customers see it once the partner schedules shows
  hotel / stay                  Hotels property, unlisted → Click lists it after inspecting rooms, rates and photos
  events                        Events profile, unlisted → Click lists it after reviewing packages
  bus operator                  Travel operator → customers see departures the partner publishes

Places, temples, tours and travel agencies stay with Click to connect (official place verification and routes),
which the Partner App already explains on Home.

`connect` is idempotent; `python manage.py connect_partner_listings` runs it for partners verified before this existed.
Partner suspension follows through to customers in `on_status_changed`.
"""

from __future__ import annotations

import logging
from datetime import time

from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from .models import Partner, PartnerStore, PartnerVenue

log = logging.getLogger("click.partners")

OPERATING = (Partner.Status.VERIFIED, Partner.Status.ACTIVE)
STOPPED = (Partner.Status.SUSPENDED, Partner.Status.INACTIVE)

GROCERY_CATEGORIES = {"grocery-store", "fresh-produce", "natural-products", "snacks-store"}
SERVICE_TYPE_CATEGORY = {
    "cleaning": "cleaning", "electrical": "electrical", "plumbing": "plumbing", "carpentry": "carpentry",
    "appliance_repair": "appliance", "painting": "painting", "pest_control": "pest", "housekeeping": "cleaning",
    "security": "security", "event_staff": "moving", "professional": "handyman", "vehicle_repair": "handyman",
}
VENUE_KIND = {"cinema-hall": "cinema", "theatre": "theatre", "event-venue": "arena", "ticketing-venue": "arena"}
HOTEL_TYPE = {"hotel": "hotel", "resort": "resort", "homestay": "homestay", "lodge": "guest_house",
              "serviced-apartment": "apartment"}
EVENT_KIND = {"venue": "venue", "event-planner": "team", "catering": "team"}


def _mode(partner: Partner) -> str:
    from .services import configuration_for

    return configuration_for(partner.category)["home"].get("mode") or ""


def _address(partner: Partner):
    return partner.addresses.order_by("-is_primary", "created_at").first()


def _details(partner: Partner) -> dict:
    profile = getattr(partner, "profile", None)
    return (getattr(profile, "details", None) or {}) if profile else {}


def _slug(model, name: str, city: str) -> str:
    base = slugify(f"{name} {city}")[:140] or "partner"
    slug, n = base, 2
    while model.objects.filter(slug=slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


def is_connected(partner: Partner) -> bool:
    mode = _mode(partner)
    if mode in ("restaurant", "store", "pharmacy"):
        return partner.store_links.exists()
    if mode == "cinema":
        return partner.venue_links.exists()
    if mode == "services":
        return hasattr(partner, "pro")
    if mode == "hotel":
        return hasattr(partner, "hotel")
    if mode == "events":
        return hasattr(partner, "event_provider")
    if mode == "travel":
        return partner.travel_operators.exists()
    return True  # drivers, parcel partners: matched directly, nothing to connect


@transaction.atomic
def connect(partner: Partner) -> str:
    """Create the partner's customer-facing listing if it has none. Returns what happened, for logs and admin."""
    if partner.status not in OPERATING:
        return "not verified"
    if is_connected(partner):
        return "already connected"
    mode = _mode(partner)
    fn = {"restaurant": _store, "store": _store, "pharmacy": _store, "cinema": _venue, "services": _services,
          "hotel": _hotel, "events": _events, "travel": _operator}.get(mode)
    if fn is None:
        return "connected by Click"
    result = fn(partner, mode)
    log.info("partner.listing", extra={"partner": partner.partner_code, "mode": mode, "result": result})
    return result


def _store(partner: Partner, mode: str) -> str:
    from apps.stores.models import Store, StoreType

    a = _address(partner)
    if a is None:
        return "needs an address"
    kind = {"restaurant": StoreType.RESTAURANT, "pharmacy": StoreType.PHARMACY}.get(mode) or (
        StoreType.GROCERY if partner.category.slug in GROCERY_CATEGORIES else StoreType.RETAIL)
    profile = getattr(partner, "profile", None)
    store = Store.objects.create(
        store_type=kind, status=Store.Status.DRAFT, is_accepting_orders=False, name=partner.business_name[:150],
        slug=_slug(Store, partner.business_name, a.city), description=(getattr(profile, "description", "") or "")[:2000],
        city=a.city, locality=(a.service_area or a.landmark or a.line2)[:120], latitude=a.latitude, longitude=a.longitude,
        verified_at=timezone.now())
    PartnerStore.objects.create(partner=partner, store=store)
    return "store created (draft until the partner opens)"


def _venue(partner: Partner, mode: str) -> str:
    from apps.bookings.models import Venue

    a = _address(partner)
    if a is None:
        return "needs an address"
    venue = Venue.objects.create(
        name=partner.business_name[:150], slug=_slug(Venue, partner.business_name, a.city),
        kind=VENUE_KIND.get(partner.category.slug, "cinema"), city=a.city, locality=(a.service_area or a.landmark)[:120],
        address=", ".join(x for x in (a.line1, a.line2) if x)[:255], latitude=a.latitude, longitude=a.longitude)
    PartnerVenue.objects.create(partner=partner, venue=venue)
    return "venue created"


def service_categories(partner: Partner) -> list:
    """Click. Services categories this partner does: their chosen service types first, then category mapping."""
    from apps.professionals.models import ServiceCategory

    active = {c.slug: c for c in ServiceCategory.objects.filter(is_active=True)}
    out = []
    for t in _details(partner).get("service_types") or []:
        c = active.get(SERVICE_TYPE_CATEGORY.get(t, ""))
        if c and c not in out:
            out.append(c)
    for c in active.values():
        if partner.category.slug in [s.strip() for s in c.partner_categories.split(",")] and c not in out:
            out.append(c)
    return out


def _services(partner: Partner, mode: str) -> str:
    from apps.professionals.models import ProviderProfile, ProviderService

    cats = service_categories(partner)
    if not cats:
        return "no matching Click. Services category"
    years = _details(partner).get("experience_years")
    pro = ProviderProfile.objects.create(partner=partner, category=cats[0],
                                         experience_years=years if isinstance(years, int) else None)
    for c in cats[:8]:
        ProviderService.objects.get_or_create(provider=pro, category=c)
    return f"services profile created ({', '.join(c.name for c in cats[:8])})"


def _hotel(partner: Partner, mode: str) -> str:
    from django.db.models import Q

    from apps.hotels.models import Destination, HotelProperty

    a = _address(partner)
    if a is None or a.latitude is None or a.longitude is None:
        return "needs a pinned address"
    dest = (Destination.objects.filter(is_active=True, kind="city").filter(Q(name__iexact=a.city) | Q(slug=slugify(a.city))).first()
            or Destination.objects.filter(is_active=True, synonyms__icontains=a.city.lower()).first())
    if dest is None:
        return f"no Click. Hotels destination for {a.city}"
    HotelProperty.objects.create(
        partner=partner, destination=dest, property_type=HOTEL_TYPE.get(partner.category.slug, "hotel"),
        address=", ".join(x for x in (a.line1, a.line2, a.city) if x)[:255], area=(a.service_area or a.landmark)[:100],
        latitude=a.latitude, longitude=a.longitude, check_in_time=time(14, 0), check_out_time=time(11, 0), is_listed=False)
    return "hotel property created (unlisted until Click inspects it)"


def _events(partner: Partner, mode: str) -> str:
    from apps.eventhub.models import EventProvider

    a = _address(partner)
    EventProvider.objects.create(
        partner=partner, kind=EVENT_KIND.get(partner.category.slug, "vendor"), city=(a.city if a else "")[:80] or "Bengaluru",
        area=((a.service_area or a.landmark) if a else "")[:120], latitude=a.latitude if a else None,
        longitude=a.longitude if a else None, service_radius_km=(a.service_radius_km if a and a.service_radius_km else 25),
        is_listed=False)
    return "events profile created (unlisted until Click reviews it)"


def _operator(partner: Partner, mode: str) -> str:
    from apps.travel.models import Operator

    if partner.category.slug != "bus-operator":
        return "connected by Click"
    Operator.objects.create(mode="bus", name=partner.business_name[:120], partner=partner, source=Operator.Source.CLICK,
                            status=Operator.Status.ACTIVE)
    return "bus operator created"


# --- go live / suspension ------------------------------------------------------------------------------------------

def publish_draft_stores(partner: Partner) -> None:
    """A new store goes live the first time its partner opens (only stores that have something to sell)."""
    from apps.catalog.models import Product
    from apps.stores.models import Store

    for store in Store.objects.filter(partner_link__partner=partner, status=Store.Status.DRAFT):
        if Product.objects.filter(store=store, is_active=True).exists():
            Store.objects.filter(pk=store.pk).update(status=Store.Status.ACTIVE, updated_at=timezone.now())


def draft_store_without_items(partner: Partner) -> str:
    from apps.catalog.models import Product
    from apps.stores.models import Store

    drafts = Store.objects.filter(partner_link__partner=partner, status=Store.Status.DRAFT)
    if drafts.exists() and not Product.objects.filter(store__in=drafts, is_active=True).exists():
        noun = "your menu" if drafts.first().store_type == "restaurant" else "your shop"
        return f"Add at least one item to {noun} before you open to customers."
    return ""


def on_status_changed(partner: Partner, old: str, new: str) -> None:
    """Suspending or closing a partner takes their shops and bus services off the Customer App; reactivating restores
    them. Hotels, services, events, drivers, parcel partners, venues and places already check the partner's status."""
    from apps.stores.models import Store
    from apps.travel.models import Operator

    stores = Store.objects.filter(partner_link__partner=partner)
    ops = Operator.objects.filter(partner=partner)
    if new in STOPPED and old in OPERATING:
        stores.filter(status=Store.Status.ACTIVE).update(status=Store.Status.SUSPENDED, updated_at=timezone.now())
        ops.filter(status=Operator.Status.ACTIVE).update(status=Operator.Status.SUSPENDED)
    elif new in OPERATING and old in STOPPED:
        stores.filter(status=Store.Status.SUSPENDED).update(status=Store.Status.ACTIVE, updated_at=timezone.now())
        ops.filter(status=Operator.Status.SUSPENDED).update(status=Operator.Status.ACTIVE)


def close_for_customers(partner: Partner) -> None:
    """Switch the partner off for customers (Business OS restriction or suspension), applying it to their listings the
    same way the partner's own toggle does. Never raises: the decision Click recorded stands either way."""
    from .workspace import provider_for

    Partner.objects.filter(pk=partner.pk).update(is_available=False)
    partner.is_available = False
    try:
        provider_for(partner).on_availability_changed(False)
    except Exception:  # noqa: BLE001 — a listing hook must not undo a Trust & Safety decision
        log.exception("partner.close_for_customers", extra={"partner": partner.partner_code})

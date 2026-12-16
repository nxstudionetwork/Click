"""A brand-new partner reaches customers: sign-up → onboarding → Click approves → listing created (hidden) → partner adds
an offering and opens → customers see and order it → suspension takes it off the Customer App → reactivation restores.
Also: every connectable type gets its listing on approval, and partners can't reach each other's listings."""

from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.bookings.models import Venue
from apps.catalog.models import Product
from apps.eventhub.models import EventProvider
from apps.hotels.models import Destination, HotelProperty
from apps.partners import services
from apps.partners.listing import connect
from apps.partners.models import Partner
from apps.partners.tests import CLIENT, LOCATION, PROFILES, authed, complete_onboarding, partner_catalog, _otp  # noqa: F401
from apps.professionals.models import ProviderProfile, ServiceCategory
from apps.stores.models import Store
from apps.travel.models import Operator
from apps.users.models import User

pytestmark = pytest.mark.django_db
R = "/api/v1/partner/restaurant"


def _staff():
    return User.objects.filter(email="reviewer@click.test").first() or User.objects.create_user(
        "reviewer@click.test", "S3cure-pass-123", full_name="Click Reviewer", is_staff=True)


def _approve(code: str) -> Partner:
    p = Partner.objects.get(partner_code=code)
    services.review_verification(p, approve=True, reviewer=_staff())
    p.refresh_from_db()
    return p


def _onboard(phone, ptype, category):
    api = APIClient()
    authed(api, phone=phone)
    return api, complete_onboarding(api, ptype, category)


def test_new_restaurant_goes_from_approval_to_customer_orders_and_suspension(api, auth_api):
    owner, p = _onboard("+919000000301", "food", "restaurant")
    assert owner.get(f"{R}/menu").json()["error"]["code"] == "not_connected"  # nothing before Click approves

    partner = _approve(p["partnerCode"])
    store = Store.objects.get(partner_link__partner=partner)
    assert store.status == Store.Status.DRAFT and store.name == "Spice Route" and store.city == "Bengaluru"
    assert api.get(f"/api/v1/stores/{store.slug}").status_code == 404  # hidden until it opens
    assert connect(partner) == "already connected"  # idempotent

    # Can't open an empty restaurant; the reason is shown, nothing changes.
    r = owner.post("/api/v1/partner/availability", {"available": True}, format="json")
    assert r.status_code == 409 and "Add at least one item" in r.json()["error"]["message"]

    cat = owner.post(f"{R}/menu/categories", {"name": "Mains"}, format="json").json()
    item = owner.post(f"{R}/menu/items", {"name": "Ghee Roast Dosa", "categoryId": cat["id"], "price": "140"}, format="json")
    assert item.status_code == 201, item.content
    item = item.json()
    assert owner.post("/api/v1/partner/availability", {"available": True}, format="json").status_code == 200
    store.refresh_from_db()
    assert store.status == Store.Status.ACTIVE and store.is_accepting_orders

    # Customers see it, at the partner's price.
    menu = api.get(f"/api/v1/stores/{store.slug}/menu").json()["categories"]
    dosa = next(x for c in menu for x in c["products"] if x["name"] == "Ghee Roast Dosa")
    assert Decimal(dosa["price"]) == Decimal("140")
    owner.patch(f"{R}/menu/items/{item['id']}", {"price": "150"}, format="json")
    menu = api.get(f"/api/v1/stores/{store.slug}/menu").json()["categories"]
    assert Decimal(next(x for c in menu for x in c["products"] if x["name"] == "Ghee Roast Dosa")["price"]) == Decimal("150")

    eater = auth_api  # a signed-in Click customer
    assert eater.post("/api/v1/customer/cart/items", {"productId": item["id"], "quantity": 1}, format="json").status_code in (200, 201)

    # Another partner can't touch this item (404, not 403: no hint it exists).
    other, q = _onboard("+919000000302", "food", "restaurant")
    _approve(q["partnerCode"])
    assert other.patch(f"{R}/menu/items/{item['id']}", {"price": "1"}, format="json").status_code == 404
    assert Product.objects.get(pk=item["id"]).price == Decimal("150")

    # Click suspends the partner: the restaurant leaves the Customer App; reinstating brings it back.
    services.transition(partner, Partner.Status.SUSPENDED, note="Trust & Safety review")
    store.refresh_from_db()
    assert store.status == Store.Status.SUSPENDED
    assert api.get(f"/api/v1/stores/{store.slug}").status_code == 404
    assert eater.post("/api/v1/customer/cart/items", {"productId": item["id"], "quantity": 1}, format="json").status_code >= 400
    services.transition(partner, Partner.Status.ACTIVE, note="Review closed")
    store.refresh_from_db()
    assert store.status == Store.Status.ACTIVE and api.get(f"/api/v1/stores/{store.slug}").status_code == 200


def test_each_type_gets_its_listing_on_approval():
    ServiceCategory.objects.update_or_create(slug="security", defaults=dict(
        name="Security Staff", profession="Security staff", group="other", partner_categories="security-staffing,manpower-provider"))
    ServiceCategory.objects.update_or_create(slug="cleaning", defaults=dict(
        name="Home Cleaning", profession="Cleaner", group="home", partner_categories="cleaning-service,housekeeping-staffing"))
    Destination.objects.update_or_create(slug="bengaluru", defaults=dict(name="Bengaluru", latitude=12.97, longitude=77.59))

    _, grocer = _onboard("+919000000311", "retail", "grocery-store")
    store = Store.objects.get(partner_link__partner=_approve(grocer["partnerCode"]))
    assert store.store_type == "grocery" and store.status == "draft"

    _, staffing = _onboard("+919000000312", "manpower", "manpower-provider")  # serviceTypes: cleaning, security
    pro = ProviderProfile.objects.get(partner=_approve(staffing["partnerCode"]))
    assert pro.category.slug == "cleaning" and set(pro.services.values_list("category__slug", flat=True)) == {"cleaning", "security"}

    _, cinema = _onboard("+919000000313", "entertainment", "cinema-hall")
    venue = Venue.objects.get(partner_link__partner=_approve(cinema["partnerCode"]))
    assert venue.kind == "cinema" and venue.name == "Galaxy Screens"

    _, hotel = _onboard("+919000000314", "hospitality", "hotel")
    prop = HotelProperty.objects.get(partner=_approve(hotel["partnerCode"]))
    assert prop.is_listed is False and prop.destination.slug == "bengaluru"  # Click lists it after inspection

    _, planner = _onboard("+919000000315", "events", "event-planner")
    ev = EventProvider.objects.get(partner=_approve(planner["partnerCode"]))
    assert ev.is_listed is False and ev.city == "Bengaluru"

    _, bus = _onboard("+919000000316", "travel", "bus-operator")
    bus_partner = _approve(bus["partnerCode"])
    op = Operator.objects.get(partner=bus_partner)
    assert op.mode == "bus" and op.status == "active"
    services.transition(bus_partner, Partner.Status.SUSPENDED)
    op.refresh_from_db()
    assert op.status == "suspended"  # their departures leave customer search


def test_rejected_partner_gets_no_listing():
    _, p = _onboard("+919000000321", "food", "restaurant")
    partner = Partner.objects.get(partner_code=p["partnerCode"])
    services.review_verification(partner, approve=False, reviewer=_staff(), note="Licence unreadable")
    assert not Store.objects.filter(partner_link__partner=partner).exists()

"""Travel mode of Click Partner: packages with itinerary and prices, schedule guards, closures, trips manifest,
check-in, provider cancellation with full refund, photos, offers, policy and insights — on the customer booking rows."""

from datetime import timedelta
from decimal import Decimal as D
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.experiences import booking
from apps.experiences.models import Attraction, ExperienceBooking, ExperienceOffer, Offering, Price
from apps.experiences.tests import book, client, fund, on
from apps.partners.test_home import make_partner
from conftest import make_customer

pytestmark = pytest.mark.django_db
TR = "/api/v1/partner/travel"
ALL = list(range(7))


@pytest.fixture
def tours(db):
    partner, c = make_partner("activity-provider", "tours@x.test", available=True, name="Deccan Trails")
    place = Attraction.objects.create(slug="deccan-trails", name="Deccan Trails", kind="tour", city="Hyderabad", provider=partner, bookable=True,
                                      opening={"days": ALL, "open": "06:00", "close": "20:00"}, free_cancel_hours=24, cancel_fee_percent=100)
    walk = Offering.objects.create(attraction=place, kind="tour", booking_model="slot", name="Old City walk", days=ALL, slot_times=["07:00"], capacity=4)
    Price.objects.create(offering=walk, visitor="adult", amount=D("800"))
    user = make_customer("traveller@x.test")
    fund(user)
    return {"partner": partner, "c": c, "place": place, "walk": walk, "cust": client(user)}


def test_only_experience_partners(db):
    _, hotel = make_partner("hotel", "h@x.test")
    assert hotel.get(f"{TR}/listings").json()["error"]["code"] == "not_travel"
    _, unlinked = make_partner("activity-provider", "u@x.test")
    assert unlinked.get(f"{TR}/listings").json()["error"]["code"] == "not_connected"


def test_create_package_customers_see_itinerary_and_book(tours):
    c = tours["c"]
    body = {"kind": "package", "name": "Hampi heritage weekend", "bookingModel": "ticket", "days": [5], "capacity": 12, "maxPerBooking": 6,
            "durationMinutes": 2 * 24 * 60, "includes": ["Stay", "Breakfast", "Guide"], "excludes": ["Lunch", "Entry tickets"],
            "itinerary": [{"title": "Day 1 · Virupaksha", "detail": "Temple and bazaar"}, {"title": "Day 2 · Vittala", "detail": "Stone chariot"}],
            "pickupPoints": ["Majestic", "Hebbal"], "prices": [{"visitor": "adult", "amount": "5400"}, {"visitor": "child", "amount": "3200"}]}
    assert c.post(f"{TR}/listings", {**body, "kind": "darshan"}, format="json").status_code == 400  # travel partners sell tours/packages/activities
    assert c.post(f"{TR}/listings", {**body, "days": []}, format="json").json()["error"]["details"]["days"]
    r = c.post(f"{TR}/listings", body, format="json")
    assert r.status_code == 201, r.content
    pkg = r.json()
    assert pkg["itinerary"][1]["title"] == "Day 2 · Vittala" and [p["amount"] for p in pkg["prices"]] == ["5400.00", "3200.00"]
    detail = tours["cust"].get("/api/v1/experiences/attractions/deccan-trails").json()
    o = [x for x in detail["offerings"] if x["name"] == "Hampi heritage weekend"][0]
    assert o["excludes"] == ["Lunch", "Entry tickets"] and len(o["itinerary"]) == 2
    sat = next(booking.today() + timedelta(days=i) for i in range(1, 8) if (booking.today() + timedelta(days=i)).weekday() == 5)
    b = book(tours["cust"], Offering.objects.get(pk=pkg["id"]), sat, {"adult": 2}, pickupPoint="Hebbal")
    assert b.status_code == 201, b.content
    # Can't drop Saturday or cut capacity below what's booked.
    assert c.patch(f"{TR}/listings/{pkg['id']}", {"days": [6]}, format="json").json()["error"]["code"] == "bookings_affected"
    assert c.patch(f"{TR}/listings/{pkg['id']}", {"capacity": 1, "maxPerBooking": 1}, format="json").json()["error"]["code"] == "bookings_affected"
    ok = c.patch(f"{TR}/listings/{pkg['id']}", {"capacity": 20, "prices": [{"visitor": "adult", "amount": "5600"}]}, format="json").json()
    assert ok["capacity"] == 20 and len(ok["prices"]) == 1
    trips = c.get(f"{TR}/trips", {"date": sat.isoformat()}).json()
    t = [x for x in trips["trips"] if x["title"] == "Hampi heritage weekend"][0]
    assert t["travellers"] == 2 and t["pickups"] == [{"point": "Hebbal", "travellers": 2}]


def test_check_in_cancel_closure_refunds(tours):
    c, cust, walk = tours["c"], tours["cust"], tours["walk"]
    today = book(cust, walk, booking.today() + timedelta(days=0), {"adult": 1}, slot="07:00")
    if today.status_code != 201:  # 07:00 has passed today: book tomorrow and move it to today for the check-in test
        today = book(cust, walk, on(1), {"adult": 1}, slot="07:00")
        ExperienceBooking.objects.filter(pk=today.json()["id"]).update(visit_date=booking.today())
    tb = ExperienceBooking.objects.get(pk=today.json()["id"])
    assert c.post(f"{TR}/check-in", {"code": "ZZZZZZZZ"}, format="json").json()["code"] == "not_found"
    ok = c.post(f"{TR}/check-in", {"code": tb.number}, format="json").json()
    assert ok["valid"] and ok["booking"]["checkedInAt"]
    again = c.post(f"{TR}/check-in", {"code": tb.entry_code}, format="json").json()
    assert not again["valid"] and again["code"] == "already_used"

    later = book(cust, walk, on(3), {"adult": 2}, slot="07:00").json()
    assert c.post(f"{TR}/bookings/{later['id']}/cancel", {"reason": ""}, format="json").status_code == 400
    d = c.post(f"{TR}/bookings/{later['id']}/cancel", {"reason": "Heavy rain alert"}, format="json").json()
    assert d["status"] == "cancelled" and d["cancelledBy"] == "You" and d["refund"]["amount"] == d["total"]

    other = book(cust, walk, on(4), {"adult": 1}, slot="07:00").json()
    blocked = c.post(f"{TR}/closures", {"date": on(4).isoformat(), "reason": "Festival"}, format="json")
    assert blocked.status_code == 409 and blocked.json()["error"]["details"]["bookings"] == 1
    assert c.post(f"{TR}/closures", {"date": on(4).isoformat(), "reason": "Festival", "cancelBookings": True}, format="json").json()["cancelled"] == 1
    assert ExperienceBooking.objects.get(pk=other["id"]).refunded == D(other["total"])
    assert c.get(f"{TR}/bookings", {"view": "cancelled"}).json()["total"] == 2


def test_photos_offers_policy_reviews_insights(tours, settings, tmp_path):
    from PIL import Image

    settings.MEDIA_ROOT = tmp_path
    c, place = tours["c"], tours["place"]
    buf = BytesIO()
    Image.new("RGB", (1200, 800), (20, 120, 200)).save(buf, "JPEG")
    r = c.post(f"{TR}/photos", {"file": SimpleUploadedFile("t.jpg", buf.getvalue(), content_type="image/jpeg"), "caption": "Charminar at dawn"}, format="multipart")
    assert r.status_code == 201 and r.json()["photos"][0]["url"].endswith(".webp")
    assert place.images.first().caption == "Charminar at dawn"

    assert c.post(f"{TR}/offers", {"title": "Monsoon 15%", "percent": 80, "endsAt": on(10).isoformat()}, format="json").status_code == 400
    o = c.post(f"{TR}/offers", {"title": "Monsoon 15%", "percent": 15, "endsAt": on(10).isoformat()}, format="json")
    assert o.status_code == 201 and o.json()["offers"][0]["state"] == "live"
    assert ExperienceOffer.objects.get(title="Monsoon 15%").attraction_id == place.id

    p = c.put(f"{TR}/policy", {"refundable": True, "freeCancelHours": 48, "cancelFeePercent": 25}, format="json").json()
    assert p["freeCancelHours"] == 48
    assert c.get(f"{TR}/reviews").json()["count"] == 0
    book(tours["cust"], tours["walk"], on(1), {"adult": 2}, slot="07:00")
    ExperienceBooking.objects.update(visit_date=booking.today())
    ins = c.get(f"{TR}/insights", {"days": 7}).json()
    assert ins["bookings"] == 1 and ins["travellers"] == 2 and ins["packages"][0]["title"] == "Old City walk"

"""Cinema mode of Click Partner: schedule and show creation, seat layouts, bookings, ticket entry, cancellations, food, offers, insights."""

from datetime import datetime, time, timedelta

import pytest
from django.utils import timezone

from apps.bookings import engagement
from apps.bookings.models import Booking, Show, ShowOffer
from apps.bookings.test_showtime import TZ, book, hold, world  # noqa: F401 (fixture)
from apps.notifications.models import Notification
from apps.partners.models import PartnerVenue
from apps.partners.test_home import make_partner

pytestmark = pytest.mark.django_db
CI = "/api/v1/partner/cinema"


@pytest.fixture
def venue(world):
    partner, client = make_partner("cinema-hall", "cinema@x.test", available=True, name="Click Cineplex")
    PartnerVenue.objects.create(partner=partner, venue=world["cinema"])
    return {**world, "partner": partner, "c": client}


def at(days, hh, mm=0):
    d = timezone.localtime(timezone.now(), TZ).date() + timedelta(days=days)
    return datetime.combine(d, time(hh, mm)).strftime("%Y-%m-%dT%H:%M")


PRICES = [{"tier": "classic", "price": "220"}, {"tier": "recliner", "price": "480"}]


def test_only_cinema_partners(db):
    _, hotel = make_partner("hotel", "h@x.test")
    assert hotel.get(f"{CI}/schedule").json()["error"]["code"] == "not_cinema"
    _, unlinked = make_partner("cinema-hall", "u@x.test")
    assert unlinked.get(f"{CI}/schedule").json()["error"]["code"] == "not_connected"


def test_create_show_checks_clashes_and_is_bookable_by_customers(venue):
    c, film, screen = venue["c"], venue["film"], venue["screen"]
    body = {"eventId": str(film.id), "screenId": str(screen.id), "startsAt": at(3, 18), "format": "IMAX", "language": "Hindi", "prices": PRICES}
    assert c.post(f"{CI}/shows", {**body, "prices": PRICES[:1]}, format="json").json()["error"]["details"]["prices"]
    assert c.post(f"{CI}/shows", {**body, "format": "4DX"}, format="json").status_code == 400
    assert c.post(f"{CI}/shows", {**body, "language": "Tamil"}, format="json").status_code == 400
    r = c.post(f"{CI}/shows", body, format="json")
    assert r.status_code == 201, r.content
    s = r.json()
    assert s["state"] == "scheduled" and s["capacity"] == 15 and [p["price"] for p in s["prices"]] == ["220.00", "480.00"]
    # 140 min film + 15 min cleaning: 20:30 overlaps, 20:40 is free.
    busy = c.post(f"{CI}/shows", {**body, "startsAt": at(3, 20, 30)}, format="json")
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "screen_busy"
    assert c.post(f"{CI}/shows", {**body, "startsAt": at(3, 20, 40)}, format="json").status_code == 201
    # Customers can hold and book the new show at the venue's prices.
    h = hold(venue["api"], Show.objects.get(pk=s["id"]), ["C1"]).json()
    assert book(venue["api"], h["id"]).status_code == 201
    detail = c.get(f"{CI}/shows/{s['id']}").json()
    assert detail["sold"] == 1 and detail["revenue"] == "480.00"
    assert [x for x in detail["seatMap"][2]["seats"] if x["label"] == "C1"][0]["state"] == "sold"
    # Booked: time is locked, prices for unsold seats can still change.
    locked = c.patch(f"{CI}/shows/{s['id']}", {"startsAt": at(3, 9)}, format="json")
    assert locked.json()["error"]["code"] == "show_has_bookings"
    ok = c.patch(f"{CI}/shows/{s['id']}", {"prices": [{"tier": "classic", "price": "250"}, {"tier": "recliner", "price": "500"}]}, format="json")
    assert ok.status_code == 200 and ok.json()["prices"][0]["price"] == "250.00"
    sched = c.get(f"{CI}/schedule", {"date": at(3, 0)[:10]}).json()
    assert [x["startsAt"][11:16] for x in sched["shows"]] and sched["summary"]["sold"] == 1


def test_bookings_check_in_and_venue_cancellation_refunds(venue):
    c, api, imax = venue["c"], venue["api"], venue["imax"]
    h = hold(api, imax, ["A1", "A2"]).json()
    b = book(api, h["id"]).json()
    lst = c.get(f"{CI}/bookings", {"view": "upcoming"}).json()
    assert lst["results"][0]["reference"] == b["reference"] and lst["results"][0]["seats"] == ["A1", "A2"]
    assert c.get(f"{CI}/bookings", {"view": "upcoming", "q": "a2"}).json()["total"] == 1
    # Entry: too early tomorrow, then valid once the show is near, then already used; wrong show is refused.
    assert c.post(f"{CI}/check-in", {"code": b["reference"]}, format="json").json()["code"] == "too_early"
    Show.objects.filter(pk=imax.id).update(starts_at=timezone.now() + timedelta(minutes=40))
    other = Show.objects.exclude(pk=imax.id).filter(venue=venue["cinema"]).first()
    assert c.post(f"{CI}/check-in", {"code": b["reference"], "showId": str(other.id)}, format="json").json()["code"] == "wrong_show"
    booking = Booking.objects.get(reference=b["reference"])
    ok = c.post(f"{CI}/check-in", {"code": engagement.ticket_code(booking)}, format="json").json()
    assert ok["valid"] and ok["booking"]["checkedInAt"]
    again = c.post(f"{CI}/check-in", {"code": b["reference"]}, format="json").json()
    assert not again["valid"] and again["code"] == "already_used"
    assert c.post(f"{CI}/check-in", {"code": "nonsense"}, format="json").json()["code"] == "not_a_ticket"
    assert c.post(f"{CI}/bookings/{b['id']}/cancel", {"reason": "Projector fault"}, format="json").json()["error"]["code"] == "booking_not_cancellable"

    # Venue cancels a whole show: every booking is refunded and the customer is told why.
    day2 = Show.objects.filter(venue=venue["cinema"], starts_at__gt=timezone.now() + timedelta(days=1)).first()
    b2 = book(api, hold(api, day2, ["B1"]).json()["id"]).json()
    assert c.post(f"{CI}/shows/{day2.id}/cancel", {"reason": ""}, format="json").status_code == 400
    r = c.post(f"{CI}/shows/{day2.id}/cancel", {"reason": "Screen maintenance"}, format="json").json()
    assert r["state"] == "cancelled" and r["refunded"] == 1
    d = c.get(f"{CI}/bookings/{b2['id']}").json()
    assert d["status"] == "cancelled" and d["cancelledBy"] == "Venue" and d["cancelReason"] == "Screen maintenance"
    assert d["refund"]["status"] == "refunded" and d["refund"]["amount"] == d["total"]
    assert Notification.objects.filter(title__startswith="Show cancelled").exists()
    assert c.get(f"{CI}/bookings", {"view": "refunded"}).json()["total"] == 1
    assert c.post(f"{CI}/check-in", {"code": b2["reference"]}, format="json").json()["code"] == "cancelled"


def test_screens_layout_guard_food_offers_titles_insights(venue):
    c, api, imax, screen = venue["c"], venue["api"], venue["imax"], venue["screen"]
    book(api, hold(api, imax, ["B2"]).json()["id"])
    layout = screen.layout
    blocked = {**layout, "rows": [dict(r, unavailable=[2]) if r["row"] == "B" else r for r in layout["rows"]]}
    r = c.patch(f"{CI}/screens/{screen.id}", {"layout": blocked}, format="json")
    assert r.status_code == 409 and r.json()["error"]["details"]["seats"] == ["B2"]
    fine = {**layout, "rows": [dict(r, unavailable=[5]) if r["row"] == "B" else r for r in layout["rows"]]}
    scr = c.patch(f"{CI}/screens/{screen.id}", {"layout": fine}, format="json").json()["screens"][0]
    assert scr["blocked"] == 2 and scr["capacity"] == 14
    assert c.post(f"{CI}/screens", {"name": "audi 1", "formats": ["2D"], "layout": layout}, format="json").status_code == 400
    new = c.post(f"{CI}/screens", {"name": "Audi 2", "formats": ["2D", "3D"], "layout": {
        "tiers": [{"code": "classic", "name": "Classic"}], "rows": [{"row": "A", "tier": "classic", "seats": 10}]}}, format="json")
    assert new.status_code == 201 and len(new.json()["screens"]) == 2

    f = c.post(f"{CI}/food", {"name": "Large popcorn", "category": "popcorn", "price": "260"}, format="json").json()["items"]
    item = [i for i in f if i["name"] == "Large popcorn"][0]
    assert c.patch(f"{CI}/food/{item['id']}", {"isAvailable": False}, format="json").json()["items"][0]["isAvailable"] is False

    ends = at(5, 23)
    assert c.post(f"{CI}/offers", {"title": "Too much", "discountType": "percent", "value": "80", "endsAt": ends}, format="json").status_code == 400
    o = c.post(f"{CI}/offers", {"title": "Weekday 20% off", "discountType": "percent", "value": "20", "maxDiscount": "150",
                                "endsAt": ends}, format="json")
    assert o.status_code == 201 and o.json()["offers"][0]["state"] == "live"
    assert ShowOffer.objects.get(title="Weekday 20% off").venue_id == venue["cinema"].id

    t = c.get(f"{CI}/titles").json()["titles"]
    assert {x["title"] for x in t} >= {"Monsoon Protocol", "Kaveri Nights"}
    Show.objects.filter(pk=imax.id).update(starts_at=timezone.now() - timedelta(hours=1))
    ins = c.get(f"{CI}/insights", {"days": 7}).json()
    assert ins["shows"] == 1 and ins["ticketsSold"] == 1 and ins["titles"][0]["title"] == "Monsoon Protocol"

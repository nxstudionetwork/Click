"""Hotel mode of Click Partner: rooms & rates, calendar without overbooking, reservations, housekeeping, offers, insights."""

from datetime import timedelta
from decimal import Decimal as D

import pytest

from apps.hotels import engine
from apps.hotels.models import HotelBooking, HotelOffer, HotelRoom, RoomInventory
from apps.hotels.tests import book, city, fund, hotel, stay  # noqa: F401 (fixtures/helpers)
from apps.wallet.services import balance

pytestmark = pytest.mark.django_db
H = "/api/v1/partner/hotel"


def test_only_hotel_partners_reach_hotel_tools(api, city):
    from apps.partners.test_home import make_partner

    _, driver = make_partner("cab-driver", "d@x.test")
    assert driver.get(f"{H}/room-types").json()["error"]["code"] == "not_hotel"
    _, unlinked = make_partner("hotel", "h@x.test")
    assert unlinked.get(f"{H}/room-types").json()["error"]["code"] == "not_connected"
    assert api.get(f"{H}/room-types").status_code == 401


def test_room_types_and_rates_reach_customers(api, city):
    p, room, rates, pc = hotel(city, "Lakeview", price="3000")
    r = pc.post(f"{H}/room-types", {"name": "Suite", "roomClass": "suite", "beds": "1 King", "maxAdults": 2, "maxOccupancy": 3,
                                   "totalUnits": 2}, format="json")
    assert r.status_code == 201, r.content
    suite = r.json()
    assert pc.post(f"{H}/room-types", {"name": "suite", "roomClass": "suite", "beds": "x", "maxAdults": 2, "maxOccupancy": 2,
                                      "totalUnits": 1}, format="json").status_code == 409
    rate = pc.post(f"{H}/room-types/{suite['id']}/rates", {"name": "Suite with breakfast", "mealPlan": "breakfast", "price": "7500",
                                                          "weekendPrice": "8500", "refundable": True, "freeCancelDays": 3,
                                                          "cancelFeePercent": 50, "payment": "pay_now"}, format="json")
    assert rate.status_code == 201 and rate.json()["rates"][0]["price"] == "7500.00"
    ci, co = stay(days=20)
    prop = api.get(f"/api/v1/hotels/properties/{p.id}", {"check_in": ci.isoformat(), "check_out": co.isoformat(), "adults": 2}).json()
    assert "Suite" in str(prop)
    bad = pc.post(f"{H}/room-types/{suite['id']}/rates", {"name": "x", "price": "-5"}, format="json")
    assert bad.status_code == 400


def test_calendar_never_goes_below_booked_rooms(auth_api, city, customer):
    p, room, rates, pc = hotel(city, "Two Rooms", units=2, price="2000")
    fund(customer)
    ci, co = stay(days=5, nights=2)
    b = book(auth_api, rates[0], ci, co).json()
    auth_api.post(f"/api/v1/customer/hotels/bookings/{b['id']}/pay", format="json")
    cal = pc.get(f"{H}/calendar", {"start": ci.isoformat(), "days": 3}).json()
    night = next(r for r in cal["rooms"] if r["name"] == "Deluxe")["nights"][0]
    assert (night["units"], night["booked"], night["free"], night["price"]) == (2, 1, 1, "2000.00")
    r = pc.post(f"{H}/calendar", {"roomId": str(room.id), "start": ci.isoformat(), "end": co.isoformat(), "units": 0}, format="json")
    assert r.status_code == 400 and "already booked" in r.json()["error"]["details"]["units"][0]
    assert pc.patch(f"{H}/room-types/{room.id}", {"totalUnits": 0}, format="json").status_code == 400
    ok = pc.post(f"{H}/calendar", {"roomId": str(room.id), "start": ci.isoformat(), "end": ci.isoformat(), "price": "2600", "closed": False},
                 format="json")
    assert ok.status_code == 200
    assert RoomInventory.objects.get(room_type=room, date=ci).price_override == D("2600")
    # closing stops new bookings (existing one stays)
    pc.post(f"{H}/calendar", {"roomId": str(room.id), "start": ci.isoformat(), "end": ci.isoformat(), "closed": True}, format="json")
    assert engine.free_units(room, [ci]) == 0 and HotelBooking.objects.get(pk=b["id"]).status == "confirmed"


def test_check_in_with_room_housekeeping_and_check_out(auth_api, city, customer):
    p, room, rates, pc = hotel(city, "Old City Inn", units=2, price="2000")
    assert pc.post(f"{H}/housekeeping", {"roomTypeId": str(room.id), "numbers": "101, 102, 103"}, format="json").status_code == 400  # > units
    hk = pc.post(f"{H}/housekeeping", {"roomTypeId": str(room.id), "numbers": "101, 102", "floor": "1"}, format="json").json()
    assert [r["number"] for r in hk["rooms"]] == ["101", "102"]
    r101 = next(r for r in hk["rooms"] if r["number"] == "101")
    pc.patch(f"{H}/housekeeping/{r101['id']}", {"status": "dirty"}, format="json")

    ci, co = stay(days=10)
    b = book(auth_api, rates[0], ci, co, paymentMode="at_property").json()
    HotelBooking.objects.filter(pk=b["id"]).update(check_in=engine.today(), check_out=engine.today() + timedelta(days=2))
    res = pc.get(f"{H}/reservations", {"view": "arrivals"}).json()
    assert res["results"][0]["number"] == b["number"] and res["views"][0]["count"] == 1
    detail = pc.get(f"{H}/reservations/{b['id']}").json()
    assert {x["number"] for x in detail["assignableRooms"]} == {"101", "102"}
    A = f"{H}/reservations/{b['id']}"
    assert pc.post(f"{A}/check_in", {"roomId": r101["id"]}, format="json").json()["error"]["details"]["roomId"][0].startswith("Room 101")
    r102 = next(r for r in hk["rooms"] if r["number"] == "102")
    after = pc.post(f"{A}/check_in", {"roomId": r102["id"]}, format="json").json()
    assert after["status"] == "in_house" and after["roomNumber"] == "102"
    assert pc.get(f"{H}/housekeeping").json()["summary"]["occupied"] == 1
    assert pc.post(f"{A}/check_out", format="json").json()["error"]["code"] == "not_paid"
    pc.post(f"{A}/paid_at_property", format="json")
    assert pc.post(f"{A}/check_out", format="json").json()["status"] == "completed"
    assert HotelRoom.objects.get(number="102", property=p).status == "dirty"  # housekeeping takes over


def test_property_cancellation_refunds_in_full_and_no_show_follows_policy(auth_api, city, customer):
    p, room, rates, pc = hotel(city, "Riverside", units=3, price="2000", refundable_days=2)
    fund(customer)
    start = balance(customer.customer_profile)
    ci, co = stay(days=8)
    b = book(auth_api, rates[1], ci, co).json()  # breakfast rate: 50% fee after the free window
    auth_api.post(f"/api/v1/customer/hotels/bookings/{b['id']}/pay", format="json")
    assert pc.post(f"{H}/reservations/{b['id']}/cancel", {"reason": "x"}, format="json").status_code == 400
    r = pc.post(f"{H}/reservations/{b['id']}/cancel", {"reason": "Water supply problem this week"}, format="json").json()
    assert r["status"] == "cancelled" and r["paymentStatus"] == "refunded"
    assert balance(customer.customer_profile) == start  # every rupee back

    b2 = book(auth_api, rates[1], ci, co).json()
    auth_api.post(f"/api/v1/customer/hotels/bookings/{b2['id']}/pay", format="json")
    HotelBooking.objects.filter(pk=b2["id"]).update(check_in=engine.today() - timedelta(days=1), check_out=engine.today() + timedelta(days=1))
    total = D(HotelBooking.objects.get(pk=b2["id"]).total)
    ns = pc.post(f"{H}/reservations/{b2['id']}/no_show", format="json").json()
    assert ns["status"] == "no_show" and D(ns["refunded"]) == engine.money(total / 2)


def test_offers_need_click_approval_and_insights_are_real(auth_api, city, customer):
    from apps.hotels.partner_hotel import review_offer

    p, room, rates, pc = hotel(city, "Offer Inn", price="2000")
    r = pc.post(f"{H}/offers", {"title": "Long stay saver", "kind": "long_stay", "percent": 15, "minNights": 3,
                                "endsAt": (engine.datetime.now(engine.tz()) + timedelta(days=30)).isoformat()}, format="json")
    assert r.status_code == 201 and r.json()["offers"][0]["state"] == "pending"
    o = HotelOffer.objects.get(property=p)
    assert o.is_active is False  # guests can't use it yet
    review_offer(o, True)
    assert pc.get(f"{H}/offers").json()["offers"][0]["state"] == "live"
    assert pc.post(f"{H}/offers/{o.id}/pause", format="json").json()["offers"][0]["state"] == "paused"

    fund(customer)
    b = book(auth_api, rates[0], *stay(days=3)).json()
    auth_api.post(f"/api/v1/customer/hotels/bookings/{b['id']}/pay", format="json")
    HotelBooking.objects.filter(pk=b["id"]).update(check_in=engine.today() - timedelta(days=3), check_out=engine.today() - timedelta(days=1),
                                                   status="completed")
    ins = pc.get(f"{H}/insights", {"days": 7}).json()
    assert ins["roomNights"] == 2 and D(ins["roomRevenue"]) > 0 and ins["occupancy"] is not None and ins["adr"] is not None

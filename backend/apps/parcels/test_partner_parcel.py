"""Parcel mode of Click Partner: deliveries with detail and PINs, preferences that matching respects, performance."""

import pytest

from apps.parcels.models import ParcelJobOffer, ParcelOrder
from apps.parcels.tests import NOON, at_noon, book, config, quote, rider  # noqa: F401 (fixtures/helpers)

pytestmark = pytest.mark.django_db
P = "/api/v1/partner/parcel"


def test_only_parcel_partners_reach_delivery_tools(config):
    from apps.partners.test_home import make_partner

    _, hotel = make_partner("hotel", "h@x.test")
    assert hotel.get(f"{P}/deliveries").json()["error"]["code"] == "not_parcel"


def test_request_detail_hides_contacts_until_accepted_then_full_pin_flow(auth_api, config, at_noon):
    p1, c1 = rider()
    parcel_id = book(auth_api, quote(auth_api), payment="cash").json()["id"]
    parcel = ParcelOrder.objects.get(pk=parcel_id)
    lst = c1.get(f"{P}/deliveries", {"view": "requests"}).json()
    assert lst["views"][0]["count"] == 1 and lst["results"][0]["id"] == parcel_id
    offer = c1.get(f"{P}/deliveries/{parcel_id}").json()
    assert offer["offer"] is True and offer["pickup"]["name"] == "" and offer["pickup"]["phone"].endswith("3210") and "98765" not in offer["pickup"]["phone"]
    assert parcel.pickup_pin not in str(offer) and parcel.delivery_pin not in str(offer)

    d = c1.post(f"{P}/deliveries/{parcel_id}/accept", format="json").json()
    assert d["offer"] is False and d["pickup"]["phone"] == "+91 98765 43210" and d["payment"]["cashToCollect"] == d["payment"]["total"]
    c1.post(f"{P}/deliveries/{parcel_id}/arrived", format="json")
    assert c1.get(f"{P}/deliveries/{parcel_id}").json()["pinNeeded"]["pickup"] is True
    assert c1.post(f"{P}/deliveries/{parcel_id}/pickup", {"code": "9999" if parcel.pickup_pin != "9999" else "1111"}, format="json").json()["error"]["code"] == "wrong_pin"
    c1.post(f"{P}/deliveries/{parcel_id}/pickup", {"code": parcel.pickup_pin}, format="json")
    done = c1.post(f"{P}/deliveries/{parcel_id}/deliver", {"code": parcel.delivery_pin}, format="json").json()
    assert done["status"] == "delivered" and [p["kind"] for p in done["proofs"]] == ["Pickup", "Delivery"]
    hist = c1.get(f"{P}/deliveries", {"view": "history"}).json()
    assert hist["results"][0]["id"] == parcel_id
    perf = c1.get(f"{P}/performance", {"days": 7}).json()
    assert perf["delivered"] == 1 and perf["cashCollected"] == perf["value"] and perf["successRate"] == 100.0


def test_preferences_shape_which_requests_a_partner_gets(auth_api, config, at_noon):
    p1, c1 = rider()
    p2, c2 = rider("near@click.test", at=(12.9740, 77.6390))
    prefs = c1.get(f"{P}/preferences").json()
    assert prefs["radiusKm"] == "8.0" and prefs["acceptCash"] is True and prefs["serviceChoices"]
    assert c1.patch(f"{P}/preferences", {"radiusKm": 40}, format="json").status_code == 400
    c1.patch(f"{P}/preferences", {"acceptCash": False}, format="json")
    cash_job = book(auth_api, quote(auth_api), payment="cash").json()["id"]
    offered = set(ParcelJobOffer.objects.filter(parcel_id=cash_job).values_list("partner_id", flat=True))
    assert p1.id not in offered and p2.id in offered  # p1 doesn't take cash jobs
    other = next(x["value"] for x in prefs["serviceChoices"] if x["value"] != ParcelOrder.objects.get(pk=cash_job).service.code)
    assert c2.patch(f"{P}/preferences", {"services": [other]}, format="json").json()["services"] == [other]  # p2 stops taking this service
    assert not ParcelJobOffer.objects.filter(parcel_id=cash_job, partner=p2, response="pending").exists()

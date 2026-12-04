"""Rides: pay online after the trip. Nothing is charged before the ride ends; one unpaid online ride at a time."""

import pytest
from rest_framework.test import APIClient

from apps.payments.models import Payment
from apps.rides.tests import book, cab, make_driver  # noqa: F401 — `cab` is a fixture

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def sandbox(settings):
    settings.CLICK_PAYMENT_SANDBOX = True
    settings.CLICK_PAYMENT_PROVIDER = ""


def _finish(ride_id, driver_user):
    d = APIClient()
    d.force_authenticate(driver_user)
    assert d.post(f"/api/v1/partner/rides/{ride_id}/accept").status_code == 200
    for step in ("driver_arrived", "in_progress", "completed"):
        assert d.post(f"/api/v1/partner/rides/{ride_id}/status", {"status": step}, format="json").status_code == 200


def test_ride_paid_online_after_the_trip_and_unpaid_rides_block_the_next(auth_api, cab, customer):
    _, driver_user = make_driver()
    r = book(auth_api, paymentMethod="online")
    assert r.status_code == 201, r.json()
    ride_id = r.json()["id"]
    assert not Payment.objects.filter(ride_id=ride_id).exists()  # nothing charged up front
    url = f"/api/v1/customer/rides/{ride_id}/pay"
    assert auth_api.post(url, {"method": "upi"}, format="json").status_code == 409  # not finished yet
    _finish(ride_id, driver_user)
    # Finished but unpaid: the next online ride waits until this one is paid (cash still works).
    blocked = book(auth_api, paymentMethod="online")
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "ride_unpaid"
    pay = auth_api.post(url, {"method": "upi"}, format="json").json()["onlinePayment"]
    assert pay["booking"]["kind"] == "ride" and pay["amount"] == r.json()["fare"]["total"]
    auth_api.post(f"/api/v1/customer/payments/intents/{pay['reference']}/sandbox", {"outcome": "succeeded"}, format="json")
    assert Payment.objects.get(provider_reference=pay["reference"]).status == "captured"
    assert auth_api.post(url, {"method": "upi"}, format="json").status_code == 409  # already paid
    assert book(auth_api, paymentMethod="online").status_code == 201


def test_online_rides_need_a_payment_provider(auth_api, cab, settings):
    settings.CLICK_PAYMENT_SANDBOX = False
    make_driver()
    r = book(auth_api, paymentMethod="online")
    assert r.status_code == 503 and r.json()["error"]["code"] == "online_payment_unavailable"

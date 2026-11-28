"""Held bookings (hotels, travel, experiences) can be paid online: confirmed only by the provider's verified result,
a failed attempt keeps the hold for a retry, and money that arrives too late is refunded, never kept."""

from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.hotels.models import HotelBooking
from apps.eventhub.tests import home, registry  # noqa: F401 — fixtures
from apps.hotels.tests import CUST, book, city, hotel, stay  # noqa: F401 — `city` is a fixture
from apps.payments.models import Payment
from apps.wallet.models import WalletTransaction

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def sandbox(settings):
    settings.CLICK_PAYMENT_SANDBOX = True
    settings.CLICK_PAYMENT_PROVIDER = ""


def decide(api, reference, outcome):
    return api.post(f"/api/v1/customer/payments/intents/{reference}/sandbox", {"outcome": outcome}, format="json")


def test_hotel_paid_by_upi_is_confirmed_only_by_the_provider(auth_api, city, customer):
    _, _, rates, _ = hotel(city, "Lake View", units=1, payment="pay_now")
    ci, co = stay()
    r = book(auth_api, rates[0], ci, co, paymentMethod="upi").json()
    pay = r["onlinePayment"]
    assert r["status"] == "pending_payment" and not r["paymentError"]  # held, not charged to the wallet
    assert pay["status"] == "pending" and pay["method"] == "upi" and pay["amount"] == r["total"]
    assert pay["booking"] == {"kind": "hotel", "id": r["id"], "path": f"/hotels/bookings/{r['id']}"}
    assert not WalletTransaction.objects.filter(customer=customer.customer_profile, kind="payment").exists()

    done = decide(auth_api, pay["reference"], "succeeded").json()
    assert done["status"] == "succeeded"
    b = auth_api.get(f"{CUST}/bookings/{r['id']}").json()
    assert b["status"] == "confirmed" and b["paymentStatus"] == "paid"
    assert Payment.objects.get(provider_reference=pay["reference"]).status == "captured"
    assert not WalletTransaction.objects.filter(customer=customer.customer_profile).exists()  # the wallet was never touched


def test_failed_attempt_keeps_the_hold_and_retry_works(auth_api, city, customer):
    _, _, rates, _ = hotel(city, "Lake View", units=1, payment="pay_now")
    ci, co = stay()
    r = book(auth_api, rates[0], ci, co, paymentMethod="card").json()
    decide(auth_api, r["onlinePayment"]["reference"], "failed")
    held = auth_api.get(f"{CUST}/bookings/{r['id']}").json()
    assert held["status"] == "pending_payment" and held["canPay"]

    again = auth_api.post(f"{CUST}/bookings/{r['id']}/pay", {"method": "upi"}, format="json").json()["onlinePayment"]
    assert again["reference"] != r["onlinePayment"]["reference"]
    decide(auth_api, again["reference"], "succeeded")
    assert auth_api.get(f"{CUST}/bookings/{r['id']}").json()["status"] == "confirmed"


def test_money_after_the_hold_ended_is_refunded_to_the_wallet(auth_api, city, customer):
    _, _, rates, _ = hotel(city, "Lake View", units=1, payment="pay_now")
    ci, co = stay()
    r = book(auth_api, rates[0], ci, co, paymentMethod="upi").json()
    HotelBooking.objects.filter(pk=r["id"]).update(hold_expires_at=timezone.now() - timedelta(minutes=1))
    decide(auth_api, r["onlinePayment"]["reference"], "succeeded")
    p = Payment.objects.get(provider_reference=r["onlinePayment"]["reference"])
    assert p.status == "refunded"
    assert WalletTransaction.objects.get(customer=customer.customer_profile, kind="refund").amount == D(r["total"])
    assert auth_api.get(f"{CUST}/bookings/{r['id']}").json()["status"] != "confirmed"


def test_a_replaced_attempt_that_still_succeeds_is_refunded(auth_api, city, customer):
    _, _, rates, _ = hotel(city, "Lake View", units=1, payment="pay_now")
    ci, co = stay()
    r = book(auth_api, rates[0], ci, co, paymentMethod="upi").json()
    first = r["onlinePayment"]["reference"]
    second = auth_api.post(f"{CUST}/bookings/{r['id']}/pay", {"method": "card"}, format="json").json()["onlinePayment"]["reference"]
    decide(auth_api, first, "succeeded")  # the replaced attempt went through after all
    assert Payment.objects.get(provider_reference=first).status == "refunded"
    decide(auth_api, second, "succeeded")
    assert auth_api.get(f"{CUST}/bookings/{r['id']}").json()["status"] == "confirmed"


def test_only_the_owner_sees_or_pays_a_booking_payment(auth_api, city, customer, other_customer):
    _, _, rates, _ = hotel(city, "Lake View", units=1, payment="pay_now")
    ci, co = stay()
    r = book(auth_api, rates[0], ci, co, paymentMethod="upi").json()
    other = APIClient()
    other.force_authenticate(other_customer)
    assert other.get(f"/api/v1/customer/payments/intents/{r['onlinePayment']['reference']}").status_code == 404
    assert other.post(f"{CUST}/bookings/{r['id']}/pay", {"method": "upi"}, format="json").status_code == 404


def test_without_a_provider_online_payment_is_refused(auth_api, city, customer, settings):
    settings.CLICK_PAYMENT_SANDBOX = False
    _, _, rates, _ = hotel(city, "Lake View", units=1, payment="pay_now")
    ci, co = stay()
    r = book(auth_api, rates[0], ci, co, paymentMethod="upi")
    assert r.status_code == 503 and r.json()["error"]["code"] == "online_payment_unavailable"
    assert not HotelBooking.objects.exists()  # nothing was held for a payment that can't be taken



def test_event_booking_paid_online_now_or_after_holding(auth_api, registry, customer, home):
    from apps.eventhub.tests import CUST as EV, book as ev_book, make_plan, package, provider

    p, _ = provider(registry, "Confetti Crew")
    pkg = package(p, registry, price="10000")
    # Pay now by UPI: waits as payment pending until the provider confirms.
    b = ev_book(auth_api, make_plan(auth_api, home, days=20)["id"], packageId=str(pkg.id), paymentMethod="upi").json()
    assert b["status"] == "payment_pending" and b["onlinePayment"]["booking"]["kind"] == "event"
    decide(auth_api, b["onlinePayment"]["reference"], "succeeded")
    done = auth_api.get(f"{EV}/bookings/{b['id']}").json()
    assert done["status"] == "confirmed" and done["paymentStatus"] == "paid"
    # Hold now, pay later by card.
    held = ev_book(auth_api, make_plan(auth_api, home, days=30)["id"], packageId=str(pkg.id), paymentMethod="pay_later").json()
    pay = auth_api.post(f"{EV}/bookings/{held['id']}/pay", {"method": "card"}, format="json").json()["onlinePayment"]
    decide(auth_api, pay["reference"], "succeeded")
    assert auth_api.get(f"{EV}/bookings/{held['id']}").json()["status"] == "confirmed"

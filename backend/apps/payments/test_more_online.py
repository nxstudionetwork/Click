"""Services, Parcels and Showtime paid online: nothing is issued or dispatched before the provider confirms the money,
and money that can't be used is refunded to the Click. Wallet."""

from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.bookings.models import BookedSeat, SeatHold
from apps.bookings.test_showtime import hold as st_hold, world  # noqa: F401 — `world` is a fixture
from apps.parcels.models import ParcelOrder
from apps.parcels.tests import at_noon, book as parcel_book, config, quote as parcel_quote, rider  # noqa: F401 — fixtures
from apps.payments.models import Payment
from apps.professionals.tests import act, book as service_book, catalog, home, pro  # noqa: F401 — fixtures
from apps.wallet.models import WalletTransaction

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def sandbox(settings):
    settings.CLICK_PAYMENT_SANDBOX = True
    settings.CLICK_PAYMENT_PROVIDER = ""


def decide(api, reference, outcome):
    return api.post(f"/api/v1/customer/payments/intents/{reference}/sandbox", {"outcome": outcome}, format="json")


# --- Services: the final bill ---------------------------------------------------------------------------------------

def test_service_bill_paid_by_upi_after_the_job(auth_api, customer, catalog, home):
    p, pc = pro(catalog, "Ramesh Kumar")
    b = service_book(auth_api, catalog["tap"], home, p).json()
    for step in ("accept", "on_the_way", "arrived", "start", "complete"):
        assert act(pc, b["id"], step).status_code == 200, step
    url = f"/api/v1/customer/services/bookings/{b['id']}/pay"
    pay = auth_api.post(url, {"method": "upi"}, format="json").json()["onlinePayment"]
    assert pay["booking"]["kind"] == "service" and pay["amount"] == "234.82"
    assert auth_api.get(f"/api/v1/customer/services/bookings/{b['id']}").json()["status"] == "completed"  # not paid yet
    decide(auth_api, pay["reference"], "failed")
    again = auth_api.post(url, {"method": "card"}, format="json").json()["onlinePayment"]
    decide(auth_api, again["reference"], "succeeded")
    d = auth_api.get(f"/api/v1/customer/services/bookings/{b['id']}").json()
    assert d["status"] == "paid"
    assert auth_api.post(url, {"method": "upi"}, format="json").status_code == 409  # nothing left to pay


# --- Parcels: dispatched only after payment --------------------------------------------------------------------------

def test_parcel_waits_for_payment_then_goes_to_dispatch(auth_api, customer, config, at_noon):
    rider()
    q = parcel_quote(auth_api)
    assert "upi" in q["paymentMethods"]
    r = parcel_book(auth_api, q, payment="upi").json()
    assert r["status"] == "unpaid" and r["onlinePayment"]["booking"]["kind"] == "parcel"
    assert not ParcelOrder.objects.get(pk=r["id"]).job_offers.exists()  # nobody is asked before it's paid
    decide(auth_api, r["onlinePayment"]["reference"], "succeeded")
    d = auth_api.get(f"/api/v1/customer/parcels/{r['id']}").json()
    assert d["status"] in ("searching", "assigned")
    assert ParcelOrder.objects.get(pk=r["id"]).job_offers.exists()
    # Cancelling before a partner is assigned refunds the online payment to the wallet.
    auth_api.post(f"/api/v1/customer/parcels/{r['id']}/cancel", {"reason": "Plans changed"}, format="json")
    assert WalletTransaction.objects.get(customer=customer.customer_profile, kind="refund").amount == D(r["total"])


def test_unpaid_parcel_is_cancelled_when_the_payment_window_ends(auth_api, customer, config, at_noon):
    from apps.payments.gateway import expire_unpaid

    rider()
    r = parcel_book(auth_api, parcel_quote(auth_api), payment="card").json()
    old = timezone.now() - timedelta(hours=1)
    ParcelOrder.objects.filter(pk=r["id"]).update(created_at=old)
    Payment.objects.filter(parcel_id=r["id"]).update(created_at=old)
    expire_unpaid()
    assert ParcelOrder.objects.get(pk=r["id"]).status == "cancelled"
    assert not WalletTransaction.objects.filter(customer=customer.customer_profile, kind="payment").exists()  # nothing charged


# --- Showtime: the ticket is issued on confirmation ------------------------------------------------------------------

def _pay_seats(world, seats=("C1", "C2"), method="upi"):
    import uuid

    api = world["api"]
    h = st_hold(api, world["imax"], list(seats)).json()
    r = api.post("/api/v1/customer/bookings", {"holdId": h["id"], "paymentMethod": method, "idempotencyKey": str(uuid.uuid4())}, format="json")
    assert r.status_code == 202, r.json()
    return api, h, r.json()["onlinePayment"]


def test_showtime_seats_paid_online_become_a_ticket_only_on_confirmation(world):
    api, h, pay = _pay_seats(world)
    assert pay["status"] == "pending" and pay["booking"]["kind"] == "show" and pay["booking"]["id"] is None
    assert not BookedSeat.objects.exists() and SeatHold.objects.filter(pk=h["id"]).exists()  # still only held
    done = decide(api, pay["reference"], "succeeded").json()
    assert done["status"] == "succeeded" and done["booking"]["path"].startswith("/tickets/")
    assert BookedSeat.objects.filter(is_active=True).count() == 2 and not SeatHold.objects.exists()
    p = Payment.objects.get(provider_reference=pay["reference"])
    assert p.booking_id and p.seat_hold_id is None and p.status == "captured"
    t = api.get(f"/api/v1/customer/bookings/{p.booking_id}").json()
    assert t["ticketCode"].startswith("CLICKTKT:")


def test_showtime_failed_payment_keeps_the_seats_and_late_money_is_refunded(world):
    api, h, pay = _pay_seats(world)
    decide(api, pay["reference"], "failed")
    assert SeatHold.objects.filter(pk=h["id"]).exists() and not BookedSeat.objects.exists()
    # Pay again, but the hold ends (and is cleaned up) before the bank confirms: refunded, no ticket.
    import uuid

    again = api.post("/api/v1/customer/bookings", {"holdId": h["id"], "paymentMethod": "card", "idempotencyKey": str(uuid.uuid4())},
                     format="json").json()["onlinePayment"]
    SeatHold.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    st_hold(api, world["imax"], ["A1"])  # any hold request releases expired holds
    decide(api, again["reference"], "succeeded")
    p = Payment.objects.get(provider_reference=again["reference"])
    assert p.status == "refunded" and not BookedSeat.objects.filter(label__in=["C1", "C2"]).exists()
    assert WalletTransaction.objects.filter(customer=world["user"].customer_profile, kind="refund").get().amount == p.amount

"""
Online payment (UPI / card / net banking) for checkouts, through the same provider layer as adding money
(apps/wallet/providers.py). One provider intent covers a whole checkout (every seller's order):

  place checkout with an online method
      → orders are created in "awaiting payment" (stock reserved, store NOT notified), one pending Payment per order,
        all sharing the provider reference
  provider confirms with a signed event (/payments/webhooks/<provider>)
      → succeeded: payments captured, orders move to "placed", store and customer notified
      → failed:    payments failed, orders cancelled, stock restored
  nothing confirmed within CLICK_ONLINE_PAYMENT_TTL_MINUTES → expire_unpaid() cancels them the same way

The app never decides that a payment succeeded; it only shows the state these records hold.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.api.exceptions import ConflictError, DomainError

from .models import Payment

ONLINE = ("upi", "card", "netbanking")
LABEL = {"upi": "UPI", "card": "Card", "netbanking": "Net banking"}


def provider():
    from apps.wallet.providers import current

    return current()


def available_methods() -> list[str]:
    p = provider()
    return list(p.methods) if p else []


class _Ref:  # what a provider needs to describe / sign an intent
    def __init__(self, reference: str, amount: Decimal):
        self.provider_reference, self.amount = reference, amount


def start_for_orders(orders, method: str) -> dict:
    p = provider()
    if p is None:
        raise DomainError("Online payment isn’t available right now. Choose another way to pay.", code="online_payment_unavailable", status_code=503)
    if method not in p.methods:
        raise DomainError("This payment method isn’t available.", code="payment_method_unavailable")
    reference = p.create_intent(None, amount=sum((o.total for o in orders), Decimal("0")))
    for o in orders:
        Payment.objects.create(order=o, method=method, amount=o.total, currency=o.currency, provider=p.name, provider_reference=reference)
    return intent(reference)


def intent(reference: str) -> dict | None:
    """Customer-facing state of one checkout payment (read from the Payment rows)."""
    rows = list(Payment.objects.filter(provider_reference=reference, wallet_topup__isnull=True).select_related("order"))
    if not rows:
        return None
    statuses = {r.status for r in rows}
    state = ("succeeded" if statuses == {Payment.Status.CAPTURED} else "failed" if statuses & {Payment.Status.FAILED} else
             "cancelled" if statuses <= {Payment.Status.CANCELLED, Payment.Status.REFUNDED} else "pending")
    p = provider()
    amount = sum((r.amount for r in rows), Decimal("0"))
    out = {"reference": reference, "status": state, "amount": f"{amount:.2f}", "method": rows[0].method, "method_label": LABEL.get(rows[0].method, rows[0].method),
           "orders": [{"id": str(r.order_id), "number": r.order.number, "status": r.order.status} for r in rows if r.order_id],
           "gift_card_id": next((str(r.gift_card_id) for r in rows if r.gift_card_id), None),
           "booking": next(({"kind": f.split("_")[0], "id": str(getattr(r, f + "_id")), "path": f"{BOOKINGS[f][1]}{getattr(r, f + '_id')}"}
                            for r in rows for f in BOOKINGS if getattr(r, f + "_id")), None),
           "expires_at": (min(r.created_at for r in rows) + timedelta(minutes=settings.CLICK_ONLINE_PAYMENT_TTL_MINUTES)).isoformat()}
    if p and state == "pending" and p.name == rows[0].provider:
        out["client"] = p.client_data(_Ref(reference, amount))
    return out


def owned_reference(customer, reference: str) -> bool:
    from django.db.models import Q

    return Payment.objects.filter(Q(order__customer=customer) | Q(gift_card__buyer=customer) | Q(hotel_booking__customer=customer)
                                  | Q(travel_booking__customer=customer) | Q(experience_booking__customer=customer)
                                  | Q(event_booking__customer=customer), provider_reference=reference).exists()


def start_for_gift_card(card, method: str) -> dict:
    p = provider()
    if p is None:
        raise DomainError("Online payment isn’t available right now. Choose another way to pay.", code="online_payment_unavailable", status_code=503)
    if method not in p.methods:
        raise DomainError("This payment method isn’t available.", code="payment_method_unavailable")
    reference = p.create_intent(card, amount=card.amount)
    Payment.objects.create(gift_card=card, method=method, amount=card.amount, provider=p.name, provider_reference=reference)
    return intent(reference)


# --- held bookings (hotels, travel, experiences) --------------------------------------------------------------------
# A booking is held while it waits for payment. Paying online starts one provider intent for its total and keeps the
# hold for as long as the payment may take; the provider's verified confirmation then confirms the booking through the
# same step as a wallet payment (ticket / PNR / entry code, notifications). A failed payment leaves the hold so the
# customer can retry; a confirmation that arrives after the hold ended is refunded to the Click. Wallet, never lost.
BOOKINGS = {  # Payment field → (domain module, customer-facing path prefix, label)
    "hotel_booking": ("apps.hotels.booking", "/hotels/bookings/", "hotel booking"),
    "travel_booking": ("apps.travel.booking", "/travel/bookings/", "travel booking"),
    "experience_booking": ("apps.experiences.booking", "/bookings/r/", "booking"),
    "event_booking": ("apps.eventhub.lifecycle", "/events/bookings/", "event booking"),
}
PAYABLE = ("pending_payment", "payment_pending")  # the waiting-for-payment status name differs per service


def _booking_field(b) -> str:
    return {"HotelBooking": "hotel_booking", "TravelBooking": "travel_booking", "ExperienceBooking": "experience_booking",
            "EventBooking": "event_booking"}[type(b).__name__]


@transaction.atomic
def start_for_booking(b, method: str) -> dict:
    """Pay a held booking by UPI / card / net banking. The booking is confirmed only by the provider's confirmation."""
    p = provider()
    if p is None:
        raise DomainError("Online payment isn’t available right now. Choose another way to pay.", code="online_payment_unavailable", status_code=503)
    if method not in p.methods:
        raise DomainError("This payment method isn’t available.", code="payment_method_unavailable")
    field = _booking_field(b)
    b = type(b).objects.select_for_update().get(pk=b.pk)
    if b.status not in PAYABLE or b.payment_status != "pending":
        raise ConflictError("There’s nothing to pay on this booking.", code="not_payable")
    hold = getattr(b, "hold_expires_at", None)  # events have a pay-by date instead of a short hold
    if hold and hold <= timezone.now():
        raise ConflictError("The hold on this booking expired. Please book again.", code="hold_expired")
    # Only the newest attempt counts; an earlier unfinished one is cancelled.
    Payment.objects.filter(**{field: b}, status=Payment.Status.PENDING).update(status=Payment.Status.CANCELLED)
    until = timezone.now() + timedelta(minutes=settings.CLICK_ONLINE_PAYMENT_TTL_MINUTES)
    if hasattr(b, "hold_expires_at") and (not hold or hold < until):  # keep the hold while the customer pays
        b.hold_expires_at = until
        b.save(update_fields=["hold_expires_at", "updated_at"])
    reference = p.create_intent(None, amount=b.total)
    Payment.objects.create(**{field: b}, method=method, amount=b.total, currency=b.currency, provider=p.name, provider_reference=reference)
    return intent(reference)


def _booking_of(r: Payment):
    for field in BOOKINGS:
        if getattr(r, f"{field}_id"):
            return field, getattr(r, field)
    return None, None


def _settle_booking(r: Payment, succeeded: bool, reason: str = "") -> None:
    from importlib import import_module

    from apps.notifications.models import NotificationCategory
    from apps.notifications.services import notify

    field, b = _booking_of(r)
    module, path, label = BOOKINGS[field]
    if succeeded:
        try:
            with transaction.atomic():
                import_module(module).pay(b, online=r)
        except DomainError:  # the hold ended (or it was cancelled) before the money arrived: give it back
            from apps.wallet import services as wallet

            wallet.refund(b.customer, r.amount, r, f"{label.capitalize()} {b.number} couldn’t be confirmed")
            r.status = Payment.Status.REFUNDED
            r.save(update_fields=["status", "updated_at"])
            notify(b.customer, NotificationCategory.PAYMENTS, f"Refunded ₹{r.amount:,.2f}",
                   f"Your payment for {label} {b.number} arrived after the hold ended, so it was refunded to your Click. Wallet.", f"/account/payments/{r.id}")
        return
    notify(b.customer, NotificationCategory.PAYMENTS, "Payment didn’t go through",
           f"{LABEL.get(r.method, r.method)} payment for {label} {b.number} failed{': ' + reason[:100] if reason else ''}. "
           "It’s still held for a few minutes: try again to confirm it.", f"{path}{b.id}")


@transaction.atomic
def apply_result(reference: str, outcome: str, amount: Decimal, reason: str = "") -> dict:
    """Called only after the provider's signature is verified. Idempotent: replays and late events change nothing."""
    from apps.notifications.models import NotificationCategory
    from apps.notifications.services import notify
    from apps.orders.models import OrderStatus
    from apps.orders.services import transition_order

    rows = list(Payment.objects.select_for_update(of=("self",)).filter(provider_reference=reference, wallet_topup__isnull=True).select_related("order__store", "order__customer", "gift_card__buyer",
                                                                                                                                  "hotel_booking__customer", "travel_booking__customer", "experience_booking__customer", "event_booking__customer"))
    if not rows:
        raise DomainError("Unknown payment reference.", code="unknown_reference", status_code=404)
    if outcome == "succeeded" and all(r.status == Payment.Status.CANCELLED and _booking_of(r)[0] for r in rows):
        # A booking attempt replaced or timed out, but the bank took the money after all: refund it, never keep it.
        from apps.notifications.services import notify as _notify
        from apps.wallet import services as wallet

        for r in rows:
            _, b = _booking_of(r)
            wallet.refund(b.customer, r.amount, r, f"Unused payment for {b.number}")
            r.status = Payment.Status.REFUNDED
            r.save(update_fields=["status", "updated_at"])
            _notify(b.customer, NotificationCategory.PAYMENTS, f"Refunded ₹{r.amount:,.2f}",
                    f"A payment attempt for {b.number} went through after it was replaced, so it was refunded to your Click. Wallet.",
                    f"/account/payments/{r.id}")
        return intent(reference)
    if any(r.status != Payment.Status.PENDING for r in rows):
        return intent(reference)  # already settled (or expired): duplicate / late callback
    if outcome == "pending":
        return intent(reference)
    if outcome == "succeeded":
        if sum((r.amount for r in rows), Decimal("0")) != Decimal(str(amount)).quantize(Decimal("0.01")):
            raise ConflictError("The confirmed amount doesn’t match the checkout.", code="amount_mismatch")
        for r in rows:
            r.status = Payment.Status.CAPTURED
            r.save(update_fields=["status", "updated_at"])
            if r.gift_card_id:
                from apps.giftcards.services import paid

                paid(r.gift_card)
            if _booking_of(r)[0]:
                _settle_booking(r, True)
            if r.order and r.order.status == OrderStatus.AWAITING_PAYMENT:
                transition_order(r.order, OrderStatus.PLACED, note=f"Paid by {LABEL.get(r.method, r.method)} · {reference}")
                from apps.discover.engine import attribute_order

                attribute_order(r.order)
                notify(r.order.customer, NotificationCategory.ORDERS, f"Order placed with {r.order.store.name}",
                       f"{r.order.number} · payment received. We'll update you as it progresses.", f"/orders/{r.order.id}")
        return intent(reference)
    for r in rows:
        r.status = Payment.Status.FAILED
        r.save(update_fields=["status", "updated_at"])
        if r.gift_card_id:
            from apps.giftcards.services import failed

            failed(r.gift_card)
        if _booking_of(r)[0]:
            _settle_booking(r, False, reason)
        if r.order and r.order.status == OrderStatus.AWAITING_PAYMENT:
            transition_order(r.order, OrderStatus.CANCELLED, note=f"Payment didn’t go through{': ' + reason[:120] if reason else ''}")
    first = rows[0].order
    if rows[0].gift_card_id:
        notify(rows[0].gift_card.buyer, NotificationCategory.PAYMENTS, "Gift card payment didn’t go through",
               "The gift card wasn’t bought. If money left your account, your bank or payment app returns it.", f"/gift-cards/mine/{rows[0].gift_card_id}")
    if first:
        notify(first.customer, NotificationCategory.PAYMENTS, "Payment didn’t go through",
               f"{LABEL.get(rows[0].method, rows[0].method)} payment for {first.number}{' and more' if len(rows) > 1 else ''} failed, so the order wasn’t placed. "
               "If money left your account, your bank or payment app returns it.", f"/account/payments/{rows[0].id}")
    return intent(reference)


def expire_unpaid() -> int:
    """Cancel checkouts whose online payment was never confirmed (run on a schedule)."""
    from apps.orders.models import OrderStatus
    from apps.orders.services import transition_order

    cutoff = timezone.now() - timedelta(minutes=settings.CLICK_ONLINE_PAYMENT_TTL_MINUTES)
    n = 0
    for p in Payment.objects.filter(status=Payment.Status.PENDING, method__in=ONLINE, order__status=OrderStatus.AWAITING_PAYMENT,
                                    created_at__lte=cutoff).select_related("order"):
        with transaction.atomic():
            transition_order(p.order, OrderStatus.CANCELLED, note="Payment wasn’t completed in time")
            n += 1
    # Booking payments never confirmed: the attempt is closed (the booking's own hold expiry releases the booking).
    from django.db.models import Q

    n += Payment.objects.filter(Q(hotel_booking__isnull=False) | Q(travel_booking__isnull=False) | Q(experience_booking__isnull=False) | Q(event_booking__isnull=False),
                                status=Payment.Status.PENDING, method__in=ONLINE, created_at__lte=cutoff).update(status=Payment.Status.CANCELLED)
    return n


def refund_online(payment: Payment, customer, label: str) -> None:
    """Refund a captured online payment to the original method through its provider. Without that provider connected
    the refund can't be sent, so the cancellation is stopped and the customer is pointed to support."""
    from apps.notifications.models import NotificationCategory
    from apps.notifications.services import notify

    p = provider()
    if p is None or p.name != payment.provider:
        raise ConflictError("This order was paid online and its refund can’t be sent right now. Please contact support.", code="refund_unavailable")
    p.refund(payment)
    notify(customer, NotificationCategory.PAYMENTS, f"Refund of ₹{payment.amount:,.2f} started",
           f"For {label}, back to your {LABEL.get(payment.method, payment.method)}. Banks usually show it within 5–7 working days.",
           f"/account/payments/{payment.id}")

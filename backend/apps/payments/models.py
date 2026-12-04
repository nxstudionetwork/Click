"""
Payments are separate records (not columns on Order) so an order can have
multiple attempts, refunds and providers. Cash on delivery, pay at venue and
Click Wallet are enabled; online gateways plug in later.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel


class PaymentMethod(models.TextChoices):
    CASH_ON_DELIVERY = "cash_on_delivery", "Cash on delivery"
    PAY_AT_VENUE = "pay_at_venue", "Pay at venue"
    WALLET = "wallet", "Click Wallet"
    CASH = "cash", "Cash to driver / delivery partner"
    # Collected by the online payment provider (wallet top-ups today; checkout once a gateway is connected).
    UPI = "upi", "UPI"
    CARD = "card", "Card"
    NETBANKING = "netbanking", "Net banking"
    GIFT_CARD = "gift_card", "Click. Gift Card"


PAYMENT_TARGETS = ("order", "booking", "ride", "parcel", "service_booking", "event_booking", "hotel_booking", "travel_booking", "experience_booking", "wallet_topup", "gift_card", "seat_hold")


def _exactly_one(fields) -> Q:
    """Exactly one of `fields` is set (new payable entities add a column and a name here, and bump the constraint)."""
    out = Q()
    for f in fields:
        q = Q(**{f"{f}__isnull": False})
        for o in fields:
            if o != f:
                q &= Q(**{f"{o}__isnull": True})
        out |= q
    return out


def _target_rule() -> Q:
    """Exactly one target — or none for a Showtime payment whose seat hold expired and was cleaned up (it keeps the show
    and customer in `checkout`, so a late confirmation can still be refunded)."""
    nothing = Q()
    for f in PAYMENT_TARGETS:
        nothing &= Q(**{f"{f}__isnull": True})
    return _exactly_one(PAYMENT_TARGETS) | (nothing & Q(checkout__has_key="show"))


class Payment(BaseModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        AUTHORIZED = "authorized", "Authorized"
        CAPTURED = "captured", "Captured"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        REFUNDED = "refunded", "Refunded"

    order = models.ForeignKey("orders.Order", on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    booking = models.ForeignKey("bookings.Booking", on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    ride = models.ForeignKey("rides.Ride", on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    parcel = models.ForeignKey("parcels.ParcelOrder", on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    service_booking = models.ForeignKey("professionals.ServiceBooking", on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    event_booking = models.ForeignKey("eventhub.EventBooking", on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    hotel_booking = models.ForeignKey("hotels.HotelBooking", on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    travel_booking = models.ForeignKey("travel.TravelBooking", on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    experience_booking = models.ForeignKey("experiences.ExperienceBooking", on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    wallet_topup = models.ForeignKey("wallet.WalletTopUp", on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    gift_card = models.ForeignKey("giftcards.GiftCard", on_delete=models.PROTECT, null=True, blank=True, related_name="payments",
                                  help_text="Buying a gift card (not paying with one).")
    # Showtime paid online: the payment is for the seat hold; when the provider confirms it the hold becomes a booking
    # (this is cleared and `booking` set in the same step), so seats are never sold before the money is confirmed.
    seat_hold = models.ForeignKey("bookings.SeatHold", on_delete=models.SET_NULL, null=True, blank=True, related_name="payments")
    checkout = models.JSONField(default=dict, blank=True, help_text="What to create once an online payment is confirmed (e.g. snacks, offer).")
    method = models.CharField(max_length=30, choices=PaymentMethod.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default=settings.CLICK_DEFAULT_CURRENCY)
    provider = models.CharField(max_length=40, default="internal")
    provider_reference = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["provider", "provider_reference"], name="payments_provider_ref_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gte=0), name="payments_amount_non_negative"),
            # Exactly one target (PAYMENT_TARGETS): an order, a show booking, a ride, a parcel, a service / event / hotel / travel booking
            # an attraction / temple / experience booking, or a Showtime seat hold being paid online.
            models.CheckConstraint(condition=_target_rule(), name="payments_exactly_one_target_v10"),
        ]


class PaymentPreference(BaseModel):
    """The customer's default payment method — only methods Click. can actually take (see apps.payments.records.METHODS)."""

    customer = models.OneToOneField("customers.CustomerProfile", on_delete=models.CASCADE, related_name="payment_preference")
    default_method = models.CharField(max_length=30, choices=PaymentMethod.choices, default=PaymentMethod.WALLET)

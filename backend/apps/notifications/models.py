from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.customers.models import CustomerProfile


class NotificationCategory(models.TextChoices):
    ORDERS = "orders", "Orders"
    RIDES = "rides", "Rides"
    DELIVERIES = "deliveries", "Deliveries"
    PAYMENTS = "payments", "Payments"
    WALLET = "wallet", "Wallet"
    BOOKINGS = "bookings", "Bookings"
    OFFERS = "offers", "Offers"
    REWARDS = "rewards", "Rewards"
    SUPPORT = "support", "Support"
    SYSTEM = "system", "System"


# Categories a customer may turn off. Payments, Wallet, Support and System (account / security) always arrive.
MUTABLE = ("orders", "rides", "deliveries", "bookings", "offers", "rewards")


class Notification(BaseModel):
    """In-app notification. Push/SMS/email channels fan out from the same record later."""

    customer = models.ForeignKey(CustomerProfile, on_delete=models.CASCADE, related_name="notifications")
    category = models.CharField(max_length=20, choices=NotificationCategory.choices)
    title = models.CharField(max_length=120)
    body = models.CharField(max_length=300, blank=True)
    link_path = models.CharField(max_length=200, blank=True, help_text="In-app route, e.g. /orders/<id>.")
    priority = models.CharField(max_length=10, choices=[("normal", "Normal"), ("important", "Important"), ("critical", "Critical")], default="normal")
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["customer", "-created_at"], name="notif_customer_recent_idx"),
            models.Index(fields=["customer"], condition=Q(read_at__isnull=True), name="notif_customer_unread_idx"),
        ]


class NotificationPreference(BaseModel):
    """Which notification categories the customer turned off (in-app). Security and money notices can't be turned off."""

    customer = models.OneToOneField(CustomerProfile, on_delete=models.CASCADE, related_name="notification_preference")
    muted = models.JSONField(default=list, blank=True)
    # WhatsApp is opt-in (WhatsApp's own rule for business messages); the time of consent is kept.
    whatsapp_updates = models.BooleanField(default=False, help_text="Order, ride, booking and payment updates on WhatsApp.")
    whatsapp_offers = models.BooleanField(default=False, help_text="Offers and at most one recommendation a week on WhatsApp.")
    whatsapp_consent_at = models.DateTimeField(null=True, blank=True)


class WhatsAppMessage(BaseModel):
    """A queued WhatsApp template message (update or offer). Delivered by `click_jobs --messages`."""

    customer = models.ForeignKey(CustomerProfile, on_delete=models.CASCADE, related_name="whatsapp_messages")
    phone = models.CharField(max_length=20)
    kind = models.CharField(max_length=10, choices=[("update", "Update"), ("offer", "Offer")])
    params = models.JSONField(default=list)
    link_path = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=10, choices=[("queued", "Queued"), ("sent", "Sent"), ("failed", "Failed")], default="queued")
    attempts = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=200, blank=True)
    provider_message_id = models.CharField(max_length=100, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["status", "created_at"], name="wa_status_created_idx"),
                   models.Index(fields=["customer", "kind", "-created_at"], name="wa_customer_kind_idx")]

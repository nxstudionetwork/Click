"""Enquiries sent from the public Click website (contact form). Partner/business enquiries and feedback are also handed to
Business OS (see os_bridge.py); every enquiry stays readable in the admin."""

import secrets

from django.db import models

from apps.core.models import BaseModel


def _reference() -> str:
    # Short, unambiguous reference the visitor can quote (no 0/O, 1/I).
    return "WEB-" + "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(7))


class Enquiry(BaseModel):
    class Topic(models.TextChoices):
        GENERAL = "general", "General"
        CUSTOMER = "customer", "Customer"
        PARTNER = "partner", "Partner"
        BUSINESS = "business", "Business"
        FEEDBACK = "feedback", "Feedback"
        PARTNERSHIP = "partnership", "Partnership"
        BECOME_PARTNER = "become_partner", "Want to be a Partner"
        CAREERS = "careers", "Careers"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        NEW = "new", "New"
        IN_PROGRESS = "in_progress", "In progress"
        ANSWERED = "answered", "Answered"
        CLOSED = "closed", "Closed"

    reference = models.CharField(max_length=12, unique=True, default=_reference, editable=False)
    topic = models.CharField(max_length=20, choices=Topic.choices, default=Topic.GENERAL)
    name = models.CharField(max_length=120)
    email = models.EmailField(max_length=254)
    phone = models.CharField(max_length=20, blank=True)
    organization = models.CharField(max_length=150, blank=True)
    city = models.CharField(max_length=80, blank=True)
    message = models.TextField(max_length=3000)
    page = models.CharField(max_length=200, blank=True, help_text="Website page the form was sent from.")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW, db_index=True)
    internal_note = models.TextField(blank=True)
    os_record = models.CharField(max_length=60, blank=True, help_text="Business OS record created from this enquiry (Sales lead number or CRM feedback).")

    class Meta(BaseModel.Meta):
        verbose_name_plural = "enquiries"

    def __str__(self) -> str:
        return f"{self.reference} · {self.get_topic_display()} · {self.name}"

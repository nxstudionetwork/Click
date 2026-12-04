"""
Partner support requests: a business raises an issue with Click. Partner support and follows the conversation.

They are ordinary SupportTicket rows (partner set, customer empty), so Click's agents work them in the same desk as
customer requests (Business OS / admin). A business only ever sees its own requests.
"""

from __future__ import annotations

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core.api.exceptions import ConflictError, DomainError
from apps.support.models import SupportMessage, SupportTicket

from .models import Partner

C = SupportTicket.Category
CATEGORIES = [
    (C.ORDER, "An order, booking, ride or job"),
    (C.PAYOUT, "Payouts & commission"),
    (C.LISTING, "My listing, menu or products"),
    (C.VERIFICATION, "Verification & documents"),
    (C.ACCOUNT, "Account & sign-in"),
    (C.APP, "Something in the app isn’t working"),
    (C.OTHER, "Something else"),
]
_ALLOWED = {c.value for c, _ in CATEGORIES}
OPEN = (SupportTicket.Status.OPEN, SupportTicket.Status.IN_PROGRESS, SupportTicket.Status.AWAITING_CUSTOMER, SupportTicket.Status.REOPENED)
MAX_OPEN = 10


def _status_label(t: SupportTicket) -> str:
    return "Waiting for your reply" if t.status == SupportTicket.Status.AWAITING_CUSTOMER else t.get_status_display()


def ticket_out(t: SupportTicket, *, messages: bool = False) -> dict:
    out = {"id": str(t.pk), "reference": t.reference, "category": t.category, "category_label": dict(CATEGORIES).get(t.category, t.get_category_display()),
           "subject": t.subject, "status": t.status, "status_label": _status_label(t), "is_open": t.status in OPEN,
           "created_at": t.created_at.isoformat(), "updated_at": t.updated_at.isoformat()}
    if messages:
        out["messages"] = [{"id": str(m.pk), "from": "support" if m.sender == SupportMessage.Sender.SUPPORT else "you",
                            "body": m.body, "at": m.created_at.isoformat()} for m in t.messages.all()]
    return out


def requests_view(partner: Partner) -> dict:
    rows = SupportTicket.objects.filter(partner=partner).order_by("-updated_at")[:100]
    return {"requests": [ticket_out(t) for t in rows], "categories": [{"value": c.value, "label": label} for c, label in CATEGORIES]}


def _get(partner: Partner, pk) -> SupportTicket:
    t = SupportTicket.objects.filter(partner=partner, pk=pk).prefetch_related("messages").first()
    if t is None:
        raise DomainError("This request wasn’t found.", code="request_not_found", status_code=404)
    return t


def detail(partner: Partner, pk) -> dict:
    return ticket_out(_get(partner, pk), messages=True)


@transaction.atomic
def create(partner: Partner, user, *, category: str, subject: str, message: str) -> dict:
    subject, message = (subject or "").strip(), (message or "").strip()
    errors = {}
    if category not in _ALLOWED:
        errors["category"] = "Choose what it’s about."
    if len(subject) < 4:
        errors["subject"] = "Add a short title (at least 4 characters)."
    if len(message) < 10:
        errors["message"] = "Tell us what happened (at least 10 characters)."
    if errors:
        raise DomainError("Check the highlighted fields.", code="invalid_request", details={"fields": errors})
    Partner.objects.select_for_update().filter(pk=partner.pk).first()  # one at a time per business: no double submits
    if SupportTicket.objects.filter(partner=partner, status__in=OPEN).count() >= MAX_OPEN:
        raise ConflictError("You have 10 open requests. Reply to or close one before opening another.", code="too_many_open")
    recent = SupportTicket.objects.filter(partner=partner, subject__iexact=subject[:150],
                                          created_at__gte=timezone.now() - timedelta(minutes=10)).first()
    if recent:
        return ticket_out(recent)  # a double tap returns the request that was just made
    priority = SupportTicket.Priority.IMPORTANT if category in (C.PAYOUT, C.ACCOUNT) else SupportTicket.Priority.NORMAL
    t = SupportTicket.objects.create(partner=partner, raised_by=user, category=category, subject=subject[:150], message=message[:4000],
                                     priority=priority, contact_preference="message")
    SupportMessage.objects.create(ticket=t, sender=SupportMessage.Sender.PARTNER, body=t.message)
    return ticket_out(t)


@transaction.atomic
def reply(partner: Partner, pk, *, body: str) -> dict:
    t = _get(partner, pk)
    body = (body or "").strip()
    if len(body) < 2:
        raise DomainError("Write a message first.", code="empty_message", details={"fields": {"body": "Write a message first."}})
    if t.status == SupportTicket.Status.CLOSED:
        raise ConflictError("This request is closed. Open a new one if you still need help.", code="request_closed")
    SupportMessage.objects.create(ticket=t, sender=SupportMessage.Sender.PARTNER, body=body[:4000])
    if t.status in (SupportTicket.Status.RESOLVED, SupportTicket.Status.AWAITING_CUSTOMER):
        t.status = SupportTicket.Status.REOPENED if t.status == SupportTicket.Status.RESOLVED else SupportTicket.Status.IN_PROGRESS
    t.save(update_fields=["status", "updated_at"])
    return ticket_out(_get(partner, pk), messages=True)


@transaction.atomic
def close(partner: Partner, pk) -> dict:
    t = _get(partner, pk)
    if t.status != SupportTicket.Status.CLOSED:
        t.status, t.resolved_at = SupportTicket.Status.CLOSED, t.resolved_at or timezone.now()
        t.save(update_fields=["status", "resolved_at", "updated_at"])
    return ticket_out(_get(partner, pk), messages=True)

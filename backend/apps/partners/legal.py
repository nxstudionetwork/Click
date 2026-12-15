"""
Partner legal: Partner Terms / Privacy Notice acceptance, the partner's own data copy, and account closure requests.

- India's DPDP Act 2023: consent must be informed and recorded (s.6), the person can get a summary of their data (s.11),
  ask for correction and erasure (s.12) and reach a grievance contact (s.13). The IT Rules 2021 and Consumer
  Protection (E-Commerce) Rules 2020 need a published grievance officer (settings.CLICK_GRIEVANCE_*).
- Acceptance is stored per document *version* with time, IP and browser (PartnerConsent). When the text changes, bump
  the version: every partner is asked again before their next change of state, and Home shows the prompt.
- Closure is a request Click acts on (Business OS → Partner accounts → Close): payouts, invoices and tax records must
  be kept by law, so personal data is removed only once nothing is owed either way.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.core.api.exceptions import DomainError

from .models import Partner, PartnerConsent, PartnerMembership

TERMS_VERSION = "2026-12-14"
PRIVACY_VERSION = "2026-12-14"
DOCS = {PartnerConsent.Document.PARTNER_TERMS: TERMS_VERSION, PartnerConsent.Document.PARTNER_PRIVACY: PRIVACY_VERSION}


def _ip(request) -> str | None:
    if request is None:
        return None
    return (request.META.get("REMOTE_ADDR") or "").strip() or None  # behind a proxy, configure it to set REMOTE_ADDR


def accept(partner: Partner, user, request=None) -> None:
    """Record acceptance of the current Terms and Privacy Notice. Idempotent per version."""
    now = timezone.now()
    for doc, version in DOCS.items():
        PartnerConsent.objects.get_or_create(partner=partner, document=doc, version=version, defaults={
            "user": user, "accepted_at": now, "ip_address": _ip(request),
            "user_agent": (request.META.get("HTTP_USER_AGENT", "") if request else "")[:200]})


def state(partner: Partner | None) -> dict:
    current = {}
    if partner is not None:
        for c in partner.consents.filter(version__in=set(DOCS.values())):
            if DOCS.get(c.document) == c.version:
                current[c.document] = c
    t = current.get(PartnerConsent.Document.PARTNER_TERMS)
    return {"terms_version": TERMS_VERSION, "privacy_version": PRIVACY_VERSION,
            "accepted": len(current) == len(DOCS), "accepted_at": t.accepted_at.isoformat() if t else None}


def require_owner(partner: Partner, user) -> None:
    if not PartnerMembership.objects.filter(partner=partner, user=user, role=PartnerMembership.Role.OWNER, is_active=True).exists():
        raise DomainError("Only the business owner can do this.", code="owner_only", status_code=403)


def my_data(partner: Partner, user) -> dict:
    """Everything Click holds about this partner business, in one readable copy (owner only). Bank details stay masked
    and document numbers stay partly hidden, exactly as the app shows them."""
    from .account import _payout_dict, settings_view
    from .documents import documents_state
    from .models import PartnerPayoutAccount
    from .support import ticket_out

    require_owner(partner, user)
    prof = getattr(partner, "profile", None)
    return {
        "generated_at": timezone.now().isoformat(),
        "business": {"partner_code": partner.partner_code, "name": partner.business_name, "type": partner.partner_type.name,
                     "category": partner.category.name, "status": partner.get_status_display(), "joined": partner.created_at.isoformat(),
                     "contact_name": prof.contact_name if prof else "", "email": prof.email if prof else "", "phone": prof.business_phone if prof else "",
                     "description": prof.description if prof else "", "website": prof.website if prof else "", "details": prof.details if prof else {}},
        "addresses": [{"line1": a.line1, "line2": a.line2, "landmark": a.landmark, "city": a.city, "state": a.state, "postal_code": a.postal_code,
                       "service_area": a.service_area, "primary": a.is_primary} for a in partner.addresses.all()],
        "documents": [{k: d[k] for k in ("label", "state_label", "number", "expires_on")} for d in documents_state(partner)],
        "team": [{"name": m.user.full_name, "phone": m.user.phone, "role": m.get_role_display(), "active": m.is_active, "since": m.created_at.isoformat()}
                 for m in partner.memberships.select_related("user")],
        "payout_account": _payout_dict(PartnerPayoutAccount.objects.filter(partner=partner).first()),
        "settings": settings_view(partner),
        "status_history": [{"to": e.get_to_status_display() if hasattr(e, "get_to_status_display") else e.to_status, "note": e.note,
                            "at": e.created_at.isoformat()} for e in partner.status_events.all()],
        "consents": [{"document": c.get_document_display(), "version": c.version, "accepted_at": c.accepted_at.isoformat()} for c in partner.consents.all()],
        "support_requests": [ticket_out(t, messages=True) for t in partner.support_tickets.all()],
        "notifications": [{"title": n.title, "body": n.body, "at": n.created_at.isoformat()} for n in partner.notifications.all()[:200]],
        "kept_by_law": "Orders, bookings, payouts, invoices and tax records are kept for the period Indian law requires, even after closure.",
    }


def request_closure(partner: Partner, user, reason: str) -> dict:
    from apps.support.models import SupportTicket

    from .support import OPEN, create, ticket_out

    require_owner(partner, user)
    reason = (reason or "").strip()
    if len(reason) < 10:
        raise DomainError("Tell us briefly why you want to close the account.", code="invalid_request",
                          details={"fields": {"reason": ["At least 10 characters."]}})
    existing = SupportTicket.objects.filter(partner=partner, category=SupportTicket.Category.ACCOUNT, subject__startswith="Close my partner account",
                                            status__in=OPEN).first()
    if existing:
        return ticket_out(existing)
    with transaction.atomic():
        return create(partner, user, category="account", subject="Close my partner account and delete my data",
                      message=f"The owner asked Click to close {partner.business_name} ({partner.partner_code}) and remove personal data "
                              f"once payouts and legal records allow.\n\nReason: {reason[:1500]}")

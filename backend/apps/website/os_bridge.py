"""Hand website enquiries to the Business OS team that owns them.

* Partner and business enquiries become Sales leads (Sales → Leads, source "website" or "social"), so the partnerships
  team works them in the same pipeline as every other lead.
* Feedback becomes CRM feedback (Customer / CRM → Feedback).
* Everything else stays a website enquiry (Django admin → Website → Enquiries).

A visitor arriving from a social post or campaign link (utm_source / utm_medium / utm_campaign, captured by the website
and sent in `page`) is attributed: the lead's source becomes "social" and its campaign the utm_campaign, so Marketing
can see which posts bring partners.

Forwarding never blocks the visitor: if the OS isn't set up or anything fails, the enquiry is kept and the error logged.
"""

import logging
from urllib.parse import parse_qs, urlsplit

from django.db import transaction

from .models import Enquiry

log = logging.getLogger(__name__)

LEAD_TOPICS = {
    Enquiry.Topic.BECOME_PARTNER: ("partner", "Wants to become a Click. partner"),
    Enquiry.Topic.PARTNER: ("partner", "Partner enquiry"),
    Enquiry.Topic.PARTNERSHIP: ("b2b", "Partnership proposal"),
    Enquiry.Topic.BUSINESS: ("b2b", "Business enquiry"),
}
SOCIAL = {"instagram", "facebook", "fb", "x", "twitter", "linkedin", "youtube", "whatsapp", "social", "paid_social", "threads", "telegram"}


def attribution(page: str) -> dict:
    """utm_* values from the page the form was sent from (the website appends the visitor's first-touch utm tags)."""
    q = parse_qs(urlsplit(page or "").query)
    get = lambda k: (q.get(k) or [""])[0].strip().lower()[:80]  # noqa: E731
    src, medium, campaign = get("utm_source"), get("utm_medium"), get("utm_campaign")
    return {"source": src, "medium": medium, "campaign": campaign, "social": src in SOCIAL or medium in SOCIAL}


def _organization():
    from apps.organization.models import Organization

    return Organization.objects.filter(code="click", is_active=True).first() or Organization.objects.filter(is_active=True).order_by("created_at").first()


def _lead(org, e: Enquiry, utm: dict) -> str:
    from apps.sales import core as sales
    from apps.sales.models import Lead

    lead_type, why = LEAD_TOPICS[e.topic]
    lead = Lead(organization=org, number=sales.num(org, "lead"), name=e.name[:150], company=e.organization[:200], email=e.email.lower()[:254],
                phone=e.phone[:20], lead_type=lead_type, source="social" if utm["social"] else "website",
                campaign=(utm["campaign"] or e.reference)[:120], interest=f"{why} ({e.reference}): {e.message}"[:300],
                consent_to_contact=True, next_action=f"Reply to website enquiry {e.reference}"[:200])
    lead.score, lead.score_reasons = sales.score_lead(lead)
    lead.save()
    sales.emit("LeadCreated", lead=str(lead.pk))
    return lead.number


def _feedback(org, e: Enquiry, utm: dict) -> str:
    from apps.crm.models import Feedback

    f = Feedback.objects.create(organization=org, source="social" if utm["social"] else "other", topics=["website"],
                                comment=f"{e.message}\n\n— {e.name} <{e.email}>{f', {e.phone}' if e.phone else ''} via the website ({e.reference})")
    return f"feedback:{f.pk}"


def forward(e: Enquiry) -> str:
    """Create the matching OS record for an enquiry. Returns what was created ('' when nothing was)."""
    if e.topic not in LEAD_TOPICS and e.topic != Enquiry.Topic.FEEDBACK:
        return ""
    try:
        org = _organization()
        if not org:
            return ""
        utm = attribution(e.page)
        with transaction.atomic():
            ref = _lead(org, e, utm) if e.topic in LEAD_TOPICS else _feedback(org, e, utm)
            Enquiry.objects.filter(pk=e.pk).update(os_record=ref)
        e.os_record = ref
        return ref
    except Exception:  # the visitor's message is already safe; the OS hand-off can be redone from the admin
        log.exception("Could not forward website enquiry %s to Business OS", e.reference)
        return ""

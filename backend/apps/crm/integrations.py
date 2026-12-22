"""Customer / CRM in global search, Business AI and alerts. Search returns masked contacts and never full phone / email
matches for people without contact access."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core
from .models import CustomerHealth, DuplicateCandidate, Feedback, PrivacyRequest, RetentionCase


def _s_customers(ctx, q, n):
    cond = Q(customer_code__iexact=q) | Q(user__full_name__icontains=q)
    if ctx.has("crm.contact_info.view"):
        cond |= Q(user__email__iexact=q) | Q(user__phone__endswith=q[-10:])
    return [{"id": str(c.pk), "title": f"{c.user.full_name or 'Customer'} ({c.customer_code})", "subtitle": f"Customer · {core.contact(ctx, c.user)['email'] or ''}",
             "path": f"/crm/customers?open={c.customer_code}"} for c in core.customers().filter(cond)[:n]]


search_mod.PROVIDERS["crm_customer"] = search_mod.Provider("crm_customer", "Customers", "crm.customer.view", _s_customers)


def _ai_at_risk(ctx, q):
    rows = list(CustomerHealth.objects.filter(organization=ctx.organization, lifecycle="at_risk").select_related("customer__user").order_by("-lifetime_value")[:8])
    if not rows:
        return {"answer": "No customers are currently at risk (or health has not been computed yet).", "link": "/crm/retention"}
    return {"answer": "Highest-value customers at risk: " + "; ".join(
        f"{h.customer.customer_code} (₹{h.lifetime_value}; {', '.join(f['reason'] for f in h.factors if f['points'] < 0)[:80] or 'declining'})" for h in rows)
        + ". Suggested: open a save case; offers must come from an approved promotion.", "link": "/crm/retention?tab=suggestions"}


def _ai_voc(ctx, q):
    neg = Feedback.objects.filter(organization=ctx.organization, sentiment="negative", created_at__gte=timezone.now() - timedelta(days=30))
    topics = {}
    for f in neg:
        for t in f.topics or ["untagged"]:
            topics[t] = topics.get(t, 0) + 1
    if not topics:
        return {"answer": "No negative feedback recorded in the last 30 days.", "link": "/crm/feedback"}
    return {"answer": "Negative feedback (30 days) by topic: " + ", ".join(f"{k} {v}" for k, v in sorted(topics.items(), key=lambda x: -x[1])[:6]) + ".",
            "link": "/crm/feedback?sentiment=negative"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("crm_at_risk", "Customers at risk", "crm.retention.view", ("customers at risk", "churn", "at-risk customers", "win back"), _ai_at_risk),
    ai_mod.Tool("crm_voc", "Voice of the customer", "crm.feedback.view", ("complaints", "negative feedback", "voice of customer", "what customers say"), _ai_voc),
]


@alerts_mod.detector("crm.privacy_due", category="compliance", source="Customer / CRM", permission="crm.consent.view")
def _privacy(org):
    due = PrivacyRequest.objects.filter(organization=org, status__in=["received", "verifying", "in_progress"], due_on__lte=timezone.localdate() + timedelta(days=5))
    n = due.count()
    if not n:
        return []
    late = due.filter(due_on__lt=timezone.localdate()).count()
    return [alerts_mod.Found("privacy", "high" if late else "medium", f"{n} privacy requests due within 5 days", detail=f"{late} overdue", link="/crm/privacy",
                             action="Complete or respond before the legal deadline.", metric=Decimal(n))]


@alerts_mod.detector("crm.retention", category="support", source="Customer / CRM", permission="crm.retention.view")
def _retention(org):
    open_ids = RetentionCase.objects.filter(organization=org, status__in=["open", "contacted"]).values("customer_id")
    n = CustomerHealth.objects.filter(organization=org, lifecycle="at_risk").exclude(customer_id__in=open_ids).count()
    d = DuplicateCandidate.objects.filter(organization=org, status="open").count()
    out = []
    if n:
        out.append(alerts_mod.Found("at_risk", "medium", f"{n} at-risk customers without a save case", link="/crm/retention?tab=suggestions", metric=Decimal(n)))
    if d:
        out.append(alerts_mod.Found("duplicates", "low", f"{d} possible duplicate customers to review", link="/crm/quality", metric=Decimal(d)))
    return out

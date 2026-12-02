"""Customer / CRM services: masking, explainable health and lifecycle, Customer 360 assembly (read from the modules that
own each record), segments, duplicates → approved merge links, consent history, privacy requests, retention, feedback
routed to Customer Support, and data quality."""

from __future__ import annotations

import re
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Avg, Count, Exists, OuterRef, Q, Subquery, Sum
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.workflows import engine
from apps.workflows.hooks import on_decision

from .models import (ConsentRecord, CrmPolicy, CustomerHealth, CustomerLink, DuplicateCandidate, Feedback, Interaction, PrivacyRequest, RetentionCase,
                     Segment, SegmentMember)

ZERO = Decimal("0")


def get(qs, pk):
    obj = qs.filter(pk=pk).first()
    if obj is None:
        raise DomainError("Not found.", code="not_found", status_code=404)
    return obj


def policy(org) -> CrmPolicy:
    p, _ = CrmPolicy.objects.get_or_create(organization=org)
    return p


def customers():
    from apps.customers.models import CustomerProfile

    return CustomerProfile.objects.select_related("user")


def find_customer(ref):
    """By id or customer code (CL-CU-…)."""
    qs = customers()
    c = qs.filter(customer_code__iexact=str(ref).strip()).first()
    if c is None:
        try:
            c = qs.filter(pk=ref).first()
        except Exception:
            c = None
    if c is None:
        raise DomainError("Customer not found.", code="not_found", status_code=404)
    return c


# ---------------------------------------------------------------------------------------------------------------------
# Masking
# ---------------------------------------------------------------------------------------------------------------------
def mask_email(e: str | None) -> str:
    if not e or "@" not in e:
        return e or ""
    local, dom = e.split("@", 1)
    return f"{local[:1]}{'•' * max(len(local) - 1, 2)}@{dom}"


def mask_phone(p: str | None) -> str:
    if not p:
        return ""
    d = re.sub(r"\D", "", p)
    return f"{'•' * max(len(d) - 4, 2)}{d[-4:]}"


def contact(ctx, user) -> dict:
    full = ctx.has("crm.contact_info.view")
    return {"email": (user.email or "") if full else mask_email(user.email), "phone": (user.phone or "") if full else mask_phone(user.phone), "masked": not full}


# ---------------------------------------------------------------------------------------------------------------------
# Health & lifecycle (explainable; blank when there is no data)
# ---------------------------------------------------------------------------------------------------------------------
def _stats(customer):
    from apps.orders.models import Order, ReturnRequest
    from apps.support.models import SupportTicket

    now = timezone.now()
    o = Order.objects.filter(customer=customer)
    done = o.exclude(status__in=["cancelled", "awaiting_payment"])
    a = done.aggregate(n=Count("pk"), v=Sum("total"))
    first = done.order_by("created_at").values_list("created_at", flat=True).first()
    last = done.order_by("-created_at").values_list("created_at", flat=True).first()
    recent = done.filter(created_at__gte=now - timedelta(days=180))
    rv = recent.aggregate(n=Count("pk"), v=Sum("total"))
    other = 0
    for rel in ("rides", "bookings", "hotel_bookings", "travel_bookings"):
        mgr = getattr(customer, rel, None)
        if mgr is not None:
            other += mgr.filter(created_at__gte=now - timedelta(days=180)).count()
    tickets = SupportTicket.objects.filter(customer=customer, created_at__gte=now - timedelta(days=90))
    return {"orders": a["n"] or 0, "ltv": a["v"] or ZERO, "first": first, "last": last, "orders_180": rv["n"] or 0, "spend_180": rv["v"] or ZERO,
            "other_180": other, "cancelled_90": o.filter(status="cancelled", created_at__gte=now - timedelta(days=90)).count(),
            "returns_90": ReturnRequest.objects.filter(customer=customer, created_at__gte=now - timedelta(days=90)).count(),
            "tickets_open": tickets.exclude(status__in=["resolved", "closed"]).count(), "tickets_90": tickets.count(),
            "avg_rating": customer.reviews.aggregate(r=Avg("rating"))["r"]}


SCORE_DEFINITION = {
    "version": "v2", "base": 50, "range": "0-100",
    "inputs": ["recency of last order", "orders in 180 days", "other Click services used", "open support tickets", "cancellations and returns",
               "average rating given"],
    "bands": {"healthy": ">= 75", "stable": "60-74", "attention": "45-59", "at_risk": "30-44", "critical": "< 30", "unknown": "no orders or bookings yet"},
    "note": "Each point carries its reason and source. A score prioritises attention; it is never a decision about the customer.",
}


def band_for(score):
    if score is None:
        return "unknown"
    return "healthy" if score >= 75 else "stable" if score >= 60 else "attention" if score >= 45 else "at_risk" if score >= 30 else "critical"


def customer_types(customer, h, has_subscription=False) -> list[str]:
    """Customer types derived from records (never from the login account)."""
    out = ["individual"]
    if has_subscription:
        out.append("subscriber")
    if customer.reward_transactions.exists():
        out.append("member")
    if h and h.lifecycle == "prospect":
        out.append("prospect")
    if h and h.lifetime_value and h.lifetime_value >= 10000:
        out.append("high_value")
    if h and h.lifecycle == "churned":
        out.append("dormant")
    return out


def onboarding(customer) -> dict:
    u = customer.user
    steps = [("account", "Account created", True), ("name", "Name added", bool(u.full_name)), ("phone", "Phone verified", bool(getattr(u, "phone_verified", False))),
             ("email", "Email added", bool(u.email)), ("location", "Address saved", customer.addresses.exists()),
             ("first_order", "First order", customer.orders.exclude(status__in=["cancelled", "awaiting_payment"]).exists())]
    done = sum(1 for *_, ok in steps if ok)
    return {"steps": [{"key": k, "label": label, "done": ok} for k, label, ok in steps], "done": done, "total": len(steps),
            "drop_off": next((label for _, label, ok in steps if not ok), None)}


def set_status(request, ctx, customer, status: str, reason: str) -> CustomerHealth:
    ctx.require("crm.customer.edit")
    if status not in dict(CustomerHealth._meta.get_field("status").choices):
        raise DomainError("Unknown status.", code="validation_error")
    if not reason.strip():
        raise DomainError("Give the reason.", code="validation_error", details={"reason": ["Required."]})
    h, _ = CustomerHealth.objects.get_or_create(customer=customer, defaults={"organization": ctx.organization})
    old, h.status, h.status_reason = h.status, status, reason[:300]
    h.save(update_fields=["status", "status_reason", "updated_at"])
    record(request, "crm.customer.status", category="data", module="crm", resource=customer, old={"status": old}, new={"status": status, "reason": reason[:200]})
    return h


def assign_owner(request, ctx, *, role, user_id, account=None, customer=None, reason=""):
    from apps.users.models import User

    from .models import AccountOwner

    ctx.require("crm.account.edit")
    if role not in dict(AccountOwner.ROLES):
        raise DomainError("Choose the owner role.", code="validation_error")
    user = User.objects.filter(pk=user_id, os_account__isnull=False).first() if user_id else None
    if user is None:
        raise DomainError("Choose a Business OS user.", code="validation_error", details={"userId": ["Not found."]})
    today = timezone.localdate()
    with transaction.atomic():
        current = AccountOwner.objects.filter(organization=ctx.organization, account=account, customer=customer, role=role, ends_on__isnull=True)
        olds = [str(o.user) for o in current]
        current.update(ends_on=today)
        a = AccountOwner.objects.create(organization=ctx.organization, account=account, customer=customer, role=role, user=user, starts_on=today,
                                        assigned_by=request.user, reason=reason[:300])
    record(request, "crm.owner.assigned", category="data", module="crm", resource=account or customer, old={"owners": olds}, new={"role": role, "user": str(user)})
    return a


def compute_health(org, customer, pol: CrmPolicy | None = None) -> CustomerHealth:
    pol = pol or policy(org)
    s = _stats(customer)
    now = timezone.now()
    factors, score = [], None
    last_any = s["last"]
    if s["orders"] or s["other_180"]:
        score = 50
        days = (now - s["last"]).days if s["last"] else None

        def add(name, pts, why, src):
            nonlocal score
            score += pts
            factors.append({"factor": name, "points": pts, "reason": why, "source": src})

        if days is not None:
            if days <= 14:
                add("recency", 20, f"Last order {days} days ago", "Orders")
            elif days <= pol.at_risk_days:
                add("recency", 5, f"Last order {days} days ago", "Orders")
            else:
                add("recency", -25, f"No order for {days} days", "Orders")
        if s["orders_180"] >= pol.loyal_orders:
            add("frequency", 15, f"{s['orders_180']} orders in 180 days", "Orders")
        elif s["orders_180"] >= 2:
            add("frequency", 5, f"{s['orders_180']} orders in 180 days", "Orders")
        if s["other_180"]:
            add("breadth", 5, f"Also used rides / bookings ({s['other_180']} in 180 days)", "Rides, bookings")
        if s["tickets_open"]:
            add("support", -10 * min(s["tickets_open"], 2), f"{s['tickets_open']} open support tickets", "Customer Support")
        if s["cancelled_90"] + s["returns_90"] >= 3:
            add("experience", -10, f"{s['cancelled_90']} cancellations and {s['returns_90']} returns in 90 days", "Orders")
        if s["avg_rating"] is not None:
            r = float(s["avg_rating"])
            add("satisfaction", 10 if r >= 4 else (-10 if r < 3 else 0), f"Average rating given {r:.1f}/5", "Order reviews")
        score = max(0, min(100, score))
    band = band_for(score)
    if not s["orders"]:
        life = "prospect"
    else:
        days = (now - s["last"]).days
        if days >= pol.churned_days:
            life = "churned"
        elif days >= pol.at_risk_days:
            life = "at_risk"
        elif s["first"] and (now - s["first"]).days <= pol.new_days:
            life = "new"
        elif s["orders_180"] >= pol.loyal_orders:
            life = "loyal"
        else:
            life = "active"
    h, _ = CustomerHealth.objects.get_or_create(customer=customer, defaults={"organization": org})
    if h.lifecycle == "churned" and life in ("active", "new", "loyal"):
        life = "reactivated"  # came back after churning
    if h.lifecycle != life:
        h.previous_lifecycle = h.lifecycle
    h.score, h.band, h.lifecycle, h.factors, h.score_version = score, band, life, factors, SCORE_DEFINITION["version"]
    h.lifetime_value, h.orders_count, h.last_activity_at, h.computed_at = s["ltv"], s["orders"], last_any, now
    h.save()
    return h


def recompute(org, limit=5000) -> dict:
    from apps.orders.models import Order

    pol = policy(org)
    ids = Order.objects.filter(created_at__gte=timezone.now() - timedelta(days=400)).values_list("customer_id", flat=True).distinct()[:limit]
    n = 0
    for c in customers().filter(pk__in=list(ids)):
        compute_health(org, c, pol)
        n += 1
    return {"customers": n}


# ---------------------------------------------------------------------------------------------------------------------
# Segments
# ---------------------------------------------------------------------------------------------------------------------
FIELDS = {
    "orders_count": ("Orders (all time)", "number"), "lifetime_value": ("Lifetime spend ₹", "number"), "days_since_last_order": ("Days since last order", "number"),
    "lifecycle": ("Lifecycle stage", "choice"), "health_band": ("Health", "choice"), "city": ("City (saved address)", "text"),
    "language": ("App language", "choice"), "has_subscription": ("Has an active subscription", "bool"), "marketing_consent": ("Marketing consent (any channel)", "bool"),
    "joined_days": ("Days since joining", "number"),
}
OPS = {"number": ("gte", "lte", "eq"), "choice": ("eq", "in"), "text": ("eq", "contains"), "bool": ("is",)}


def validate_rules(rules):
    if not isinstance(rules, list) or not rules:
        raise DomainError("Add at least one rule.", code="validation_error", details={"rules": ["Required."]})
    for r in rules:
        f = FIELDS.get(r.get("field"))
        if f is None:
            raise DomainError(f"Unknown field {r.get('field')}.", code="validation_error")
        if r.get("op") not in OPS[f[1]]:
            raise DomainError(f"Operator {r.get('op')} doesn't apply to {f[0]}.", code="validation_error")


def segment_queryset(org, seg: Segment):
    from apps.orders.models import Order
    from apps.sales.models import Subscription

    qs = customers()
    if seg.kind == "static":
        return qs.filter(pk__in=seg.members.values("customer_id"))
    now = timezone.now()
    done = Order.objects.filter(customer=OuterRef("pk")).exclude(status__in=["cancelled", "awaiting_payment"])
    qs = qs.annotate(_orders=Subquery(done.values("customer").annotate(n=Count("pk")).values("n")[:1]),
                     _ltv=Subquery(done.values("customer").annotate(v=Sum("total")).values("v")[:1]),
                     _last=Subquery(done.order_by("-created_at").values("created_at")[:1]))
    parts = []
    for r in seg.rules:
        f, op, v = r["field"], r["op"], r.get("value")
        if f in ("orders_count", "lifetime_value", "days_since_last_order", "joined_days"):
            n = Decimal(str(v or 0))
            if f == "days_since_last_order":
                cut = now - timedelta(days=int(n))
                q = {"gte": Q(_last__lte=cut) | Q(_last__isnull=True), "lte": Q(_last__gte=cut), "eq": Q(_last__date=(now - timedelta(days=int(n))).date())}[op]
            elif f == "joined_days":
                cut = now - timedelta(days=int(n))
                q = {"gte": Q(user__created_at__lte=cut), "lte": Q(user__created_at__gte=cut), "eq": Q(user__created_at__date=cut.date())}[op]
            else:
                col = "_orders" if f == "orders_count" else "_ltv"
                q = Q(**{f"{col}__{'exact' if op == 'eq' else op}": n})
                if op == "lte" or (op == "eq" and n == 0):
                    q |= Q(**{f"{col}__isnull": True})
        elif f == "lifecycle":
            q = Q(crm_health__lifecycle__in=v if isinstance(v, list) else [v])
        elif f == "health_band":
            q = Q(crm_health__band__in=v if isinstance(v, list) else [v])
        elif f == "city":
            q = Q(addresses__city__iexact=v) if op == "eq" else Q(addresses__city__icontains=v)
        elif f == "language":
            q = Q(language__in=v if isinstance(v, list) else [v])
        elif f == "has_subscription":
            ex = Exists(Subscription.objects.filter(customer=OuterRef("pk"), status__in=["active", "trial"]))
            q = Q(ex) if v in (True, "true", "1", 1) else ~Q(ex)
        else:  # marketing_consent — latest record per purpose must be a grant
            granted_ids = consented_customer_ids()
            q = Q(pk__in=granted_ids) if v in (True, "true", "1", 1) else ~Q(pk__in=granted_ids)
        parts.append(q)
    if not parts:
        return qs.none()
    combined = parts[0]
    for p in parts[1:]:
        combined = (combined & p) if seg.match == "all" else (combined | p)
    return qs.filter(combined).distinct()


def consented_customer_ids(prefix="marketing_"):
    """Customers whose LATEST record for at least one marketing purpose is a grant (a withdrawal later wins)."""
    latest = {}
    for cid, purpose, granted in ConsentRecord.objects.filter(purpose__startswith=prefix).order_by("created_at").values_list("customer_id", "purpose", "granted"):
        latest[(cid, purpose)] = granted
    return {cid for (cid, _), g in latest.items() if g}


def refresh_segment(org, seg: Segment) -> int:
    seg.size = segment_queryset(org, seg).count()
    seg.computed_at = timezone.now()
    seg.save(update_fields=["size", "computed_at", "updated_at"])
    return seg.size


# ---------------------------------------------------------------------------------------------------------------------
# Consent & privacy
# ---------------------------------------------------------------------------------------------------------------------
def current_consent(customer) -> dict:
    out = {k: None for k, _ in ConsentRecord.PURPOSES}
    for r in ConsentRecord.objects.filter(customer=customer).order_by("created_at"):
        out[r.purpose] = {"granted": r.granted, "at": r.created_at, "source": r.source, "evidence": r.evidence}
    pref = getattr(customer, "notification_preference", None) if hasattr(customer, "notification_preference") else None
    app = {}
    if pref is not None:
        app = {"whatsapp_updates": getattr(pref, "whatsapp_updates", None), "whatsapp_offers": getattr(pref, "whatsapp_offers", None),
               "muted": getattr(pref, "muted", [])}
    return {"purposes": out, "app_preferences": app, "personalized": customer.personalized}


def record_consent(request, ctx, customer, purpose, granted: bool, evidence: str) -> ConsentRecord:
    ctx.require("crm.consent.manage")
    if purpose not in dict(ConsentRecord.PURPOSES):
        raise DomainError("Unknown purpose.", code="validation_error")
    if not evidence.strip():
        raise DomainError("Record how consent was given or withdrawn.", code="validation_error", details={"evidence": ["Required."]})
    r = ConsentRecord.objects.create(organization=ctx.organization, customer=customer, purpose=purpose, granted=granted, source="staff",
                                     evidence=evidence[:300], recorded_by=request.user)
    record(request, "crm.consent.recorded", category="security", module="crm", resource=customer, new={"purpose": purpose, "granted": granted})
    return r


def create_privacy_request(request, ctx, customer, kind, details="") -> PrivacyRequest:
    ctx.require("crm.consent.manage")
    if kind not in dict(PrivacyRequest._meta.get_field("kind").choices):
        raise DomainError("Choose the request type.", code="validation_error")
    pr = PrivacyRequest.objects.create(organization=ctx.organization, number=ledger.next_number(ctx.organization, "privacy_request"), customer=customer, kind=kind,
                                       details=details[:5000], due_on=timezone.localdate() + timedelta(days=policy(ctx.organization).privacy_due_days),
                                       received_by=request.user)
    record(request, "crm.privacy.received", category="security", module="crm", resource=customer, new={"number": pr.number, "kind": kind})
    return pr


def privacy_step(request, ctx, pr: PrivacyRequest, to: str, resolution="") -> PrivacyRequest:
    ctx.require("crm.consent.manage")
    flow = {"received": {"verifying", "in_progress", "rejected"}, "verifying": {"in_progress", "rejected"}, "in_progress": {"completed", "rejected"}}
    if to not in flow.get(pr.status, set()):
        raise DomainError(f"Can't move a {pr.status} request to {to}.", code="invalid_transition", status_code=409)
    if to in ("completed", "rejected") and not resolution.strip():
        raise DomainError("Record what was done (or why it was rejected).", code="validation_error", details={"resolution": ["Required."]})
    if to == "completed" and pr.received_by_id == request.user.pk and pr.kind == "deletion":
        raise DomainError("Someone other than the person who received a deletion request completes it.", code="segregation_of_duties", status_code=403)
    pr.status, pr.handled_by = to, request.user
    if resolution:
        pr.resolution = resolution[:5000]
    if to in ("completed", "rejected"):
        pr.completed_at = timezone.now()
    pr.save()
    record(request, f"crm.privacy.{to}", category="security", module="crm", resource=pr.customer, new={"number": pr.number})
    return pr


# ---------------------------------------------------------------------------------------------------------------------
# Duplicates & merge (link, never rewrite)
# ---------------------------------------------------------------------------------------------------------------------
def detect_duplicates(org) -> int:
    from apps.users.models import User

    made = 0
    phones = (User.objects.filter(customer_profile__isnull=False).exclude(phone="").values("phone").annotate(n=Count("pk")).filter(n__gt=1))
    for row in phones[:500]:
        profs = list(customers().filter(user__phone=row["phone"]).order_by("created_at"))
        made += _pairs(org, profs, ["Same phone number"], 90)
    names = (User.objects.filter(customer_profile__isnull=False).exclude(full_name="").values("full_name").annotate(n=Count("pk")).filter(n__gt=1))
    for row in names[:500]:
        profs = list(customers().filter(user__full_name__iexact=row["full_name"]).order_by("created_at"))
        by_city = {}
        for p in profs:
            for city in set(p.addresses.values_list("city", flat=True)):
                by_city.setdefault(city.lower(), []).append(p)
        for city, group in by_city.items():
            if city and len(group) > 1:
                made += _pairs(org, group, ["Same name", f"Same city ({city.title()})"], 60)
    return made


def _pairs(org, profs, reasons, conf):
    made = 0
    linked = set(CustomerLink.objects.filter(is_active=True).values_list("secondary_id", flat=True))
    for p in profs[1:]:
        a, b = profs[0], p
        if b.pk in linked or a.pk == b.pk:
            continue
        if DuplicateCandidate.objects.filter(Q(primary=a, secondary=b) | Q(primary=b, secondary=a)).exists():
            continue
        DuplicateCandidate.objects.create(organization=org, primary=a, secondary=b, reasons=reasons, confidence=conf)
        made += 1
    return made


def request_merge(request, ctx, cand: DuplicateCandidate, note="") -> DuplicateCandidate:
    ctx.require("crm.quality.manage")
    if cand.status not in ("open", "declined"):
        raise DomainError("This pair isn't open for merging.", code="invalid_state", status_code=409)
    cand.approval = engine.submit(request, "crm.merge", title=f"Merge customers {cand.secondary.customer_code} → {cand.primary.customer_code}",
                                  description=f"{', '.join(cand.reasons)} · confidence {cand.confidence}%. Creates a link; identities, orders and payments are not changed.",
                                  resource_type="crm.duplicate", resource_id=str(cand.pk))
    cand.status, cand.note = "pending_approval", note[:300]
    cand.save(update_fields=["approval", "status", "note", "updated_at"])
    return cand


@on_decision("crm.merge")
def _merge_decided(req, outcome):
    cand = DuplicateCandidate.objects.filter(pk=req.resource_id).first()
    if cand is None or cand.status != "pending_approval":
        return
    with transaction.atomic():
        if outcome == "approved":
            CustomerLink.objects.update_or_create(secondary=cand.secondary, defaults={"organization": cand.organization, "primary": cand.primary,
                                                                                       "candidate": cand, "is_active": True})
            cand.status = "merged"
        else:
            cand.status = "declined"
        cand.save(update_fields=["status", "updated_at"])


def linked_ids(customer) -> list:
    """The customer plus every profile merged (linked) into it."""
    return [customer.pk, *CustomerLink.objects.filter(primary=customer, is_active=True).values_list("secondary_id", flat=True)]


# ---------------------------------------------------------------------------------------------------------------------
# Feedback, retention, interactions
# ---------------------------------------------------------------------------------------------------------------------
def add_feedback(request, ctx, d: dict, customer=None, account=None) -> Feedback:
    ctx.require("crm.feedback.manage")
    src = d.get("source")
    if src not in dict(Feedback._meta.get_field("source").choices):
        raise DomainError("Choose the source.", code="validation_error")
    score = d.get("score")
    score = int(score) if score not in (None, "") else None
    if score is not None and ((src == "nps" and not 0 <= score <= 10) or (src == "csat" and not 1 <= score <= 5)):
        raise DomainError("NPS is 0–10 and CSAT is 1–5.", code="validation_error", details={"score": ["Out of range."]})
    sentiment = d.get("sentiment") or ("negative" if score is not None and ((src == "nps" and score <= 6) or (src == "csat" and score <= 2))
                                       else "positive" if score is not None and ((src == "nps" and score >= 9) or (src == "csat" and score >= 4)) else "neutral")
    fb = Feedback.objects.create(organization=ctx.organization, customer=customer, account=account, source=src, score=score, comment=str(d.get("comment") or "")[:5000],
                                 topics=d.get("topics") or [], sentiment=sentiment, order_number=str(d.get("order_number") or "")[:20], recorded_by=request.user)
    if d.get("route_to_support") and customer is not None:
        from apps.support.models import SupportTicket

        t = SupportTicket.objects.create(customer=customer, category="order" if fb.order_number else "other", subject=f"Customer feedback: {(fb.comment or src)[:120]}",
                                         message=(fb.comment or "Feedback recorded in CRM")[:4000], priority="important" if sentiment == "negative" else "normal")
        fb.routed_ticket = t.reference
        fb.save(update_fields=["routed_ticket", "updated_at"])
    record(request, "crm.feedback.recorded", category="data", module="crm", resource=fb, new={"source": src, "score": score, "ticket": fb.routed_ticket})
    return fb


def open_retention(request, ctx, d: dict, customer=None, account=None) -> RetentionCase:
    ctx.require("crm.retention.manage")
    kind = d.get("kind") or "save"
    if kind not in ("save", "winback", "renewal"):
        raise DomainError("Choose the kind.", code="validation_error")
    if RetentionCase.objects.filter(organization=ctx.organization, customer=customer, account=account, kind=kind, status__in=["open", "contacted"]).exists():
        raise DomainError("An open case already exists for this customer.", code="duplicate", status_code=409)
    offer = None
    if d.get("offer_id"):
        from apps.sales.models import Promotion

        offer = get(Promotion.objects.filter(organization=ctx.organization, status__in=["active", "scheduled"]), d["offer_id"])
    rc = RetentionCase.objects.create(organization=ctx.organization, customer=customer, account=account, kind=kind,
                                      reason=str(d.get("reason") or "At risk")[:300], offer=offer, owner=request.user,
                                      org_unit=ctx.employee.org_unit if ctx.employee else None)
    record(request, "crm.retention.opened", category="data", module="crm", resource=rc, new={"kind": kind})
    return rc


def retention_step(request, ctx, rc: RetentionCase, to: str, outcome="") -> RetentionCase:
    ctx.require("crm.retention.manage")
    flow = {"open": {"contacted", "retained", "lost", "closed"}, "contacted": {"retained", "lost", "closed"}}
    if to not in flow.get(rc.status, set()):
        raise DomainError(f"Can't move a {rc.status} case to {to}.", code="invalid_transition", status_code=409)
    if to in ("retained", "lost") and not outcome.strip():
        raise DomainError("Record the outcome.", code="validation_error", details={"outcome": ["Required."]})
    rc.status, rc.outcome = to, outcome[:300] or rc.outcome
    if to in ("retained", "lost", "closed"):
        rc.closed_at = timezone.now()
    rc.save()
    record(request, f"crm.retention.{to}", category="data", module="crm", resource=rc)
    return rc


def log_interaction(request, ctx, d: dict, customer=None, account=None) -> Interaction:
    ctx.require("crm.activity.create")
    if d.get("channel") not in dict(Interaction._meta.get_field("channel").choices):
        raise DomainError("Choose the channel.", code="validation_error")
    if not str(d.get("subject") or "").strip():
        raise DomainError("Add a subject.", code="validation_error", details={"subject": ["Required."]})
    return Interaction.objects.create(organization=ctx.organization, customer=customer, account=account, channel=d["channel"],
                                      direction=d.get("direction") or "outbound", subject=str(d["subject"])[:200], summary=str(d.get("summary") or "")[:5000],
                                      outcome=str(d.get("outcome") or "")[:300], sentiment=d.get("sentiment") or "", occurred_at=d.get("occurred_at") or timezone.now(),
                                      follow_up_at=d.get("follow_up_at") or None, owner=request.user, org_unit=ctx.employee.org_unit if ctx.employee else None)


def data_quality(org) -> dict:
    from apps.sales.models import Account

    c = customers()
    total = c.count()
    rows = [
        {"key": "no_phone", "label": "Customers without a phone number", "count": c.filter(user__phone="").count()},
        {"key": "unverified_phone", "label": "Phone not verified", "count": c.exclude(user__phone="").filter(user__phone_verified=False).count()},
        {"key": "no_email", "label": "Customers without an email", "count": c.filter(Q(user__email__isnull=True) | Q(user__email="")).count()},
        {"key": "no_address", "label": "No saved address", "count": c.annotate(n=Count("addresses")).filter(n=0).count()},
        {"key": "no_name", "label": "No name on the account", "count": c.filter(user__full_name="").count()},
        {"key": "duplicates", "label": "Possible duplicates to review", "count": DuplicateCandidate.objects.filter(organization=org, status="open").count()},
        {"key": "accounts_no_contact", "label": "Business accounts with no contact", "count": Account.objects.filter(organization=org).annotate(
            n=Count("external__contacts")).filter(n=0).count()},
        {"key": "accounts_no_gstin", "label": "Business accounts without GSTIN", "count": Account.objects.filter(organization=org, external__tax_id="").count()},
    ]
    return {"customers": total, "rows": rows}

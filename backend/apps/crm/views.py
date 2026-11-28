"""Customer / CRM API (/api/v1/os/crm/*). Customer 360 reads each record from the module that owns it; every block is
shown only to people allowed to see that module. Contact details are masked unless the viewer may see them (reveals are
audited); exports are permission-checked, capped and audited."""

from __future__ import annotations

from datetime import timedelta

from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView, _csv, _page

from . import core
from .models import (AccountOwner, AccountPlan, ConsentRecord, CrmNote, CrmTask, CustomerHealth, CustomerLink, DuplicateCandidate, Feedback, Interaction,
                     PrivacyRequest, RetentionCase, Segment, SegmentMember)

NAV = [
    ("overview", "Overview", [("home", "CRM home", "/crm", None), ("tasks", "Follow-ups & calendar", "/crm/tasks", "crm.activity.view"),
                              ("analytics", "Analytics", "/crm/analytics", "crm.analytics.view")]),
    ("customers", "Customers", [("customers", "Customers & 360", "/crm/customers", "crm.customer.view"), ("accounts", "Business accounts", "/crm/accounts", "crm.account.view"),
                                ("segments", "Segments", "/crm/segments", "crm.segment.view")]),
    ("relationship", "Relationship", [("retention", "Retention & win-back", "/crm/retention", "crm.retention.view"),
                                      ("feedback", "Feedback & voice of customer", "/crm/feedback", "crm.feedback.view"),
                                      ("success", "Customer success & account plans", "/crm/success", "crm.success.view")]),
    ("trust", "Trust & data", [("privacy", "Consent & privacy", "/crm/privacy", "crm.consent.view"), ("quality", "Duplicates & data quality", "/crm/quality", "crm.quality.view")]),
    ("admin", "Administration", [("settings", "CRM settings", "/crm/settings", "crm.settings.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _name(u):
    return (u.full_name or u.email) if u else None


def cust_row(ctx, c, h: CustomerHealth | None = None):
    u = c.user
    h = h if h is not None else getattr(c, "crm_health", None) if hasattr(c, "crm_health") else None
    return {"id": str(c.pk), "code": c.customer_code, "name": u.full_name or "—", **core.contact(ctx, u), "joined": u.created_at, "language": c.language,
            "lifecycle": h.lifecycle if h else None, "health": h.score if h else None, "band": h.band if h else "unknown",
            "lifetime_value": h.lifetime_value if h else None, "orders": h.orders_count if h else None}


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("crm.customer.view")
        org = ctx.organization
        h = CustomerHealth.objects.filter(organization=org)
        life = {r["lifecycle"]: r["n"] for r in h.values("lifecycle").annotate(n=Count("pk"))}
        bands = {r["band"]: r["n"] for r in h.values("band").annotate(n=Count("pk"))}
        out = {"customers": core.customers().count(), "scored": h.exclude(score__isnull=True).count(), "lifecycle": life, "bands": bands,
               "computed_at": h.order_by("-computed_at").values_list("computed_at", flat=True).first(), "attention": []}
        if ctx.has("crm.retention.view"):
            at_risk_no_case = h.filter(lifecycle="at_risk").exclude(customer_id__in=RetentionCase.objects.filter(
                organization=org, status__in=["open", "contacted"]).values("customer_id")).count()
            out["open_retention"] = RetentionCase.objects.filter(organization=org, status__in=["open", "contacted"]).count()
            if at_risk_no_case:
                out["attention"].append({"label": f"{at_risk_no_case} at-risk customers without a save case", "link": "/crm/retention", "tone": "warning"})
        if ctx.has("crm.consent.view"):
            due = PrivacyRequest.objects.filter(organization=org, status__in=["received", "verifying", "in_progress"], due_on__lte=timezone.localdate() + timedelta(days=5)).count()
            if due:
                out["attention"].append({"label": f"{due} privacy requests due within 5 days", "link": "/crm/privacy", "tone": "warning"})
        if ctx.has("crm.feedback.view"):
            neg = Feedback.objects.filter(organization=org, sentiment="negative", status="new").count()
            if neg:
                out["attention"].append({"label": f"{neg} negative feedback items not reviewed", "link": "/crm/feedback", "tone": "info"})
        if ctx.has("crm.quality.view"):
            d = DuplicateCandidate.objects.filter(organization=org, status="open").count()
            if d:
                out["attention"].append({"label": f"{d} possible duplicate customers to review", "link": "/crm/quality", "tone": "info"})
        return Response(out)


class CustomersView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("crm.customer.view")
        p = request.query_params
        qs = core.customers().select_related("crm_health").exclude(pk__in=CustomerLink.objects.filter(is_active=True).values("secondary_id"))
        if q := p.get("q", "").strip():
            digits = "".join(ch for ch in q if ch.isdigit())
            cond = Q(customer_code__iexact=q) | Q(user__full_name__icontains=q) | Q(user__email__iexact=q)
            if len(digits) >= 6:
                cond |= Q(user__phone__endswith=digits[-10:])
            qs = qs.filter(cond)
        if v := p.get("lifecycle"):
            qs = qs.filter(crm_health__lifecycle=v)
        if v := p.get("band"):
            qs = qs.filter(crm_health__band=v)
        if v := p.get("segment"):
            seg = core.get(Segment.objects.filter(organization=ctx.organization), v)
            qs = qs.filter(pk__in=core.segment_queryset(ctx.organization, seg).values("pk"))
        qs = qs.order_by("-crm_health__lifetime_value", "-created_at") if p.get("sort") == "value" else qs.order_by("-created_at")
        if p.get("export") == "csv":
            ctx.require("crm.customer.export")
            cap = core.policy(ctx.organization).export_max_rows
            rows = [cust_row(ctx, c) for c in qs[:cap]]
            record(request, "crm.customers.export", category="export", module="crm",
                   new={"rows": len(rows), "masked": not ctx.has("crm.contact_info.view"), "filters": dict(p.items())})
            return _csv(rows, "customers")
        return _page(self, qs, lambda c: cust_row(ctx, c))


def _timeline(ctx, ids, limit=60):
    from apps.orders.models import Order

    ev = [{"at": o.created_at, "kind": "order", "title": f"Order {o.number} · {o.store.name}", "detail": f"₹{o.total} · {o.get_status_display()}"}
          for o in Order.objects.filter(customer_id__in=ids).select_related("store").order_by("-created_at")[:20]]
    ev += [{"at": i.occurred_at, "kind": "interaction", "title": f"{i.get_channel_display()}: {i.subject}", "detail": i.outcome or i.summary[:120]}
           for i in Interaction.objects.filter(customer_id__in=ids).order_by("-occurred_at")[:20]]
    if ctx.has("cx.ticket.view"):
        from apps.support.models import SupportTicket

        ev += [{"at": t.created_at, "kind": "support", "title": f"Ticket {t.reference}: {t.subject}", "detail": t.get_status_display()}
               for t in SupportTicket.objects.filter(customer_id__in=ids).order_by("-created_at")[:20]]
    ev += [{"at": f.created_at, "kind": "feedback", "title": f"{f.get_source_display()} feedback" + (f" ({f.score})" if f.score is not None else ""),
            "detail": f.comment[:120]} for f in Feedback.objects.filter(customer_id__in=ids).order_by("-created_at")[:10]]
    ev += [{"at": r.created_at, "kind": "consent", "title": f"{'Granted' if r.granted else 'Withdrew'} {r.get_purpose_display().lower()}", "detail": r.evidence}
           for r in ConsentRecord.objects.filter(customer_id__in=ids).order_by("-created_at")[:10]]
    return sorted(ev, key=lambda e: e["at"], reverse=True)[:limit]


def customer_360(ctx, c) -> dict:
    from apps.orders.models import Order, ReturnRequest
    from apps.payments.models import Payment
    from apps.rewards.models import RewardTransaction

    ids = core.linked_ids(c)
    h = getattr(c, "crm_health", None) if CustomerHealth.objects.filter(customer=c).exists() else None
    orders = Order.objects.filter(customer_id__in=ids)
    done = orders.exclude(status__in=["cancelled", "awaiting_payment"])
    agg = done.aggregate(n=Count("pk"), v=Sum("total"), avg=Avg("total"))
    out = {**cust_row(ctx, c, h), "personalized": c.personalized,
           "health_detail": {"score": h.score, "band": h.band, "lifecycle": h.lifecycle, "previous": h.previous_lifecycle, "factors": h.factors,
                             "computed_at": h.computed_at} if h else None,
           "addresses": [{"label": a.label, "city": a.city} for a in c.addresses.all()] if hasattr(c, "addresses") else [],
           "linked_profiles": [str(x.secondary.customer_code) for x in CustomerLink.objects.filter(primary=c, is_active=True).select_related("secondary")],
           "merged_into": c.crm_merged_into.primary.customer_code if CustomerLink.objects.filter(secondary=c, is_active=True).exists() else None,
           "commerce": {"orders": agg["n"] or 0, "lifetime_value": agg["v"] or core.ZERO, "avg_order": agg["avg"], "cancelled": orders.filter(status="cancelled").count(),
                        "returns": ReturnRequest.objects.filter(customer_id__in=ids).count(),
                        "last_order_at": done.order_by("-created_at").values_list("created_at", flat=True).first(),
                        "recent": [{"number": o.number, "store": o.store.name, "total": o.total, "status": o.status, "at": o.created_at}
                                   for o in orders.select_related("store").order_by("-created_at")[:8]],
                        "top_stores": [{"store": r["store__name"], "orders": r["n"]} for r in done.values("store__name").annotate(n=Count("pk")).order_by("-n")[:5]]},
           "services": {rel: getattr(c, rel).count() for rel in ("rides", "bookings", "hotel_bookings", "travel_bookings") if hasattr(c, rel)},
           "payments": {"count": Payment.objects.filter(order__customer_id__in=ids, status="captured").count(),
                        "methods": [r["method"] for r in Payment.objects.filter(order__customer_id__in=ids).values("method").annotate(n=Count("pk")).order_by("-n")[:4]]},
           "rewards": {"points": RewardTransaction.objects.filter(customer_id__in=ids).aggregate(p=Sum("points"))["p"] or 0},
           "reviews": {"count": c.reviews.count(), "avg_rating": c.reviews.aggregate(r=Avg("rating"))["r"]},
           "interactions": [{"id": str(i.pk), "channel": i.channel, "subject": i.subject, "summary": i.summary, "outcome": i.outcome, "sentiment": i.sentiment,
                             "at": i.occurred_at, "by": _name(i.owner)} for i in Interaction.objects.filter(customer_id__in=ids).select_related("owner")[:30]],
           "feedback": [{"id": str(f.pk), "source": f.source, "score": f.score, "comment": f.comment, "sentiment": f.sentiment, "status": f.status, "ticket": f.routed_ticket}
                        for f in Feedback.objects.filter(customer_id__in=ids)[:20]],
           "retention": [{"id": str(r.pk), "kind": r.kind, "status": r.status, "reason": r.reason, "outcome": r.outcome}
                         for r in RetentionCase.objects.filter(customer_id__in=ids)[:10]],
           "segments": [{"id": str(m.segment_id), "name": m.segment.name} for m in SegmentMember.objects.filter(customer=c).select_related("segment")],
           "timeline": _timeline(ctx, ids), "onboarding": core.onboarding(c), "score_definition": core.SCORE_DEFINITION,
           "relationship_status": h.status if h else "active", "status_reason": h.status_reason if h else "",
           "tasks": [task_row(t) for t in CrmTask.objects.filter(customer_id__in=ids, status="open")[:20]],
           "notes": [note_row(n) for n in visible_notes(ctx, CrmNote.objects.filter(customer_id__in=ids))[:30]],
           "owners": [owner_row(o) for o in AccountOwner.objects.filter(customer=c, ends_on__isnull=True).select_related("user")]}
    if ctx.has("cx.ticket.view"):
        from apps.support.models import SupportTicket

        t = SupportTicket.objects.filter(customer_id__in=ids)
        out["support"] = {"open": t.exclude(status__in=["resolved", "closed"]).count(), "total": t.count(),
                          "recent": [{"reference": x.reference, "subject": x.subject, "status": x.status, "at": x.created_at} for x in t.order_by("-created_at")[:5]]}
    else:
        out["support"] = {"open": None, "total": None, "recent": None, "note": "Customer Support details need support access."}
    if ctx.has("crm.consent.view"):
        out["consent"] = core.current_consent(c)
        out["privacy"] = [{"number": p.number, "kind": p.kind, "status": p.status, "due_on": p.due_on} for p in PrivacyRequest.objects.filter(customer=c)]
    from apps.sales.models import Subscription

    subs = Subscription.objects.filter(customer_id__in=ids).select_related("plan")
    if ctx.has("sales.customer.view") or ctx.has("sales.subscription.view"):
        out["subscriptions"] = [{"number": s.number, "plan": s.plan.name, "status": s.status, "renews_on": s.renews_on} for s in subs]
    out["types"] = core.customer_types(c, h, subs.filter(status__in=["active", "trial"]).exists())
    return out


def task_row(t: CrmTask):
    return {"id": str(t.pk), "kind": t.kind, "kind_label": t.get_kind_display(), "title": t.title, "due_at": t.due_at, "priority": t.priority, "status": t.status,
            "outcome": t.outcome, "owner": _name(t.owner), "customer": t.customer.customer_code if t.customer_id else None,
            "account": t.account.external.legal_name if t.account_id else None, "account_id": str(t.account_id) if t.account_id else None,
            "overdue": t.status == "open" and t.due_at < timezone.now()}


def note_row(n: CrmNote):
    return {"id": str(n.pk), "body": n.body, "category": n.category, "confidentiality": n.confidentiality, "author": _name(n.author), "at": n.created_at}


def owner_row(o: AccountOwner):
    return {"id": str(o.pk), "role": o.role, "role_label": o.get_role_display(), "user": _name(o.user), "since": o.starts_on, "until": o.ends_on}


def visible_notes(ctx, qs):
    if ctx.has("crm.note_confidential.view"):
        return qs.select_related("author")
    return qs.filter(Q(confidentiality="normal") | Q(author=ctx.user)).select_related("author")


def add_note(request, ctx, d, **target):
    ctx.require("crm.activity.create")
    body = str(d.get("body") or "").strip()
    if not body:
        raise DomainError("Write the note.", code="validation_error", details={"body": ["Required."]})
    conf = d.get("confidentiality") or "normal"
    if conf not in ("normal", "confidential"):
        raise DomainError("Unknown confidentiality.", code="validation_error")
    n = CrmNote.objects.create(organization=ctx.organization, body=body[:10000], category=str(d.get("category") or "")[:20], confidentiality=conf,
                               related_type=str(d.get("related_type") or "")[:40], related_id=str(d.get("related_id") or "")[:64], author=request.user, **target)
    record(request, "crm.note.added", category="data", module="crm", resource=n, new={"confidentiality": conf})
    return n


def add_task(request, ctx, d, **target):
    ctx.require("crm.activity.create")
    from django.utils.dateparse import parse_datetime

    due = parse_datetime(str(d.get("due_at") or ""))
    if d.get("kind") not in dict(CrmTask.KINDS) or not str(d.get("title") or "").strip() or due is None:
        raise DomainError("Give the task a kind, title and a valid due date.", code="validation_error")
    if timezone.is_naive(due):
        due = timezone.make_aware(due)
    t = CrmTask.objects.create(organization=ctx.organization, kind=d["kind"], title=str(d["title"])[:200], due_at=due, priority=d.get("priority") or "medium",
                               related_type=str(d.get("related_type") or "")[:40], related_id=str(d.get("related_id") or "")[:64],
                               owner_id=d.get("owner_id") or request.user.pk, created_by=request.user, **target)
    if t.owner_id != request.user.pk:
        from apps.workspace.notify import notify

        notify(t.owner, "crm.task", f"CRM task: {t.title}", link="/crm/tasks", module="crm")
    return t


class CustomerDetailView(FinView):
    def _get(self, pk):
        self.authz.require("crm.customer.view")
        return core.find_customer(pk)

    def get(self, request, pk, action=None):
        c = self._get(pk)
        record(request, "crm.customer.viewed", category="access", module="crm", resource=c)
        return Response(customer_360(self.authz, c))

    def post(self, request, pk, action=None):
        ctx, c, d = self.authz, self._get(pk), request.data
        if action == "reveal":
            ctx.require("crm.contact_info.view")
            record(request, "crm.contact.revealed", category="privacy", module="crm", resource=c, new={"reason": str(d.get("reason") or "")[:200]})
            return Response({"email": c.user.email, "phone": c.user.phone})
        if action == "interactions":
            i = core.log_interaction(request, ctx, d, customer=c)
            return Response({"id": str(i.pk)}, status=status.HTTP_201_CREATED)
        if action == "feedback":
            f = core.add_feedback(request, ctx, d, customer=c)
            return Response({"id": str(f.pk), "ticket": f.routed_ticket, "sentiment": f.sentiment}, status=status.HTTP_201_CREATED)
        if action == "consent":
            r = core.record_consent(request, ctx, c, d.get("purpose"), bool(d.get("granted")), str(d.get("evidence") or ""))
            return Response({"id": str(r.pk)}, status=status.HTTP_201_CREATED)
        if action == "privacy":
            pr = core.create_privacy_request(request, ctx, c, d.get("kind"), str(d.get("details") or ""))
            return Response({"id": str(pr.pk), "number": pr.number, "dueOn": pr.due_on}, status=status.HTTP_201_CREATED)
        if action == "retention":
            rc = core.open_retention(request, ctx, d, customer=c)
            return Response({"id": str(rc.pk)}, status=status.HTTP_201_CREATED)
        if action == "status":
            h = core.set_status(request, ctx, c, str(d.get("status") or ""), str(d.get("reason") or ""))
            return Response({"status": h.status})
        if action == "notes":
            return Response(note_row(add_note(request, ctx, d, customer=c)), status=status.HTTP_201_CREATED)
        if action == "tasks":
            return Response(task_row(add_task(request, ctx, d, customer=c)), status=status.HTTP_201_CREATED)
        if action == "owners":
            return Response(owner_row(core.assign_owner(request, ctx, role=d.get("role"), user_id=d.get("user_id"), customer=c, reason=str(d.get("reason") or ""))),
                            status=status.HTTP_201_CREATED)
        if action == "recompute":
            ctx.require("crm.customer.view")
            h = core.compute_health(ctx.organization, c)
            return Response({"score": h.score, "band": h.band, "lifecycle": h.lifecycle, "factors": h.factors})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class AccountsView(FinView):
    def get(self, request):
        from apps.sales.models import Account

        ctx = self.authz
        ctx.require("crm.account.view")
        qs = Account.objects.filter(organization=ctx.organization).select_related("external", "owner").annotate(
            contacts=Count("external__contacts", distinct=True), plans=Count("crm_plans", distinct=True))
        if q := request.query_params.get("q", "").strip():
            qs = qs.filter(Q(external__legal_name__icontains=q) | Q(number__iexact=q))
        return _page(self, qs, lambda a: {"id": str(a.pk), "number": a.number, "name": a.external.legal_name, "segment": a.segment, "status": a.status,
                                          "owner": _name(a.owner), "contacts": a.contacts, "plans": a.plans, "city": a.external.city})


class AccountDetailView(FinView):
    def _get(self, pk):
        from apps.sales.models import Account

        self.authz.require("crm.account.view")
        return core.get(Account.objects.filter(organization=self.authz.organization).select_related("external", "owner"), pk)

    def get(self, request, pk, action=None):
        ctx, a = self.authz, self._get(pk)
        e = a.external
        out = {"id": str(a.pk), "number": a.number, "name": e.legal_name, "org_code": e.code, "external_id": str(e.pk), "segment": a.segment, "status": a.status,
               "owner": _name(a.owner), "city": e.city,
               "contacts": [{"id": str(x.pk), "name": x.name, "designation": x.designation, "email": x.email if ctx.has("crm.contact_info.view") else core.mask_email(x.email),
                             "phone": x.phone if ctx.has("crm.contact_info.view") else core.mask_phone(x.phone), "roles": a.contact_roles.get(str(x.pk), [])}
                            for x in e.contacts.filter(is_active=True)],
               "relationships": [{"kind": r.get_kind_display(), "status": r.status} for r in e.relationships.all()],
               "interactions": [{"channel": i.channel, "subject": i.subject, "outcome": i.outcome, "at": i.occurred_at, "by": _name(i.owner)}
                                for i in a.crm_interactions.select_related("owner")[:30]],
               "plans": [plan_row(p) for p in a.crm_plans.select_related("owner")],
               "feedback": [{"source": f.source, "score": f.score, "comment": f.comment, "at": f.created_at} for f in Feedback.objects.filter(account=a)[:20]],
               "owners": [owner_row(o) for o in a.crm_owners.filter(ends_on__isnull=True).select_related("user")],
               "owner_history": [owner_row(o) for o in a.crm_owners.exclude(ends_on__isnull=True).select_related("user")[:20]],
               "tasks": [task_row(t) for t in a.crm_tasks.filter(status="open").select_related("owner")[:20]],
               "notes": [note_row(n) for n in visible_notes(ctx, a.crm_notes.all())[:30]]}
        if ctx.has("sales.opportunity.view"):
            out["opportunities"] = [{"id": str(o.pk), "number": o.number, "name": o.name, "stage": o.stage.name, "amount": o.amount, "status": o.status}
                                    for o in a.opportunities.select_related("stage")[:20]]
        if ctx.has("sales.order.view"):
            agg = a.orders.exclude(status="cancelled").aggregate(n=Count("pk"), v=Sum("total"))
            out["orders"] = {"count": agg["n"] or 0, "value": agg["v"] or core.ZERO}
        return Response(out)

    def post(self, request, pk, action=None):
        ctx, a, d = self.authz, self._get(pk), request.data
        if action == "interactions":
            return Response({"id": str(core.log_interaction(request, ctx, d, account=a).pk)}, status=status.HTTP_201_CREATED)
        if action == "feedback":
            return Response({"id": str(core.add_feedback(request, ctx, d, account=a).pk)}, status=status.HTTP_201_CREATED)
        if action == "notes":
            return Response(note_row(add_note(request, ctx, d, account=a)), status=status.HTTP_201_CREATED)
        if action == "tasks":
            return Response(task_row(add_task(request, ctx, d, account=a)), status=status.HTTP_201_CREATED)
        if action == "owners":
            return Response(owner_row(core.assign_owner(request, ctx, role=d.get("role"), user_id=d.get("user_id"), account=a, reason=str(d.get("reason") or ""))),
                            status=status.HTTP_201_CREATED)
        if action == "plans":
            ctx.require("crm.success.manage")
            if not str(d.get("title") or "").strip():
                raise DomainError("Give the plan a title.", code="validation_error", details={"title": ["Required."]})
            p = AccountPlan.objects.create(organization=ctx.organization, account=a, title=str(d["title"])[:200], objectives=d.get("objectives") or [],
                                           risks=str(d.get("risks") or "")[:5000], health=d.get("health") or "green", renewal_on=d.get("renewal_on") or None,
                                           next_review_on=d.get("next_review_on") or None, owner=request.user)
            record(request, "crm.plan.created", category="data", module="crm", resource=p)
            return Response(plan_row(p), status=status.HTTP_201_CREATED)
        raise DomainError("Unknown action.", code="not_found", status_code=404)


def plan_row(p: AccountPlan):
    return {"id": str(p.pk), "title": p.title, "account": p.account.external.legal_name if p.account_id else None, "account_id": str(p.account_id),
            "objectives": p.objectives, "risks": p.risks, "health": p.health, "renewal_on": p.renewal_on, "next_review_on": p.next_review_on, "status": p.status,
            "owner": _name(p.owner)}


class PlansView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("crm.success.view")
        qs = AccountPlan.objects.filter(organization=ctx.organization).select_related("account__external", "owner")
        return _page(self, qs, plan_row)

    def patch(self, request, pk=None):
        ctx = self.authz
        ctx.require("crm.success.manage")
        p = core.get(AccountPlan.objects.filter(organization=ctx.organization).select_related("account__external"), pk)
        for f in ("title", "risks", "health", "status"):
            if f in request.data:
                setattr(p, f, str(request.data[f] or "")[:5000])
        for f in ("renewal_on", "next_review_on"):
            if f in request.data:
                setattr(p, f, request.data[f] or None)
        if "objectives" in request.data:
            p.objectives = request.data["objectives"] or []
        p.save()
        record(request, "crm.plan.changed", category="data", module="crm", resource=p)
        return Response(plan_row(p))


def seg_row(s: Segment):
    return {"id": str(s.pk), "code": s.code, "name": s.name, "kind": s.kind, "purpose": s.purpose, "rules": s.rules, "match": s.match, "size": s.size,
            "computed_at": s.computed_at, "owner": _name(s.owner), "active": s.is_active}


class SegmentsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("crm.segment.view")
        return Response({"results": [seg_row(s) for s in Segment.objects.filter(organization=ctx.organization).select_related("owner")],
                         "fields": [{"key": k, "label": v[0], "type": v[1], "ops": core.OPS[v[1]]} for k, v in core.FIELDS.items()]})

    def post(self, request):
        ctx, d = self.authz, request.data
        ctx.require("crm.segment.manage")
        kind = d.get("kind") or "dynamic"
        if kind not in ("static", "dynamic") or not str(d.get("name") or "").strip():
            raise DomainError("Name the segment and choose static or dynamic.", code="validation_error")
        if kind == "dynamic":
            core.validate_rules(d.get("rules"))
        code = str(d.get("code") or d["name"]).upper().replace(" ", "-")[:20]
        if Segment.objects.filter(organization=ctx.organization, code=code).exists():
            raise DomainError("A segment with this code exists.", code="duplicate", status_code=409)
        s = Segment.objects.create(organization=ctx.organization, code=code, name=str(d["name"])[:150], kind=kind, purpose=str(d.get("purpose") or "")[:300],
                                   rules=d.get("rules") or [], match=d.get("match") or "all", owner=request.user)
        core.refresh_segment(ctx.organization, s)
        record(request, "crm.segment.created", category="data", module="crm", resource=s, new={"kind": kind, "rules": s.rules})
        return Response(seg_row(s), status=status.HTTP_201_CREATED)


class SegmentDetailView(FinView):
    def _get(self, pk):
        return core.get(Segment.objects.filter(organization=self.authz.organization), pk)

    def get(self, request, pk, action=None):
        ctx = self.authz
        ctx.require("crm.segment.view")
        s = self._get(pk)
        return _page(self, core.segment_queryset(ctx.organization, s).select_related("crm_health"), lambda c: cust_row(ctx, c))

    def post(self, request, pk, action=None):
        ctx = self.authz
        ctx.require("crm.segment.manage")
        s, d = self._get(pk), request.data
        if action == "refresh":
            return Response(seg_row(s) | {"size": core.refresh_segment(ctx.organization, s)})
        if action == "members":
            if s.kind != "static":
                raise DomainError("Dynamic segments are defined by their rules.", code="invalid_state", status_code=409)
            c = core.find_customer(d.get("customer"))
            if d.get("remove"):
                SegmentMember.objects.filter(segment=s, customer=c).delete()
            else:
                SegmentMember.objects.get_or_create(segment=s, customer=c, defaults={"added_by": request.user})
            core.refresh_segment(ctx.organization, s)
            return Response(seg_row(s))
        if action == "rules":
            core.validate_rules(d.get("rules"))
            s.rules, s.match = d["rules"], d.get("match") or s.match
            s.save(update_fields=["rules", "match", "updated_at"])
            core.refresh_segment(ctx.organization, s)
            record(request, "crm.segment.changed", category="data", module="crm", resource=s, new={"rules": s.rules})
            return Response(seg_row(s))
        raise DomainError("Unknown action.", code="not_found", status_code=404)


def ret_row(r: RetentionCase):
    return {"id": str(r.pk), "kind": r.kind, "customer": r.customer.customer_code if r.customer_id else None, "customer_id": str(r.customer_id) if r.customer_id else None,
            "account": r.account.external.legal_name if r.account_id else None, "reason": r.reason, "status": r.status, "offer": r.offer.name if r.offer_id else None,
            "outcome": r.outcome, "owner": _name(r.owner), "at": r.created_at}


class RetentionView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("crm.retention.view")
        org = ctx.organization
        qs = RetentionCase.objects.filter(organization=org).filter(ctx.scope("crm.retention.view").q(unit="org_unit", owner="owner")).select_related(
            "customer", "account__external", "offer", "owner")
        if st := request.query_params.get("status"):
            qs = qs.filter(status=st)
        if request.query_params.get("tab") == "suggestions":
            open_ids = RetentionCase.objects.filter(organization=org, status__in=["open", "contacted"]).values("customer_id")
            h = CustomerHealth.objects.filter(organization=org, lifecycle__in=["at_risk", "churned"]).exclude(customer_id__in=open_ids).select_related(
                "customer__user").order_by("-lifetime_value")
            return _page(self, h, lambda x: {"id": str(x.customer_id), "code": x.customer.customer_code, "name": x.customer.user.full_name, "lifecycle": x.lifecycle,
                                             "lifetime_value": x.lifetime_value, "last_activity_at": x.last_activity_at, "factors": x.factors,
                                             "suggested": "winback" if x.lifecycle == "churned" else "save"})
        done = RetentionCase.objects.filter(organization=org, status__in=["retained", "lost"])
        a = done.aggregate(ret=Count("pk", filter=Q(status="retained")), n=Count("pk"))
        resp = _page(self, qs, ret_row)
        resp.data["retained_rate_pct"] = round(a["ret"] * 100 / a["n"], 1) if a["n"] else None
        return resp


class RetentionDetailView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        rc = core.get(RetentionCase.objects.filter(organization=ctx.organization).select_related("customer", "account__external", "offer", "owner"), pk)
        return Response(ret_row(core.retention_step(request, ctx, rc, action, str(request.data.get("outcome") or ""))))


class FeedbackView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("crm.feedback.view")
        org = ctx.organization
        qs = Feedback.objects.filter(organization=org).select_related("customer", "account__external")
        for f in ("status", "sentiment", "source"):
            if v := request.query_params.get(f):
                qs = qs.filter(**{f: v})
        nps = Feedback.objects.filter(organization=org, source="nps", score__isnull=False)
        n = nps.count()
        prom, det = nps.filter(score__gte=9).count(), nps.filter(score__lte=6).count()
        csat = Feedback.objects.filter(organization=org, source="csat").aggregate(a=Avg("score"))["a"]
        from apps.orders.models import OrderReview

        since = timezone.now() - timedelta(days=90)
        rv = OrderReview.objects.filter(created_at__gte=since).aggregate(n=Count("pk"), a=Avg("rating"), low=Count("pk", filter=Q(rating__lte=2)))
        resp = _page(self, qs, lambda f: {"id": str(f.pk), "source": f.source, "score": f.score, "comment": f.comment, "topics": f.topics, "sentiment": f.sentiment,
                                          "customer": f.customer.customer_code if f.customer_id else None, "customer_id": str(f.customer_id) if f.customer_id else None,
                                          "account": f.account.external.legal_name if f.account_id else None, "status": f.status, "response": f.response,
                                          "ticket": f.routed_ticket, "at": f.created_at})
        resp.data["summary"] = {"nps": round((prom - det) * 100 / n) if n else None, "nps_responses": n, "csat_avg": round(float(csat), 2) if csat else None,
                                "app_reviews_90d": {"count": rv["n"], "avg": round(float(rv["a"]), 2) if rv["a"] else None, "low": rv["low"]},
                                "note": "NPS = % promoters (9–10) − % detractors (0–6). App ratings come from order reviews."}
        return resp


class FeedbackDetailView(FinView):
    def patch(self, request, pk):
        ctx = self.authz
        ctx.require("crm.feedback.manage")
        f = core.get(Feedback.objects.filter(organization=ctx.organization), pk)
        if st := request.data.get("status"):
            if st not in ("reviewed", "actioned", "closed"):
                raise DomainError("Unknown status.", code="validation_error")
            f.status = st
        if "response" in request.data:
            f.response = str(request.data["response"] or "")[:5000]
        f.save()
        record(request, "crm.feedback.changed", category="data", module="crm", resource=f, new={"status": f.status})
        return Response({"id": str(f.pk), "status": f.status})


class PrivacyView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("crm.consent.view")
        qs = PrivacyRequest.objects.filter(organization=ctx.organization).select_related("customer", "handled_by")
        if st := request.query_params.get("status"):
            qs = qs.filter(status=st)
        today = timezone.localdate()
        resp = _page(self, qs, lambda p: {"id": str(p.pk), "number": p.number, "customer": p.customer.customer_code, "customer_id": str(p.customer_id),
                                          "kind": p.kind, "status": p.status, "due_on": p.due_on, "overdue": p.status not in ("completed", "rejected") and p.due_on < today,
                                          "resolution": p.resolution, "handled_by": _name(p.handled_by), "details": p.details})
        latest = {}
        for cid, purpose, g in ConsentRecord.objects.filter(organization=ctx.organization).order_by("created_at").values_list("customer_id", "purpose", "granted"):
            latest[(cid, purpose)] = g
        by = {}
        for (_, purpose), g in latest.items():
            by.setdefault(purpose, {"granted": 0, "withdrawn": 0})["granted" if g else "withdrawn"] += 1
        resp.data["consent_summary"] = [{"purpose": k, "label": dict(ConsentRecord.PURPOSES)[k], **v} for k, v in by.items()]
        return resp


class PrivacyDetailView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        pr = core.get(PrivacyRequest.objects.filter(organization=ctx.organization).select_related("customer"), pk)
        pr = core.privacy_step(request, ctx, pr, action, str(request.data.get("resolution") or ""))
        return Response({"id": str(pr.pk), "status": pr.status})


class QualityView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("crm.quality.view")
        st = request.query_params.get("status") or "open"
        dups = DuplicateCandidate.objects.filter(organization=ctx.organization, status=st).select_related("primary__user", "secondary__user")[:200]
        mask = not ctx.has("crm.contact_info.view")
        side = lambda c: {"id": str(c.pk), "code": c.customer_code, "name": c.user.full_name, **core.contact(ctx, c.user), "joined": c.user.created_at}  # noqa: E731
        return Response({**core.data_quality(ctx.organization), "masked": mask,
                         "duplicates": [{"id": str(x.pk), "primary": side(x.primary), "secondary": side(x.secondary), "reasons": x.reasons, "confidence": x.confidence,
                                         "status": x.status, "approval_id": str(x.approval_id) if x.approval_id else None} for x in dups]})

    def post(self, request, pk=None, action=None):
        ctx = self.authz
        ctx.require("crm.quality.manage")
        if pk is None:
            return Response({"found": core.detect_duplicates(ctx.organization)})
        cand = core.get(DuplicateCandidate.objects.filter(organization=ctx.organization), pk)
        if action == "merge":
            c = core.request_merge(request, ctx, cand, str(request.data.get("note") or ""))
            return Response({"id": str(c.pk), "status": c.status, "approvalId": str(c.approval_id)})
        if action == "not-duplicate":
            cand.status, cand.reviewed_by, cand.note = "not_duplicate", request.user, str(request.data.get("note") or "")[:300]
            cand.save()
            record(request, "crm.duplicate.dismissed", category="data", module="crm", resource=cand)
            return Response({"id": str(cand.pk), "status": cand.status})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class AnalyticsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("crm.analytics.view")
        org = ctx.organization
        h = CustomerHealth.objects.filter(organization=org)
        scored = h.exclude(lifecycle="prospect")
        n = scored.count()
        churned = scored.filter(lifecycle="churned").count()
        ret = RetentionCase.objects.filter(organization=org)
        return Response({"lifecycle": list(h.values("lifecycle").annotate(n=Count("pk")).order_by("-n")),
                         "bands": list(h.values("band").annotate(n=Count("pk")).order_by("-n")),
                         "churn_pct": round(churned * 100 / n, 1) if n else None,
                         "avg_health": h.aggregate(a=Avg("score"))["a"],
                         "ltv": {"total": h.aggregate(v=Sum("lifetime_value"))["v"] or core.ZERO, "avg": h.exclude(orders_count=0).aggregate(v=Avg("lifetime_value"))["v"]},
                         "retention": list(ret.values("kind", "status").annotate(n=Count("pk")).order_by("kind")),
                         "segments": [{"name": s.name, "size": s.size, "kind": s.kind} for s in Segment.objects.filter(organization=org, is_active=True)],
                         "interactions_30d": list(Interaction.objects.filter(organization=org, occurred_at__gte=timezone.now() - timedelta(days=30))
                                                  .values("channel").annotate(n=Count("pk")).order_by("-n")),
                         "friction": friction(org),
                         "score_definition": core.SCORE_DEFINITION,
                         "note": "Health and lifecycle are recomputed nightly (or on demand) from orders, bookings, support and reviews; blank means no data."})


class SettingsView(FinView):
    FIELDS = ("new_days", "at_risk_days", "churned_days", "loyal_orders", "export_max_rows", "privacy_due_days")

    def get(self, request):
        ctx = self.authz
        ctx.require("crm.settings.view")
        p = core.policy(ctx.organization)
        return Response({f: getattr(p, f) for f in self.FIELDS})

    def patch(self, request):
        ctx = self.authz
        ctx.require("crm.settings.configure")
        p = core.policy(ctx.organization)
        old = {f: getattr(p, f) for f in self.FIELDS}
        for f in self.FIELDS:
            if f in request.data:
                setattr(p, f, max(1, int(request.data[f] or 1)))
        if p.at_risk_days >= p.churned_days:
            raise DomainError("“At risk” must come before “churned”.", code="validation_error")
        if p.export_max_rows > 50000:
            raise DomainError("Exports are capped at 50,000 rows.", code="validation_error")
        p.save()
        record(request, "crm.settings.changed", category="configuration", module="crm", old=old, new={f: getattr(p, f) for f in self.FIELDS})
        return Response({f: getattr(p, f) for f in self.FIELDS})


class JobsView(FinView):
    def post(self, request):
        ctx = self.authz
        ctx.require("crm.lifecycle.configure")
        out = core.recompute(ctx.organization)
        out["duplicates"] = core.detect_duplicates(ctx.organization)
        for s in Segment.objects.filter(organization=ctx.organization, is_active=True, kind="dynamic"):
            core.refresh_segment(ctx.organization, s)
        record(request, "crm.recomputed", category="data", module="crm", new=out)
        return Response(out)



def friction(org) -> list[dict]:
    """Where customers struggle (last 30 days), read from the owning modules."""
    from apps.orders.models import Order, OrderReview, ReturnRequest
    from apps.payments.models import Payment
    from apps.support.models import SupportTicket

    since = timezone.now() - timedelta(days=30)
    repeat = SupportTicket.objects.filter(created_at__gte=since).values("customer_id").annotate(n=Count("pk")).filter(n__gte=2).count()
    no_order = core.customers().filter(created_at__gte=since).exclude(orders__isnull=False).count()
    return [{"key": "payment_failures", "label": "Failed payments", "count": Payment.objects.filter(created_at__gte=since, status="failed").count()},
            {"key": "cancellations", "label": "Cancelled orders", "count": Order.objects.filter(created_at__gte=since, status="cancelled").count()},
            {"key": "returns", "label": "Return requests", "count": ReturnRequest.objects.filter(created_at__gte=since).count()},
            {"key": "repeat_support", "label": "Customers contacting support 2+ times", "count": repeat},
            {"key": "registered_no_order", "label": "New sign-ups without an order", "count": no_order},
            {"key": "low_ratings", "label": "Order reviews rated 1-2", "count": OrderReview.objects.filter(
                created_at__gte=since, rating__lte=2).count()}]


class TasksView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("crm.activity.view")
        qs = CrmTask.objects.filter(organization=ctx.organization).select_related("owner", "customer", "account__external")
        if not ctx.scope("crm.activity.view").org_wide or request.query_params.get("mine"):
            qs = qs.filter(owner=ctx.user)
        st = request.query_params.get("status") or "open"
        qs = qs.filter(status=st)
        if d := request.query_params.get("days"):
            qs = qs.filter(due_at__lte=timezone.now() + timedelta(days=int(d)))
        return _page(self, qs, task_row)

    def post(self, request, pk=None, action=None):
        ctx = self.authz
        ctx.require("crm.activity.create")
        if pk is None:
            return Response(task_row(add_task(request, ctx, request.data)), status=status.HTTP_201_CREATED)
        t = core.get(CrmTask.objects.filter(organization=ctx.organization), pk)
        if t.owner_id != request.user.pk and not ctx.scope("crm.activity.view").org_wide:
            raise DomainError("Only the owner completes this task.", code="permission_denied", status_code=403)
        if action not in ("done", "cancel") or t.status != "open":
            raise DomainError("This task isn't open.", code="invalid_state", status_code=409)
        t.status, t.outcome, t.done_at = ("done" if action == "done" else "cancelled"), str(request.data.get("outcome") or "")[:300], timezone.now()
        t.save()
        record(request, f"crm.task.{t.status}", category="data", module="crm", resource=t)
        return Response(task_row(t))


class OwnersPickerView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("crm.account.edit")
        from apps.access.models import OSAccount

        rows = OSAccount.objects.filter(organization=ctx.organization, kind="employee", user__is_active=True).select_related("user").order_by("user__full_name")[:500]
        return Response({"results": [{"id": str(a.user_id), "name": a.user.full_name or a.user.email} for a in rows]})

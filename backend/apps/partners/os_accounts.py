"""
/api/v1/os/partners/accounts/* — Business OS oversight of every Click Partner App account.

The Business OS is where Click runs the partner network, so everything a partner does in the Partner App is visible
and controllable here, by OS login and permission (never by a partner's own login):

  partners.partner.view            the directory, each partner's 360 (profile, status history, documents, team,
                                   listings, reviews, support requests, pending changes)
  partners.verification.approve/   approve or reject a submitted verification; verify or reject a document
  partners.verification.reject
  partners.lifecycle.approve       activate, suspend, reactivate or close a partner (reason required; the partner is
                                   told, and suspension takes their listings off the Customer App)
  partners.partner.edit            connect a missing listing; list / unlist a hotel or events profile after inspection
  cx.ticket.view / cx.ticket.edit  read and answer partner support requests (partners.case.* also works)

External partner OS users (audience "partner") resolve to their own partner only, so this never shows them another
business. Bank details never appear (payout changes stay with the Approvals inbox and Finance). Every decision is
audited.
"""

from __future__ import annotations

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView, _page
from apps.support.models import SupportMessage, SupportTicket

from . import documents, listing, services
from .models import Partner, PartnerChangeRequest, PartnerDocument, PartnerMembership
from .notifications import notify_partner
from .support import OPEN, ticket_out
from .team import ROLE_LABELS, _last_sign_in, _mask

S = Partner.Status
LIFECYCLE = {  # OS action → (allowed from, to)
    "activate": ((S.VERIFIED, S.INACTIVE), S.ACTIVE),
    "suspend": ((S.VERIFIED, S.ACTIVE), S.SUSPENDED),
    "reactivate": ((S.SUSPENDED,), S.ACTIVE),
    "close": ((S.ACTIVE, S.SUSPENDED), S.INACTIVE),
}
TONE = {S.ACTIVE: "success", S.VERIFIED: "info", S.VERIFICATION_PENDING: "warning", S.SUSPENDED: "danger", S.REJECTED: "danger",
        S.INACTIVE: "neutral", S.DRAFT: "neutral", S.PROFILE_COMPLETED: "neutral"}


# --- scope ---------------------------------------------------------------------------------------------------------

def _partners(ctx, code: str = "partners.partner.view"):
    s = ctx.require(code)
    qs = Partner.objects.all()
    if s.org_wide:
        return qs
    if s.partner_ids:  # an external partner login: only their own business
        return qs.filter(pk__in=s.partner_ids)
    raise DomainError("You don’t have permission to do this.", code="permission_denied", status_code=403)


def _get(ctx, pk, code: str = "partners.partner.view", *, for_update: bool = False) -> Partner:
    qs = _partners(ctx, code)
    if for_update:
        qs = qs.select_for_update()
    p = qs.select_related("partner_type", "category").filter(pk=pk).first()
    if p is None:
        raise DomainError("Partner not found.", code="not_found", status_code=404)
    return p


def _any(ctx, *codes: str) -> str:
    for c in codes:
        if ctx.has(c):
            return c
    ctx.require(codes[0])  # raises the right error (permission / MFA)
    return codes[0]


# --- shapes --------------------------------------------------------------------------------------------------------

def _city(p: Partner) -> str:
    a = next((x for x in p.addresses.all() if x.is_primary), None)
    return a.city if a else ""


def row(p: Partner) -> dict:
    owner = next((m for m in p.memberships.all() if m.role == PartnerMembership.Role.OWNER), None)
    return {"id": str(p.pk), "code": p.partner_code or "", "name": p.business_name or "Unnamed business", "type": p.partner_type.name,
            "category": p.category.name, "city": _city(p), "status": p.status, "status_label": p.get_status_display(), "tone": TONE.get(p.status, "neutral"),
            "is_available": p.is_available, "owner": (owner.user.full_name if owner else "") or "", "created_at": p.created_at.isoformat(),
            "open_requests": getattr(p, "n_open", 0), "pending_documents": getattr(p, "n_docs", 0)}


def listing_state(p: Partner) -> list[dict]:
    """The customer-facing records this partner runs, and whether customers can see each one."""
    out: list[dict] = []
    for link in p.store_links.select_related("store"):
        st = link.store
        out.append({"kind": "store", "label": f"{st.get_store_type_display()} · {st.name}", "state": st.status,
                    "visible": st.status == "active", "hint": listing.draft_store_without_items(p) if st.status == "draft" else ""})
    for link in p.venue_links.select_related("venue"):
        out.append({"kind": "venue", "label": f"Venue · {link.venue.name}", "state": "listed", "visible": p.status in listing.OPERATING,
                    "hint": "Customers see it once shows are scheduled."})
    if hasattr(p, "pro"):
        out.append({"kind": "services", "label": "Services profile", "state": "listed" if p.status in listing.OPERATING else "hidden",
                    "visible": p.status in listing.OPERATING and p.is_available, "hint": "" if p.is_available else "Listed while the partner is online."})
    if hasattr(p, "hotel"):
        out.append({"kind": "hotel", "label": "Click. Hotels property", "state": "listed" if p.hotel.is_listed else "unlisted",
                    "visible": p.hotel.is_listed and p.status in listing.OPERATING, "can_list": True,
                    "hint": "" if p.hotel.is_listed else "Inspect rooms, rates and photos, then list it."})
    if hasattr(p, "event_provider"):
        ep = p.event_provider
        out.append({"kind": "events", "label": "Events profile", "state": "listed" if ep.is_listed else "unlisted",
                    "visible": ep.is_listed and p.status in listing.OPERATING, "can_list": True,
                    "hint": "" if ep.is_listed else "Review packages and prices, then list it."})
    for op in p.travel_operators.all():
        out.append({"kind": "operator", "label": f"Bus operator · {op.name}", "state": op.status, "visible": op.status == "active", "hint": ""})
    return out


def _team(p: Partner) -> list[dict]:
    ms = list(p.memberships.select_related("user"))
    seen = _last_sign_in([m.user for m in ms])
    return [{"id": str(m.pk), "name": m.user.full_name or "Invited member", "phone": _mask(m.user.phone or ""), "role": m.role,
             "role_label": ROLE_LABELS.get(m.role, (m.role, ""))[0], "is_active": m.is_active,
             "last_sign_in": seen.get(m.user.pk).isoformat() if seen.get(m.user.pk) else None} for m in ms]


def _reviews(p: Partner) -> dict:
    try:
        from .reviews import partner_reviews

        r = partner_reviews(p)
        return {"average": r.get("average"), "count": r.get("count", 0), "last_30_days": r.get("last_30_days")}
    except Exception:  # noqa: BLE001 — a partner type without reviews
        return {"average": None, "count": 0}


def detail(p: Partner, ctx) -> dict:
    prof = getattr(p, "profile", None)
    a = next((x for x in p.addresses.all() if x.is_primary), None)
    ver = p.verifications.order_by("-submitted_at").first()
    tickets = SupportTicket.objects.filter(partner=p).order_by("-created_at")[:20]
    changes = PartnerChangeRequest.objects.filter(partner=p).order_by("-created_at")[:10]
    allowed = [k for k, (frm, _) in LIFECYCLE.items() if p.status in frm]
    return {
        **row(p),
        "profile": {"contact_name": prof.contact_name if prof else "", "email": prof.email if prof else "", "description": prof.description if prof else "",
                    "business_phone": prof.business_phone if prof else "", "website": prof.website if prof else "", "logo_url": prof.logo_url if prof else ""},
        "address": ({"line": ", ".join(x for x in (a.line1, a.line2, a.landmark, a.city, a.state, a.postal_code) if x),
                     "service_area": a.service_area, "pinned": a.latitude is not None} if a else None),
        "verification": ({"status": ver.status, "status_label": ver.get_status_display(), "submitted_at": ver.submitted_at.isoformat(),
                          "reviewed_at": ver.reviewed_at.isoformat() if ver.reviewed_at else None, "note": ver.reviewer_note} if ver else None),
        "history": [{"from": e.from_status, "to": e.to_status, "note": e.note, "at": e.created_at.isoformat(),
                     "by": (e.actor.full_name if e.actor else "") or ""} for e in p.status_events.select_related("actor").order_by("-created_at")[:20]],
        "documents": [{**d, "id": str(doc.pk) if (doc := p.documents.filter(key=d["key"]).first()) else None} for d in documents.documents_state(p)],
        "team": _team(p),
        "listings": listing_state(p),
        "listing_connected": listing.is_connected(p),
        "reviews": _reviews(p),
        "support": [ticket_out(t) for t in tickets],
        "changes": [{"id": str(c.pk), "kind": c.get_kind_display(), "status": c.status, "status_label": c.get_status_display(),
                     "at": c.created_at.isoformat()} for c in changes],
        "can": {
            "verify": p.status == S.VERIFICATION_PENDING and ctx.has("partners.verification.approve"),
            "reject": p.status == S.VERIFICATION_PENDING and ctx.has("partners.verification.reject"),
            "documents": ctx.has("partners.verification.approve"),
            "lifecycle": allowed if ctx.has("partners.lifecycle.approve") else [],
            "connect": ctx.has("partners.partner.edit") and p.status in listing.OPERATING and not listing.is_connected(p),
            "list": ctx.has("partners.partner.edit"),
            "support": ctx.has("cx.ticket.edit") or ctx.has("partners.case.manage"),
        },
    }


def _audit(request, action: str, p: Partner, **meta) -> None:
    record(request, f"partners.account.{action}", category="admin", module="partners", resource=p, resource_type="partner",
           resource_id=str(p.pk), resource_label=p.business_name or p.partner_code or "", metadata=meta)


# --- views ---------------------------------------------------------------------------------------------------------

class AccountsView(FinView):
    def get(self, request):
        ctx = self.authz
        qs = _partners(ctx).select_related("partner_type", "category").prefetch_related("addresses", "memberships__user").annotate(
            n_open=Count("support_tickets", filter=Q(support_tickets__status__in=OPEN), distinct=True),
            n_docs=Count("documents", filter=Q(documents__status=PartnerDocument.Status.PENDING), distinct=True))
        st, q, kind = request.query_params.get("status"), (request.query_params.get("q") or "").strip(), request.query_params.get("type")
        if st == "attention":
            qs = qs.filter(Q(status=S.VERIFICATION_PENDING) | Q(n_docs__gt=0) | Q(n_open__gt=0))
        elif st:
            qs = qs.filter(status=st)
        if kind:
            qs = qs.filter(partner_type__slug=kind)
        if q:
            qs = qs.filter(Q(business_name__icontains=q) | Q(partner_code__icontains=q) | Q(addresses__city__icontains=q)
                           | Q(memberships__user__phone__endswith=q[-10:])).distinct()
        return _page(self, qs.order_by("-created_at"), row)


class SummaryView(FinView):
    def get(self, request):
        ctx = self.authz
        qs = _partners(ctx)
        by = dict(qs.values_list("status").annotate(n=Count("pk")))
        return Response({
            "total": sum(by.values()),
            "by_status": [{"status": s, "label": s.label, "n": by.get(s.value, 0), "tone": TONE.get(s, "neutral")} for s in S],
            "pending_verification": by.get(S.VERIFICATION_PENDING, 0),
            "pending_documents": PartnerDocument.objects.filter(partner__in=qs, status=PartnerDocument.Status.PENDING).count(),
            "open_support": SupportTicket.objects.filter(partner__in=qs, status__in=OPEN).count(),
            "pending_changes": PartnerChangeRequest.objects.filter(partner__in=qs, status=PartnerChangeRequest.Status.PENDING).count(),
            "online_now": qs.filter(status__in=listing.OPERATING, is_available=True).count(),
            "types": list(qs.values("partner_type__slug", "partner_type__name").annotate(n=Count("pk")).order_by("-n")),
        })


class AccountDetailView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        return Response(detail(_get(ctx, pk), ctx))

    def post(self, request, pk, action):
        ctx, data = self.authz, request.data
        note = str(data.get("note") or data.get("reason") or "").strip()[:255]
        if action in ("approve", "reject"):
            p = _get(ctx, pk, f"partners.verification.{action}")
            if action == "reject" and not note:
                raise DomainError("Tell the partner what to fix.", code="reason_required")
            services.review_verification(p, approve=action == "approve", reviewer=request.user, note=note)
            _audit(request, f"verification_{action}", p, note=note)
        elif action in LIFECYCLE:
            frm, to = LIFECYCLE[action]
            with transaction.atomic():
                p = _get(ctx, pk, "partners.lifecycle.approve", for_update=True)
                if p.status not in frm:
                    raise DomainError(f"A {p.get_status_display().lower()} partner can’t be moved to {S(to).label.lower()}.", code="invalid_status_transition")
                if action in ("suspend", "close") and not note:
                    raise DomainError("A reason is required; the partner sees it.", code="reason_required")
                services.transition(p, to, actor=request.user, note=note or f"{action.title()}d by Click")
                if to in listing.STOPPED:
                    listing.close_for_customers(p)
            _audit(request, action, p, note=note)
        elif action == "connect":
            p = _get(ctx, pk, "partners.partner.edit")
            if p.status not in listing.OPERATING:
                raise DomainError("Only verified or active partners can be connected.", code="not_operating")
            outcome = listing.connect(p)
            _audit(request, "connect", p, outcome=outcome)
        elif action in ("list", "unlist"):
            p = _get(ctx, pk, "partners.partner.edit")
            kind, on = data.get("kind"), action == "list"
            target = p.hotel if kind == "hotel" and hasattr(p, "hotel") else p.event_provider if kind == "events" and hasattr(p, "event_provider") else None
            if target is None:
                raise DomainError("This partner has no such listing.", code="not_found", status_code=404)
            if on and p.status not in listing.OPERATING:
                raise DomainError("Only verified or active partners can be listed.", code="not_operating")
            target.is_listed = on
            target.save(update_fields=["is_listed", "updated_at"])
            label = "Click. Hotels property" if kind == "hotel" else "Events profile"
            notify_partner(p, "account", f"Your {label} is {'now listed for customers' if on else 'no longer listed'}", note, "/")
            _audit(request, action, p, kind=kind, note=note)
        elif action == "document":
            p = _get(ctx, pk, "partners.verification.approve")
            doc = p.documents.filter(pk=data.get("document_id")).first()
            if doc is None:
                raise DomainError("Document not found.", code="not_found", status_code=404)
            approve = bool(data.get("approve"))
            if not approve and not note:
                raise DomainError("Tell the partner what’s wrong with it.", code="reason_required")
            documents.review(doc, approve, note)
            _audit(request, "document_verified" if approve else "document_rejected", p, key=doc.key, note=note)
        else:
            raise DomainError("Unknown action.", code="unknown_action", status_code=404)
        p.refresh_from_db()
        return Response(detail(p, ctx))


# --- partner support requests ------------------------------------------------------------------------------------

def _tickets(ctx, write: bool = False):
    code = _any(ctx, *(("cx.ticket.edit", "partners.case.manage") if write else ("cx.ticket.view", "partners.case.view", "cx.ticket.edit")))
    s = ctx.scope(code)
    qs = SupportTicket.objects.filter(partner__isnull=False).select_related("partner")
    return qs if s.org_wide else qs.filter(partner_id__in=s.partner_ids) if s.partner_ids else qs.none()


def _ticket_row(t: SupportTicket, messages: bool = False) -> dict:
    out = ticket_out(t, messages=messages)
    out.update({"partner_id": str(t.partner_id), "partner": t.partner.business_name or t.partner.partner_code or "", "priority": t.priority})
    if messages:
        out["messages"] = [{**m, "from": "partner" if m["from"] == "you" else "support"} for m in out["messages"]]
    return out


class SupportListView(FinView):
    def get(self, request):
        qs = _tickets(self.authz)
        st = request.query_params.get("status", "open")
        qs = qs.filter(status__in=OPEN) if st == "open" else qs if st == "all" else qs.filter(status=st)
        return _page(self, qs.order_by("-updated_at"), _ticket_row)


class SupportDetailView(FinView):
    def get(self, request, pk):
        t = _tickets(self.authz).filter(pk=pk).first()
        if t is None:
            raise DomainError("Request not found.", code="not_found", status_code=404)
        return Response(_ticket_row(t, messages=True))

    def post(self, request, pk):
        t = _tickets(self.authz, write=True).filter(pk=pk).first()
        if t is None:
            raise DomainError("Request not found.", code="not_found", status_code=404)
        body, resolve = str(request.data.get("body") or "").strip(), bool(request.data.get("resolve"))
        if not body and not resolve:
            raise DomainError("Write a reply.", code="body_required")
        if t.status == SupportTicket.Status.CLOSED:
            raise DomainError("This request is closed.", code="closed")
        with transaction.atomic():
            if body:
                SupportMessage.objects.create(ticket=t, sender=SupportMessage.Sender.SUPPORT, body=body[:4000])
            t.status = SupportTicket.Status.RESOLVED if resolve else SupportTicket.Status.AWAITING_CUSTOMER
            fields = ["status", "updated_at"]
            if resolve and hasattr(t, "resolved_at"):
                t.resolved_at = timezone.now()
                fields.append("resolved_at")
            t.save(update_fields=fields)
        if resolve and not body:  # a written reply already notifies the partner (SupportMessage.save)
            notify_partner(t.partner, "account", f"Click. Partner support resolved {t.reference}", "", f"/help/requests/{t.pk}")
        record(request, "partners.support.reply", category="admin", module="partners", resource=t, resource_type="support_ticket",
               resource_id=str(t.pk), resource_label=t.reference, metadata={"resolve": resolve})
        return Response(_ticket_row(t, messages=True))

"""
Partner team: owners add managers and staff who sign in to the Click Partner App with their own phone number.

Access is decided on the server, per route and per method, and is closed by default:

* Only the owner can use a partner route that doesn't say otherwise (payments, payout account, wallet, documents,
  profile, settings changes, onboarding, closing the business).
* A route opts in with `member_route(view, read=..., write=...)`; managers and staff then reach it through the same
  `owned_partner()` lookup every partner view already uses, so no view needs its own check.
* Managers run the business day to day (menu, products, prices, offers, Buzz, insights, staff). Staff handle the
  work in front of them (orders, bookings, check-in, deliveries, housekeeping, stock counts).

Team members never get Click Business OS access: that is granted only through apps.access, never by a membership.
"""

from __future__ import annotations

import contextvars

from django.db import transaction
from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied

from apps.core.api.exceptions import ConflictError, DomainError

from .models import Partner, PartnerMembership

OWNER, MANAGER, STAFF = PartnerMembership.Role.OWNER, PartnerMembership.Role.MANAGER, PartnerMembership.Role.STAFF
LEVEL = {STAFF: 1, MANAGER: 2, OWNER: 3}
ROLE_LABELS = {
    OWNER: ("Owner", "Everything, including payouts, documents and the team."),
    MANAGER: ("Manager", "Runs the business: offerings, prices, offers, Buzz, insights and staff. No payouts or documents."),
    STAFF: ("Staff", "Handles orders, bookings, check-in and stock. Can’t change prices, offers or settings."),
}
MAX_MEMBERS = 50

# The membership a member route admitted for this request (None = owners only). Reset for every request.
_member: contextvars.ContextVar[PartnerMembership | None] = contextvars.ContextVar("partner_member", default=None)


def admitted_member() -> PartnerMembership | None:
    return _member.get()


class ResetMemberMiddleware:
    """Worker threads serve many requests; a member admitted for one must never carry over to the next."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _member.set(None)
        try:
            return self.get_response(request)
        finally:
            _member.reset(token)


def membership_of(user) -> PartnerMembership | None:
    """The user's active membership of an onboarded or onboarding partner (owner first)."""
    if not getattr(user, "is_authenticated", False):
        return None
    rows = list(PartnerMembership.objects.select_related("partner").filter(user=user, is_active=True))
    rows.sort(key=lambda m: -LEVEL.get(m.role, 0))
    return rows[0] if rows else None


def _role_gate(read: str, write: str):
    class PartnerRoleAccess(permissions.BasePermission):
        message = "Your role in this business doesn’t allow this. Ask the owner."

        def has_permission(self, request, view):
            m = membership_of(request.user)
            if m is None or m.role == OWNER:
                return True  # owners, and people without a business (the view answers "not found")
            need = read if request.method in permissions.SAFE_METHODS else write
            if LEVEL.get(m.role, 0) < LEVEL[need]:
                raise PermissionDenied(self.message, code="role_not_allowed")
            if m.partner.status == Partner.Status.SUSPENDED and request.method not in permissions.SAFE_METHODS:
                raise PermissionDenied("This business is suspended. Only the owner can contact Click about it.", code="partner_suspended")
            _member.set(m)
            return True

    return PartnerRoleAccess


def member_route(view_fn, *, read: str = STAFF, write: str = MANAGER):
    """Open a partner route (made by `View.as_view()`) to managers / staff at these levels."""
    cls = view_fn.cls
    return cls.as_view(**view_fn.initkwargs, permission_classes=[*cls.permission_classes, _role_gate(read, write)])


# --- the team itself -------------------------------------------------------------------------------------------

def _mask(phone: str) -> str:
    return f"{phone[:3]} ••••• {phone[-5:]}" if phone and len(phone) > 8 else phone


def _last_sign_in(users) -> dict:
    """Phone sign-in doesn't touch Django's last_login, so use whichever is newer: that or the last verified code."""
    from django.db.models import Max

    from apps.identity.models import ExternalIdentity

    seen = dict(ExternalIdentity.objects.filter(user__in=[u.pk for u in users]).values("user").annotate(at=Max("last_verified_at"))
                .values_list("user", "at"))
    return {u.pk: max([t for t in (u.last_login, seen.get(u.pk)) if t], default=None) for u in users}


def member_out(m: PartnerMembership, *, viewer: PartnerMembership | None, last_seen=None) -> dict:
    u = m.user
    label, hint = ROLE_LABELS.get(m.role, (m.role, ""))
    can_manage = viewer is not None and m.role != OWNER and m.pk != viewer.pk and LEVEL[viewer.role] > LEVEL[m.role]
    return {
        "id": str(m.pk), "name": u.full_name or "Invited member", "phone": u.phone if viewer and viewer.role == OWNER else _mask(u.phone or ""),
        "role": m.role, "role_label": label, "role_hint": hint, "is_active": m.is_active, "is_you": viewer is not None and m.pk == viewer.pk,
        "joined_at": m.created_at.isoformat(), "last_sign_in": last_seen.isoformat() if last_seen else (u.last_login.isoformat() if u.last_login else None),
        "can_manage": can_manage,
    }


def viewer_membership(partner: Partner, user) -> PartnerMembership:
    m = PartnerMembership.objects.filter(partner=partner, user=user, is_active=True).first()
    if m is None:
        raise DomainError("You’re not part of this business.", code="not_a_member", status_code=403)
    return m


def team_view(partner: Partner, user) -> dict:
    viewer = viewer_membership(partner, user)
    rows = PartnerMembership.objects.select_related("user").filter(partner=partner)
    members = sorted(rows, key=lambda m: (-LEVEL.get(m.role, 0), not m.is_active, m.created_at))
    assignable = [r for r in (MANAGER, STAFF) if LEVEL[viewer.role] > LEVEL[r]]
    seen = _last_sign_in([m.user for m in members])
    return {
        "members": [member_out(m, viewer=viewer, last_seen=seen.get(m.user_id)) for m in members],
        "roles": [{"key": k, "label": v[0], "hint": v[1]} for k, v in ROLE_LABELS.items()],
        "can_invite": bool(assignable), "assignable_roles": assignable, "limit": MAX_MEMBERS,
    }


def _check_assign(viewer: PartnerMembership, role: str) -> None:
    if role not in (MANAGER, STAFF):
        raise DomainError("Choose Manager or Staff.", code="invalid_role")
    if LEVEL[viewer.role] <= LEVEL[role]:
        raise PermissionDenied("Only the owner can add or change managers.", code="role_not_allowed")


@transaction.atomic
def invite(partner: Partner, user, *, phone: str, name: str, role: str, request=None) -> dict:
    from apps.users.models import User
    from apps.users.phone_cleanup import parse_indian_mobile

    from .notifications import notify_partner

    viewer = viewer_membership(partner, user)
    _check_assign(viewer, role)
    e164 = parse_indian_mobile(phone or "")
    if not e164:
        raise DomainError("Enter a 10-digit Indian mobile number.", code="invalid_phone", details={"field": "phone"})
    name = (name or "").strip()[:150]
    if not name:
        raise DomainError("Enter their name.", code="name_required", details={"field": "name"})
    if PartnerMembership.objects.filter(partner=partner).count() >= MAX_MEMBERS:
        raise ConflictError(f"A business can have up to {MAX_MEMBERS} team members.", code="team_full")
    member_user = User.objects.select_for_update().filter(phone=e164).first()
    if member_user is None:
        member_user = User.objects.create_phone_user(e164, full_name=name)
    elif not member_user.is_active:
        raise ConflictError("This number can’t be added. Ask them to contact Click support.", code="user_inactive")
    existing = PartnerMembership.objects.filter(user=member_user).exclude(partner=partner, is_active=False).first()
    if existing is not None:
        same = existing.partner_id == partner.pk
        raise ConflictError("This number is already in your team." if same else
                            "This number already runs or works for another business on Click.", code="already_member")
    m, _ = PartnerMembership.objects.update_or_create(partner=partner, user=member_user, defaults={"role": role, "is_active": True})
    if not member_user.full_name:
        member_user.full_name = name
        member_user.save(update_fields=["full_name"])
    _audit(request, "partner.team.invite", partner, user, m)
    notify_partner(partner, "account", f"{name} joined your team",
                   f"{ROLE_LABELS[role][0]} · they sign in to Click Partner with {_mask(e164)}.", "/team")
    return member_out(m, viewer=viewer)


def _target(partner: Partner, viewer: PartnerMembership, pk) -> PartnerMembership:
    m = PartnerMembership.objects.select_related("user").filter(partner=partner, pk=pk).first()
    if m is None:
        raise DomainError("This team member wasn’t found.", code="member_not_found", status_code=404)
    if m.role == OWNER or m.pk == viewer.pk or LEVEL[viewer.role] <= LEVEL[m.role]:
        raise PermissionDenied("You can’t change this team member.", code="role_not_allowed")
    return m


@transaction.atomic
def update(partner: Partner, user, pk, *, role: str | None = None, is_active: bool | None = None, request=None) -> dict:
    viewer = viewer_membership(partner, user)
    m = _target(partner, viewer, pk)
    if role is not None and role != m.role:
        _check_assign(viewer, role)
        m.role = role
    if is_active is not None:
        m.is_active = bool(is_active)
    m.save(update_fields=["role", "is_active", "updated_at"])
    _audit(request, "partner.team.update", partner, user, m)
    return member_out(m, viewer=viewer)


@transaction.atomic
def remove(partner: Partner, user, pk, *, request=None) -> None:
    viewer = viewer_membership(partner, user)
    m = _target(partner, viewer, pk)
    _audit(request, "partner.team.remove", partner, user, m)
    m.delete()


def _audit(request, action, partner, actor, m) -> None:
    try:
        from apps.audit.services import record

        record(request, action, category="access", actor=actor, module="partner_team", resource=partner,
               metadata={"member": str(m.user_id), "role": m.role, "is_active": m.is_active})
    except Exception:  # noqa: BLE001 — the team change stands even if the audit sink is down; it logs its own errors
        import logging

        logging.getLogger("click.partner").exception("team audit failed")

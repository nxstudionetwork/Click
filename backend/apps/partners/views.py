"""
/api/v1/partner/* — the Click Partner App surface.

Every view resolves the partner from request.user; no URL or body ever names
a partner, so Partner A cannot address Partner B's data.
"""

from django.db.models import Prefetch
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .models import PartnerCategory, PartnerType
from .serializers import (
    ChooseCategorySerializer, LocationSerializer, PartnerSerializer, PartnerTypeSerializer, ProfileSerializer,
)


class PartnerCatalogView(APIView):
    """Partner types and categories with their onboarding configuration (public reference data)."""

    authentication_classes: list = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        types = PartnerType.objects.filter(is_active=True).prefetch_related(
            Prefetch("categories", queryset=PartnerCategory.objects.select_related("partner_type").order_by("sort_order", "name"))
        )
        response = Response({"types": PartnerTypeSerializer(types, many=True).data})
        response["Cache-Control"] = "public, max-age=300"
        return response


class PartnerView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def partner_response(self, partner):
        from .team import LEVEL, ROLE_LABELS, membership_of

        data = PartnerSerializer(partner, context={"request": self.request}).data if partner else None
        m = membership_of(self.request.user) if partner else None
        membership = None
        if m is not None and m.partner_id == partner.pk:
            membership = {"role": m.role, "label": ROLE_LABELS[m.role][0], "level": LEVEL[m.role]}
        from . import legal

        return Response({"partner": data, "onboardingStep": services.onboarding_step(partner), "membership": membership,
                         "legal": legal.state(partner)})


class PartnerMeView(PartnerView):
    def get(self, request):
        return self.partner_response(services.owned_partner(request.user))


class OnboardingView(PartnerView):
    throttle_scope = "partner_onboarding"


class ChooseCategoryView(OnboardingView):
    def post(self, request):
        s = ChooseCategorySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        partner = services.choose_category(request.user, s.validated_data["partner_type"], s.validated_data["category"])
        return self.partner_response(partner)


class ProfileView(OnboardingView):
    def patch(self, request):
        s = ProfileSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return self.partner_response(services.save_profile(request.user, s.validated_data))


class LocationView(OnboardingView):
    def patch(self, request):
        s = LocationSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return self.partner_response(services.save_location(request.user, s.validated_data))


class SubmitView(OnboardingView):
    def post(self, request):
        """Creating the Partner ID is when the business enters the contract: the Partner Terms and Privacy Notice must
        be accepted here (recorded with time and IP), unless this exact version was accepted already."""
        from apps.core.api.exceptions import DomainError

        from . import legal

        current = services.owned_partner(request.user)
        accepted = bool(isinstance(request.data, dict) and request.data.get("accept_terms") is True)
        if current is not None and not current.is_onboarded and not accepted and not legal.state(current)["accepted"]:
            raise DomainError("Accept the Click Partner Terms and Privacy Notice to continue.", code="terms_required",
                              details={"fields": {"acceptTerms": ["Required."]}})
        partner = services.submit(request.user)
        if accepted and partner is not None:
            legal.accept(partner, request.user, request)
        return self.partner_response(partner)


# --- Partner Home / operations ---------------------------------------------------------------------------------
# Every view resolves the partner from request.user (require_owned_partner) and only reads that partner's links.

from django.conf import settings  # noqa: E402
from rest_framework import serializers  # noqa: E402

from apps.core.api.exceptions import DomainError  # noqa: E402

from . import notifications as partner_notifications  # noqa: E402
from . import workspace  # noqa: E402
from .models import PartnerNotification  # noqa: E402


def _onboarded_partner(request):
    partner = services.require_owned_partner(request.user)
    if not partner.is_onboarded:
        raise DomainError("Finish setting up your Partner profile first.", code="onboarding_incomplete", status_code=409)
    return partner


class HomeView(APIView):
    """GET /partner/home: the whole operations dashboard in one request (sections fail independently)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(workspace.build_home(_onboarded_partner(request)))


class AvailabilitySerializer(serializers.Serializer):
    available = serializers.BooleanField()


class AvailabilityView(PartnerView):
    """POST /partner/availability {available}: persisted, audited, and applied to the customer-facing records."""

    throttle_scope = "partner_onboarding"

    def post(self, request):
        _onboarded_partner(request)
        s = AvailabilitySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        partner = workspace.set_availability(request.user, s.validated_data["available"])
        return Response({**self.partner_response(partner).data,
                         "availability": workspace.availability_state(partner, workspace.provider_for(partner))})


class WorkView(APIView):
    """GET /partner/work?view=: the Work page list for the partner's workspace."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(workspace.build_work(_onboarded_partner(request), request.query_params.get("view", "")[:30]))


class WorkActionView(APIView):
    """POST /partner/work/<kind>/<id>/<action> {reason?}: the server checks ownership and the transition itself."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "partner_onboarding"

    def post(self, request, kind, pk, action):
        partner = _onboarded_partner(request)
        payload = request.data if isinstance(request.data, dict) else {}
        return Response(workspace.perform(partner, kind, str(pk), action, payload, request.user))


class EarningsView(APIView):
    """GET /partner/earnings?days=7|30: daily totals and recent completed work."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        days = 30 if request.query_params.get("days") == "30" else 7
        return Response(workspace.build_earnings(_onboarded_partner(request), days))


class NotificationListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        partner = services.require_owned_partner(request.user)
        items = partner.notifications.all()[:50]
        return Response({
            "unread": partner_notifications.unread_count(partner),
            "results": [{"id": str(n.id), "category": n.category, "title": n.title, "body": n.body, "link_path": n.link_path,
                         "read": n.read_at is not None, "created_at": n.created_at.isoformat()} for n in items],
        })


class NotificationReadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk=None):
        partner = services.require_owned_partner(request.user)
        if pk is not None and not partner.notifications.filter(pk=pk).exists():
            raise DomainError("Notification not found.", code="not_found", status_code=404)
        partner_notifications.mark_read(partner, pk)
        return Response({"unread": partner_notifications.unread_count(partner)})


class DevPartnerLoginView(APIView):
    """
    DEVELOPMENT ONLY (404 unless DEBUG and CLICK_DEV_LOGIN): GET lists the seeded test partners, POST {code} signs in
    as one of them. Lets every category's Home be tested without real SMS. Never present in production.
    """

    authentication_classes: list = []
    permission_classes = [permissions.AllowAny]
    throttle_scope = "auth_session"

    def _partners(self):
        if not (settings.DEBUG and settings.CLICK_DEV_LOGIN_ENABLED):
            raise DomainError("Not found.", code="not_found", status_code=404)
        from devseed.partners import TEST_PARTNER_EMAIL_DOMAIN

        from .models import Partner

        return (Partner.objects.filter(memberships__user__email__endswith=TEST_PARTNER_EMAIL_DOMAIN, memberships__role="owner",
                                       partner_code__isnull=False)
                .select_related("category").order_by("partner_code"))

    def get(self, request):
        return Response({"enabled": True, "partners": [
            {"code": p.partner_code, "name": p.business_name, "category": p.category.name} for p in self._partners()]})

    def post(self, request):
        from apps.users.views import _session_response

        partner = self._partners().filter(partner_code=str(request.data.get("code", ""))).first()
        if partner is None:
            raise DomainError("Test partner not found. Run `python manage.py seed_dev_data`.", code="dev_partner_missing", status_code=409)
        user = partner.memberships.get(role="owner").user
        return _session_response(user)


class DocumentsView(PartnerView):
    """GET /partner/documents: what this partner type needs and each document's state. POST {key, number, expiresOn}."""

    throttle_scope = "partner_onboarding"

    def get(self, request):
        from .documents import blocking_reason, documents_state

        partner = services.require_owned_partner(request.user)
        return Response({"documents": documents_state(partner), "blocked_reason": blocking_reason(partner)})

    def post(self, request):
        from .documents import blocking_reason, documents_state, submit

        partner = services.require_owned_partner(request.user)
        submit(partner, request.data if isinstance(request.data, dict) else {})
        return Response({"documents": documents_state(partner), "blocked_reason": blocking_reason(partner)}, status=201)


# --- Account: profile (inspected edits), payments, wallet, settings, status & activity -----------------------------

class AccountView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "partner_onboarding"

    @staticmethod
    def body(request) -> dict:
        return request.data if isinstance(request.data, dict) else {}


class ProfileAccountView(AccountView):
    """GET /partner/profile: live profile, pending inspection, completion. POST: submit an edit for Click inspection."""

    def get(self, request):
        from .account import profile_view

        return Response(profile_view(_onboarded_partner(request)))

    def post(self, request):
        from .account import profile_view, submit_profile_change

        partner = _onboarded_partner(request)
        submit_profile_change(partner, request.user, self.body(request))
        return Response(profile_view(partner), status=201)


class ChangeWithdrawView(AccountView):
    """DELETE /partner/changes/<id>: withdraw a change that is still in inspection."""

    def delete(self, request, pk):
        from .account import withdraw

        withdraw(_onboarded_partner(request), request.user, pk)
        return Response(status=204)


class ProfileMediaView(AccountView):
    """POST /partner/profile/media (multipart `file`, `kind` logo|cover) → {url}. Used in a profile edit."""

    throttle_scope = "uploads"

    def get_parsers(self):
        from rest_framework.parsers import FormParser, MultiPartParser

        return [MultiPartParser(), FormParser()]

    def post(self, request):
        from .account import upload_image

        kind = request.data.get("kind") if request.data.get("kind") in ("logo", "cover") else "logo"
        return Response({"url": upload_image(_onboarded_partner(request), request.FILES.get("file"), kind)}, status=201)


class PaymentsView(AccountView):
    """GET /partner/payments: payout account, Click's commercial terms, settlements. POST /partner/payments/payout-account."""

    def get(self, request):
        from .account import payments_view

        return Response(payments_view(_onboarded_partner(request)))


class PayoutAccountView(AccountView):
    def post(self, request):
        from .account import payments_view, submit_payout_account

        partner = _onboarded_partner(request)
        submit_payout_account(partner, request.user, self.body(request))
        return Response(payments_view(partner), status=201)


class WalletView(AccountView):
    """GET /partner/wallet?page= — balance Click holds for you, adjustments, payouts and transactions."""

    def get(self, request):
        from .account import wallet_view

        try:
            page = max(int(request.query_params.get("page", 1)), 1)
        except ValueError:
            page = 1
        return Response(wallet_view(_onboarded_partner(request), page))


class SettingsView(AccountView):
    def get(self, request):
        from .account import settings_view

        return Response(settings_view(_onboarded_partner(request)))

    def patch(self, request):
        from .account import update_settings

        return Response(update_settings(_onboarded_partner(request), self.body(request)))


class ActivityView(AccountView):
    """GET /partner/activity — header panel: status of the work first, then recent activity."""

    def get(self, request):
        from .account import activity

        return Response(activity(_onboarded_partner(request)))


class TeamView(AccountView):
    """GET /partner/team — the team; POST — add a manager or staff member by phone (owner / manager)."""

    def get(self, request):
        from . import team

        return Response(team.team_view(_onboarded_partner(request), request.user))

    def post(self, request):
        from . import team

        b = self.body(request)
        out = team.invite(_onboarded_partner(request), request.user, phone=str(b.get("phone", "")), name=str(b.get("name", "")),
                          role=str(b.get("role", "")), request=request)
        return Response(out, status=201)


class TeamMemberView(AccountView):
    """PATCH /partner/team/<id> — change role or switch access off / on; DELETE — remove from the team."""

    def patch(self, request, pk):
        from . import team

        b = self.body(request)
        role = b.get("role")
        active = b.get("is_active")
        return Response(team.update(_onboarded_partner(request), request.user, pk, role=str(role) if role is not None else None,
                                    is_active=bool(active) if active is not None else None, request=request))

    def delete(self, request, pk):
        from . import team

        team.remove(_onboarded_partner(request), request.user, pk, request=request)
        return Response(status=204)


class ReviewsView(AccountView):
    """GET /partner/reviews?days=&stars=&withComment=&page= — customer ratings across every service (read-only)."""

    def get(self, request):
        from .reviews import partner_reviews

        def num(key):
            try:
                return int(request.query_params.get(key) or 0) or None
            except ValueError:
                return None

        stars = num("stars")
        return Response(partner_reviews(_onboarded_partner(request), days=num("days"), stars=stars if stars in range(1, 6) else None,
                                        with_comment=(request.query_params.get("withComment") or request.query_params.get("with_comment")) in ("1", "true"), page=num("page") or 1))


class SupportRequestsView(AccountView):
    """GET /partner/support/requests — this business's requests; POST — raise one with Click. Partner support."""

    def get(self, request):
        from . import support

        return Response(support.requests_view(_onboarded_partner(request)))

    def post(self, request):
        from . import support

        b = self.body(request)
        return Response(support.create(_onboarded_partner(request), request.user, category=str(b.get("category", "")),
                                       subject=str(b.get("subject", "")), message=str(b.get("message", ""))), status=201)


class SupportRequestView(AccountView):
    """GET /partner/support/requests/<id>; POST {body} — reply; DELETE — close the request."""

    def get(self, request, pk):
        from . import support

        return Response(support.detail(_onboarded_partner(request), pk))

    def post(self, request, pk):
        from . import support

        return Response(support.reply(_onboarded_partner(request), pk, body=str(self.body(request).get("body", ""))))

    def delete(self, request, pk):
        from . import support

        return Response(support.close(_onboarded_partner(request), pk))


class LegalView(PartnerView):
    """GET /partner/legal — current document versions and whether this business accepted them. POST — accept (owner)."""

    def get(self, request):
        from . import legal

        return Response(legal.state(services.owned_partner(request.user)))

    def post(self, request):
        from . import legal

        partner = _onboarded_partner(request)
        legal.require_owner(partner, request.user)
        if not (isinstance(request.data, dict) and request.data.get("accept") is True):
            from apps.core.api.exceptions import DomainError

            raise DomainError("Tick the box to accept.", code="invalid_request", details={"fields": {"accept": ["Required."]}})
        legal.accept(partner, request.user, request)
        return Response(legal.state(partner))


class MyDataView(PartnerView):
    """GET /partner/account/my-data — a copy of everything Click holds about this business (owner only)."""

    def get(self, request):
        from . import legal

        resp = Response(legal.my_data(_onboarded_partner(request), request.user))
        resp["Cache-Control"] = "no-store"
        return resp


class CloseAccountView(PartnerView):
    """POST /partner/account/close {reason} — ask Click to close the business account and delete personal data."""

    def post(self, request):
        from . import legal

        reason = str(request.data.get("reason", "")) if isinstance(request.data, dict) else ""
        return Response(legal.request_closure(_onboarded_partner(request), request.user, reason), status=201)

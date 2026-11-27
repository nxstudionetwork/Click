"""/api/v1/partner/parcel/* — Parcel mode. Resolves the partner from request.user; only parcel / delivery partners."""

from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from . import partner_parcel as pp


class ParcelView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "partner_onboarding"

    def partner(self, request):
        return pp.require_parcel(request.user)

    @staticmethod
    def body(request) -> dict:
        return request.data if isinstance(request.data, dict) else {}


class DeliveriesView(ParcelView):
    def get(self, request):
        q = request.query_params
        try:
            page = int(q.get("page", 1))
        except ValueError:
            page = 1
        return Response(pp.deliveries(self.partner(request), q.get("view", "requests"), q.get("q", ""), page))


class DeliveryView(ParcelView):
    def get(self, request, pk):
        return Response(pp.detail(self.partner(request), pk))


class DeliveryActionView(ParcelView):
    """POST /partner/parcel/deliveries/<id>/<accept|decline|arrived|pickup|stop|near|deliver|fail> {code?, reason?}."""

    def post(self, request, pk, action):
        return Response(pp.act(self.partner(request), pk, action, self.body(request), request.user))


class PrefsView(ParcelView):
    def get(self, request):
        return Response(pp.prefs_view(self.partner(request)))

    def patch(self, request):
        return Response(pp.update_prefs(self.partner(request), self.body(request)))


class PerformanceView(ParcelView):
    def get(self, request):
        try:
            days = int(request.query_params.get("days", 30))
        except ValueError:
            days = 30
        return Response(pp.performance(self.partner(request), days))

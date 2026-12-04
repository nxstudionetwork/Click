"""/api/v1/partner/pharmacy/* — Pharmacy mode. Resolves the pharmacy from request.user; only pharmacy partners."""

from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from . import partner_pharmacy as ph


class PharmacyView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "partner_onboarding"

    def ctx(self, request):
        return ph.require_pharmacy(request.user)

    @staticmethod
    def body(request) -> dict:
        return request.data if isinstance(request.data, dict) else {}


class PrescriptionsView(PharmacyView):
    def get(self, request):
        _, store = self.ctx(request)
        return Response(ph.prescriptions(store, request.query_params.get("view", "review"), request.query_params.get("q", "")))


class ReviewView(PharmacyView):
    def post(self, request, pk):
        _, store = self.ctx(request)
        return Response(ph.review(store, request.user, pk, self.body(request)))


class MedicinesView(PharmacyView):
    def get(self, request):
        _, store = self.ctx(request)
        return Response(ph.medicines(store, request.query_params.get("q", ""), request.query_params.get("view", "all")))

    def post(self, request):
        _, store = self.ctx(request)
        return Response(ph.save_medicine(store, self.body(request), request.user), status=201)


class MedicineView(PharmacyView):
    def patch(self, request, pk):
        _, store = self.ctx(request)
        return Response(ph.save_medicine(store, self.body(request), request.user, pk=pk))


class StockView(PharmacyView):
    """POST /medicines/<id>/stock {change, reason, note?, batch?, expiresOn?} · GET /stock-history?medicine=."""

    def post(self, request, pk):
        _, store = self.ctx(request)
        return Response(ph.adjust_stock(store, pk, self.body(request), request.user))


class StockHistoryView(PharmacyView):
    def get(self, request):
        _, store = self.ctx(request)
        return Response(ph.stock_history(store, request.query_params.get("medicine") or None))


class ComplianceView(PharmacyView):
    def get(self, request):
        partner, store = self.ctx(request)
        return Response(ph.compliance(partner, store))

    def patch(self, request):
        partner, store = self.ctx(request)
        ph.update_settings(store, self.body(request))
        return Response(ph.compliance(partner, store))


class InsightsView(PharmacyView):
    def get(self, request):
        _, store = self.ctx(request)
        try:
            days = int(request.query_params.get("days", 30))
        except ValueError:
            days = 30
        return Response(ph.insights(store, days))

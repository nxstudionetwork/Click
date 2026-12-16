"""
/api/v1/partner/hotel/* — Hotel mode of Click Partner. Every view resolves the property from the signed-in partner
(partner_hotel.require_hotel): only hotel / stay partners, only their own property.
"""

from datetime import date

from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from . import partner_hotel as h


class HotelView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "partner_onboarding"

    def prop(self, request):
        return h.require_hotel(request.user)

    @staticmethod
    def body(request) -> dict:
        return request.data if isinstance(request.data, dict) else {}


class RoomsView(HotelView):
    """GET room types with rates · POST a room type."""

    def get(self, request):
        return Response(h.rooms_view(self.prop(request)))

    def post(self, request):
        return Response(h.save_room(self.prop(request), self.body(request)), status=201)


class RoomView(HotelView):
    def patch(self, request, pk):
        return Response(h.save_room(self.prop(request), self.body(request), room_id=pk))


class RatesView(HotelView):
    """POST /room-types/<id>/rates · PATCH /rates/<id>."""

    def post(self, request, pk):
        return Response(h.save_rate(self.prop(request), self.body(request), room_id=pk), status=201)

    def patch(self, request, pk):
        return Response(h.save_rate(self.prop(request), self.body(request), rate_id=pk))


class CalendarView(HotelView):
    """GET ?start=YYYY-MM-DD&days=14 · POST {roomId, start, end, units?, closed?, price?, weekdays?}."""

    def get(self, request):
        try:
            start = date.fromisoformat(request.query_params["start"]) if request.query_params.get("start") else None
        except ValueError:
            start = None
        try:
            days = int(request.query_params.get("days", 14))
        except ValueError:
            days = 14
        return Response(h.calendar(self.prop(request), start, days))

    def post(self, request):
        return Response(h.set_calendar(self.prop(request), self.body(request)))


class ReservationsView(HotelView):
    def get(self, request):
        q = request.query_params
        try:
            page = int(q.get("page", 1))
        except ValueError:
            page = 1
        return Response(h.reservations(self.prop(request), q.get("view", ""), q.get("q", ""), q.get("date", ""), page))


class ReservationView(HotelView):
    def get(self, request, pk):
        return Response(h.reservation(self.prop(request), pk))


class ReservationActionView(HotelView):
    def post(self, request, pk, action):
        return Response(h.act(self.prop(request), pk, action, self.body(request), request.user))


class HousekeepingView(HotelView):
    """GET rooms by status · POST {roomTypeId, numbers: "101, 102", floor} adds room numbers."""

    def get(self, request):
        return Response(h.housekeeping(self.prop(request)))

    def post(self, request):
        return Response(h.add_rooms(self.prop(request), self.body(request)), status=201)


class HousekeepingRoomView(HotelView):
    def patch(self, request, pk):
        return Response(h.update_room(self.prop(request), pk, self.body(request)))


class OffersView(HotelView):
    def get(self, request):
        return Response(h.offers(self.prop(request)))

    def post(self, request):
        return Response(h.create_offer(self.prop(request), self.body(request)), status=201)


class OfferActionView(HotelView):
    def post(self, request, pk, action):
        return Response(h.set_offer_paused(self.prop(request), pk, action == "pause"))


class InsightsView(HotelView):
    def get(self, request):
        try:
            days = int(request.query_params.get("days", 30))
        except ValueError:
            days = 30
        return Response(h.insights(self.prop(request), days))

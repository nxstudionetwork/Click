"""/api/v1/partner/cinema/* — Cinema mode (cinema halls and show venues). `?venue=` picks among own venues."""

from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from . import partner_cinema as pc


class CinemaView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "partner_onboarding"

    def ctx(self, request):
        return pc.require_cinema(request.user, request.query_params.get("venue") or None)

    def venue(self, request):
        return self.ctx(request)[1]

    @staticmethod
    def body(request) -> dict:
        return request.data if isinstance(request.data, dict) else {}


class ScheduleView(CinemaView):
    def get(self, request):
        partner, venue = self.ctx(request)
        q = request.query_params
        try:
            days = int(q.get("days", 1))
        except ValueError:
            days = 1
        return Response(pc.schedule(venue, partner, q.get("date"), days, q.get("screen") or None))


class ShowsView(CinemaView):
    def post(self, request):
        return Response(pc.save_show(self.venue(request), self.body(request)), status=201)


class ShowView(CinemaView):
    def get(self, request, pk):
        return Response(pc.show_detail(self.venue(request), pk))

    def patch(self, request, pk):
        return Response(pc.save_show(self.venue(request), self.body(request), pk))


class ShowCancelView(CinemaView):
    def post(self, request, pk):
        return Response(pc.cancel_show(self.venue(request), pk, self.body(request)))


class BookingsView(CinemaView):
    def get(self, request):
        q = request.query_params
        try:
            page = int(q.get("page", 1))
        except ValueError:
            page = 1
        return Response(pc.bookings(self.venue(request), q.get("view", "today"), q.get("q", ""), page))


class BookingView(CinemaView):
    def get(self, request, pk):
        return Response(pc.booking_detail(self.venue(request), pk))


class BookingCancelView(CinemaView):
    def post(self, request, pk):
        return Response(pc.cancel_booking(self.venue(request), pk, self.body(request)))


class CheckInView(CinemaView):
    def post(self, request):
        return Response(pc.check_in(self.venue(request), self.body(request)))


class ScreensView(CinemaView):
    def get(self, request):
        return Response(pc.screens(self.venue(request)))

    def post(self, request):
        return Response(pc.save_screen(self.venue(request), self.body(request)), status=201)


class ScreenView(CinemaView):
    def patch(self, request, pk):
        return Response(pc.save_screen(self.venue(request), self.body(request), pk))


class TitlesView(CinemaView):
    def get(self, request):
        return Response(pc.titles(self.venue(request)))


class FoodView(CinemaView):
    def get(self, request):
        return Response(pc.food(self.venue(request)))

    def post(self, request):
        return Response(pc.save_food(self.venue(request), self.body(request)), status=201)


class FoodItemView(CinemaView):
    def patch(self, request, pk):
        return Response(pc.save_food(self.venue(request), self.body(request), pk))


class OffersView(CinemaView):
    def get(self, request):
        return Response(pc.offers(self.venue(request)))

    def post(self, request):
        return Response(pc.save_offer(self.venue(request), self.body(request)), status=201)


class OfferView(CinemaView):
    def patch(self, request, pk):
        return Response(pc.save_offer(self.venue(request), self.body(request), pk))


class InsightsView(CinemaView):
    def get(self, request):
        try:
            days = int(request.query_params.get("days", 30))
        except ValueError:
            days = 30
        return Response(pc.insights(self.venue(request), days))

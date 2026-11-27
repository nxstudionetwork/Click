"""/api/v1/partner/travel/* — Travel mode (tours, packages, activities and ticketed places). `?place=` picks among own listings."""

from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from . import partner_travel as pt


class TravelView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "partner_onboarding"

    def ctx(self, request):
        return pt.require_provider(request.user, request.query_params.get("place") or None)

    def place(self, request):
        return self.ctx(request)[1]

    @staticmethod
    def body(request) -> dict:
        return request.data if isinstance(request.data, dict) else {}

    @staticmethod
    def num(request, key, default):
        try:
            return int(request.query_params.get(key, default))
        except ValueError:
            return default


class ListingsView(TravelView):
    def get(self, request):
        return Response(pt.listings(*self.ctx(request)))

    def post(self, request):
        partner, place = self.ctx(request)
        return Response(pt.save_listing(partner, place, self.body(request)), status=201)


class ListingView(TravelView):
    def get(self, request, pk):
        return Response(pt.listing(self.place(request), pk))

    def patch(self, request, pk):
        partner, place = self.ctx(request)
        return Response(pt.save_listing(partner, place, self.body(request), pk))


class ClosuresView(TravelView):
    def post(self, request):
        return Response(pt.add_closure(self.place(request), self.body(request)), status=201)


class ClosureView(TravelView):
    def delete(self, request, pk):
        pt.remove_closure(self.place(request), pk)
        return Response(status=204)


class TripsView(TravelView):
    def get(self, request):
        return Response(pt.trips(self.place(request), request.query_params.get("date")))


class BookingsView(TravelView):
    def get(self, request):
        q = request.query_params
        return Response(pt.bookings(self.place(request), q.get("view", "today"), q.get("q", ""), self.num(request, "page", 1)))


class BookingView(TravelView):
    def get(self, request, pk):
        return Response(pt.booking_detail(self.place(request), pk))


class BookingCancelView(TravelView):
    def post(self, request, pk):
        return Response(pt.cancel_booking(self.place(request), pk, self.body(request)))


class CheckInView(TravelView):
    def post(self, request):
        partner, place = self.ctx(request)
        return Response(pt.check_in(partner, place, self.body(request)))


class PhotosView(TravelView):
    def get_parsers(self):
        from rest_framework.parsers import FormParser, JSONParser, MultiPartParser

        return [MultiPartParser(), FormParser(), JSONParser()]

    def get(self, request):
        return Response(pt.photos(self.place(request)))

    def post(self, request):
        return Response(pt.add_photo(self.place(request), request.FILES.get("file"), str(request.data.get("caption") or "")), status=201)


class PhotoView(TravelView):
    def patch(self, request, pk):
        return Response(pt.update_photo(self.place(request), pk, self.body(request)))

    def delete(self, request, pk):
        return Response(pt.remove_photo(self.place(request), pk))


class OffersView(TravelView):
    def get(self, request):
        return Response(pt.offers(self.place(request)))

    def post(self, request):
        return Response(pt.save_offer(self.place(request), self.body(request)), status=201)


class OfferView(TravelView):
    def patch(self, request, pk):
        return Response(pt.save_offer(self.place(request), self.body(request), pk))


class PolicyView(TravelView):
    def put(self, request):
        return Response(pt.save_policy(self.place(request), self.body(request)))


class ReviewsView(TravelView):
    def get(self, request):
        return Response(pt.reviews(self.place(request)))


class InsightsView(TravelView):
    def get(self, request):
        return Response(pt.insights(self.place(request), self.num(request, "days", 30)))

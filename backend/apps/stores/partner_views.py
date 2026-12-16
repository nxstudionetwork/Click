"""/api/v1/partner/shop/* — Shop mode (retail, supermarkets, general and grocery stores). `?store=` picks among own stores."""

from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from . import partner_store as ss


class ShopView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "partner_onboarding"

    def store(self, request):
        return ss.require_shop(request.user, request.query_params.get("store") or None)[1]

    @staticmethod
    def body(request) -> dict:
        return request.data if isinstance(request.data, dict) else {}


class ProductsView(ShopView):
    def get(self, request):
        q = request.query_params
        try:
            page = int(q.get("page", 1))
        except ValueError:
            page = 1
        return Response(ss.products(self.store(request), q.get("view", "all"), q.get("q", ""), page))

    def post(self, request):
        return Response(ss.save_product(self.store(request), self.body(request), request.user), status=201)


class ProductView(ShopView):
    def get(self, request, pk):
        return Response(ss.product(self.store(request), pk))

    def patch(self, request, pk):
        return Response(ss.save_product(self.store(request), self.body(request), request.user, pk=pk))


class StockView(ShopView):
    def post(self, request, pk):
        return Response(ss.adjust_stock(self.store(request), pk, self.body(request), request.user))


class StockHistoryView(ShopView):
    def get(self, request):
        return Response(ss.stock_history(self.store(request)))


class VariantsView(ShopView):
    def post(self, request, pk):
        return Response(ss.save_variant(self.store(request), pk, self.body(request)), status=201)


class VariantView(ShopView):
    def patch(self, request, pk, vid):
        return Response(ss.save_variant(self.store(request), pk, self.body(request), vid))


class PhotosView(ShopView):
    def get_parsers(self):
        from rest_framework.parsers import FormParser, JSONParser, MultiPartParser

        return [MultiPartParser(), FormParser(), JSONParser()]

    def post(self, request, pk):
        return Response(ss.add_photo(self.store(request), pk, request.FILES.get("file")), status=201)

    def delete(self, request, pk, image_id):
        return Response(ss.remove_photo(self.store(request), pk, image_id))


class DealsView(ShopView):
    def post(self, request, pk):
        return Response(ss.save_deal(self.store(request), pk, self.body(request)), status=201)


class HoursView(ShopView):
    def get(self, request):
        return Response(ss.hours_view(self.store(request)))

    def put(self, request):
        return Response(ss.set_hours(self.store(request), self.body(request)))


class InsightsView(ShopView):
    def get(self, request):
        try:
            days = int(request.query_params.get("days", 30))
        except ValueError:
            days = 30
        return Response(ss.insights(self.store(request), days))

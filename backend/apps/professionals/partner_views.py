"""/api/v1/partner/services/* — Services mode. Resolves the professional from request.user; only service partners."""

from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from . import partner_services as ps


class ServicesView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "partner_onboarding"

    def ctx(self, request):
        return ps.require_provider(request.user)

    @staticmethod
    def body(request) -> dict:
        return request.data if isinstance(request.data, dict) else {}


class JobsView(ServicesView):
    def get(self, request):
        partner, pro = self.ctx(request)
        q = request.query_params
        try:
            page = int(q.get("page", 1))
        except ValueError:
            page = 1
        return Response(ps.jobs(partner, pro, q.get("view", "requests"), q.get("q", ""), page))


class JobView(ServicesView):
    def get(self, request, pk):
        partner, pro = self.ctx(request)
        return Response(ps.job_detail(partner, pro, pk))


class JobActionView(ServicesView):
    """POST /partner/services/jobs/<id>/<accept|decline|on_the_way|arrived|quote|start|complete|cash_received> {amount?, note?, hours?}"""

    def post(self, request, pk, action):
        partner, pro = self.ctx(request)
        return Response(ps.act(partner, pro, pk, action, self.body(request), request.user))


class CatalogView(ServicesView):
    """GET services & prices · PATCH {instantEnabled?, quoteJobs?}."""

    def get(self, request):
        partner, pro = self.ctx(request)
        return Response(ps.services_view(partner, pro))

    def patch(self, request):
        partner, pro = self.ctx(request)
        return Response(ps.set_flags(partner, pro, self.body(request)))


class CategoryView(ServicesView):
    def post(self, request, pk):
        partner, pro = self.ctx(request)
        return Response(ps.set_service(partner, pro, pk, bool(self.body(request).get("offered", True))))


class PriceView(ServicesView):
    def put(self, request, pk):
        partner, pro = self.ctx(request)
        return Response(ps.set_price(partner, pro, pk, self.body(request).get("price")))


class ScheduleView(ServicesView):
    def get(self, request):
        _, pro = self.ctx(request)
        return Response(ps.schedule_view(pro))

    def put(self, request):
        _, pro = self.ctx(request)
        return Response(ps.set_hours(pro, self.body(request)))


class TimeOffView(ServicesView):
    def post(self, request):
        _, pro = self.ctx(request)
        return Response(ps.add_time_off(pro, self.body(request)), status=201)

    def delete(self, request, pk):
        _, pro = self.ctx(request)
        return Response(ps.remove_time_off(pro, pk))


class PortfolioView(ServicesView):
    def get_parsers(self):
        from rest_framework.parsers import FormParser, JSONParser, MultiPartParser

        return [MultiPartParser(), FormParser(), JSONParser()]

    def get(self, request):
        _, pro = self.ctx(request)
        return Response(ps.portfolio_view(pro))

    def post(self, request):
        _, pro = self.ctx(request)
        return Response(ps.add_photo(pro, request.FILES.get("file"), request.data.get("caption", ""), request.data.get("category_id")), status=201)

    def delete(self, request, pk):
        _, pro = self.ctx(request)
        return Response(ps.remove_photo(pro, pk))


class PerformanceView(ServicesView):
    def get(self, request):
        _, pro = self.ctx(request)
        try:
            days = int(request.query_params.get("days", 30))
        except ValueError:
            days = 30
        return Response(ps.performance(pro, days))

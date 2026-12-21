"""Click. Travel for bus operators (Partner app): their own routes, timetables and fares.

GET   /partner/bus/services                       every service the operator runs: stops, classes and fares, running days
PATCH /partner/bus/services/<id>                  {runningDays: [0..6], isActive: bool, bookingWindowDays: int}
PATCH /partner/bus/services/<id>/classes/<code>   {baseFare: "1299.00"}

Only the owner of the operator's partner account may change these (prices are the owner's call), and only for the
operator's own services. Click still sets up a new route after verifying permits; operators run it from here.
Tickets keep the fare they were sold at (TravelBooking stores its own fare), so a change only affects new bookings.
A running day can't be removed while confirmed passengers are booked on an upcoming run that day: the operator must
cancel that run first (which refunds them), so nobody is left with a ticket for a bus that no longer runs.
"""

from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import permissions, serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.exceptions import ConflictError, DomainError
from apps.partners import services as partner_services

from . import engine
from .models import ACTIVE, FareClass, Journey, Operator, Service

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MIN_FARE, MAX_FARE = Decimal("50"), Decimal("20000")


def _operators(request):
    partner = partner_services.require_owned_partner(request.user)
    ops = Operator.objects.filter(partner=partner, status=Operator.Status.ACTIVE, mode="bus")
    if not ops.exists():
        raise DomainError("Your bus operator listing isn’t connected yet. Click sets up your routes after verifying your permits.",
                          code="not_connected", status_code=404)
    return ops


def _service_out(s: Service) -> dict:
    stops = list(s.stops.select_related("place").order_by("seq"))
    first, last = (stops[0], stops[-1]) if stops else (None, None)
    t = engine.today()
    upcoming = Journey.objects.filter(service=s, date__gte=t).exclude(status=Journey.Status.CANCELLED)
    booked = sum(j.bookings.filter(status__in=ACTIVE).count() for j in upcoming)
    return {
        "id": str(s.id), "number": s.number, "name": s.name,
        "route": f"{first.place.name} → {last.place.name}" if first else s.name,
        "departs": first.depart.strftime("%H:%M") if first and first.depart else None,
        "arrives": last.arrive.strftime("%H:%M") if last and last.arrive else None,
        "busType": s.get_bus_type_display() if s.bus_type else "", "ac": s.ac, "vehicle": s.vehicle,
        "runningDays": sorted(s.running_days), "dayLabels": [DAYS[d] for d in sorted(s.running_days)],
        "isActive": s.is_active, "bookingWindowDays": s.booking_window_days, "upcomingBookings": booked,
        "stops": [{"seq": x.seq, "place": x.place.name, "arrive": x.arrive.strftime("%H:%M") if x.arrive else None,
                   "depart": x.depart.strftime("%H:%M") if x.depart else None, "boarding": x.boarding, "dropping": x.dropping}
                  for x in stops],
        "classes": [{"code": c.code, "name": c.name, "capacity": c.capacity, "baseFare": f"{c.base_fare:.2f}", "taxPercent": f"{c.tax_percent:.1f}"}
                    for c in s.classes.order_by("position")],
    }


class OperatorServicesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        ops = _operators(request)
        rows = Service.objects.filter(operator__in=ops).prefetch_related("classes").order_by("number")
        return Response({"operator": ops.first().name, "services": [_service_out(s) for s in rows],
                         "note": "Fare changes apply to new bookings only. Tickets already sold keep their price."})


class ServiceInput(serializers.Serializer):
    running_days = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=6), min_length=1, max_length=7, required=False)
    is_active = serializers.BooleanField(required=False)
    booking_window_days = serializers.IntegerField(min_value=1, max_value=120, required=False)


class OperatorServiceView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @transaction.atomic
    def patch(self, request, pk):
        s = get_object_or_404(Service.objects.select_for_update(), pk=pk, operator__in=_operators(request))
        data = ServiceInput(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        if "running_days" in d:
            new = sorted(set(d["running_days"]))
            dropped = set(s.running_days) - set(new)
            if dropped:
                stranded = (Journey.objects.filter(service=s, date__gte=engine.today()).exclude(status=Journey.Status.CANCELLED)
                            .filter(bookings__status__in=ACTIVE).distinct())
                hit = [j for j in stranded if j.date.weekday() in dropped]
                if hit:
                    raise ConflictError(f"Passengers are booked on {hit[0].date:%a %d %b}. Cancel that run first (they are refunded), "
                                        "then remove the day.", code="booked_runs")
            s.running_days = new
        if "is_active" in d:
            s.is_active = d["is_active"]
        if "booking_window_days" in d:
            s.booking_window_days = d["booking_window_days"]
        s.save()
        return Response(_service_out(s))


class FareInput(serializers.Serializer):
    base_fare = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=MIN_FARE, max_value=MAX_FARE)


class OperatorFareView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, pk, code):
        s = get_object_or_404(Service, pk=pk, operator__in=_operators(request))
        fc = get_object_or_404(FareClass, service=s, code=code)
        data = FareInput(data=request.data)
        data.is_valid(raise_exception=True)
        fc.base_fare = data.validated_data["base_fare"]
        fc.save(update_fields=["base_fare", "updated_at"])
        return Response(_service_out(s))

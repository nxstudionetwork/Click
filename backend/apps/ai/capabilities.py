"""
Click service capabilities for Buddy: how Buddy can search, price, act on and track each Click service — always through
that service's own code (hotel search and booking, travel search, ride pricing and requests, Showtime, Bookings, Food),
never a copy of it. Adding a service to Buddy means adding one Capability here; the planner and the plan executor only
talk to this interface.

    build(ctx, role, plan)  → real options (from live Click data) with prices marked exact / estimate / from
    execute(customer, item) → what happened: booked (the service confirmed it and returned its record), checkout (the
                              service needs the customer's own details or payment, so Buddy opens its flow with the
                              choice filled in), or later (not bookable yet). Raises DomainError when the service refuses.
    live(item)              → the underlying record's own status, read from the service (each keeps its lifecycle)

Buddy never pays. A capability may only *book* when the service lets it do so without moving money now (pay at the
hotel, a ride paid after the trip) — and only after the customer confirmed that exact item.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.db.models import Avg, Q
from django.utils import timezone

from apps.core.api.exceptions import ConflictError, DomainError

TIERS = ["economy", "comfort", "business", "luxury"]
TIER_LABEL = {"economy": "💰 Economic", "comfort": "🙂 Comfortable", "business": "💼 Business", "luxury": "✨ Luxury"}


def money(x) -> str:
    return f"{Decimal(str(x)).quantize(Decimal('0.01'))}"


def rupees(x) -> str:
    return f"₹{Decimal(str(x)):,.0f}"


@dataclass
class City:
    slug: str
    name: str
    lat: float | None = None
    lng: float | None = None
    hotel_slug: str | None = None  # apps.hotels Destination
    travel_id: str | None = None  # apps.travel Place (kind=city)


def cities() -> list[tuple[str, City]]:
    """Every city Click knows (Hotels destinations ∪ Travel cities), with every name people use for it, longest first."""
    from apps.hotels.models import Destination
    from apps.travel.models import Place

    by: dict[str, City] = {}
    names: list[tuple[str, str]] = []
    for d in Destination.objects.filter(is_active=True, parent__isnull=True):
        c = by.setdefault(d.slug, City(d.slug, d.name))
        c.hotel_slug, c.lat, c.lng = d.slug, float(d.latitude), float(d.longitude)
        names += [(n.lower(), d.slug) for n in [d.name, d.slug, *d.synonyms] if n]
    for p in Place.objects.filter(kind="city", is_active=True):
        c = by.setdefault(p.slug, City(p.slug, p.name))
        c.travel_id = str(p.id)
        if c.lat is None and p.latitude is not None:
            c.lat, c.lng = float(p.latitude), float(p.longitude)
        names += [(n.strip().lower(), p.slug) for n in [p.name, p.slug, *p.aliases.split(",")] if n.strip()]
    return sorted(((n, by[s]) for n, s in names), key=lambda x: -len(x[0]))


def city(slug: str | None) -> City | None:
    if not slug:
        return None
    return next((c for _, c in cities() if c.slug == slug), None)


@dataclass
class TripCtx:
    """What the planner knows, in the shape every capability reads."""

    city: City
    origin: City | None
    start: date
    nights: int
    people: int
    styles: dict  # category → tier
    caps: dict  # category → rupees it may use (None = no cap)
    decent: bool = False
    wants: dict = field(default_factory=dict)
    prefer: dict = field(default_factory=dict)  # what the customer told Buddy they like, e.g. {"ride": "cab"}

    @property
    def end(self) -> date:
        return self.start + timedelta(days=self.nights)

    @property
    def days(self) -> int:
        return self.nights + 1

    @property
    def rooms(self) -> int:
        return max(1, math.ceil(self.people / 2))


@dataclass
class Built:
    options: list[dict]
    chosen: int = 0
    note: str = ""


class Capability:
    key = "base"
    label = ""
    icon = "sparkle"
    lifecycle: list[str] = []

    def build(self, ctx: TripCtx, role: str, plan) -> Built:  # pragma: no cover - interface
        raise NotImplementedError

    def execute(self, customer, item) -> dict:
        opt = chosen(item)
        return {"outcome": "checkout", "path": opt.get("path") or "/", "message": f"{item.title}: finish it in Click — I’ve filled in your choice."}

    def live(self, item) -> dict | None:
        return None


def chosen(item) -> dict:
    opts = item.options or []
    return opts[min(item.chosen, len(opts) - 1)] if opts else {}


# --- Stay (Click. Hotels) -------------------------------------------------------------------------------------------

class Stay(Capability):
    key, label, icon = "stay", "Hotel", "hotel"
    lifecycle = ["Search", "Selected", "Guest details", "Payment / confirmation", "Booked"]

    def build(self, ctx, role, plan):
        from apps.hotels.models import HotelProperty
        from apps.hotels.search import inventory

        if not ctx.city.hotel_slug:
            return Built([], note=f"Click. Hotels doesn’t list stays in {ctx.city.name} yet, so I’ve left the hotel out of the total.")
        tier = ctx.styles.get("stay", "comfort")
        params = {"destination": ctx.city.hotel_slug, "check_in": ctx.start, "check_out": ctx.end, "adults": ctx.people, "children": 0,
                  "rooms": ctx.rooms, "page": 1, "breakfast": False, "free_cancellation": False, "pay_at_property": False}
        params["sort"] = {"economy": "value" if ctx.decent else "price_asc", "comfort": "value", "business": "rating", "luxury": "stars"}[tier]
        if tier == "business":
            params["stars"] = [4, 5]
        if tier == "luxury":
            params["stars"] = [5]
        cap = ctx.caps.get("stay")
        note = ""
        inv = inventory()
        res = inv.search({**params, **({"max_price": int(cap / ctx.nights / ctx.rooms)} if cap else {})})
        if not res["results"] and cap:
            res = inv.search(params)
            if res["results"]:
                note = f"Nothing {TIER_LABEL[tier].split(' ', 1)[1].lower()} fits {rupees(cap)} for the stay, so these go over that part of the budget."
        if not res["results"] and "stars" in params:
            res = inv.search({k: v for k, v in params.items() if k != "stars"})
            note = note or f"No {params['stars'][0]}-star stay is free for those dates, so here are the best available."
        if not res["results"]:
            return Built([], note=f"No stay in {ctx.city.name} is free for {ctx.start:%d %b} – {ctx.end:%d %b}.")
        options = []
        props = {str(p.id): p for p in HotelProperty.objects.filter(pk__in=[c["id"] for c in res["results"][:3]])}
        for i, c in enumerate(res["results"][:3]):
            p = props.get(c["id"])
            q, _ = inv.best_offer_for(p, ctx.start, ctx.end, ctx.rooms, ctx.people, 0, {}) if p else (None, False)
            rating = f"{c['rating']['average']}/10 ({c['rating']['count']} stays)" if c["rating"] else "new on Click."
            why = {
                "economy": "lowest total for your dates" if params["sort"] == "price_asc" else "best rating for the price",
                "comfort": "best balance of rating and price", "business": "highest-rated 4–5★ stay", "luxury": "top-star stay",
            }[tier] if i == 0 else ("cheaper" if Decimal(c["price"]["total"]) < Decimal(res["results"][0]["price"]["total"]) else "pricier but " + (
                "better rated" if c["rating"] and res["results"][0]["rating"] and c["rating"]["average"] > res["results"][0]["rating"]["average"] else "different area"))
            options.append({
                "id": c["id"], "title": c["name"], "subtitle": f"{c['type_label']}{f' · {c['star_rating']}★' if c['star_rating'] else ''} · {c['area']}",
                "amount": c["price"]["total"], "price_kind": "exact", "price_note": f"{c['price']['nights']} night{'s' if c['price']['nights'] > 1 else ''}, "
                f"{ctx.rooms} room{'s' if ctx.rooms > 1 else ''}, incl. tax", "why": why,
                "facts": [rating, c["meal_label"], "free cancellation" if c["free_cancellation"] else c["cancellation"],
                          "pay at the hotel" if c["pay_at_property"] else "pay online"],
                "path": f"/hotels/{c['id']}?" + urlencode({"check_in": ctx.start.isoformat(), "check_out": ctx.end.isoformat(), "adults": ctx.people,
                                                          "children": 0, "rooms": ctx.rooms}),
                "ref": {"property_id": c["id"], "rate_id": str(q.rate.id) if q else None, "check_in": ctx.start.isoformat(), "check_out": ctx.end.isoformat(),
                        "adults": ctx.people, "rooms": ctx.rooms, "pay_at_property": c["pay_at_property"], "lat": float(p.latitude) if p and p.latitude else None,
                        "lng": float(p.longitude) if p and p.longitude else None},
                "execute": "book" if c["pay_at_property"] else "checkout",
            })
        return Built(options, note=note)

    def execute(self, customer, item):
        from apps.hotels import booking

        opt = chosen(item)
        ref = opt.get("ref") or {}
        if not ref.get("pay_at_property") or not ref.get("rate_id"):
            return {"outcome": "checkout", "path": opt["path"], "message": f"{opt['title']} is paid online — pick the room and pay in Hotels checkout. I don’t pay for you."}
        user = customer.user
        if not (user.full_name or "").strip() or not (user.phone or "").strip():
            return {"outcome": "checkout", "path": opt["path"], "message": f"{opt['title']}: add the guest’s name and phone in Hotels checkout to finish."}
        b, _, err = booking.book(customer, {
            "rate_id": ref["rate_id"], "check_in": date.fromisoformat(ref["check_in"]), "check_out": date.fromisoformat(ref["check_out"]),
            "rooms": ref["rooms"], "adults": ref["adults"], "children": 0, "guest_name": user.full_name, "guest_phone": user.phone,
            "idempotency_key": item.idempotency_key, "expected_total": opt["amount"], "payment_mode": "at_property", "coupon": "",
            "special_requests": "Booked through Buddy",
        })
        if err or b.status != "confirmed":
            raise ConflictError(err or "The hotel couldn’t confirm this booking.", code="not_confirmed")
        return {"outcome": "booked", "ref_kind": "hotel_booking", "ref_id": b.id, "amount": money(b.total),
                "message": f"{opt['title']} confirmed ✅ ({b.number}) — {rupees(b.total)} to pay at the hotel.", "path": f"/hotels/bookings/{b.id}"}

    def live(self, item):
        from apps.hotels.models import HotelBooking

        b = HotelBooking.objects.filter(pk=item.ref_id, customer=item.plan.customer).first() if item.ref_id else None
        return {"status": b.status, "label": b.get_status_display(), "path": f"/hotels/bookings/{b.id}", "number": b.number} if b else None


# --- Travel (Click. Travel: bus / train / flight) --------------------------------------------------------------------

MODES_BY_TIER = {"economy": ["bus", "train"], "comfort": ["train", "bus", "flight"], "business": ["flight", "train"], "luxury": ["flight"]}


class Travel(Capability):
    key, label, icon = "travel", "Travel", "travel"
    lifecycle = ["Search", "Selected", "Passenger details", "Payment", "Ticket confirmed"]

    def build(self, ctx, role, plan):
        from apps.travel import search
        from apps.travel.models import Place

        if ctx.origin is None or not ctx.origin.travel_id or not ctx.city.travel_id:
            return Built([], note=f"Click. Travel doesn’t run to {ctx.city.name} from there yet.")
        back = role == "travel_back"
        a, b = (ctx.city, ctx.origin) if back else (ctx.origin, ctx.city)
        day = ctx.end if back else ctx.start
        pa, pb = Place.objects.get(pk=a.travel_id), Place.objects.get(pk=b.travel_id)
        tier = ctx.styles.get("travel", "comfort")
        found = []
        try:
            for mode in MODES_BY_TIER[tier]:
                found += [o for o in search.apply_filters(search.gather(mode, pa, pb, day, ctx.people), {"available_only": True})]
        except search.TravelUnavailable:
            return Built([], note="Travel search is temporarily unavailable — try again in a moment.")
        if not found and tier != "economy":  # nothing in the preferred modes: widen once, and say so
            try:
                for mode in {"bus", "train", "flight"} - set(MODES_BY_TIER[tier]):
                    found += search.apply_filters(search.gather(mode, pa, pb, day, ctx.people), {"available_only": True})
            except search.TravelUnavailable:
                pass
        if not found:
            return Built([], note=f"No bus, train or flight with seats from {a.name} to {b.name} on {day:%a %d %b}.")
        cap = ctx.caps.get("travel")
        per_leg = (cap / 2) if cap else None
        if tier == "economy":
            found.sort(key=lambda o: Decimal(o["lowest"]))
        elif tier == "comfort":
            within = [o for o in found if per_leg is None or Decimal(o["lowest"]) * ctx.people <= per_leg]
            pool = within or found
            found = sorted(pool, key=lambda o: (o["duration_minutes"], Decimal(o["lowest"]))) + [o for o in found if o not in pool]
        else:
            found.sort(key=lambda o: (o["mode"] != "flight", o["duration_minutes"]))
        from apps.travel import engine

        options = []
        for i, o in enumerate(found[:3]):
            dep = datetime.fromisoformat(o["departs_at"]).astimezone(engine.tz())
            arr = datetime.fromisoformat(o["arrives_at"]).astimezone(engine.tz())
            h, m = divmod(o["duration_minutes"], 60)
            total = Decimal(o["lowest"]) * ctx.people
            options.append({
                "id": o["id"], "title": f"{o['mode'].title()} · {o['operator']['name']} {o['service']['number']}",
                "subtitle": f"{dep:%a %d %b, %I:%M %p} → {arr:%I:%M %p} · {h}h {m:02d}m",
                "amount": money(total), "price_kind": "from", "price_note": f"from {rupees(o['lowest'])} per person × {ctx.people}, incl. GST",
                "why": ("cheapest with seats" if tier == "economy" else "fastest within budget" if tier == "comfort" else "quickest door to door") if i == 0 else
                ("cheaper" if total < Decimal(options[0]["amount"]) else "faster" if o["duration_minutes"] < found[0]["duration_minutes"] else "another time"),
                "facts": [o["from"]["name"], o["to"]["name"], f"{o['stops']} stop{'s' if o['stops'] != 1 else ''}" if o["mode"] == "flight" else ""],
                "path": f"/travel/journey/{o['journey_id']}/{o['from_stop_id']}/{o['to_stop_id']}?adults={ctx.people}",
                "ref": {"mode": o["mode"], "departs_at": o["departs_at"], "arrives_at": o["arrives_at"], "to": o["to"]["name"], "from": o["from"]["name"]},
                "execute": "checkout",
            })
        return Built(options)

    def execute(self, customer, item):
        opt = chosen(item)
        return {"outcome": "checkout", "path": opt["path"],
                "message": f"{opt['title']}: choose seats and add passengers in Travel — the final fare is checked there before you pay."}


# --- Ride (Click. Ride) -------------------------------------------------------------------------------------------

RIDE_BY_TIER = {"economy": ["auto", "cab", "xl"], "comfort": ["cab", "xl", "auto"], "business": ["cab", "xl"], "luxury": ["xl", "cab"]}
POINT_KIND = {"flight": "airport", "train": "station", "bus": "bus_stop"}


def _arrival_point(ctx: TripCtx, plan, role: str):
    """Where the arrival ride starts / the departure ride ends: the airport, station or bus point of the chosen travel
    option, or the city's airport when the customer asked for an airport ride without Click travel."""
    from apps.travel.models import Place

    leg = plan.items.filter(role="travel_out" if role == "ride_arrival" else "travel_back", state__in=["proposed", "checkout", "booked"]).first()
    mode = (chosen(leg).get("ref") or {}).get("mode") if leg else None
    kind = POINT_KIND.get(mode or "", "airport")
    if ctx.city.travel_id:
        p = Place.objects.filter(city_id=ctx.city.travel_id, kind=kind, latitude__isnull=False).first() or \
            Place.objects.filter(city_id=ctx.city.travel_id, kind="airport", latitude__isnull=False).first()
        if p:
            when = (chosen(leg).get("ref") or {}).get("arrives_at" if role == "ride_arrival" else "departs_at") if leg else None
            return (float(p.latitude), float(p.longitude)), p.name, when, mode
    from apps.hotels.models import Landmark

    lm = Landmark.objects.filter(destination__slug=ctx.city.hotel_slug, kind="airport").first() if ctx.city.hotel_slug else None
    return ((float(lm.latitude), float(lm.longitude)), lm.name, None, None) if lm else (None, "", None, None)


class Ride(Capability):
    key, label, icon = "ride", "Ride", "ride"
    lifecycle = ["Requested", "Searching", "Driver found", "Confirmed", "In progress", "Completed"]

    def build(self, ctx, role, plan):
        from apps.rides import pricing
        from apps.rides.models import RideType

        point, point_name, when, mode = _arrival_point(ctx, plan, role)
        stay = plan.items.filter(role="stay").exclude(state="skipped").first()
        sref = (chosen(stay).get("ref") or {}) if stay else {}
        if sref.get("lat"):
            hotel, hotel_name = (sref["lat"], sref["lng"]), chosen(stay)["title"]
        elif ctx.city.lat is not None:
            hotel, hotel_name = (ctx.city.lat, ctx.city.lng), f"{ctx.city.name} centre"
        else:
            hotel, hotel_name = None, ""
        if point is None or hotel is None:
            return Built([], note=f"I can’t place the pickup in {ctx.city.name} yet, so the ride is left out.")
        a, b = (point, hotel) if role == "ride_arrival" else (hotel, point)
        an, bn = (point_name, hotel_name) if role == "ride_arrival" else (hotel_name, point_name)
        try:
            route = pricing.estimate_route([a, b])
        except Exception:  # pragma: no cover - routing provider down: the straight-line estimate below still applies
            return Built([], note="Ride prices are unavailable right now.")
        if not (0.3 <= route.straight_km <= 60):
            return Built([], note=f"{an} to {bn} is outside Click. Ride’s city range.")
        tier = ctx.styles.get("local", "comfort")
        types = {t.code: t for t in RideType.objects.filter(is_active=True)}
        order = [c for c in RIDE_BY_TIER[tier] if c in types and types[c].seats >= ctx.people] or \
            sorted([c for c in types if types[c].seats >= ctx.people], key=lambda c: types[c].seats)
        liked = ctx.prefer.get("ride")
        if liked in order:  # the ride type they chose before comes first (the card says why)
            order = [liked] + [c for c in order if c != liked]
        options = []
        for i, code in enumerate(order[:3]):
            rt = types[code]
            minutes = pricing.duration_minutes(route, rt)
            fare = pricing.compute_fare(rt, route, minutes)
            options.append({
                "id": code, "title": f"{rt.name} · {an.split(' (')[0]} → {bn}", "subtitle": f"{route.distance_km} km · about {minutes} min · {rt.seats} seats",
                "amount": money(fare.total), "price_kind": "estimate", "price_note": "Click’s upfront fare for this route today; fixed when the ride is requested",
                "why": {"economy": "cheapest that fits everyone", "comfort": "comfortable and fits everyone", "business": "comfortable car",
                        "luxury": "the roomiest ride"}[tier] if i == 0 and code != liked else "the ride type you chose before" if i == 0 else ("cheaper" if fare.total < Decimal(options[0]["amount"]) else "more room"),
                "facts": [f"pickup {an}" if role == "ride_arrival" else f"pickup {hotel_name}", "pay after the ride (cash or Click. Wallet)"],
                "path": "/rides?" + urlencode({"to": bn}),
                "ref": {"ride_type": code, "pickup": {"label": an, "lat": a[0], "lng": a[1]}, "drop": {"label": bn, "lat": b[0], "lng": b[1]}, "when": when,
                        "for_mode": mode},
                "execute": "schedule",
            })
        return Built(options)

    def execute(self, customer, item):
        from apps.rides import services
        from apps.rides.services import Place as RidePlace

        opt = chosen(item)
        ref = opt["ref"]
        when = ref.get("when")
        if not when:
            return {"outcome": "checkout", "path": opt["path"], "message": f"{opt['title']}: pick the pickup time in Ride."}
        lead = timedelta(hours=3) if (chosen(item).get("ref") or {}).get("for_mode") == "flight" else timedelta(hours=1)
        at = datetime.fromisoformat(when) + (timedelta(minutes=20) if item.role == "ride_arrival" else -lead)
        now = timezone.now()
        if at > now + services.SCHEDULE_MAX_AHEAD:
            opens = timezone.localtime(at - services.SCHEDULE_MAX_AHEAD)
            return {"outcome": "later", "message": f"{opt['title']}: rides open for scheduling 7 days ahead — from {opens:%d %b}. It stays in your plan."}
        if at < now + services.SCHEDULE_MIN_AHEAD:
            return {"outcome": "checkout", "path": opt["path"], "message": f"{opt['title']}: that’s too soon to schedule — book it in Ride when you need it."}
        pu, dr = ref["pickup"], ref["drop"]
        ride, _ = services.request_ride(customer=customer, ride_type_code=ref["ride_type"], pickup=RidePlace(pu["label"], pu["label"], pu["lat"], pu["lng"]),
                                        drop=RidePlace(dr["label"], dr["label"], dr["lat"], dr["lng"]), stops=[], payment_method="cash",
                                        idempotency_key=item.idempotency_key, scheduled_for=at)
        return {"outcome": "booked", "ref_kind": "ride", "ref_id": ride.id, "amount": money(ride.total),
                "message": f"{opt['title'].split(' · ')[0]} scheduled ✅ for {timezone.localtime(at):%a %d %b, %I:%M %p} ({ride.number}) — {rupees(ride.total)}, pay after the ride.",
                "path": f"/rides/{ride.id}"}

    def live(self, item):
        from apps.rides.models import Ride as RideModel

        r = RideModel.objects.filter(pk=item.ref_id, customer=item.plan.customer).first() if item.ref_id else None
        return {"status": r.status, "label": r.get_status_display(), "path": f"/rides/{r.id}", "number": r.number} if r else None


# --- Food (Click. Food) -------------------------------------------------------------------------------------------

class Food(Capability):
    key, label, icon = "food", "Food", "food"
    lifecycle = ["Cart", "Order placed", "Restaurant accepted", "Preparing", "Picked up", "Delivered"]

    def build(self, ctx, role, plan):
        from apps.stores.views import public_stores

        qs = (public_stores().filter(store_type="restaurant", is_accepting_orders=True, city__iexact=ctx.city.name)
              .annotate(avg_price=Avg("products__price", filter=Q(products__is_available=True))).filter(avg_price__isnull=False))
        tier = ctx.styles.get("food", "comfort")
        rows = list(qs.order_by("avg_price") if tier == "economy" else qs.order_by("-rating_average"))[:3]
        if not rows:
            return Built([], note=f"Click. Food doesn’t deliver in {ctx.city.name} yet, so food isn’t in the total.")
        meals = ctx.days * 2
        options = []
        for i, s in enumerate(rows):
            per = Decimal(s.avg_price)
            options.append({
                "id": str(s.id), "title": s.name, "subtitle": f"Restaurant · ★ {s.rating_average}",
                "amount": money(per * ctx.people * meals), "price_kind": "estimate",
                "price_note": f"≈{rupees(per)} a dish (this menu’s average) × {ctx.people} × {meals} meals",
                "why": ("lowest menu prices" if tier == "economy" else "best rated") if i == 0 else "another option",
                "facts": [], "path": f"/stores/{s.slug}", "ref": {"store": s.slug}, "execute": "open",
            })
        return Built(options)

    def execute(self, customer, item):
        opt = chosen(item)
        return {"outcome": "checkout", "path": opt["path"], "message": f"{opt['title']}: order when you’re hungry — food isn’t ordered ahead."}


# --- Activities (Click. Bookings: temples, attractions, experiences) ----------------------------------------------

class Activity(Capability):
    key, label, icon = "activity", "Sightseeing", "ticket"
    lifecycle = ["Selection", "Slot", "Payment", "Ticket confirmed"]

    def build(self, ctx, role, plan):
        from apps.experiences.views import card, listed

        rows = list(listed().filter(city__iexact=ctx.city.name).order_by("-rating_average", "-recent")[:3])
        if not rows:
            return Built([], note=f"Click. Bookings has no places listed in {ctx.city.name} yet.")
        options = []
        for i, a in enumerate(rows):
            c = card(a, with_next=False)
            amt = Decimal(c["from_price"]) * ctx.people if c["from_price"] else Decimal(0)
            options.append({
                "id": c["id"], "title": c["name"], "subtitle": f"{c['kind_label']} · {c['area']}",
                "amount": money(amt), "price_kind": "from" if c["from_price"] and amt else "free",
                "price_note": f"from {rupees(c['from_price'])} per person" if c["from_price"] else ("free entry" if c["bookable"] else "information only — official channels"),
                "why": "best rated nearby" if i == 0 else "also worth it", "facts": [f"about {c['duration_minutes']} min" if c["duration_minutes"] else ""],
                "path": f"/bookings/places/{c['slug']}", "ref": {"slug": c["slug"]}, "execute": "checkout" if c["bookable"] else "open",
            })
        return Built(options)

    def execute(self, customer, item):
        opt = chosen(item)
        return {"outcome": "checkout", "path": opt["path"], "message": f"{opt['title']}: pick the date and slot in Bookings."}


# --- Show (Click. Showtime) ---------------------------------------------------------------------------------------

class Show(Capability):
    key, label, icon = "show", "Show", "film"
    lifecycle = ["Selection", "Seat selection", "Payment", "Ticket confirmed"]

    def build(self, ctx, role, plan):
        from django.db.models import Min

        from apps.bookings import services as bk
        from apps.travel import engine

        tz = engine.tz()
        start = datetime.combine(ctx.start, time(12), tz)
        end = datetime.combine(ctx.end, time(12), tz)
        shows = bk.bookable_shows().filter(venue__city__iexact=ctx.city.name, starts_at__gte=max(start, timezone.now()), starts_at__lte=end)
        rows = list(shows.values("event__slug", "event__title").annotate(low=Min("price"), first=Min("starts_at")).order_by("first")[:3])
        if not rows:
            return Built([], note=f"No shows in {ctx.city.name} on Click. Showtime for those dates.")
        return Built([{
            "id": r["event__slug"], "title": r["event__title"], "subtitle": f"first show {timezone.localtime(r['first'], tz):%a %d %b, %I:%M %p}",
            "amount": money(Decimal(r["low"]) * ctx.people), "price_kind": "from", "price_note": f"from {rupees(r['low'])} a seat × {ctx.people}",
            "why": "earliest show in your stay" if i == 0 else "another pick", "facts": [], "path": f"/showtime/{r['event__slug']}",
            "ref": {"slug": r["event__slug"]}, "execute": "checkout",
        } for i, r in enumerate(rows)])

    def execute(self, customer, item):
        opt = chosen(item)
        return {"outcome": "checkout", "path": opt["path"], "message": f"{opt['title']}: choose the show and seats in Showtime."}


REGISTRY: dict[str, Capability] = {c.key: c for c in [Stay(), Travel(), Ride(), Food(), Activity(), Show()]}


def new_key() -> uuid.UUID:
    return uuid.uuid4()

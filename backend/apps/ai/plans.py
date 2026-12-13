"""
Buddy Plans: one understandable view over several Click services ("Chennai trip": hotel, train, airport rides, food,
sightseeing, a show) without pretending they are one order.

  build_item(plan, role)     ask the service's capability for real options and keep the customer's earlier choice
  out(plan)                  the plan as the app shows it, with each booked item's *live* status read from its service
  select / include           safe edits (choose option 2, leave the show out) — nothing is booked by them
  describe / execute         the confirmation-tier step: the server builds the summary of exactly which items will be
                             acted on; on confirm each item runs through its own service, in its own transaction, so
                             one failure never undoes another; then the outcome per item is reported truthfully

Buddy never pays: an item is only *booked* when its service lets that happen with no money moving now (pay at the
hotel, a ride paid after the trip); everything else opens that service's normal checkout with the choice filled in.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.core.api.exceptions import ConflictError, DomainError

from . import capabilities as caps
from .models import BuddyPlan, PlanItem

ROLES = [  # role, service, title, icon
    ("travel_out", "travel", "Getting there", "travel"),
    ("ride_arrival", "ride", "Ride from arrival", "ride"),
    ("stay", "stay", "Stay", "hotel"),
    ("activity", "activity", "Sightseeing", "ticket"),
    ("food", "food", "Food", "food"),
    ("show", "show", "Show", "film"),
    ("ride_departure", "ride", "Ride for departure", "ride"),
    ("travel_back", "travel", "Getting back", "travel"),
]
ROLE = {r: (s, t, i, n) for n, (r, s, t, i) in enumerate(ROLES)}
COMPONENT_ROLES = {"travel": ["travel_out", "travel_back"], "local": ["ride_arrival", "ride_departure"], "stay": ["stay"],
                   "food": ["food"], "activity": ["activity"], "show": ["show"]}
ROLE_COMPONENT = {r: c for c, rs in COMPONENT_ROLES.items() for r in rs}
SHARES = {"stay": Decimal("0.45"), "travel": Decimal("0.30"), "local": Decimal("0.07"), "food": Decimal("0.13"), "activity": Decimal("0.05"),
          "show": Decimal("0.05")}
BUFFER = Decimal("0.07")
ACTIVE_STATES = (PlanItem.State.PROPOSED, PlanItem.State.BOOKED, PlanItem.State.CHECKOUT, PlanItem.State.LATER, PlanItem.State.FAILED)
EXECUTABLE = (PlanItem.State.PROPOSED, PlanItem.State.FAILED, PlanItem.State.LATER)


# --- context ------------------------------------------------------------------------------------------------------

def caps_for(slots: dict) -> dict:
    """Split the budget across the parts the customer wants. Protected parts ("a really good hotel") get no cap; the
    rest share what's left, keeping a small buffer so the budget doesn't vanish before the trip starts."""
    budget = slots.get("budget")
    if not budget:
        return {}
    total = Decimal(budget) * (slots.get("people") or 1 if slots.get("budget_per_person") else 1)
    wants = [c for c, on in (slots.get("components") or {}).items() if on]
    protect = [c for c in slots.get("protect", []) if c in wants]
    spend = total * (1 - BUFFER)
    out: dict[str, Decimal | None] = {c: None for c in protect}
    if protect:
        # The protected part gets its natural share plus half of the buffer-free remainder's slack.
        reserved = sum((spend * SHARES[c] * Decimal("1.4") for c in protect), Decimal(0))
        spend -= reserved
    rest = [c for c in wants if c not in protect]
    weight = sum((SHARES[c] for c in rest), Decimal(0)) or Decimal(1)
    for c in rest:
        out[c] = (spend * SHARES[c] / weight).quantize(Decimal("1"))
    return out


def ctx_of(plan: BuddyPlan) -> caps.TripCtx:
    s = plan.slots
    styles = {c: s.get("styles", {}).get(c) or s.get("style") or "comfort" for c in ("stay", "travel", "local", "food")}
    return caps.TripCtx(city=caps.city(s["city"]), origin=caps.city(s.get("origin")), start=date.fromisoformat(s["start"]), nights=s["nights"],
                        people=s["people"], styles=styles, caps=caps_for(s), decent=bool(s.get("decent")), wants=s.get("components") or {},
                        prefer={"ride": s["prefer_ride"]} if s.get("prefer_ride") else {})


# --- building -----------------------------------------------------------------------------------------------------

def build_item(plan: BuddyPlan, role: str, keep_choice: bool = True) -> PlanItem:
    service, title, _icon, pos = ROLE[role]
    item = plan.items.filter(role=role).first() or PlanItem(plan=plan, role=role, service=service, position=pos, title=title)
    if item.state == PlanItem.State.BOOKED:
        return item  # a booked item is never rebuilt behind the customer's back
    previous = caps.chosen(item).get("id") if keep_choice and item.pk else None
    built = caps.REGISTRY[service].build(ctx_of(plan), role, plan)
    item.options, item.note, item.error, item.result = built.options, built.note[:300], "", {}
    ids = [o["id"] for o in built.options]
    item.chosen = ids.index(previous) if previous in ids else built.chosen
    item.state = PlanItem.State.PROPOSED if built.options else PlanItem.State.UNAVAILABLE
    item.idempotency_key = uuid.uuid4()
    item.ref_kind, item.ref_id = "", None
    item.save()
    return item


def build(plan: BuddyPlan, components: list[str] | None = None) -> None:
    """(Re)build the wanted parts in dependency order — stay and travel before the rides that connect them."""
    wants = plan.slots.get("components") or {}
    targets = components or list(COMPONENT_ROLES)
    order = ["stay", "travel", "local", "food", "activity", "show"]
    for comp in [c for c in order if c in targets]:
        for role in COMPONENT_ROLES[comp]:
            item = plan.items.filter(role=role).first()
            if not wants.get(comp) or (comp == "travel" and not plan.slots.get("origin")):
                if item and item.state != PlanItem.State.BOOKED:
                    item.state = PlanItem.State.SKIPPED
                    item.save(update_fields=["state", "updated_at"])
                continue
            build_item(plan, role)
    plan.save(update_fields=["updated_at"])


def rebuild_dependents(plan: BuddyPlan, role: str) -> None:
    """Rides depend on the chosen stay (where you go) and travel (when you arrive / leave)."""
    if role in ("stay", "travel_out", "travel_back") and (plan.slots.get("components") or {}).get("local"):
        for r in (["ride_arrival", "ride_departure"] if role == "stay" else ["ride_arrival"] if role == "travel_out" else ["ride_departure"]):
            it = plan.items.filter(role=r).first()
            if it is None or it.state in (PlanItem.State.PROPOSED, PlanItem.State.UNAVAILABLE, PlanItem.State.FAILED):
                build_item(plan, r)


# --- edits --------------------------------------------------------------------------------------------------------

def _own_item(customer, item_id) -> PlanItem:
    it = PlanItem.objects.select_related("plan").filter(pk=item_id, plan__customer=customer).first()
    if it is None:
        raise DomainError("That isn’t part of your plan.", code="not_found", status_code=404)
    return it


def select(customer, item_id, option: int) -> dict:
    with transaction.atomic():
        it = _own_item(customer, item_id)
        if it.state == PlanItem.State.BOOKED:
            raise ConflictError("That’s already booked. Open it to change or cancel it.", code="already_booked")
        if not (0 <= option < len(it.options)):
            raise DomainError("That option isn’t available.", code="validation_error")
        it.chosen, it.state, it.idempotency_key, it.error = option, PlanItem.State.PROPOSED, uuid.uuid4(), ""
        it.save(update_fields=["chosen", "state", "idempotency_key", "error", "updated_at"])
        rebuild_dependents(it.plan, it.role)
    return {"message": f"{it.title}: {caps.chosen(it)['title']} selected.", "plan": out(it.plan)}


def include(customer, item_id, on: bool) -> dict:
    with transaction.atomic():
        it = _own_item(customer, item_id)
        if it.state == PlanItem.State.BOOKED:
            raise ConflictError("That’s already booked. Open it to cancel it.", code="already_booked")
        if on:
            it = build_item(it.plan, it.role) if not it.options else it
            if it.options:
                it.state = PlanItem.State.PROPOSED
        else:
            it.state = PlanItem.State.SKIPPED
        it.save(update_fields=["state", "updated_at"])
    return {"message": f"{it.title} {'added back to' if on else 'left out of'} the plan.", "plan": out(it.plan)}


# --- confirm & execute ------------------------------------------------------------------------------------------------

def _targets(plan: BuddyPlan, item_ids: list | None) -> list[PlanItem]:
    qs = plan.items.filter(state__in=EXECUTABLE).exclude(options=[])
    if item_ids:
        qs = qs.filter(pk__in=item_ids)
    return list(qs.order_by("position"))


def own_plan(customer, plan_id, lock: bool = False) -> BuddyPlan:
    qs = BuddyPlan.objects.filter(pk=plan_id, customer=customer)
    plan = (qs.select_for_update() if lock else qs).first()
    if plan is None:
        raise DomainError("Plan not found.", code="not_found", status_code=404)
    return plan


def describe(customer, plan_id, item_ids: list | None) -> str:
    plan = own_plan(customer, plan_id)
    items = _targets(plan, item_ids)
    if not items:
        raise ConflictError("Nothing in the plan is waiting to be booked.", code="nothing_to_book")
    book, hand = [], []
    for it in items:
        o = caps.chosen(it)
        price = caps.rupees(o["amount"]) if o.get("amount") and Decimal(o["amount"]) else ""
        if o.get("execute") == "book":
            book.append(f"{o['title']} ({price}, pay at the hotel)")
        elif o.get("execute") == "schedule":
            book.append(f"{o['title'].split(' · ')[0]} ride (≈{price}, pay after the ride)")
        else:
            hand.append(o["title"])
    parts = []
    if book:
        parts.append("Book " + "; ".join(book) + ".")
    if hand:
        parts.append("Open checkout for " + ", ".join(hand) + " — you pay there.")
    parts.append("Nothing is paid now.")
    return " ".join(parts)


def execute(customer, plan_id, item_ids: list | None) -> dict:
    lines, results = [], []
    with transaction.atomic():
        plan = own_plan(customer, plan_id, lock=True)
        items = _targets(plan, item_ids)
        for it in items:
            cap = caps.REGISTRY[it.service]
            it.idempotency_key = it.idempotency_key or uuid.uuid4()
            try:
                with transaction.atomic():  # each item stands alone: one failure never undoes another
                    r = cap.execute(customer, it)
            except DomainError as e:
                it.state, it.error, it.result = PlanItem.State.FAILED, str(e.detail)[:300], {"outcome": "failed", "code": e.error_code}
                lines.append(f"{it.title}: didn’t go through — {e.detail}. Nothing was charged.")
            else:
                it.state = {"booked": PlanItem.State.BOOKED, "checkout": PlanItem.State.CHECKOUT, "later": PlanItem.State.LATER}[r["outcome"]]
                it.ref_kind, it.ref_id = r.get("ref_kind", ""), r.get("ref_id")
                it.error, it.result = "", {k: (str(v) if k == "ref_id" else v) for k, v in r.items()}
                lines.append(r["message"])
            it.save()
            results.append({"item": str(it.id), "state": it.state})
        _status(plan)
    o = out(plan)
    left = [i["title"] for i in o["items"] if i["state"] == "proposed"]
    if left:
        lines.append("Still not booked: " + ", ".join(left) + ".")
    if o["totals"]["booked"] != "0.00":
        lines.append(f"Confirmed so far: {caps.rupees(o['totals']['booked'])}.")
    return {"message": " ".join(lines), "plan": o, "results": results}


def _status(plan: BuddyPlan) -> None:
    states = set(plan.items.exclude(state__in=[PlanItem.State.SKIPPED, PlanItem.State.UNAVAILABLE]).values_list("state", flat=True))
    if states and states <= {PlanItem.State.BOOKED, PlanItem.State.CHECKOUT}:
        plan.status = BuddyPlan.Status.BOOKED
    elif PlanItem.State.BOOKED in states or PlanItem.State.CHECKOUT in states:
        plan.status = BuddyPlan.Status.PARTLY
    else:
        plan.status = BuddyPlan.Status.DRAFT
    plan.save(update_fields=["status", "updated_at"])


# --- output -------------------------------------------------------------------------------------------------------

def _amount(it: PlanItem) -> Decimal:
    if it.state == PlanItem.State.BOOKED and it.result.get("amount"):
        return Decimal(it.result["amount"])
    o = caps.chosen(it)
    return Decimal(o["amount"]) if o.get("amount") else Decimal(0)


def itinerary(plan: BuddyPlan, items: dict) -> list[dict]:
    s = plan.slots
    start = date.fromisoformat(s["start"])
    days = s["nights"] + 1

    def pick(role, i=0):
        it = items.get(role)
        if not it or it.state in (PlanItem.State.SKIPPED, PlanItem.State.UNAVAILABLE) or not it.options:
            return None
        return it.options[it.chosen if i == 0 else min(i, len(it.options) - 1)]["title"] if (i == 0 or i < len(it.options)) else None

    acts = [x for x in [pick("activity"), pick("activity", 1), pick("activity", 2)] if x]
    acts = list(dict.fromkeys(acts))
    food, show, stay = pick("food"), pick("show"), pick("stay")
    out = []
    for d in range(days):
        day = start + timedelta(days=d)
        slots = []
        if d == 0:
            slots.append({"part": "Arrive", "text": " → ".join(x for x in [pick("travel_out"), pick("ride_arrival") and "ride to the hotel"] if x) or "Arrive"})
            if stay:
                slots.append({"part": "Check in", "text": stay})
            slots.append({"part": "Evening", "text": f"Dinner — {food}" if food else "Settle in"})
        elif d == days - 1:
            slots.append({"part": "Morning", "text": f"Check out of {stay}" if stay else "Pack up"})
            if acts[d - 1:d] and days > 2:
                slots.append({"part": "Before you leave", "text": acts[min(d - 1, len(acts) - 1)]})
            slots.append({"part": "Depart", "text": " → ".join(x for x in [pick("ride_departure") and "ride to the station / airport", pick("travel_back")] if x) or "Head home"})
        else:
            a = acts[(d - 1) % len(acts)] if acts else "Free time to explore"
            slots += [{"part": "Morning", "text": a}, {"part": "Afternoon", "text": acts[d % len(acts)] if len(acts) > 1 else "Lunch and a slow afternoon"},
                      {"part": "Evening", "text": f"Movie — {show}" if show and d == 1 else (f"Dinner — {food}" if food else "Evening out")}]
        out.append({"label": f"Day {d + 1} · {day:%a %d %b}".replace(" 0", " "), "slots": slots})
    return out


def out(plan: BuddyPlan) -> dict:
    items = list(plan.items.all())
    by_role = {i.role: i for i in items}
    exact = estimate = booked = Decimal(0)
    rows = []
    for it in sorted(items, key=lambda x: x.position):
        live = caps.REGISTRY[it.service].live(it) if it.state == PlanItem.State.BOOKED else None
        counted = it.state in ACTIVE_STATES and it.options
        amt = _amount(it) if counted else Decimal(0)
        o = caps.chosen(it)
        if it.state == PlanItem.State.BOOKED:
            booked += amt
        elif counted and o.get("price_kind") == "exact":
            exact += amt
        elif counted:
            estimate += amt
        rows.append({"id": str(it.id), "role": it.role, "service": it.service, "title": it.title, "icon": ROLE[it.role][2], "state": it.state,
                     "state_label": it.get_state_display(), "live": live, "options": it.options, "chosen": it.chosen, "note": it.note, "error": it.error,
                     "result": it.result, "lifecycle": caps.REGISTRY[it.service].lifecycle})
    s = plan.slots
    budget = Decimal(s["budget"]) * (s.get("people") or 1 if s.get("budget_per_person") else 1) if s.get("budget") else None
    total = exact + estimate + booked
    start = date.fromisoformat(s["start"])
    styles = s.get("styles") or {}
    return {
        "id": str(plan.id), "title": plan.title, "status": plan.status, "status_label": plan.get_status_display(),
        "summary": {"city": (caps.city(s["city"]).name if caps.city(s["city"]) else s["city"]), "from": s.get("origin_name") or "",
                    "dates": f"{start:%a %d %b} – {start + timedelta(days=s['nights']):%a %d %b}".replace(" 0", " "), "nights": s["nights"],
                    "people": s["people"], "style": caps.TIER_LABEL.get(s.get("style") or "comfort"),
                    "mixed": {k: caps.TIER_LABEL[v] for k, v in styles.items() if v and v != (s.get("style") or "comfort")}},
        "items": rows,
        "totals": {"exact": f"{exact:.2f}", "estimate": f"{estimate:.2f}", "booked": f"{booked:.2f}", "total": f"{total:.2f}",
                   "budget": f"{budget:.2f}" if budget else None, "remaining": f"{budget - total:.2f}" if budget else None,
                   "has_estimates": estimate > 0},
        "days": itinerary(plan, by_role),
        "pending": [r["id"] for r in rows if r["state"] in ("proposed", "failed", "later") and r["options"]],
        "updated_at": plan.updated_at.isoformat(),
    }


def list_out(customer) -> list[dict]:
    return [{"id": str(p.id), "title": p.title, "status": p.status, "status_label": p.get_status_display(), "updated_at": p.updated_at.isoformat()}
            for p in BuddyPlan.objects.filter(customer=customer).exclude(status=BuddyPlan.Status.CLOSED)[:20]]


def touch(plan: BuddyPlan) -> None:
    plan.updated_at = timezone.now()
    plan.save(update_fields=["updated_at"])

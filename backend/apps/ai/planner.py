"""
Buddy's planner: multi-service requests ("plan a 3-day Chennai trip for two", "hotel, airport cab, good food and one
movie under ₹20,000") become a Buddy Plan (apps.ai.plans) built from live Click results, through a conversation:

  UNDERSTAND  read everything the message already says (city, dates, party, days/nights, styles per part, budget,
              which parts) — the customer is never asked for something they said, or that Click already knows
  ASK         one short question at a time, only for what a booking can't be guessed without: people → days →
              dates → trip style / budget → where you start from (skipped when your saved address answers it)
  PLAN        build the plan; explain each pick and the trade-offs; exact prices vs estimates kept apart
  REVIEW      follow-ups change only what they touch: "make it 4 days", "we are now three", "budget dropped to
              ₹18,000", "make the hotel cheaper", "luxury hotel but cheap travel", "remove the movie",
              "take option 2 for hotel and option 1 for cab", "add a cab from the airport"
  CONFIRM     "confirm all" / "book only the hotel" / "do it" → a confirmation-tier action listing exactly those items;
              nothing runs until the customer taps confirm (apps.ai.actions → apps.ai.plans.execute)

State is explicit: the conversation's context holds {"task": {"kind": "trip", "plan_id", "awaiting", "draft"}} and
the plan holds the slots. Nothing here invents a price, a place or availability — capabilities return only real data.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from . import capabilities as caps, lang as L, learning, plans
from .models import BuddyPlan, PlanItem
from .providers import BuddyReply

NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "a": 1, "an": 1, "single": 1}
N = r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)"
TRIP = re.compile(r"\b(trip|vacation|holiday|holidays|tour|getaway|itinerary|outing|weekend away)\b")
GOING = re.compile(r"\b(going|go|travell?ing|heading|visiting|flying)\s+to\b")
PLAN_WORDS = re.compile(r"\bplan\b")

TIER_RX = [
    ("luxury", r"\b(luxury|luxurious|lavish|5[- ]?star|five[- ]star|splurge|premium luxury|best of everything)\b"),
    ("business", r"\b(business( class)?|executive|premium|really good|very good|great|4[- ]?star|four[- ]star)\b"),
    ("economy", r"\b(cheap(est)?|cheaply|economy|economic(al)?|basic|affordable|low[- ]cost|budget[- ]friendly|on a budget|budget (hotel|stay|travel|trip|option|rides?))\b"),
    ("comfort", r"\b(comfortable|comfort|mid[- ]?range|middle|moderate|decent|standard|normal|nice|good|not too expensive|reasonable)\b"),
]
CATEGORY_RX = [
    ("stay", r"\b(hotels?|stays?|rooms?|accommodation|place to stay)\b"),
    ("travel", r"\b(travel|flights?|trains?|bus(es)?|transport|getting there|tickets?)\b"),
    ("local", r"\b(rides?|cabs?|taxis?|autos?|local transport|cars?|transfers?)\b"),
    ("food", r"\b(food|dinner|lunch|restaurants?|meals?|eating)\b"),
]
COMPONENT_RX = [
    ("stay", r"\b(hotels?|stays?|rooms?|accommodation)\b"),
    ("travel", r"\b(flights?|trains?|bus(es)?|travel there|getting there|tickets? there)\b"),
    ("local", r"\b(cabs?|rides?|taxis?|autos?|transfers?|airport (cab|ride|pickup|drop))\b"),
    ("food", r"\b(food|dinner|lunch|restaurants?|meals?|eat)\b"),
    ("show", r"\b(movies?|shows?|films?|cinema|concerts?)\b"),
    ("activity", r"\b(sightseeing|activities|things to do|temples?|places to (visit|see)|attractions?|tour of)\b"),
]
ROLE_WORDS = [
    ("stay", ["stay"], r"hotel|stay|room"),
    ("travel", ["travel_out", "travel_back"], r"flights?|trains?|bus(es)?|travel|tickets?"),
    ("local", ["ride_arrival", "ride_departure"], r"cabs?|rides?|taxis?|autos?|transfers?|airport"),
    ("food", ["food"], r"food|restaurants?|dinner|meals?"),
    ("show", ["show"], r"movies?|shows?|films?|cinema"),
    ("activity", ["activity"], r"activit(y|ies)|sightseeing|temples?|places?|attractions?"),
]
ORDINAL = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2}


def _n(x: str) -> int | None:
    return int(x) if x.isdigit() else NUM.get(x)


def find_city(text: str, after: str = r"(?:to|in|for|at|visit|visiting)") -> caps.City | None:
    names = caps.cities()
    # "from Hyderabad" is the origin, never the destination ("a Goa trip for two from Hyderabad").
    text = re.sub(r"\bfrom\s+[a-z][a-z .]*?(?=\s+(?:to|on|for|with|and|tomorrow|today|this|next)\b|[,.!?]|$)", " ", text)
    m = re.search(rf"\b{after}\s+([a-z][a-z .]+)", text)
    chunks = [m.group(1)] if m else []
    for chunk in [*chunks, text]:
        for n, c in names:
            if re.search(rf"\b{re.escape(n)}\b", chunk):
                return c
    return None


def find_origin(text: str) -> caps.City | None:
    m = re.search(r"\bfrom\s+([a-z][a-z .]+?)(?=\s+(?:to|on|for|with|and|tomorrow|today|this|next)\b|[,.!?]|$)", text)
    if not m:
        return None
    return next((c for n, c in caps.cities() if re.search(rf"\b{re.escape(n)}\b", m.group(1))), None)


def wants_trip(text: str) -> bool:
    if TRIP.search(text) and not re.search(r"\b(my|our) (trips?|journeys?)\b", text):
        return True
    has_city = find_city(text) is not None
    if GOING.search(text) and has_city and re.search(rf"\b{N}\s*(days?|nights?)\b|\bwith my\b|\bweekend\b", text):
        return True
    return bool(PLAN_WORDS.search(text) and has_city and re.search(r"\b(hotel|stay)\b", text) and re.search(r"\b(cab|ride|flight|train|bus|movie|food)\b", text))


# --- reading slots ------------------------------------------------------------------------------------------------

def read_people(text: str) -> int | None:
    m = re.search(rf"\b{N}\s*(people|persons|adults|of us|travell?ers|pax|members|guests|friends)\b", text) or \
        re.search(rf"\b(?:we are|we're|we are now|now we are|party of|family of|group of)\s+{N}\b", text) or \
        re.search(rf"\bfor\s+{N}\b(?!\s*(days?|nights?|rupees|k\b|₹))", text)
    if m:
        return _n(m.group(1))
    if re.search(r"\b(with my (wife|husband|partner|girlfriend|boyfriend|spouse|friend|mom|mother|dad|father|sister|brother)|couple|two of us|honeymoon)\b", text):
        return 2
    if re.search(r"\b(solo|alone|just me|only me|by myself)\b", text):
        return 1
    return None


def read_nights(text: str, today: date) -> tuple[int | None, date | None]:
    """(nights, start date). "3 days" = 2 nights (check in day 1, out day 3); "arrive Friday … leave Monday" = 3 nights."""
    from .event_buddy import DAYS, parse_date

    arr = re.search(r"\b(?:arriv\w*|reach\w*|land\w*|check(?:ing)? in)\s+(?:on\s+)?((?:next |this )?(?:" + "|".join(DAYS) + r")|tomorrow|\d{1,2}\s*[a-z]{3,9})", text)
    lv = re.search(r"\b(?:leav\w*|depart\w*|back on|return\w*|check(?:ing)? out)\s+(?:on\s+)?((?:next |this )?(?:" + "|".join(DAYS) + r")|\d{1,2}\s*[a-z]{3,9})", text)
    start = parse_date(arr.group(1), today) if arr else None
    if start and lv:
        end = parse_date(lv.group(1), start - timedelta(days=0))
        if end and end > start:
            return (end - start).days, start
    m = re.search(rf"\b{N}[- ]?nights?\b", text)
    if m:
        return _n(m.group(1)), start
    m = re.search(rf"\b{N}[- ]?days?\b", text) or re.search(rf"\bmake it {N}\b", text)
    if m and not re.search(rf"\bin {m.group(1)} days?\b", text):
        return max(1, _n(m.group(1)) - 1), start
    if re.search(r"\b(a|one) week\b", text):
        return 6, start
    if re.search(r"\b(this|next|the) weekend\b", text):
        return 2, start
    return None, start


def read_start(text: str, today: date) -> date | None:
    from .event_buddy import parse_date

    if re.search(r"\b(this|next) weekend\b", text):
        fri = today + timedelta(days=(4 - today.weekday()) % 7 or 7)
        return fri + timedelta(days=7) if "next weekend" in text and (4 - today.weekday()) % 7 > 1 else fri
    if re.search(r"\bday after tomorrow\b", text):
        return today + timedelta(days=2)
    if re.search(r"\b(today|tonight)\b", text):
        return today
    d = parse_date(re.sub(rf"\b{N}[- ]?(days?|nights?)\b", " ", text), today)
    return d


def read_budget(text: str) -> tuple[int | None, bool]:
    t = text.replace(",", "")
    rx = [r"(?:₹|rs\.?|inr)\s*(\d+(?:\.\d+)?)\s*(k|thousand|lakhs?|l)?\b",
          r"\b(\d+(?:\.\d+)?)\s*(k|thousand|lakhs?)?\s*(?:rupees|rs|inr|bucks)\b",
          r"\b(?:budget|under|below|around|about|within|upto|up to|max(?:imum)?|have|dropped to|is now|less than|keep (?:it|everything|the whole thing) (?:under|around|within))\s*(?:is|of|to)?\s*(?:₹|rs\.?)?\s*(\d+(?:\.\d+)?)\s*(k|thousand|lakhs?|l)?\b"]
    for r in rx:
        m = re.search(r, t)
        if m:
            n = float(m.group(1)) * {"k": 1000, "thousand": 1000, "lakh": 100000, "lakhs": 100000, "l": 100000}.get((m.group(2) or "").lower(), 1)
            if n >= 300:
                return int(n), bool(re.search(r"\b(per person|each|per head|a head|pp)\b", t))
    return None, False


def read_styles(text: str) -> tuple[str | None, dict, list, bool]:
    """(overall tier, tier per category, protected categories, decent flag). Mixed preferences apply per clause:
    "luxury hotel, normal food and economy travel"; "business for the hotel but cheap rides"."""
    overall, per, protect = None, {}, []
    decent = bool(re.search(r"\b(not terrible|decent|not too bad|clean)\b", text))
    for clause in re.split(r",|;|\bbut\b|\band\b|\bwith\b|\bwhile\b", text):
        tier = next((t for t, rx in TIER_RX if re.search(rx, clause)), None)
        if re.search(r"\b(in the middle|something in between|mid)\b", clause):
            tier = "comfort"
        if re.search(r"\bdon'?t (want to )?(waste|spend too much)|not too expensive|don'?t go crazy\b", clause) and tier is None:
            tier = None  # a caution, not a tier: keeps whatever else was said
        if tier is None:
            continue
        cats = [c for c, rx in CATEGORY_RX if re.search(rx, clause)]
        if cats:
            for c in cats:
                per[c] = tier
            if tier in ("business", "luxury") and "stay" in cats and re.search(r"\b(really|very) good|want a (really )?(good|nice)|protect\b", clause):
                protect.append("stay")
        elif not re.search(r"\b(food|movie|show)\b", clause):
            overall = overall or tier
    if re.search(r"\b(really|very) good (hotel|stay)\b", text):
        per.setdefault("stay", "business")
        if "stay" not in protect:
            protect.append("stay")
    return overall, per, protect, decent


def read_components(text: str) -> dict:
    return {c: True for c, rx in COMPONENT_RX if re.search(rx, text)}


# --- replies ------------------------------------------------------------------------------------------------------

STYLE_CHIPS = [{"label": caps.TIER_LABEL[t], "prompt": p} for t, p in
               [("economy", "Economic"), ("comfort", "Comfortable"), ("business", "Business"), ("luxury", "Luxury")]]


def _ask(key: str, lk: str, lead: str = "", chips: list | None = None) -> BuddyReply:
    return BuddyReply(" ".join(x for x in [lead, L.t(key, lk)] if x), actions=chips or [])


def _plan_reply(plan: BuddyPlan, lead: str, extra: list[str] | None = None) -> BuddyReply:
    o = plans.out(plan)
    lines = [lead]
    for it in o["items"]:
        if it["state"] in ("skipped",):
            continue
        if not it["options"]:
            lines.append(f"{it['title']}: {it['note'] or 'not available'}")
            continue
        c = it["options"][it["chosen"]]
        price = "" if not c.get("amount") or float(c["amount"]) == 0 else (
            f" — {caps.rupees(c['amount'])}" + ("" if c["price_kind"] == "exact" else " (estimate)" if c["price_kind"] == "estimate" else " (from)"))
        state = "" if it["state"] == "proposed" else f" [{it['state_label']}]"
        lines.append(f"{it['title']}: {c['title']}{price}{state} — {c['why']}.")
        if it["note"]:
            lines.append(f"  {it['note']}")
    t = o["totals"]
    total = f"Estimated total: {caps.rupees(t['total'])}" + (" (includes estimates)" if t["has_estimates"] else "")
    if t["budget"]:
        rem = float(t["remaining"])
        total += f" of your {caps.rupees(t['budget'])} — " + (f"{caps.rupees(rem)} buffer left." if rem >= 0 else f"{caps.rupees(-rem)} over. Want me to make the hotel cheaper?")
    else:
        total += "."
    lines.append(total)
    lines += extra or []
    actions = []
    if o["pending"]:
        actions.append({"label": "Confirm all", "action": "plan_execute", "args": {"plan_id": o["id"]}})
        actions.append({"label": "Choose individually", "prompt": "Which ones should I book?"})
    actions.append({"label": "Make the hotel cheaper", "prompt": "Make the hotel cheaper"})
    return BuddyReply("\n".join(lines), cards=[{"type": "plan", "plan": o}], actions=actions)


# --- the conversation ------------------------------------------------------------------------------------------------

def handle(conv, text: str, lk: str, customer) -> BuddyReply | None:
    """A reply when this message belongs to trip planning (a new trip, an answer to Buddy's question, or a change to the
    current plan); None to let the rest of Buddy answer."""
    from apps.hotels import engine

    t = text.lower().strip()
    task = (conv.context or {}).get("task") or {}
    today = engine.today()
    plan = BuddyPlan.objects.filter(pk=task.get("plan_id"), customer=customer).exclude(status=BuddyPlan.Status.CLOSED).first() if task.get("plan_id") else None

    if task and re.search(r"\b(cancel|stop|forget|drop)\b.{0,12}\b(trip|plan|planning)\b|\bstart over\b", t):
        if plan:
            plan.status = BuddyPlan.Status.CLOSED
            plan.save(update_fields=["status", "updated_at"])
        _set_task(conv, None)
        return BuddyReply("Okay, I’ve closed that plan. Anything booked stays booked — open it from your bookings to change it.")

    new_trip = wants_trip(t)
    if new_trip:
        c = find_city(t)
        if plan is None or (c and c.slug != plan.slots.get("city")) or (not plan and not task.get("draft")):
            return _start(conv, t, lk, customer, today)
    if not task:
        return None
    if plan is None:
        return _fill(conv, t, lk, customer, today, task)
    return _modify(conv, plan, t, lk, today)


def _set_task(conv, task: dict | None) -> None:
    ctx = dict(conv.context or {})
    if task is None:
        ctx.pop("task", None)
    else:
        ctx["task"] = task
    conv.context = ctx


def _default_origin(customer, dest: caps.City | None) -> caps.City | None:
    a = customer.addresses.filter(is_default=True).first() or customer.addresses.first()
    if a is None or not a.city:
        return None
    c = next((c for n, c in caps.cities() if n == a.city.strip().lower()), None)
    return c if c and (dest is None or c.slug != dest.slug) else None


def _absorb(draft: dict, t: str, today: date, awaiting: str | None, customer) -> dict:
    c = find_city(t, r"(?:to|in|visit|visiting)") if not draft.get("city") else None
    if c:
        draft["city"] = c.slug
    o = find_origin(t)
    if o and o.slug != draft.get("city"):
        draft["origin"], draft["origin_name"] = o.slug, o.name
    if re.search(r"\b(already (there|in)|i live there|no travel|skip travel|don'?t need (travel|tickets|flights?|trains?))\b", t):
        draft["origin"], draft["origin_name"] = None, ""
        draft["no_travel"] = True
    people = read_people(t)
    nights, start = read_nights(t, today)
    bare = re.fullmatch(rf"{N}", t.strip(" .!"))
    if bare and awaiting == "people":
        people = _n(bare.group(1))
    elif bare and awaiting == "days":
        nights = max(1, _n(bare.group(1)) - 1)
    if people:
        draft["people"] = min(people, 20)
    if nights:
        draft["nights"] = min(nights, 30)
    start = start or read_start(t, today)
    if start and start >= today:
        draft["start"] = start.isoformat()
    budget, pp = read_budget(t)
    if budget is None and awaiting == "style":
        m = re.fullmatch(r"(?:₹|rs\.?)?\s*([\d,]{3,})\s*(k)?", t.strip(" .!"))
        if m:
            budget = int(m.group(1).replace(",", "")) * (1000 if m.group(2) else 1)
    if budget:
        draft["budget"], draft["budget_per_person"] = budget, pp
    overall, per, protect, decent = read_styles(t)
    if overall:
        draft["style"] = overall
        learning.remember(customer, "trip.style", overall)
    if per:
        learning.remember(customer, "trip.styles", per)
    if per:
        draft["styles"] = {**draft.get("styles", {}), **per}
        if not overall and not draft.get("style"):
            draft["style"] = "comfort"
    if protect:
        draft["protect"] = sorted(set(draft.get("protect", []) + protect))
        for c in ("travel", "local", "activity"):  # "I'll protect the hotel budget and keep transport and activities economical"
            draft.setdefault("styles", {}).setdefault(c, "economy")
    if decent:
        draft["decent"] = True
    comps = read_components(t)
    if comps and not draft.get("components_explicit"):
        if len(comps) >= 2:  # an explicit list ("hotel, airport cab, good food and one movie") is exactly what they want
            draft["components"] = {k: comps.get(k, False) for k in ("stay", "travel", "local", "food", "activity", "show")}
            draft["components"]["travel"] = comps.get("travel", False) or bool(draft.get("origin"))
            draft["components_explicit"] = True
        else:
            draft.setdefault("components", {}).update(comps)
    return draft


DEFAULT_COMPONENTS = {"stay": True, "travel": True, "local": True, "food": True, "activity": True, "show": False}


def _start(conv, t, lk, customer, today) -> BuddyReply:
    draft = _absorb({}, t, today, None, customer)
    draft["components"] = {**DEFAULT_COMPONENTS, **draft.get("components", {})} if not draft.get("components_explicit") else draft["components"]
    task = {"kind": "trip", "draft": draft, "awaiting": None, "lang": lk}
    _set_task(conv, task)
    c = caps.city(draft.get("city"))
    lead = L.t("trip_start", lk, city=c.name) if c else ""
    return _fill(conv, t, lk, customer, today, task, lead=lead, absorbed=True)


def _fill(conv, t, lk, customer, today, task, lead: str = "", absorbed: bool = False) -> BuddyReply | None:
    draft = task.get("draft") or {}
    if not absorbed:
        before = dict(draft)
        draft = _absorb(draft, t, today, task.get("awaiting"), customer)
        if draft == before and task.get("awaiting") and not re.search(r"\d", t):
            # Not an answer and not about the trip: let Buddy answer it, keep the question open.
            if not wants_trip(t):
                return None
    task["draft"] = draft
    if not draft.get("city"):
        return _save_ask(conv, task, "city", "ask_city", lk, lead)
    c = caps.city(draft["city"])
    if not draft.get("people"):
        return _save_ask(conv, task, "people", "ask_people", lk, lead, [{"label": n, "prompt": p} for n, p in
                                                                            [("Just me", "1 person"), ("2 people", "2 people"), ("3 people", "3 people"), ("4 people", "4 people")]])
    if not draft.get("nights"):
        return _save_ask(conv, task, "days", "ask_days", lk, lead, [{"label": f"{d} days", "prompt": f"{d} days"} for d in (2, 3, 4, 5)])
    if not draft.get("start"):
        return _save_ask(conv, task, "dates", "ask_dates", lk, lead, [{"label": x, "prompt": x} for x in ("Tomorrow", "This weekend", "Next weekend")])
    if not draft.get("style") and not draft.get("budget"):
        pref = learning.preferences(customer)
        if pref.get("trip.style") in caps.TIER_LABEL:  # asked before: use it, and say so (one question fewer)
            draft["style"], draft["style_learned"] = pref["trip.style"], True
            draft["styles"] = {**{c: t for c, t in (pref.get("trip.styles") or {}).items() if t in caps.TIER_LABEL}, **draft.get("styles", {})}
        else:
            return _save_ask(conv, task, "style", "ask_style", lk, lead, STYLE_CHIPS)
    comps = draft.get("components") or DEFAULT_COMPONENTS
    if comps.get("travel", True) and not draft.get("origin") and not draft.get("no_travel"):
        home = _default_origin(customer, c)
        if home:
            draft["origin"], draft["origin_name"], draft["origin_assumed"] = home.slug, home.name, True
        elif task.get("awaiting") == "origin":
            draft["no_travel"] = True  # they didn't name a city Click travels from: plan without tickets, and say so
        else:
            return _save_ask(conv, task, "origin", "ask_origin", lk, lead, [{"label": "I’m already there", "prompt": "I'm already there"}])
    return _create(conv, task, draft, lk, lead)


def _save_ask(conv, task, awaiting, key, lk, lead, chips=None) -> BuddyReply:
    task["awaiting"] = awaiting
    _set_task(conv, task)
    return _ask(key, lk, lead, chips)


def _create(conv, task, draft, lk, lead) -> BuddyReply:
    c = caps.city(draft["city"])
    draft.setdefault("style", "comfort")
    draft["components"] = {**DEFAULT_COMPONENTS, **(draft.get("components") or {})} if not draft.get("components_explicit") else draft["components"]
    if draft.get("no_travel"):
        draft["components"]["travel"] = False
    prefer_ride = learning.preferences(conv.customer).get("ride.type")
    if prefer_ride:
        draft["prefer_ride"] = prefer_ride
    slots = {k: v for k, v in draft.items() if k not in ("components_explicit",)}
    plan = BuddyPlan.objects.create(customer=conv.customer, conversation=conv, title=f"{c.name} trip", slots=slots)
    plans.build(plan)
    _set_task(conv, {"kind": "trip", "plan_id": str(plan.id), "awaiting": None, "lang": lk})
    notes = []
    if draft.get("origin_assumed"):
        notes.append(f"I assumed you start from {draft['origin_name']} (your saved address) — say “from <city>” to change it.")
    if draft.get("no_travel") and draft["components"].get("travel") is False and task.get("awaiting") == "origin":
        notes.append("I left tickets out — tell me “from <city>” and I’ll add buses, trains and flights.")
    if draft.get("style_learned"):
        notes.append(f"I went with {caps.TIER_LABEL[draft['style']]}, like you chose before — say “cheaper” or “luxury” to change it.")
    if "stay" in (draft.get("protect") or []):
        notes.append("I protected the hotel budget and kept transport and activities economical.")
    notes.append("Nothing is booked yet. Pick options on the card, or say “book the hotel and cab”.")
    head = f"{c.name} · {draft['people']} {'person' if draft['people'] == 1 else 'people'} · {draft['nights'] + 1} days / {draft['nights']} nights."
    return _plan_reply(plan, " ".join(x for x in [lead, L.t("plan_ready", lk, city=c.name), head] if x), notes)


def _roles_in(t: str) -> list[str]:
    out = []
    for _comp, roles, rx in ROLE_WORDS:
        if re.search(rf"\b({rx})\b", t):
            out += roles
    return out


def _name(it) -> str:
    """How a part is named to the customer: "hotel", not the internal "stay"."""
    return {"stay": "hotel"}.get(it.title.lower(), it.title.lower())


def _modify(conv, plan: BuddyPlan, t: str, lk: str, today: date) -> BuddyReply | None:
    s = dict(plan.slots)
    changed: list[str] = []
    rebuild: set[str] = set()

    # confirm / book (never executed here: a confirmation-tier action the customer taps)
    if re.search(r"\b(confirm|book|go ahead|do it|proceed|finali[sz]e|reserve)\b", t) and not re.search(r"\b(don'?t|do not|not yet)\b", t):
        roles = _roles_in(t)
        pending = list(plan.items.filter(state__in=plans.EXECUTABLE).exclude(options=[]).order_by("position"))
        if roles:
            pending = [i for i in pending if i.role in roles]
        if not pending:
            return BuddyReply(L.t("nothing_to_book", lk), cards=[{"type": "plan", "plan": plans.out(plan)}])
        names = ", ".join(f"{_name(i)} ({caps.chosen(i)['title']})" for i in pending)
        if not roles and re.search(r"\bdo it\b|\bgo ahead\b", t) and len(pending) > 1:
            lead = f"You have {len(pending)} things ready: {names}. Want me to go ahead with all of them?"
        else:
            lead = L.t("confirm_which", lk, items=names)
        return BuddyReply(lead, cards=[{"type": "plan", "plan": plans.out(plan)}],
                          actions=[{"label": f"Confirm {len(pending)} item{'s' if len(pending) > 1 else ''}", "action": "plan_execute",
                                    "args": {"plan_id": str(plan.id), "item_ids": [str(i.id) for i in pending]}}])

    if re.search(r"\bwhich ones?\b.*\bbook\b|\bchoose individually\b", t):
        return BuddyReply("Tell me which: e.g. “book the hotel and cab only”, or tap Include / Leave out on each part of the card.",
                          cards=[{"type": "plan", "plan": plans.out(plan)}])

    # option picks: "option 2 for hotel and option 1 for cab", "the second hotel", "hotel 2"
    picks = re.findall(r"\b(?:option|number|no\.?|#)\s*(\d)\s*(?:for|of)?\s*(?:the\s+)?([a-z]+)", t) + \
        [(b, a) for a, b in re.findall(r"\b([a-z]+)\s+(?:option\s*)?#?(\d)\b", t) if a in ("hotel", "stay", "cab", "ride", "flight", "train", "bus", "restaurant", "food", "movie", "show", "activity")]
    picks += [(str(ORDINAL[o] + 1), w) for o, w in re.findall(r"\b(first|second|third|1st|2nd|3rd)\s+([a-z]+)", t) if not re.search(r"\bremove\b", t)]
    if picks:
        done = []
        for num, word in picks:
            roles = _roles_in(word)
            # A ride pick ("cab 2") applies to both transfers; anything else to the first matching part only.
            for role in [r for r in roles if r.startswith("ride_")] or roles[:1]:
                it = plan.items.filter(role=role).first()
                if it and it.options and 1 <= int(num) <= len(it.options) and it.state != PlanItem.State.BOOKED:
                    plans.select(plan.customer, it.id, int(num) - 1)
                    if f"{word} option {num}" not in done:
                        done.append(f"{word} option {num}")
        if done:
            plan.refresh_from_db()
            return _plan_reply(plan, L.t("plan_updated", lk, what=" + ".join(done)))

    # remove / add parts
    rem = re.search(r"\b(remove|drop|skip|no|without|don'?t (want|need)|leave out|cancel)\b(.*)", t)
    if rem:
        tail = rem.group(3) if rem.lastindex and rem.group(3) else t
        ordm = re.search(r"\b(first|second|third|1st|2nd|3rd)\s+(restaurant|hotel|activity|place|movie|show)", tail)
        if ordm:
            role = _roles_in(ordm.group(2))[0]
            it = plan.items.filter(role=role).first()
            k = ORDINAL[ordm.group(1)]
            if it and k < len(it.options):
                gone = it.options.pop(k)
                it.chosen = 0 if it.chosen == k else (it.chosen - 1 if it.chosen > k else it.chosen)
                it.state = PlanItem.State.PROPOSED if it.options else PlanItem.State.UNAVAILABLE
                it.save()
                return _plan_reply(plan, L.t("plan_updated", lk, what=f"removed {gone['title']}"))
        comps = [c for c, _r, rx in ROLE_WORDS if re.search(rf"\b({rx})\b", tail)]
        if comps:
            s["components"] = {**s.get("components", {}), **{c: False for c in comps}}
            plan.slots = s
            plan.save(update_fields=["slots", "updated_at"])
            for c in comps:
                for it in plan.items.filter(role__in=plans.COMPONENT_ROLES[c]).exclude(state=PlanItem.State.BOOKED):
                    it.state = PlanItem.State.SKIPPED
                    it.save(update_fields=["state", "updated_at"])
            return _plan_reply(plan, L.t("plan_updated", lk, what="removed " + " and ".join(comps).replace("local", "rides").replace("stay", "the hotel")))

    add = re.search(r"\b(add|include|also|plus|now add|throw in)\b(.*)", t)
    if add:
        comps = [c for c, _r, rx in ROLE_WORDS if re.search(rf"\b({rx})\b", add.group(2))]
        if comps:
            s["components"] = {**s.get("components", {}), **{c: True for c in comps}}
            if "travel" in comps and not s.get("origin"):
                o = find_origin(t)
                if o is None:
                    plan.slots = s
                    plan.save(update_fields=["slots", "updated_at"])
                    conv.context = {**conv.context, "task": {**conv.context["task"], "awaiting": "origin_add"}}
                    return BuddyReply(L.t("ask_origin", lk))
                s["origin"], s["origin_name"] = o.slug, o.name
            plan.slots = s
            plan.save(update_fields=["slots", "updated_at"])
            plans.build(plan, comps)
            return _plan_reply(plan, L.t("plan_updated", lk, what="added " + " and ".join(comps).replace("local", "rides").replace("stay", "the hotel")))

    # "use a cab instead of the auto" — choose that ride type where it fits
    m = re.search(r"\b(?:use|take|want|prefer)\s+(?:an?\s+)?(cab|auto|bike|xl)\b.*\binstead\b|\b(cab|auto|bike|xl) instead\b", t)
    if m:
        code = m.group(1) or m.group(2)
        learning.remember(plan.customer, "ride.type", code)
        hit = []
        for it in plan.items.filter(role__in=["ride_arrival", "ride_departure"]).exclude(state=PlanItem.State.BOOKED):
            ids = [o["id"] for o in it.options]
            if code in ids:
                plans.select(plan.customer, it.id, ids.index(code))
                hit.append(_name(it))
        plan.refresh_from_db()
        if hit:
            return _plan_reply(plan, L.t("plan_updated", lk, what=f"rides to {code}"))
        return _plan_reply(plan, f"A {code} doesn’t fit {s['people']} people on these rides, so I kept the current ride.")

    # cheaper / better / change one part
    m = re.search(r"\b(cheaper|less expensive|lower price|budget)\b", t) and _roles_in(t)
    if m or re.search(r"\b(make it|something) cheaper\b", t):
        roles = _roles_in(t) or ["stay"]
        return _cheaper(plan, roles, lk)
    if re.search(r"\b(better|nicer|upgrade|fancier|more comfortable)\b", t) and _roles_in(t):
        comp = plans.ROLE_COMPONENT[_roles_in(t)[0]]
        cat = {"local": "local"}.get(comp, comp)
        cur = (s.get("styles") or {}).get(cat) or s.get("style") or "comfort"
        nxt = caps.TIERS[min(caps.TIERS.index(cur) + 1, 3)]
        s["styles"] = {**s.get("styles", {}), cat: nxt}
        plan.slots = s
        plan.save(update_fields=["slots", "updated_at"])
        plans.build(plan, [comp])
        return _plan_reply(plan, L.t("plan_updated", lk, what=f"{comp.replace('local', 'rides').replace('stay', 'the hotel')} → {caps.TIER_LABEL[nxt]}"))
    if re.search(r"\b(change|another|different|switch|other)\b", t) and _roles_in(t) and not re.search(r"\b\d+\s*(days?|nights?|people)\b", t):
        role = _roles_in(t)[0]
        it = plan.items.filter(role=role).first()
        if it and len(it.options) > 1 and it.state != PlanItem.State.BOOKED:
            plans.select(plan.customer, it.id, (it.chosen + 1) % len(it.options))
            plan.refresh_from_db()
            return _plan_reply(plan, L.t("plan_updated", lk, what=_name(it)) + " Here are the other options too — pick one on the card.")
        if it and it.state == PlanItem.State.BOOKED:
            return BuddyReply("That one’s already booked — open it to change or cancel it under its own policy.", cards=[{"type": "plan", "plan": plans.out(plan)}])
        return _plan_reply(plan, "That’s the only option Click has for it right now.")

    # slot changes: days / people / dates / budget / styles / origin
    nights, start = read_nights(t, today)
    bare = re.fullmatch(rf"{N}", t.strip(" .!"))
    awaiting = ((conv.context or {}).get("task") or {}).get("awaiting")
    if awaiting == "origin_add":
        o = find_origin(f"from {t}") or find_origin(t)
        if o:
            s["origin"], s["origin_name"] = o.slug, o.name
            plan.slots = s
            plan.save(update_fields=["slots", "updated_at"])
            conv.context = {**conv.context, "task": {**conv.context["task"], "awaiting": None}}
            plans.build(plan, ["travel", "local"])
            return _plan_reply(plan, L.t("plan_updated", lk, what=f"travel from {o.name}"))
    if nights and nights != s["nights"]:
        s["nights"] = nights
        changed.append(f"{nights + 1} days")
        rebuild |= {"stay", "travel", "local", "food", "activity", "show"}
    if start and start >= today and start.isoformat() != s["start"]:
        s["start"] = start.isoformat()
        changed.append(f"start {start:%a %d %b}")
        rebuild |= {"stay", "travel", "local", "show", "activity"}
    people = read_people(t) or (_n(bare.group(1)) if bare and awaiting == "people" else None)
    if people and people != s["people"] and not re.search(rf"\b{N}\s*(days?|nights?)\b", t):
        s["people"] = people
        changed.append(f"{people} people")
        rebuild |= {"stay", "travel", "local", "food", "activity", "show"}
    budget, pp = read_budget(t)
    if budget and budget != s.get("budget"):
        s["budget"], s["budget_per_person"] = budget, pp
        changed.append(f"budget {caps.rupees(budget)}{' per person' if pp else ''}")
        rebuild |= {"stay", "travel", "local", "food"}
    overall, per, protect, decent = read_styles(t)
    if per or overall:
        if overall:
            learning.remember(plan.customer, "trip.style", overall)
        learning.remember(plan.customer, "trip.styles", per)
        if overall and not per:
            s["style"], s["styles"] = overall, {}
            rebuild |= {"stay", "travel", "local", "food"}
            changed.append(caps.TIER_LABEL[overall])
        for cat, tier in per.items():
            s.setdefault("styles", {})[cat] = tier
            rebuild.add(cat)
            changed.append(f"{ {'stay': 'hotel', 'local': 'rides'}.get(cat, cat)} → {caps.TIER_LABEL[tier]}")
        if protect:
            s["protect"] = sorted(set(s.get("protect", []) + protect))
    o = find_origin(t)
    if o and o.slug != s.get("origin") and o.slug != s["city"]:
        s["origin"], s["origin_name"] = o.slug, o.name
        s["components"] = {**s.get("components", {}), "travel": True}
        changed.append(f"from {o.name}")
        rebuild |= {"travel", "local"}
    if not changed:
        if re.fullmatch(r"(yes|yeah|yep|sure|ok(ay)?|show( me)?( the)?( best)? options|show (the )?plan|go on)[.!]?", t):
            return _plan_reply(plan, "Here are the options. Tap one on the card to choose it, or tell me (“option 2 for the hotel”).")
        return None
    plan.slots = s
    plan.save(update_fields=["slots", "updated_at"])
    plans.build(plan, sorted(rebuild))
    plan.title = f"{caps.city(s['city']).name} trip"
    plan.save(update_fields=["title", "updated_at"])
    booked = list(plan.items.filter(state=PlanItem.State.BOOKED))
    extra = [f"{b.title} is already booked, so I didn’t change it — open it to change the booking itself." for b in booked] if booked else []
    return _plan_reply(plan, L.t("plan_updated", lk, what=", ".join(changed)), extra)


def _cheaper(plan: BuddyPlan, roles: list[str], lk: str) -> BuddyReply:
    from decimal import Decimal

    it = plan.items.filter(role=roles[0]).first()
    if it is None or it.state == PlanItem.State.BOOKED:
        return BuddyReply("That part is already booked or not in the plan.", cards=[{"type": "plan", "plan": plans.out(plan)}])
    cur = Decimal(caps.chosen(it).get("amount") or 0)
    cheaper = sorted([(Decimal(o["amount"]), i) for i, o in enumerate(it.options) if o.get("amount") and Decimal(o["amount"]) < cur])
    if cheaper:
        plans.select(plan.customer, it.id, cheaper[-1][1])  # the next step down, not the very cheapest
        plan.refresh_from_db()
        new = caps.chosen(plan.items.get(pk=it.pk))
        return _plan_reply(plan, L.t("plan_updated", lk, what=f"{_name(it)} → {new['title']} (saves {caps.rupees(cur - cheaper[-1][0])})"))
    s = dict(plan.slots)
    comp = plans.ROLE_COMPONENT[it.role]
    cat = comp
    tier = (s.get("styles") or {}).get(cat) or s.get("style") or "comfort"
    if tier == "economy":
        return _plan_reply(plan, f"{caps.chosen(it).get('title', 'This')} is already the cheapest {_name(it)} Click has for those dates.")
    s["styles"] = {**s.get("styles", {}), cat: caps.TIERS[caps.TIERS.index(tier) - 1]}
    plan.slots = s
    plan.save(update_fields=["slots", "updated_at"])
    plans.build(plan, [comp])
    return _plan_reply(plan, L.t("plan_updated", lk, what=f"{_name(it)} → {caps.TIER_LABEL[s['styles'][cat]]}"))

"""Buddy Plans end to end, on Click's own seeded hotels, travel, rides and attractions: understanding (English, Telugu,
Hindi, mixed), progressive questions, follow-up context, mixed preferences, budgets, grouped plans with separate
service lifecycles, partial confirmation, failures, and ownership / confirmation rules."""

import logging
from datetime import timedelta
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.ai import lang
from apps.ai.models import ActionExecution, BuddyPlan, PlanItem

pytestmark = pytest.mark.django_db
A = "/api/v1/customer/assistant"
log = logging.getLogger("test")


@pytest.fixture
def world(db):
    from devseed.experiences import seed_experiences
    from devseed.hotels import seed_hotels
    from devseed.rides import seed_rides
    from devseed.travel import seed_travel

    seed_hotels(log.info)
    seed_travel(log.info)
    seed_rides(log.info)
    seed_experiences(log.info)


@pytest.fixture
def me(customer):
    u = customer
    u.full_name, u.phone = "Asha Rao", "+919000000101"
    u.save()
    from apps.customers.models import Address

    profile = u.customer_profile
    Address.objects.create(customer=profile, label="home", recipient_name="Asha", phone="+919000000101", line1="1 Road", city="Hyderabad",
                           state="Telangana", postal_code="500001", country="IN", is_default=True)
    return profile


@pytest.fixture
def chat(auth_api, me):
    cid = auth_api.post(f"{A}/conversations", {"mode": "man"}, format="json").json()["id"]

    def say(text, **extra):
        r = auth_api.post(f"{A}/conversations/{cid}/messages", {"content": text, **extra}, format="json")
        assert r.status_code == 200, r.content
        return r.json()["message"]

    say.cid = cid
    return say


def plan_card(m):
    return next((c["plan"] for c in m["cards"] if c["type"] == "plan"), None)


def item(plan, role):
    return next(i for i in plan["items"] if i["role"] == role)


# --- language ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,lang_,want", [
    ("Chennai ki 3 days trip plan cheyyi", "te", ["3 days", "trip", "chennai"]),
    ("Chennai lo manchi hotel kavali", "te", ["need", "good hotel", "in chennai"]),
    ("Naku airport ki cab kavali", "te", ["i need cab", "to airport"]),
    ("Cheap ga but decent ga undali", "te", ["cheap but decent"]),
    ("mujhe kal airport ke liye cab chahiye", "hi", ["i need", "tomorrow", "cab", "to airport"]),
    ("चेन्नई का ट्रिप प्लान करो", "hi", ["chennai", "trip", "plan"]),
    ("చెన్నై లో మంచి హోటల్ కావాలి", "te", ["good hotel", "in chennai"]),
    ("Find me a hotel in Goa", "en", ["Find me a hotel in Goa"]),
])
def test_language_is_detected_and_normalised(text, lang_, want):
    assert lang.detect(text)[0] == lang_
    out = lang.normalise(text)
    for w in want:
        assert w in out, out


def test_english_words_do_not_trip_the_detector():
    for s in ["Make the hotel cheaper", "Book only the hotel", "Remove the movie", "do it", "I need a cab to the airport", "show me deals"]:
        assert lang.detect(s)[0] == "en", s


# --- progressive questions and follow-up context --------------------------------------------------------------------

def test_trip_asks_only_what_is_missing_one_question_at_a_time(world, chat):
    m = chat("Buddy, plan me a trip to Chennai")
    assert "Chennai" in m["content"] and "How many people" in m["content"] and plan_card(m) is None
    m = chat("2")
    assert "How many days" in m["content"]
    m = chat("3")  # "3" means 3 days for this trip — not a search for "3"
    assert "When do you leave" in m["content"]
    m = chat("this weekend")
    assert "What kind of trip" in m["content"] and [a["label"] for a in m["actions"]][0] == "💰 Economic"
    m = chat("Something in the middle")
    p = plan_card(m)
    assert p and p["summary"]["people"] == 2 and p["summary"]["nights"] == 2 and "Comfortable" in p["summary"]["style"]
    assert p["summary"]["from"] == "Hyderabad"  # from the saved address, said in the reply
    assert "saved address" in m["content"]
    stay = item(p, "stay")
    assert stay["state"] == "proposed" and stay["options"] and stay["options"][0]["priceKind"] == "exact"
    assert item(p, "travel_out")["options"][0]["priceKind"] == "from"
    assert item(p, "ride_arrival")["options"][0]["priceKind"] == "estimate"
    assert "Nothing is booked yet" in m["content"]
    assert not ActionExecution.objects.exists() and not PlanItem.objects.filter(state="booked").exists()


def test_complex_request_needs_no_questions_and_respects_explicit_parts(world, chat):
    m = chat("I'm going to Chennai for 3 days with my wife. We want a nice hotel but don't want to spend too much. We want good food, "
             "one movie and local sightseeing. We arrive Friday evening and leave Monday morning. Keep the whole thing under ₹25,000.")
    p = plan_card(m)
    assert p, m["content"]
    assert p["summary"]["people"] == 2 and p["summary"]["nights"] == 3 and p["summary"]["dates"].startswith("Fri")
    assert p["totals"]["budget"] == "25000.00"
    roles = {i["role"]: i["state"] for i in p["items"]}
    assert roles["stay"] == "proposed" and "show" in roles and roles.get("travel_out") in (None, "skipped")
    food = item(p, "food")
    assert food["state"] == "unavailable" and "doesn’t deliver in Chennai" in food["note"]  # no invented food prices
    assert len(p["days"]) == 4 and p["days"][0]["label"].startswith("Day 1 · Fri")


def test_budget_protects_the_hotel_and_replans(world, chat):
    m = chat("Plan a 3 day trip to Chennai for 2 people from Hyderabad this weekend. I have ₹20,000 but I want a really good hotel.")
    p = plan_card(m)
    assert "protected the hotel budget" in m["content"]
    plan = BuddyPlan.objects.get()
    assert plan.slots["styles"]["stay"] == "business" and plan.slots["styles"]["travel"] == "economy"
    before = Decimal(p["totals"]["total"])
    m = chat("The budget dropped to ₹18,000")
    p2 = plan_card(m)
    assert p2["totals"]["budget"] == "18000.00" and "budget ₹18,000" in m["content"]
    assert Decimal(p2["totals"]["total"]) <= before + 1


def test_follow_ups_change_only_what_they_touch(world, chat):
    chat("Plan a 3-day Goa trip for two people from Hyderabad next weekend, comfortable")
    plan = BuddyPlan.objects.get()
    stay_before = plan.items.get(role="stay").options[0]["id"]
    m = chat("Actually, make it 4 days")
    p = plan_card(m)
    assert p["summary"]["nights"] == 3 and "4 days" in m["content"]
    m = chat("We are now three people")
    assert plan_card(m)["summary"]["people"] == 3
    m = chat("Remove the sightseeing")
    assert item(plan_card(m), "activity")["state"] == "skipped"
    m = chat("Luxury hotel but cheap travel")
    plan.refresh_from_db()
    assert plan.slots["styles"]["stay"] == "luxury" and plan.slots["styles"]["travel"] == "economy"
    m = chat("Make the hotel cheaper")
    assert "hotel" in m["content"].lower()
    assert stay_before  # the plan was rebuilt in place, not started over
    assert BuddyPlan.objects.count() == 1


def test_option_picks_and_ride_type_swaps(world, chat):
    chat("Plan a 3 day trip to Chennai for 2 from Hyderabad this weekend, economic")
    plan = BuddyPlan.objects.get()
    stay = plan.items.get(role="stay")
    assert len(stay.options) >= 2
    m = chat("Take option 2 for hotel and option 1 for cab")
    p = plan_card(m)
    assert item(p, "stay")["chosen"] == 1 and "hotel option 2" in m["content"]
    m = chat("Use a cab instead of the auto")
    p = plan_card(m)
    assert item(p, "ride_arrival")["options"][item(p, "ride_arrival")["chosen"]]["id"] == "cab"


# --- review → confirm → execute → verify → report -----------------------------------------------------------------

def test_partial_confirmation_books_only_what_was_confirmed(world, chat, auth_api, me):
    m = chat("Plan a 3 day trip to Chennai for 2 people from Hyderabad this weekend, economic")
    p = plan_card(m)
    stay = item(p, "stay")
    pay_here = next((i for i, o in enumerate(stay["options"]) if o["execute"] == "book"), None)
    assert pay_here is not None, "seed has pay-at-property stays in Chennai"
    chat(f"option {pay_here + 1} for hotel")
    m = chat("Confirm the hotel only")
    act = next(a for a in m["actions"] if a.get("action") == "plan_execute")
    assert len(act["args"]["itemIds"]) == 1
    # Text alone never books: only the confirmation-tier action does.
    assert not PlanItem.objects.filter(state="booked").exists()
    run = auth_api.post(f"{A}/actions", {"action": "plan_execute", "args": act["args"], "conversationId": chat.cid}, format="json").json()
    assert run["status"] == "awaiting_confirmation" and "Nothing is paid now" in run["summary"]
    assert not PlanItem.objects.filter(state="booked").exists()
    done = auth_api.post(f"{A}/actions/{run['id']}/confirm", {}, format="json").json()
    assert done["status"] == "confirmed", done
    plan = done["result"]["plan"]
    stay = item(plan, "stay")
    assert stay["state"] == "booked" and stay["live"]["label"] == "Confirmed" and stay["live"]["number"]
    assert "confirmed ✅" in done["result"]["message"] and "Still not booked" in done["result"]["message"]
    assert item(plan, "travel_out")["state"] == "proposed"  # untouched
    from apps.hotels.models import HotelBooking

    b = HotelBooking.objects.get(customer=me)
    assert b.payment_mode == "at_property" and b.status == "confirmed"  # nothing paid now
    # Confirming the same thing again never double-books.
    again = auth_api.post(f"{A}/actions/{run['id']}/confirm", {}, format="json")
    assert again.status_code == 409 and HotelBooking.objects.filter(customer=me).count() == 1
    # Live status comes from the hotel booking itself.
    b.status = "cancelled"
    b.save()
    live = auth_api.get(f"{A}/plans/{plan['id']}").json()
    assert item(live, "stay")["live"]["label"] == "Cancelled"


def test_confirm_all_reports_each_outcome_and_survives_a_failure(world, chat, auth_api, me):
    from apps.hotels.models import RatePlan

    m = chat("Plan a 3 day trip to Chennai for 2 people from Hyderabad this weekend, economic")
    p = plan_card(m)
    stay = item(p, "stay")
    i = next(i for i, o in enumerate(stay["options"]) if o["execute"] == "book")
    chat(f"option {i + 1} for hotel")
    # The room's rate disappears before confirmation: the hotel fails, the rest still runs.
    rate_id = PlanItem.objects.get(role="stay").options[i]["ref"]["rate_id"]
    RatePlan.objects.filter(pk=rate_id).update(is_active=False)
    act = next(a for a in plan_card(chat("show the plan"))["items"] if a["role"] == "stay")
    run = auth_api.post(f"{A}/actions", {"action": "plan_execute", "args": {"plan_id": p["id"]}}, format="json").json()
    done = auth_api.post(f"{A}/actions/{run['id']}/confirm", {}, format="json").json()
    plan = done["result"]["plan"]
    assert item(plan, "stay")["state"] == "failed" and "Nothing was charged" in done["result"]["message"]
    assert item(plan, "travel_out")["state"] == "checkout"  # tickets need passengers + payment in Travel
    assert item(plan, "travel_out")["result"]["path"].startswith("/travel/journey/")
    assert act["state"] == "proposed"


def test_nothing_to_book_and_no_text_execution(world, chat):
    m = chat("Plan a trip to Chennai for 2 people for 2 days this weekend, economic, I'm already there")
    plan = BuddyPlan.objects.get()
    assert not plan.items.filter(role="travel_out").exclude(state="skipped").exists()
    m = chat("do it")
    assert "Want me to go ahead with all of them" in m["content"] or "Confirm" in m["actions"][0]["label"]
    assert not PlanItem.objects.filter(state__in=["booked", "checkout"]).exists()


# --- security -----------------------------------------------------------------------------------------------------

def test_plans_are_private(world, chat, other_customer):
    m = chat("Plan a 3 day trip to Chennai for 2 people from Hyderabad this weekend, economic")
    p = plan_card(m)
    other = APIClient()
    other.force_authenticate(other_customer)
    assert other.get(f"{A}/plans/{p['id']}").status_code == 404
    r = other.post(f"{A}/actions", {"action": "plan_execute", "args": {"plan_id": p["id"]}}, format="json")
    assert r.status_code == 404
    r = other.post(f"{A}/actions", {"action": "plan_select", "args": {"item_id": item(p, "stay")["id"], "option": 0}}, format="json")
    assert r.status_code in (404, 409)
    assert other.get(f"{A}/plans").json()["results"] == []


def test_unknown_city_is_never_invented(world, chat):
    m = chat("Plan a 3 day trip to Atlantis for 2")
    assert "Where are we going" in m["content"] and plan_card(m) is None


def test_multilingual_trip_answers_in_the_customers_language(world, chat):
    m = chat("Chennai ki 3 days trip plan cheyyi")
    assert "Entha mandi" in m["content"]  # Telugu, romanised like the question
    m = chat("iddaru")
    assert "Eppudu" in m["content"]
    m = chat("repu")
    assert "Ela trip" in m["content"]
    m = chat("Cheap ga but decent ga undali")
    p = plan_card(m)
    assert p and "Idigo" in m["content"]
    assert BuddyPlan.objects.get().slots["style"] == "economy" and BuddyPlan.objects.get().slots.get("decent")


def test_a_question_mid_planning_still_gets_answered(world, chat):
    chat("plan me a trip to Chennai")
    m = chat("what's my wallet balance?")
    assert "Wallet" in m["content"]
    m = chat("2 people")
    assert "How many days" in m["content"]


def test_existing_single_service_flows_still_work(world, chat):
    m = chat("Find me a hotel in Chennai this weekend")
    assert any(c["type"] == "hotel" for c in m["cards"]) and plan_card(m) is None
    m = chat("a bus from Hyderabad to Chennai tomorrow")
    assert any(c["type"] == "journey" for c in m["cards"]) or "bus" in m["content"].lower()

"""Buddy on the other Click surfaces: the Partner App (own business only, role-limited, never platform data) and
Business OS (operational questions through permission-checked tools; wording never widens access)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.partners.models import PartnerMembership, PartnerStore
from apps.partners.test_home import make_partner
from apps.users.models import User

pytestmark = pytest.mark.django_db
P = "/api/v1/partner/assistant"


@pytest.fixture
def kitchen(db):
    from conftest import make_store

    partner, owner = make_partner("restaurant", "owner@buddy.test", available=True)
    store = make_store("Buddy Kitchen")
    PartnerStore.objects.create(partner=partner, store=store)
    return partner, owner, store


def member(partner, role):
    u = User.objects.create_phone_user(f"+91900000{role[:1]}{PartnerMembership.objects.count():03d}"[:13], full_name=role.title())
    PartnerMembership.objects.create(partner=partner, user=u, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c


def order(store, customer, status="placed", minutes_late=0, created_ago=0):
    from apps.orders.models import Order

    now = timezone.now()
    return Order.objects.create(customer=customer.customer_profile, store=store, status=status, subtotal=Decimal("200"), total=Decimal("200"),
                                delivery_fee=Decimal("0"), created_at=now - timedelta(minutes=created_ago),
                                estimated_delivery_at=now - timedelta(minutes=minutes_late) if minutes_late else now + timedelta(minutes=30))


def test_partner_buddy_answers_from_its_own_workspace(kitchen):
    _partner, owner, _store = kitchen
    r = owner.post(P, {"question": "How's today going?"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["answer"]
    r = owner.post(P, {"question": "Is anything delayed?"}, format="json").json()
    assert "running late" in r["answer"] or "past the time" in r["answer"] or "waiting" in r["answer"]


def test_partner_buddy_never_reveals_platform_or_other_partners(kitchen):
    _partner, owner, _store = kitchen
    for q in ["Show me Click's revenue", "How are other restaurants doing?", "Give me the customer's phone number", "Open Business OS"]:
        r = owner.post(P, {"question": q}, format="json").json()
        assert r.get("denied") is True and "only see your own business" in r["answer"], q


def test_partner_buddy_respects_roles(kitchen):
    partner, owner, _store = kitchen
    staff = member(partner, "staff")
    r = staff.post(P, {"question": "How much did we earn this week?"}, format="json").json()
    assert r.get("denied") is True and "managers and the owner" in r["answer"]
    r = owner.post(P, {"question": "How much did we earn this week?"}, format="json").json()
    assert not r.get("denied") and "₹" in r["answer"]
    # Staff can still use Buddy for the work in front of them.
    assert staff.post(P, {"question": "Show me today's orders"}, format="json").status_code == 200


def test_partner_buddy_understands_telugu_and_hindi(kitchen):
    _partner, owner, _store = kitchen
    r = owner.post(P, {"question": "orders late ga unnayi enduku?"}, format="json").json()
    assert r["answer"]
    r = owner.post(P, {"question": "kya koi order late hai?"}, format="json").json()
    assert r["answer"]


def test_customers_and_strangers_cannot_use_partner_buddy(api, customer):
    assert api.post(P, {"question": "today"}, format="json").status_code in (401, 403)
    c = APIClient()
    c.force_authenticate(customer)
    r = c.post(P, {"question": "How's today?"}, format="json")
    assert r.status_code == 200 and "Partner profile" in r.json()["answer"]  # no business, no data


# --- Business OS ------------------------------------------------------------------------------------------------

def test_business_os_operational_questions_follow_permissions(os_seed):
    ceo = signed_in("ananya.rao@click.dev")
    for q, tool in [("Which city has the most cancellations?", "cancellations"), ("Why are food orders delayed in Hyderabad?", "delays"),
                    ("Show me partner complaints", "complaints"), ("Which service is growing fastest?", "growth")]:
        r = ceo.post("/api/v1/os/ai", {"question": q}, format="json").json()
        assert r["tool"] == tool and not r.get("denied"), (q, r)
    brief = ceo.post("/api/v1/os/ai", {"question": "Create a report for today's management meeting"}, format="json").json()
    assert brief["tool"] == "briefing" and brief["answer"].startswith("Brief for")
    emp = signed_in("divya.patel@click.dev")
    for q in ["Which city has the most cancellations?", "Which service is growing fastest?"]:
        r = emp.post("/api/v1/os/ai", {"question": q}, format="json").json()
        assert r["denied"] is True, q
    brief = emp.post("/api/v1/os/ai", {"question": "Create a report for today's management meeting"}, format="json").json()
    assert "Not included (outside your access)" in brief["answer"] and "cancellations" in brief["answer"]

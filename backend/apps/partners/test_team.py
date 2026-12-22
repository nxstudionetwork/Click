"""Partner team: owners add managers and staff; the server decides what each role can open or change."""

import pytest
from rest_framework.test import APIClient

from apps.partners.models import PartnerMembership, PartnerStore
from apps.partners.test_home import make_partner
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def partner_catalog(db):
    from apps.partners.catalog import apply_catalog
    from apps.partners.models import PartnerCategory, PartnerType

    apply_catalog(PartnerType, PartnerCategory)


def client_for(phone):
    c = APIClient()
    c.force_authenticate(User.objects.get(phone=phone))
    return c


@pytest.fixture
def kitchen():
    from conftest import make_store

    partner, owner = make_partner("restaurant", "owner@team.test", available=True)
    PartnerStore.objects.create(partner=partner, store=make_store("Team Kitchen"))
    return partner, owner


def test_owner_adds_staff_who_can_work_but_not_change_prices_or_see_payouts(kitchen):
    partner, owner = kitchen
    r = owner.post("/api/v1/partner/team", {"phone": "98480 12345", "name": "Asha", "role": "staff"}, format="json")
    assert r.status_code == 201, r.content
    assert r.json()["role"] == "staff" and r.json()["phone"] == "+919848012345"
    staff = client_for("+919848012345")

    me = staff.get("/api/v1/partner/me").json()
    assert me["partner"]["partnerCode"] == partner.partner_code and me["membership"]["role"] == "staff"
    assert staff.get("/api/v1/partner/home").status_code == 200
    assert staff.get("/api/v1/partner/restaurant/orders").status_code == 200
    assert staff.get("/api/v1/partner/restaurant/menu").status_code == 200
    assert staff.post("/api/v1/partner/restaurant/menu/categories", {"name": "Starters"}, format="json").status_code == 403
    for path in ("/api/v1/partner/payments", "/api/v1/partner/wallet", "/api/v1/partner/documents",
                 "/api/v1/partner/earnings", "/api/v1/partner/team", "/api/v1/partner/restaurant/offers"):
        assert staff.get(path).status_code == 403, path
    # A team member can't start a separate business on the same number.
    r = staff.post("/api/v1/partner/onboarding/category", {"partnerType": "food", "category": "cafe"}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "team_member"


def test_manager_runs_the_business_and_adds_staff_but_not_managers(kitchen):
    _, owner = kitchen
    assert owner.post("/api/v1/partner/team", {"phone": "9848012346", "name": "Ravi", "role": "manager"}, format="json").status_code == 201
    manager = client_for("+919848012346")
    assert manager.get("/api/v1/partner/restaurant/insights").status_code == 200
    assert manager.post("/api/v1/partner/restaurant/menu/categories", {"name": "Starters"}, format="json").status_code in (200, 201)
    assert manager.get("/api/v1/partner/payments").status_code == 403
    assert manager.post("/api/v1/partner/team", {"phone": "9848012347", "name": "Kiran", "role": "manager"}, format="json").status_code == 403
    assert manager.post("/api/v1/partner/team", {"phone": "9848012347", "name": "Kiran", "role": "staff"}, format="json").status_code == 201
    team = manager.get("/api/v1/partner/team").json()
    owner_row = next(m for m in team["members"] if m["role"] == "owner")
    kiran = next(m for m in team["members"] if m["name"] == "Kiran")
    assert not owner_row["canManage"] and kiran["canManage"] and "•" in kiran["phone"]  # managers see masked numbers
    assert manager.patch(f"/api/v1/partner/team/{owner_row['id']}", {"isActive": False}, format="json").status_code == 403


def test_switching_access_off_takes_effect_at_once_and_members_stay_in_their_business(kitchen):
    partner, owner = kitchen
    member_id = owner.post("/api/v1/partner/team", {"phone": "9848012348", "name": "Sana", "role": "staff"}, format="json").json()["id"]
    staff = client_for("+919848012348")
    other, other_owner = make_partner("restaurant", "other@team.test", name="Other Kitchen")
    assert staff.get("/api/v1/partner/me").json()["partner"]["partnerCode"] == partner.partner_code

    # The same number can't join a second business.
    r = other_owner.post("/api/v1/partner/team", {"phone": "9848012348", "name": "Sana", "role": "staff"}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_member"

    assert owner.patch(f"/api/v1/partner/team/{member_id}", {"isActive": False}, format="json").json()["isActive"] is False
    assert staff.get("/api/v1/partner/me").json()["partner"] is None
    assert staff.get("/api/v1/partner/home").status_code in (403, 404)
    assert owner.delete(f"/api/v1/partner/team/{member_id}").status_code == 204
    assert not PartnerMembership.objects.filter(pk=member_id).exists()


def test_bad_invites_are_explained(kitchen):
    _, owner = kitchen
    r = owner.post("/api/v1/partner/team", {"phone": "12345", "name": "X", "role": "staff"}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_phone"
    r = owner.post("/api/v1/partner/team", {"phone": "9848012349", "name": "X", "role": "owner"}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_role"

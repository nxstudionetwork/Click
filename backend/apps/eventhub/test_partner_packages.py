"""Click. Events partners manage their own packages and profile from the Partner app: real validation, only their own
packages, a package with bookings is switched off (never deleted), and the profile lists the services they can pick."""

import pytest

from apps.eventhub.models import EventBooking, EventPackage
from apps.eventhub.tests import CUST, book, fund, make_plan, package, provider, registry, home  # noqa: F401  (fixtures)

pytestmark = pytest.mark.django_db
URL = "/api/v1/partner/eventhub"
NEW = {"name": "Birthday Classic", "description": "Balloons and a backdrop", "includes": ["Balloon arch", "Name banner"],
       "price": "6499", "minGuests": 10, "maxGuests": 40, "durationHours": "3", "services": ["decoration"], "eventTypes": ["birthday"]}


def test_partner_adds_edits_and_removes_own_packages(registry):
    p, c = provider(registry, "Petal & Prop")
    prof = c.get(f"{URL}/profile").json()
    assert {"decoration", "photography"} <= set(prof["selectedServices"]) and prof["selectedEventTypes"] == ["birthday"]
    assert {s["slug"] for s in prof["options"]["services"]} >= {"decoration", "catering", "venue"}
    assert {t["slug"] for t in prof["options"]["eventTypes"]} == {"birthday", "wedding"}

    r = c.post(f"{URL}/packages", NEW, format="json")
    assert r.status_code == 201, r.content
    pkg = r.json()
    assert pkg["name"] == "Birthday Classic" and pkg["includes"] == ["Balloon arch", "Name banner"] and pkg["isActive"] is True
    row = EventPackage.objects.get(pk=pkg["id"])
    assert row.provider_id == p.id and [s.slug for s in row.services.all()] == ["decoration"]

    assert c.patch(f"{URL}/packages/{pkg['id']}", {"price": "7000", "isActive": False}, format="json").json()["isActive"] is False
    row.refresh_from_db()
    assert str(row.price) == "7000.00" and not row.is_active
    assert any(x["id"] == pkg["id"] and x["isActive"] is False for x in c.get(f"{URL}/profile").json()["packages"])

    assert c.delete(f"{URL}/packages/{pkg['id']}").status_code == 204
    assert not EventPackage.objects.filter(pk=pkg["id"]).exists()


def test_package_validation(registry):
    _, c = provider(registry, "Strict Decor")
    assert c.post(f"{URL}/packages", {**NEW, "price": "-1"}, format="json").status_code == 400
    assert c.post(f"{URL}/packages", {**NEW, "minGuests": 50, "maxGuests": 10}, format="json").status_code == 400
    assert c.post(f"{URL}/packages", {**NEW, "durationHours": "0"}, format="json").status_code == 400
    assert c.post(f"{URL}/packages", {**NEW, "name": ""}, format="json").status_code == 400
    pkg = c.post(f"{URL}/packages", NEW, format="json").json()
    # Lowering max below the saved min is caught on edit too.
    assert c.patch(f"{URL}/packages/{pkg['id']}", {"maxGuests": 5}, format="json").status_code == 400


def test_partner_cannot_touch_another_partners_package(registry):
    p, _ = provider(registry, "Owner Team")
    _, other = provider(registry, "Other Team")
    pkg = package(p, registry)
    assert other.patch(f"{URL}/packages/{pkg.id}", {"price": "1"}, format="json").status_code == 404
    assert other.delete(f"{URL}/packages/{pkg.id}").status_code == 404
    pkg.refresh_from_db()
    assert str(pkg.price) == "15000.00"


def test_package_with_bookings_is_switched_off_not_deleted(auth_api, registry, customer, home):  # noqa: F811
    p, c = provider(registry, "Booked Team")
    pkg = package(p, registry)
    fund(customer)
    plan = make_plan(auth_api, home, days=30)
    assert book(auth_api, plan["id"], packageId=str(pkg.id)).status_code == 201
    assert EventBooking.objects.filter(package=pkg).exists()
    r = c.delete(f"{URL}/packages/{pkg.id}")
    assert r.status_code == 200 and r.json()["switchedOff"] is True
    pkg.refresh_from_db()
    assert not pkg.is_active


def test_past_event_requests_cannot_be_quoted_and_leave_the_queue(auth_api, registry, customer, home):  # noqa: F811
    """A quote request whose fixed date has passed is no longer work: it leaves Requests and a quote is refused."""
    from datetime import timedelta

    from apps.eventhub import engine
    from apps.eventhub.models import EventPlan

    p, c = provider(registry, "Late Team")
    plan = make_plan(auth_api, home)
    auth_api.post(f"{CUST}/plans/{plan['id']}/enquiries", {"providerIds": [str(p.id)]}, format="json")
    enquiry_id = auth_api.get(f"{CUST}/plans/{plan['id']}").json()["enquiries"][0]["id"]
    assert any(i["id"] == enquiry_id for i in c.get("/api/v1/partner/home").json()["actionRequired"]["data"])

    EventPlan.objects.filter(pk=plan["id"]).update(date=engine.today() - timedelta(days=1))
    assert not any(i["id"] == enquiry_id for i in c.get("/api/v1/partner/home").json()["actionRequired"]["data"])
    r = c.post(f"{URL}/enquiries/{enquiry_id}/quote", {"items": [{"label": "Decoration", "amount": "20000"}]}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "event_date_passed"


def test_team_members_cannot_change_packages(registry):
    """Prices are the owner's call: Events routes are owner-only for team members."""
    from rest_framework.test import APIClient

    from apps.partners.models import PartnerMembership
    from apps.users.models import User

    p, _ = provider(registry, "Team With Staff")
    staff = User.objects.create_user("staff@events.test", "S3cure-pass-123", full_name="Staff")
    PartnerMembership.objects.create(partner=p.partner, user=staff, role="manager")
    s = APIClient()
    s.force_authenticate(staff)
    assert s.post(f"{URL}/packages", NEW, format="json").status_code in (403, 404)
    assert not EventPackage.objects.filter(provider=p).exists()

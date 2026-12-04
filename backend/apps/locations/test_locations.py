"""Locations & Branches: location ≠ branch, explicit ownership, approvals by someone else, controlled address change with
history, branch proposal → setup → readiness with evidence → launch, temporary closure / reopen, relocation keeping the
old site, acting managers, serviceability (hours, blackouts, closure), compliance SoD, duplicates merged without deletion,
existing warehouses / org units linked (not copied) and permission boundaries."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.locations.models import Branch, LifecycleRequest, Location, LocationEvent, LocationType

L = "/api/v1/os/locations"
pytestmark = pytest.mark.django_db


def ok(r, code=200):
    assert r.status_code == code, r.content
    return r.json()


def approve_request(email, number, ok_=200):
    req = LifecycleRequest.objects.get(number=number)
    r = signed_in(email).post(f"/api/v1/os/approvals/{req.approval_id}/approve", {"comment": "ok"}, format="json")
    assert r.status_code == ok_, r.content
    req.refresh_from_db()
    return req


def _req_for(loc=None, branch=None, kind=None):
    qs = LifecycleRequest.objects.filter(status="pending")
    if loc:
        qs = qs.filter(location=loc)
    if branch:
        qs = qs.filter(branch=branch)
    if kind:
        qs = qs.filter(kind=kind)
    return qs.latest("created_at").number


def new_location(client, **kw):
    t = LocationType.objects.get(key=kw.pop("type", "click_store"))
    body = {"name": "Ameerpet Click Store", "locationTypeId": str(t.pk), "ownership": "click_leased", "city": "Hyderabad", "state": "Telangana",
            "postalCode": "500016", "addressLine1": "Ameerpet X Roads", "latitude": "17.4375", "longitude": "78.4482", "reason": "New store", **kw}
    return client.post(f"{L}/locations", body, format="json")


def test_location_needs_ownership_valid_address_and_approval_by_someone_else(os_seed):
    ritu, farhan = signed_in("ritu.sharma@click.dev"), signed_in("farhan.ali@click.dev")
    assert new_location(ritu, ownership="").status_code == 400  # not automatically Click's
    assert new_location(ritu, ownership="partner_operated").status_code == 400  # partner must be named
    bad = new_location(ritu, postalCode="12AB")
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_address"
    loc = ok(new_location(ritu), 201)
    assert loc["code"].startswith("LOC-HYD-") and loc["status"] == "pending_approval"
    dup = new_location(ritu, name="Ameerpet Click Store")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "possible_duplicate"
    x = Location.objects.get(pk=loc["id"])
    approve_request("ritu.sharma@click.dev", _req_for(x, kind="location_approval"), ok_=403)  # creator can't approve
    approve_request("farhan.ali@click.dev", _req_for(x, kind="location_approval"))
    x.refresh_from_db()
    assert x.status == "active" and x.approved_by.email == "farhan.ali@click.dev"
    # controlled change: address can't be edited directly; the change request keeps the old value
    assert ritu.patch(f"{L}/locations/{x.pk}", {"postalCode": "500038"}, format="json").status_code == 409
    ok(ritu.patch(f"{L}/locations/{x.pk}", {"phone": "+914012345678"}, format="json"))
    ch = ok(ritu.post(f"{L}/locations/{x.pk}/change", {"kind": "address_change", "reason": "Moved two doors down",
                                                       "proposed": {"addressLine1": "Ameerpet Metro Pillar 1100", "postalCode": "500038"}}, format="json"), 201)
    approve_request("farhan.ali@click.dev", ch["number"])
    x.refresh_from_db()
    assert x.postal_code == "500038" and x.version == 3
    ev = LocationEvent.objects.filter(location=x, summary__startswith="Address").get()
    assert ev.old["postal_code"] == "500016"  # history keeps the previous address
    assert signed_in("divya.patel@click.dev").get(f"{L}/locations").status_code == 403


def test_branch_proposal_readiness_launch_closure_relocation(os_seed):
    ritu, farhan, arjun = signed_in("ritu.sharma@click.dev"), signed_in("farhan.ali@click.dev"), signed_in("arjun.kumar@click.dev")
    from apps.users.models import User

    store = Location.objects.get(name="Click Store Banjara Hills")
    hq = Location.objects.get(name="Click Headquarters")
    assert ritu.post(f"{L}/branches", {"name": "X", "locationId": str(store.pk), "branchType": "retail"}, format="json").status_code == 400  # justification
    b = ok(ritu.post(f"{L}/branches", {"name": "Banjara Express", "locationId": str(store.pk), "branchType": "retail", "justification": "High demand area",
                                       "expectedDemand": "300 orders/day"}, format="json"), 201)
    br = Branch.objects.get(pk=b["id"])
    assert br.status == "planned"
    num = _req_for(branch=br, kind="branch_proposal")
    approve_request("farhan.ali@click.dev", num)
    br.refresh_from_db()
    assert br.status == "planned"  # Finance review still to come
    approve_request("priya.menon@click.dev", num)
    br.refresh_from_db()
    assert br.status == "under_setup" and br.checklists.filter(kind="readiness").exists()
    nr = ritu.post(f"{L}/branches/{br.pk}/launch", format="json")
    assert nr.status_code == 409 and nr.json()["error"]["code"] == "not_ready"  # not active just because the record exists
    c = br.checklists.get(kind="readiness")
    first = next(i for i in c.items if i["required"])
    assert ritu.post(f"{L}/branches/{br.pk}/checklist", {"checklistId": str(c.pk), "key": first["key"], "status": "done"}, format="json").status_code == 400
    for i in c.items:
        if i["required"]:
            ok(ritu.post(f"{L}/branches/{br.pk}/checklist", {"checklistId": str(c.pk), "key": i["key"], "status": "done", "evidence": "photo #1"}, format="json"))
    # acting manager needs an end date; primary is assigned
    arjun_u = User.objects.get(email="arjun.kumar@click.dev")
    assert ritu.post(f"{L}/branches/{br.pk}/managers", {"userId": str(arjun_u.pk), "kind": "acting"}, format="json").status_code == 400
    ok(ritu.post(f"{L}/branches/{br.pk}/managers", {"userId": str(arjun_u.pk), "kind": "primary"}, format="json"), 201)
    ok(ritu.post(f"{L}/locations/{store.pk}/services", {"service": "parcel_pickup", "isActive": True, "branchId": str(br.pk)}, format="json"))
    lr = ok(ritu.post(f"{L}/branches/{br.pk}/launch", format="json"), 201)
    approve_request("farhan.ali@click.dev", lr["number"])
    br.refresh_from_db()
    assert br.status == "active" and br.opened_at and br.customer_status == "open"
    # temporary closure → reopen, through approval
    tc = ok(arjun.post(f"{L}/branches/{br.pk}/temporary_closure", {"reason": "Water damage", "reopenOn": str(timezone.localdate() + timedelta(days=3))}, format="json"), 201)
    approve_request("arjun.kumar@click.dev", tc["number"], ok_=403)
    approve_request("farhan.ali@click.dev", tc["number"])
    br.refresh_from_db()
    assert br.status == "temporarily_closed" and store.status == "active"  # the location stays active
    ro = ok(arjun.post(f"{L}/branches/{br.pk}/reopen", {"reason": "Repaired"}, format="json"), 201)
    approve_request("farhan.ali@click.dev", ro["number"])
    # relocation keeps the old site in history
    rl = ok(ritu.post(f"{L}/branches/{br.pk}/relocation", {"reason": "Bigger premises", "locationId": str(hq.pk)}, format="json"), 201)
    assert "services" in rl["impact"]
    approve_request("farhan.ali@click.dev", rl["number"])
    br.refresh_from_db()
    assert br.location_id == hq.pk and br.relocated_from_id == store.pk and br.status == "relocating"
    assert LocationEvent.objects.filter(branch=br, kind="BranchRelocated").exists()


def test_serviceability_hours_blackout_and_compliance_sod(os_seed):
    ritu, farhan = signed_in("ritu.sharma@click.dev"), signed_in("farhan.ali@click.dev")
    hub = Location.objects.get(name="Gachibowli Delivery Hub")
    all_day = {d: [["00:00", "23:59"]] for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}
    assert ritu.post(f"{L}/locations/{hub.pk}/schedules", {"purpose": "delivery", "weekly": {"mon": [["18:00", "09:00"]]}}, format="json").status_code == 400
    ok(ritu.post(f"{L}/locations/{hub.pk}/schedules", {"purpose": "delivery", "weekly": all_day}, format="json"))
    s = ok(ritu.get(f"{L}/locations/{hub.pk}/serviceability?service=delivery&city=Hyderabad"))
    assert s["available"], s
    assert not ok(ritu.get(f"{L}/locations/{hub.pk}/serviceability?service=returns"))["available"]  # not configured → not exposed
    ok(ritu.post(f"{L}/locations/{hub.pk}/blackouts", {"kind": "maintenance", "service": "delivery", "startsAt": timezone.now().isoformat(),
                                                       "reason": "Dock repairs"}, format="json"), 201)
    s2 = ok(ritu.get(f"{L}/locations/{hub.pk}/serviceability?service=delivery"))
    assert not s2["available"] and any(c["key"] == "no_blackout" and not c["ok"] for c in s2["checks"])
    lease = ok(ritu.post(f"{L}/locations/{hub.pk}/compliance", {"kind": "lease", "reference": "LEASE-77",
                                                                "expiresOn": str(timezone.localdate() + timedelta(days=20))}, format="json"), 201)
    assert lease["restricted"]
    assert ritu.post(f"{L}/compliance/{lease['id']}/verify", format="json").status_code == 403  # recorder can't review
    ok(farhan.post(f"{L}/compliance/{lease['id']}/verify", format="json"))
    exp = ok(ritu.get(f"{L}/compliance?days=30"))["expiring"]
    assert any(r["id"] == lease["id"] for r in exp)
    arjun = signed_in("arjun.kumar@click.dev")  # no security view → restricted lease hidden in 360
    d = arjun.get(f"{L}/locations/{hub.pk}")
    if d.status_code == 200 and d.json()["compliance"] is not None:
        row = next(c for c in d.json()["compliance"] if c["id"] == lease["id"])
        assert row["reference"] == "restricted"


def test_duplicates_merge_without_deletion_and_linked_existing(os_seed):
    from apps.inventory.models import Warehouse
    from apps.locations.models import DuplicateLocation

    wh = Warehouse.objects.get(code="HYD-CWH")
    assert Location.objects.filter(warehouse=wh).exists()  # linked, not copied
    assert Branch.objects.filter(org_unit__code="HYD-BR").exists()  # the org unit is the branch's organizational record
    a = Location.objects.get(name="Madhapur Pickup Point")
    t = LocationType.objects.get(key="pickup_point")
    b = Location.objects.create(organization=a.organization, code="LOC-HYD-9999", name="Madhapur Pickup Point", location_type=t, city="Hyderabad",
                                postal_code=a.postal_code, latitude=a.latitude, longitude=a.longitude, ownership="click_operated", status="active")
    farhan = signed_in("farhan.ali@click.dev")
    ok(farhan.post(f"{L}/quality", {}, format="json"))
    dup = DuplicateLocation.objects.filter(status="open").filter(keep__in=[a, b], duplicate__in=[a, b]).get()
    ok(farhan.post(f"{L}/quality/{dup.pk}/merge", {"keepId": str(a.pk)}, format="json"))
    b.refresh_from_db()
    assert b.status == "archived" and b.merged_into_id == a.pk  # preserved, not deleted
    net = ok(farhan.get(f"{L}/network"))["tree"]
    assert net and net[0]["states"]
    cov = ok(farhan.get(f"{L}/coverage"))
    assert "matrix" in cov and "concentration" in cov

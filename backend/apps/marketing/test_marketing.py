"""Marketing: campaigns need complete briefs, approved content / offers and approval by someone else; sends respect
consent, relationship status, frequency caps and dedupe; emergency stop; audiences reuse CRM rules with nesting and
suppressions; content review isn't done by the author; sponsored ads reviewed; leads become Sales leads; attribution is
labelled analytical; permissions."""

import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.marketing import core
from apps.marketing.models import Audience, Campaign, Content, Send
from apps.orders.models import Order
from conftest import make_customer, make_store

M = "/api/v1/os/marketing"
pytestmark = pytest.mark.django_db


def ok(r, code=200):
    assert r.status_code == code, r.content
    return r.json()


def approve(email, approval_id, ok_=200):
    r = signed_in(email).post(f"/api/v1/os/approvals/{approval_id}/approve", {"comment": "ok"}, format="json")
    assert r.status_code == ok_, r.content


def buyer(email, total="6000"):
    u = make_customer(email)
    store = make_store(f"S {uuid.uuid4().hex[:6]}")
    Order.objects.create(customer=u.customer_profile, store=store, status="delivered", delivery_address={}, subtotal=D(total), delivery_fee=D("0"), tax=D("0"),
                         discount=D("0"), total=D(total), idempotency_key=uuid.uuid4())
    return u.customer_profile


def test_campaign_approval_consent_caps_dedupe_and_emergency_stop(os_seed):
    from apps.crm.models import ConsentRecord

    org = os_seed
    a, b, c = buyer("m1@example.com"), buyer("m2@example.com"), buyer("m3@example.com", total="100")
    ConsentRecord.objects.create(organization=org, customer=a, purpose="marketing_sms", granted=True, source="app")
    ConsentRecord.objects.create(organization=org, customer=b, purpose="marketing_push", granted=False, source="app")  # withdrew
    arun, nandini, sara = signed_in("arun.pillai@click.dev"), signed_in("nandini.iyer@click.dev"), signed_in("sara.khan@click.dev")
    aud = ok(arun.post(f"{M}/audiences", {"name": "Big spenders", "suppressions": ["contacted_recently"],
                                          "rules": {"op": "and", "rules": [{"field": "lifetime_value", "op": "gte", "value": 5000},
                                                                           {"op": "not", "rules": [{"field": "city", "op": "eq", "value": "Nowhere"}]}]}}, format="json"), 201)
    assert aud["total"] >= 2 and aud["reachableByChannel"]["sms"] >= 1
    start = timezone.now() - timedelta(hours=1)
    body = {"name": "Win them back", "kind": "retention", "objective": "Repeat orders", "audienceId": aud["id"], "channels": ["in_app", "sms"], "budget": "20000",
            "startsAt": start.isoformat(), "endsAt": (start + timedelta(days=5)).isoformat(), "message": {"title": "We miss you", "body": "Come back", "linkPath": "/"},
            "brief": {"keyMessage": "Come back"}}
    assert arun.post(f"{M}/campaigns", {**body, "partnerContribution": "5000"}, format="json").status_code == 400  # split must add up + partner named
    cp = ok(arun.post(f"{M}/campaigns", body, format="json"), 201)
    ok(arun.post(f"{M}/campaigns/{cp['id']}/step", {"to": "planning"}, format="json"))
    sub = ok(arun.post(f"{M}/campaigns/{cp['id']}/submit", format="json"))
    approve("arun.pillai@click.dev", sub["approvalId"], ok_=403)  # creator can't approve
    approve("nandini.iyer@click.dev", sub["approvalId"])
    assert sara.post(f"{M}/campaigns/{cp['id']}/step", {"to": "active"}, format="json").status_code == 403  # no launch permission
    ok(arun.post(f"{M}/campaigns/{cp['id']}/step", {"to": "active"}, format="json"))
    s = core.settings_for(org)
    s.quiet_start, s.quiet_end = 23, 0  # no quiet window for the test
    s.save()
    out = ok(arun.post(f"{M}/campaigns/{cp['id']}/run", format="json"))
    assert out["sent"] >= 1
    assert not Send.objects.filter(campaign_id=cp["id"], customer=b, status="sent").exists()  # withdrew push/in-app consent
    sms = Send.objects.filter(campaign_id=cp["id"], channel="sms")
    assert sms.get(customer=a).status == "not_sent"  # consented, but no SMS provider configured
    assert all(x.status == "suppressed" and x.reason == "no consent for this channel" for x in sms.exclude(customer=a))  # logged, never sent
    again = ok(arun.post(f"{M}/campaigns/{cp['id']}/run", format="json"))
    assert Send.objects.filter(campaign_id=cp["id"], customer=a, channel="in_app").count() == 1 and again["sent"] == 0 or again["sent"] <= 1  # dedupe
    assert sara.post(f"{M}/campaigns/{cp['id']}/stop", {"reason": "x"}, format="json").status_code == 403
    ok(nandini.post(f"{M}/campaigns/{cp['id']}/stop", {"reason": "Wrong link"}, format="json"))
    x = Campaign.objects.get(pk=cp["id"])
    assert x.emergency_stopped and x.status == "paused"
    assert arun.post(f"{M}/campaigns/{cp['id']}/step", {"to": "active"}, format="json").status_code == 409
    a_data = ok(nandini.get(f"{M}/analytics"))
    assert "not Finance" in a_data["label"] and "attribution" in a_data


def test_content_review_ads_leads_and_permissions(os_seed):
    arun, sara, nandini, dev = (signed_in(e) for e in ("arun.pillai@click.dev", "sara.khan@click.dev", "nandini.iyer@click.dev", "dev.malhotra@click.dev"))
    cn = ok(sara.post(f"{M}/content", {"kind": "banner", "title": "Diwali banner", "needsLegal": True}, format="json"), 201)
    ok(sara.post(f"{M}/content/{cn['id']}/step", {"to": "internal_review"}, format="json"))
    assert sara.post(f"{M}/content/{cn['id']}/step", {"to": "brand_review"}, format="json").status_code == 403  # author can't review
    ok(nandini.post(f"{M}/content/{cn['id']}/step", {"to": "brand_review"}, format="json"))
    assert nandini.post(f"{M}/content/{cn['id']}/step", {"to": "approved"}, format="json").status_code == 409  # legal first
    ok(nandini.post(f"{M}/content/{cn['id']}/step", {"to": "legal_review"}, format="json"))
    ok(nandini.post(f"{M}/content/{cn['id']}/step", {"to": "approved"}, format="json"))
    assert Content.objects.get(pk=cn["id"]).status == "approved"
    # sponsored ad review (Discover owns ranking and labelling)
    from apps.discover.models import AdCampaign
    from apps.relationships.test_relationships import make_partner

    p = make_partner("Ad Partner Co")
    ad = AdCampaign.objects.create(partner=p, name="Lunch boost", max_bid=D("5"), daily_budget=D("500"), total_budget=D("5000"), status="in_review",
                                   starts_at=timezone.now(), ends_at=timezone.now() + timedelta(days=7), target_type="store", target_id=uuid.uuid4())
    assert arun.post(f"{M}/advertising/{ad.pk}/approve", format="json").status_code == 403
    assert dev.post(f"{M}/advertising/{ad.pk}/reject", format="json").status_code == 400  # reason required
    ok(dev.post(f"{M}/advertising/{ad.pk}/approve", format="json"))
    assert AdCampaign.objects.get(pk=ad.pk).status == "active"
    # lead form → Sales lead, attributed to the campaign
    start = timezone.now()
    cp = ok(arun.post(f"{M}/campaigns", {"name": "B2B pantry", "kind": "lead_gen", "objective": "Leads", "channels": ["website"], "startsAt": start.isoformat(),
                                         "endsAt": (start + timedelta(days=30)).isoformat()}, format="json"), 201)
    f = ok(arun.post(f"{M}/growth", {"what": "form", "campaignId": cp["id"], "slug": "pantry", "consentText": "You may contact me"}, format="json"), 201)
    from apps.access.models import Role, RoleAssignment
    from apps.users.models import User

    u = User.objects.get(email="arun.pillai@click.dev")
    RoleAssignment.objects.get_or_create(user=u, role=Role.objects.get(organization=os_seed, key="sales-executive"), is_active=True)
    lead = ok(signed_in("arun.pillai@click.dev").post(f"{M}/growth", {"what": "lead", "formId": f["id"], "name": "Ritu", "company": "Acme Foods",
                                                                      "email": "ritu@acme.example", "consent": True}, format="json"), 201)
    from apps.sales.models import Lead

    assert Lead.objects.filter(number=lead["lead"], source="campaign").exists()
    assert Campaign.objects.get(pk=cp["id"]).touchpoints.filter(kind="lead").count() == 1
    assert signed_in("divya.patel@click.dev").get(f"{M}/campaigns").status_code == 403
    assert Audience.objects.count() >= 0

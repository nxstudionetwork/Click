"""Business OS oversight of Partner App accounts: a Partner Manager sees a new partner, approves its verification (which
connects its listing), suspends it with a reason (listing off the Customer App) and reactivates it; support agents answer
partner requests and the partner sees the reply; people without the permission — and external partner logins — can't
reach other businesses."""

import pytest
from rest_framework.test import APIClient

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.partners.models import Partner
from apps.partners.tests import authed, complete_onboarding, partner_catalog  # noqa: F401
from apps.stores.models import Store

pytestmark = pytest.mark.django_db
A = "/api/v1/os/partners/accounts"


def _new_partner(phone="+919000000401"):
    api = APIClient()
    authed(api, phone=phone)
    p = complete_onboarding(api, "food", "restaurant")
    return api, Partner.objects.get(partner_code=p["partnerCode"])


def test_partner_manager_runs_a_partner_from_review_to_suspension(os_seed, partner_catalog):
    owner, partner = _new_partner()
    meera = signed_in("meera.nair@click.dev")  # Partner Manager

    summary = meera.get(f"{A}/summary").json()
    assert summary["pendingVerification"] >= 1
    rows = meera.get(A, {"status": "attention"}).json()["results"]
    assert str(partner.pk) in [r["id"] for r in rows]
    d = meera.get(f"{A}/{partner.pk}").json()
    assert d["status"] == "verification_pending" and d["can"]["verify"] and d["can"]["reject"]
    assert "lifecycle" in d["can"] and d["team"][0]["role"] == "owner" and "•" in d["team"][0]["phone"]  # phone masked

    assert meera.post(f"{A}/{partner.pk}/reject", {}, format="json").json()["error"]["code"] == "reason_required"
    r = meera.post(f"{A}/{partner.pk}/approve", {"note": "Documents checked"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["status"] == "verified" and r.json()["listingConnected"]
    store = Store.objects.get(partner_link__partner=partner)
    assert any(x["kind"] == "store" for x in r.json()["listings"])

    assert meera.post(f"{A}/{partner.pk}/suspend", {}, format="json").json()["error"]["code"] == "reason_required"
    Store.objects.filter(pk=store.pk).update(status=Store.Status.ACTIVE)
    r = meera.post(f"{A}/{partner.pk}/suspend", {"reason": "Food safety complaint under review"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "suspended", r.content
    store.refresh_from_db()
    assert store.status == Store.Status.SUSPENDED  # off the Customer App
    assert meera.post(f"{A}/{partner.pk}/suspend", {"reason": "again"}, format="json").json()["error"]["code"] == "invalid_status_transition"
    assert owner.get("/api/v1/partner/me").json()["partner"]["status"] == "suspended"  # the Partner App sees it at once

    r = meera.post(f"{A}/{partner.pk}/reactivate", {}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "active"
    store.refresh_from_db()
    assert store.status == Store.Status.ACTIVE
    assert partner.status_events.filter(to_status="suspended", note__icontains="Food safety").exists()


def test_support_reply_reaches_the_partner_and_permissions_hold(os_seed, partner_catalog):
    owner, partner = _new_partner("+919000000402")
    r = owner.post("/api/v1/partner/support/requests", {"category": "payout", "subject": "Payout missing",
                                                        "message": "Last week's payout hasn't arrived in my bank."}, format="json")
    assert r.status_code == 201, r.content
    tid = r.json()["id"]

    rahul = signed_in("rahul.verma@click.dev")  # Operations Manager: support, but no suspensions
    assert tid in [t["id"] for t in rahul.get("/api/v1/os/partners/support").json()["results"]]
    assert rahul.post(f"/api/v1/os/partners/support/{tid}", {}, format="json").json()["error"]["code"] == "body_required"
    r = rahul.post(f"/api/v1/os/partners/support/{tid}", {"body": "We've found it — it lands tomorrow."}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "awaiting_customer", r.content
    mine = owner.get(f"/api/v1/partner/support/requests/{tid}").json()
    assert mine["messages"][-1]["from"] == "support" and "lands tomorrow" in mine["messages"][-1]["body"]
    assert rahul.post(f"{A}/{partner.pk}/approve", {}, format="json").status_code == 403

    divya = signed_in("divya.patel@click.dev")  # no partner permissions
    assert divya.get(A).status_code == 403 and divya.get(f"{A}/{partner.pk}").status_code == 403
    assert divya.get("/api/v1/os/partners/support").status_code == 403

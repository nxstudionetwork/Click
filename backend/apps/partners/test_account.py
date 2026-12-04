"""Partner account: profile edits go to Business OS inspection, payout accounts, wallet, settings, status & activity."""

from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.access.tests import os_seed, signed_in  # noqa: F401 (fixture re-export)
from apps.partners.models import PartnerAddress, PartnerChangeRequest, PartnerPayoutAccount, PartnerStore
from apps.partners.test_home import make_partner, partner_catalog  # noqa: F401 (fixtures)
from apps.workflows.models import ApprovalRequest
from conftest import make_store

pytestmark = pytest.mark.django_db
P = "/api/v1/partner"


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def restaurant_partner():
    partner, client = make_partner("restaurant", "owner@spice.test", name="Spice Route",
                                   details={"cuisines": ["biryani"], "food_type": "both", "opens_at": "09:00", "closes_at": "23:00"})
    PartnerAddress.objects.create(partner=partner, line1="12 MG Road", city="Bengaluru", state="Karnataka", postal_code="560001")
    store = make_store("Spice Route")
    PartnerStore.objects.create(partner=partner, store=store)
    return partner, client, store


def png():
    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (900, 600), (20, 120, 200)).save(buf, "PNG")
    return SimpleUploadedFile("logo.png", buf.getvalue(), content_type="image/png")


def test_profile_edit_waits_for_os_inspection_then_reaches_customers(os_seed):
    partner, client, store = restaurant_partner()
    view = client.get(f"{P}/profile").json()
    assert view["live"]["businessName"] == "Spice Route" and view["pending"] is None
    assert {m["key"] for m in view["completion"]["missing"]} >= {"logo", "description", "email"}

    logo = client.post(f"{P}/profile/media", {"file": png(), "kind": "logo"}, format="multipart")
    assert logo.status_code == 201, logo.content
    r = client.post(f"{P}/profile", {"businessName": "Spice Route Biryani", "description": "Hyderabadi biryani since 1998.",
                                     "email": "hello@spiceroute.in", "logoUrl": logo.json()["url"], "coverUrl": logo.json()["url"],
                                     "address": {"line1": "14 MG Road"}}, format="json")
    assert r.status_code == 201, r.content
    pending = r.json()["pending"]
    assert pending["status"] == "pending" and pending["reference"].startswith("APR-")
    assert {c["field"] for c in pending["changes"]} >= {"business_name", "description", "address.line1"}
    partner.refresh_from_db()
    assert partner.business_name == "Spice Route"  # nothing changes until Click approves
    assert client.post(f"{P}/profile", {"description": "again"}, format="json").json()["error"]["code"] == "change_pending"
    assert client.get(f"{P}/activity").json()["status"]["profileInInspection"] is True

    # Business OS: the Partner Manager approves it from the Approvals inbox.
    req = ApprovalRequest.objects.get(reference=pending["reference"])
    assert req.policy.key == "partners.profile_change" and "Spice Route Biryani" in req.description
    meera = signed_in("meera.nair@click.dev")
    assert meera.post(f"/api/v1/os/approvals/{req.pk}/approve", {"comment": "Checked"}, format="json").json()["status"] == "approved"
    partner.refresh_from_db()
    store.refresh_from_db()
    assert partner.business_name == "Spice Route Biryani" and partner.profile.email == "hello@spiceroute.in"
    assert partner.addresses.get(is_primary=True).line1 == "14 MG Road"
    assert store.name == "Spice Route Biryani" and store.image_url.endswith(".webp")  # what customers see follows
    assert partner.notifications.filter(title="Your profile changes are live").exists()
    assert client.get(f"{P}/profile").json()["lastDecision"]["status"] == "approved"


def test_rejected_and_withdrawn_changes_leave_the_live_profile_alone(os_seed):
    partner, client, _ = restaurant_partner()
    bad = client.post(f"{P}/profile", {"email": "not-an-email", "details": {"cuisines": []}}, format="json")
    assert bad.status_code == 400 and {"email", "details"} <= set(bad.json()["error"]["details"])
    assert client.post(f"{P}/profile", {"businessName": "Spice Route"}, format="json").json()["error"]["code"] == "no_changes"

    first = client.post(f"{P}/profile", {"description": "Best in town!!!"}, format="json").json()["pending"]
    meera = signed_in("meera.nair@click.dev")
    req = ApprovalRequest.objects.get(reference=first["reference"])
    meera.post(f"/api/v1/os/approvals/{req.pk}/reject", {"comment": "Avoid unverifiable claims"}, format="json")
    view = client.get(f"{P}/profile").json()
    assert view["pending"] is None and view["lastDecision"]["status"] == "rejected"
    assert "unverifiable" in view["lastDecision"]["reviewNote"] and view["live"]["description"] == ""

    second = client.post(f"{P}/profile", {"description": "Home-style biryani."}, format="json").json()["pending"]
    assert client.delete(f"{P}/changes/{second['id']}").status_code == 204
    assert ApprovalRequest.objects.get(reference=second["reference"]).status == "cancelled"
    other, other_client = make_partner("restaurant", "other@x.test")
    third = client.post(f"{P}/profile", {"description": "Home-style biryani."}, format="json").json()["pending"]
    assert other_client.delete(f"{P}/changes/{third['id']}").status_code == 404  # never another partner's change


def test_payout_account_is_encrypted_masked_and_needs_two_approvals(os_seed):
    partner, client, _ = restaurant_partner()
    bad = client.post(f"{P}/payments/payout-account", {"method": "bank", "holderName": "Ravi", "accountNumber": "12345678901",
                                                       "confirmAccountNumber": "12345678900", "ifsc": "bad", "bankName": "HDFC"}, format="json")
    assert {"confirmAccountNumber", "ifsc"} <= set(bad.json()["error"]["details"])
    r = client.post(f"{P}/payments/payout-account", {"method": "bank", "holderName": "Ravi Kumar", "accountNumber": "12345678901",
                                                     "confirmAccountNumber": "12345678901", "ifsc": "hdfc0001234", "bankName": "HDFC Bank"},
                    format="json")
    assert r.status_code == 201, r.content
    change = PartnerChangeRequest.objects.get(partner=partner, kind="payout")
    assert "12345678901" not in str(change.changes) and "12345678901" not in str(change.payload)  # encrypted at rest
    req = change.approval
    assert "12345678901" not in req.description and req.policy.key == "partners.payout_change"
    signed_in("meera.nair@click.dev").post(f"/api/v1/os/approvals/{req.pk}/approve", format="json")
    assert not PartnerPayoutAccount.objects.filter(partner=partner).exists()  # Finance still has to check it
    signed_in("priya.menon@click.dev").post(f"/api/v1/os/approvals/{req.pk}/approve", format="json")
    acct = client.get(f"{P}/payments").json()["payoutAccount"]
    assert acct["masked"] == "HDFC Bank ····8901" and acct["ifsc"] == "HDFC0001234"
    from apps.access.security import decrypt

    assert decrypt(PartnerPayoutAccount.objects.get(partner=partner).account_number_enc) == "12345678901"


def test_wallet_settings_and_activity(os_seed):
    partner, client, _ = restaurant_partner()
    w = client.get(f"{P}/wallet").json()
    assert w["balance"] == "0.00" and w["transactions"] == [] and w["payoutAccount"] is None
    s = client.patch(f"{P}/settings", {"notify": {"work": False, "account": False}, "sound": False, "language": "te"}, format="json").json()
    on = {n["key"]: n["on"] for n in s["notify"]}
    assert on["work"] is False and on["account"] is True  # account and payment alerts can't be switched off
    assert s["language"] == "te" and s["sound"] is False
    a = client.get(f"{P}/activity").json()
    assert set(a["status"]) >= {"availability", "verification", "actionRequired", "active", "profilePercent"}
    me = client.get(f"{P}/me").json()["partner"]["profile"]
    assert me["completion"]["percent"] < 100


def test_muted_categories_arrive_read_but_account_alerts_never_mute(db):
    from apps.partners.notifications import notify_partner, unread_count

    partner, client = make_partner("restaurant", "mute@x.test")
    client.patch(f"{P}/settings", {"notify": {"work": False, "account": False}}, format="json")
    notify_partner(partner, "work", "New order")
    notify_partner(partner, "account", "Verified")
    assert partner.notifications.count() == 2 and unread_count(partner) == 1
    assert partner.notifications.get(title="New order").read_at is not None

"""Legal and data-protection checks for the Partner App (India: DPDP Act 2023, IT Rules 2021, Consumer Protection
(E-Commerce) Rules 2020):

- no Partner ID (the contract) without accepting the Partner Terms and Privacy Notice; the acceptance is recorded with
  version, time and IP, once per version, and a new version asks again;
- the owner can download a copy of their data; it holds only their own business, with bank and document numbers masked;
- staff and managers can't download the data, accept terms or close the account;
- the owner can ask Click to close the account (one open request at a time), and it reaches Business OS support;
- the grievance officer is published only when configured (never a made-up contact);
- one partner can never read another's data;
- sign-in is required everywhere; refresh tokens are httpOnly cookies, never in the response body.
"""

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from apps.partners import legal
from apps.partners.models import Partner, PartnerConsent
from apps.partners.tests import CLIENT, LOCATION, PROFILES, authed, partner_catalog  # noqa: F401
from apps.support.models import SupportTicket

pytestmark = pytest.mark.django_db
P = "/api/v1/partner"


def _ready(phone):
    api = APIClient()
    authed(api, phone=phone)
    assert api.post(f"{P}/onboarding/category", {"partnerType": "food", "category": "restaurant"}).status_code == 200
    assert api.patch(f"{P}/onboarding/profile", PROFILES[("food", "restaurant")]).status_code == 200
    assert api.patch(f"{P}/onboarding/location", LOCATION).status_code == 200
    return api


def _onboarded(phone):
    api = _ready(phone)
    r = api.post(f"{P}/onboarding/submit", {"acceptTerms": True}, format="json")
    assert r.status_code == 200, r.content
    return api, Partner.objects.get(partner_code=r.json()["partner"]["partnerCode"])


def test_no_partner_id_without_accepting_the_terms_and_acceptance_is_recorded(partner_catalog):
    api = _ready("+919000000501")
    r = api.post(f"{P}/onboarding/submit", {}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "terms_required"
    assert not Partner.objects.filter(partner_code__isnull=False, memberships__user__phone="+919000000501").exists()
    r = api.post(f"{P}/onboarding/submit", {"acceptTerms": "yes"}, format="json")  # only an explicit true counts
    assert r.json()["error"]["code"] == "terms_required"

    r = api.post(f"{P}/onboarding/submit", {"acceptTerms": True}, format="json", REMOTE_ADDR="203.0.113.9", HTTP_USER_AGENT="Pixel test")
    assert r.status_code == 200 and r.json()["legal"]["accepted"], r.content
    p = Partner.objects.get(partner_code=r.json()["partner"]["partnerCode"])
    rows = PartnerConsent.objects.filter(partner=p)
    assert {c.document for c in rows} == {"partner_terms", "partner_privacy"}
    assert all(c.version == legal.TERMS_VERSION and c.ip_address == "203.0.113.9" and c.user_agent == "Pixel test" for c in rows)
    api.post(f"{P}/onboarding/submit", {"acceptTerms": True}, format="json")  # a retry records nothing twice
    assert PartnerConsent.objects.filter(partner=p).count() == 2


def test_a_new_terms_version_asks_again(partner_catalog, monkeypatch):
    api, p = _onboarded("+919000000502")
    assert api.get(f"{P}/legal").json()["accepted"]
    monkeypatch.setattr(legal, "TERMS_VERSION", "2027-01-01")
    monkeypatch.setitem(legal.DOCS, PartnerConsent.Document.PARTNER_TERMS, "2027-01-01")
    me = api.get(f"{P}/me").json()
    assert me["legal"]["accepted"] is False and me["legal"]["termsVersion"] == "2027-01-01"
    assert api.post(f"{P}/legal", {}, format="json").status_code == 400
    assert api.post(f"{P}/legal", {"accept": True}, format="json").json()["accepted"]
    assert PartnerConsent.objects.filter(partner=p, version="2027-01-01").exists()
    assert PartnerConsent.objects.filter(partner=p, version=legal.PRIVACY_VERSION, document="partner_terms").exists()  # history kept


def test_owner_gets_a_copy_of_only_their_data_with_sensitive_numbers_masked(partner_catalog):
    api, p = _onboarded("+919000000503")
    other, q = _onboarded("+919000000504")
    r = api.post(f"{P}/documents", {"key": "identity_proof", "number": "ABCDE1234F99"}, format="json")
    assert r.status_code in (200, 201), r.content
    r = api.get(f"{P}/account/my-data")
    assert r.status_code == 200 and r["Cache-Control"] == "no-store"
    d = r.json()
    assert d["business"]["partnerCode"] == p.partner_code and d["business"]["name"] == p.business_name
    assert len(d["consents"]) == 2 and d["keptByLaw"]
    text = r.content.decode()
    assert q.partner_code not in text and "9000000504" not in text  # nothing of another business (code, owner phone)
    assert "ABCDE1234F99" not in text  # document number partly hidden
    assert other.get(f"{P}/account/my-data").json()["business"]["partnerCode"] == q.partner_code


def test_staff_cannot_download_data_accept_terms_or_close_the_account(partner_catalog):
    owner, p = _onboarded("+919000000505")
    r = owner.post(f"{P}/team", {"phone": "+919000000506", "name": "Ravi Staff", "role": "staff"}, format="json")
    assert r.status_code in (200, 201), r.content
    staff = APIClient()
    authed(staff, phone="+919000000506")
    assert staff.get(f"{P}/legal").status_code == 200  # everyone can read which terms apply
    assert staff.get(f"{P}/account/my-data").status_code == 403
    assert staff.post(f"{P}/legal", {"accept": True}, format="json").status_code == 403
    assert staff.post(f"{P}/account/close", {"reason": "I want to close it now please"}, format="json").status_code == 403


def test_owner_can_ask_click_to_close_the_account(partner_catalog):
    api, p = _onboarded("+919000000507")
    assert api.post(f"{P}/account/close", {"reason": "short"}, format="json").status_code == 400
    r = api.post(f"{P}/account/close", {"reason": "We are shutting the restaurant down."}, format="json")
    assert r.status_code == 201, r.content
    again = api.post(f"{P}/account/close", {"reason": "We are shutting the restaurant down."}, format="json")
    assert again.json()["id"] == r.json()["id"]  # one open closure request
    t = SupportTicket.objects.get(pk=r.json()["id"])
    assert t.partner == p and t.category == "account" and "shutting the restaurant down" in t.message
    p.refresh_from_db()
    assert p.status == "verification_pending"  # nothing is deleted until Click reviews what is owed


@override_settings(CLICK_GRIEVANCE_OFFICER="", CLICK_GRIEVANCE_EMAIL="", CLICK_GRIEVANCE_PHONE="")
def test_grievance_officer_is_never_made_up():
    assert APIClient().get("/api/v1/support/help").json()["contact"]["grievance"] is None


@override_settings(CLICK_GRIEVANCE_OFFICER="Grievance Officer", CLICK_GRIEVANCE_EMAIL="grievance@click.test", CLICK_GRIEVANCE_PHONE="+91 80 4000 0000")
def test_grievance_officer_is_published_when_configured():
    g = APIClient().get("/api/v1/support/help").json()["contact"]["grievance"]
    assert g["email"] == "grievance@click.test" and g["name"] == "Grievance Officer"


def test_sign_in_is_required_and_refresh_token_never_reaches_javascript(partner_catalog):
    anon = APIClient(**CLIENT)
    for path in ("/me", "/legal", "/account/my-data", "/home", "/settings", "/support/requests"):
        assert anon.get(f"{P}{path}").status_code in (401, 403), path
    assert anon.post(f"{P}/account/close", {"reason": "x" * 20}, format="json").status_code in (401, 403)
    api = APIClient()
    r = authed(api, phone="+919000000508")
    assert "refresh" not in r.json() and "refreshToken" not in r.json()
    cookie = next((c for c in r.cookies.values() if "refresh" in c.key), None)
    assert cookie is not None and cookie["httponly"]

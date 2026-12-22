import pytest
from rest_framework.test import APIClient

from apps.website.models import Enquiry

pytestmark = pytest.mark.django_db
OK = {"topic": "partner", "name": "Ravi Kumar", "email": "ravi@example.com", "phone": "+91 90000 12345", "city": "Hyderabad",
      "message": "I run a restaurant and want to join Click.", "page": "/contact", "consent": True}


def test_enquiry_is_saved_with_a_reference():
    r = APIClient().post("/api/v1/site/enquiries", OK, format="json")
    assert r.status_code == 201, r.content
    ref = r.json()["reference"]
    e = Enquiry.objects.get()
    assert e.reference == ref and ref.startswith("WEB-") and len(ref) == 11
    assert e.topic == "partner" and e.status == "new" and e.city == "Hyderabad"


def test_enquiry_validation_uses_the_error_envelope():
    r = APIClient().post("/api/v1/site/enquiries", {**OK, "name": " ", "email": "nope", "message": "hi", "consent": False}, format="json")
    assert r.status_code == 400
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    assert {"name", "email", "message", "consent"} <= set(err["details"])
    assert not Enquiry.objects.exists()


def test_honeypot_is_acknowledged_but_not_stored():
    r = APIClient().post("/api/v1/site/enquiries", {**OK, "website": "http://spam.example"}, format="json")
    assert r.status_code == 201 and r.json()["received"]
    assert not Enquiry.objects.exists()


def test_topics_are_public():
    r = APIClient().get("/api/v1/site/enquiry-topics")
    assert r.status_code == 200
    assert {"value": "careers", "label": "Careers"} in r.json()["topics"]


def test_new_topics_and_phone_rules():
    ok = APIClient().post("/api/v1/site/enquiries", {**OK, "topic": "become_partner", "phone": "98765 43210"}, format="json")
    assert ok.status_code == 201, ok.content
    assert Enquiry.objects.get().get_topic_display() == "Want to be a Partner"
    for bad in ("12345", "12345 67890", "+91 98765"):
        r = APIClient().post("/api/v1/site/enquiries", {**OK, "phone": bad}, format="json")
        assert r.status_code == 400 and "phone" in r.json()["error"]["details"], bad
    assert APIClient().post("/api/v1/site/enquiries", {**OK, "topic": "press"}, format="json").status_code == 400


# --- Business OS hand-off -------------------------------------------------------------------------------------------
def _org():
    from apps.organization.models import Organization

    return Organization.objects.create(code="click", name="Click")


def test_partner_enquiry_becomes_a_website_sales_lead():
    from apps.sales.models import Lead

    org = _org()
    r = APIClient().post("/api/v1/site/enquiries", {**OK, "topic": "become_partner", "organization": "Ravi's Kitchen"}, format="json")
    assert r.status_code == 201, r.content
    lead = Lead.objects.get(organization=org)
    e = Enquiry.objects.get()
    assert e.os_record == lead.number
    assert lead.source == "website" and lead.lead_type == "partner" and lead.consent_to_contact
    assert lead.company == "Ravi's Kitchen" and e.reference in lead.interest and lead.campaign == e.reference


def test_social_campaign_visitors_are_attributed():
    from apps.sales.models import Lead

    _org()
    page = "/contact?utm_source=instagram&utm_medium=social&utm_campaign=hyd_launch"
    APIClient().post("/api/v1/site/enquiries", {**OK, "topic": "business", "page": page}, format="json")
    lead = Lead.objects.get()
    assert lead.source == "social" and lead.campaign == "hyd_launch" and lead.lead_type == "b2b"


def test_feedback_goes_to_crm_and_other_topics_stay_on_the_website():
    from apps.crm.models import Feedback

    _org()
    APIClient().post("/api/v1/site/enquiries", {**OK, "topic": "feedback"}, format="json")
    APIClient().post("/api/v1/site/enquiries", {**OK, "topic": "careers", "email": "c@example.com"}, format="json")
    fb = Feedback.objects.get()
    assert "ravi@example.com" in fb.comment and fb.topics == ["website"]
    assert Enquiry.objects.get(topic="careers").os_record == ""


def test_enquiry_is_kept_when_business_os_is_not_set_up():
    r = APIClient().post("/api/v1/site/enquiries", {**OK, "topic": "become_partner"}, format="json")
    assert r.status_code == 201
    assert Enquiry.objects.get().os_record == ""


def test_visitor_gets_a_confirmation_and_the_team_a_notification(mailoutbox):
    r = APIClient().post("/api/v1/site/enquiries", OK, format="json")
    assert r.status_code == 201 and r.json()["confirmationSent"] is True
    ref = r.json()["reference"]
    assert len(mailoutbox) == 2
    visitor, team = mailoutbox
    assert visitor.to == ["ravi@example.com"] and ref in visitor.subject and ref in visitor.body
    assert visitor.alternatives and "text/html" == visitor.alternatives[0][1]
    assert team.reply_to == ["ravi@example.com"] and "Ravi Kumar" in team.body and "+91 90000 12345" in team.body
    assert Enquiry.objects.get().confirmation_sent


def test_mail_failure_never_breaks_the_form(monkeypatch):
    from apps.website import mailer

    def boom(*a, **k):
        raise OSError("smtp down")
    monkeypatch.setattr(mailer, "_send", boom)
    r = APIClient().post("/api/v1/site/enquiries", OK, format="json")
    assert r.status_code == 201 and r.json()["confirmationSent"] is False
    assert Enquiry.objects.filter(confirmation_sent=False).exists()


def test_only_agreed_and_published_feedback_becomes_a_voice():
    c = APIClient()
    fb = {**OK, "topic": "feedback", "name": "Asha Rao", "message": "Ordering dinner and a cab from one app was easy."}
    c.post("/api/v1/site/enquiries", {**fb, "may_publish": True}, format="json")
    c.post("/api/v1/site/enquiries", {**fb, "name": "Private Person", "may_publish": False}, format="json")
    c.post("/api/v1/site/enquiries", {**OK, "may_publish": True}, format="json")  # partner topic: never publishable
    assert c.get("/api/v1/site/voices").json()["voices"] == []
    Enquiry.objects.update(voice_published=True)
    voices = c.get("/api/v1/site/voices").json()["voices"]
    assert voices == [{"name": "Asha", "context": "Customer, Hyderabad", "quote": fb["message"], "rating": None}]

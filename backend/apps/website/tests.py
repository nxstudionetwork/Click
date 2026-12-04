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

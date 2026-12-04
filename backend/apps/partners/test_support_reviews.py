"""Partner support requests (raise, follow, reply, close; only your own) and the read-only Reviews page."""

import pytest

from apps.partners.test_home import make_partner
from apps.support.models import SupportMessage, SupportTicket

pytestmark = pytest.mark.django_db
P = "/api/v1/partner"


@pytest.fixture(autouse=True)
def partner_catalog(db):
    from apps.partners.catalog import apply_catalog
    from apps.partners.models import PartnerCategory, PartnerType

    apply_catalog(PartnerType, PartnerCategory)


def test_partner_raises_a_request_follows_the_reply_and_closes_it():
    partner, client = make_partner("plumber", "pipes@support.test")
    bad = client.post(f"{P}/support/requests", {"category": "payout", "subject": "x", "message": "short"}, format="json")
    assert bad.status_code == 400 and set(bad.json()["error"]["details"]["fields"]) == {"subject", "message"}

    r = client.post(f"{P}/support/requests", {"category": "payout", "subject": "Payout missing",
                                              "message": "Last week's payout hasn't arrived in my bank."}, format="json")
    assert r.status_code == 201 and r.json()["isOpen"]
    again = client.post(f"{P}/support/requests", {"category": "payout", "subject": "Payout missing",
                                                  "message": "Last week's payout hasn't arrived in my bank."}, format="json")
    assert again.json()["id"] == r.json()["id"]  # a double tap doesn't open a second request
    t = SupportTicket.objects.get(pk=r.json()["id"])
    assert t.partner == partner and t.customer is None and t.priority == "important"

    SupportMessage.objects.create(ticket=t, sender="support", body="We’re checking with the bank.")
    d = client.get(f"{P}/support/requests/{t.pk}").json()
    assert [m["from"] for m in d["messages"]] == ["you", "support"] and d["status"] == "in_progress"
    assert partner.notifications.filter(title="Click. Partner support replied").exists()

    assert client.post(f"{P}/support/requests/{t.pk}", {"body": "Thanks, any update?"}, format="json").status_code == 200
    assert client.delete(f"{P}/support/requests/{t.pk}").json()["status"] == "closed"
    assert client.post(f"{P}/support/requests/{t.pk}", {"body": "One more thing"}, format="json").status_code == 409

    _, other = make_partner("plumber", "other@support.test")
    assert other.get(f"{P}/support/requests/{t.pk}").status_code == 404
    assert other.get(f"{P}/support/requests").json()["requests"] == []


def test_reviews_are_read_only_and_only_the_partners_own():
    from apps.professionals.models import ProviderProfile, ServiceCategory

    partner, client = make_partner("electrician", "sparks@reviews.test")
    cat = ServiceCategory.objects.create(slug="rev-electrical", name="Electrical", profession="Electrician", group="home")
    ProviderProfile.objects.create(partner=partner, category=cat)
    d = client.get(f"{P}/reviews").json()
    assert d["count"] == 0 and d["average"] is None and len(d["trend"]) == 6 and d["reviews"] == []
    assert client.delete(f"{P}/reviews").status_code == 405
    assert client.post(f"{P}/reviews", {}, format="json").status_code == 405

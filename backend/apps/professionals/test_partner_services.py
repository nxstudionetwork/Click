"""Services mode of Click Partner: job screen with structured quotes, services & prices, hours & days off, portfolio, performance."""

from datetime import timedelta
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.professionals import engine
from apps.professionals.tests import book, catalog, home, pro  # noqa: F401 (fixtures/helpers)

pytestmark = pytest.mark.django_db
S = "/api/v1/partner/services"


def test_only_service_partners(catalog):
    from apps.partners.test_home import make_partner

    _, hotel = make_partner("hotel", "h@x.test")
    assert hotel.get(f"{S}/catalog").json()["error"]["code"] == "not_services"


def test_job_screen_hides_customer_until_accepted_and_takes_structured_quotes(auth_api, catalog, home):
    p, pc = pro(catalog, "Ramesh Kumar")
    b = book(auth_api, catalog["other"], home, p).json()
    req = pc.get(f"{S}/jobs").json()
    assert req["views"][0]["count"] == 1
    offer = pc.get(f"{S}/jobs/{b['id']}").json()
    assert offer["offer"] is True and offer["customer"]["phone"] == "" and offer["address"]["line"] == ""
    d = pc.post(f"{S}/jobs/{b['id']}/accept", format="json").json()
    assert d["offer"] is False and d["address"]["line"].startswith("1 Test Road")
    pc.post(f"{S}/jobs/{b['id']}/on_the_way", format="json")
    d = pc.post(f"{S}/jobs/{b['id']}/arrived", format="json").json()
    assert d["needs"]["quote"] is True
    q = pc.post(f"{S}/jobs/{b['id']}/quote", {"amount": "1450", "note": "Replace the pipe section"}, format="json").json()
    assert q["status"] == "quote_pending" and q["quotes"][0]["amount"] == "1450.00" and q["quotes"][0]["note"] == "Replace the pipe section"
    assert pc.get(f"{S}/jobs", {"view": "active"}).json()["results"][0]["id"] == b["id"]


def test_own_prices_reach_customers_and_services_can_be_added(auth_api, catalog, home):
    p, pc = pro(catalog, "Ramesh Kumar")
    cat = pc.get(f"{S}/catalog").json()
    tap = next(j for c in cat["categories"] for j in c["jobs"] if j["name"] == "Tap repair")
    assert tap["catalogPrice"] == "199.00" and tap["ownPrice"] is None
    assert pc.put(f"{S}/catalog/jobs/{tap['id']}/price", {"price": "999"}, format="json").status_code == 400  # > 3× catalogue
    pc.put(f"{S}/catalog/jobs/{tap['id']}/price", {"price": "249"}, format="json")
    est = auth_api.post("/api/v1/customer/services/estimate", {"jobId": tap["id"], "providerId": str(p.id), "addressId": str(home.id), "mode": "now"},
                        format="json").json()
    assert est["price"] == "249.00"
    other = next(j for c in cat["categories"] for j in c["jobs"] if j["pricing"] == "quote")
    assert pc.put(f"{S}/catalog/jobs/{other['id']}/price", {"price": "100"}, format="json").status_code == 409
    catalog["cook"].partner_categories = "plumber"
    catalog["cook"].save()
    r = pc.post(f"{S}/catalog/categories/{catalog['cook'].id}", {"offered": True}, format="json").json()
    assert next(c for c in r["categories"] if c["name"] == "Cook")["offered"] is True
    assert pc.post(f"{S}/catalog/categories/{catalog['plumbing'].id}", {"offered": False}, format="json").json()["error"]["code"] == "primary_category"
    pc.patch(f"{S}/catalog", {"instantEnabled": False}, format="json")
    p.refresh_from_db()
    assert p.instant_enabled is False and engine.available_now(p) is False


def test_hours_and_days_off_decide_when_customers_can_book(auth_api, catalog, home):
    p, pc = pro(catalog, "Ramesh Kumar")
    bad = pc.put(f"{S}/schedule", {"hours": [{"weekday": 0, "slots": [{"startsAt": "10:00", "endsAt": "09:00"}]}]}, format="json")
    assert bad.status_code == 400
    sched = pc.put(f"{S}/schedule", {"hours": [{"weekday": d, "slots": [{"startsAt": "09:00", "endsAt": "18:00"}]} for d in range(7)]}, format="json").json()
    assert sched["hours"][0]["slots"] == [{"startsAt": "09:00", "endsAt": "18:00"}]
    tomorrow = timezone.localdate() + timedelta(days=1)
    assert any(s["start"].startswith(tomorrow.isoformat()) for s in engine.slots(p, catalog["tap"]))
    off = pc.post(f"{S}/time-off", {"startsOn": tomorrow.isoformat(), "endsOn": tomorrow.isoformat(), "reason": "Festival"}, format="json").json()
    assert off["timeOff"][0]["reason"] == "Festival"
    assert not any(s["start"].startswith(tomorrow.isoformat()) for s in engine.slots(p, catalog["tap"]))
    pc.delete(f"{S}/time-off/{off['timeOff'][0]['id']}")
    assert any(s["start"].startswith(tomorrow.isoformat()) for s in engine.slots(p, catalog["tap"]))


def test_portfolio_and_performance(catalog, settings, tmp_path):
    from PIL import Image

    settings.MEDIA_ROOT = tmp_path
    p, pc = pro(catalog, "Ramesh Kumar")
    buf = BytesIO()
    Image.new("RGB", (800, 600), (40, 90, 200)).save(buf, "PNG")
    r = pc.post(f"{S}/portfolio", {"file": SimpleUploadedFile("work.png", buf.getvalue(), content_type="image/png"), "caption": "Bathroom fitting"},
                format="multipart")
    assert r.status_code == 201 and r.json()["photos"][0]["url"].endswith(".webp")
    assert pc.delete(f"{S}/portfolio/{r.json()['photos'][0]['id']}").json()["photos"] == []
    perf = pc.get(f"{S}/performance", {"days": 7}).json()
    assert perf["completed"] == 0 and len(perf["byDay"]) == 7

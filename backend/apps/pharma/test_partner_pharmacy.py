"""Pharmacy mode of Click Partner: prescription queue and review, medicines and stock with history, compliance, insights."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.pharma.models import Prescription, StockMove
from apps.pharma.tests import order, pharmacy, upload  # noqa: F401 (fixtures/helpers)

pytestmark = pytest.mark.django_db
PH = "/api/v1/partner/pharmacy"


def pharmacy_partner(store):
    from apps.partners.models import PartnerStore
    from apps.partners.test_home import make_partner

    partner, client = make_partner("pharmacy", "chemist@x.test", name="Care Pharmacy")
    PartnerStore.objects.create(partner=partner, store=store)
    return partner, client


def test_only_pharmacy_partners(pharmacy):
    from apps.partners.test_home import make_partner

    _, rest = make_partner("restaurant", "r@x.test")
    assert rest.get(f"{PH}/medicines").json()["error"]["code"] == "not_pharmacy"
    _, unlinked = make_partner("pharmacy", "p@x.test")
    assert unlinked.get(f"{PH}/medicines").json()["error"]["code"] == "not_connected"


def test_prescription_queue_and_review_rules(auth_api, customer, address, pharmacy, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    store, otc, rx = pharmacy
    _, c = pharmacy_partner(store)
    rid = upload(auth_api, store).json()["id"]
    q = c.get(f"{PH}/prescriptions").json()
    assert q["views"][0]["count"] == 1 and q["results"][0]["customer"] and q["results"][0]["canReview"] is True
    assert q["rxProducts"][0]["name"] == "Amoxicillin 500 mg"
    assert c.get(q["results"][0]["fileUrl"]).status_code == 200  # the pharmacy can open the document
    assert c.post(f"{PH}/prescriptions/{rid}/review", {"outcome": "rejected"}, format="json").status_code == 400  # needs a reason
    assert c.post(f"{PH}/prescriptions/{rid}/review", {"outcome": "partial"}, format="json").status_code == 400  # needs items
    r = c.post(f"{PH}/prescriptions/{rid}/review", {"outcome": "partial", "approvedProductIds": [str(rx.id)], "validDays": 10,
                                                   "note": "Antibiotic only"}, format="json").json()
    assert r["status"] == "partial" and r["approvedItems"][0]["name"] == "Amoxicillin 500 mg"
    assert Prescription.objects.get(pk=rid).valid_until == timezone.localdate() + timedelta(days=10)
    assert c.post(f"{PH}/prescriptions/{rid}/review", {"outcome": "verified"}, format="json").status_code == 409


def test_medicines_stock_history_and_expiry(pharmacy):
    store, otc, rx = pharmacy
    _, c = pharmacy_partner(store)
    new = c.post(f"{PH}/medicines", {"name": "Cetirizine 10 mg", "price": "40", "mrp": "35", "stock": 20}, format="json")
    assert new.status_code == 400 and "price" in new.json()["error"]["details"]  # never above MRP
    med = c.post(f"{PH}/medicines", {"name": "Cetirizine 10 mg", "price": "30", "mrp": "35", "unit": "10 tablets", "stock": 20,
                                     "requiresPrescription": False}, format="json").json()
    assert med["stock"] == 20 and med["state"] == "ok"
    assert c.post(f"{PH}/medicines/{med['id']}/stock", {"change": -25, "reason": "count"}, format="json").status_code == 400
    assert c.post(f"{PH}/medicines/{med['id']}/stock", {"change": 5, "reason": "expired"}, format="json").status_code == 400
    soon = (timezone.localdate() + timedelta(days=20)).isoformat()
    r = c.post(f"{PH}/medicines/{med['id']}/stock", {"change": 10, "reason": "received", "batch": "B42", "expiresOn": soon}, format="json").json()
    assert r["stock"] == 30
    c.post(f"{PH}/medicines/{med['id']}/stock", {"change": -25, "reason": "damaged", "note": "Water damage"}, format="json")
    lst = c.get(f"{PH}/medicines", {"view": "low"}).json()
    assert [m["name"] for m in lst["results"]] == ["Cetirizine 10 mg"]
    hist = c.get(f"{PH}/stock-history").json()
    assert [m["change"] for m in hist["moves"]][:3] == [-25, 10, 20] and hist["expiring"][0]["batch"] == "B42"
    assert StockMove.objects.filter(product_id=med["id"]).count() == 3
    assert c.patch(f"{PH}/medicines/{rx.id}", {"isAvailable": False}, format="json").json()["state"] == "off"


def test_compliance_settings_and_insights(pharmacy):
    store, otc, rx = pharmacy
    _, c = pharmacy_partner(store)
    comp = c.get(f"{PH}/compliance").json()
    assert comp["ready"] is False and comp["rxOnlyListed"] == 1 and comp["documents"]
    comp = c.patch(f"{PH}/compliance", {"pharmacistName": "Dr. Kavya Rao", "pharmacistRegistration": "KSPC 12345", "lowStockThreshold": 5},
                   format="json").json()
    assert comp["ready"] is True and comp["lowStockThreshold"] == 5
    ins = c.get(f"{PH}/insights", {"days": 7}).json()
    assert ins["orders"] == 0 and ins["sales"] == "0.00"

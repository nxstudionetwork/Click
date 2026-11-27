"""Shop mode of Click Partner: products, variants, photos, stock history, deals, hours, insights — on the customer catalogue."""

from datetime import timedelta
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.catalog.models import ProductDeal
from apps.partners.models import PartnerStore
from apps.partners.test_home import make_partner, partner_catalog  # noqa: F401 (fixtures)
from conftest import make_store

pytestmark = pytest.mark.django_db
SH = "/api/v1/partner/shop"


def shop():
    store = make_store("Stride Sports", store_type="retail")
    partner, client = make_partner("retail-store", "shop@x.test", name="Stride Sports")
    PartnerStore.objects.create(partner=partner, store=store)
    return store, client


def test_only_shop_partners(db):
    _, hotel = make_partner("hotel", "h@x.test")
    assert hotel.get(f"{SH}/products").json()["error"]["code"] == "not_shop"
    _, unlinked = make_partner("retail-store", "u@x.test")
    assert unlinked.get(f"{SH}/products").json()["error"]["code"] == "not_connected"


def test_products_reach_customers_with_variants_and_mrp_rules(api):
    store, c = shop()
    bad = c.post(f"{SH}/products", {"name": "Running shoe", "price": "2999", "mrp": "2500"}, format="json")
    assert bad.status_code == 400 and "mrp" in bad.json()["error"]["details"]
    p = c.post(f"{SH}/products", {"name": "Running shoe", "brand": "Stride", "price": "2999", "mrp": "3999", "stock": 12, "barcode": "8901234567890",
                                  "returnDays": 7}, format="json")
    assert p.status_code == 201, p.content
    pid = p.json()["id"]
    assert c.post(f"{SH}/products", {"name": "running SHOE", "price": "1"}, format="json").status_code == 409
    v = c.post(f"{SH}/products/{pid}/variants", {"options": [{"name": "Size", "value": "9"}], "price": "2999", "stock": 4}, format="json").json()
    assert v["variants"][0]["options"] == [{"name": "Size", "value": "9"}]
    assert c.post(f"{SH}/products/{pid}/variants", {"options": [{"name": "Size", "value": "9"}], "price": "2999"}, format="json").status_code == 409
    detail = api.get(f"/api/v1/products/{pid}").json()
    assert detail["name"] == "Running shoe" and detail["price"] == "2999.00"
    c.patch(f"{SH}/products/{pid}", {"isAvailable": False}, format="json")
    assert c.get(f"{SH}/products", {"view": "off"}).json()["results"][0]["id"] == pid


def test_stock_history_photos_deals_hours_and_insights(settings, tmp_path):
    from PIL import Image

    settings.MEDIA_ROOT = tmp_path
    store, c = shop()
    pid = c.post(f"{SH}/products", {"name": "Water bottle", "price": "499", "stock": 10}, format="json").json()["id"]
    assert c.post(f"{SH}/products/{pid}/stock", {"change": -11, "reason": "count"}, format="json").status_code == 400
    r = c.post(f"{SH}/products/{pid}/stock", {"change": -7, "reason": "damaged", "note": "Leaking caps"}, format="json").json()
    assert r["stock"] == 3 and r["state"] == "low"
    assert [m["change"] for m in c.get(f"{SH}/stock-history").json()["moves"]] == [-7, 10]

    buf = BytesIO()
    Image.new("RGB", (900, 900), (200, 30, 30)).save(buf, "PNG")
    ph = c.post(f"{SH}/products/{pid}/photos", {"file": SimpleUploadedFile("b.png", buf.getvalue(), content_type="image/png")}, format="multipart")
    assert ph.status_code == 201 and ph.json()["images"][0]["src"].endswith(".webp")

    ends = (timezone.now() + timedelta(days=3)).isoformat()
    assert c.post(f"{SH}/products/{pid}/deals", {"percentOff": 80, "endsAt": ends}, format="json").status_code == 400
    d = c.post(f"{SH}/products/{pid}/deals", {"percentOff": 20, "endsAt": ends, "kind": "flash"}, format="json").json()
    assert d["deal"]["percentOff"] == 20 and ProductDeal.objects.filter(product_id=pid, is_active=True).count() == 1
    assert c.post(f"{SH}/products/{pid}/deals", {"percentOff": 10, "endsAt": ends}, format="json").json()["error"]["code"] == "deal_overlap"
    c.post(f"{SH}/products/{pid}/deals", {"dealId": d["deals"][0]["id"]}, format="json")
    assert not ProductDeal.objects.filter(product_id=pid, is_active=True).exists()

    assert c.put(f"{SH}/hours", {"hours": [{"weekday": 0, "slots": [{"opensAt": "10:00", "closesAt": "09:00"}]}]}, format="json").status_code == 400
    h = c.put(f"{SH}/hours", {"hours": [{"weekday": i, "slots": [{"opensAt": "09:00", "closesAt": "21:00"}]} for i in range(7)]}, format="json").json()
    assert h["hours"][6]["slots"] == [{"opensAt": "09:00", "closesAt": "21:00"}]
    ins = c.get(f"{SH}/insights", {"days": 7}).json()
    assert ins["orders"] == 0 and ins["lowStock"] == 1

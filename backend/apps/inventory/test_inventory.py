"""Module 6 — Inventory & Warehouse: receiving from Procurement → put-away → reserve → pick → pack → dispatch,
transfers through transit, blind counts with segregated approval, adjustments, expiry / write-off, returns,
ownership separation, warehouse scope and ledger integrity."""

from decimal import Decimal as D

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.finance.models import Journal
from apps.inventory import control, stock
from apps.inventory.models import (FulfillmentOrder, InventoryException, InventoryItem, InventoryReceipt, InventoryTask, QualityCase, StockAdjustment,
                                   StockBalance, StockMove, StockOwner, TransferOrder, Warehouse)
from apps.users.models import User

I = "/api/v1/os/inventory"
pytestmark = pytest.mark.django_db


def approve(email, approval_id, ok=200):
    r = signed_in(email).post(f"/api/v1/os/approvals/{approval_id}/approve", {"comment": "ok"}, format="json")
    assert r.status_code == ok, r.content
    return r


def wh(org, code):
    return Warehouse.objects.get(organization=org, code=code)


def item(org, sku):
    return InventoryItem.objects.get(organization=org, sku=sku)


def loc(w, code):
    return w.locations.get(code=code)


def avail(org, sku, code):
    return stock.available(item(org, sku), wh(org, code), stock.click_owner(org))


def test_procurement_receipt_putaway_and_avg_cost(os_seed):
    from apps.finance import ledger
    from apps.procurement.models import GoodsReceipt, ProcurementCategory, PurchaseOrder, PurchaseOrderLine, Supplier

    org = os_seed
    kabir = User.objects.get(email="kabir.malhotra@click.dev")
    sup = Supplier.objects.filter(organization=org, status="active").first()
    hyd = wh(org, "HYD-CWH")
    po = PurchaseOrder.objects.create(organization=org, number="PO-T0001", supplier=sup, entity=ledger.default_entity(org), org_unit=hyd.org_unit,
                                      category=ProcurementCategory.objects.get(organization=org, code="OPS-INV"), status="sent", created_by=kabir,
                                      subtotal=D("4400"), total=D("4400"))
    ln = PurchaseOrderLine.objects.create(order=po, line_no=1, description="Shipping boxes", sku="PKG-BOX-M", quantity=200, unit_price=D("22"), line_total=D("4400"),
                                          is_inventory=True)
    before = stock.on_hand(item(org, "PKG-BOX-M"), warehouse=hyd, owner=stock.click_owner(org))
    ravi = signed_in("ravi.kumar@click.dev")
    r = ravi.post(f"/api/v1/os/procurement/orders/{po.pk}/receive", {"lines": [{"lineId": str(ln.pk), "receivedQty": "200"}]}, format="json")
    assert r.status_code in (200, 201), r.content
    grn = GoodsReceipt.objects.get(order=po)
    assert grn.inventory_status == "posted"
    rc = InventoryReceipt.objects.get(source_type="procurement.grn", source_id=str(grn.pk))
    assert rc.status == "putaway"
    dock = loc(hyd, "RECV")
    assert StockBalance.objects.get(item__sku="PKG-BOX-M", location=dock, owner__kind="click").quantity == 200
    # weighted average: 350 @ 18.50 + 200 @ 22 → 19.7727
    assert item(org, "PKG-BOX-M").avg_cost == D("19.7727")
    task = InventoryTask.objects.get(reference_id=str(rc.pk), kind="putaway")
    assert task.suggested_location.code == "A-01-01"  # consolidate with existing stock
    other = loc(hyd, "A-01-04")
    r = ravi.post(f"{I}/tasks/{task.pk}/complete", {"locationId": str(other.pk)}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "override_reason_required"
    r = ravi.post(f"{I}/tasks/{task.pk}/complete", {"locationId": str(task.suggested_location_id)}, format="json")
    assert r.status_code == 200, r.content
    rc.refresh_from_db()
    assert rc.status == "completed"
    assert stock.on_hand(item(org, "PKG-BOX-M"), warehouse=hyd, owner=stock.click_owner(org)) == before + 200
    # the same GRN handed over again (retry) does nothing
    from apps.inventory.setup import from_procurement

    from_procurement(grn, list(grn.lines.select_related("order_line")))
    assert InventoryReceipt.objects.filter(source_id=str(grn.pk)).count() == 1


def test_unmapped_sku_waits_for_details(os_seed):
    from apps.finance import ledger
    from apps.procurement.models import GoodsReceipt, GoodsReceiptLine, ProcurementCategory, PurchaseOrder, PurchaseOrderLine, Supplier

    org = os_seed
    sup = Supplier.objects.filter(organization=org, status="active").first()
    po = PurchaseOrder.objects.create(organization=org, number="PO-T0002", supplier=sup, entity=ledger.default_entity(org), org_unit=wh(org, "HYD-CWH").org_unit,
                                      category=ProcurementCategory.objects.get(organization=org, code="OPS-INV"), status="sent",
                                      created_by=User.objects.get(email="kabir.malhotra@click.dev"))
    pl = PurchaseOrderLine.objects.create(order=po, line_no=1, description="Rice 5kg", sku="", quantity=10, unit_price=D("400"), line_total=D("4000"),
                                          is_inventory=True)
    grn = GoodsReceipt.objects.create(organization=org, number="GRN-T1", order=po, received_by=User.objects.get(email="ravi.kumar@click.dev"),
                                      received_on=timezone.localdate(), status="accepted")
    GoodsReceiptLine.objects.create(receipt=grn, order_line=pl, received_qty=10)
    from apps.inventory.setup import from_procurement

    from_procurement(grn, list(grn.lines.select_related("order_line")))
    rc = InventoryReceipt.objects.get(source_id=str(grn.pk))
    assert rc.status == "mapping" and not StockMove.objects.filter(reference_id=str(rc.pk)).exists()
    assert InventoryException.objects.filter(kind="receipt_details_missing", status="open").exists()
    line = rc.lines.get()
    ravi = signed_in("ravi.kumar@click.dev")
    r = ravi.post(f"{I}/receipt-lines/{line.pk}", {"itemId": str(item(org, "ORG-RICE-5KG").pk)}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "mapping"  # rice is batch + expiry controlled
    r = ravi.post(f"{I}/receipt-lines/{line.pk}", {"batchNo": "RICE-B9", "expiryDate": str(timezone.localdate() + timezone.timedelta(days=180))}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "putaway", r.content


def test_reserve_pick_pack_dispatch_never_oversells(os_seed):
    org = os_seed
    hyd = wh(org, "HYD-CWH")
    manoj = signed_in("manoj.yadav@click.dev")
    rice = item(org, "ORG-RICE-5KG")
    free = avail(org, "ORG-RICE-5KG", "HYD-CWH")
    assert free == 150
    r = manoj.post(f"{I}/fulfillment", {"warehouseId": str(hyd.pk), "purpose": "Partner sampling event", "lines": [{"itemId": str(rice.pk), "quantity": "160"}]},
                   format="json")
    assert r.status_code == 201, r.content
    fo = FulfillmentOrder.objects.get(pk=r.json()["id"])
    assert fo.status == "backordered" and fo.lines.get().reserved_qty == 150
    assert avail(org, "ORG-RICE-5KG", "HYD-CWH") == 0
    # reserved stock can't be quarantined out from under the order
    case = {"kind": "quarantine", "locationId": str(loc(hyd, "A-01-03").pk), "itemId": str(rice.pk), "batchNo": "RICE-B2", "quantity": "5", "reasonCode": "quality_hold"}
    assert manoj.post(f"{I}/quality", case, format="json").json()["error"]["code"] == "stock_reserved"
    assert manoj.post(f"{I}/fulfillment/{fo.pk}/pick").status_code == 200
    picks = list(InventoryTask.objects.filter(reference_id=str(fo.pk), kind="pick").order_by("created_at"))
    assert picks[0].batch_no == "RICE-B1"  # FEFO: the batch expiring first is picked first
    ravi = signed_in("ravi.kumar@click.dev")
    r = ravi.post(f"{I}/tasks/{picks[0].pk}/pick", {"itemCode": "PKG-BOX-M"}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "wrong_item"
    for t in picks:
        r = ravi.post(f"{I}/tasks/{t.pk}/pick", {"itemCode": rice.barcode, "locationCode": t.from_location.barcode}, format="json")
        assert r.status_code == 200, r.content
    fo.refresh_from_db()
    assert fo.status == "picked"
    assert ravi.post(f"{I}/fulfillment/{fo.pk}/pack", {"weightKg": "760"}, format="json").status_code == 200
    fo.refresh_from_db()
    assert fo.status == "packed"
    assert ravi.post(f"{I}/fulfillment/{fo.pk}/dispatch", {"carrier": "X"}, format="json").status_code == 403  # picker can't dispatch
    r = manoj.post(f"{I}/fulfillment/{fo.pk}/dispatch", {"carrier": "BlueDart", "tracking": "BD123"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "dispatched", r.content
    assert manoj.post(f"{I}/fulfillment/{fo.pk}/dispatch", {}, format="json").status_code == 200  # retry-safe
    assert stock.on_hand(rice, warehouse=hyd) == 0
    assert StockMove.objects.filter(reference_id=str(fo.pk), kind="dispatch").count() == 2
    assert not Journal.objects.filter(source_type="inventory.fulfillment").exists()  # internal issue, not a sale: no COGS


def test_transfer_in_transit_and_shortage(os_seed):
    org = os_seed
    hyd, dl = wh(org, "HYD-CWH"), wh(org, "DEL-DS1")
    manoj = signed_in("manoj.yadav@click.dev")
    box = item(org, "PKG-BOX-M")
    r = manoj.post(f"{I}/transfers", {"fromWarehouseId": str(hyd.pk), "toWarehouseId": str(dl.pk), "reason": "Delhi dark store launch",
                                      "lines": [{"itemId": str(box.pk), "quantity": "100"}]}, format="json")
    assert r.status_code == 201, r.content
    t = TransferOrder.objects.get(pk=r.json()["id"])
    assert t.status == "approved"  # below the approval value
    assert manoj.post(f"{I}/transfers/{t.pk}/ship", {"carrier": "Own van"}, format="json").status_code == 200
    assert stock.available(box, dl) == 0  # never available at the destination before receipt
    assert stock.on_hand(box, warehouse=dl, states=("in_transit",)) == 100
    nisha = signed_in("nisha.verma@click.dev")
    t.refresh_from_db()
    line = t.lines.get()
    r = nisha.post(f"{I}/transfers/{t.pk}/receive", {"lines": [{"lineId": str(line.pk), "receivedQty": "96"}]}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "received", r.content
    assert stock.on_hand(box, warehouse=dl, states=("missing",)) == 4
    assert InventoryException.objects.filter(kind="transfer_shortage").exists()
    assert InventoryTask.objects.filter(warehouse=dl, kind="putaway", item=box, quantity=96).exists()
    # Delhi supervisor can't ship from Hyderabad
    t2 = manoj.post(f"{I}/transfers", {"fromWarehouseId": str(hyd.pk), "toWarehouseId": str(dl.pk), "reason": "more", "lines": [{"itemId": str(box.pk), "quantity": "5"}]},
                    format="json").json()
    assert nisha.post(f"{I}/transfers/{t2['id']}/ship", {}, format="json").status_code == 403


def test_blind_count_needs_someone_else_to_approve(os_seed):
    org = os_seed
    hyd = wh(org, "HYD-CWH")
    manoj = signed_in("manoj.yadav@click.dev")
    r = manoj.post(f"{I}/counts", {"warehouseId": str(hyd.pk), "kind": "scheduled", "locationId": str(loc(hyd, "A-01-01").pk)}, format="json")
    assert r.status_code == 201, r.content
    cid = r.json()["id"]
    detail = manoj.get(f"{I}/counts/{cid}").json()
    assert detail["blindHidden"] and all(x["system"] is None for x in detail["detail"])
    click_line = next(x for x in detail["detail"] if x["owner"] == "click")
    rows = [{"lineId": x["id"], "quantity": "347" if x is click_line else "100"} for x in detail["detail"]]  # 3 boxes short
    assert manoj.post(f"{I}/counts/{cid}/record", {"lines": rows}, format="json").status_code == 200
    r = manoj.post(f"{I}/counts/{cid}/submit")
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.content
    appr = r.json()["approvalId"]
    approve("manoj.yadav@click.dev", appr, ok=403)  # the counter can't approve their own variance
    approve("sana.qureshi@click.dev", appr)
    adj = StockAdjustment.objects.get(count_id=cid)
    assert adj.status == "posted" and adj.delta == -3
    assert StockBalance.objects.get(location=loc(hyd, "A-01-01"), item__sku="PKG-BOX-M", owner__kind="click").quantity == 347
    j = Journal.objects.get(source_type="inventory.adjustment", source_id=str(adj.pk))
    assert j.status == "posted" and j.total == D("55.50")  # 3 × 18.50, Click-owned only


def test_adjustments_reason_evidence_threshold_and_ownership(os_seed):
    org = os_seed
    hyd = wh(org, "HYD-CWH")
    manoj = signed_in("manoj.yadav@click.dev")
    base = {"locationId": str(loc(hyd, "A-01-01").pk), "itemId": str(item(org, "PKG-BOX-M").pk), "note": "Torn boxes binned"}
    assert manoj.post(f"{I}/adjustments", {**base, "delta": "-2", "reasonCode": "suspected_loss"}, format="json").json()["error"]["code"] == "evidence_required"
    r = manoj.post(f"{I}/adjustments", {**base, "delta": "-2", "reasonCode": "count_error"}, format="json")
    assert r.status_code == 201 and r.json()["status"] == "posted"  # small: no approval needed
    scan = {"locationId": str(loc(hyd, "A-01-04").pk), "itemId": str(item(org, "EQP-SCAN-ZB").pk), "note": "Scanner dropped and broken"}
    r = manoj.post(f"{I}/adjustments", {**scan, "delta": "-2", "reasonCode": "count_error"}, format="json")
    assert r.status_code == 201 and r.json()["status"] == "pending_approval"  # ₹16,400 ≥ ₹10,000
    # consignment stock: always approval, and never a Click journal
    cons = StockOwner.objects.get(organization=org, kind="consignment")
    r = manoj.post(f"{I}/adjustments", {**base, "ownerId": str(cons.pk), "delta": "-1", "reasonCode": "count_error"}, format="json")
    adj = StockAdjustment.objects.get(pk=r.json()["id"])
    assert adj.status == "pending_approval"
    approve("sana.qureshi@click.dev", adj.approval_id)
    adj.refresh_from_db()
    assert adj.status == "posted" and not Journal.objects.filter(source_type="inventory.adjustment", source_id=str(adj.pk)).exists()
    # valuation counts only Click-owned stock
    v = signed_in("sana.qureshi@click.dev").get(f"{I}/valuation").json()
    assert any(x["ownerKind"] == "consignment" for x in v["notClickOwned"])
    assert all(row["sku"] != "PKG-BOX-M" or D(row["quantity"]) == 348 for row in v["lines"] if row["warehouse"] == "HYD-CWH")


def test_expired_stock_leaves_available_and_write_off_needs_approval(os_seed):
    org = os_seed
    hyd = wh(org, "HYD-CWH")
    rice = item(org, "ORG-RICE-5KG")
    StockBalance.objects.filter(item=rice, batch_no="RICE-B1").update(expiry_date=timezone.localdate() - timezone.timedelta(days=1))
    assert control.expire_batches(org) == 1
    assert avail(org, "ORG-RICE-5KG", "HYD-CWH") == 90
    case = QualityCase.objects.get(kind="expired")
    manoj = signed_in("manoj.yadav@click.dev")
    r = manoj.post(f"{I}/quality/{case.pk}/decide", {"decision": "release"}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "expired_not_sellable"
    r = manoj.post(f"{I}/quality/{case.pk}/decide", {"decision": "dispose", "inspectionNotes": "Past expiry"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "pending_approval"
    approve("manoj.yadav@click.dev", r.json()["approvalId"], ok=403)
    approve("sana.qureshi@click.dev", r.json()["approvalId"])
    case.refresh_from_db()
    assert case.status == "closed" and stock.on_hand(rice, warehouse=hyd, states=("expired",)) == 0
    assert Journal.objects.get(source_type="inventory.quality", source_id=str(case.pk)).total == D("24600.00")  # 60 × 410 moving-average cost (not the batch price)


def test_customer_return_goes_to_inspection_first(os_seed):
    org = os_seed
    hyd = wh(org, "HYD-CWH")
    ravi = signed_in("ravi.kumar@click.dev")
    box = item(org, "PKG-BOX-M")
    r = ravi.post(f"{I}/returns", {"kind": "customer", "warehouseId": str(hyd.pk), "reason": "Wrong size", "lines": [{"itemId": str(box.pk), "quantity": "4"}]},
                  format="json")
    assert r.status_code == 201, r.content
    ret = r.json()
    assert ravi.post(f"{I}/returns/{ret['id']}/receive", {}, format="json").status_code == 200
    assert stock.on_hand(box, warehouse=hyd, states=("returned",)) == 4
    before = avail(org, "PKG-BOX-M", "HYD-CWH")
    line = ret["lines"][0]["id"]
    r = ravi.post(f"{I}/returns/{ret['id']}/inspect", {"lines": [{"lineId": line, "decision": "restock", "condition": "good"}]}, format="json")
    assert r.status_code == 200, r.content
    assert avail(org, "PKG-BOX-M", "HYD-CWH") == before  # restocked stock is in the returns area until put away
    assert InventoryTask.objects.filter(reference_id=ret["id"], kind="putaway").exists()


def test_scope_and_access(os_seed):
    org = os_seed
    hyd = wh(org, "HYD-CWH")
    nisha = signed_in("nisha.verma@click.dev")
    assert nisha.get(f"{I}/warehouses/{hyd.pk}").status_code == 403
    rows = nisha.get(f"{I}/stock").json()["results"]
    assert rows and all(r["warehouse"] == "DEL-DS1" for r in rows)
    assert nisha.get(f"{I}/valuation").status_code == 403
    assert nisha.get(f"{I}/partner-stock").status_code == 403
    assert signed_in("divya.patel@click.dev").get(f"{I}/home").status_code == 403
    s = nisha.get("/api/v1/os/search", {"q": "HYD-CWH"}).json()
    assert "HYD-CWH" not in str(s["groups"])  # the response echoes the query itself; no result may reveal the warehouse


def test_ledger_integrity(os_seed):
    org = os_seed
    hyd = wh(org, "HYD-CWH")
    box, scan = item(org, "PKG-BOX-M"), item(org, "EQP-SCAN-ZB")
    click = stock.click_owner(org)
    a, b = loc(hyd, "A-01-01"), loc(hyd, "A-01-02")
    m1 = stock.move(org, kind="move", item=box, quantity=5, owner=click, from_location=a, to_location=b, idempotency_key="scan-1")
    m2 = stock.move(org, kind="move", item=box, quantity=5, owner=click, from_location=a, to_location=b, idempotency_key="scan-1")
    assert m1.pk == m2.pk and StockBalance.objects.get(item=box, location=b, owner=click).quantity == 5
    with pytest.raises(ValidationError):
        m1.note = "edited"
        m1.save()
    from apps.core.api.exceptions import DomainError

    with pytest.raises(DomainError) as e:
        stock.move(org, kind="receipt", item=scan, quantity=1, owner=click, to_location=a, serials=["ZB100-0001"])
    assert e.value.error_code == "duplicate_serial"
    with pytest.raises(DomainError) as e:
        stock.move(org, kind="move", item=box, quantity=10000, owner=click, from_location=a, to_location=b)
    assert e.value.error_code == "insufficient_stock"
    with pytest.raises(DomainError) as e:
        stock.move(org, kind="move", item=box, quantity="1.5", owner=click, from_location=a, to_location=b)
    assert e.value.error_code == "invalid_uom_quantity"

"""Module 7 — Supply Chain & Logistics: dispatch → shipment → tracking → delivery with proof, failed delivery and
reattempt, transfers through transit, inbound from purchase orders and ASNs, carriers and freight to Finance,
idempotency, scope and simulations."""

from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.inventory.models import FulfillmentOrder, InventoryItem, TransferOrder, Warehouse
from apps.supplychain.models import Carrier, LogisticsException, Shipment, SupplyNode, TrackingEvent

SC = "/api/v1/os/supply-chain"
I = "/api/v1/os/inventory"
pytestmark = pytest.mark.django_db


def approve(email, approval_id, ok=200):
    r = signed_in(email).post(f"/api/v1/os/approvals/{approval_id}/approve", {"comment": "ok"}, format="json")
    assert r.status_code == ok, r.content
    return r


def dispatched_shipment(org):
    """Internal issue picked, packed and dispatched in Inventory → the outbound shipment Supply Chain creates."""
    manoj = signed_in("manoj.yadav@click.dev")
    hyd = Warehouse.objects.get(organization=org, code="HYD-CWH")
    box = InventoryItem.objects.get(organization=org, sku="PKG-BOX-M")
    fo = manoj.post(f"{I}/fulfillment", {"warehouseId": str(hyd.pk), "purpose": "Branch supply run", "destination": "Gachibowli office, Hyderabad",
                                         "lines": [{"itemId": str(box.pk), "quantity": "10"}]}, format="json").json()
    assert manoj.post(f"{I}/fulfillment/{fo['id']}/pick").status_code == 200
    f = FulfillmentOrder.objects.get(pk=fo["id"])
    from apps.inventory.models import InventoryTask

    for t in InventoryTask.objects.filter(reference_id=str(f.pk), kind="pick"):
        assert signed_in("ravi.kumar@click.dev").post(f"{I}/tasks/{t.pk}/pick", {}, format="json").status_code == 200
    assert manoj.post(f"{I}/fulfillment/{f.pk}/pack", {}, format="json").status_code == 200
    assert manoj.post(f"{I}/fulfillment/{f.pk}/dispatch", {"carrier": "Click Fleet"}, format="json").status_code == 200
    return Shipment.objects.get(reference_type="inventory.fulfillment", reference_id=str(f.pk))


def test_dispatch_creates_shipment_and_delivery_needs_proof(os_seed):
    org = os_seed
    sh = dispatched_shipment(org)
    assert sh.direction == "outbound" and sh.status == "picked_up" and sh.goods_owner_kind == "click" and sh.lines.count() == 1
    kiran = signed_in("kiran.rao@click.dev")
    r = kiran.post(f"{SC}/shipments/{sh.pk}/status", {"status": "returned", "idempotencyKey": "k1"}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_transition"  # only legal status changes
    r = kiran.post(f"{SC}/shipments/{sh.pk}/status", {"status": "out_for_delivery", "idempotencyKey": "ofd-1"}, format="json")
    assert r.status_code == 200, r.content
    assert kiran.post(f"{SC}/shipments/{sh.pk}/status", {"status": "out_for_delivery", "idempotencyKey": "ofd-1"}, format="json").status_code == 200  # retry
    assert TrackingEvent.objects.filter(shipment=sh, event_id="ofd-1").count() == 1
    r = kiran.post(f"{SC}/shipments/{sh.pk}/status", {"status": "delivered", "idempotencyKey": "d1"}, format="json")
    assert r.json()["error"]["code"] == "attempt_required"  # outbound delivery only through an attempt with proof
    code = kiran.post(f"{SC}/shipments/{sh.pk}/otp").json()["code"]
    assert code and len(code) == 6  # not an order shipment: the dispatcher hands it to the recipient
    bad = {"outcome": "delivered", "proofMethod": "otp", "otp": "000000" if code != "000000" else "111111", "recipientName": "Front desk"}
    assert kiran.post(f"{SC}/shipments/{sh.pk}/attempt", bad, format="json").json()["error"]["code"] == "otp_mismatch"
    ok = {**bad, "otp": code, "idempotencyKey": "att-1"}
    r = kiran.post(f"{SC}/shipments/{sh.pk}/attempt", ok, format="json")
    assert r.status_code == 200 and r.json()["status"] == "delivered", r.content
    assert kiran.post(f"{SC}/shipments/{sh.pk}/attempt", ok, format="json").status_code == 200  # double tap: no second attempt
    sh.refresh_from_db()
    assert sh.delivery_attempts.count() == 1 and sh.delivered_at
    assert kiran.post(f"{SC}/shipments/{sh.pk}/status", {"status": "in_transit"}, format="json").status_code == 409  # delivered is final


def test_failed_delivery_reason_reattempt_and_limit(os_seed):
    org = os_seed
    sh = dispatched_shipment(org)
    kiran = signed_in("kiran.rao@click.dev")
    kiran.post(f"{SC}/shipments/{sh.pk}/status", {"status": "out_for_delivery"}, format="json")
    assert kiran.post(f"{SC}/shipments/{sh.pk}/attempt", {"outcome": "failed"}, format="json").json()["error"]["code"] == "validation_error"
    for n in (1, 2):
        r = kiran.post(f"{SC}/shipments/{sh.pk}/attempt", {"outcome": "failed", "failureReason": "customer_unavailable", "nextAction": "reattempt"}, format="json")
        assert r.status_code == 200 and r.json()["status"] == "failed", r.content
        assert kiran.post(f"{SC}/shipments/{sh.pk}/reattempt", {"instructions": "Call before arriving"}, format="json").status_code == 200
    assert LogisticsException.objects.filter(kind="repeated_failed_delivery", shipment=sh).exists()
    r = kiran.post(f"{SC}/shipments/{sh.pk}/attempt", {"outcome": "failed", "failureReason": "wrong_address", "nextAction": "reattempt"}, format="json")
    assert r.json()["error"]["code"] == "attempt_limit"
    r = kiran.post(f"{SC}/shipments/{sh.pk}/attempt", {"outcome": "failed", "failureReason": "wrong_address", "nextAction": "return"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "in_transit"  # returning to origin — the same shipment, no duplicate order


def test_transfer_shipment_follows_inventory(os_seed):
    org = os_seed
    manoj = signed_in("manoj.yadav@click.dev")
    hyd, dl = Warehouse.objects.get(organization=org, code="HYD-CWH"), Warehouse.objects.get(organization=org, code="DEL-DS1")
    box = InventoryItem.objects.get(organization=org, sku="PKG-BOX-M")
    t = manoj.post(f"{I}/transfers", {"fromWarehouseId": str(hyd.pk), "toWarehouseId": str(dl.pk), "reason": "Stock Delhi", "lines": [{"itemId": str(box.pk), "quantity": "20"}]},
                   format="json").json()
    manoj.post(f"{I}/transfers/{t['id']}/ship", {"carrier": "Own van"}, format="json")
    sh = Shipment.objects.get(reference_type="inventory.transfer", reference_id=t["id"])
    assert sh.direction == "transfer" and sh.status == "in_transit" and sh.destination.warehouse_id == dl.pk
    signed_in("nisha.verma@click.dev").post(f"{I}/transfers/{t['id']}/receive", {}, format="json")
    from apps.supplychain import shipments

    shipments.sync(org)
    sh.refresh_from_db()
    assert sh.status == "delivered"
    assert TransferOrder.objects.get(pk=t["id"]).status == "received"


def test_inbound_po_asn_eta_slip_and_supplier_delay(os_seed):
    from apps.finance import ledger
    from apps.procurement.models import ProcurementCategory, PurchaseOrder, PurchaseOrderLine, Supplier
    from apps.supplychain import planning, shipments
    from apps.users.models import User

    org = os_seed
    sup = Supplier.objects.filter(organization=org, status="active").first()
    hyd = Warehouse.objects.get(organization=org, code="HYD-CWH")
    po = PurchaseOrder.objects.create(organization=org, number="PO-T0101", supplier=sup, entity=ledger.default_entity(org), org_unit=hyd.org_unit,
                                      category=ProcurementCategory.objects.get(organization=org, code="OPS-INV"), status="sent", created_by=User.objects.get(email="kabir.malhotra@click.dev"),
                                      expected_delivery=timezone.localdate() - timedelta(days=3), subtotal=D("5000"), total=D("5900"))
    PurchaseOrderLine.objects.create(order=po, line_no=1, description="Boxes", sku="PKG-BOX-M", quantity=100, unit_price=D("50"), line_total=D("5000"), is_inventory=True)
    shipments.sync(org)
    sh = Shipment.objects.get(reference_type="procurement.order", reference_id=str(po.pk))
    assert sh.direction == "inbound" and sh.goods_owner_kind == "supplier" and sh.destination.warehouse_id == hyd.pk
    planning.detect(org)
    assert LogisticsException.objects.filter(kind="supplier_late", shipment=sh).exists()
    deepa = signed_in("deepa.menon@click.dev")
    r = deepa.post(f"{SC}/asn", {"purchaseOrderId": str(po.pk), "expectedAt": (timezone.now() + timedelta(days=2)).isoformat(), "supplierReference": "DN-55"}, format="json")
    assert r.status_code == 201, r.content
    sh.refresh_from_db()
    assert sh.status == "ready" and sh.eta and not sh.eta_is_estimate
    assert LogisticsException.objects.filter(kind="eta_slip", shipment=sh).exists()  # later than the PO's promised date
    r = deepa.post(f"{SC}/shipments/{sh.pk}/eta", {"eta": (timezone.now() + timedelta(days=3)).isoformat(), "isEstimate": True}, format="json")
    assert r.json()["error"]["code"] == "validation_error"  # a reason is required
    assert deepa.post(f"{SC}/asn", {"purchaseOrderId": str(po.pk), "expectedAt": timezone.now().isoformat()}, format="json").status_code == 409  # one ASN per PO


def test_carrier_controls_and_freight_to_finance(os_seed):
    from apps.finance.models import Invoice
    from apps.procurement.models import Supplier

    org = os_seed
    deepa = signed_in("deepa.menon@click.dev")
    r = deepa.post(f"{SC}/carriers", {"name": "SwiftLine Couriers", "kind": "company", "modes": ["van"]}, format="json")
    assert r.json()["error"]["code"] == "supplier_required"  # Click buys the service: bills go through Procurement
    sup = Supplier.objects.filter(organization=org, status="active").first()
    r = deepa.post(f"{SC}/carriers", {"name": "SwiftLine Couriers", "kind": "company", "modes": ["van"], "supplierId": str(sup.pk)}, format="json")
    assert r.status_code == 201 and r.json()["status"] == "pending", r.content
    c = Carrier.objects.get(pk=r.json()["id"])
    src = SupplyNode.objects.get(organization=org, code="HYD-CWH")
    body = {"sourceId": str(src.pk), "destinationText": "Madhapur, Hyderabad", "direction": "outbound", "goodsOwnerKind": "click", "operatorKind": "carrier",
            "carrierId": str(c.pk), "lines": [{"description": "Stationery", "quantity": "2"}]}
    assert deepa.post(f"{SC}/shipments", body, format="json").json()["error"]["code"] == "carrier_inactive"
    approve("deepa.menon@click.dev", c.approval_id, ok=403)  # the requester can't activate their own carrier
    approve("rahul.verma@click.dev", c.approval_id)
    assert deepa.post(f"{SC}/carriers/{c.pk}/rate-card", {"name": "City", "base": "50", "perPackage": "10", "minimum": "60"}, format="json").status_code == 200
    r = deepa.post(f"{SC}/shipments", {**body, "packageCount": 3}, format="json")
    assert r.status_code == 201, r.content
    sh = Shipment.objects.get(pk=r.json()["id"])
    assert sh.cost_estimate == D("80.00")  # 50 + 3 × 10
    assert deepa.post(f"{SC}/shipments", {**body, "goodsOwnerKind": ""}, format="json").json()["error"]["code"] == "owner_required"
    r = deepa.post(f"{SC}/carriers/{c.pk}/freight-invoice", {"invoiceNumber": "SL-778", "amount": "95", "shipmentIds": [str(sh.pk)]}, format="json")
    assert r.status_code == 201 and D(r.json()["variance"]) == D("15.00"), r.content
    approve("rahul.verma@click.dev", r.json()["approvalId"])
    bill = Invoice.objects.get(kind="vendor_bill", supplier_invoice_number="SL-778")
    assert bill.status == "draft" and bill.total == D("95.00") and bill.source_type == "supply_chain.freight"


def test_scope_masking_ingest_and_simulations(os_seed):
    org = os_seed
    deepa = signed_in("deepa.menon@click.dev")
    dl = SupplyNode.objects.get(organization=org, code="DEL-DS1")
    r = deepa.post(f"{SC}/shipments", {"sourceId": str(dl.pk), "destinationText": "Flat 12, Lajpat Nagar, New Delhi", "direction": "outbound", "goodsOwnerKind": "click",
                                       "operatorKind": "click", "lines": [{"description": "Rice", "quantity": "1"}]}, format="json")
    sh = Shipment.objects.get(pk=r.json()["id"])
    kiran = signed_in("kiran.rao@click.dev")  # Hyderabad dispatcher
    assert kiran.get(f"{SC}/shipments/{sh.pk}").status_code == 403
    assert all(x["number"] != sh.number for x in kiran.get(f"{SC}/shipments").json()["results"])
    assert kiran.post(f"{SC}/shipments/{sh.pk}/status", {"status": "picked_up"}, format="json").status_code == 403
    # integration ingest: event_id required and idempotent
    assert deepa.post(f"{SC}/events", {"shipment": sh.number, "status": "picked_up"}, format="json").status_code == 400
    for _ in range(2):
        r = deepa.post(f"{SC}/events", {"shipment": sh.number, "status": "picked_up", "eventId": "carrier-001"}, format="json")
        assert r.status_code == 200, r.content
    assert sh.events.filter(event_id="ext-carrier-001").count() == 1
    r = deepa.post(f"{SC}/scenarios", {"kind": "demand_change", "inputs": {"percent": 30}}, format="json")
    assert r.status_code == 201 and "Simulation" in r.json()["result"]["label"]
    plan = deepa.get(f"{SC}/plan").json()
    assert plan["isEstimate"] and plan["lines"]
    k = deepa.get(f"{SC}/analytics").json()
    assert "OTIF" in k["definitions"]
    assert signed_in("divya.patel@click.dev").get(f"{SC}/home").status_code == 403

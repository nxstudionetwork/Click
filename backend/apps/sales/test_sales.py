"""Module 9 — Sales & Commerce: lead → opportunity → quote (pricing rule, central tax, discount approval by someone else)
→ sales order (credit check, Inventory fulfillment of Click-owned stock, Finance invoice only when Click is the seller),
promotions with funding, after-sales handed to Finance, marketplace economics (GTV ≠ partner earnings ≠ Click revenue),
and permission / scope boundaries."""

from decimal import Decimal as D

import pytest

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.finance import platform
from apps.finance.test_finance import make_partner, platform_payment
from apps.sales.models import Account, Lead, Opportunity, Quote, SalesOrder

S = "/api/v1/os/sales"
pytestmark = pytest.mark.django_db


def approve(email, approval_id, ok=200):
    r = signed_in(email).post(f"/api/v1/os/approvals/{approval_id}/approve", {"comment": "ok"}, format="json")
    assert r.status_code == ok, r.content
    return r


def ok(r, code=200):
    assert r.status_code == code, r.content
    return r.json()


def test_lead_scoring_duplicate_and_conversion_reuses_organization_master(os_seed):
    from apps.relationships.models import ExternalOrganization

    varun = signed_in("varun.nair@click.dev")
    body = {"name": "Kavya Rao", "company": "Sunrise Hospitality Pvt Ltd", "email": "kavya@sunrise.example", "source": "existing_customer",
            "expectedValue": "600000", "consentToContact": True}
    lead = ok(varun.post(f"{S}/leads", body, format="json"), 201)
    assert lead["score"] >= 60 and any("warm source" in r for r in lead["scoreReasons"])  # explainable
    dup = varun.post(f"{S}/leads", {**body, "name": "K. Rao"}, format="json")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "possible_duplicate"
    before = ExternalOrganization.objects.count()
    opp = ok(varun.post(f"{S}/leads/{lead['id']}/convert", {}, format="json"), 201)
    assert ExternalOrganization.objects.count() == before  # matched the existing organization, no duplicate customer master
    o = Opportunity.objects.get(pk=opp["id"])
    assert o.account.external.legal_name == "Sunrise Hospitality Pvt Ltd" and o.amount == D("600000")
    assert Lead.objects.get(pk=lead["id"]).status == "converted"
    # losing needs a reason; stage history is kept
    assert varun.post(f"{S}/opportunities/{o.pk}/stage", {"stage": "lost"}, format="json").status_code == 400
    ok(varun.post(f"{S}/opportunities/{o.pk}/stage", {"stage": "negotiation"}, format="json"))
    assert [h["to"] for h in ok(varun.get(f"{S}/opportunities/{o.pk}"))["history"]] == ["new", "negotiation"]


def test_scopes_own_vs_unit_and_unauthorized(os_seed):
    varun, maya = signed_in("varun.nair@click.dev"), signed_in("maya.krishnan@click.dev")
    mine = ok(varun.post(f"{S}/leads", {"name": "Only Mine", "email": "mine@example.com"}, format="json"), 201)
    other = ok(maya.post(f"{S}/leads", {"name": "Maya's lead", "email": "maya-lead@example.com"}, format="json"), 201)
    ids = {x["id"] for x in ok(varun.get(f"{S}/leads"))["results"]}
    assert mine["id"] in ids and other["id"] not in ids  # executive: own only
    assert varun.get(f"{S}/leads/{other['id']}").status_code == 404
    assert other["id"] in {x["id"] for x in ok(maya.get(f"{S}/leads"))["results"]} and mine["id"] in {x["id"] for x in ok(maya.get(f"{S}/leads"))["results"]}
    assert varun.get(f"{S}/leads?export=csv").status_code == 403  # no export permission
    assert varun.get(f"{S}/marketplace").status_code == 403
    divya = signed_in("divya.patel@click.dev")  # no sales role
    assert divya.get(f"{S}/leads").status_code == 403 and divya.get(f"{S}/home").status_code == 403
    assert not any(s["key"] == "sales" for s in ok(divya.get(f"{S}/nav"))["sections"])
    s = ok(varun.get("/api/v1/os/search?q=Maya's"))
    assert not any(r.get("title", "").startswith("Maya") for g in s.get("groups", []) for r in g.get("results", []))


def _quote(client, account, **kw):
    from apps.finance.models import TaxRule

    tax = TaxRule.objects.filter(organization=account.organization, is_active=True).first()
    body = {"accountId": str(account.pk), "commercialModel": "click_owned_inventory", "lines": [
        {"sku": "PKG-BOX-M", "description": "Shipping boxes", "quantity": "100", "listPrice": "50", "discountPct": kw.get("disc", "0"),
         "taxRuleId": str(tax.pk) if tax else None}]}
    return client.post(f"{S}/quotes", body, format="json")


def test_price_rule_needs_approval_then_quote_discount_approval_by_someone_else(os_seed):
    acc = Account.objects.get(external__legal_name="Sunrise Hospitality Pvt Ltd")
    isha, aditya, varun, maya = (signed_in(e) for e in ("isha.kapoor@click.dev", "aditya.sen@click.dev", "varun.nair@click.dev", "maya.krishnan@click.dev"))
    rule = ok(isha.post(f"{S}/pricing", {"kind": "volume", "name": "Boxes 100+", "sku": "PKG-BOX-M", "minQuantity": "100", "method": "pct_off", "value": "8",
                                        "priority": 10}, format="json"), 201)
    assert rule["status"] == "pending_approval"
    q0 = ok(_quote(varun, acc), 201)
    assert D(q0["subtotal"]) == D("5000.00")  # rule not live until approved
    approve("isha.kapoor@click.dev", rule["approvalId"], ok=403)  # author can't approve
    approve("aditya.sen@click.dev", rule["approvalId"])
    q1 = ok(_quote(varun, acc), 201)
    assert D(q1["subtotal"]) == D("4600.00") and D(q1["discountPct"]) == D("8.000")
    sub = ok(varun.post(f"{S}/quotes/{q1['id']}/submit", format="json"))
    assert sub["status"] == "approved"  # within the 10% auto-approval threshold
    q2 = ok(_quote(varun, acc, disc="15"), 201)  # 8% rule + 15% line discount
    sub = ok(varun.post(f"{S}/quotes/{q2['id']}/submit", format="json"))
    assert sub["status"] == "pending_approval" and sub["approvalId"]
    approve("varun.nair@click.dev", sub["approvalId"], ok=403)  # can't approve own discount
    approve("maya.krishnan@click.dev", sub["approvalId"])
    assert Quote.objects.get(pk=q2["id"]).status == "approved"
    assert maya.post(f"{S}/quotes/{q2['id']}/accept", format="json").status_code == 409  # not sent yet
    ok(varun.post(f"{S}/quotes/{q2['id']}/send", format="json"))
    ok(varun.post(f"{S}/quotes/{q2['id']}/accept", {"note": "PO to follow"}, format="json"))
    rev = ok(varun.post(f"{S}/quotes/{q1['id']}/revise", format="json"), 201)
    assert rev["number"] == q1["number"] and rev["version"] == 2


def test_order_credit_check_inventory_fulfillment_and_finance_invoice(os_seed):
    from apps.finance.models import Invoice
    from apps.inventory.models import FulfillmentOrder, Warehouse

    acc = Account.objects.get(external__legal_name="Sunrise Hospitality Pvt Ltd")
    varun, isha, aditya = signed_in("varun.nair@click.dev"), signed_in("isha.kapoor@click.dev"), signed_in("aditya.sen@click.dev")
    q = ok(_quote(varun, acc), 201)
    for a in ("submit", "send", "accept"):
        ok(varun.post(f"{S}/quotes/{q['id']}/{a}", format="json"))
    wh = Warehouse.objects.get(organization=os_seed, code="HYD-CWH")
    o = ok(varun.post(f"{S}/quotes/{q['id']}/convert", {"warehouseId": str(wh.pk)}, format="json"), 201)
    assert o["seller"] == "click" and o["inventoryOwner"] == "click"
    so = SalesOrder.objects.get(pk=o["id"])
    so.warehouse = wh
    so.save()
    acc.credit_limit = D("1000")
    acc.save()
    r = isha.post(f"{S}/orders/{so.pk}/confirm", format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "credit_check_failed"
    assert SalesOrder.objects.get(pk=so.pk).status == "on_hold"
    # credit terms are changed by Finance or a commercial approver, not the salesperson
    assert varun.patch(f"{S}/accounts/{acc.pk}", {"creditLimit": "900000"}, format="json").status_code == 403
    ok(aditya.patch(f"{S}/accounts/{acc.pk}", {"creditLimit": "900000"}, format="json"))
    c = ok(isha.post(f"{S}/orders/{so.pk}/confirm", format="json"))
    assert c["status"] == "processing" and c["fulfillment"]
    fo = FulfillmentOrder.objects.get(number=c["fulfillment"])
    assert fo.status == "reserved" and fo.reference_type == "sales.order"  # demand reached Inventory; stock not moved by Sales
    inv = ok(isha.post(f"{S}/orders/{so.pk}/invoice", format="json"))
    i = Invoice.objects.get(source_type="sales.order", source_id=str(so.pk))
    assert inv["invoiceStatus"] == "draft" and i.kind == "customer_invoice" and i.total == so.total
    # cancelling after an invoice draft releases the reservation
    ok(isha.post(f"{S}/orders/{so.pk}/cancel", {"reason": "Customer postponed"}, format="json"))
    assert FulfillmentOrder.objects.get(pk=fo.pk).status == "cancelled"


def test_partner_seller_is_not_invoiced_by_click_and_commercial_model_guard(os_seed):
    acc = Account.objects.get(external__legal_name="Sunrise Hospitality Pvt Ltd")
    varun = signed_in("varun.nair@click.dev")
    p = make_partner("Fresh Farms")
    bad = varun.post(f"{S}/quotes", {"accountId": str(acc.pk), "commercialModel": "marketplace", "sellerKind": "click",
                                     "lines": [{"description": "Veg box", "quantity": "1", "listPrice": "100"}]}, format="json")
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "commercial_model_mismatch"  # Click isn't automatically the seller
    need = varun.post(f"{S}/quotes", {"accountId": str(acc.pk), "commercialModel": "marketplace", "lines": [{"description": "Veg box", "quantity": "1",
                                                                                                         "listPrice": "100"}]}, format="json")
    assert need.status_code == 400  # must name the partner seller
    q = ok(varun.post(f"{S}/quotes", {"accountId": str(acc.pk), "commercialModel": "marketplace", "sellerPartnerId": str(p.pk),
                                      "lines": [{"description": "Veg box", "quantity": "10", "listPrice": "100"}]}, format="json"), 201)
    assert q["seller"] == "partner" and q["discountFunding"] == "partner"
    for a in ("submit", "send", "accept"):
        ok(varun.post(f"{S}/quotes/{q['id']}/{a}", format="json"))
    o = ok(varun.post(f"{S}/quotes/{q['id']}/convert", format="json"), 201)
    assert o["inventoryOwner"] == "partner"
    isha = signed_in("isha.kapoor@click.dev")
    c = ok(isha.post(f"{S}/orders/{o['id']}/confirm", format="json"))
    assert c["status"] == "confirmed" and c["fulfillment"] is None  # partner fulfils; no Click stock touched
    r = isha.post(f"{S}/orders/{o['id']}/invoice", format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_seller_of_record"


def test_promotion_funding_and_approval(os_seed):
    isha = signed_in("isha.kapoor@click.dev")
    base = {"name": "Monsoon 10%", "kind": "seasonal", "method": "pct", "value": "10", "budget": "50000", "startsAt": "2026-06-01T00:00:00Z",
            "endsAt": "2026-06-30T00:00:00Z"}
    assert isha.post(f"{S}/promotions", base, format="json").status_code == 400  # funding must be stated
    assert isha.post(f"{S}/promotions", {**base, "funding": "shared"}, format="json").status_code == 400  # shared needs Click's share
    p = ok(isha.post(f"{S}/promotions", {**base, "funding": "shared", "clickSharePct": "40", "code": "MONSOON10"}, format="json"), 201)
    assert p["status"] == "pending_approval" and D(p["clickSharePct"]) == D("40")
    from apps.workflows.models import ApprovalRequest

    assert ApprovalRequest.objects.get(pk=p["approvalId"]).amount == D("20000.00")  # Click's share of the budget, not the whole budget
    approve("isha.kapoor@click.dev", p["approvalId"], ok=403)
    approve("aditya.sen@click.dev", p["approvalId"])
    from apps.sales.core import discount_split

    assert discount_split(D("100"), "shared", D("40")) == {"click": D("40.00"), "other": D("60.00"), "other_party": "partner"}
    assert discount_split(D("100"), "partner", D("0"))["click"] == D("0.00")  # not every discount is a Click expense


def test_marketplace_economics_and_refund_request_handed_to_finance(os_seed):
    p = make_partner()
    pay = platform_payment(p)
    platform.sync(os_seed)
    isha, aditya = signed_in("isha.kapoor@click.dev"), signed_in("aditya.sen@click.dev")
    m = ok(aditya.get(f"{S}/marketplace?days=7"))
    t = m["totals"]
    assert D(t["gross"]) == D("1090") and D(t["clickRevenue"]) == D("190") and D(t["partnerShare"]) == D("873")
    lines = {x["key"]: x for x in m["lines"]}
    assert lines["gtv"]["isRevenue"] is False and lines["click_revenue"]["isRevenue"] is True
    assert D(m["takeRatePct"]) == D("17.43")
    sim = ok(aditya.post(f"{S}/marketplace", {"partnerId": str(p.pk), "amount": "1000"}, format="json"))
    assert D(sim["commission"]) == D("150.00") and D(sim["partnerEarnings"]) + D(sim["clickRevenue"]) + D(sim["feeTax"]) == D("1000.00")
    # refund request: responsibility from the agreement in force; approved here, executed by Finance
    r = ok(isha.post(f"{S}/after-sales", {"kind": "partial_refund", "orderNumber": pay.order.number, "amount": "200", "reason": "Item missing"},
                     format="json"), 201)
    assert r["responsibility"] == "partner" and r["status"] == "pending_approval"
    assert isha.post(f"{S}/after-sales", {"kind": "refund", "orderNumber": pay.order.number, "amount": "1000", "reason": "x"},
                     format="json").status_code == 409  # can't exceed the order total across requests
    approve("isha.kapoor@click.dev", r["approvalId"], ok=403)
    approve("aditya.sen@click.dev", r["approvalId"])
    assert isha.post(f"{S}/after-sales/{r['id']}/complete", {"reference": "CN-1"}, format="json").status_code == 403  # Finance completes
    done = ok(signed_in("priya.menon@click.dev").post(f"{S}/after-sales/{r['id']}/complete", {"reference": "WALLET-REF-1"}, format="json"))
    assert done["status"] == "completed" and done["financeReference"] == "WALLET-REF-1"


def test_subscription_lifecycle_and_forecast_is_labelled(os_seed):
    from apps.sales.models import SubscriptionPlan

    isha = signed_in("isha.kapoor@click.dev")
    acc = Account.objects.get(external__legal_name="Sunrise Hospitality Pvt Ltd")
    plan = SubscriptionPlan.objects.get(organization=os_seed, code="CLICK-PLUS")
    s = ok(isha.post(f"{S}/subscriptions", {"planId": str(plan.pk), "accountId": str(acc.pk)}, format="json"), 201)
    assert s["status"] == "trial"
    assert isha.post(f"{S}/subscriptions/{s['id']}/pause", format="json").status_code == 409  # trial can't pause
    assert isha.post(f"{S}/subscriptions/{s['id']}/cancel", format="json").status_code == 400  # reason required
    c = ok(isha.post(f"{S}/subscriptions/{s['id']}/cancel", {"note": "Moved to annual"}, format="json"))
    assert c["status"] == "cancelled" and [h["event"] for h in c["history"]] == ["created", "cancel"]
    f = ok(signed_in("aditya.sen@click.dev").get(f"{S}/forecast"))
    assert "not actual" in f["label"] and f["months"]
    home = ok(signed_in("varun.nair@click.dev").get(f"{S}/home"))
    assert any(c["key"] == "weighted" and "forecast" in c["sub"] for c in home["cards"])

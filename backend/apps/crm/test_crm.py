"""Module 10 — Customer / CRM: Customer 360 assembled from the owning modules (no copies), contact masking with audited
reveal, explainable health / lifecycle, static and dynamic segments, consent history (latest wins), privacy requests with
separation of duties, duplicates merged only by approval and only as a link, feedback routed to Customer Support,
retention cases, controlled export and permission boundaries."""

import uuid
from decimal import Decimal as D

import pytest

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.crm.models import ConsentRecord, CustomerHealth, CustomerLink, DuplicateCandidate, Segment
from apps.orders.models import Order
from conftest import make_customer, make_store

C = "/api/v1/os/crm"
pytestmark = pytest.mark.django_db


def ok(r, code=200):
    assert r.status_code == code, r.content
    return r.json()


def approve(email, approval_id, ok_=200):
    r = signed_in(email).post(f"/api/v1/os/approvals/{approval_id}/approve", {"comment": "ok"}, format="json")
    assert r.status_code == ok_, r.content


def customer_with_orders(email, n=3, total="2500", phone="", name="Asha Kulkarni"):
    u = make_customer(email)
    u.full_name, u.phone = name, phone
    u.save()
    store = make_store(f"Store {uuid.uuid4().hex[:6]}")
    for _ in range(n):
        Order.objects.create(customer=u.customer_profile, store=store, status="delivered", delivery_address={}, subtotal=D(total), delivery_fee=D("0"),
                             tax=D("0"), discount=D("0"), total=D(total), idempotency_key=uuid.uuid4())
    return u.customer_profile


def test_customer_360_masking_reveal_and_explainable_health(os_seed):
    from apps.audit.models import AuditEvent

    c = customer_with_orders("asha@example.com", phone="+919876543210")
    gaurav, zoya = signed_in("gaurav.mehta@click.dev"), signed_in("zoya.ahmed@click.dev")
    d = ok(gaurav.get(f"{C}/customers/{c.customer_code}"))
    assert d["masked"] and d["phone"].endswith("3210") and "98765" not in d["phone"] and d["email"].startswith("a•")
    assert d["commerce"]["orders"] == 3 and D(d["commerce"]["lifetimeValue"]) == D("7500")
    assert d["support"]["open"] is None  # no support access → counts hidden, not faked
    assert gaurav.post(f"{C}/customers/{c.customer_code}/reveal", format="json").status_code == 403
    rv = ok(zoya.post(f"{C}/customers/{c.customer_code}/reveal", {"reason": "Privacy request"}, format="json"))
    assert rv["phone"] == "+919876543210"
    assert AuditEvent.objects.filter(action="crm.contact.revealed").exists()
    h = ok(gaurav.post(f"{C}/customers/{c.customer_code}/recompute", format="json"))
    assert h["lifecycle"] == "new" and h["score"] is not None and all({"factor", "points", "reason", "source"} <= set(f) for f in h["factors"])
    nobody = customer_with_orders("nobody@example.com", n=0)
    h2 = ok(gaurav.post(f"{C}/customers/{nobody.customer_code}/recompute", format="json"))
    assert h2["score"] is None and h2["lifecycle"] == "prospect"  # no data → blank, not a made-up score


def test_segments_static_dynamic_and_consent_latest_wins(os_seed):
    big = customer_with_orders("big@example.com", n=4, total="3000")
    small = customer_with_orders("small@example.com", n=1, total="100")
    gaurav = signed_in("gaurav.mehta@click.dev")
    seg = ok(gaurav.post(f"{C}/segments", {"name": "Spenders", "kind": "dynamic", "rules": [{"field": "lifetime_value", "op": "gte", "value": 10000}]},
                         format="json"), 201)
    codes = {r["code"] for r in ok(gaurav.get(f"{C}/segments/{seg['id']}"))["results"]}
    assert big.customer_code in codes and small.customer_code not in codes
    assert gaurav.post(f"{C}/segments", {"name": "Bad", "kind": "dynamic", "rules": [{"field": "salary", "op": "gte", "value": 1}]}, format="json").status_code == 400
    st = ok(gaurav.post(f"{C}/segments", {"name": "VIP list", "kind": "static"}, format="json"), 201)
    ok(gaurav.post(f"{C}/segments/{st['id']}/members", {"customer": small.customer_code}, format="json"))
    assert Segment.objects.get(pk=st["id"]).size == 1
    # consent: grant then withdraw → the later record wins
    for g in (True, False):
        ok(gaurav.post(f"{C}/customers/{big.customer_code}/consent", {"purpose": "marketing_email", "granted": g, "evidence": "Call ref 42"}, format="json"), 201)
    assert ConsentRecord.objects.filter(customer=big).count() == 2  # history kept
    cs = ok(gaurav.post(f"{C}/segments", {"name": "Consented", "kind": "dynamic", "rules": [{"field": "marketing_consent", "op": "is", "value": True}]},
                        format="json"), 201)
    assert cs["size"] == 0
    assert gaurav.post(f"{C}/customers/{big.customer_code}/consent", {"purpose": "marketing_sms", "granted": True}, format="json").status_code == 400  # evidence required


def test_duplicate_merge_needs_approval_and_only_links(os_seed):
    a = customer_with_orders("dup1@example.com", n=1, phone="+919000000001", name="Ravi Teja")
    b = customer_with_orders("dup2@example.com", n=2, phone="+919000000001", name="Ravi Teja")
    gaurav, rhea = signed_in("gaurav.mehta@click.dev"), signed_in("rhea.das@click.dev")
    assert ok(gaurav.post(f"{C}/quality", format="json"))["found"] >= 1
    cand = DuplicateCandidate.objects.get(primary=a, secondary=b)
    r = ok(gaurav.post(f"{C}/quality/{cand.pk}/merge", {"note": "same phone"}, format="json"))
    approve("gaurav.mehta@click.dev", r["approvalId"], ok_=403)  # requester can't approve
    approve("rhea.das@click.dev", r["approvalId"])
    assert CustomerLink.objects.filter(primary=a, secondary=b, is_active=True).exists()
    assert Order.objects.filter(customer=b).count() == 2  # nothing rewritten
    d = ok(rhea.get(f"{C}/customers/{a.customer_code}"))
    assert d["commerce"]["orders"] == 3 and b.customer_code in d["linkedProfiles"]
    listed = {x["code"] for x in ok(rhea.get(f"{C}/customers?q=Ravi"))["results"]}
    assert a.customer_code in listed and b.customer_code not in listed


def test_privacy_requests_feedback_routing_retention_and_export(os_seed):
    from apps.support.models import SupportTicket

    c = customer_with_orders("priv@example.com", n=1)
    gaurav, zoya = signed_in("gaurav.mehta@click.dev"), signed_in("zoya.ahmed@click.dev")
    pr = ok(zoya.post(f"{C}/customers/{c.customer_code}/privacy", {"kind": "deletion", "details": "Delete my data"}, format="json"), 201)
    assert pr["number"].startswith("PRV-")
    ok(zoya.post(f"{C}/privacy/{pr['id']}/in_progress", format="json"))
    assert zoya.post(f"{C}/privacy/{pr['id']}/completed", {"resolution": "Done"}, format="json").status_code == 403  # receiver can't complete a deletion
    assert gaurav.post(f"{C}/privacy/{pr['id']}/completed", format="json").status_code == 400  # resolution required
    ok(gaurav.post(f"{C}/privacy/{pr['id']}/completed", {"resolution": "Identity anonymised by Identity team; orders kept for tax law"}, format="json"))
    fb = ok(gaurav.post(f"{C}/customers/{c.customer_code}/feedback", {"source": "nps", "score": 3, "comment": "Late delivery again", "routeToSupport": True},
                        format="json"), 201)
    assert fb["sentiment"] == "negative" and SupportTicket.objects.filter(reference=fb["ticket"], customer=c).exists()
    assert gaurav.post(f"{C}/customers/{c.customer_code}/feedback", {"source": "nps", "score": 11}, format="json").status_code == 400
    s = ok(gaurav.get(f"{C}/feedback"))["summary"]
    assert s["nps"] == -100 and s["npsResponses"] == 1
    rc = ok(gaurav.post(f"{C}/customers/{c.customer_code}/retention", {"kind": "save", "reason": "Late deliveries"}, format="json"), 201)
    assert gaurav.post(f"{C}/customers/{c.customer_code}/retention", {"kind": "save"}, format="json").status_code == 409
    assert gaurav.post(f"{C}/retention/{rc['id']}/retained", format="json").status_code == 400
    ok(gaurav.post(f"{C}/retention/{rc['id']}/retained", {"outcome": "Apologised; ordered again"}, format="json"))
    # export: permission, masked, audited
    assert gaurav.get(f"{C}/customers?export=csv").status_code == 403
    from apps.audit.models import AuditEvent

    analyst_ok = signed_in("rhea.das@click.dev").get(f"{C}/customers?export=csv")
    assert analyst_ok.status_code == 200 and AuditEvent.objects.filter(action="crm.customers.export").exists()


def test_permission_boundaries(os_seed):
    c = customer_with_orders("bound@example.com", n=1)
    divya = signed_in("divya.patel@click.dev")
    assert divya.get(f"{C}/customers").status_code == 403 and divya.get(f"{C}/customers/{c.customer_code}").status_code == 403
    assert not any(s["key"] == "customers" for s in ok(divya.get(f"{C}/nav"))["sections"])
    neel = signed_in("neel.bose@click.dev")  # customer success: accounts yes, privacy no
    assert neel.get(f"{C}/accounts").status_code == 200 and neel.get(f"{C}/privacy").status_code == 403
    assert "consent" not in ok(neel.get(f"{C}/customers/{c.customer_code}"))
    assert CustomerHealth.objects.count() >= 0


def test_tasks_notes_owners_status_and_onboarding(os_seed):
    from apps.crm.models import AccountOwner, CrmNote
    from apps.sales.models import Account
    from apps.users.models import User

    c = customer_with_orders("tasks@example.com", n=1)
    gaurav, zoya, rhea = signed_in("gaurav.mehta@click.dev"), signed_in("zoya.ahmed@click.dev"), signed_in("rhea.das@click.dev")
    t = ok(gaurav.post(f"{C}/customers/{c.customer_code}/tasks", {"kind": "follow_up", "title": "Call back", "dueAt": "2026-12-01T10:00:00Z"}, format="json"), 201)
    assert any(x["id"] == t["id"] for x in ok(gaurav.get(f"{C}/tasks?mine=1"))["results"])
    ok(gaurav.post(f"{C}/tasks/{t['id']}/done", {"outcome": "Spoke to customer"}, format="json"))
    assert gaurav.post(f"{C}/tasks/{t['id']}/done", format="json").status_code == 409
    # confidential notes: hidden from others without the sensitive permission, visible to the author
    ok(zoya.post(f"{C}/customers/{c.customer_code}/notes", {"body": "Sensitive context", "confidentiality": "confidential"}, format="json"), 201)
    ok(gaurav.post(f"{C}/customers/{c.customer_code}/notes", {"body": "Prefers evenings"}, format="json"), 201)
    seen = [n["body"] for n in ok(gaurav.get(f"{C}/customers/{c.customer_code}"))["notes"]]
    assert "Prefers evenings" in seen and "Sensitive context" not in seen
    assert "Sensitive context" in [n["body"] for n in ok(rhea.get(f"{C}/customers/{c.customer_code}"))["notes"]]
    assert CrmNote.objects.count() == 2
    # owners: history kept
    acc = Account.objects.get(external__legal_name="Sunrise Hospitality Pvt Ltd")
    u1, u2 = User.objects.get(email="gaurav.mehta@click.dev"), User.objects.get(email="neel.bose@click.dev")
    ok(rhea.post(f"{C}/accounts/{acc.pk}/owners", {"role": "primary", "userId": str(u1.pk)}, format="json"), 201)
    ok(rhea.post(f"{C}/accounts/{acc.pk}/owners", {"role": "primary", "userId": str(u2.pk), "reason": "Rebalanced"}, format="json"), 201)
    assert AccountOwner.objects.filter(account=acc, role="primary").count() == 2
    assert AccountOwner.objects.filter(account=acc, role="primary", ends_on__isnull=True).get().user == u2
    # relationship status needs a reason; 360 carries onboarding, types and the score definition
    assert gaurav.post(f"{C}/customers/{c.customer_code}/status", {"status": "restricted"}, format="json").status_code == 400
    ok(gaurav.post(f"{C}/customers/{c.customer_code}/status", {"status": "restricted", "reason": "Disputed charges under review"}, format="json"))
    d = ok(gaurav.get(f"{C}/customers/{c.customer_code}"))
    assert d["relationshipStatus"] == "restricted" and d["onboarding"]["steps"][-1]["done"] is True and "individual" in d["types"]
    assert d["scoreDefinition"]["version"] == "v2"
    a = ok(rhea.get(f"{C}/analytics"))
    assert {"payment_failures", "repeat_support"} <= {r["key"] for r in a["friction"]}

"""Legal: request → draft → every required sign-off (strict segregation for high risk) → signature authority → execution
locks the final version → amendment as a child record → termination through approval; obligations need evidence reviewed
by someone else, recur, and a breach opens a matter; confidential / privileged records are invisible by id; a legal hold
blocks cancelling and archiving; legal requests are triaged only by Legal."""

import pytest

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.legal.models import Contract, Matter, Obligation

L = "/api/v1/os/legal"
pytestmark = pytest.mark.django_db


def ok(r, code=200):
    assert r.status_code == code, r.content
    return r.json()


def uid(email):
    from apps.users.models import User

    return str(User.objects.get(email=email).pk)


def approve(email, approval_id, code=200):
    r = signed_in(email).post(f"/api/v1/os/approvals/{approval_id}/approve", {"comment": "ok"}, format="json")
    assert r.status_code == code, r.content


def err(r, code, status=None):
    assert r.status_code == (status or r.status_code) and r.json()["error"]["code"] == code, r.content


def test_contract_lifecycle_signoffs_signature_execution_amendment_termination(os_seed):
    from apps.legal.models import ContractType

    aman = signed_in("aman.verma@click.dev")
    supplier = ContractType.objects.get(organization=os_seed, code="SUPPLIER")
    c = ok(aman.post(f"{L}/r/contracts", {"title": "Cold-chain boxes supply", "contractTypeId": str(supplier.pk), "counterpartyName": "[TEST] Cold Boxes Pvt Ltd",
                                         "businessOwnerId": uid("ananya.rao@click.dev"), "legalOwnerId": uid("aman.verma@click.dev"), "value": "2000000",
                                         "liabilityCap": "12 months' fees", "startsOn": "2027-01-01", "endsOn": "2027-12-31", "governingLaw": "India"}, format="json"), 201)
    cid = c["id"]
    err(aman.post(f"{L}/contracts/{cid}/submit", format="json"), "incomplete", 409)  # no version, checklist open
    ok(aman.post(f"{L}/contracts/{cid}/version", {"kind": "draft", "body": "Supply of boxes. Liability capped at 12 months' fees."}, format="json"))
    for item in supplier.checklist:
        ok(aman.post(f"{L}/contracts/{cid}/checklist", {"item": item, "done": True}, format="json"))
    ok(aman.post(f"{L}/contracts/{cid}/confirm-risk", {"level": "high"}, format="json"))  # high → strict segregation of duties
    ok(aman.post(f"{L}/contracts/{cid}/submit", format="json"))
    obj = Contract.objects.get(pk=cid)
    assert obj.status == "pending_approval" and set(obj.approvals) == {"legal", "business", "finance"}  # 20 lakh ≥ 10 lakh → Finance
    # the drafter / requester of a high-risk contract can't give its legal sign-off
    approve("aman.verma@click.dev", obj.approvals["legal"], 403)
    # a contract can't be edited while in approval
    assert aman.patch(f"{L}/r/contracts/{cid}", {"title": "Changed"}, format="json").status_code in (403, 409)
    approve("rehana.mirza@click.dev", obj.approvals["legal"])
    approve("ananya.rao@click.dev", obj.approvals["business"])
    obj.refresh_from_db()
    assert obj.status == "pending_approval"  # all sign-offs are needed
    approve("priya.menon@click.dev", obj.approvals["finance"])
    obj.refresh_from_db()
    assert obj.status == "pending_signature"
    err(aman.post(f"{L}/contracts/{cid}/sign", {"party": "click"}, format="json"), "no_final", 409)
    ok(aman.post(f"{L}/contracts/{cid}/version", {"kind": "final", "body": "Supply of boxes. FINAL."}, format="json"))
    err(aman.post(f"{L}/contracts/{cid}/sign", {"party": "click"}, format="json"), "no_authority", 403)  # not a signatory
    rehana = signed_in("rehana.mirza@click.dev")
    ok(rehana.post(f"{L}/contracts/{cid}/sign", {"party": "click", "reference": "ESIGN-1"}, format="json"))
    err(aman.post(f"{L}/contracts/{cid}/execute", format="json"), "controls_failed", 409)  # counterparty hasn't signed
    err(aman.post(f"{L}/contracts/{cid}/sign", {"party": "counterparty"}, format="json"), "validation_error")  # needs name + evidence
    ok(aman.post(f"{L}/contracts/{cid}/sign", {"party": "counterparty", "name": "[TEST] Director", "reference": "ESIGN-2"}, format="json"))
    ok(aman.post(f"{L}/contracts/{cid}/execute", format="json"))
    obj.refresh_from_db()
    assert obj.status in ("active", "executed") and obj.executed_version and obj.executed_version.kind == "executed"
    detail = ok(aman.get(f"{L}/contracts/{cid}"))
    assert detail["integrity"]["intact"] is True
    # executed text is locked: no new versions, no register edits
    assert aman.post(f"{L}/contracts/{cid}/version", {"kind": "draft", "body": "sneaky change"}, format="json").status_code == 409
    # an amendment is a new linked contract; the original is untouched
    am = ok(aman.post(f"{L}/contracts/{cid}/amendment", {"title": "Amendment 1 — rates"}, format="json"), 201)
    a = Contract.objects.get(pk=am["id"])
    assert a.parent_id == obj.pk and a.relation == "amendment" and a.status == "draft"
    assert Contract.objects.get(pk=cid).title == "Cold-chain boxes supply"
    # termination goes through approval, with a reason and date
    err(aman.post(f"{L}/contracts/{cid}/terminate", {"type": "convenience"}, format="json"), "validation_error")
    ok(aman.post(f"{L}/contracts/{cid}/terminate", {"type": "convenience", "reason": "Supplier exiting market", "effectiveOn": "2027-06-30"}, format="json"))
    obj.refresh_from_db()
    assert obj.status in ("active", "executed") and obj.termination["status"] == "pending"
    approve("aman.verma@click.dev", obj.termination["approval"], 403)  # not your own request
    approve("ananya.rao@click.dev", obj.termination["approval"])
    obj.refresh_from_db()
    assert obj.status == "terminated"


def test_rejected_signoff_returns_contract_and_withdraws_the_rest(os_seed):
    from apps.legal.models import ContractType

    aman = signed_in("aman.verma@click.dev")
    nda = ContractType.objects.get(organization=os_seed, code="NDA")
    cid = ok(aman.post(f"{L}/r/contracts", {"title": "NDA — pilot", "contractTypeId": str(nda.pk), "counterpartyName": "[TEST] Pilot Co",
                                           "businessOwnerId": uid("ananya.rao@click.dev")}, format="json"), 201)["id"]
    ok(aman.post(f"{L}/contracts/{cid}/version", {"body": "Mutual NDA."}, format="json"))
    for item in nda.checklist:
        ok(aman.post(f"{L}/contracts/{cid}/checklist", {"item": item, "done": True}, format="json"))
    ok(aman.post(f"{L}/contracts/{cid}/submit", format="json"))
    obj = Contract.objects.get(pk=cid)
    assert set(obj.approvals) == {"legal", "business"}  # no value, no personal data
    r = signed_in("rehana.mirza@click.dev").post(f"/api/v1/os/approvals/{obj.approvals['legal']}/reject", {"comment": "Term too long"}, format="json")
    assert r.status_code == 200, r.content
    obj.refresh_from_db()
    from apps.workflows.models import ApprovalRequest

    assert obj.status == "review" and ApprovalRequest.objects.get(pk=obj.approvals["business"]).status != "pending"


def test_obligation_evidence_self_review_recurrence_and_breach(os_seed):
    aman = signed_in("aman.verma@click.dev")
    c = Contract.objects.get(organization=os_seed, title="Packaging supply")
    o = ok(aman.post(f"{L}/r/obligations", {"contractId": str(c.pk), "title": "Quarterly quality report", "kind": "reporting", "frequency": "quarterly",
                                           "ownerId": uid("tanvi.joshi@click.dev"), "reviewerId": uid("aman.verma@click.dev"), "dueOn": c.starts_on.replace(year=c.starts_on.year + 1).isoformat(),
                                           "evidenceRequired": True}, format="json"), 201)
    tanvi = signed_in("tanvi.joshi@click.dev")
    err(tanvi.post(f"{L}/r/obligations/{o['id']}/to/submitted", {}, format="json"), "evidence_required", 409)
    ok(tanvi.post(f"{L}/obligations/{o['id']}/evidence", {"kind": "report", "reference": "QA-2027-Q1"}, format="json"))
    ok(tanvi.post(f"{L}/r/obligations/{o['id']}/to/submitted", {}, format="json"))
    err(tanvi.post(f"{L}/r/obligations/{o['id']}/to/completed", {}, format="json"), "self_review", 403)  # owner can't sign off own evidence
    before = Obligation.objects.filter(contract=c, title="Quarterly quality report").count()
    ok(aman.post(f"{L}/r/obligations/{o['id']}/to/completed", {}, format="json"))
    assert Obligation.objects.filter(contract=c, title="Quarterly quality report").count() == before + 1  # next quarter created
    # an overdue obligation that is breached opens a legal matter
    over = Obligation.objects.filter(contract__organization=os_seed, status="overdue").first()
    matters = Matter.objects.count()
    ok(signed_in("rehana.mirza@click.dev").post(f"{L}/r/obligations/{over.pk}/to/breached", {"reason": "Not delivered"}, format="json"))
    assert Matter.objects.count() == matters + 1 and Matter.objects.filter(contract=over.contract, kind="contract").exists()


def test_privileged_and_confidential_visibility_and_id_guessing(os_seed):
    nda = Contract.objects.get(organization=os_seed, title="Mutual NDA — acquisition target")  # privileged, owned by the CEO
    aman, rehana = signed_in("aman.verma@click.dev"), signed_in("rehana.mirza@click.dev")
    assert aman.get(f"{L}/contracts/{nda.pk}").status_code == 404  # confidential access ≠ privileged
    assert aman.get(f"{L}/r/contracts/{nda.pk}").status_code == 404
    assert nda.number not in str(ok(aman.get(f"{L}/r/contracts", {"q": "acquisition"})))
    assert ok(rehana.get(f"{L}/contracts/{nda.pk}"))["contract"]["number"] == nda.number
    assert ok(signed_in("ananya.rao@click.dev").get(f"{L}/contracts/{nda.pk}"))["contract"]["number"] == nda.number  # involved
    # a lease marked confidential is hidden from someone with only own-scope access
    lease = Contract.objects.get(organization=os_seed, title="Hyderabad hub lease")
    tara = signed_in("tara.singh@click.dev")
    assert tara.get(f"{L}/contracts/{lease.pk}").status_code == 404
    assert tara.get(f"{L}/r/contracts").status_code == 403
    # value is hidden from people without edit rights (finance approver sees contracts, not values in cards)
    zoya = signed_in("zoya.ahmed@click.dev")
    row = ok(zoya.get(f"{L}/contracts/{Contract.objects.get(organization=os_seed, title='Payments gateway DPA').pk}"))
    assert "value" not in row["contract"]


def test_legal_hold_blocks_cancel_and_archive_until_released(os_seed):
    from apps.legal.models import LegalHold

    held = Contract.objects.get(organization=os_seed, title="Pharmacy partner agreement")
    rehana = signed_in("rehana.mirza@click.dev")
    err(rehana.post(f"{L}/r/contracts/{held.pk}/to/cancelled", {"reason": "No longer needed"}, format="json"), "legal_hold", 409)
    h = LegalHold.objects.get(organization=os_seed, title="Preserve partner termination records")
    err(rehana.post(f"{L}/r/holds/{h.pk}/to/released", {}, format="json"), "validation_error")
    ok(rehana.post(f"{L}/r/holds/{h.pk}/to/released", {"reason": "Claim settled"}, format="json"))
    ok(rehana.post(f"{L}/r/contracts/{held.pk}/to/cancelled", {"reason": "No longer needed"}, format="json"))


def test_requests_triaged_only_by_legal_and_closed_by_requester(os_seed):
    tara = signed_in("tara.singh@click.dev")
    r = ok(tara.post(f"{L}/r/requests", {"kind": "legal_advice", "title": "Can we reuse vendor diagrams?", "description": "In a client deck"}, format="json"), 201)
    assert tara.post(f"{L}/r/requests/{r['id']}/to/assigned", {}, format="json").status_code == 403
    aman = signed_in("aman.verma@click.dev")
    ok(aman.post(f"{L}/r/requests/{r['id']}/to/assigned", {}, format="json"))
    ok(aman.post(f"{L}/r/requests/{r['id']}/to/in_review", {}, format="json"))
    err(aman.post(f"{L}/r/requests/{r['id']}/to/resolved", {}, format="json"), "validation_error")
    ok(aman.post(f"{L}/r/requests/{r['id']}/to/resolved", {"reason": "Yes with attribution."}, format="json"))
    ok(tara.post(f"{L}/r/requests/{r['id']}/to/closed", {}, format="json"))
    # another employee can't open it by id
    assert signed_in("nikhil.jain@click.dev").get(f"{L}/r/requests/{r['id']}").status_code in (403, 404)


def test_views_home_renewals_analytics_settings_and_nav(os_seed):
    rehana = signed_in("rehana.mirza@click.dev")
    home = ok(rehana.get(f"{L}/home"))
    assert home["contracts"]["active"] >= 5 and home["matters"]["open"] >= 4 and home["attention"]
    ren = ok(rehana.get(f"{L}/renewals"))
    assert any(r["renewalType"] == "automatic" for r in ren["rows"])
    an = ok(rehana.get(f"{L}/analytics"))
    assert an["obligations"]["total"] >= 20 and len(an["renewalsNext12m"]) == 12
    s = ok(rehana.get(f"{L}/settings"))
    assert s["canConfigure"] is True
    err(rehana.patch(f"{L}/settings", {"renewalReminderDays": "abc"}, format="json"), "validation_error")
    ok(rehana.patch(f"{L}/settings", {"renewalReminderDays": "90 60 30"}, format="json"))
    nav = ok(rehana.get(f"{L}/nav"))
    assert {s["key"] for s in nav["sections"]} >= {"contracts", "matters", "admin"}
    tara = signed_in("tara.singh@click.dev")
    assert {s["key"] for s in ok(tara.get(f"{L}/nav"))["sections"]} == {"overview"}
    assert tara.get(f"{L}/analytics").status_code == 403
    ok(tara.get(f"{L}/home"))

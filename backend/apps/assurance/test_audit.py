"""Audit: risk-based universe and an annual plan approved by the head of audit and the audit committee; independence is
enforced (owners and recently-responsible people can't audit an area, nobody reviews their own work); evidence requests
are traceable from request to acceptance and accepted evidence is frozen; findings are structured, issued by a reviewer,
answered by management, remediated, independently validated (or reopened) and only then closed; repeat findings are
detected and escalated; reports pass quality review and approval and are frozen; confidential engagements and external
auditors see only what they're entitled to."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.assurance.models import AuditableEntity, AuditAction, AuditEvidence, AuditFinding, AuditPlan, AuditReport, CommitteeItem, Engagement, EvidenceRequest

A = "/api/v1/os/assurance"
pytestmark = pytest.mark.django_db
HEAD, MGR, POOJA, ADITYA, GRACE = ("lavanya.krishnan@click.dev", "siddharth.menon@click.dev", "pooja.desai@click.dev", "aditya.banerjee@click.dev",
                                   "grace.dsouza@click.dev")


def ok(r, code=200):
    assert r.status_code == code, r.content
    return r.json()


def err(r, code, status=None):
    assert r.status_code == (status or r.status_code) and r.json()["error"]["code"] == code, r.content


def denied(r):
    """403 from either the register's permission check or a module rule."""
    assert r.status_code == 403 and r.json()["error"]["code"] in ("permission_denied", "forbidden"), r.content


def uid(email):
    from apps.users.models import User

    return str(User.objects.get(email=email).pk)


def approve(email, approval_id, code=200):
    r = signed_in(email).post(f"/api/v1/os/approvals/{approval_id}/approve", {"comment": "ok"}, format="json")
    assert r.status_code == code, r.content


def eng(org, title):
    return Engagement.objects.get(organization=org, title=f"[DEV DATA] {title}")


def test_universe_priority_and_plan_approval(os_seed):
    mgr = signed_in(MGR)
    e = ok(mgr.post(f"{A}/r/universe", {"title": "[TEST] Driver payouts", "kind": "financial_process", "criticality": "critical", "ownerId": uid("priya.menon@click.dev"),
                                        "factors": {"financial": 5, "regulatory": 4, "management_request": True}}, format="json"), 201)
    ent = AuditableEntity.objects.get(pk=e["id"])
    assert ent.priority in ("high", "critical") and ent.priority_basis and ent.next_audit_due  # explainable, never audited → due now
    assert any(b["factor"] == "time_since_audit" and b["source"] == "Never audited" for b in ent.priority_basis)
    p = ok(mgr.post(f"{A}/r/plans", {"year": timezone.localdate().year + 1, "title": "[TEST] Next year plan", "capacityHours": 2000}, format="json"), 201)
    err(mgr.post(f"{A}/plans/{p['id']}/submit", format="json"), "invalid_state", 409)  # draft → needs review first
    for to in ("risk_assessment", "planning"):
        ok(mgr.post(f"{A}/r/plans/{p['id']}/to/{to}", {}, format="json"))
    err(mgr.post(f"{A}/plans/{p['id']}/submit", format="json"), "empty_plan", 409)
    c = ok(mgr.post(f"{A}/plans/{p['id']}/change", {"kind": "add", "reason": "Highest priority", "title": "[TEST] Driver payouts audit", "auditType": "financial",
                                                     "entityId": e["id"]}, format="json"))
    assert c["status"] == "applied"  # before approval the plan is still being shaped
    ok(mgr.post(f"{A}/r/plans/{p['id']}/to/review", {}, format="json"))
    ok(mgr.post(f"{A}/plans/{p['id']}/submit", format="json"))
    plan = AuditPlan.objects.get(pk=p["id"])
    approve(MGR, plan.approval_id, 403)  # the submitter never approves
    approve(HEAD, plan.approval_id)  # head of audit
    plan.refresh_from_db()
    assert plan.status == "pending_approval"
    approve("ananya.rao@click.dev", plan.approval_id)  # audit committee
    plan.refresh_from_db()
    assert plan.status == "approved" and plan.engagements.filter(status="approved").count() == 1
    target = plan.engagements.first()
    c = ok(mgr.post(f"{A}/plans/{p['id']}/change", {"kind": "reschedule", "reason": "Finance close clash", "engagementId": str(target.pk),
                                                     "plannedStart": str(timezone.localdate() + timedelta(days=400))}, format="json"))
    assert c["status"] == "pending"  # after approval every change has an approver
    err(mgr.post(f"{A}/plans/{p['id']}/change", {"kind": "remove"}, format="json"), "validation_error", 400)


def test_independence_and_fieldwork_review(os_seed):
    org = os_seed
    mgr, aditya = signed_in(MGR), signed_in(ADITYA)
    access = AuditableEntity.objects.get(organization=org, title="[DEV DATA] Identity & access management")
    e = ok(mgr.post(f"{A}/r/engagements", {"title": "[TEST] Admin access audit", "auditType": "security", "entityId": str(access.pk), "objective": "Test admin access",
                                           "leadId": uid(ADITYA), "plannedStart": str(timezone.localdate())}, format="json"), 201)
    assert e["number"].startswith(f"AUD-{timezone.localdate().year}-")
    eid = e["id"]
    m = ok(mgr.post(f"{A}/engagements/{eid}/team", {"userId": uid("vikram.shah@click.dev"), "role": "auditor"}, format="json"))
    assert m["independence"] == "conflict"  # owns the area
    hyd = AuditableEntity.objects.get(organization=org, title="[DEV DATA] Hyderabad branch")
    e2 = ok(mgr.post(f"{A}/r/engagements", {"title": "[TEST] Branch cash", "auditType": "branch", "entityId": str(hyd.pk), "objective": "Cash"}, format="json"), 201)
    assert ok(mgr.post(f"{A}/engagements/{e2['id']}/team", {"userId": uid(POOJA), "role": "auditor"}, format="json"))["independence"] == "conflict"  # cooling-off
    err(signed_in(HEAD).post(f"{A}/engagements/{eid}/waive", {"memberId": Engagement.objects.get(pk=eid).team.get(user__email="vikram.shah@click.dev").pk,
                                                               "reason": "x"}, format="json"), "sod", 403)  # owners can't be waived in
    denied(mgr.post(f"{A}/r/engagements/{eid}/to/approved", {}, format="json"))  # approval is the head of audit's
    head = signed_in(HEAD)
    for to in ("approved", "planning"):
        ok(head.post(f"{A}/r/engagements/{eid}/to/{to}", {}, format="json"))
    err(mgr.post(f"{A}/r/engagements/{eid}/to/fieldwork", {}, format="json"), "validation_error", 400)  # scope and criteria first
    ok(mgr.patch(f"{A}/r/engagements/{eid}", {"scopeIn": "Admin roles in IdP", "criteria": [{"kind": "policy", "ref": "POL", "title": "Access policy"}]}, format="json"))
    eobj = Engagement.objects.get(pk=eid)
    assert eobj.scope_changes.filter(field="scope_in", status="applied").exists()  # recorded even before fieldwork
    pr = ok(mgr.post(f"{A}/r/procedures", {"engagementId": eid, "title": "[TEST] Admins have MFA", "procedureType": "config_review"}, format="json"), 201)
    err(aditya.post(f"{A}/r/procedures/{pr['id']}/to/in_progress", {}, format="json"), "independence", 403)  # declaration pending
    ok(aditya.post(f"{A}/engagements/{eid}/declare", {}, format="json"))
    ok(mgr.post(f"{A}/r/engagements/{eid}/to/fieldwork", {}, format="json"))
    err(mgr.patch(f"{A}/r/engagements/{eid}", {"scopeIn": "Everything"}, format="json"), "use_scope_change", 409)  # fixed once fieldwork starts
    sc = ok(mgr.post(f"{A}/engagements/{eid}/scope-change", {"field": "scope_out", "value": "Service accounts", "reason": "Separate review"}, format="json"))
    approve(HEAD, sc["approval"])
    assert Engagement.objects.get(pk=eid).scope_out == "Service accounts"
    vik = signed_in("vikram.shah@click.dev")
    assert vik.post(f"{A}/r/procedures/{pr['id']}/to/in_progress", {}, format="json").status_code in (403, 404)  # conflicted, no audit rights
    ok(aditya.post(f"{A}/r/procedures/{pr['id']}/to/in_progress", {}, format="json"))
    ok(aditya.patch(f"{A}/r/procedures/{pr['id']}", {"result": "fail"}, format="json"))
    err(aditya.post(f"{A}/r/procedures/{pr['id']}/to/performed", {}, format="json"), "validation_error", 400)  # explain the failure
    ok(aditya.patch(f"{A}/r/procedures/{pr['id']}", {"resultNote": "2 admins lack MFA", "conclusion": "Control not operating"}, format="json"))
    err(aditya.post(f"{A}/r/procedures/{pr['id']}/to/performed", {}, format="json"), "evidence_required", 409)
    ok(aditya.post(f"{A}/r/evidence", {"engagementId": eid, "procedureId": pr["id"], "title": "IdP admin export", "kind": "export", "reference": "IDP-EXPORT-1"},
                   format="json"), 201)
    ok(aditya.post(f"{A}/r/procedures/{pr['id']}/to/performed", {}, format="json"))
    denied(aditya.post(f"{A}/r/procedures/{pr['id']}/to/reviewed", {}, format="json"))  # auditors don't sign off
    ok(mgr.post(f"{A}/r/procedures/{pr['id']}/to/reviewed", {}, format="json"))
    err(aditya.patch(f"{A}/r/procedures/{pr['id']}", {"conclusion": "changed"}, format="json"), "locked", 409)  # reviewed work is locked


def test_evidence_request_is_traceable_and_evidence_frozen(os_seed):
    org = os_seed
    acc = eng(org, "Access management & MFA")
    aditya, vik = signed_in(ADITYA), signed_in("vikram.shah@click.dev")
    err(aditya.post(f"{A}/r/requests", {"engagementId": str(acc.pk), "title": "x", "evidenceRequired": "y", "ownerId": uid(POOJA),
                                        "dueOn": str(timezone.localdate())}, format="json"), "validation_error", 400)  # not from the audit team
    r = ok(aditya.post(f"{A}/r/requests", {"engagementId": str(acc.pk), "title": "[TEST] MFA policy config", "evidenceRequired": "Export of MFA policy",
                                           "ownerId": uid("vikram.shah@click.dev"), "dueOn": str(timezone.localdate() + timedelta(days=5))}, format="json"), 201)
    mine = ok(vik.get(f"{A}/my-work"))
    assert any(x["id"] == r["id"] for x in mine["requests"])
    assert vik.get(f"{A}/r/papers").status_code == 403  # management never sees working papers
    ok(vik.post(f"{A}/requests/{r['id']}/acknowledge", format="json"))
    assert signed_in(POOJA).post(f"{A}/requests/{r['id']}/respond", {"reference": "x"}, format="json").status_code == 404  # only the owner responds
    x = ok(vik.post(f"{A}/requests/{r['id']}/respond", {"reference": "IDP-MFA-POLICY", "note": "Attached"}, format="json"))
    ev = AuditEvidence.objects.get(organization=org, number=x["evidence"], request_id=r["id"])
    assert ev.status == "submitted" and ev.provided_by.email == "vikram.shah@click.dev" and EvidenceRequest.objects.get(pk=r["id"]).status == "submitted"
    ok(aditya.post(f"{A}/r/evidence/{ev.pk}/to/accepted", {}, format="json"))
    assert EvidenceRequest.objects.get(pk=r["id"]).status == "accepted"  # request → submission → review → acceptance
    err(aditya.patch(f"{A}/r/evidence/{ev.pk}", {"title": "edited"}, format="json"), "locked", 409)
    v2 = ok(aditya.post(f"{A}/x/evidence/{ev.pk}/replace", {"reference": "IDP-MFA-POLICY-v2", "reason": "Full export"}, format="json"))
    assert v2["version"] == 2
    ev.refresh_from_db()
    assert ev.status == "superseded" and AuditEvidence.objects.filter(supersedes=ev).exists()  # the old version stays
    hist = ok(signed_in(MGR).get(f"{A}/engagements/{acc.pk}/history"))
    assert any(h["kind"] == "replaced" for h in hist["rows"])


def test_finding_response_validation_reopen_and_closure(os_seed):
    org = os_seed
    acc = eng(org, "Access management & MFA")
    aditya, mgr, pooja, vik = signed_in(ADITYA), signed_in(MGR), signed_in(POOJA), signed_in("vikram.shah@click.dev")
    f = ok(aditya.post(f"{A}/r/findings", {"engagementId": str(acc.pk), "title": "[TEST] Leavers keep VPN access", "severity": "high",
                                           "criteria": "Access removed within 1 day", "condition": "3 of 12 leavers kept VPN for 2 weeks"}, format="json"), 201)
    fid = f["id"]
    denied(aditya.post(f"{A}/r/findings/{fid}/to/open", {}, format="json"))  # auditors don't issue
    err(mgr.post(f"{A}/r/findings/{fid}/to/open", {}, format="json"), "validation_error", 400)  # cause, effect, recommendation, owner
    ok(aditya.patch(f"{A}/r/findings/{fid}", {"cause": "No HR→IdP trigger for VPN", "effect": "Ex-staff could reach internal systems",
                                              "recommendation": "Automate VPN removal", "ownerId": uid("vikram.shah@click.dev")}, format="json"))
    ok(mgr.post(f"{A}/r/findings/{fid}/to/open", {"repeatReviewed": True}, format="json"))
    fobj = AuditFinding.objects.get(pk=fid)
    assert fobj.reviewed_by.email == MGR and fobj.due_on and fobj.original_due_on == fobj.due_on
    err(aditya.post(f"{A}/findings/{fid}/respond", {"position": "agree", "explanation": "x"}, format="json"), "forbidden", 403)  # audit never answers for management
    err(vik.post(f"{A}/findings/{fid}/respond", {"position": "agree", "explanation": "Agreed"}, format="json"), "validation_error", 400)  # agree → plan + date
    ok(vik.post(f"{A}/findings/{fid}/respond", {"position": "agree", "explanation": "Agreed", "actionPlan": "Automate VPN removal from HR exits",
                                               "targetDate": str(timezone.localdate() + timedelta(days=20))}, format="json"))
    act = AuditAction.objects.get(finding_id=fid)
    ok(vik.post(f"{A}/actions/{act.pk}/progress", {"progress": 50, "note": "Building"}, format="json"))
    assert AuditFinding.objects.get(pk=fid).status == "action_in_progress"
    err(vik.post(f"{A}/actions/{act.pk}/complete", {"note": "Done"}, format="json"), "evidence_required", 409)
    x = ok(vik.post(f"{A}/actions/{act.pk}/evidence", {"reference": "CHG-1042", "note": "Change ticket"}, format="json"))
    ok(vik.post(f"{A}/actions/{act.pk}/complete", {"note": "Done"}, format="json"))
    fobj.refresh_from_db()
    assert fobj.status == "awaiting_validation"  # management's "complete" never closes the finding
    err(mgr.post(f"{A}/r/findings/{fid}/to/closed", {}, format="json"), "invalid_transition", 409)
    assert vik.post(f"{A}/findings/{fid}/validate", {}, format="json").status_code in (403, 404)
    ok(pooja.post(f"{A}/findings/{fid}/validate", {"testPerformed": "Sampled 5 new leavers", "result": "not_effective", "conclusion": "2 still had VPN",
                                                   "evidence": [x["id"]]}, format="json"))
    fobj.refresh_from_db()
    assert fobj.status == "reopened" and fobj.reopen_count == 1
    ok(vik.post(f"{A}/actions/{act.pk}/progress", {"progress": 80, "note": "Fixing trigger"}, format="json"))
    ok(vik.post(f"{A}/actions/{act.pk}/complete", {"note": "Trigger fixed"}, format="json"))
    ok(pooja.post(f"{A}/findings/{fid}/validate", {"testPerformed": "Sampled 8 leavers", "result": "effective", "conclusion": "All removed same day",
                                                   "evidence": [x["id"]]}, format="json"))
    assert AuditFinding.objects.get(pk=fid).status == "validated"
    err(aditya.post(f"{A}/r/findings/{fid}/to/closed", {}, format="json"), "sod", 403)  # the author doesn't close
    ok(mgr.post(f"{A}/r/findings/{fid}/to/closed", {}, format="json"))
    fobj.refresh_from_db()
    assert fobj.status == "closed" and fobj.closed_by.email == MGR and fobj.validations.count() == 2


def test_repeat_findings_disagreement_and_extension(os_seed):
    org = os_seed
    mgr, head = signed_in(MGR), signed_in(HEAD)
    rep = AuditFinding.objects.get(engagement=eng(org, "Customer refunds follow-up audit"), status="draft")
    assert rep.repeat_candidates, "the 2025 finding is suggested as a repeat"
    ok(signed_in(POOJA).patch(f"{A}/r/findings/{rep.pk}", {"ownerId": uid("rahul.verma@click.dev")}, format="json"))
    err(head.post(f"{A}/r/findings/{rep.pk}/to/open", {}, format="json"), "repeat_check", 409)
    ok(signed_in(POOJA).post(f"{A}/findings/{rep.pk}/repeat", {"repeatOf": rep.repeat_candidates[0]["id"]}, format="json"))
    ok(head.post(f"{A}/r/findings/{rep.pk}/to/open", {}, format="json"))
    rep.refresh_from_db()
    assert rep.repeat_of and rep.escalated and CommitteeItem.objects.filter(finding=rep, kind="finding").exists()
    sup = AuditFinding.objects.get(engagement=eng(org, "Packaging supplier quality audit"), status="open")
    kabir = signed_in("kabir.malhotra@click.dev")
    ok(kabir.post(f"{A}/findings/{sup.pk}/respond", {"position": "disagree", "explanation": "Urgent orders are inspected at the store", "disputes": ["severity"]},
                  format="json"))
    sup.refresh_from_db()
    assert sup.management_position == "disagree" and sup.disagreement["management"] and CommitteeItem.objects.filter(finding=sup, kind="disagreement").exists()
    resp = sup.responses.get()
    ok(signed_in(POOJA).post(f"{A}/findings/{sup.pk}/audit-position", {"responseId": str(resp.pk), "status": "escalated",
                                                                        "auditorPosition": "Store checks don't cover inbound damage"}, format="json"))
    sup.refresh_from_db()
    assert sup.disagreement["auditor"] and sup.disagreement["escalated"]  # both positions kept
    over = AuditFinding.objects.get(engagement=eng(org, "Partner onboarding & SLA"), title="[DEV DATA] Partner SLA breaches not escalated")
    meera = signed_in("meera.nair@click.dev")
    err(meera.post(f"{A}/findings/{over.pk}/extension", {"newDueOn": str(timezone.localdate() + timedelta(days=30))}, format="json"), "validation_error", 400)
    xt = ok(meera.post(f"{A}/findings/{over.pk}/extension", {"newDueOn": str(timezone.localdate() + timedelta(days=30)), "reason": "Vendor delay",
                                                            "risk": "Breaches stay manual for a month", "actionId": str(over.actions.get().pk)}, format="json"))
    approve("meera.nair@click.dev", xt["approval"], 403)
    approve(MGR, xt["approval"])
    a = over.actions.get()
    assert a.due_on == timezone.localdate() + timedelta(days=30) and a.original_due_on != a.due_on and a.status == "in_progress"  # history kept, never silent


def test_report_quality_review_final_freeze_and_confidentiality(os_seed):
    org = os_seed
    hyd = eng(org, "Hyderabad branch audit")
    rep = AuditReport.objects.get(engagement=hyd)
    mgr, head, aditya = signed_in(MGR), signed_in(HEAD), signed_in(ADITYA)
    for f in hyd.findings.all():  # tie findings to the procedure that found them
        f.procedure = hyd.procedures.filter(result__in=["fail", "pass_exception"]).first() or hyd.procedures.first()
        f.save()
    ok(mgr.post(f"{A}/r/reports/{rep.pk}/to/qa_review", {}, format="json"))
    err(mgr.post(f"{A}/r/reports/{rep.pk}/to/management_review", {}, format="json"), "qa_required", 409)
    err(aditya.post(f"{A}/engagements/{hyd.pk}/quality-review", {"stage": "report", "result": "pass"}, format="json"), "forbidden", 403)
    err(mgr.post(f"{A}/engagements/{hyd.pk}/quality-review", {"stage": "report", "result": "pass"}, format="json"), "sod", 403)  # ran the fieldwork
    ok(head.post(f"{A}/engagements/{hyd.pk}/quality-review", {"stage": "report", "result": "pass", "notes": "Supported"}, format="json"))
    ok(mgr.post(f"{A}/r/reports/{rep.pk}/to/management_review", {}, format="json"))
    err(mgr.post(f"{A}/x/reports/{rep.pk}/submit", format="json"), "responses_pending", 409)  # the branch hasn't answered
    arjun = signed_in("arjun.kumar@click.dev")
    for f in hyd.findings.filter(status="open"):
        body = {"position": "agree", "explanation": "Agreed"}
        if f.severity != "observation":
            body.update({"actionPlan": "Dual sign-off on cash counts", "targetDate": str(timezone.localdate() + timedelta(days=30))})
        ok(arjun.post(f"{A}/findings/{f.pk}/respond", body, format="json"))
    ok(mgr.post(f"{A}/x/reports/{rep.pk}/submit", format="json"))
    rep.refresh_from_db()
    approve(MGR, rep.approval_id, 403)  # preparer / lead excluded
    approve(HEAD, rep.approval_id)
    rep.refresh_from_db()
    assert rep.status == "final" and len(rep.sha256) == 64 and rep.snapshot["findings"] and rep.snapshot["scope_limitations"]
    err(mgr.patch(f"{A}/r/reports/{rep.pk}", {"executiveSummary": "rewritten"}, format="json"), "locked", 409)
    v2 = ok(mgr.post(f"{A}/x/reports/{rep.pk}/version", format="json"))
    assert v2["version"] == 2 and AuditReport.objects.get(pk=rep.pk).status == "superseded"
    # confidential engagements and external auditors
    fraud = eng(org, "Special review — vendor payment anomalies")
    pooja, grace = signed_in(POOJA), signed_in(GRACE)
    assert pooja.get(f"{A}/r/engagements/{fraud.pk}").status_code == 404
    assert all(r["id"] != str(fraud.pk) for r in ok(pooja.get(f"{A}/r/engagements?page_size=100"))["results"])
    groups = ok(pooja.get("/api/v1/os/search", {"q": "vendor payment"}))["groups"]
    assert not any("vendor payment anomalies" in i["title"].lower() for g in groups for i in g.get("items", g.get("results", [])))
    ok(head.get(f"{A}/r/engagements/{fraud.pk}"))
    ext = eng(org, "Statutory financial audit coordination")
    mine = ok(grace.get(f"{A}/r/engagements"))["results"]
    assert [r["id"] for r in mine] == [str(ext.pk)]
    evid = ok(grace.get(f"{A}/r/evidence"))["results"]
    assert evid and all(AuditEvidence.objects.get(pk=r["id"]).shared_externally for r in evid)
    assert grace.get(f"{A}/r/papers").status_code == 403 and grace.get(f"{A}/r/procedures").status_code == 403
    assert grace.get(f"{A}/engagements/{ext.pk}/history").status_code == 403


def test_home_analytics_nav_settings_and_sweep(os_seed):
    org = os_seed
    from apps.assurance import core

    head = signed_in(HEAD)
    h = ok(head.get(f"{A}/home"))
    assert h["findings"]["open"] >= 5 and h["coverage"]["universe"] >= 14 and h["actions"]["overdue"] >= 1 and h["committee"]
    an = ok(head.get(f"{A}/analytics"))
    assert an["kpis"]["repeat_rate_pct"] is not None if "repeat_rate_pct" in an["kpis"] else an["kpis"]["repeatRatePct"] is not None
    assert ok(head.get(f"{A}/coverage"))["rows"]
    assert ok(head.get(f"{A}/assurance"))["controls"]["audited"] >= 1
    cd = ok(signed_in("ananya.rao@click.dev").get(f"{A}/committee-dashboard"))
    assert cd["items"] and cd["findings"]["disagreements"] >= 1
    nav = lambda email: [s["key"] for s in ok(signed_in(email).get(f"{A}/nav"))["sections"]]  # noqa: E731
    assert "fieldwork" in nav(POOJA) and "admin" in nav(HEAD)
    assert nav("tara.singh@click.dev") == ["overview"]  # just "My audit items"
    ext = {x["key"]: [i["key"] for i in x["items"]] for x in ok(signed_in(GRACE).get(f"{A}/nav"))["sections"]}
    assert ext.get("fieldwork") == ["evidence"] and "admin" not in ext and "universe" not in ext  # only shared evidence, never papers or procedures
    err(head.patch(f"{A}/settings", {"priorityBands": [[50, "high"], [10, "medium"]]}, format="json"), "validation_error", 400)  # lowest band starts at 0
    s = ok(head.patch(f"{A}/settings", {"severityDueDays": {"critical": 21, "high": 45, "medium": 90, "low": 180, "observation": 0}}, format="json"))
    assert s["severityDueDays"]["critical"] == 21
    assert signed_in(MGR).patch(f"{A}/settings", {"qaRequired": False}, format="json").status_code == 403
    req = EvidenceRequest.objects.get(organization=org, title="[DEV DATA] Leaver access-removal tickets for the sample")
    req.due_on = timezone.localdate() - timedelta(days=10)
    req.save()
    out = core.sweep(org)
    assert out["requests_overdue"] >= 1 and out["requests_escalated"] >= 1
    assert out["actions_overdue"] >= 0 and EvidenceRequest.objects.get(pk=req.pk).escalation_level >= 2
    assert AuditFinding.objects.filter(organization=org, status="closed", validations__isnull=True).exclude(severity="observation").count() == 0

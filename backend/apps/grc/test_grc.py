"""Risk, Compliance & Security: assessments drive ratings, trend and appetite; acceptance is time-boxed and approved by someone
else (executive for high residual); key controls are tested independently and a reviewer concludes the test; a failed test
raises a finding; findings close only after independent verification with accepted evidence; exceptions are approved by
someone else and expire; policies publish through approval and are never overwritten; restricted records and incidents
are invisible without the permission; anyone can report an incident."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.grc.models import Control, ControlTest, CorrectiveAction, Finding, GrcException, Policy, Risk, RiskCategory, SecurityIncident

R = "/api/v1/os/risk"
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


def test_assessment_trend_appetite_and_executive_acceptance(os_seed):
    ishaan = signed_in("ishaan.bhatt@click.dev")
    fin = RiskCategory.objects.get(organization=os_seed, code="FIN")
    r = ok(ishaan.post(f"{R}/r/risks", {"title": "[TEST] Settlement file mismatch", "categoryId": str(fin.pk), "businessDomain": "payments",
                                        "ownerId": uid("priya.menon@click.dev")}, format="json"), 201)
    rid = r["id"]
    # residual can't exceed inherent
    err(ishaan.post(f"{R}/risks/{rid}/assess", {"inherentLikelihood": 2, "inherentImpact": 2, "residualLikelihood": 4, "residualImpact": 4}, format="json"),
        "validation_error", 400)
    ok(ishaan.post(f"{R}/risks/{rid}/assess", {"inherentLikelihood": 4, "inherentImpact": 4, "residualLikelihood": 3, "residualImpact": 3}, format="json"))
    risk = Risk.objects.get(pk=rid)
    assert risk.trend == "unknown" and risk.status == "assessed" and risk.residual_score == 9 and not risk.outside_appetite  # one point is not a trend
    ok(ishaan.post(f"{R}/risks/{rid}/assess", {"inherentLikelihood": 4, "inherentImpact": 5, "residualLikelihood": 4, "residualImpact": 4}, format="json"))
    risk.refresh_from_db()
    assert risk.trend == "increasing" and risk.residual_level == "high" and risk.outside_appetite  # 16 > FIN appetite 12
    # acceptance: never permanent, high needs compensating controls, routes to the executive
    late = (timezone.localdate() + timedelta(days=800)).isoformat()
    err(ishaan.post(f"{R}/risks/{rid}/accept", {"reason": "x", "justification": "y", "expiresOn": late}, format="json"), "validation_error", 400)
    soon = (timezone.localdate() + timedelta(days=90)).isoformat()
    err(ishaan.post(f"{R}/risks/{rid}/accept", {"reason": "x", "justification": "y", "expiresOn": soon}, format="json"), "validation_error", 400)
    a = ok(ishaan.post(f"{R}/risks/{rid}/accept", {"reason": "Fix needs the bank", "justification": "Bank upgrade next quarter", "expiresOn": soon,
                                                   "compensatingControls": "Daily manual reconciliation"}, format="json"), 201)
    approve("ishaan.bhatt@click.dev", a["approval"], 403)  # the requester never approves
    approve("priya.menon@click.dev", a["approval"], 404)  # the risk owner isn't an approver, so can't even see it
    approve("meghna.kulkarni@click.dev", a["approval"])  # Risk & Compliance level
    risk.refresh_from_db()
    assert risk.status != "accepted"  # still needs the executive level
    approve("ananya.rao@click.dev", a["approval"])
    risk.refresh_from_db()
    assert risk.status == "accepted" and risk.next_review_on.isoformat() == soon
    # the register refuses to accept a risk by status change
    err(ishaan.post(f"{R}/r/risks/{rid}/to/closed", {}, format="json"), "validation_error", 400)


def test_independent_control_testing_review_and_failed_test_raises_finding(os_seed):
    ishaan, rajat = signed_in("ishaan.bhatt@click.dev"), signed_in("rajat.saxena@click.dev")
    c = ok(ishaan.post(f"{R}/r/controls", {"title": "[TEST] Vendor bank change call-back", "ownerId": uid("ishaan.bhatt@click.dev"), "domain": "risk",
                                           "keyControl": True}, format="json"), 201)
    # the control owner can't test their own key control
    t = ok(ishaan.post(f"{R}/r/tests", {"controlId": c["id"], "plannedOn": timezone.localdate().isoformat()}, format="json"), 201)
    err(ishaan.post(f"{R}/r/tests/{t['id']}/to/evidence", {}, format="json"), "sod", 403)
    # an independent tester performs it; a pass needs evidence; the tester can't review their own test
    ok(rajat.post(f"{R}/r/tests/{t['id']}/to/evidence", {}, format="json"))
    ok(rajat.patch(f"{R}/r/tests/{t['id']}", {"result": "pass", "sample": "25 of 120 changes"}, format="json"))
    err(rajat.post(f"{R}/r/tests/{t['id']}/to/performed", {}, format="json"), "evidence_required", 409)
    ok(rajat.post(f"{R}/r/evidence", {"title": "Call-back log", "kind": "log", "reference": "LOG-1", "collectedOn": timezone.localdate().isoformat(),
                                      "controlId": c["id"], "testId": t["id"]}, format="json"), 201)
    ok(rajat.post(f"{R}/r/tests/{t['id']}/to/performed", {}, format="json"))
    assert rajat.post(f"{R}/r/tests/{t['id']}/to/reviewed", {}, format="json").status_code == 403
    ok(signed_in("meghna.kulkarni@click.dev").post(f"{R}/r/tests/{t['id']}/to/reviewed", {}, format="json"))
    assert Control.objects.get(pk=c["id"]).effectiveness == "effective"
    # a failed test, once reviewed, makes the control ineffective and raises a finding owned by the control owner
    t2 = ok(rajat.post(f"{R}/r/tests", {"controlId": c["id"], "plannedOn": timezone.localdate().isoformat()}, format="json"), 201)
    ok(rajat.post(f"{R}/r/tests/{t2['id']}/to/evidence", {}, format="json"))
    ok(rajat.patch(f"{R}/r/tests/{t2['id']}", {"result": "fail"}, format="json"))
    err(rajat.post(f"{R}/r/tests/{t2['id']}/to/performed", {}, format="json"), "validation_error", 400)  # exceptions must be described
    ok(rajat.patch(f"{R}/r/tests/{t2['id']}", {"exceptions": "4 changes paid without a call-back"}, format="json"))
    ok(rajat.post(f"{R}/r/tests/{t2['id']}/to/performed", {}, format="json"))
    ok(signed_in("meghna.kulkarni@click.dev").post(f"{R}/r/tests/{t2['id']}/to/reviewed", {}, format="json"))
    assert Control.objects.get(pk=c["id"]).effectiveness == "ineffective"
    f = ControlTest.objects.get(pk=t2["id"]).finding
    assert f is not None and f.severity == "high" and str(f.owner_id) == uid("ishaan.bhatt@click.dev")


def test_finding_closes_only_after_independent_verification_with_evidence(os_seed):
    ishaan, vikram, meghna = signed_in("ishaan.bhatt@click.dev"), signed_in("vikram.shah@click.dev"), signed_in("meghna.kulkarni@click.dev")
    f = ok(ishaan.post(f"{R}/r/findings", {"title": "[TEST] Admin accounts without MFA", "description": "Two admins", "source": "self_identified",
                                           "severity": "high", "domain": "security", "ownerId": uid("vikram.shah@click.dev")}, format="json"), 201)
    err(ishaan.post(f"{R}/r/findings/{f['id']}/to/action_planned", {}, format="json"), "no_action", 409)
    a = ok(ishaan.post(f"{R}/r/actions", {"findingId": f["id"], "title": "Enforce MFA for admins", "ownerId": uid("vikram.shah@click.dev"),
                                          "dueOn": (timezone.localdate() + timedelta(days=14)).isoformat()}, format="json"), 201)
    err(ishaan.post(f"{R}/r/findings/{f['id']}/to/action_planned", {}, format="json"), "validation_error", 400)  # root cause first
    ok(ishaan.patch(f"{R}/r/findings/{f['id']}", {"rootCause": "Break-glass accounts were exempt", "rcaMethod": "five_whys"}, format="json"))
    ok(ishaan.post(f"{R}/r/findings/{f['id']}/to/action_planned", {}, format="json"))
    ok(vikram.post(f"{R}/r/actions/{a['id']}/to/in_progress", {}, format="json"))
    assert Finding.objects.get(pk=f["id"]).status == "remediating"
    err(vikram.post(f"{R}/r/actions/{a['id']}/to/implemented", {}, format="json"), "evidence_required", 409)
    ok(vikram.patch(f"{R}/r/actions/{a['id']}", {"remediationRef": "CHG-1042"}, format="json"))
    ok(vikram.post(f"{R}/r/actions/{a['id']}/to/implemented", {}, format="json"))
    assert vikram.post(f"{R}/r/actions/{a['id']}/to/verified", {}, format="json").status_code == 403  # the owner never verifies
    ok(ishaan.post(f"{R}/r/actions/{a['id']}/to/verified", {}, format="json"))
    ok(ishaan.post(f"{R}/r/findings/{f['id']}/to/verification", {}, format="json"))
    err(meghna.post(f"{R}/r/findings/{f['id']}/to/closed", {}, format="json"), "evidence_required", 409)  # high → accepted evidence of the fix
    e = ok(vikram.post(f"{R}/r/evidence", {"title": "MFA policy export", "kind": "configuration", "reference": "IDP-EXPORT-7",
                                           "collectedOn": timezone.localdate().isoformat(), "findingId": f["id"]}, format="json"), 201)
    assert vikram.post(f"{R}/r/evidence/{e['id']}/to/accepted", {}, format="json").status_code == 403
    ok(ishaan.post(f"{R}/r/evidence/{e['id']}/to/accepted", {}, format="json"))
    ok(meghna.post(f"{R}/r/findings/{f['id']}/to/closed", {}, format="json"))
    fo = Finding.objects.get(pk=f["id"])
    assert fo.status == "closed" and str(fo.verified_by_id) == uid("meghna.kulkarni@click.dev")


def test_exception_needs_someone_elses_approval_and_expires(os_seed):
    from apps.grc import core
    from apps.grc.models import SecurityAsset

    vikram = signed_in("vikram.shah@click.dev")
    asset = SecurityAsset.objects.filter(organization=os_seed, title="Partner portal").first()
    today = timezone.localdate()
    x = ok(vikram.post(f"{R}/r/exceptions", {"kind": "security", "category": "configuration", "title": "[TEST] Partial MFA on partner portal", "assetId": str(asset.pk),
                                             "reason": "SSO migration", "justification": "Partners move to SSO next month", "riskLevel": "moderate",
                                             "compensatingControl": "IP allow-list and login alerts", "ownerId": uid("vikram.shah@click.dev"),
                                             "startsOn": today.isoformat(), "expiresOn": (today + timedelta(days=400)).isoformat()}, format="json"), 201)
    err(vikram.post(f"{R}/r/exceptions/{x['id']}/to/pending", {}, format="json"), "use_submit", 409)
    err(vikram.post(f"{R}/exceptions/{x['id']}/submit", format="json"), "validation_error", 400)  # longer than the maximum
    ok(vikram.patch(f"{R}/r/exceptions/{x['id']}", {"expiresOn": (today + timedelta(days=30)).isoformat()}, format="json"))
    ok(vikram.post(f"{R}/exceptions/{x['id']}/submit", format="json"))
    exc = GrcException.objects.get(pk=x["id"])
    approve("vikram.shah@click.dev", exc.approval_id, 403)
    approve("sameer.kapoor@click.dev", exc.approval_id)
    exc.refresh_from_db()
    assert exc.status == "approved" and str(exc.approved_by_id) == uid("sameer.kapoor@click.dev")
    GrcException.objects.filter(pk=exc.pk).update(expires_on=today - timedelta(days=1))
    core.sweep(os_seed)
    assert GrcException.objects.get(pk=exc.pk).status == "expired"


def test_policy_versions_publish_through_approval_and_are_acknowledged(os_seed):
    from apps.grc.models import PolicyAck

    ishaan = signed_in("ishaan.bhatt@click.dev")
    p = ok(ishaan.post(f"{R}/r/policies", {"title": "[TEST] Clean desk policy", "kind": "other", "ownerId": uid("ishaan.bhatt@click.dev"),
                                           "reviewOn": (timezone.localdate() + timedelta(days=365)).isoformat(), "audience": "all_employees",
                                           "requiresAck": True}, format="json"), 201)
    err(ishaan.post(f"{R}/policies/{p['id']}/submit", format="json"), "no_version", 409)
    ok(ishaan.post(f"{R}/policies/{p['id']}/version", {"body": "Clear your desk.", "summary": "v1"}, format="json"))
    ok(ishaan.post(f"{R}/policies/{p['id']}/submit", format="json"))
    pol = Policy.objects.get(pk=p["id"])
    approve("ishaan.bhatt@click.dev", pol.approval_id, 403)  # the author doesn't approve
    approve("meghna.kulkarni@click.dev", pol.approval_id)
    pol.refresh_from_db()
    v1 = pol.current_version
    assert pol.status == "published" and v1.version == 1 and v1.status == "approved"
    tara = signed_in("tara.singh@click.dev")
    mine = ok(tara.get(f"{R}/my-policies"))["rows"]
    assert any(row["policyId"] == p["id"] for row in mine)
    ok(tara.post(f"{R}/policies/{p['id']}/acknowledge", format="json"))
    assert PolicyAck.objects.get(version=v1, user_id=uid("tara.singh@click.dev")).acknowledged_at is not None
    # a revision is a new version; v1 is untouched
    ok(ishaan.post(f"{R}/policies/{p['id']}/version", {"body": "Clear your desk and lock your screen.", "summary": "v2"}, format="json"))
    v1.refresh_from_db()
    assert v1.body == "Clear your desk." and Policy.objects.get(pk=p["id"]).status == "revision"


def test_restricted_records_and_incidents_are_need_to_know(os_seed):
    restricted = Risk.objects.get(organization=os_seed, classification="restricted")
    assert signed_in("ishaan.bhatt@click.dev").get(f"{R}/r/risks/{restricted.pk}").status_code == 404
    ok(signed_in("meghna.kulkarni@click.dev").get(f"{R}/r/risks/{restricted.pk}"))
    inc = SecurityIncident.objects.filter(organization=os_seed, classification="restricted", status="investigating").first()
    ok(signed_in("pallavi.shetty@click.dev").get(f"{R}/r/incidents/{inc.pk}"))
    assert signed_in("priya.menon@click.dev").get(f"{R}/r/incidents/{inc.pk}").status_code in (403, 404)
    # anyone can report a suspected incident
    tara = signed_in("tara.singh@click.dev")
    ok(tara.post(f"{R}/r/incidents", {"title": "[TEST] Odd password reset email", "incidentType": "phishing", "detectedAt": timezone.now().isoformat(),
                                      "detectionSource": "Employee report", "severity": "low"}, format="json"), 201)
    assert tara.get(f"{R}/r/incidents").status_code in (403, 404)
    # closing a high incident needs the security lead
    i = SecurityIncident.objects.filter(organization=os_seed, severity="high").exclude(status__in=["closed", "lessons"]).first()
    SecurityIncident.objects.filter(pk=i.pk).update(status="verifying", root_cause="x", recovery="y", privacy_assessment={"outcome": "not_reportable"})
    err(signed_in("pallavi.shetty@click.dev").post(f"{R}/r/incidents/{i.pk}/to/closed", {"reason": "done"}, format="json"), "forbidden", 403)
    ok(signed_in("sameer.kapoor@click.dev").post(f"{R}/r/incidents/{i.pk}/to/closed", {"reason": "done"}, format="json"))


def test_home_heatmap_analytics_settings_nav_and_overdue_escalation(os_seed):
    from apps.grc import core

    meghna = signed_in("meghna.kulkarni@click.dev")
    home = ok(meghna.get(f"{R}/home"))
    assert home["risk"]["high"] + home["risk"]["critical"] >= 3 and home["topRisks"] and "not a certification" in home["note"]
    hm = ok(meghna.get(f"{R}/heatmap"))
    assert hm
    ok(meghna.get(f"{R}/analytics"))
    assert ok(meghna.get(f"{R}/settings"))["canConfigure"] is True
    nav = ok(meghna.get(f"{R}/nav"))
    assert {s["key"] for s in nav["sections"]} >= {"risk", "compliance"}
    tara_nav = ok(signed_in("tara.singh@click.dev").get(f"{R}/nav"))
    assert "risk" not in {s["key"] for s in tara_nav["sections"]}
    # overdue corrective actions escalate step by step; the sweep never closes or approves anything
    before = CorrectiveAction.objects.filter(organization=os_seed, status="overdue").count()
    out = core.sweep(os_seed)
    assert before >= 3 and out["escalated"] >= 1
    assert not CorrectiveAction.objects.filter(organization=os_seed, status="verified", verified_by__isnull=True).exists()

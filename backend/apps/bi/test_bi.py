"""Analytics & BI: one semantic layer read with the reader's access (no access → refused, never zeroed); Click's money
figures stay separate; KPI definitions are governed (duplicates refused, approval with segregation of duties, new versions
preserve history, certification needs a trusted dataset); dashboards and reports are calculated per reader; official
reports need approval and certified KPIs; schedules send links only to people who still have access; data quality raises
an issue that closes only on a passing retest; alerts notify only people who may see the KPI; forecasts, scenarios and
Ask Data label what they are and never claim causation."""

import pytest

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.bi.models import KPI, Dashboard, KPIVersion, MetricAlert, QualityIssue, QualityRule, Report, ReportRun, ReportSchedule, Scenario

A = "/api/v1/os/analytics"
pytestmark = pytest.mark.django_db
CEO, CFO, PMO, HEAD, ANALYST, STEWARD, TARA = ("ananya.rao@click.dev", "priya.menon@click.dev", "kavya.reddy@click.dev", "harsh.vardhan@click.dev",
                                               "riya.chatterjee@click.dev", "mohan.das@click.dev", "tara.singh@click.dev")


def ok(r, code=200):
    assert r.status_code == code, r.content
    return r.json()


def err(r, code, status=None):
    assert r.status_code == (status or r.status_code) and r.json()["error"]["code"] == code, r.content


def uid(email):
    from apps.users.models import User

    return str(User.objects.get(email=email).pk)


def kpi(org, code):
    return KPI.objects.get(organization=org, code=code)


def test_semantic_layer_access_and_financial_separation(os_seed):
    cfo, pmo = signed_in(CFO), signed_in(PMO)
    f = ok(cfo.get(f"{A}/financials?period=year"))
    keys = {m["key"] for m in f["metrics"]}
    assert {"gmv", "click_revenue", "commission", "partner_earnings", "platform_fees"} <= keys
    # GTV and Click revenue are separate measures with separate definitions (never one figure relabelled)
    assert f["explanations"]["gmv"] != f["explanations"]["clickRevenue"]
    assert {m["key"]: m["source"] for m in f["metrics"]}["click_revenue"]
    camel = lambda k: k.split("_")[0] + "".join(w.title() for w in k.split("_")[1:])  # noqa: E731  (response keys are camelCase)
    assert all(camel(m["key"]) in f["explanations"] for m in f["metrics"])
    # PMO director: projects yes, platform money no — refused, not zeroed
    assert ok(pmo.get(f"{A}/kpis/{kpi(os_seed, 'projects-at-risk').pk}/card"))["value"] is not None
    err(pmo.get(f"{A}/kpis/{kpi(os_seed, 'click-revenue').pk}/card"), "not_found", 404)
    ex = ok(pmo.post(f"{A}/explore", {"metrics": ["projects_at_risk"]}, format="json"))
    assert ex["results"][0]["key"] == "projects_at_risk"
    err(pmo.post(f"{A}/explore", {"metrics": ["click_revenue"]}, format="json"), "forbidden", 403)
    a = ok(pmo.post(f"{A}/ask", {"question": "What was Click revenue last month?"}, format="json"))
    assert a["kind"] == "denied"
    # the certified dashboard shows the PMO only what they may see; the rest is withheld, not blanked
    dash = Dashboard.objects.get(organization=os_seed, title="[DEV DATA] Delivery & risk")
    d = ok(pmo.get(f"{A}/dashboards/{dash.pk}/data"))
    assert {t["code"] for t in d["tiles"]} >= {"projects-at-risk"} and "po-commitments" not in {t["code"] for t in d["tiles"]} and d["withheld"] >= 1
    # Ask Data answers with source and never claims a cause
    ans = ok(signed_in(CEO).post(f"{A}/ask", {"question": "Why did GTV change last month?"}, format="json"))
    assert ans["kind"] == "answer" and ans["evidence"][0]["source"]["governed"] and "not why" in ans["explanation"]
    # exports: permission + audit, within the row limit
    r = signed_in(ANALYST).get(f"{A}/explore/export?metrics=orders&period=last_30_days")
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv")
    err(pmo.get(f"{A}/explore/export?metrics=projects_at_risk"), "permission_denied", 403)


def test_kpi_governance_versions_and_certification(os_seed):
    analyst, head, steward = signed_in(ANALYST), signed_in(HEAD), signed_in(STEWARD)
    gtv = kpi(os_seed, "gtv")
    # one calculation, one standard KPI: a second definition of the same metric is refused unless it is a declared variant
    err(analyst.post(f"{A}/r/kpis", {"title": "[TEST] Gross bookings", "code": "test-gross", "metricKey": "gmv", "definition": "x", "formula": "y",
                                     "domain": "finance"}, format="json"), "duplicate_kpi", 409)
    v = ok(analyst.post(f"{A}/r/kpis", {"title": "[TEST] GTV excluding rides", "code": "test-gtv-x", "metricKey": "gmv", "definition": "GTV without rides.",
                                        "formula": "GTV − ride GTV", "domain": "finance", "variantOfId": str(gtv.pk), "variantPurpose": "Marketplace-only view",
                                        "businessOwnerId": uid(CFO), "dataOwnerId": uid(STEWARD)}, format="json"), 201)
    ok(analyst.post(f"{A}/r/kpis/{v['id']}/to/under_review", {}, format="json"))
    sub = ok(analyst.post(f"{A}/kpis/{v['id']}/submit", format="json"))
    signed_in(ANALYST).post(f"/api/v1/os/approvals/{sub['approval']}/approve", {"comment": "mine"}, format="json")  # SoD: submitter can't approve
    assert KPI.objects.get(pk=v["id"]).status == "under_review"
    assert ok(head.post(f"/api/v1/os/approvals/{sub['approval']}/approve", {"comment": "ok"}, format="json"))
    k = KPI.objects.get(pk=v["id"])
    assert k.status == "approved" and k.effective_from and KPIVersion.objects.filter(kpi=k, version=1).exists()
    # approved definitions are not edited in place
    err(analyst.patch(f"{A}/r/kpis/{k.pk}", {"formula": "changed"}, format="json"), "locked", 409)
    # certification needs a dataset that is trusted or certified
    err(head.post(f"{A}/r/kpis/{k.pk}/to/certified", {}, format="json"), "incomplete", 409)  # no dataset yet
    k.dataset = gtv.dataset
    k.save()
    from apps.users.models import User

    gtv.dataset.certification = "draft"
    gtv.dataset.owner, gtv.dataset.steward = User.objects.get(email=CFO), User.objects.get(email=STEWARD)
    gtv.dataset.save()
    err(head.post(f"{A}/r/kpis/{k.pk}/to/certified", {}, format="json"), "dataset_not_certified", 409)
    ok(steward.post(f"{A}/datasets/{gtv.dataset_id}/certify", {"level": "trusted"}, format="json"))
    ok(head.post(f"{A}/r/kpis/{k.pk}/to/certified", {}, format="json"))
    # revising keeps the certified definition as a version and starts a new draft
    err(analyst.post(f"{A}/kpis/{k.pk}/revise", {"reason": ""}, format="json"), "validation_error")
    ok(analyst.post(f"{A}/kpis/{k.pk}/revise", {"reason": "Exclude cancelled rides as well"}, format="json"))
    k.refresh_from_db()
    assert k.version == 2 and k.status == "draft" and KPIVersion.objects.filter(kpi=k, version=1).exists()
    det = ok(analyst.get(f"{A}/r/kpis/{k.pk}"))["extra"]
    assert det["lineage"]["nodes"] and det["impact"]["kpis"]


def test_reports_schedules_quality_alerts_and_planning(os_seed):
    analyst, head, cfo = signed_in(ANALYST), signed_in(HEAD), signed_in(CFO)
    # official reports: approval + certified KPIs only
    r = ok(analyst.post(f"{A}/r/reports", {"title": "[TEST] Regulator pack", "kind": "regulatory", "domain": "finance",
                                           "kpis": [str(kpi(os_seed, "platform-fees").pk)]}, format="json"), 201)
    ok(analyst.post(f"{A}/r/reports/{r['id']}/to/in_review", {}, format="json"))
    err(analyst.post(f"{A}/r/reports/{r['id']}/to/published", {}, format="json"), "approval_required", 409)
    err(analyst.post(f"{A}/reports/{r['id']}/submit", format="json"), "uncertified_kpi", 409)
    # schedules deliver links only to people who can open the report
    ops = Report.objects.get(organization=os_seed, title="[DEV DATA] Weekly operations report")
    s = ReportSchedule.objects.get(report=ops)
    from apps.bi import core

    run = core.run_report(ops, s)
    assert run.recipients_count >= 1 and run.withheld >= 1  # Tara (contributor) has no analytics access
    assert ReportRun.objects.filter(report=ops).exists()
    # data quality: failing rule → issue → resolved → retest passes → closed
    ds = kpi(os_seed, "gtv").dataset
    rule = QualityRule.objects.create(organization=os_seed, number=core.num(os_seed, "bi_rule"), dataset=ds, title="[TEST] Role priority floor", dimension="validity",
                                      check_type="min_value", model="access.Role", field="priority", value="1000", severity="high")
    core.run_quality(os_seed, ds)
    issue = QualityIssue.objects.get(rule=rule)
    assert issue.status == "open" and issue.failed_records > 0
    steward = signed_in(STEWARD)
    err(steward.post(f"{A}/r/issues/{issue.pk}/to/resolved", {}, format="json"), "validation_error")
    ok(steward.post(f"{A}/r/issues/{issue.pk}/to/resolved", {"resolution": "Rule corrected"}, format="json"))
    rule.value = "0"
    rule.save()
    core.run_quality(os_seed, ds)
    issue.refresh_from_db()
    assert issue.status == "closed" and issue.retest_passed
    # alerts: evaluated with the owner's access; triggered notifies the owner
    a = MetricAlert.objects.get(organization=os_seed, title="[DEV DATA] Click revenue below plan")
    a.threshold, a.condition = 10 ** 12, "below"
    a.save()
    res = ok(cfo.post(f"{A}/alerts/{a.pk}/evaluate", format="json"))
    assert res["state"] == "triggered"
    from apps.workspace.models import WorkNotification

    assert WorkNotification.objects.filter(recipient__email=CFO, title__startswith="Analytics alert").exists()
    # scenarios never change records; forecasts are labelled
    sc = Scenario.objects.get(organization=os_seed, title="[DEV DATA] New city launch")
    out = ok(analyst.post(f"{A}/scenarios/{sc.pk}/compute", format="json"))
    assert out["results"] and "no records were changed" in out["note"].lower()
    # settings are validated and audited
    err(head.patch(f"{A}/settings", {"fiscal_year_start_month": 13}, format="json"), "validation_error")
    assert ok(head.patch(f"{A}/settings", {"export_row_limit": 2000}, format="json"))["exportRowLimit"] == 2000
    nav = ok(head.get(f"{A}/nav"))
    assert any(s["key"] == "trust" for s in nav["sections"])

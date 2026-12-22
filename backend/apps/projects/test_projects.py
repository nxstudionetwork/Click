"""Projects: proposal → approval (Finance level only when budgeted above the threshold) → baseline + gates; baselined scope
changes only through change requests; dependency-aware task flow with loop detection; deliverables accepted by someone
other than the producer; confidential projects and budget fields hidden; time approved by someone else; closure needs
more than finished tasks; registers can't be read across by changing an id."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.projects.models import ChangeRequest, Project, Task

P = "/api/v1/os/projects"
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


def approve_all(project_or_cr, *emails):
    for e in emails:
        obj = type(project_or_cr).objects.get(pk=project_or_cr.pk)
        if obj.approval and obj.approval.status == "pending":
            approve(e, obj.approval_id)


def test_proposal_approval_baseline_and_change_control(os_seed):
    nikhil = signed_in("nikhil.jain@click.dev")
    p = ok(nikhil.post(f"{P}/r/projects", {"title": "Pune branch launch", "projectType": "launch"}, format="json"), 201)
    r = nikhil.post(f"{P}/p/{p['id']}/submit", format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "incomplete"  # owner, sponsor, objective, scope, budget, dates, criteria …
    start = timezone.localdate() + timedelta(days=7)
    ok(nikhil.patch(f"{P}/r/projects/{p['id']}", {"businessObjective": "Open Pune", "businessProblem": "No presence in Pune", "sponsorId": uid("ananya.rao@click.dev"), "businessOwnerId": uid("ananya.rao@click.dev"),
                                                 "scopeIn": "Site\nPeople\nLaunch", "successCriteria": "Live by end date", "startsOn": start.isoformat(),
                                                 "endsOn": (start + timedelta(days=60)).isoformat(), "budgetPlanned": "800000"}, format="json"))
    ok(nikhil.post(f"{P}/p/{p['id']}/submit", format="json"))
    proj = Project.objects.get(pk=p["id"])
    assert proj.status == "pending_approval"
    levels = list(proj.approval.policy.levels.values_list("approver_permission", flat=True))
    assert "projects.budget.manage" in levels  # 8 lakh ≥ 5 lakh threshold → Finance review
    approve("nikhil.jain@click.dev", proj.approval_id, 403)  # never your own proposal
    approve_all(proj, "kavya.reddy@click.dev", "anita.desai@click.dev", "kavya.reddy@click.dev", "ananya.rao@click.dev")
    proj.refresh_from_db()
    assert proj.status == "approved" and proj.baselines.count() == 1 and proj.gates.filter(status="passed").count() == 2
    assert proj.budget_approved == 800000
    # baselined: dates change only through a change request
    r = nikhil.patch(f"{P}/r/projects/{p['id']}", {"endsOn": (start + timedelta(days=90)).isoformat()}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "baselined"
    cr = ok(nikhil.post(f"{P}/r/changes", {"projectId": p["id"], "title": "Add kiosk", "reason": "Footfall", "scheduleImpactDays": 14, "budgetImpact": "100000"},
                        format="json"), 201)
    ok(nikhil.post(f"{P}/r/changes/{cr['id']}/to/assessing", format="json"))
    ok(nikhil.post(f"{P}/r/changes/{cr['id']}/to/pending_approval", format="json"))
    c = ChangeRequest.objects.get(pk=cr["id"])
    approve("nikhil.jain@click.dev", c.approval_id, 403)
    approve("anita.desai@click.dev", c.approval_id)
    c.refresh_from_db()
    assert c.status == "approved"
    ok(nikhil.post(f"{P}/r/changes/{cr['id']}/to/implemented", format="json"))
    proj.refresh_from_db()
    assert proj.ends_on == start + timedelta(days=74) and proj.budget_approved == 900000 and proj.baselines.count() == 2


def test_no_budget_proposal_skips_finance(os_seed):
    kavya = signed_in("kavya.reddy@click.dev")
    start = timezone.localdate() + timedelta(days=3)
    p = ok(kavya.post(f"{P}/r/projects", {"title": "Policy refresh", "projectType": "internal", "businessObjective": "Refresh policies", "businessProblem": "Outdated",
                                          "sponsorId": uid("ananya.rao@click.dev"), "businessOwnerId": uid("ananya.rao@click.dev"), "scopeIn": "Policies", "successCriteria": "Published",
                                          "startsOn": start.isoformat(), "endsOn": (start + timedelta(days=20)).isoformat(), "budgetNotApplicable": True}, format="json"), 201)
    ok(kavya.post(f"{P}/p/{p['id']}/submit", format="json"))
    proj = Project.objects.get(pk=p["id"])
    assert proj.approval.policy.key == "projects.proposal_nobudget"
    assert "projects.budget.manage" not in proj.approval.policy.levels.values_list("approver_permission", flat=True)


def test_dependencies_loops_and_deliverable_acceptance(os_seed):
    nikhil, tara = signed_in("nikhil.jain@click.dev"), signed_in("tara.singh@click.dev")
    proj = Project.objects.get(title="Chennai branch launch")
    a = ok(nikhil.post(f"{P}/r/tasks", {"projectId": str(proj.pk), "title": "Wire the store", "assigneeId": uid("tara.singh@click.dev")}, format="json"), 201)
    b = ok(nikhil.post(f"{P}/r/tasks", {"projectId": str(proj.pk), "title": "Install POS", "assigneeId": uid("tara.singh@click.dev")}, format="json"), 201)
    assert a["status"] == "assigned"
    ok(nikhil.post(f"{P}/p/{proj.pk}/dependency", {"predecessorId": a["id"], "successorId": b["id"]}, format="json"))
    r = nikhil.post(f"{P}/p/{proj.pk}/dependency", {"predecessorId": b["id"], "successorId": a["id"]}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "cycle"
    r = tara.post(f"{P}/r/tasks/{b['id']}/to/in_progress", format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "blocked_by_dependency"  # finish-to-start: A must finish first
    ok(tara.post(f"{P}/r/tasks/{a['id']}/to/in_progress", format="json"))
    ok(tara.post(f"{P}/r/tasks/{a['id']}/to/completed", format="json"))
    ok(tara.post(f"{P}/r/tasks/{b['id']}/to/in_progress", format="json"))
    # deliverable: producer can't accept their own work
    d = ok(nikhil.post(f"{P}/r/tasks", {"projectId": str(proj.pk), "title": "Launch plan", "kind": "deliverable", "assigneeId": uid("tara.singh@click.dev"),
                                         "reviewerId": uid("nikhil.jain@click.dev"), "acceptanceCriteria": "Budget included\nTimeline included"}, format="json"), 201)
    ok(tara.post(f"{P}/tasks/{d['id']}/submit", format="json"))
    ok(nikhil.post(f"{P}/tasks/{d['id']}/start_review", format="json"))
    assert tara.post(f"{P}/tasks/{d['id']}/approve", {"criteria": {"0": True, "1": True}}, format="json").status_code == 403
    ok(nikhil.post(f"{P}/tasks/{d['id']}/approve", {"criteria": {"0": True, "1": True}}, format="json"))
    assert Task.objects.get(pk=d["id"]).deliverable_status in ("approved", "accepted")


def test_confidential_budget_visibility_and_id_guessing(os_seed):
    secret = Project.objects.get(title="Acquisition due diligence")
    nikhil, tara, divya = signed_in("nikhil.jain@click.dev"), signed_in("tara.singh@click.dev"), signed_in("divya.patel@click.dev")
    for c in (nikhil, tara, divya):
        assert c.get(f"{P}/p/{secret.pk}").status_code == 404
        assert c.get(f"{P}/r/projects/{secret.pk}").status_code in (403, 404)
    assert signed_in("kavya.reddy@click.dev").get(f"{P}/p/{secret.pk}").status_code == 200
    # contributor: no budget fields in forms, no financials in the workspace
    portal = Project.objects.get(title="Partner self-onboarding portal")
    w = ok(tara.get(f"{P}/p/{portal.pk}"))
    assert "financials" not in w and "budget" not in w["project"] and "budget" not in (w["health"]["reasons"])
    names = [f["name"] for f in ok(tara.get(f"{P}/r/projects/meta"))["fields"]] if tara.get(f"{P}/r/projects/meta").status_code == 200 else []
    assert "budget_planned" not in names
    assert "financials" in ok(signed_in("anita.desai@click.dev").get(f"{P}/p/{portal.pk}"))
    # a person outside the project can't see its tasks by id
    t = portal.tasks.exclude(kind="phase").first()
    assert divya.get(f"{P}/r/tasks/{t.pk}").status_code in (403, 404)


def test_time_rules_and_independent_approval(os_seed):
    tara, kavya = signed_in("tara.singh@click.dev"), signed_in("kavya.reddy@click.dev")
    portal = Project.objects.get(title="Partner self-onboarding portal")
    future = (timezone.localdate() + timedelta(days=2)).isoformat()
    assert tara.post(f"{P}/r/timesheets", {"projectId": str(portal.pk), "workedOn": future, "hours": "4", "description": "x"}, format="json").status_code == 400
    assert tara.post(f"{P}/r/timesheets", {"projectId": str(portal.pk), "workedOn": timezone.localdate().isoformat(), "hours": "30", "description": "x"},
                     format="json").status_code == 400
    other = Project.objects.get(title="Route optimisation pilot")
    if not other.members.filter(user__email="tara.singh@click.dev").exists():
        assert tara.post(f"{P}/r/timesheets", {"projectId": str(other.pk), "workedOn": timezone.localdate().isoformat(), "hours": "2", "description": "x"},
                         format="json").status_code in (400, 403)
    ts = ok(tara.post(f"{P}/r/timesheets", {"projectId": str(portal.pk), "workedOn": timezone.localdate().isoformat(), "hours": "3", "description": "Testing"},
                      format="json"), 201)
    ok(tara.post(f"{P}/r/timesheets/{ts['id']}/to/submitted", format="json"))
    assert tara.post(f"{P}/r/timesheets/{ts['id']}/to/approved", format="json").status_code == 403
    assert ok(kavya.post(f"{P}/r/timesheets/{ts['id']}/to/approved", format="json"))["status"] == "approved"


def test_closure_needs_more_than_finished_tasks_and_risk_becomes_issue(os_seed):
    rahul = signed_in("rahul.verma@click.dev")
    done = Project.objects.get(title="Packaging cost reduction")
    r = rahul.post(f"{P}/p/{done.pk}/closure", format="json")
    assert r.status_code in (403, 409)
    if r.status_code == 409:
        assert r.json()["error"]["code"] == "closure_incomplete"
    nikhil = signed_in("nikhil.jain@click.dev")
    chennai = Project.objects.get(title="Chennai branch launch")
    risk = ok(nikhil.post(f"{P}/r/risks", {"projectId": str(chennai.pk), "title": "Monsoon flooding", "probability": 4, "impact": 4,
                                           "ownerId": uid("nikhil.jain@click.dev")}, format="json"), 201)
    ok(nikhil.post(f"{P}/r/risks/{risk['id']}/to/occurred", {"reason": "Flooded on day 3"}, format="json"))
    assert chennai.issues.filter(from_risk_id=risk["id"]).exists()


def test_views_home_mywork_portfolio_capacity_and_nav(os_seed):
    kavya = signed_in("kavya.reddy@click.dev")
    assert ok(kavya.get(f"{P}/home"))["counts"]["active"] >= 5
    assert len(ok(kavya.get(f"{P}/nav"))["sections"]) >= 5
    port = ok(kavya.get(f"{P}/portfolio"))
    assert port["projects"] and "budget" in port
    assert "load" in ok(kavya.get(f"{P}/capacity"))
    ok(signed_in("tara.singh@click.dev").get(f"{P}/my-work"))
    assert signed_in("divya.patel@click.dev").get(f"{P}/portfolio").status_code == 403
    tpl = ok(kavya.get(f"{P}/r/templates"))["results"][0]
    newp = ok(kavya.post(f"{P}/templates/{tpl['id']}/use", {"title": "From template", "startsOn": timezone.localdate().isoformat()}, format="json"), 201)
    assert Project.objects.get(pk=newp["id"]).tasks.count() > 3
    assert kavya.get(f"{P}/r/projects", {"export": "csv"}).status_code == 200
    from apps.audit.models import AuditEvent

    assert AuditEvent.objects.filter(action="projects.projects.exported").exists()

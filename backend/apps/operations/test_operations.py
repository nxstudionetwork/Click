"""Operations: work lifecycle with control rules, assignment conflicts, partners are not employees, SLA sweep and
escalation, incidents with an independent reviewer, critical exceptions approved by someone else, corrective actions
verified by someone other than the owner, process versioning, capacity and permission boundaries."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.locations.models import Location
from apps.operations import core
from apps.operations.models import ChecklistTemplate, Incident, OpsException, Process, WorkItem

O = "/api/v1/os/operations"
pytestmark = pytest.mark.django_db


def ok(r, code=200):
    assert r.status_code == code, r.content
    return r.json()


def approve(email, approval_id, ok_=200):
    r = signed_in(email).post(f"/api/v1/os/approvals/{approval_id}/approve", {"comment": "ok"}, format="json")
    assert r.status_code == ok_, r.content


def uid(email):
    from apps.users.models import User

    return str(User.objects.get(email=email).pk)


def hub():
    return Location.objects.get(name="Gachibowli Delivery Hub")


def test_work_lifecycle_checklist_conflict_review_and_partner(os_seed):
    sunita, vijay = signed_in("sunita.rao@click.dev"), signed_in("vijay.kumar@click.dev")
    tpl = ChecklistTemplate.objects.get(code="FIELD")
    start = timezone.now() + timedelta(days=2)
    w = ok(sunita.post(f"{O}/work", {"title": "Install shelving", "kind": "work_order", "locationId": str(hub().pk), "priority": "high",
                                     "checklistTemplateId": str(tpl.pk), "assigneeId": uid("vijay.kumar@click.dev"),
                                     "plannedStart": start.isoformat(), "plannedEnd": (start + timedelta(hours=3)).isoformat()}, format="json"), 201)
    assert w["status"] == "assigned" and w["slaState"] == "ok"
    clash = sunita.post(f"{O}/work", {"title": "Overlapping job", "locationId": str(hub().pk), "assigneeId": uid("vijay.kumar@click.dev"),
                                      "plannedStart": (start + timedelta(hours=1)).isoformat(), "plannedEnd": (start + timedelta(hours=2)).isoformat()}, format="json")
    assert clash.status_code == 409 and clash.json()["error"]["code"] == "schedule_conflict"
    ok(vijay.post(f"{O}/work/{w['id']}/status", {"to": "in_progress"}, format="json"))
    r = vijay.post(f"{O}/work/{w['id']}/status", {"to": "pending_review"}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "checklist_incomplete"
    assert vijay.post(f"{O}/work/{w['id']}/checklist", {"key": "signoff", "status": "done"}, format="json").status_code == 400  # signature evidence
    for key in ("arrive", "work", "signoff"):
        ok(vijay.post(f"{O}/work/{w['id']}/checklist", {"key": key, "status": "done", "note": "ok", "evidenceRef": f"doc-{key}"}, format="json"))
    e = ok(vijay.post(f"{O}/work/{w['id']}/evidence", {"kind": "photo", "ref": "img-1", "note": "Shelving installed"}, format="json"), 201)
    assert len(e["sha256"]) == 64
    assert vijay.post(f"{O}/work/{w['id']}/status", {"to": "completed"}, format="json").status_code == 409  # work orders go to review
    ok(vijay.post(f"{O}/work/{w['id']}/status", {"to": "pending_review"}, format="json"))
    assert vijay.post(f"{O}/work/{w['id']}/status", {"to": "completed"}, format="json").status_code == 403  # doer can't review
    done = ok(sunita.post(f"{O}/work/{w['id']}/status", {"to": "completed", "note": "Checked"}, format="json"))
    assert done["status"] == "completed" and done["slaState"] == "met"
    assert ok(sunita.get(f"{O}/work/{w['id']}"))["evidenceIntact"] is True
    # partner assignment: a partner is not an employee
    from apps.relationships.test_relationships import make_partner

    p = make_partner("Field Partner Co")
    pw = ok(sunita.post(f"{O}/work", {"title": "Partner kitchen audit", "locationId": str(hub().pk), "partnerId": str(p.pk)}, format="json"), 201)
    x = WorkItem.objects.get(pk=pw["id"])
    assert x.resource_type == "partner" and x.assignee_id is None
    # field operator sees only own work
    mine = {r["id"] for r in ok(vijay.get(f"{O}/work"))["results"]}
    assert w["id"] in mine and pw["id"] not in mine
    assert signed_in("divya.patel@click.dev").get(f"{O}/work").status_code == 403


def test_sla_sweep_breach_creates_exception_and_escalates(os_seed):
    sunita = signed_in("sunita.rao@click.dev")
    w = ok(sunita.post(f"{O}/work", {"title": "Urgent fix", "locationId": str(hub().pk), "priority": "critical"}, format="json"), 201)
    x = WorkItem.objects.get(pk=w["id"])
    WorkItem.objects.filter(pk=x.pk).update(created_at=timezone.now() - timedelta(hours=10), sla_due=timezone.now() - timedelta(hours=2))
    out = core.sla_sweep(x.organization)
    x.refresh_from_db()
    assert x.sla_state == "breached" and out["breached"] >= 1 and x.escalation_level >= 2
    assert OpsException.objects.filter(work=x, kind="sla_breach").exists()


def test_incident_independent_review_root_cause_and_capa(os_seed):
    sunita, rahul, leela = signed_in("sunita.rao@click.dev"), signed_in("rahul.verma@click.dev"), signed_in("leela.george@click.dev")
    i = ok(sunita.post(f"{O}/incidents", {"title": "Dispatch app down", "category": "system", "severity": "critical", "locationId": str(hub().pk),
                                          "customerImpact": True}, format="json"), 201)
    for to, extra in (("assigned", {"ownerId": uid("sunita.rao@click.dev")}), ("investigating", {}), ("contained", {})):
        ok(sunita.post(f"{O}/incidents/{i['id']}/step", {"to": to, **extra}, format="json"))
    assert sunita.post(f"{O}/incidents/{i['id']}/step", {"to": "resolved"}, format="json").status_code == 400
    ok(sunita.post(f"{O}/incidents/{i['id']}/step", {"to": "resolved", "resolution": "Rolled back release"}, format="json"))
    assert sunita.post(f"{O}/incidents/{i['id']}/step", {"to": "verified"}, format="json").status_code == 403  # owner can't verify a critical incident
    ok(rahul.post(f"{O}/incidents/{i['id']}/step", {"to": "verified"}, format="json"))
    assert rahul.post(f"{O}/incidents/{i['id']}/step", {"to": "closed"}, format="json").status_code == 409  # root cause first
    ok(sunita.post(f"{O}/incidents/{i['id']}/root_cause", {"method": "5_whys", "root": "Release skipped canary", "problem": "App down"}, format="json"))
    ok(rahul.post(f"{O}/incidents/{i['id']}/step", {"to": "closed"}, format="json"))
    assert rahul.post(f"{O}/incidents/{i['id']}/step", {"to": "reviewed"}, format="json").status_code == 409  # needs a corrective action
    c = ok(leela.post(f"{O}/incidents/{i['id']}/capa", {"kind": "preventive", "action": "Mandatory canary stage", "dueOn": str(timezone.localdate() + timedelta(days=7)),
                                                         "ownerId": uid("sunita.rao@click.dev")}, format="json"), 201)
    ok(rahul.post(f"{O}/incidents/{i['id']}/step", {"to": "reviewed"}, format="json"))
    assert Incident.objects.get(pk=i["id"]).reviewer.email == "rahul.verma@click.dev"
    assert sunita.post(f"{O}/capa/{c['id']}/done", {}, format="json").status_code == 400  # evidence required
    ok(sunita.post(f"{O}/capa/{c['id']}/done", {"evidence": "Pipeline config PR #41"}, format="json"))
    assert signed_in("sunita.rao@click.dev").post(f"{O}/capa/{c['id']}/verified", format="json").status_code == 403
    ok(leela.post(f"{O}/capa/{c['id']}/verified", format="json"))


def test_critical_exception_approved_by_someone_else_and_process_versions(os_seed):
    sunita, rahul, leela = signed_in("sunita.rao@click.dev"), signed_in("rahul.verma@click.dev"), signed_in("leela.george@click.dev")
    e = ok(sunita.post(f"{O}/exceptions", {"kind": "capacity", "title": "Hub over capacity", "priority": "critical"}, format="json"), 201)
    r = ok(sunita.post(f"{O}/exceptions/{e['id']}/resolve", {"resolution": "Moved 80 orders to the store"}, format="json"))
    assert r["status"] == "pending_approval"
    approve("sunita.rao@click.dev", r["approvalId"], ok_=403)
    approve("rahul.verma@click.dev", r["approvalId"])
    assert OpsException.objects.get(pk=e["id"]).status == "resolved"
    # process v2 needs a change reason and approval; work keeps the version it used
    p1 = Process.objects.get(code="SERVICE-BOOKING")
    w = ok(sunita.post(f"{O}/work", {"title": "Service visit", "locationId": str(hub().pk), "processId": str(p1.pk)}, format="json"), 201)
    assert leela.post(f"{O}/processes", {"code": "SERVICE-BOOKING", "steps": [{"key": "a", "name": "A"}]}, format="json").status_code == 400
    v2 = ok(leela.post(f"{O}/processes", {"code": "SERVICE-BOOKING", "steps": [{"key": "a", "name": "Validate"}], "changeReason": "Add photo proof"}, format="json"), 201)
    assert v2["version"] == 2 and v2["status"] == "pending_approval"
    from apps.operations.models import Process as P

    approve("rahul.verma@click.dev", str(P.objects.get(pk=v2["id"]).approval_id))
    p1.refresh_from_db()
    assert p1.status == "retired" and P.objects.get(pk=v2["id"]).status == "approved"
    assert WorkItem.objects.get(pk=w["id"]).process_version == 1
    # an unapproved SOP can't be used
    s = ok(leela.post(f"{O}/processes", {"what": "sop", "code": "SOP-OPEN", "steps": ["Unlock"]}, format="json"), 201)
    bad = sunita.post(f"{O}/work", {"title": "Use draft SOP", "sopId": s["id"]}, format="json")
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "sop_not_approved"
    cap = ok(sunita.get(f"{O}/capacity"))["results"]
    assert any(c["state"] in ("warning", "shortage") for c in cap)
    tower = ok(rahul.get(f"{O}/control-tower"))
    assert "sla" in tower and any(b["key"] == "inventory" for b in tower["blocks"])

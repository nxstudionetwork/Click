"""Projects services: who can see a project (scope, membership, confidentiality), proposals with the Click rule (owner,
sponsor, objective, scope, budget model, timeline, success criteria, approver) and explainable prioritization, approval
through the central engine, baselines that are never overwritten, stage gates, change control, dependency-aware task
flow, deliverable acceptance by someone other than the producer, closure that needs more than finished tasks, templates,
cloning without private data, and timesheet approval by someone else."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.workflows import engine
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from . import plan
from .models import (Baseline, ChangeRequest, Dependency, Gate, PEvent, Project, ProjectMember, ProjectTemplate, Task, Timesheet)

SERIES = {"prj_objective": "OBJ-", "prj_initiative": "INI-", "prj_portfolio": "PF-", "prj_program": "PG-", "prj_project": "PRJ-", "prj_task": "TSK-",
          "prj_milestone": "MLS-", "prj_risk": "PRK-", "prj_issue": "ISS-", "prj_decision": "DEC-", "prj_change": "CR-", "prj_requirement": "PRQ-"}
ACTIVE = ("planned", "active", "at_risk", "blocked", "on_hold")
GATES = [
    (1, "Concept", [("problem", "Business problem and objective stated"), ("sponsor", "Sponsor and manager named")]),
    (2, "Business case", [("budget", "Budget / financial model"), ("benefits", "Expected benefits recorded"), ("risks", "Key risks identified")]),
    (3, "Planning", [("baseline", "Approved baseline"), ("wbs", "Work breakdown with milestones"), ("resources", "Team / resources assigned"),
                     ("raid", "Risks, assumptions and constraints logged")]),
    (4, "Execution", [("reporting", "Status reporting running"), ("changes", "Change control in use")]),
    (5, "Launch / delivery", [("testing", "Testing complete"), ("ops", "Operations readiness"), ("support", "Support readiness"), ("security", "Security review"),
                              ("compliance", "Compliance review"), ("docs", "Documentation"), ("approval", "Launch approval")]),
    (6, "Closure", [("closure", "Closure checklist complete")]),
]
CLOSURE = [("deliverables", "Deliverables completed and accepted"), ("tasks", "Outstanding tasks resolved"), ("risks", "Risks closed or transferred"),
           ("issues", "Issues resolved or transferred"), ("documents", "Documents archived"), ("financial", "Financial review done (Finance)"),
           ("procurement", "Procurement closed"), ("assets", "Assets transferred"), ("handover", "Operational handover"), ("customer", "Customer acceptance (customer projects)"),
           ("lessons", "Lessons learned recorded"), ("benefits", "Benefits owner assigned"), ("report", "Final report")]
CRITERIA = {"strategic": "Strategic importance", "customer": "Customer impact", "revenue": "Revenue potential", "cost": "Cost reduction",
            "operational": "Operational impact", "risk_reduction": "Risk reduction", "compliance": "Compliance requirement", "urgency": "Urgency",
            "complexity": "Complexity (higher = harder)", "resource": "Resource requirement (higher = more)"}


def num(org, key):
    return ledger.next_number(org, key)


def ev(obj, kind, summary="", actor=None, from_="", to="", **data):
    PEvent.objects.create(organization_id=obj.organization_id if hasattr(obj, "organization_id") else obj.project.organization_id,
                          record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind, from_status=from_, to_status=to, reason=summary[:500],
                          actor=actor if getattr(actor, "pk", None) else None, data={k: str(v) for k, v in data.items()})


# ---------------------------------------------------------------------------------------------------------------------
# Visibility
# ---------------------------------------------------------------------------------------------------------------------
def member_q(ctx, prefix=""):
    u = ctx.user.pk
    return (Q(**{f"{prefix}members__user_id": u, f"{prefix}members__is_active": True}) | Q(**{f"{prefix}manager_id": u}) | Q(**{f"{prefix}sponsor_id": u})
            | Q(**{f"{prefix}business_owner_id": u}))


def visible_projects(ctx):
    qs = Project.objects.filter(organization=ctx.organization)
    mem = member_q(ctx)
    cond = ((ctx.scope("projects.project.view").q(organization=None, unit="org_unit", owner="manager") or Q(pk__isnull=False)) | mem) if ctx.has("projects.project.view") else mem
    if not ctx.has("projects.confidential.view"):
        cond &= Q(confidential=False) | mem
    return Project.objects.filter(pk__in=qs.filter(cond).values("pk"))


def get_project(ctx, pk) -> Project:
    p = visible_projects(ctx).filter(pk=pk).first()
    if p is None:
        raise DomainError("Not found.", code="not_found", status_code=404)
    return p


def is_external(ctx, p: Project) -> bool:
    """External collaborators see only what is explicitly shared — never budget, internal notes or restricted risks."""
    return not ctx.has("projects.project.view") and p.members.filter(user_id=ctx.user.pk, role="external", is_active=True).exists()


def can_manage(ctx, p: Project) -> bool:
    if p.manager_id == ctx.user.pk:
        return True
    s = ctx.scope("projects.project.edit")
    return not s.is_empty and (s.org_wide or s.covers(unit=p.org_unit_id, owner=p.manager_id))


def require_manage(ctx, p: Project):
    ctx.require("projects.project.edit")
    if not can_manage(ctx, p):
        raise DomainError("Only the project manager or someone who manages this project's area can do that.", code="forbidden", status_code=403)


# ---------------------------------------------------------------------------------------------------------------------
# Proposal, prioritization, approval
# ---------------------------------------------------------------------------------------------------------------------
def score(p: Project) -> dict:
    """Explainable priority: people score each criterion 1–5; configured weights turn it into 0–100. A person sets the priority."""
    w = plan.policy(p.organization).scoring_weights or plan.DEFAULT_WEIGHTS
    parts, total, maxi = [], Decimal(0), Decimal(0)
    for key, weight in w.items():
        s = p.scores.get(key)
        if s is None:
            continue
        s = Decimal(min(max(int(s), 1), 5))
        contrib = Decimal(weight) * (s if weight >= 0 else (6 - s)) / 5
        total += contrib
        maxi += abs(Decimal(weight))
        parts.append({"criterion": key, "label": CRITERIA.get(key, key), "score": int(s), "weight": weight, "points": round(contrib, 1)})
    val = round(total * 100 / maxi, 1) if maxi else None
    return {"score": val, "parts": parts, "band": None if val is None else "critical" if val >= 80 else "high" if val >= 60 else "medium" if val >= 40 else "low",
            "note": "Suggested band only — the priority is set by an authorized person."}


def proposal_gaps(p: Project) -> list[str]:
    gaps = []
    for f, label in (("title", "name"), ("business_problem", "business problem"), ("business_objective", "business objective"), ("sponsor_id", "sponsor"),
                     ("manager_id", "project manager"), ("business_owner_id", "business owner"), ("starts_on", "start date"), ("ends_on", "end date")):
        if not getattr(p, f):
            gaps.append(label)
    if not p.scope_in:
        gaps.append("in-scope items")
    if not p.success_criteria:
        gaps.append("success criteria")
    if not p.budget_not_applicable and not p.budget_planned:
        gaps.append("estimated budget (or mark the budget as not applicable)")
    if p.starts_on and p.ends_on and p.ends_on < p.starts_on:
        gaps.append("an end date after the start date")
    return gaps


def submit(request, ctx, p: Project) -> Project:
    ctx.require("projects.project.create")
    if p.status not in ("draft", "proposed"):
        raise DomainError("Only a draft or proposed project can be sent for approval.", code="invalid_state", status_code=409)
    gaps = proposal_gaps(p)
    if gaps:
        raise DomainError("Complete the proposal first: " + ", ".join(gaps) + ".", code="incomplete", status_code=409, details={"gaps": gaps})
    s = score(p)
    with transaction.atomic():
        p.priority_score = s["score"]
        budgeted = bool(p.budget_planned) and not p.budget_not_applicable  # no budget → no Finance level (separate policy, same hook)
        p.approval = engine.submit(request, "projects.proposal" if budgeted else "projects.proposal_nobudget", title=f"Project {p.number}: {p.title}",
                                   description=p.business_objective[:300], amount=p.budget_planned if budgeted else None, currency=p.currency,
                                   org_unit=p.org_unit, resource_type="projects.project", resource_id=str(p.pk),
                                   metadata={"type": p.project_type, "priority_score": str(s["score"])})
        old = p.status
        p.status = "pending_approval"
        p.save()
        ev(p, "status", "Sent for approval", request.user, old, "pending_approval")
    record(request, "projects.project.submitted", category="approval", module="projects", resource=p, new={"budget": str(p.budget_planned)})
    return p


def make_baseline(p: Project, reason, actor=None, cr=None) -> Baseline:
    tasks = list(p.tasks.exclude(status="cancelled"))
    v = (p.baselines.order_by("-version").values_list("version", flat=True).first() or 0) + 1
    snap = {"starts_on": str(p.starts_on or ""), "ends_on": str(p.ends_on or ""), "budget": str(p.budget_approved), "scope_in": p.scope_in, "scope_out": p.scope_out,
            "tasks": {str(t.pk): {"number": t.number, "start": str(t.starts_on or ""), "due": str(t.due_on or ""), "estimate": str(t.estimate_hours)} for t in tasks}}
    b = Baseline.objects.create(project=p, version=v, snapshot=snap, reason=reason[:300], change_request=cr, created_by=actor)
    for t in tasks:
        t.baseline_start, t.baseline_due, t.in_baseline = t.starts_on, t.due_on, True
    Task.objects.bulk_update(tasks, ["baseline_start", "baseline_due", "in_baseline"])
    return b


def ensure_gates(p: Project):
    for seq, name, reqs in GATES:
        Gate.objects.get_or_create(project=p, sequence=seq, defaults={"name": name, "requirements": [
            {"key": k, "label": lbl, "required": True, "done": False, "evidence": "", "by": None, "at": None} for k, lbl in reqs]})


@on_decision("projects.proposal_nobudget")
@on_decision("projects.proposal")
def _proposal_decided(req, outcome):
    p = Project.objects.filter(pk=req.resource_id).first()
    if p is None or p.status != "pending_approval":
        return
    if outcome == "approved":
        p.status = "approved"
        p.budget_approved = p.budget_planned
        p.save()
        make_baseline(p, "Approved proposal", req.decided_by if hasattr(req, "decided_by") else None)
        ensure_gates(p)
        for g in p.gates.filter(sequence__lte=2):
            g.status, g.decided_at, g.note = "passed", timezone.now(), "Passed with the approved proposal"
            g.save()
        p.stage_gate = 2
        p.save(update_fields=["stage_gate", "updated_at"])
        notify(p.manager, "projects.approved", f"{p.number} approved", body=p.title, link=f"/projects/p/{p.pk}", module="projects")
    else:
        p.status = "draft"
        p.save(update_fields=["status", "updated_at"])
        notify(p.manager or p.created_by, "projects.returned", f"{p.number} not approved", body=f"Outcome: {outcome}", link=f"/projects/p/{p.pk}", module="projects")
    ev(p, "status", f"Approval {outcome}", None, "pending_approval", p.status)


def project_guard(ctx, request, p: Project, to, data):
    """Register guard for project status moves."""
    require_manage(ctx, p)
    pol = plan.policy(p.organization)
    if to == "active":
        if not p.baselines.exists():
            raise DomainError("Set a baseline (approve the proposal) before execution.", code="no_baseline", status_code=409)
        if pol.require_gates and not p.gates.filter(sequence=3, status__in=["passed", "waived"]).exists():
            raise DomainError("The planning gate (3) must pass before execution.", code="gate_required", status_code=409)
        if not p.actual_start:
            p.actual_start = timezone.localdate()
    if to == "completed":
        open_ms = p.tasks.filter(kind="milestone").exclude(status__in=["completed", "cancelled"]).count()
        if open_ms:
            raise DomainError(f"{open_ms} milestones are still open.", code="open_milestones", status_code=409)
        if pol.require_gates and not p.gates.filter(sequence=5, status__in=["passed", "waived"]).exists():
            raise DomainError("The launch / delivery gate (5) must pass first.", code="gate_required", status_code=409)


def project_after(ctx, request, p, from_, to, data):
    if to in ("at_risk", "blocked", "on_hold", "completed"):
        notify(p.sponsor, "projects.status", f"{p.number} is now {to.replace('_', ' ')}", body=data.get("reason", "")[:200], link=f"/projects/p/{p.pk}",
               module="projects")


def request_cancel(request, ctx, p: Project, reason: str) -> Project:
    require_manage(ctx, p)
    if p.status in ("draft", "proposed", "approved", "planned"):
        old, p.status = p.status, "cancelled"
        p.save()
        ev(p, "status", reason, request.user, old, "cancelled")
        return p
    if p.status not in ACTIVE:
        raise DomainError("This project can't be cancelled now.", code="invalid_state", status_code=409)
    if not reason.strip():
        raise DomainError("Give a reason.", code="validation_error", details={"reason": ["Required."]})
    p.approval = engine.submit(request, "projects.closure", title=f"Cancel {p.number}: {p.title}", description=reason[:300], org_unit=p.org_unit,
                               resource_type="projects.project", resource_id=str(p.pk), metadata={"kind": "cancel", "from": p.status})
    p.save(update_fields=["approval", "updated_at"])
    ev(p, "cancel_requested", reason, request.user)
    return p


# ---------------------------------------------------------------------------------------------------------------------
# Closure
# ---------------------------------------------------------------------------------------------------------------------
def closure_check(p: Project) -> list[dict]:
    t = p.tasks.exclude(status="cancelled")
    dl_open = t.filter(kind="deliverable").exclude(deliverable_status="accepted").count()
    open_tasks = t.exclude(kind__in=["phase", "workstream"]).exclude(status="completed").count()
    issues = p.issues.exclude(status__in=["resolved", "verified", "closed"]).filter(transferred_to="").count()
    risks = p.risks.filter(status__in=["open", "mitigating"]).count()
    auto = {"deliverables": (dl_open == 0, f"{dl_open} deliverables not accepted"), "tasks": (open_tasks == 0, f"{open_tasks} tasks still open"),
            "issues": (issues == 0, f"{issues} issues open and not transferred"), "risks": (risks == 0, f"{risks} risks still open"),
            "lessons": (p.lessons.exists(), "No lessons learned yet"), "benefits": (bool(p.benefits_owner_id) or not p.benefits.exists(), "Benefits have no owner"),
            "handover": (bool(p.handover.get("team")) and bool(p.handover.get("transfer_on")) if p.project_type in ("operations", "launch", "expansion", "technology",
                                                                                                                    "software", "process_improvement") else True,
                         "Operational handover not recorded"),
            "customer": (p.account_id is None or not t.filter(kind="deliverable").exclude(deliverable_status="accepted").exists(), "Customer acceptance missing")}
    rows = []
    for key, label in CLOSURE:
        man = p.closure.get(key, {})
        ok, why = auto[key] if key in auto else (bool(man.get("done")), "Not confirmed")
        rows.append({"key": key, "label": label, "ok": ok, "why": None if ok else why, "automatic": key in auto, "note": man.get("note", "")})
    return rows


def request_closure(request, ctx, p: Project) -> Project:
    require_manage(ctx, p)
    if p.status != "completed":
        raise DomainError("Mark the project completed before closure.", code="invalid_state", status_code=409)
    missing = [r["label"] for r in closure_check(p) if not r["ok"]]
    if missing:
        raise DomainError("Closure needs: " + "; ".join(missing) + ".", code="closure_incomplete", status_code=409, details={"missing": missing})
    with transaction.atomic():
        p.approval = engine.submit(request, "projects.closure", title=f"Close {p.number}: {p.title}", description="Closure checklist complete", org_unit=p.org_unit,
                                   resource_type="projects.project", resource_id=str(p.pk), metadata={"kind": "close"})
        p.status = "closure_pending"
        p.save()
        ev(p, "status", "Closure requested", request.user, "completed", "closure_pending")
    return p


@on_decision("projects.closure")
def _closure_decided(req, outcome):
    p = Project.objects.filter(pk=req.resource_id).first()
    if p is None:
        return
    kind = (req.metadata or {}).get("kind")
    if kind == "cancel":
        if outcome == "approved" and p.status in ACTIVE:
            old, p.status = p.status, "cancelled"
            p.save(update_fields=["status", "updated_at"])
            ev(p, "status", "Cancellation approved", None, old, "cancelled")
        return
    if p.status == "closure_pending":
        p.status = "closed" if outcome == "approved" else "completed"
        if outcome == "approved":
            p.actual_end = timezone.localdate()
        p.save()
        ev(p, "status", f"Closure {outcome}", None, "closure_pending", p.status)


# ---------------------------------------------------------------------------------------------------------------------
# Gates
# ---------------------------------------------------------------------------------------------------------------------
def gate_update(request, ctx, p: Project, g: Gate, d: dict) -> Gate:
    require_manage(ctx, p)
    if g.status in ("passed", "waived", "submitted"):
        raise DomainError("This gate is decided or waiting for a decision.", code="locked", status_code=409)
    reqs = g.requirements
    for r in reqs:
        if r["key"] in (d.get("items") or {}):
            item = d["items"][r["key"]]
            r["done"] = bool(item.get("done"))
            r["evidence"] = str(item.get("evidence") or "")[:300]
            r["by"], r["at"] = str(request.user.pk), timezone.now().isoformat()
    g.requirements = reqs
    if d.get("submit"):
        if g.sequence > 1 and not p.gates.filter(sequence=g.sequence - 1, status__in=["passed", "waived"]).exists():
            raise DomainError("The previous gate must pass first.", code="gate_order", status_code=409)
        missing = [r["label"] for r in reqs if r.get("required") and not (r.get("done") and r.get("evidence"))]
        if missing:
            raise DomainError("Each required item needs to be done with evidence: " + ", ".join(missing) + ".", code="gate_incomplete", status_code=409)
        g.approval = engine.submit(request, "projects.gate", title=f"{p.number} gate {g.sequence}: {g.name}", description=p.title, org_unit=p.org_unit,
                                   resource_type="projects.gate", resource_id=str(g.pk))
        g.status = "submitted"
    g.save()
    ev(p, "gate", f"Gate {g.sequence} {'submitted' if d.get('submit') else 'updated'}", request.user)
    return g


@on_decision("projects.gate")
def _gate_decided(req, outcome):
    g = Gate.objects.filter(pk=req.resource_id).select_related("project").first()
    if g is None or g.status != "submitted":
        return
    g.status = "passed" if outcome == "approved" else "rejected" if outcome == "rejected" else "pending"
    g.decided_at = timezone.now()
    g.save()
    if g.status == "passed":
        Project.objects.filter(pk=g.project_id, stage_gate__lt=g.sequence).update(stage_gate=g.sequence)


# ---------------------------------------------------------------------------------------------------------------------
# Change control & baselines
# ---------------------------------------------------------------------------------------------------------------------
def change_guard(ctx, request, cr: ChangeRequest, to, data):
    if to == "pending_approval":
        if not (cr.scope_impact or cr.schedule_impact_days or cr.budget_impact or cr.resource_impact):
            raise DomainError("Assess the impact (scope, schedule, budget or resources) first.", code="impact_required", status_code=409)
        cr.approval = engine.submit(request, "projects.change", title=f"{cr.number}: {cr.title}", description=cr.reason[:300],
                                    amount=abs(cr.budget_impact) if cr.budget_impact else None, org_unit=cr.project.org_unit,
                                    resource_type="projects.change", resource_id=str(cr.pk))
    if to == "implemented":
        p = cr.project
        require_manage(ctx, p)
        p.budget_approved = (p.budget_approved or Decimal(0)) + (cr.budget_impact or Decimal(0))
        if cr.new_end_on:
            p.ends_on = cr.new_end_on
        elif cr.schedule_impact_days and p.ends_on:
            p.ends_on = p.ends_on + timedelta(days=cr.schedule_impact_days)
        p.save()
        Task.objects.filter(project=p, in_baseline=False, change_request__isnull=True).exclude(status="cancelled").filter(
            created_at__gte=cr.created_at).update(change_request=cr)
        make_baseline(p, f"{cr.number}: {cr.title}", request.user, cr)


@on_decision("projects.change")
def _change_decided(req, outcome):
    cr = ChangeRequest.objects.filter(pk=req.resource_id).first()
    if cr and cr.status == "pending_approval":
        cr.status = "approved" if outcome == "approved" else "rejected" if outcome == "rejected" else "assessing"
        cr.save(update_fields=["status", "updated_at"])
        ev(cr, "status", f"Approval {outcome}", None, "pending_approval", cr.status)


# ---------------------------------------------------------------------------------------------------------------------
# Tasks, dependencies, deliverables
# ---------------------------------------------------------------------------------------------------------------------
def can_touch_task(ctx, t: Task) -> bool:
    if ctx.user.pk in (t.assignee_id, t.owner_id) or can_manage(ctx, t.project):
        return True
    s = ctx.scope("projects.task.edit")
    return not s.is_empty and (s.org_wide or bool(s.unit_paths and s.covers(unit=t.project.org_unit_id)))


def blockers(t: Task):
    return [d.predecessor for d in t.predecessor_links.select_related("predecessor").filter(kind__in=["fs", "ss"])
            if (d.kind == "fs" and d.predecessor.status != "completed") or (d.kind == "ss" and d.predecessor.status in ("backlog", "ready", "assigned"))]


def task_guard(ctx, request, t: Task, to, data):
    if not can_touch_task(ctx, t):
        raise DomainError("Only the assignee, owner or project manager can change this task.", code="forbidden", status_code=403)
    if to in ("in_progress", "completed"):
        b = blockers(t)
        if b:
            raise DomainError("Blocked by " + ", ".join(x.number for x in b[:5]) + ".", code="blocked_by_dependency", status_code=409)
    if to == "completed":
        if t.kind == "deliverable" and t.deliverable_status != "accepted":
            raise DomainError("A deliverable is complete only once it is accepted.", code="not_accepted", status_code=409)
        if t.children.exclude(status__in=["completed", "cancelled"]).exists():
            raise DomainError("Finish or cancel its sub-items first.", code="open_children", status_code=409)
        if t.reviewer_id and t.status == "in_review" and ctx.user.pk == t.assignee_id and t.reviewer_id != t.assignee_id:
            raise DomainError("The reviewer completes the review, not the assignee.", code="self_review", status_code=403)
        t.completed_at, t.progress = timezone.now(), 100
    if to == "rework" and t.status == "completed":
        t.reopened_count += 1
        t.completed_at = None
    if to == "assigned" and not t.assignee_id:
        raise DomainError("Choose an assignee first.", code="validation_error", status_code=409)


def task_after(ctx, request, t: Task, from_, to, data):
    if to == "completed" and plan.policy(t.organization).automations.get("dependency_done", True):
        for d in t.successor_links.select_related("successor__assignee"):
            s = d.successor
            if s.assignee_id and not blockers(s):
                notify(s.assignee, "projects.unblocked", f"{s.number} can start", body=f"{t.number} is done", link=f"/projects/p/{s.project_id}?task={s.pk}",
                       module="projects", dedupe_key=f"unblock:{s.pk}")
    if to == "assigned" and t.assignee_id:
        notify(t.assignee, "projects.assigned", f"Assigned: {t.number}", body=t.title, link=f"/projects/p/{t.project_id}?task={t.pk}", module="projects")


def add_dependency(request, ctx, d: dict) -> Dependency:
    ctx.require("projects.task.edit")
    vis = visible_projects(ctx)
    pre = Task.objects.filter(organization=ctx.organization, project__in=vis, pk=d.get("predecessor_id")).first()
    suc = Task.objects.filter(organization=ctx.organization, project__in=vis, pk=d.get("successor_id")).first()
    if not pre or not suc or pre.pk == suc.pk:
        raise DomainError("Choose two different tasks you can see.", code="validation_error")
    if not can_touch_task(ctx, suc):
        raise DomainError("Only the successor's owner or the project manager can add this dependency.", code="forbidden", status_code=403)
    kind = d.get("kind") or "fs"
    if kind not in ("fs", "ss", "ff", "sf"):
        raise DomainError("Unknown dependency type.", code="validation_error")
    seen, stack = set(), [suc.pk]  # would pre become reachable from suc? → loop
    while stack:
        cur = stack.pop()
        if cur == pre.pk:
            raise DomainError("That would create a dependency loop.", code="cycle", status_code=409)
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(Dependency.objects.filter(predecessor_id=cur).values_list("successor_id", flat=True))
    dep, _ = Dependency.objects.update_or_create(predecessor=pre, successor=suc, defaults={"organization": ctx.organization, "kind": kind,
                                                                                         "lag_days": int(d.get("lag_days") or 0), "note": str(d.get("note") or "")[:200]})
    ev(suc, "dependency", f"Depends on {pre.number} ({kind.upper()})", request.user)
    return dep


def deliverable(request, ctx, t: Task, action: str, d: dict) -> Task:
    """draft → submitted → under_review → approved / changes_requested → accepted. The producer never reviews or accepts their own deliverable."""
    if t.kind != "deliverable":
        raise DomainError("Only deliverables have an acceptance flow.", code="invalid", status_code=409)
    p, uid = t.project, ctx.user.pk
    producer = {t.assignee_id or t.owner_id} - {None}  # who made it; an owner reviewing someone else's work is a reviewer, not the producer
    st = t.deliverable_status or "draft"
    if action == "submit":
        if st not in ("draft", "changes_requested") or uid not in producer | {p.manager_id}:
            raise DomainError("Only the producer can submit a draft or reworked deliverable.", code="forbidden", status_code=403)
        if not t.acceptance_criteria:
            raise DomainError("Add acceptance criteria first.", code="no_criteria", status_code=409)
        t.deliverable_status = "submitted"
        if t.reviewer_id:
            notify(t.reviewer, "projects.review", f"Review {t.number}", body=t.title, link=f"/projects/p/{p.pk}?task={t.pk}", module="projects")
    elif action in ("start_review", "approve", "request_changes"):
        if uid in producer or (t.reviewer_id and uid != t.reviewer_id and not can_manage(ctx, p)):
            raise DomainError("The reviewer (not the producer) reviews a deliverable.", code="self_review", status_code=403)
        if action == "start_review" and st == "submitted":
            t.deliverable_status = "under_review"
        elif action == "approve" and st == "under_review":
            crit = d.get("criteria") or {}
            st_map = dict(t.criteria_status or {})
            for i in range(len(t.acceptance_criteria)):
                if str(i) in crit:
                    st_map[str(i)] = {"met": bool(crit[str(i)]), "by": str(uid), "at": timezone.now().isoformat()}
            t.criteria_status = st_map
            if not all(st_map.get(str(i), {}).get("met") for i in range(len(t.acceptance_criteria))):
                raise DomainError("Every acceptance criterion must be met to approve.", code="criteria_unmet", status_code=409)
            t.deliverable_status = "approved"
        elif action == "request_changes" and st == "under_review":
            if not str(d.get("reason") or "").strip():
                raise DomainError("Say what needs to change.", code="validation_error", details={"reason": ["Required."]})
            t.deliverable_status, t.status = "changes_requested", "rework"
        else:
            raise DomainError("Not possible in the current state.", code="invalid_transition", status_code=409)
    elif action == "accept":
        if st != "approved":
            raise DomainError("Only an approved deliverable can be accepted.", code="invalid_transition", status_code=409)
        if uid in producer or uid not in (p.business_owner_id, p.sponsor_id, p.manager_id):
            raise DomainError("The business owner, sponsor or project manager (not the producer) accepts deliverables.", code="forbidden", status_code=403)
        t.deliverable_status, t.accepted_by, t.accepted_at = "accepted", ctx.user, timezone.now()
    else:
        raise DomainError("Unknown action.", code="validation_error")
    t.save()
    ev(t, "deliverable", f"{action.replace('_', ' ')} · {d.get('reason') or ''}", request.user, st, t.deliverable_status)
    record(request, f"projects.deliverable.{action}", category="approval" if action in ("approve", "accept") else "data", module="projects", resource=t,
           new={"deliverable_status": t.deliverable_status})
    return t


# ---------------------------------------------------------------------------------------------------------------------
# Templates & cloning
# ---------------------------------------------------------------------------------------------------------------------
def _new_task(p, kind, title, start, dur, parent=None, **kw):
    t = Task.objects.create(organization=p.organization, project=p, parent=parent, kind=kind, title=title[:200],
                            number=num(p.organization, "prj_milestone" if kind == "milestone" else "prj_task"), starts_on=start,
                            due_on=start + timedelta(days=dur) if start else None, **kw)
    if kind == "deliverable":
        t.deliverable_status = "draft"
        t.save(update_fields=["deliverable_status"])
    return t


def instantiate(request, ctx, tpl: ProjectTemplate, d: dict) -> Project:
    ctx.require("projects.project.create")
    from apps.access.registers import clean, F

    start = clean(ctx, F("starts_on", "Start", "date", required=True), d.get("starts_on"))
    with transaction.atomic():
        p = Project.objects.create(organization=ctx.organization, number=num(ctx.organization, "prj_project"), title=str(d.get("title") or tpl.name)[:200],
                                   project_type=tpl.project_type or "internal", starts_on=start, template=tpl, manager=request.user, created_by=request.user,
                                   org_unit=ctx.employee.org_unit if ctx.employee else None, business_objective=tpl.description[:2000])
        ProjectMember.objects.create(project=p, user=request.user, role="manager")
        end = start
        for i, ph in enumerate(tpl.phases):
            phase = _new_task(p, "phase", ph["name"], None, 0, sort=i * 100)
            for j, tk in enumerate(ph.get("tasks", [])):
                s = start + timedelta(days=int(tk.get("offset_days", 0)))
                t = _new_task(p, tk.get("kind", "task"), tk["title"], s, int(tk.get("duration_days", 1)), parent=phase, sort=i * 100 + j + 1,
                              related_type=tk.get("module", ""), link=tk.get("link", ""), description=tk.get("note", ""))
                end = max(end, t.due_on or s)
        p.ends_on = end
        p.save(update_fields=["ends_on"])
        from .models import ProjectRisk

        for r in tpl.risks:
            ProjectRisk.objects.create(organization=p.organization, project=p, number=num(p.organization, "prj_risk"), title=r["title"][:200],
                                       category=r.get("category", "schedule"), probability=r.get("probability", 3), impact=r.get("impact", 3),
                                       score=r.get("probability", 3) * r.get("impact", 3))
        ev(p, "created", f"From template {tpl.code} v{tpl.version}", request.user)
    record(request, "projects.project.created", category="data", module="projects", resource=p, new={"template": tpl.code})
    return p


def clone(request, ctx, src: Project, d: dict) -> Project:
    """Structure only: no comments, actuals, timesheets, customer data or completed status; dates shift to the new start."""
    ctx.require("projects.project.create")
    from apps.access.registers import clean, F

    start = clean(ctx, F("starts_on", "Start", "date", required=True), d.get("starts_on"))
    shift = (start - src.starts_on) if src.starts_on else timedelta(0)
    with transaction.atomic():
        p = Project.objects.create(organization=ctx.organization, number=num(ctx.organization, "prj_project"), title=str(d.get("title") or f"{src.title} (copy)")[:200],
                                   project_type=src.project_type, program=src.program, portfolio=src.portfolio, business_problem=src.business_problem,
                                   business_objective=src.business_objective, scope_in=src.scope_in, scope_out=src.scope_out, success_criteria=src.success_criteria,
                                   starts_on=start, ends_on=(src.ends_on + shift) if src.ends_on else None, manager=request.user, created_by=request.user,
                                   org_unit=src.org_unit, cloned_from=src, budget_planned=src.budget_planned, budget_not_applicable=src.budget_not_applicable)
        ProjectMember.objects.create(project=p, user=request.user, role="manager")
        idmap = {}
        for t in src.tasks.order_by("parent_id", "sort"):
            if t.parent_id is not None and t.parent_id not in idmap:
                continue
            n = Task.objects.create(organization=p.organization, project=p, parent_id=idmap.get(t.parent_id), kind=t.kind, title=t.title, description=t.description,
                                    number=num(p.organization, "prj_milestone" if t.kind == "milestone" else "prj_task"), priority=t.priority,
                                    starts_on=(t.starts_on + shift) if t.starts_on else None, due_on=(t.due_on + shift) if t.due_on else None,
                                    estimate_hours=t.estimate_hours, weight=t.weight, checklist=[{**c, "done": False} for c in t.checklist],
                                    acceptance_criteria=list(t.acceptance_criteria),
                                    deliverable_status="draft" if t.kind == "deliverable" else "", sort=t.sort)
            idmap[t.pk] = n.pk
        for dep in Dependency.objects.filter(predecessor__project=src, successor__project=src):
            if dep.predecessor_id in idmap and dep.successor_id in idmap:
                Dependency.objects.create(organization=p.organization, predecessor_id=idmap[dep.predecessor_id], successor_id=idmap[dep.successor_id],
                                          kind=dep.kind, lag_days=dep.lag_days)
        ev(p, "created", f"Cloned from {src.number}", request.user)
    return p


# ---------------------------------------------------------------------------------------------------------------------
# Timesheets
# ---------------------------------------------------------------------------------------------------------------------
def timesheet_guard(ctx, request, ts: Timesheet, to, data):
    if to == "submitted" and ts.user_id != ctx.user.pk:
        raise DomainError("Only the person who worked submits their time.", code="forbidden", status_code=403)
    if to in ("approved", "rejected"):
        if ts.user_id == ctx.user.pk:
            raise DomainError("You can't approve your own time.", code="self_approval", status_code=403)
        if not (can_manage(ctx, ts.project) or ctx.scope("projects.timesheet.approve").covers(unit=ts.project.org_unit_id, owner=ts.user_id)):
            raise DomainError("Only the project manager or the person's manager approves this time.", code="forbidden", status_code=403)
        ts.decided_by, ts.decided_at = ctx.user, timezone.now()
    if to == "draft" and ts.user_id != ctx.user.pk:
        raise DomainError("Only the owner can reopen their entry.", code="forbidden", status_code=403)

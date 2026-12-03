"""Project registers (see apps.access.registers): every list, form and status flow the Projects workspace offers, with
visibility by scope + membership + confidentiality and the module's rules as guards."""

from __future__ import annotations

from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.access.registers import F, Kind, Registry
from apps.core.api.exceptions import DomainError
from apps.workspace.notify import notify

from . import core, plan
from .models import (Benefit, ChangeRequest, Decision, Initiative, Lesson, Meeting, Objective, PEvent, Portfolio, Program, Project, ProjectIssue,
                     ProjectMember, ProjectRisk, ProjectTemplate, RaidNote, Requirement, ResourceRequest, StatusReport, Task, Timesheet)


def _n(u):
    return (u.full_name or u.email) if u else None


def ch(model, name):
    return model._meta.get_field(name).choices


def org(model):
    return lambda ctx: model.objects.filter(organization=ctx.organization)


def vis_projects(ctx):
    return core.visible_projects(ctx).exclude(status__in=["archived"])


def in_projects(ctx, qs):
    return qs.filter(project__in=core.visible_projects(ctx))


def tasks_visible(ctx, qs):
    qs = qs.filter(project__in=core.visible_projects(ctx))
    if not ctx.has("projects.project.view"):  # external collaborators: only what is explicitly shared
        ext = ProjectMember.objects.filter(user_id=ctx.user.pk, role="external", is_active=True).values("project_id")
        qs = qs.filter(~Q(project__in=ext) | Q(shared_external=True))
    return qs


def project_of(ctx, data, manage=False):
    p = core.visible_projects(ctx).filter(pk=data.get("project_id")).first() if data.get("project_id") else None
    if p is None:
        raise DomainError("Choose a project you can see.", code="validation_error", details={"project_id": ["Required."]})
    if p.status in ("closed", "archived", "cancelled"):
        raise DomainError("This project is closed.", code="closed", status_code=409)
    if manage:
        core.require_manage(ctx, p)
    return p


PROJ_FK = F("project_id", "Project", "fk", required=True, options=vis_projects, label_of=lambda p: f"{p.number} · {p.title}", edit=False)
USERF = lambda name, label, **kw: F(name, label, "user", **kw)  # noqa: E731


def _ev(obj, kind, from_, to, actor, reason):
    oid = getattr(obj, "organization_id", None) or obj.project.organization_id
    PEvent.objects.create(organization_id=oid, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind, from_status=from_ or "", to_status=to or "",
                          reason=reason or "", actor=actor if getattr(actor, "pk", None) else None)


# --- projects ---------------------------------------------------------------------------------------------------------
def _project_defaults(ctx, request, data):
    out = {"created_by": request.user}
    if not data.get("manager_id"):
        out["manager"] = request.user
    if not data.get("org_unit_id") and ctx.employee:
        out["org_unit"] = ctx.employee.org_unit
    return out


def _project_created(ctx, request, p, data):
    if p.manager_id:
        ProjectMember.objects.get_or_create(project=p, user_id=p.manager_id, role="manager")
    if p.scores:
        s = core.score(p)
        p.priority_score = s["score"]
        p.save(update_fields=["priority_score"])


def _project_edited(ctx, request, p, data, changed):
    if p.baselines.exists() and set(changed) & {"scope_in", "scope_out", "ends_on", "starts_on", "budget_planned"}:
        raise DomainError("Scope, dates and budget are baselined — raise a change request instead.", code="baselined", status_code=409)
    if "manager_id" in changed and p.manager_id:
        ProjectMember.objects.get_or_create(project=p, user_id=p.manager_id, role="manager")


PROJECT_FLOW = {"draft": ["proposed"], "proposed": ["draft"], "approved": ["planned"], "planned": ["active", "on_hold"],
                "active": ["on_hold", "at_risk", "blocked", "completed"], "at_risk": ["active", "blocked", "on_hold", "completed"], "blocked": ["active", "at_risk", "on_hold"],
                "on_hold": ["active"], "completed": ["active"], "closed": ["archived"], "cancelled": ["archived"]}

PROJECTS = Kind(
    "projects", "Projects", Project, "projects.project.view", "projects.project.edit", create_perm="projects.project.create", series="prj_project",
    desc="Every project names an owner, sponsor, business objective, scope, budget model, timeline, deliverables, success criteria and its approver.",
    fields=[F("title", "Project name", required=True, half=False), F("project_type", "Type", "select", options=ch(Project, "project_type")),
            F("priority", "Priority", "select", options=ch(Project, "priority"), hint="Set by an authorized person; the score only suggests."),
            F("program_id", "Program", "fk", options=org(Program), label_of=lambda x: f"{x.number} · {x.title}"),
            F("portfolio_id", "Portfolio", "fk", options=org(Portfolio), label_of=lambda x: f"{x.number} · {x.title}"),
            F("initiative_id", "Initiative", "fk", options=org(Initiative), label_of=lambda x: f"{x.number} · {x.title}"),
            F("objective_id", "Objective", "fk", options=org(Objective), label_of=lambda x: f"{x.number} · {x.title}"),
            F("business_problem", "Business problem", "textarea", half=False), F("business_objective", "Business objective", "textarea", half=False),
            F("expected_outcome", "Expected outcome", "textarea"), F("strategic_alignment", "Strategic alignment", "textarea"),
            USERF("sponsor_id", "Executive sponsor"), USERF("manager_id", "Project manager"), USERF("business_owner_id", "Business owner"),
            USERF("benefits_owner_id", "Benefits owner"),
            F("org_unit_id", "Organization unit", "fk", options=lambda ctx: __import__("apps.organization.models", fromlist=["OrgUnit"]).OrgUnit.objects.filter(
                organization=ctx.organization), label_of=lambda u: u.name),
            F("location_id", "Location (Locations & Branches)", "fk", options=lambda ctx: __import__("apps.locations.models", fromlist=["Location"]).Location.objects.filter(
                organization=ctx.organization), label_of=lambda x: f"{x.code} · {x.name}"),
            F("relationship_id", "Partner / supplier / contractor", "fk", options=lambda ctx: __import__("apps.relationships.models", fromlist=["Relationship"]
                                                                                                          ).Relationship.objects.filter(organization=ctx.organization)
              .select_related("external"), label_of=lambda r: f"{r.external.legal_name} ({r.get_kind_display()})"),
            F("account_id", "Customer account (customer projects)", "fk", options=lambda ctx: __import__("apps.sales.models", fromlist=["Account"]).Account.objects.filter(
                organization=ctx.organization).select_related("external"), label_of=lambda a: a.external.legal_name),
            F("scope_in", "In scope", "list", half=False), F("scope_out", "Out of scope", "list", half=False),
            F("success_criteria", "Success criteria", "list", half=False), F("governance", "Governance", "textarea"),
            F("starts_on", "Planned start", "date"), F("ends_on", "Planned end", "date"),
            F("budget_not_applicable", "No budget / financial model applies", "checkbox", sensitive="projects.budget.view"),
            F("budget_planned", "Estimated budget (₹)", "money", sensitive="projects.budget.view"),
            F("forecast", "Forecast at completion (₹)", "money", create=False, sensitive="projects.budget.manage"),
            F("committed_ref", "Committed (reference)", "money", create=False, sensitive="projects.budget.manage"),
            F("cost_center_id", "Finance cost center (actuals)", "fk", sensitive="projects.budget.manage", options=lambda ctx: __import__(
                "apps.finance.models", fromlist=["CostCenter"]).CostCenter.objects.filter(organization=ctx.organization), label_of=lambda c: f"{c.code} · {c.name}"),
            F("scores", "Prioritization scores", "json", create=False, hint='{"strategic": 4, "customer": 3, …} — each 1–5'),
            F("progress_model", "Progress model", "select", options=ch(Project, "progress_model")), F("manual_progress", "Manual progress %", "int"),
            F("health_override", "Manager's health assessment", "select", options=ch(Project, "health_override"), create=False),
            F("health_note", "Assessment note", create=False), F("confidential", "Confidential (members only)", "checkbox", sensitive="projects.confidential.view")],
    columns=[("type", "Type", lambda p: p.get_project_type_display()), ("manager", "Manager", lambda p: _n(p.manager)),
             ("priority", "Priority", lambda p: p.get_priority_display()), ("health", "Health", lambda p: (p.health or {}).get("overall", "—")),
             ("end", "Planned end", lambda p: p.ends_on.isoformat() if p.ends_on else None)],
    statuses=PROJECT_FLOW, reason_on=("on_hold", "at_risk", "blocked", "active"), guard=core.project_guard, after=core.project_after,
    visible=lambda ctx, qs: qs.filter(pk__in=core.visible_projects(ctx).values("pk")), defaults=_project_defaults, on_create=_project_created,
    on_edit=_project_edited, can_edit=lambda ctx, p: core.can_manage(ctx, p) and p.status not in ("closed", "archived", "cancelled", "pending_approval",
                                                                                                 "closure_pending"),
    search=("title", "business_objective"), filters=("status", "project_type", "priority", "program_id", "portfolio_id"), related=("manager",), event=_ev)


# --- strategy ---------------------------------------------------------------------------------------------------------
def _strat(key, label, model, series, fields, flow, columns):
    return Kind(key, label, model, "projects.portfolio.view", "projects.portfolio.manage", series=series, fields=fields, statuses=flow, columns=columns, event=_ev,
                search=("title", "description"))


OBJECTIVES = _strat("objectives", "Objectives", Objective, "prj_objective", [
    F("title", "Objective", required=True, half=False), F("description", "Description", "textarea", half=False), F("measure", "Measure (KPI)", required=True),
    F("unit", "Unit"), F("baseline", "Baseline", "number"), F("target", "Target", "number", required=True), F("due_on", "By", "date"), USERF("owner_id", "Owner", required=True)],
    {"draft": ["active", "retired"], "active": ["achieved", "missed", "retired"]},
    [("measure", "Measure", lambda o: o.measure), ("target", "Target", lambda o: f"{o.target} {o.unit}".strip() if o.target is not None else None),
     ("owner", "Owner", lambda o: _n(o.owner)), ("projects", "Projects", lambda o: o.projects.count())])
INITIATIVES = _strat("initiatives", "Initiatives", Initiative, "prj_initiative", [
    F("title", "Initiative", required=True, half=False), F("description", "Description", "textarea", half=False),
    F("objectives", "Supports objectives", "multiselect", options=lambda ctx: [(str(o.pk), f"{o.number} · {o.title}") for o in Objective.objects.filter(
        organization=ctx.organization)]), USERF("owner_id", "Owner"), USERF("sponsor_id", "Sponsor"), F("starts_on", "Starts", "date"), F("ends_on", "Ends", "date")],
    {"proposed": ["active", "cancelled"], "active": ["completed", "cancelled"]},
    [("owner", "Owner", lambda o: _n(o.owner)), ("programs", "Programs", lambda o: o.programs.count()), ("projects", "Projects", lambda o: o.projects.count())])
PORTFOLIOS = _strat("portfolios", "Portfolios", Portfolio, "prj_portfolio", [
    F("title", "Portfolio", required=True), F("theme", "Theme"), F("description", "Description", "textarea", half=False), USERF("manager_id", "Portfolio manager"),
    F("initiative_id", "Initiative", "fk", options=org(Initiative), label_of=lambda x: f"{x.number} · {x.title}")],
    {"active": ["retired"], "retired": ["active"]},
    [("manager", "Manager", lambda o: _n(o.manager)), ("programs", "Programs", lambda o: o.programs.count()), ("projects", "Projects", lambda o: o.projects.count())])
PROGRAMS = _strat("programs", "Programs", Program, "prj_program", [
    F("title", "Program", required=True), F("portfolio_id", "Portfolio", "fk", options=org(Portfolio), label_of=lambda x: f"{x.number} · {x.title}"),
    F("initiative_id", "Initiative", "fk", options=org(Initiative), label_of=lambda x: f"{x.number} · {x.title}"),
    F("description", "Description", "textarea", half=False), USERF("manager_id", "Program manager"), USERF("sponsor_id", "Sponsor"),
    F("benefits", "Expected benefits", "textarea", half=False)],
    {"planned": ["active", "cancelled"], "active": ["on_hold", "completed", "cancelled"], "on_hold": ["active", "cancelled"]},
    [("portfolio", "Portfolio", lambda o: o.portfolio.title if o.portfolio_id else None), ("manager", "Manager", lambda o: _n(o.manager)),
     ("projects", "Projects", lambda o: o.projects.count())])


# --- WBS / tasks ------------------------------------------------------------------------------------------------------
def _task_defaults(ctx, request, data):
    p = project_of(ctx, data)
    if not (core.can_manage(ctx, p) or p.members.filter(user_id=ctx.user.pk, is_active=True).exclude(role__in=["external", "observer"]).exists()):
        raise DomainError("Only the project team can add work to this project.", code="forbidden", status_code=403)
    if data.get("parent_id") and not Task.objects.filter(pk=data["parent_id"], project=p).exists():
        raise DomainError("The parent must be in the same project.", code="validation_error", details={"parent_id": ["Same project only."]})
    kind = data.get("kind") or "task"
    out = {"number": core.num(ctx.organization, "prj_milestone" if kind == "milestone" else "prj_task"),
           "deliverable_status": "draft" if kind == "deliverable" else ""}
    if not data.get("owner_id"):
        out["owner"] = request.user
    return out


def _task_created(ctx, request, t, data):
    if t.assignee_id and t.status == "backlog":
        t.status = "assigned"
        t.save(update_fields=["status"])
        core.task_after(ctx, request, t, "backlog", "assigned", {})


def _task_edited(ctx, request, t, data, changed):
    if t.estimate_hours < 0 or t.actual_hours < 0 or t.progress > 100:
        raise DomainError("Hours can't be negative and progress is 0–100.", code="validation_error")
    if t.starts_on and t.due_on and t.due_on < t.starts_on:
        raise DomainError("The due date is before the start.", code="validation_error", details={"due_on": ["Before start."]})
    if "due_on" in changed:
        core.ev(t, "rescheduled", f"Due {changed['due_on']['from']} → {changed['due_on']['to']}", request.user)


TASK_FLOW = {"backlog": ["ready", "assigned", "cancelled"], "ready": ["assigned", "in_progress", "blocked", "cancelled"],
             "assigned": ["in_progress", "blocked", "ready", "cancelled"], "in_progress": ["in_review", "blocked", "completed", "cancelled"],
             "blocked": ["ready", "in_progress"], "in_review": ["completed", "rework"], "rework": ["in_progress"], "completed": ["rework"], "cancelled": ["backlog"]}

TASKS = Kind(
    "tasks", "Work items", Task, "projects.task.view", "projects.task.edit", create_perm="projects.task.create",
    fields=[PROJ_FK, F("parent_id", "Part of (phase / workstream / deliverable)", "fk", options=lambda ctx: Task.objects.filter(
                project__in=core.visible_projects(ctx), kind__in=["phase", "workstream", "deliverable", "milestone", "task"]).select_related("project")[:500],
                label_of=lambda t: f"{t.project.number} · {t.number} {t.title}"),
            F("kind", "Type", "select", options=ch(Task, "kind")), F("title", "Title", required=True, half=False), F("description", "Description", "textarea", half=False),
            USERF("owner_id", "Owner"), USERF("assignee_id", "Assignee"), USERF("reviewer_id", "Reviewer"), F("priority", "Priority", "select", options=ch(Task, "priority")),
            F("starts_on", "Start", "date"), F("due_on", "Due", "date"), F("estimate_hours", "Estimate (h)", "number"), F("actual_hours", "Actual (h)", "number", create=False),
            F("progress", "Progress %", "int", create=False), F("weight", "Weight", "number"), F("labels", "Labels", "list"),
            F("acceptance_criteria", "Acceptance criteria (deliverables)", "list", half=False),
            F("related_label", "Related record (other module)"), F("link", "Link to related record"),
            F("shared_external", "Share with external collaborators", "checkbox")],
    columns=[("project", "Project", lambda t: t.project.number), ("kind", "Type", lambda t: t.get_kind_display()), ("assignee", "Assignee", lambda t: _n(t.assignee)),
             ("due", "Due", lambda t: t.due_on.isoformat() if t.due_on else None),
             ("deliverable", "Acceptance", lambda t: t.get_deliverable_status_display() if t.deliverable_status else None)],
    statuses=TASK_FLOW, reason_on=("blocked", "rework", "cancelled"), status_perm={}, guard=core.task_guard, after=core.task_after,
    visible=tasks_visible, defaults=_task_defaults, on_create=_task_created, on_edit=_task_edited,
    can_edit=lambda ctx, t: core.can_touch_task(ctx, t) and t.status not in ("completed", "cancelled"),
    search=("title", "description"), filters=("status", "kind", "priority", "assignee_id", "project_id"), related=("project", "assignee"), event=_ev,
    ordering=("project__number", "sort", "due_on"))


# --- RAID ---------------------------------------------------------------------------------------------------------------
def _risk_score(ctx, request, r, *rest):
    if not (1 <= r.probability <= 5 and 1 <= r.impact <= 5):
        raise DomainError("Probability and impact are 1–5.", code="validation_error")
    r.score = r.probability * r.impact
    r.save(update_fields=["score"])
    if r.score >= 15 and not r.escalated:
        r.escalated = True
        r.save(update_fields=["escalated"])
        notify(r.project.sponsor or r.project.manager, "projects.risk", f"High project risk: {r.number}", body=r.title, link=f"/projects/p/{r.project_id}?tab=raid",
               module="projects", priority="high")


def _risk_after(ctx, request, r, from_, to, data):
    if to == "occurred":  # a risk that happens becomes an issue — the register keeps both, linked
        i = ProjectIssue.objects.create(organization=r.organization, project=r.project, number=core.num(r.organization, "prj_issue"), title=r.title,
                                        description=f"Risk {r.number} occurred. {data.get('reason', '')}", severity="high" if r.score >= 15 else "medium",
                                        owner=r.owner, from_risk=r)
        core.ev(i, "created", f"From risk {r.number}", request.user)


def _issue_guard(ctx, request, i, to, data):
    if to == "resolved" and not (i.resolution or str(data.get("reason") or "").strip()):
        raise DomainError("Describe the resolution.", code="validation_error", details={"reason": ["Required."]})
    if to == "resolved" and not i.resolution:
        i.resolution = str(data.get("reason"))[:2000]
    if to == "verified":
        if ctx.user.pk == i.owner_id:
            raise DomainError("Someone other than the issue owner verifies the resolution.", code="self_verification", status_code=403)
        i.verified_by = ctx.user


def _raid(key, label, model, series, fields, flow, columns, **kw):
    return Kind(key, label, model, "projects.raid.view", "projects.raid.manage", series=series, fields=[PROJ_FK, *fields], statuses=flow, columns=[
        ("project", "Project", lambda o: o.project.number if o.project_id else None), *columns], visible=in_projects,
        defaults=lambda ctx, request, data: (project_of(ctx, data), {})[1], related=("project",), event=_ev, filters=("status", "project_id"),
        search=("title",), **kw)


RISKS = _raid("risks", "Project risks", ProjectRisk, "prj_risk", [
    F("title", "Risk (what may happen)", required=True, half=False), F("description", "Description", "textarea", half=False),
    F("category", "Category", "select", options=ch(ProjectRisk, "category")), F("probability", "Probability (1–5)", "int", required=True),
    F("impact", "Impact (1–5)", "int", required=True), USERF("owner_id", "Owner", required=True), F("mitigation", "Mitigation", "textarea"),
    F("contingency", "Contingency", "textarea"), F("trigger", "Trigger"), F("due_on", "Review by", "date")],
    {"open": ["mitigating", "occurred", "closed"], "mitigating": ["open", "occurred", "closed"], "occurred": ["closed"], "closed": ["open"]},
    [("score", "Score", lambda r: r.score), ("owner", "Owner", lambda r: _n(r.owner)), ("category", "Category", lambda r: r.get_category_display())],
    reason_on=("occurred", "closed"), on_create=_risk_score, on_edit=_risk_score, after=_risk_after, desc="Something that may happen. When it happens it becomes an issue.")
ISSUES = _raid("issues", "Issues", ProjectIssue, "prj_issue", [
    F("title", "Issue (what has happened)", required=True, half=False), F("description", "Description", "textarea", half=False),
    F("severity", "Severity", "select", options=ch(ProjectIssue, "severity")), USERF("owner_id", "Owner", required=True), F("action", "Action", "textarea"),
    F("resolution", "Resolution", "textarea", create=False), F("due_on", "Due", "date"), F("transferred_to", "Transferred to (at closure)", create=False)],
    {"identified": ["assigned", "investigating"], "assigned": ["investigating", "action"], "investigating": ["action", "resolved"], "action": ["resolved"],
     "resolved": ["verified", "action"], "verified": ["closed"]},
    [("severity", "Severity", lambda i: i.get_severity_display()), ("owner", "Owner", lambda i: _n(i.owner)), ("due", "Due", lambda i: i.due_on.isoformat() if i.due_on else None)],
    guard=_issue_guard, desc="Something that has already happened.")


def _decision_guard(ctx, request, d, to, data):
    if to == "decided":
        if not (d.decision_maker_id and d.reason):
            raise DomainError("Record who decided and why.", code="validation_error")
        d.decided_on = d.decided_on or timezone.localdate()


DECISIONS = _raid("decisions", "Decision log", Decision, "prj_decision", [
    F("title", "Decision", required=True, half=False), USERF("decision_maker_id", "Decision maker"), F("decided_on", "Decided on", "date"),
    F("context", "Context", "textarea"), F("alternatives", "Alternatives considered", "textarea"), F("reason", "Reason", "textarea"), F("impact", "Impact", "textarea")],
    {"proposed": ["decided", "superseded"], "decided": ["superseded"]},
    [("maker", "Decision maker", lambda d: _n(d.decision_maker)), ("on", "Decided", lambda d: d.decided_on.isoformat() if d.decided_on else None)],
    guard=_decision_guard, reason_on=("superseded",))
ASSUMPTIONS = _raid("assumptions", "Assumptions & constraints", RaidNote, "", [
    F("kind", "Kind", "select", required=True, options=ch(RaidNote, "kind")), F("title", "Statement", required=True, half=False), F("detail", "Detail", "textarea"),
    F("constraint_type", "Constraint type", "select", options=ch(RaidNote, "constraint_type")), F("impact_if_false", "Impact if false", "textarea"), USERF("owner_id", "Owner")],
    {"open": ["valid", "invalid", "retired"], "valid": ["invalid", "retired"], "invalid": ["retired"]},
    [("kind", "Kind", lambda n: n.get_kind_display()), ("owner", "Owner", lambda n: _n(n.owner))])
CHANGES = Kind(
    "changes", "Change requests", ChangeRequest, "projects.change.view", "projects.change.create", series="prj_change",
    desc="Scope never changes silently: request → impact assessment → approval → baseline update.",
    fields=[PROJ_FK, F("title", "Requested change", required=True, half=False), F("reason", "Reason", "textarea", required=True, half=False),
            F("scope_impact", "Scope impact", "textarea"), F("schedule_impact_days", "Schedule impact (days)", "int"), F("new_end_on", "New end date", "date"),
            F("budget_impact", "Budget impact (₹, + or −)", "number"), F("resource_impact", "Resource impact", "textarea"), F("risk_impact", "Risk impact", "textarea"),
            F("customer_impact", "Customer impact", "textarea"), F("dependency_impact", "Dependency impact", "textarea"), F("recommendation", "Recommendation", "textarea")],
    columns=[("project", "Project", lambda c: c.project.number), ("days", "Schedule (d)", lambda c: c.schedule_impact_days), ("budget", "Budget", lambda c: str(c.budget_impact)),
             ("by", "Requested by", lambda c: _n(c.requested_by))],
    statuses={"submitted": ["assessing", "withdrawn"], "assessing": ["pending_approval", "withdrawn"], "approved": ["implemented"]},
    status_perm={"implemented": "projects.project.edit"}, reason_on=("withdrawn",), guard=core.change_guard, visible=in_projects,
    defaults=lambda ctx, request, data: (project_of(ctx, data), {"requested_by": request.user})[1],
    can_edit=lambda ctx, c: c.status in ("submitted", "assessing"), related=("project", "requested_by"), event=_ev, filters=("status", "project_id"))


def _req_guard(ctx, request, r, to, data):
    if to == "accepted" and r.deliverable_id and r.deliverable.deliverable_status != "accepted":
        raise DomainError("The linked deliverable must be accepted first.", code="not_accepted", status_code=409)


REQUIREMENTS = _raid("requirements", "Requirements", Requirement, "prj_requirement", [
    F("title", "Requirement", required=True, half=False), F("kind", "Kind", "select", options=ch(Requirement, "kind")),
    F("parent_id", "Derived from", "fk", options=lambda ctx: Requirement.objects.filter(project__in=core.visible_projects(ctx))[:500],
      label_of=lambda r: f"{r.number} {r.title}"), F("description", "Description", "textarea", half=False), F("priority", "Priority", "select", options=ch(Requirement, "priority")),
    USERF("owner_id", "Owner"), F("acceptance_criteria", "Acceptance criteria", "textarea"),
    F("deliverable_id", "Delivered by", "fk", options=lambda ctx: Task.objects.filter(project__in=core.visible_projects(ctx), kind="deliverable"),
      label_of=lambda t: f"{t.number} {t.title}"), F("test_reference", "Test reference")],
    {"proposed": ["approved", "rejected"], "approved": ["in_delivery"], "in_delivery": ["verified"], "verified": ["accepted"]},
    [("kind", "Kind", lambda r: r.get_kind_display()), ("deliverable", "Deliverable", lambda r: r.deliverable.number if r.deliverable_id else None)],
    guard=_req_guard, desc="Business → functional → deliverable → task → test → acceptance.")


# --- resources, time ---------------------------------------------------------------------------------------------------
def _resource_after(ctx, request, r, from_, to, data):
    if to == "fulfilled" and r.proposed_user_id:
        ProjectMember.objects.update_or_create(project=r.project, user_id=r.proposed_user_id, defaults={
            "role": "contributor", "is_active": True, "starts_on": r.starts_on, "ends_on": r.ends_on,
            "resource_type": {"contractor": "contractor", "partner": "partner", "external": "vendor"}.get(r.kind, "employee")})
        notify(r.proposed_user, "projects.assigned", f"You've joined {r.project.number}", body=r.project.title, link=f"/projects/p/{r.project_id}", module="projects")
    if to in ("approved", "rejected", "fulfilled") and r.requested_by_id:
        notify(r.requested_by, "projects.resource", f"Resource request {r.get_status_display().lower()}", body=r.title, link=f"/projects/p/{r.project_id}?tab=team",
               module="projects")


def _resource_guard(ctx, request, r, to, data):
    if to == "fulfilled" and not r.proposed_user_id and r.kind in ("employee", "contractor"):
        raise DomainError("Name the person who fills this request.", code="validation_error", details={"proposed_user_id": ["Required."]})
    if to == "approved" and r.requested_by_id == ctx.user.pk:
        raise DomainError("Someone other than the requester approves resources.", code="self_approval", status_code=403)


RESOURCES = Kind(
    "resources", "Resource requests", ResourceRequest, "projects.resource.view", "projects.resource.request",
    fields=[PROJ_FK, F("kind", "Kind", "select", options=ch(ResourceRequest, "kind")), F("title", "What's needed", required=True, half=False),
            F("skill", "Skill"), F("hours", "Hours", "number"), F("starts_on", "From", "date"), F("ends_on", "To", "date"),
            USERF("proposed_user_id", "Proposed person"), F("note", "Note", "textarea", half=False)],
    columns=[("project", "Project", lambda r: r.project.number), ("kind", "Kind", lambda r: r.get_kind_display()), ("skill", "Skill", lambda r: r.skill or None),
             ("hours", "Hours", lambda r: str(r.hours)), ("person", "Proposed", lambda r: _n(r.proposed_user))],
    statuses={"requested": ["approved", "rejected", "cancelled"], "approved": ["fulfilled", "cancelled"]},
    status_perm={"approved": "projects.resource.approve", "rejected": "projects.resource.approve", "fulfilled": "projects.resource.approve"},
    reason_on=("rejected", "cancelled"), guard=_resource_guard, after=_resource_after, visible=in_projects,
    defaults=lambda ctx, request, data: (project_of(ctx, data, manage=True), {"requested_by": request.user})[1],
    can_edit=lambda ctx, r: r.status == "requested", related=("project", "proposed_user"), event=_ev, filters=("status", "kind", "project_id"), search=("title", "skill"))


def _ts_visible(ctx, qs):
    own = Q(user_id=ctx.user.pk)
    if not ctx.has("projects.timesheet.approve"):
        return qs.filter(own)
    managed = Project.objects.filter(organization=ctx.organization, manager_id=ctx.user.pk).values("pk")
    s = ctx.scope("projects.timesheet.approve")
    return qs.filter(own | Q(project__in=managed) | s.q(organization=None, unit="project__org_unit", owner="user"))


def _ts_defaults(ctx, request, data):
    p = project_of(ctx, data)
    if not p.members.filter(user_id=ctx.user.pk, is_active=True).exists() and p.manager_id != ctx.user.pk:
        raise DomainError("You can log time only on projects you're a member of.", code="not_member", status_code=403)
    if data.get("task_id") and not Task.objects.filter(pk=data["task_id"], project=p).exists():
        raise DomainError("That task isn't in this project.", code="validation_error", details={"task_id": ["Same project only."]})
    return {"user": request.user}


def _ts_check(ctx, request, ts, *rest):
    if ts.user_id != ctx.user.pk:
        raise DomainError("Only the person who worked edits their entry.", code="forbidden", status_code=403)
    if not (Decimal("0") < ts.hours <= Decimal("24")):
        raise DomainError("Hours are between 0 and 24.", code="validation_error", details={"hours": ["0–24."]})
    if ts.worked_on > timezone.localdate():
        raise DomainError("Time can't be logged in the future.", code="validation_error", details={"worked_on": ["Future date."]})
    from django.db.models import Sum
    day = Timesheet.objects.filter(user_id=ts.user_id, worked_on=ts.worked_on).exclude(status="rejected").aggregate(s=Sum("hours"))["s"] or 0
    if day > 24:
        raise DomainError("More than 24 hours on one day.", code="validation_error", details={"hours": ["Day total over 24."]})


def _ts_after(ctx, request, ts, from_, to, data):
    if to == "approved" and ts.task_id:  # approved time rolls up into the task's actual hours
        from django.db.models import Sum
        t = ts.task
        t.actual_hours = Timesheet.objects.filter(task=t, status="approved").aggregate(s=Sum("hours"))["s"] or 0
        t.save(update_fields=["actual_hours"])
    if to in ("approved", "rejected"):
        notify(ts.user, "projects.time", f"Time {to}: {ts.hours} h on {ts.worked_on}", body=data.get("reason", ""), link="/projects/time", module="projects")


TIMESHEETS = Kind(
    "timesheets", "Project time", Timesheet, "projects.timesheet.submit", "projects.timesheet.submit", title_field="description",
    desc="Project time for cost and capacity — not payroll. HR and Finance stay responsible for pay.",
    fields=[PROJ_FK, F("task_id", "Task", "fk", options=lambda ctx: Task.objects.filter(project__in=core.visible_projects(ctx)).exclude(
                status__in=["completed", "cancelled"]).select_related("project")[:500], label_of=lambda t: f"{t.project.number} · {t.number} {t.title}"),
            F("worked_on", "Date", "date", required=True), F("hours", "Hours", "number", required=True), F("description", "What was done", required=True, half=False),
            F("billable", "Billable to a customer", "checkbox"), F("rate_reference", "Rate reference")],
    columns=[("who", "Person", lambda t: _n(t.user)), ("project", "Project", lambda t: t.project.number), ("date", "Date", lambda t: t.worked_on.isoformat()),
             ("hours", "Hours", lambda t: str(t.hours)), ("task", "Task", lambda t: t.task.number if t.task_id else None)],
    statuses={"draft": ["submitted"], "submitted": ["approved", "rejected"], "rejected": ["draft"]},
    status_perm={"approved": "projects.timesheet.approve", "rejected": "projects.timesheet.approve"}, reason_on=("rejected",),
    guard=core.timesheet_guard, after=_ts_after, visible=_ts_visible, defaults=_ts_defaults, on_create=_ts_check, on_edit=_ts_check,
    can_edit=lambda ctx, t: t.user_id == ctx.user.pk and t.status in ("draft", "rejected"), related=("project", "user", "task"),
    filters=("status", "project_id"), search=("description",), ordering=("-worked_on",), event=_ev)


# --- reporting, benefits, learning ------------------------------------------------------------------------------------
def _report_created(ctx, request, r, data):
    p = r.project
    h = plan.health(p)
    r.computed = {**h, "progress": plan.progress(p)}
    r.progress = int(r.computed["progress"].get("pct") or 0)
    r.save(update_fields=["computed", "progress"])


def _report_guard(ctx, request, r, to, data):
    if to == "submitted":
        core.require_manage(ctx, r.project)
        _report_created(ctx, request, r, data)  # refresh the system view at the moment of submission
        r.submitted_by = ctx.user


def _report_after(ctx, request, r, from_, to, data):
    if to == "submitted":
        for u in {r.project.sponsor, r.project.business_owner} - {None}:
            notify(u, "projects.report", f"Status report: {r.project.number}", body=f"{r.get_overall_display()} — {r.this_period[:120]}",
                   link=f"/projects/p/{r.project_id}?tab=reports", module="projects")


RAG_COL = lambda f: lambda r: getattr(r, f"get_{f}_display")()  # noqa: E731
REPORTS = Kind(
    "reports", "Status reports", StatusReport, "projects.project.view", "projects.project.edit",
    desc="The manager's view (RAG) is kept next to the system-calculated health — both are shown, neither overwrites the other.",
    fields=[PROJ_FK, F("period_end", "Period ending", "date", required=True), F("overall", "Overall", "select", options=ch(StatusReport, "overall")),
            F("schedule", "Schedule", "select", options=ch(StatusReport, "schedule")), F("budget", "Budget", "select", options=ch(StatusReport, "budget")),
            F("this_period", "This period", "textarea", half=False, required=True), F("next_period", "Next period", "textarea", half=False),
            F("risks", "Key risks", "textarea"), F("issues", "Key issues", "textarea"), F("decisions_needed", "Decisions needed", "textarea"),
            F("budget_note", "Budget note", "textarea", sensitive="projects.budget.view"), F("schedule_note", "Schedule note", "textarea")],
    columns=[("project", "Project", lambda r: r.project.number), ("period", "Period", lambda r: r.period_end.isoformat()), ("overall", "Manager RAG", RAG_COL("overall")),
             ("system", "System health", lambda r: (r.computed or {}).get("overall")), ("progress", "Progress", lambda r: f"{r.progress}%")],
    statuses={"draft": ["submitted"]}, guard=_report_guard, after=_report_after, visible=in_projects,
    defaults=lambda ctx, request, data: (project_of(ctx, data, manage=True), {"title": f"Status report {data.get('period_end') or ''}".strip()})[1],
    on_create=_report_created, can_edit=lambda ctx, r: r.status == "draft" and core.can_manage(ctx, r.project), related=("project",), event=_ev,
    detail=lambda ctx, r: {"computed": __import__("apps.projects.views", fromlist=["safe_health"]).safe_health(ctx, r.computed)},
    filters=("status", "project_id"), ordering=("-period_end",), search=("this_period",))


def _benefit_guard(ctx, request, b, to, data):
    if to in ("realized", "partial", "not_realized"):
        if b.actual is None:
            raise DomainError("Record the measured actual first.", code="validation_error", details={"actual": ["Required."]})
        if ctx.user.pk not in (b.owner_id, b.project.benefits_owner_id, b.project.business_owner_id) and not ctx.has("projects.portfolio.manage"):
            raise DomainError("The benefits owner confirms realization.", code="forbidden", status_code=403)
        b.realized_on = b.realized_on or timezone.localdate()


BENEFITS = _raid("benefits", "Benefits", Benefit, "", [
    F("title", "Benefit", required=True, half=False), F("measurement", "How it's measured"), F("unit", "Unit"), F("baseline", "Baseline", "number"),
    F("target", "Target", "number"), F("actual", "Actual", "number", create=False), F("expected_on", "Expected by", "date"), USERF("owner_id", "Benefits owner")],
    {"planned": ["tracking"], "tracking": ["realized", "partial", "not_realized"], "partial": ["tracking", "realized"]},
    [("target", "Target", lambda b: f"{b.target} {b.unit}".strip() if b.target is not None else None),
     ("actual", "Actual", lambda b: f"{b.actual} {b.unit}".strip() if b.actual is not None else None), ("owner", "Owner", lambda b: _n(b.owner))],
    guard=_benefit_guard, desc="Benefits are measured after delivery — a project can finish on time and still not deliver them.")
BENEFITS.manage = "projects.project.edit"
BENEFITS.view = "projects.project.view"

LESSONS = Kind(
    "lessons", "Lessons learned", Lesson, "projects.project.view", "projects.raid.manage",
    fields=[F("project_id", "Project", "fk", options=vis_projects, label_of=lambda p: f"{p.number} · {p.title}"), F("title", "Lesson", required=True, half=False),
            F("category", "Category", "select", options=ch(Lesson, "category")), F("problem", "What happened", "textarea", half=False),
            F("solution", "What worked", "textarea", half=False), F("recommendation", "Recommendation for future projects", "textarea", half=False), USERF("owner_id", "Owner")],
    columns=[("project", "Project", lambda l: l.project.number if l.project_id else None), ("category", "Category", lambda l: l.get_category_display())],
    visible=lambda ctx, qs: qs.filter(Q(project__isnull=True) | Q(project__in=core.visible_projects(ctx))), related=("project",), event=_ev,
    filters=("category",), search=("title", "problem", "recommendation"), desc="Searchable across projects, so the next one starts smarter.")


def _meeting_edited(ctx, request, m, data, *rest):
    """Each meeting action becomes a task once (linked back to the meeting), so follow-ups are never lost in the notes."""
    if m.project.status in ("closed", "archived", "cancelled"):
        return
    have = set(Task.objects.filter(project=m.project, related_type="meeting", related_id=str(m.pk)).values_list("title", flat=True))
    for text in m.actions or []:
        text = str(text).strip()[:200]
        if text and text not in have:
            t = Task.objects.create(project=m.project, number=core.num(m.organization, "prj_task"), kind="action", title=text, owner=request.user,
                                    due_on=m.follow_up_on, related_type="meeting", related_id=str(m.pk), related_label=f"Meeting: {m.title}"[:160],
                                    description=f"Action from meeting “{m.title}”.")
            core.ev(t, "created", f"From meeting {m.title}", request.user)
            have.add(text)


MEETINGS = Kind(
    "meetings", "Meetings", Meeting, "projects.project.view", "projects.task.create",
    fields=[PROJ_FK, F("title", "Meeting", required=True), F("kind", "Kind", "select", options=ch(Meeting, "kind")), F("held_at", "When", "datetime", required=True),
            F("participants", "Participants", "list"), F("agenda", "Agenda", "textarea", half=False), F("notes", "Notes", "textarea", half=False),
            F("decisions", "Decisions", "textarea", half=False), F("actions", "Action items (one per line — each becomes a task)", "list", half=False),
            F("follow_up_on", "Follow-up", "date")],
    columns=[("project", "Project", lambda m: m.project.number), ("kind", "Kind", lambda m: m.get_kind_display()), ("when", "When", lambda m: m.held_at.isoformat()),
             ("actions", "Actions", lambda m: len(m.actions or []))],
    visible=in_projects, defaults=lambda ctx, request, data: (project_of(ctx, data), {})[1], on_create=_meeting_edited, on_edit=_meeting_edited,
    related=("project",), event=_ev, filters=("kind", "project_id"), ordering=("-held_at",))


# --- templates, team --------------------------------------------------------------------------------------------------
TEMPLATES = Kind(
    "templates", "Project templates", ProjectTemplate, "projects.project.view", "projects.portfolio.manage", number_field="code", title_field="name",
    fields=[F("code", "Code", required=True), F("name", "Name", required=True), F("project_type", "Project type", "select", options=ch(Project, "project_type")),
            F("description", "Description", "textarea", half=False),
            F("phases", "Phases & tasks", "json", half=False, hint='[{"name": "Plan", "tasks": [{"title": "…", "kind": "task", "offset_days": 0, "duration_days": 5}]}]'),
            F("risks", "Standard risks", "list", half=False), F("kpis", "KPIs", "list", half=False), F("is_active", "Active", "checkbox")],
    columns=[("type", "Type", lambda t: t.get_project_type_display() if hasattr(t, "get_project_type_display") else t.project_type),
             ("phases", "Phases", lambda t: len(t.phases or [])), ("version", "Version", lambda t: t.version), ("active", "Active", lambda t: t.is_active)],
    on_edit=lambda ctx, request, t, data, changed: (ProjectTemplate.objects.filter(pk=t.pk).update(version=t.version + 1) if changed else None),
    filters=(), search=("name", "code"), ordering=("name",), event=_ev, desc="Editing a template creates a new version; projects already created keep theirs.")


def _member_defaults(ctx, request, data):
    p = project_of(ctx, data, manage=True)
    if not (data.get("user_id") or data.get("relationship_id") or data.get("external_name")):
        raise DomainError("Choose a person, a partner or name the external resource.", code="validation_error", details={"user_id": ["Required."]})
    if data.get("user_id") and p.members.filter(user_id=data["user_id"], is_active=True).exists():
        raise DomainError("Already on the team.", code="duplicate", status_code=409)
    return {}


def _member_check(ctx, request, m, *rest):
    if m.allocation_pct > 100:
        raise DomainError("Allocation is at most 100%.", code="validation_error", details={"allocation_pct": ["≤ 100."]})
    if m.role == "external" and m.user_id:
        from apps.access.models import OSAccount
        if OSAccount.objects.filter(user_id=m.user_id, organization=m.project.organization, kind="employee").exists():
            raise DomainError("Employees join as internal roles; 'external' is for partner and vendor accounts.", code="validation_error")


MEMBERS = Kind(
    "members", "Project team", ProjectMember, "projects.project.view", "projects.project.edit", org_field="project__organization", number_field="role",
    title_field="_label",
    fields=[PROJ_FK, USERF("user_id", "Person"), F("relationship_id", "Partner / vendor", "fk", options=lambda ctx: __import__(
                "apps.relationships.models", fromlist=["Relationship"]).Relationship.objects.filter(organization=ctx.organization).select_related("external"),
                label_of=lambda r: f"{r.external.legal_name} ({r.get_kind_display()})"),
            F("external_name", "External person (if no account)"), F("resource_type", "Resource type", "select", options=ch(ProjectMember, "resource_type")),
            F("role", "Role", "select", required=True, options=ch(ProjectMember, "role")), F("allocation_pct", "Allocation %", "int"),
            F("starts_on", "From", "date"), F("ends_on", "To", "date"), F("is_active", "Active", "checkbox", create=False)],
    columns=[("who", "Member", lambda m: _n(m.user) or (m.relationship.external.legal_name if m.relationship_id else m.external_name)),
             ("project", "Project", lambda m: m.project.number), ("role", "Role", lambda m: m.get_role_display()), ("alloc", "Allocation", lambda m: f"{m.allocation_pct}%")],
    visible=in_projects, defaults=_member_defaults, on_create=_member_check, on_edit=_member_check,
    can_edit=lambda ctx, m: core.can_manage(ctx, m.project), related=("project", "user"), event=_ev, filters=("role", "project_id"), search=("external_name",),
    ordering=("project__number", "role"))


REGISTRY = Registry("projects", [PROJECTS, OBJECTIVES, INITIATIVES, PORTFOLIOS, PROGRAMS, TASKS, RISKS, ISSUES, DECISIONS, ASSUMPTIONS, CHANGES, REQUIREMENTS,
                                 RESOURCES, TIMESHEETS, REPORTS, BENEFITS, LESSONS, MEETINGS, TEMPLATES, MEMBERS], event_model=PEvent)

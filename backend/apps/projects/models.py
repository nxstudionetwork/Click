"""Module 14 — Projects & Work Management: the planning, coordination and delivery-control layer.

Owns: objectives, initiatives, portfolios, programs, projects, the WBS (workstreams, deliverables, milestones, tasks),
dependencies, baselines, project risks / issues / decisions / assumptions / constraints, change requests, requirements,
project resource plans and requests, project budgets & forecasts, timesheets, status reports, gates, benefits, lessons,
closure and handover.

References (never copies): people (users, people.Employee — skills and leave stay in HR), org units, locations
(locations.Location), partners / suppliers / contractors (relationships.Relationship), business customers (sales.Account),
cost centers and posted actuals (finance), purchase requests (procurement, by project number), operational work
(operations.WorkItem), documents (documents.Document) and approvals (workflows)."""

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.organization.models import Organization, OrgUnit

USER = settings.AUTH_USER_MODEL
RAG = [("green", "Green"), ("amber", "Amber"), ("red", "Red"), ("unknown", "Not enough data")]
PRIORITY = [("critical", "Critical"), ("high", "High"), ("medium", "Medium"), ("low", "Low")]
SEVERITY = [("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]


def _num():
    return models.CharField(max_length=20, db_index=True)


class ProjectsPolicy(BaseModel):
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="projects_policy")
    scoring_weights = models.JSONField(default=dict, help_text="{criterion: weight} — prioritization; criteria scored 1–5 by people.")
    finance_review_amount = models.DecimalField(max_digits=16, decimal_places=2, default=500000, help_text="Proposals at or above this budget get a Finance review level.")
    budget_amber_pct = models.PositiveSmallIntegerField(default=5)
    budget_red_pct = models.PositiveSmallIntegerField(default=10)
    schedule_amber_days = models.PositiveSmallIntegerField(default=3)
    schedule_red_days = models.PositiveSmallIntegerField(default=10)
    overdue_amber = models.PositiveSmallIntegerField(default=3)
    overdue_red = models.PositiveSmallIntegerField(default=10)
    capacity_hours_per_week = models.PositiveSmallIntegerField(default=40)
    require_gates = models.BooleanField(default=True, help_text="Stage gates must pass before execution / launch / closure.")
    automations = models.JSONField(default=dict, blank=True, help_text="{key: enabled} — deadline reminders, overdue escalation, health warnings …")
    automation_version = models.PositiveIntegerField(default=1)


class PEvent(BaseModel):
    """History for every project record: status changes (from → to, who, when, why), edits and actions."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    record_type = models.CharField(max_length=30)
    record_id = models.CharField(max_length=64)
    kind = models.CharField(max_length=20)
    from_status = models.CharField(max_length=30, blank=True)
    to_status = models.CharField(max_length=30, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    actor = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    data = models.JSONField(default=dict, blank=True)

    class Meta:
        indexes = [models.Index(fields=["record_type", "record_id"], name="prj_event_rec_idx")]


# ---------------------------------------------------------------------------------------------------------------------
# Strategy: objective → initiative → portfolio → program
# ---------------------------------------------------------------------------------------------------------------------
class Objective(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num()
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    measure = models.CharField(max_length=200, blank=True, help_text="How success is measured (KPI).")
    baseline = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    target = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    unit = models.CharField(max_length=20, blank=True)
    due_on = models.DateField(null=True, blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=10, choices=[("draft", "Draft"), ("active", "Active"), ("achieved", "Achieved"), ("missed", "Missed"), ("retired", "Retired")],
                              default="draft")


class Initiative(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num()
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    objectives = models.ManyToManyField(Objective, blank=True, related_name="initiatives")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sponsor = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=[("proposed", "Proposed"), ("active", "Active"), ("completed", "Completed"), ("cancelled", "Cancelled")],
                              default="proposed")


class Portfolio(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num()
    title = models.CharField(max_length=200)
    theme = models.CharField(max_length=120, blank=True)
    description = models.TextField(blank=True)
    manager = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    initiative = models.ForeignKey(Initiative, on_delete=models.SET_NULL, null=True, blank=True, related_name="portfolios")
    status = models.CharField(max_length=10, choices=[("active", "Active"), ("retired", "Retired")], default="active")


class Program(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num()
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    portfolio = models.ForeignKey(Portfolio, on_delete=models.SET_NULL, null=True, blank=True, related_name="programs")
    initiative = models.ForeignKey(Initiative, on_delete=models.SET_NULL, null=True, blank=True, related_name="programs")
    manager = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sponsor = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    benefits = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=[("planned", "Planned"), ("active", "Active"), ("on_hold", "On hold"), ("completed", "Completed"),
                                                      ("cancelled", "Cancelled")], default="planned")


# ---------------------------------------------------------------------------------------------------------------------
# Project
# ---------------------------------------------------------------------------------------------------------------------
class ProjectTemplate(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=150)
    project_type = models.CharField(max_length=24, blank=True)
    description = models.TextField(blank=True)
    phases = models.JSONField(default=list, help_text="[{name, tasks: [{title, kind, offset_days, duration_days, module, link, gate}]}]")
    risks = models.JSONField(default=list, blank=True)
    kpis = models.JSONField(default=list, blank=True)
    version = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="prj_template_code_unique")]


class Project(BaseModel):
    TYPES = [(t, t.replace("_", " ").capitalize()) for t in (
        "strategic", "product", "technology", "software", "infrastructure", "marketing", "operations", "expansion", "launch", "compliance", "transformation",
        "process_improvement", "research", "customer", "partner", "internal", "capital", "event", "emergency", "other")]
    STATUS = [("draft", "Draft"), ("proposed", "Proposed"), ("pending_approval", "Pending approval"), ("approved", "Approved"), ("planned", "Planned"),
              ("active", "Active"), ("on_hold", "On hold"), ("at_risk", "At risk"), ("blocked", "Blocked"), ("completed", "Completed"),
              ("closure_pending", "Closure awaiting approval"), ("cancelled", "Cancelled"), ("closed", "Closed"), ("archived", "Archived")]
    PROGRESS = [("task", "Task completion"), ("milestone", "Milestone completion"), ("deliverable", "Deliverable acceptance"), ("weighted", "Weighted (estimate)"),
                ("manual", "Manual")]

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num()
    title = models.CharField(max_length=200)
    project_type = models.CharField(max_length=24, choices=TYPES, default="internal")
    program = models.ForeignKey(Program, on_delete=models.SET_NULL, null=True, blank=True, related_name="projects")
    portfolio = models.ForeignKey(Portfolio, on_delete=models.SET_NULL, null=True, blank=True, related_name="projects")
    initiative = models.ForeignKey(Initiative, on_delete=models.SET_NULL, null=True, blank=True, related_name="projects")
    objective = models.ForeignKey(Objective, on_delete=models.SET_NULL, null=True, blank=True, related_name="projects")
    business_problem = models.TextField(blank=True)
    business_objective = models.TextField(blank=True)
    expected_outcome = models.TextField(blank=True)
    strategic_alignment = models.TextField(blank=True)
    sponsor = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    manager = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    business_owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    benefits_owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    location = models.ForeignKey("locations.Location", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    relationship = models.ForeignKey("relationships.Relationship", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                     help_text="Partner / supplier / contractor involved (Partners & Suppliers owns the relationship).")
    account = models.ForeignKey("sales.Account", on_delete=models.SET_NULL, null=True, blank=True, related_name="+", help_text="Customer for customer projects.")
    scope_in = models.JSONField(default=list, blank=True)
    scope_out = models.JSONField(default=list, blank=True)
    success_criteria = models.JSONField(default=list, blank=True)
    governance = models.TextField(blank=True, help_text="Steering, reporting cadence, escalation path.")
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    actual_start = models.DateField(null=True, blank=True)
    actual_end = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=3, default="INR")
    budget_not_applicable = models.BooleanField(default=False)
    budget_planned = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    budget_approved = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    budget_lines = models.JSONField(default=list, blank=True, help_text="[{category, planned, forecast}] — configurable categories.")
    forecast = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    committed_ref = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True, help_text="Reference only — Procurement / Finance own commitments.")
    cost_center = models.ForeignKey("finance.CostCenter", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                    help_text="Actual costs are read from posted Finance journals on this cost center.")
    priority = models.CharField(max_length=10, choices=PRIORITY, default="medium")
    scores = models.JSONField(default=dict, blank=True, help_text="{criterion: 1–5} given by people.")
    priority_score = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    confidential = models.BooleanField(default=False)
    status = models.CharField(max_length=18, choices=STATUS, default="draft")
    stage_gate = models.PositiveSmallIntegerField(default=0)
    health = models.JSONField(default=dict, blank=True)
    health_override = models.CharField(max_length=8, choices=RAG, blank=True)
    health_note = models.CharField(max_length=300, blank=True)
    progress_model = models.CharField(max_length=12, choices=PROGRESS, default="weighted")
    manual_progress = models.PositiveSmallIntegerField(null=True, blank=True)
    closure = models.JSONField(default=dict, blank=True, help_text="Closure checklist {item: {done, note, by, at}}.")
    handover = models.JSONField(default=dict, blank=True, help_text="Operational handover {process, sop, team, training, support, docs, monitoring, kpis, open_issues, limitations, transfer_on}.")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    template = models.ForeignKey(ProjectTemplate, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cloned_from = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "status"], name="prj_status_idx")]

    def __str__(self):
        return f"{self.number} · {self.title}"


class ProjectMember(BaseModel):
    ROLES = [(r, r.replace("_", " ").capitalize()) for r in ("sponsor", "owner", "manager", "program_manager", "portfolio_manager", "workstream_lead", "task_owner",
                                                             "contributor", "reviewer", "approver", "stakeholder", "observer", "external")]
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(USER, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    relationship = models.ForeignKey("relationships.Relationship", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    external_name = models.CharField(max_length=120, blank=True)
    resource_type = models.CharField(max_length=12, choices=[("employee", "Employee"), ("contractor", "Contractor"), ("partner", "Partner"), ("consultant", "External consultant"),
                                                             ("vendor", "Vendor resource")], default="employee")
    role = models.CharField(max_length=20, choices=ROLES, default="contributor")
    allocation_pct = models.PositiveSmallIntegerField(default=0)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        who = (self.user.full_name or self.user.email) if self.user_id else (self.relationship.external.legal_name if self.relationship_id else self.external_name)
        return who or "Member"


class Task(BaseModel):
    KINDS = [(k, k.replace("_", " ").capitalize()) for k in ("phase", "workstream", "deliverable", "milestone", "task", "subtask", "action", "approval", "decision",
                                                             "review", "meeting", "research", "incident_follow_up", "change_request")]
    STATUS = [("backlog", "Backlog"), ("ready", "Ready"), ("assigned", "Assigned"), ("in_progress", "In progress"), ("blocked", "Blocked"), ("in_review", "In review"),
              ("rework", "Rework"), ("completed", "Completed"), ("cancelled", "Cancelled")]
    DELIVERABLE = [("draft", "Draft"), ("submitted", "Submitted"), ("under_review", "Under review"), ("changes_requested", "Changes requested"), ("approved", "Approved"),
                   ("accepted", "Accepted")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="tasks")
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="children")
    number = _num()
    kind = models.CharField(max_length=20, choices=KINDS, default="task")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    assignee = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reviewer = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=12, choices=STATUS, default="backlog")
    priority = models.CharField(max_length=10, choices=PRIORITY, default="medium")
    starts_on = models.DateField(null=True, blank=True)
    due_on = models.DateField(null=True, blank=True)
    baseline_start = models.DateField(null=True, blank=True)
    baseline_due = models.DateField(null=True, blank=True)
    estimate_hours = models.DecimalField(max_digits=8, decimal_places=1, default=0)
    actual_hours = models.DecimalField(max_digits=8, decimal_places=1, default=0)
    progress = models.PositiveSmallIntegerField(default=0)
    weight = models.DecimalField(max_digits=6, decimal_places=2, default=1)
    labels = models.JSONField(default=list, blank=True)
    checklist = models.JSONField(default=list, blank=True)
    acceptance_criteria = models.JSONField(default=list, blank=True, help_text="Measurable criteria (text).")
    criteria_status = models.JSONField(default=dict, blank=True, help_text="{index: {met, by, at}} — set by the reviewer.")
    deliverable_status = models.CharField(max_length=18, choices=DELIVERABLE, blank=True)
    accepted_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    accepted_at = models.DateTimeField(null=True, blank=True)
    evidence = models.JSONField(default=list, blank=True, help_text="Document ids / references.")
    related_type = models.CharField(max_length=40, blank=True)
    related_id = models.CharField(max_length=64, blank=True)
    related_label = models.CharField(max_length=160, blank=True)
    link = models.CharField(max_length=200, blank=True)
    in_baseline = models.BooleanField(default=False)
    change_request = models.ForeignKey("ChangeRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    shared_external = models.BooleanField(default=False, help_text="Visible to external collaborators on the project.")
    completed_at = models.DateTimeField(null=True, blank=True)
    reopened_count = models.PositiveSmallIntegerField(default=0)
    sort = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort", "starts_on", "created_at"]
        indexes = [models.Index(fields=["project", "status"], name="prj_task_status_idx"), models.Index(fields=["assignee", "status"], name="prj_task_assignee_idx")]

    def __str__(self):
        return f"{self.number} · {self.title}"


class Dependency(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    predecessor = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="successor_links")
    successor = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="predecessor_links")
    kind = models.CharField(max_length=2, choices=[("fs", "Finish-to-start"), ("ss", "Start-to-start"), ("ff", "Finish-to-finish"), ("sf", "Start-to-finish")], default="fs")
    lag_days = models.SmallIntegerField(default=0)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["predecessor", "successor"], name="prj_dependency_unique")]


class Baseline(BaseModel):
    """Scope, schedule and budget snapshot. Never overwritten — each approved change creates the next version."""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="baselines")
    version = models.PositiveSmallIntegerField()
    snapshot = models.JSONField(default=dict)
    reason = models.CharField(max_length=300, blank=True)
    change_request = models.ForeignKey("ChangeRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-version"]
        constraints = [models.UniqueConstraint(fields=["project", "version"], name="prj_baseline_version_unique")]


class Gate(BaseModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="gates")
    sequence = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=60)
    requirements = models.JSONField(default=list, help_text="[{key, label, required, done, evidence, by, at}]")
    status = models.CharField(max_length=10, choices=[("pending", "Pending"), ("submitted", "Awaiting decision"), ("passed", "Passed"), ("rejected", "Rejected"),
                                                      ("waived", "Waived")], default="pending")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    decided_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["sequence"]
        constraints = [models.UniqueConstraint(fields=["project", "sequence"], name="prj_gate_unique")]


# ---------------------------------------------------------------------------------------------------------------------
# Governance: risks (may happen) vs issues (have happened), decisions, assumptions / constraints, change requests
# ---------------------------------------------------------------------------------------------------------------------
RISK_CATEGORIES = [(c, c.capitalize()) for c in ("financial", "schedule", "technical", "operational", "resource", "vendor", "partner", "legal", "compliance",
                                                 "security", "customer", "market", "dependency")]


class ProjectRisk(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="risks")
    number = _num()
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=12, choices=RISK_CATEGORIES, default="schedule")
    probability = models.PositiveSmallIntegerField(default=3, help_text="1–5")
    impact = models.PositiveSmallIntegerField(default=3, help_text="1–5")
    score = models.PositiveSmallIntegerField(default=9)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    mitigation = models.TextField(blank=True)
    contingency = models.TextField(blank=True)
    trigger = models.CharField(max_length=200, blank=True)
    due_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=[("open", "Open"), ("mitigating", "Mitigating"), ("occurred", "Occurred (now an issue)"), ("closed", "Closed")],
                              default="open")
    escalated = models.BooleanField(default=False)
    enterprise_risk = models.CharField(max_length=24, blank=True, help_text="Enterprise risk number when escalated to Risk & Compliance.")


class ProjectIssue(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="issues")
    number = _num()
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    severity = models.CharField(max_length=10, choices=SEVERITY, default="medium")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    from_risk = models.ForeignKey(ProjectRisk, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    action = models.TextField(blank=True)
    resolution = models.TextField(blank=True)
    due_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=14, choices=[("identified", "Identified"), ("assigned", "Assigned"), ("investigating", "Investigating"), ("action", "Action"),
                                                      ("resolved", "Resolved"), ("verified", "Verified"), ("closed", "Closed")], default="identified")
    verified_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    transferred_to = models.CharField(max_length=160, blank=True, help_text="Where an open issue went at closure (Operations, Support …).")


class Decision(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True, blank=True, related_name="decisions")
    number = _num()
    title = models.CharField(max_length=200)
    decided_on = models.DateField(null=True, blank=True)
    decision_maker = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    context = models.TextField(blank=True)
    alternatives = models.TextField(blank=True)
    reason = models.TextField(blank=True)
    impact = models.TextField(blank=True)
    documents = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=[("proposed", "Needs decision"), ("decided", "Decided"), ("superseded", "Superseded")], default="proposed")


class RaidNote(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="raid_notes")
    kind = models.CharField(max_length=12, choices=[("assumption", "Assumption"), ("constraint", "Constraint")])
    title = models.CharField(max_length=200)
    detail = models.TextField(blank=True)
    constraint_type = models.CharField(max_length=12, blank=True, choices=[(c, c.capitalize()) for c in ("budget", "timeline", "resource", "technology", "regulatory",
                                                                                                         "geographic")])
    impact_if_false = models.TextField(blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=12, choices=[("open", "Not validated"), ("valid", "Validated"), ("invalid", "Proved false"), ("retired", "Retired")], default="open")


class ChangeRequest(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="change_requests")
    number = _num()
    title = models.CharField(max_length=200)
    reason = models.TextField(blank=True)
    scope_impact = models.TextField(blank=True)
    schedule_impact_days = models.SmallIntegerField(default=0)
    new_end_on = models.DateField(null=True, blank=True)
    budget_impact = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    resource_impact = models.TextField(blank=True)
    risk_impact = models.TextField(blank=True)
    customer_impact = models.TextField(blank=True)
    dependency_impact = models.TextField(blank=True)
    recommendation = models.TextField(blank=True)
    requested_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=18, choices=[("submitted", "Submitted"), ("assessing", "Impact assessment"), ("pending_approval", "Awaiting approval"),
                                                      ("approved", "Approved"), ("rejected", "Rejected"), ("implemented", "Implemented (baseline updated)"),
                                                      ("withdrawn", "Withdrawn")], default="submitted")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class Requirement(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="requirements")
    number = _num()
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    kind = models.CharField(max_length=14, choices=[("business", "Business"), ("functional", "Functional"), ("non_functional", "Non-functional")], default="business")
    parent = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="children")
    priority = models.CharField(max_length=10, choices=PRIORITY, default="medium")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    acceptance_criteria = models.TextField(blank=True)
    deliverable = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name="requirements")
    test_reference = models.CharField(max_length=160, blank=True)
    status = models.CharField(max_length=12, choices=[("proposed", "Proposed"), ("approved", "Approved"), ("in_delivery", "In delivery"), ("verified", "Tested"),
                                                      ("accepted", "Accepted"), ("rejected", "Rejected")], default="proposed")


# ---------------------------------------------------------------------------------------------------------------------
# Resources, time, reporting, benefits, lessons, meetings
# ---------------------------------------------------------------------------------------------------------------------
class ResourceRequest(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="resource_requests")
    kind = models.CharField(max_length=12, choices=[("employee", "Employee"), ("team", "Team"), ("contractor", "Contractor"), ("partner", "Partner"),
                                                    ("equipment", "Equipment"), ("facility", "Facility"), ("external", "External service")], default="employee")
    title = models.CharField(max_length=200, help_text="What is needed, e.g. 'Backend engineer (Django)'.")
    skill = models.CharField(max_length=80, blank=True)
    hours = models.DecimalField(max_digits=8, decimal_places=1, default=0)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    proposed_user = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    note = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=[("requested", "Requested"), ("approved", "Approved"), ("rejected", "Rejected"), ("fulfilled", "Fulfilled"),
                                                      ("cancelled", "Cancelled")], default="requested")
    requested_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class Timesheet(BaseModel):
    """Project time, not payroll: HR / Finance remain responsible for pay and accounting."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="timesheets")
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    worked_on = models.DateField()
    hours = models.DecimalField(max_digits=5, decimal_places=2)
    description = models.CharField(max_length=300, blank=True)
    billable = models.BooleanField(default=False)
    rate_reference = models.CharField(max_length=60, blank=True)
    status = models.CharField(max_length=10, choices=[("draft", "Draft"), ("submitted", "Submitted"), ("approved", "Approved"), ("rejected", "Rejected")], default="draft")
    decided_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-worked_on"]
        indexes = [models.Index(fields=["user", "worked_on"], name="prj_ts_user_idx")]


class StatusReport(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="status_reports")
    title = models.CharField(max_length=120, default="Status report")
    period_end = models.DateField()
    overall = models.CharField(max_length=8, choices=RAG, default="green")
    schedule = models.CharField(max_length=8, choices=RAG, default="green")
    budget = models.CharField(max_length=8, choices=RAG, default="green")
    progress = models.PositiveSmallIntegerField(default=0)
    this_period = models.TextField(blank=True)
    next_period = models.TextField(blank=True)
    risks = models.TextField(blank=True)
    issues = models.TextField(blank=True)
    decisions_needed = models.TextField(blank=True)
    budget_note = models.TextField(blank=True)
    schedule_note = models.TextField(blank=True)
    computed = models.JSONField(default=dict, blank=True, help_text="System-calculated health at submission, kept next to the manager's assessment.")
    status = models.CharField(max_length=10, choices=[("draft", "Draft"), ("submitted", "Submitted")], default="draft")
    submitted_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-period_end"]


class Benefit(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="benefits")
    title = models.CharField(max_length=200)
    measurement = models.CharField(max_length=200, blank=True)
    unit = models.CharField(max_length=20, blank=True)
    baseline = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    target = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    actual = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    expected_on = models.DateField(null=True, blank=True)
    realized_on = models.DateField(null=True, blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=14, choices=[("planned", "Planned"), ("tracking", "Being measured"), ("realized", "Realized"), ("partial", "Partly realized"),
                                                      ("not_realized", "Not realized")], default="planned")


class Lesson(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.SET_NULL, null=True, blank=True, related_name="lessons")
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=14, choices=[(c, c.capitalize()) for c in ("planning", "scope", "schedule", "budget", "people", "vendor", "technical",
                                                                                      "quality", "governance", "communication", "other")], default="other")
    problem = models.TextField(blank=True)
    solution = models.TextField(blank=True)
    recommendation = models.TextField(blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class Meeting(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="meetings")
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, choices=[(c, c.replace("_", " ").capitalize()) for c in ("team", "steering", "stage_gate", "milestone_review", "budget_review",
                                                                                                    "risk_review", "health_review", "customer")], default="team")
    held_at = models.DateTimeField()
    participants = models.JSONField(default=list, blank=True)
    agenda = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    decisions = models.TextField(blank=True)
    actions = models.JSONField(default=list, blank=True, help_text="[{text, owner_id, due, task_id}] — convertible into tasks.")
    follow_up_on = models.DateField(null=True, blank=True)


class Update(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="updates")
    kind = models.CharField(max_length=12, choices=[("update", "Update"), ("announcement", "Announcement"), ("comment", "Comment")], default="update")
    task = models.ForeignKey(Task, on_delete=models.CASCADE, null=True, blank=True, related_name="comments")
    body = models.TextField()
    internal = models.BooleanField(default=True, help_text="Internal notes are never shown to external collaborators.")
    author = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]

"""Module 12 — Operations: the execution and control layer. What needs to happen, where, when, by whom, with what capacity,
according to which process — and is it happening correctly.

References (never copies): places (locations.Location / Branch), people (users / people.Employee / organization.Team),
partners (partners.Partner), customers, orders, shipments, stock, assets and support tickets stay in their modules."""

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.organization.models import Organization, OrgUnit

USER = settings.AUTH_USER_MODEL
PRIORITY = [("critical", "Critical"), ("high", "High"), ("medium", "Medium"), ("low", "Low")]
RESOURCE = [("employee", "Employee"), ("team", "Team"), ("contractor", "Contractor"), ("partner", "Partner"), ("supplier", "Supplier"), ("carrier", "Carrier"),
            ("facility", "Facility / equipment"), ("slot", "Service slot")]
DOC_STATUS = [("draft", "Draft"), ("pending_approval", "Awaiting approval"), ("approved", "Approved"), ("retired", "Retired")]


class OpsPolicy(BaseModel):
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="ops_policy")
    sla_warn_pct = models.PositiveSmallIntegerField(default=75, help_text="SLA is at risk after this share of its time has passed.")
    escalation_levels = models.JSONField(default=list, blank=True, help_text="[{after_minutes_overdue, notify: owner|manager|director}]")
    require_checklist_to_complete = models.BooleanField(default=True)
    require_review_to_close_critical = models.BooleanField(default=True)
    capacity_warn_pct = models.PositiveSmallIntegerField(default=90)
    capacity_low_pct = models.PositiveSmallIntegerField(default=40)


class Process(BaseModel):
    """Versioned process definition. A new version never silently replaces the old; executions keep the version used."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=30)
    version = models.PositiveSmallIntegerField(default=1)
    name = models.CharField(max_length=150)
    purpose = models.TextField(blank=True)
    trigger = models.CharField(max_length=200, blank=True)
    inputs = models.JSONField(default=list, blank=True)
    steps = models.JSONField(default=list, help_text="[{key, name, role, required, sla_minutes}]")
    outputs = models.JSONField(default=list, blank=True)
    controls = models.JSONField(default=list, blank=True)
    kpis = models.JSONField(default=list, blank=True)
    maturity = models.CharField(max_length=12, choices=[("manual", "Manual"), ("standardized", "Standardized"), ("measured", "Measured"), ("controlled", "Controlled"),
                                                        ("automated", "Automated"), ("optimized", "Optimized")], default="manual")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=16, choices=DOC_STATUS, default="draft")
    effective_from = models.DateField(null=True, blank=True)
    review_on = models.DateField(null=True, blank=True)
    change_reason = models.CharField(max_length=300, blank=True)
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["code", "-version"]
        constraints = [models.UniqueConstraint(fields=["organization", "code", "version"], name="ops_process_version_unique")]


class Sop(BaseModel):
    """Only an approved, in-date SOP version may be used for controlled work."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=30)
    version = models.PositiveSmallIntegerField(default=1)
    name = models.CharField(max_length=150)
    process = models.ForeignKey(Process, on_delete=models.SET_NULL, null=True, blank=True, related_name="sops")
    steps = models.JSONField(default=list)
    safety_notes = models.TextField(blank=True)
    evidence_requirements = models.JSONField(default=list, blank=True)
    required_roles = models.JSONField(default=list, blank=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=16, choices=DOC_STATUS, default="draft")
    effective_from = models.DateField(null=True, blank=True)
    review_on = models.DateField(null=True, blank=True)
    document_id = models.UUIDField(null=True, blank=True)
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["code", "-version"]
        constraints = [models.UniqueConstraint(fields=["organization", "code", "version"], name="ops_sop_version_unique")]


class ChecklistTemplate(BaseModel):
    KINDS = [("opening", "Opening"), ("closing", "Closing"), ("service", "Service"), ("inspection", "Inspection"), ("safety", "Safety"), ("partner_visit", "Partner visit"),
             ("field_visit", "Field visit"), ("launch", "Launch"), ("maintenance", "Maintenance"), ("audit", "Operational audit")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=14, choices=KINDS)
    items = models.JSONField(default=list, help_text="[{key, label, required, evidence: none|note|photo|signature, failure_action}]")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="ops_checklist_code_unique")]


class SlaRule(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    key = models.SlugField(max_length=40)
    name = models.CharField(max_length=120)
    work_type = models.CharField(max_length=40, blank=True)
    priority = models.CharField(max_length=8, choices=PRIORITY, blank=True)
    response_minutes = models.PositiveIntegerField(null=True, blank=True)
    completion_minutes = models.PositiveIntegerField()
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="ops_sla_key_unique")]


class WorkItem(BaseModel):
    """Every unit of operational work: task, work order, service operation, field assignment, site visit, inspection."""
    KINDS = [("task", "Task"), ("work_order", "Work order"), ("service", "Service operation"), ("field", "Field assignment"), ("site_visit", "Site visit"),
             ("inspection", "Inspection")]
    FLOW = {"draft": {"ready", "cancelled"}, "ready": {"assigned", "cancelled"}, "assigned": {"accepted", "in_progress", "ready", "blocked", "cancelled"},
            "accepted": {"in_progress", "blocked", "cancelled"}, "in_progress": {"blocked", "pending_review", "completed", "failed"},
            "blocked": {"in_progress", "assigned", "cancelled"}, "pending_review": {"completed", "in_progress", "failed"},
            "completed": set(), "failed": {"ready"}, "cancelled": set()}

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    kind = models.CharField(max_length=12, choices=KINDS, default="task")
    operation_type = models.CharField(max_length=20, default="branch")
    work_type = models.CharField(max_length=40, blank=True)
    title = models.CharField(max_length=200)
    instructions = models.TextField(blank=True)
    location = models.ForeignKey("locations.Location", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    branch = models.ForeignKey("locations.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    service = models.CharField(max_length=30, blank=True)
    process = models.ForeignKey(Process, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    process_version = models.PositiveSmallIntegerField(null=True, blank=True)
    sop = models.ForeignKey(Sop, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    priority = models.CharField(max_length=8, choices=PRIORITY, default="medium")
    status = models.CharField(max_length=16, choices=[(k, k.replace("_", " ").capitalize()) for k in FLOW], default="ready")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    resource_type = models.CharField(max_length=10, choices=RESOURCE, blank=True)
    assignee = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    team = models.ForeignKey("organization.Team", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    planned_start = models.DateTimeField(null=True, blank=True)
    planned_end = models.DateTimeField(null=True, blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    sla_rule = models.ForeignKey(SlaRule, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sla_due = models.DateTimeField(null=True, blank=True)
    sla_state = models.CharField(max_length=10, choices=[("none", "No SLA"), ("ok", "On track"), ("at_risk", "At risk"), ("breached", "Breached"), ("met", "Met")],
                                 default="none")
    breach_reason = models.CharField(max_length=300, blank=True)
    escalation_level = models.PositiveSmallIntegerField(default=0)
    blocked_reason = models.CharField(max_length=300, blank=True)
    depends_on = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="dependents")
    related_type = models.CharField(max_length=40, blank=True)
    related_id = models.CharField(max_length=64, blank=True)
    related_label = models.CharField(max_length=120, blank=True)
    customer_impact = models.BooleanField(default=False)
    checklist = models.JSONField(default=list, blank=True)
    evidence = models.JSONField(default=list, blank=True, help_text="Append-only: [{kind, ref, note, at, by, lat, lng, sha256}].")
    quality_result = models.CharField(max_length=10, blank=True, choices=[("pass", "Pass"), ("fail", "Fail"), ("rework", "Rework")])
    result = models.TextField(blank=True)
    cost_reference = models.CharField(max_length=120, blank=True)
    materials_reference = models.CharField(max_length=200, blank=True)
    asset_reference = models.CharField(max_length=120, blank=True)
    plan = models.ForeignKey("operations.OperatingPlan", on_delete=models.SET_NULL, null=True, blank=True, related_name="work")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="ops_work_number_unique")]
        indexes = [models.Index(fields=["organization", "status", "due_at"], name="ops_work_queue_idx"),
                   models.Index(fields=["assignee", "status"], name="ops_work_assignee_idx"), models.Index(fields=["location", "status"], name="ops_work_location_idx")]


class WorkEvent(BaseModel):
    work = models.ForeignKey(WorkItem, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField(max_length=30)
    summary = models.CharField(max_length=300)
    data = models.JSONField(default=dict, blank=True)
    actor = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["created_at"]


class Incident(BaseModel):
    """Unexpected event that disrupts or threatens operations. Not automatically a customer support case."""
    FLOW = {"logged": {"classified", "assigned"}, "classified": {"assigned"}, "assigned": {"investigating"}, "investigating": {"contained", "resolved"},
            "contained": {"resolved"}, "resolved": {"verified", "investigating"}, "verified": {"closed"}, "closed": {"reviewed"}, "reviewed": set()}
    CATEGORIES = [("outage", "Branch / service outage"), ("failure", "Operational failure"), ("equipment", "Equipment failure"), ("delay", "Major delay"),
                  ("safety", "Safety issue"), ("partner", "Partner failure"), ("system", "System dependency"), ("facility", "Facility problem"),
                  ("customer", "Large customer impact")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=10, choices=CATEGORIES)
    severity = models.CharField(max_length=8, choices=PRIORITY)
    status = models.CharField(max_length=14, choices=[(k, k.capitalize()) for k in FLOW], default="logged")
    description = models.TextField(blank=True)
    location = models.ForeignKey("locations.Location", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    service = models.CharField(max_length=30, blank=True)
    partner = models.ForeignKey("partners.Partner", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    commander = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reviewer = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    teams = models.JSONField(default=list, blank=True)
    impact = models.TextField(blank=True)
    customer_impact = models.BooleanField(default=False)
    partner_impact = models.BooleanField(default=False)
    timeline = models.JSONField(default=list, blank=True)
    resolution = models.TextField(blank=True)
    root_cause = models.JSONField(default=dict, blank=True, help_text="{method: 5_whys|fishbone|pareto, problem, immediate, contributing, root, evidence}")
    support_ticket = models.CharField(max_length=20, blank=True)
    detected_at = models.DateTimeField()
    resolved_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    reported_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-detected_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="ops_incident_number_unique")]


class OpsException(BaseModel):
    """Operational problem that is not (necessarily) an incident."""
    KINDS = [("late", "Late task"), ("missing_resource", "Missing resource"), ("capacity", "Capacity shortage"), ("failed_checklist", "Failed checklist"),
             ("missing_document", "Missing document"), ("partner_unavailable", "Partner not available"), ("deviation", "Process deviation"),
             ("quality", "Quality failure"), ("demand", "Unexpected demand"), ("sla_breach", "SLA breach")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    kind = models.CharField(max_length=20, choices=KINDS)
    title = models.CharField(max_length=200)
    cause = models.TextField(blank=True)
    priority = models.CharField(max_length=8, choices=PRIORITY, default="medium")
    status = models.CharField(max_length=16, choices=[("open", "Open"), ("pending_approval", "Awaiting approval"), ("actioned", "Action in progress"),
                                                      ("resolved", "Resolved"), ("rejected", "Rejected")], default="open")
    action = models.TextField(blank=True)
    deadline = models.DateTimeField(null=True, blank=True)
    resolution = models.TextField(blank=True)
    work = models.ForeignKey(WorkItem, on_delete=models.SET_NULL, null=True, blank=True, related_name="exceptions")
    location = models.ForeignKey("locations.Location", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    raised_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    resolved_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="ops_exception_number_unique")]


class CorrectiveAction(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    kind = models.CharField(max_length=10, choices=[("corrective", "Corrective"), ("preventive", "Preventive")])
    source_type = models.CharField(max_length=12, choices=[("incident", "Incident"), ("exception", "Exception"), ("inspection", "Inspection"), ("audit", "Audit"),
                                                           ("improvement", "Improvement")])
    source_id = models.CharField(max_length=64)
    source_label = models.CharField(max_length=60, blank=True)
    action = models.TextField()
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    due_on = models.DateField()
    status = models.CharField(max_length=12, choices=[("open", "Open"), ("in_progress", "In progress"), ("done", "Done, awaiting verification"),
                                                      ("verified", "Verified"), ("cancelled", "Cancelled")], default="open")
    evidence = models.JSONField(default=list, blank=True)
    verified_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["due_on"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="ops_capa_number_unique")]


class CapacitySlot(BaseModel):
    """Capacity for a location / service / day. Partner capacity is never counted as employee capacity."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    location = models.ForeignKey("locations.Location", on_delete=models.CASCADE, related_name="+")
    service = models.CharField(max_length=30, blank=True)
    resource_type = models.CharField(max_length=10, choices=RESOURCE, default="employee")
    date = models.DateField()
    unit = models.CharField(max_length=20, default="orders")
    available = models.PositiveIntegerField()
    reserved = models.PositiveIntegerField(default=0)
    used = models.PositiveIntegerField(default=0)
    expected_demand = models.PositiveIntegerField(null=True, blank=True)
    source = models.CharField(max_length=40, default="planner")

    class Meta:
        ordering = ["date"]
        constraints = [models.UniqueConstraint(fields=["location", "service", "resource_type", "date"], name="ops_capacity_unique")]


class OperatingPlan(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    kind = models.CharField(max_length=10, choices=[("daily", "Daily"), ("weekly", "Weekly"), ("monthly", "Monthly"), ("seasonal", "Seasonal"), ("launch", "Launch"),
                                                    ("event", "Event"), ("emergency", "Emergency / continuity")])
    title = models.CharField(max_length=200)
    objective = models.TextField(blank=True)
    scope = models.TextField(blank=True)
    locations = models.ManyToManyField("locations.Location", blank=True, related_name="+")
    starts_on = models.DateField()
    ends_on = models.DateField()
    kpis = models.JSONField(default=list, blank=True)
    risks = models.TextField(blank=True)
    dependencies = models.TextField(blank=True)
    readiness = models.JSONField(default=list, blank=True, help_text="[{area, owner_module, status, note}]")
    status = models.CharField(max_length=16, choices=[("draft", "Draft"), ("pending_approval", "Awaiting approval"), ("approved", "Approved"), ("active", "Active"),
                                                      ("completed", "Completed"), ("cancelled", "Cancelled")], default="draft")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    review = models.TextField(blank=True)

    class Meta:
        ordering = ["-starts_on"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="ops_plan_number_unique")]


class Improvement(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    problem = models.TextField()
    current_state = models.TextField(blank=True)
    proposed_state = models.TextField(blank=True)
    expected_benefit = models.JSONField(default=dict, blank=True)
    realized_benefit = models.JSONField(default=dict, blank=True)
    cost_reference = models.CharField(max_length=120, blank=True)
    process = models.ForeignKey(Process, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=16, choices=[("idea", "Idea"), ("pending_approval", "Awaiting approval"), ("approved", "Approved"),
                                                      ("implementing", "Implementing"), ("done", "Done"), ("rejected", "Rejected")], default="idea")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    result = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="ops_improvement_number_unique")]


class Kpi(BaseModel):
    """Configured KPI; `formula` picks a computation from operations.core.KPI_FORMULAS (never free code)."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    key = models.SlugField(max_length=40)
    name = models.CharField(max_length=120)
    definition = models.CharField(max_length=300)
    formula = models.CharField(max_length=30)
    frequency = models.CharField(max_length=8, choices=[("daily", "Daily"), ("weekly", "Weekly"), ("monthly", "Monthly")], default="daily")
    target = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    threshold = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    higher_is_better = models.BooleanField(default=True)
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="ops_kpi_key_unique")]

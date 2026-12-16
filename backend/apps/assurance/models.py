"""Module 17 — Audit: Click's independent assurance and evaluation layer.

Audit owns the audit universe, plans, engagements, programs and procedures, working papers, evidence references, audit
findings, management responses as recorded, corrective-action validation, reports, conclusions and audit history. It
evaluates other modules' records without becoming their source of truth: risks, controls and requirements stay in Risk,
Compliance & Security; contracts and legal holds in Legal; projects in Projects; processes in Operations; partners and
suppliers in Partners & Suppliers; org units and locations in Organization / Locations; files in Documents; approvals in
the workflow engine; users and permissions in Identity & Access. The platform's system audit log (apps.audit) stays the
technical trail — this module is a business assurance function, not a replacement for it.

Independence is structural: the person who prepares a procedure, working paper or finding is never the one who reviews
it; management responds and remediates but never validates; a finding closes only after an auditor validates the fix;
final reports and accepted evidence are frozen (a correction is a new version, the old one is kept)."""

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.organization.models import Organization, OrgUnit

USER = settings.AUTH_USER_MODEL
PRIORITY = [("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]
SEVERITY = [("observation", "Observation"), ("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]
CLASS = [("internal", "Internal"), ("confidential", "Confidential"), ("restricted", "Restricted"), ("audit_confidential", "Audit confidential")]
AUDIT_TYPES = [("operational", "Operational"), ("financial", "Financial"), ("process", "Process"), ("it", "IT"), ("security", "Cybersecurity"),
               ("compliance", "Compliance"), ("hr", "HR"), ("procurement", "Procurement"), ("supply_chain", "Supply chain"), ("customer", "Customer"),
               ("project", "Project"), ("branch", "Branch / location"), ("legal", "Legal & contracts"), ("risk", "Risk & compliance"),
               ("external", "External audit"), ("certification", "Certification audit"), ("regulatory", "Regulatory audit"), ("partner", "Partner audit"),
               ("supplier", "Supplier audit"), ("fraud", "Fraud / special investigation")]
EXTERNAL_TYPES = ("external", "certification", "regulatory")
MONEY = {"max_digits": 16, "decimal_places": 2}


def _num():
    return models.CharField(max_length=24, db_index=True)


def _org():
    return models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")


def _user(name="+"):
    return models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name=name)


def _fk(to, name="+"):
    return models.ForeignKey(to, on_delete=models.SET_NULL, null=True, blank=True, related_name=name)


class AuditPolicy(BaseModel):
    """Per-organization methodology settings. Ratings, conclusions and due dates are configuration, not code."""
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="audit_policy")
    severity_due_days = models.JSONField(default=dict, help_text='Standard due date per severity: {"critical": 30, "high": 60, "medium": 90, "low": 180, "observation": 0}.')
    conclusions = models.JSONField(default=list, help_text='Overall conclusions: [["effective", "Effective"], ["needs_improvement", "Needs improvement"], …].')
    frequency_months = models.JSONField(default=dict, help_text='Audit frequency by priority: {"critical": 12, "high": 18, "medium": 24, "low": 36}.')
    priority_weights = models.JSONField(default=dict, help_text="Weights of the risk-based priority factors (each factor scored 1–5).")
    priority_bands = models.JSONField(default=list, help_text='Score → priority, highest first: [[70, "critical"], [50, "high"], [30, "medium"], [0, "low"]].')
    cooling_off_months = models.PositiveIntegerField(default=12, help_text="An auditor can't audit an area they managed or operated within this period.")
    validation_required = models.JSONField(default=list, help_text="Severities whose closure needs an auditor's validation test (default: all except observation).")
    qa_required = models.BooleanField(default=True, help_text="A quality review must pass before a report goes final.")
    escalation_days = models.JSONField(default=list, help_text="Days overdue → level [owner's manager, audit lead, head of audit].")
    request_reminder_days = models.PositiveIntegerField(default=2)
    retention_years = models.JSONField(default=dict, blank=True, help_text="{audit type: years} — records under a legal hold are never purged.")
    repeat_lookback_years = models.PositiveIntegerField(default=3)


class AEvent(BaseModel):
    """Append-only history of every audit record (alongside the platform audit log)."""
    organization = _org()
    record_type = models.CharField(max_length=30, db_index=True)
    record_id = models.CharField(max_length=64, db_index=True)
    kind = models.CharField(max_length=20)
    from_status = models.CharField(max_length=24, blank=True)
    to_status = models.CharField(max_length=24, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    actor = _user()
    data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]


# =====================================================================================================================
# UNIVERSE & PLANNING
# =====================================================================================================================
class AuditableEntity(BaseModel):
    """One thing that could be audited. It references the authoritative record — it never copies it."""
    KIND = [("process", "Business process"), ("department", "Department"), ("business_unit", "Business unit"), ("legal_entity", "Legal entity"),
            ("location", "Location / branch"), ("product", "Product"), ("service", "Service"), ("application", "Application"), ("system", "System"),
            ("infrastructure", "Infrastructure"), ("project", "Project"), ("partner", "Partner"), ("supplier", "Supplier"), ("third_party", "Third party"),
            ("financial_process", "Financial process"), ("operational_process", "Operational process"), ("security_process", "Security process"),
            ("compliance_area", "Compliance area"), ("risk_area", "Risk area")]
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, choices=KIND)
    description = models.TextField(blank=True)
    owner = _user()
    org_unit = _fk(OrgUnit)
    location = _fk("locations.Location")
    legal_entity = _fk("legal.LegalEntity")
    process = _fk("operations.Process")
    project = _fk("projects.Project")
    external_org = _fk("relationships.ExternalOrganization")
    asset = _fk("grc.SecurityAsset")
    risks = models.ManyToManyField("grc.Risk", blank=True, related_name="audit_entities")
    controls = models.ManyToManyField("grc.Control", blank=True, related_name="audit_entities")
    criticality = models.CharField(max_length=10, choices=PRIORITY, default="medium")
    factors = models.JSONField(default=dict, blank=True, help_text="Risk-based planning factors, each 1–5 (risk level, control weakness, findings, …).")
    priority_score = models.PositiveSmallIntegerField(null=True, blank=True)
    priority = models.CharField(max_length=10, choices=PRIORITY, blank=True)
    priority_basis = models.JSONField(default=list, blank=True, help_text="Why — each factor with its value, source and weight.")
    frequency_months = models.PositiveSmallIntegerField(null=True, blank=True)
    last_audited_on = models.DateField(null=True, blank=True)
    next_audit_due = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=[("active", "Active"), ("retired", "Retired")], default="active")


class AuditPlan(BaseModel):
    FLOW = [("draft", "Draft"), ("risk_assessment", "Risk assessment"), ("planning", "Planning"), ("review", "Management review"),
            ("pending_approval", "Awaiting approval"), ("approved", "Approved"), ("active", "Active"), ("completed", "Completed"),
            ("year_end_review", "Year-end review"), ("closed", "Closed")]
    organization = _org()
    number = _num()
    year = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=200)
    objective = models.TextField(blank=True)
    owner = _user()
    capacity_hours = models.PositiveIntegerField(default=0, help_text="Audit hours available this year.")
    budget_reference = models.CharField(max_length=120, blank=True, help_text="Finance budget line — Finance stays the accounting record.")
    version = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=20, choices=FLOW, default="draft")
    approval = _fk("workflows.ApprovalRequest")
    approved_by = _user()
    approved_on = models.DateField(null=True, blank=True)
    year_end_summary = models.TextField(blank=True)


class PlanChange(BaseModel):
    """A change to an approved plan: always has a reason, an approver and a date. Never silent."""
    KIND = [("add", "Add audit"), ("remove", "Remove audit"), ("reschedule", "Reschedule"), ("scope", "Change scope"), ("priority", "Change priority"),
            ("resources", "Change resources")]
    organization = _org()
    plan = models.ForeignKey(AuditPlan, on_delete=models.CASCADE, related_name="changes")
    engagement = models.ForeignKey("assurance.Engagement", on_delete=models.CASCADE, null=True, blank=True, related_name="plan_changes")
    kind = models.CharField(max_length=10, choices=KIND)
    reason = models.TextField()
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    requested_by = _user()
    status = models.CharField(max_length=10, choices=[("pending", "Awaiting approval"), ("approved", "Approved"), ("rejected", "Rejected"),
                                                      ("applied", "Applied")], default="pending")
    approval = _fk("workflows.ApprovalRequest")
    decided_by = _user()
    decided_on = models.DateField(null=True, blank=True)


class Methodology(BaseModel):
    """Versioned audit methodology. Engagements keep the version that applied when they started."""
    organization = _org()
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)
    version = models.PositiveSmallIntegerField(default=1)
    phases = models.JSONField(default=list, help_text="Ordered phases, e.g. planning → risk assessment → scoping → program → fieldwork → …")
    standards = models.TextField(blank=True, help_text="Standards it follows (e.g. the organization's internal audit charter).")
    owner = _user()
    approved_by = _user()
    effective_on = models.DateField(null=True, blank=True)
    review_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=[("draft", "Draft"), ("approved", "Approved"), ("retired", "Retired")], default="draft")

    class Meta:
        unique_together = [("organization", "code", "version")]


class AuditTemplate(BaseModel):
    """A program template by audit type: the procedures to start from. Copying a template never fills in results."""
    organization = _org()
    audit_type = models.CharField(max_length=14, choices=AUDIT_TYPES)
    name = models.CharField(max_length=120)
    objective = models.TextField(blank=True)
    procedures = models.JSONField(default=list, help_text='[{"title": …, "type": "inspection", "objective": …, "evidence": …}]')
    is_active = models.BooleanField(default=True)


class AuditorProfile(BaseModel):
    """Auditor capabilities and capacity, for staffing recommendations. Internal auditors are users; external auditors
    belong to a firm (an external organization) and only ever see what their engagement shares with them."""
    organization = _org()
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=10, choices=[("internal", "Internal"), ("external", "External"), ("guest", "Guest / specialist")], default="internal")
    firm = _fk("relationships.ExternalOrganization")
    title = models.CharField(max_length=120, blank=True)
    skills = models.JSONField(default=list, blank=True, help_text="finance, it, cybersecurity, compliance, procurement, operations, data, legal, hr, …")
    certifications = models.JSONField(default=list, blank=True)
    capacity_hours = models.PositiveIntegerField(default=1400, help_text="Audit hours available per year.")
    managed_units = models.ManyToManyField(OrgUnit, blank=True, related_name="+", help_text="Areas they managed or operated (independence).")
    managed_until = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = [("organization", "user")]


# =====================================================================================================================
# ENGAGEMENTS
# =====================================================================================================================
class Engagement(BaseModel):
    FLOW = [("proposed", "Proposed"), ("approved", "Approved"), ("scheduled", "Scheduled"), ("planning", "Planning"), ("fieldwork", "Fieldwork"),
            ("review", "Review"), ("draft_report", "Draft report"), ("management_response", "Management response"), ("final_report", "Final report"),
            ("follow_up", "Follow-up"), ("closed", "Closed"), ("cancelled", "Cancelled")]
    PERIOD = [("current", "Current period"), ("previous", "Previous period"), ("custom", "Custom range"), ("event", "Event-based")]
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    audit_type = models.CharField(max_length=14, choices=AUDIT_TYPES)
    plan = models.ForeignKey(AuditPlan, on_delete=models.SET_NULL, null=True, blank=True, related_name="engagements")
    entity = models.ForeignKey(AuditableEntity, on_delete=models.SET_NULL, null=True, blank=True, related_name="engagements")
    methodology = _fk(Methodology)
    methodology_snapshot = models.JSONField(default=dict, blank=True, help_text="Methodology version and phases when the engagement started.")
    template = _fk(AuditTemplate)
    priority = models.CharField(max_length=10, choices=PRIORITY, default="medium")
    objective = models.TextField()
    scope_in = models.TextField(blank=True, help_text="Included processes, systems, departments, locations.")
    scope_out = models.TextField(blank=True, help_text="Excluded areas.")
    population = models.TextField(blank=True, help_text="Transactions / population in scope.")
    criteria = models.JSONField(default=list, blank=True, help_text='What it is assessed against: [{"kind": "policy|regulation|contract|standard|procedure|control|requirement|process", "ref": "…", "title": "…"}]')
    period_kind = models.CharField(max_length=10, choices=PERIOD, default="custom")
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    planned_start = models.DateField(null=True, blank=True)
    planned_end = models.DateField(null=True, blank=True)
    actual_start = models.DateField(null=True, blank=True)
    actual_end = models.DateField(null=True, blank=True)
    budget_hours = models.PositiveIntegerField(default=0)
    cost_reference = models.CharField(max_length=120, blank=True, help_text="Finance reference for external fees — Finance stays the accounting record.")
    lead = _user("+")
    manager = _user("+")
    reviewer = _user("+")
    sponsor = _user("+")
    external_firm = _fk("relationships.ExternalOrganization")
    org_unit = _fk(OrgUnit)
    location = _fk("locations.Location")
    legal_entity = _fk("legal.LegalEntity")
    project = _fk("projects.Project")
    contract = _fk("legal.Contract")
    relationship = _fk("relationships.Relationship")
    risks = models.ManyToManyField("grc.Risk", blank=True, related_name="audit_engagements")
    controls = models.ManyToManyField("grc.Control", blank=True, related_name="audit_engagements")
    requirements = models.ManyToManyField("grc.Requirement", blank=True, related_name="audit_engagements")
    incidents = models.ManyToManyField("grc.SecurityIncident", blank=True, related_name="audit_engagements")
    classification = models.CharField(max_length=20, choices=CLASS, default="internal")
    confidential_reason = models.CharField(max_length=20, blank=True, choices=[("fraud", "Fraud investigation"), ("executive", "Executive matter"),
                                                                               ("security", "Security incident"), ("legal", "Legal matter"),
                                                                               ("employee", "Employee investigation"), ("financial", "Sensitive financial matter")])
    allegation = models.TextField(blank=True, help_text="Fraud engagements: the allegation and its source — never a conclusion about a person.")
    conclusion = models.CharField(max_length=24, blank=True)
    conclusion_note = models.TextField(blank=True)
    conclusion_by = _user()
    status = models.CharField(max_length=20, choices=FLOW, default="proposed")
    cancel_reason = models.CharField(max_length=300, blank=True)
    closure_approval = _fk("workflows.ApprovalRequest")
    lessons = models.TextField(blank=True)


class TeamMember(BaseModel):
    ROLE = [("lead", "Audit lead"), ("auditor", "Auditor"), ("reviewer", "Reviewer"), ("specialist", "Specialist"), ("external", "External auditor"),
            ("observer", "Observer")]
    organization = _org()
    engagement = models.ForeignKey(Engagement, on_delete=models.CASCADE, related_name="team")
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    role = models.CharField(max_length=10, choices=ROLE)
    hours_planned = models.PositiveIntegerField(default=0)
    declaration = models.JSONField(default=dict, blank=True, help_text="conflict, previous_ownership, operational_involvement, personal_relationship, other, note")
    declared_on = models.DateField(null=True, blank=True)
    independence = models.CharField(max_length=10, choices=[("pending", "Declaration pending"), ("clear", "No conflict"), ("conflict", "Conflict — can't serve"),
                                                            ("waived", "Conflict waived by head of audit")], default="pending")
    waived_by = _user()
    waiver_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        unique_together = [("engagement", "user")]


class ScopeChange(BaseModel):
    """Every scope change is recorded; after fieldwork starts it needs the head of audit's approval."""
    organization = _org()
    engagement = models.ForeignKey(Engagement, on_delete=models.CASCADE, related_name="scope_changes")
    field = models.CharField(max_length=20)
    before = models.TextField(blank=True)
    after = models.TextField(blank=True)
    reason = models.TextField()
    requested_by = _user()
    status = models.CharField(max_length=10, choices=[("applied", "Applied"), ("pending", "Awaiting approval"), ("rejected", "Rejected")], default="applied")
    approval = _fk("workflows.ApprovalRequest")


class ScopeLimitation(BaseModel):
    """Evidence the auditors could not get — never hidden; it shapes the conclusion."""
    organization = _org()
    engagement = models.ForeignKey(Engagement, on_delete=models.CASCADE, related_name="limitations")
    requested_evidence = models.CharField(max_length=300)
    reason = models.TextField()
    impact = models.TextField()
    alternative_procedure = models.TextField(blank=True)
    management_response = models.TextField(blank=True)
    conclusion_impact = models.CharField(max_length=14, choices=[("none", "No impact"), ("qualified", "Qualifies the conclusion"),
                                                                 ("no_conclusion", "Prevents a conclusion")], default="qualified")
    significant = models.BooleanField(default=False)
    recorded_by = _user()


class TimeEntry(BaseModel):
    """Audit hours for capacity and engagement tracking. Not payroll."""
    organization = _org()
    engagement = models.ForeignKey(Engagement, on_delete=models.CASCADE, related_name="time")
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    on = models.DateField()
    hours = models.DecimalField(max_digits=5, decimal_places=2)
    activity = models.CharField(max_length=12, choices=[("planning", "Planning"), ("fieldwork", "Fieldwork"), ("review", "Review"), ("reporting", "Reporting"),
                                                        ("follow_up", "Follow-up"), ("admin", "Administration")], default="fieldwork")
    note = models.CharField(max_length=200, blank=True)


# =====================================================================================================================
# FIELDWORK
# =====================================================================================================================
class Procedure(BaseModel):
    """One step of the audit program. Performed by an auditor; reviewed by someone else."""
    TYPE = [("inquiry", "Inquiry"), ("observation", "Observation"), ("inspection", "Inspection"), ("reperformance", "Re-performance"),
            ("analytical", "Analytical review"), ("sampling", "Sampling"), ("walkthrough", "Walkthrough"), ("config_review", "Configuration review"),
            ("data_analysis", "Data analysis"), ("control_test", "Control test")]
    RESULT = [("pass", "Pass"), ("pass_exception", "Pass with exception"), ("fail", "Fail"), ("not_applicable", "Not applicable"),
              ("unable", "Unable to test")]
    FLOW = [("planned", "Planned"), ("in_progress", "In progress"), ("performed", "Performed"), ("reviewed", "Reviewed"), ("returned", "Returned for rework")]
    organization = _org()
    number = _num()
    engagement = models.ForeignKey(Engagement, on_delete=models.CASCADE, related_name="procedures")
    sequence = models.PositiveSmallIntegerField(default=0)
    title = models.CharField(max_length=200)
    procedure_type = models.CharField(max_length=14, choices=TYPE)
    objective = models.TextField(blank=True)
    criteria = models.TextField(blank=True)
    control = models.ForeignKey("grc.Control", on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_procedures")
    risk = models.ForeignKey("grc.Risk", on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_procedures")
    requirement = models.ForeignKey("grc.Requirement", on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_procedures")
    assigned_to = _user()
    evidence_required = models.TextField(blank=True)
    design_assessment = models.CharField(max_length=14, blank=True, choices=[("adequate", "Adequately designed"), ("deficient", "Design deficiency")])
    result = models.CharField(max_length=14, choices=RESULT, blank=True)
    result_note = models.TextField(blank=True, help_text="Required for exceptions, failures and 'unable to test'.")
    conclusion = models.TextField(blank=True)
    hours_planned = models.DecimalField(max_digits=6, decimal_places=1, default=0)
    performed_by = _user()
    performed_on = models.DateField(null=True, blank=True)
    reviewed_by = _user()
    reviewed_on = models.DateField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=FLOW, default="planned")


class Sample(BaseModel):
    METHOD = [("random", "Random"), ("systematic", "Systematic"), ("judgmental", "Judgmental"), ("stratified", "Stratified"), ("statistical", "Statistical")]
    organization = _org()
    number = _num()
    engagement = models.ForeignKey(Engagement, on_delete=models.CASCADE, related_name="samples")
    procedure = models.ForeignKey(Procedure, on_delete=models.SET_NULL, null=True, blank=True, related_name="samples")
    population = models.CharField(max_length=200, help_text="What the population is and where it comes from.")
    population_size = models.PositiveIntegerField(default=0)
    population_items = models.JSONField(default=list, blank=True, help_text="References of the population items (ids / document numbers) when sampling here.")
    sample_size = models.PositiveIntegerField(default=0)
    method = models.CharField(max_length=12, choices=METHOD)
    selection = models.TextField(blank=True, help_text="How items were selected (and why, for judgmental samples).")
    seed = models.PositiveIntegerField(null=True, blank=True, help_text="Random seed so the selection can be reproduced.")
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    selected = models.JSONField(default=list, blank=True)
    results = models.JSONField(default=list, blank=True, help_text='[{"item": "…", "result": "pass|exception", "note": "…"}]')
    exceptions = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=10, choices=[("planned", "Planned"), ("selected", "Selected"), ("tested", "Tested")], default="planned")


class WorkingPaper(BaseModel):
    """Structured working papers. Restricted to the engagement team and audit reviewers; a reviewed paper is locked —
    corrections are a new version that supersedes it."""
    KIND = [("planning", "Planning note"), ("test_sheet", "Test sheet"), ("analysis", "Analysis"), ("walkthrough", "Walkthrough"),
            ("process_map", "Process map"), ("calculation", "Calculation"), ("data_analytics", "Data analytics"), ("conclusion", "Conclusion"),
            ("other", "Other")]
    organization = _org()
    number = _num()
    engagement = models.ForeignKey(Engagement, on_delete=models.CASCADE, related_name="papers")
    procedure = models.ForeignKey(Procedure, on_delete=models.SET_NULL, null=True, blank=True, related_name="papers")
    kind = models.CharField(max_length=14, choices=KIND)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    structure = models.JSONField(default=dict, blank=True, help_text="Walkthrough: process → person → system → input → activity → control → output → evidence → "
                                                                     "exceptions. Process map: owner, inputs, outputs, controls, systems, risks, suppliers, customers.")
    evidence_refs = models.JSONField(default=list, blank=True)
    version = models.PositiveSmallIntegerField(default=1)
    supersedes = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    prepared_by = _user()
    reviewed_by = _user()
    reviewed_on = models.DateField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=[("draft", "Draft"), ("prepared", "Ready for review"), ("reviewed", "Reviewed"),
                                                      ("returned", "Returned"), ("superseded", "Superseded")], default="draft")


class Interview(BaseModel):
    organization = _org()
    number = _num()
    engagement = models.ForeignKey(Engagement, on_delete=models.CASCADE, related_name="interviews")
    procedure = models.ForeignKey(Procedure, on_delete=models.SET_NULL, null=True, blank=True, related_name="interviews")
    interviewee = _user()
    interviewee_name = models.CharField(max_length=120, blank=True, help_text="If not a Business OS user.")
    interviewee_role = models.CharField(max_length=120, blank=True)
    held_on = models.DateField()
    auditor = _user()
    topic = models.CharField(max_length=200)
    notes = models.TextField(blank=True, help_text="Restricted to the engagement team.")
    evidence_refs = models.JSONField(default=list, blank=True)
    follow_ups = models.TextField(blank=True)
    sensitive = models.BooleanField(default=False)


class EvidenceRequest(BaseModel):
    """Auditors ask business owners for evidence. Owners respond; the auditor accepts or rejects. Overdue requests
    escalate — they never become a finding without an auditor's assessment."""
    FLOW = [("requested", "Requested"), ("acknowledged", "Acknowledged"), ("in_progress", "In progress"), ("submitted", "Submitted"),
            ("under_review", "Under review"), ("accepted", "Accepted"), ("rejected", "Rejected"), ("resubmission", "Resubmission required"),
            ("closed", "Closed")]
    organization = _org()
    number = _num()
    engagement = models.ForeignKey(Engagement, on_delete=models.CASCADE, related_name="requests")
    procedure = models.ForeignKey(Procedure, on_delete=models.SET_NULL, null=True, blank=True, related_name="requests")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    evidence_required = models.TextField()
    owner = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    requested_by = _user()
    due_on = models.DateField()
    priority = models.CharField(max_length=10, choices=PRIORITY, default="medium")
    response = models.TextField(blank=True)
    review_note = models.TextField(blank=True)
    escalation_level = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=14, choices=FLOW, default="requested")


class AuditEvidence(BaseModel):
    """Evidence index. Points at a document (Documents) or a system record; never stored twice. Accepted evidence is
    frozen — a replacement is a new version and the old one is kept. Views of confidential evidence are logged."""
    KIND = [("document", "Document"), ("report", "Report"), ("export", "System export"), ("screenshot", "Screenshot"), ("interview", "Interview record"),
            ("log", "Log"), ("sample", "Transaction sample"), ("configuration", "Configuration"), ("approval", "Approval"), ("contract", "Contract"),
            ("policy", "Policy"), ("observation", "Observation")]
    organization = _org()
    number = _num()
    engagement = models.ForeignKey(Engagement, on_delete=models.CASCADE, related_name="evidence")
    procedure = models.ForeignKey(Procedure, on_delete=models.SET_NULL, null=True, blank=True, related_name="evidence")
    request = models.ForeignKey(EvidenceRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name="evidence")
    finding = models.ForeignKey("assurance.AuditFinding", on_delete=models.SET_NULL, null=True, blank=True, related_name="evidence")
    action = models.ForeignKey("assurance.AuditAction", on_delete=models.SET_NULL, null=True, blank=True, related_name="evidence")
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=14, choices=KIND)
    description = models.TextField(blank=True)
    document = models.ForeignKey("documents.Document", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reference = models.CharField(max_length=200, blank=True, help_text="System record / report reference.")
    source = models.CharField(max_length=120, blank=True)
    collected_on = models.DateField()
    provided_by = _user()
    uploaded_by = _user()
    classification = models.CharField(max_length=20, choices=CLASS, default="internal")
    version = models.PositiveSmallIntegerField(default=1)
    supersedes = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sha256 = models.CharField(max_length=64, blank=True)
    shared_externally = models.BooleanField(default=False, help_text="Visible to the engagement's external auditors.")
    status = models.CharField(max_length=12, choices=[("submitted", "Submitted"), ("accepted", "Accepted"), ("rejected", "Rejected"),
                                                      ("superseded", "Superseded")], default="submitted")
    reviewed_by = _user()


# =====================================================================================================================
# FINDINGS, RESPONSES, ACTIONS, VALIDATION
# =====================================================================================================================
class AuditFinding(BaseModel):
    FLOW = [("draft", "Draft"), ("open", "Issued"), ("management_response", "Management response"), ("action_in_progress", "Action in progress"),
            ("action_complete", "Action complete"), ("awaiting_validation", "Awaiting validation"), ("validated", "Validated"), ("closed", "Closed"),
            ("accepted_risk", "Risk accepted"), ("reopened", "Reopened")]
    ROOT = [("people", "People"), ("process", "Process"), ("technology", "Technology"), ("control_design", "Control design"),
            ("control_operation", "Control operation"), ("third_party", "Third party"), ("governance", "Governance / oversight"), ("data", "Data")]
    organization = _org()
    number = _num()
    engagement = models.ForeignKey(Engagement, on_delete=models.CASCADE, related_name="findings")
    procedure = models.ForeignKey(Procedure, on_delete=models.SET_NULL, null=True, blank=True, related_name="findings")
    entity = models.ForeignKey(AuditableEntity, on_delete=models.SET_NULL, null=True, blank=True, related_name="findings")
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=40, blank=True)
    criteria = models.TextField(help_text="What should have happened.")
    condition = models.TextField(help_text="What actually happened.")
    cause = models.TextField(blank=True, help_text="Why the gap occurred.")
    effect = models.TextField(blank=True, help_text="What is or could be the impact.")
    risk_statement = models.TextField(blank=True, help_text="Why it matters.")
    recommendation = models.TextField(blank=True)
    severity = models.CharField(max_length=12, choices=SEVERITY)
    rating_factors = models.JSONField(default=dict, blank=True, help_text="likelihood, impact, control_failure, criticality, regulatory, security (1–5).")
    root_cause_category = models.CharField(max_length=18, choices=ROOT, blank=True)
    root_cause_method = models.CharField(max_length=16, blank=True, choices=[("five_whys", "5 Whys"), ("fishbone", "Fishbone"), ("process", "Process analysis"),
                                                                            ("control_failure", "Control failure analysis"), ("ppt", "People / process / technology")])
    root_cause_analysis = models.JSONField(default=dict, blank=True)
    owner = _user()
    org_unit = _fk(OrgUnit)
    location = _fk("locations.Location")
    control = models.ForeignKey("grc.Control", on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_findings")
    risk = models.ForeignKey("grc.Risk", on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_findings")
    requirement = models.ForeignKey("grc.Requirement", on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_findings")
    grc_action = models.ForeignKey("grc.CorrectiveAction", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                   help_text="Where remediation is governed in Risk & Compliance.")
    due_on = models.DateField(null=True, blank=True)
    original_due_on = models.DateField(null=True, blank=True)
    due_basis = models.CharField(max_length=12, choices=[("standard", "Standard"), ("risk_based", "Risk-based"), ("agreed", "Management-approved")], default="standard")
    management_position = models.CharField(max_length=10, blank=True, choices=[("agree", "Agree"), ("partial", "Partially agree"), ("disagree", "Disagree")])
    disagreement = models.JSONField(default=dict, blank=True, help_text="management, auditor, reviewer_decision, escalated, report_treatment — never erased.")
    repeat_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="repeats")
    repeat_candidates = models.JSONField(default=list, blank=True, help_text="Similar earlier findings suggested by the system; an auditor confirms.")
    raised_by = _user()
    reviewed_by = _user()
    issued_on = models.DateField(null=True, blank=True)
    closed_on = models.DateField(null=True, blank=True)
    closed_by = _user()
    reopen_count = models.PositiveSmallIntegerField(default=0)
    escalated = models.BooleanField(default=False)
    shared_externally = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=FLOW, default="draft")


class ManagementResponse(BaseModel):
    """Management's formal response. Disagreement is recorded, never hidden; later responses don't erase earlier ones."""
    organization = _org()
    finding = models.ForeignKey(AuditFinding, on_delete=models.CASCADE, related_name="responses")
    position = models.CharField(max_length=10, choices=[("agree", "Agree"), ("partial", "Partially agree"), ("disagree", "Disagree")])
    disputes = models.JSONField(default=list, blank=True, help_text="finding, severity, recommendation")
    explanation = models.TextField()
    action_plan = models.TextField(blank=True)
    action_owner = _user()
    target_date = models.DateField(null=True, blank=True)
    responded_by = _user()
    auditor_position = models.TextField(blank=True)
    reviewer_decision = models.TextField(blank=True)
    reviewer = _user()
    status = models.CharField(max_length=12, choices=[("submitted", "Submitted"), ("accepted", "Accepted by audit"), ("challenged", "Challenged by audit"),
                                                      ("escalated", "Escalated")], default="submitted")


class AuditAction(BaseModel):
    """Management's corrective action. 'Complete' is management's claim — only an auditor's validation closes the finding."""
    FLOW = [("planned", "Planned"), ("in_progress", "In progress"), ("complete", "Complete (management)"), ("validated", "Validated"),
            ("not_effective", "Not effective"), ("overdue", "Overdue"), ("cancelled", "Cancelled")]
    organization = _org()
    number = _num()
    finding = models.ForeignKey(AuditFinding, on_delete=models.CASCADE, related_name="actions")
    title = models.CharField(max_length=200)
    root_cause = models.TextField(blank=True)
    plan = models.TextField()
    owner = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    supporting_team = models.CharField(max_length=200, blank=True)
    priority = models.CharField(max_length=10, choices=PRIORITY, default="medium")
    dependencies = models.TextField(blank=True)
    due_on = models.DateField()
    original_due_on = models.DateField(null=True, blank=True)
    progress = models.PositiveSmallIntegerField(default=0)
    implementation_note = models.TextField(blank=True)
    completed_on = models.DateField(null=True, blank=True)
    escalation_level = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=14, choices=FLOW, default="planned")


class DueDateExtension(BaseModel):
    """A deadline never changes silently: original date, new date, reason, risk, approver and history."""
    organization = _org()
    number = _num()
    finding = models.ForeignKey(AuditFinding, on_delete=models.CASCADE, related_name="extensions")
    action = models.ForeignKey(AuditAction, on_delete=models.CASCADE, null=True, blank=True, related_name="extensions")
    original_due_on = models.DateField()
    new_due_on = models.DateField()
    reason = models.TextField()
    risk = models.TextField(help_text="The risk of leaving the issue open longer.")
    requested_by = _user()
    approval = _fk("workflows.ApprovalRequest")
    decided_by = _user()
    status = models.CharField(max_length=10, choices=[("pending", "Awaiting approval"), ("approved", "Approved"), ("rejected", "Rejected"),
                                                      ("cancelled", "Withdrawn")], default="pending")


class Validation(BaseModel):
    """The auditor's independent test that remediation works. Not effective → the finding reopens."""
    organization = _org()
    number = _num()
    finding = models.ForeignKey(AuditFinding, on_delete=models.CASCADE, related_name="validations")
    test_performed = models.TextField()
    evidence = models.ManyToManyField(AuditEvidence, blank=True, related_name="validations")
    result = models.CharField(max_length=14, choices=[("effective", "Remediation effective"), ("partially", "Partially effective"),
                                                      ("not_effective", "Not effective")])
    conclusion = models.TextField()
    auditor = _user()
    performed_on = models.DateField()


# =====================================================================================================================
# REPORTING, QUALITY, COMMITTEE
# =====================================================================================================================
class AuditReport(BaseModel):
    """Draft → quality review → management review → final. A final report is frozen with a hash of its content; a
    correction is a new version that supersedes it."""
    FLOW = [("draft", "Draft"), ("qa_review", "Quality review"), ("management_review", "Management review"), ("pending_approval", "Awaiting approval"),
            ("final", "Final"), ("superseded", "Superseded")]
    KIND = [("engagement", "Engagement report"), ("executive", "Executive summary"), ("committee", "Audit committee report")]
    organization = _org()
    number = _num()
    engagement = models.ForeignKey(Engagement, on_delete=models.CASCADE, null=True, blank=True, related_name="reports")
    kind = models.CharField(max_length=10, choices=KIND, default="engagement")
    title = models.CharField(max_length=200)
    version = models.PositiveSmallIntegerField(default=1)
    executive_summary = models.TextField(blank=True)
    methodology = models.TextField(blank=True)
    overall_conclusion = models.CharField(max_length=24, blank=True)
    conclusion_rationale = models.TextField(blank=True)
    positive_observations = models.TextField(blank=True)
    limitations = models.TextField(blank=True)
    distribution = models.TextField(blank=True)
    snapshot = models.JSONField(default=dict, blank=True, help_text="Frozen content at finalization (objective, scope, period, findings, responses, actions).")
    sha256 = models.CharField(max_length=64, blank=True)
    supersedes = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    prepared_by = _user()
    approval = _fk("workflows.ApprovalRequest")
    finalized_by = _user()
    finalized_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=18, choices=FLOW, default="draft")


class QualityReview(BaseModel):
    STAGE = [("planning", "Planning"), ("evidence", "Evidence"), ("testing", "Testing"), ("findings", "Findings"), ("report", "Report"), ("closure", "Closure")]
    organization = _org()
    engagement = models.ForeignKey(Engagement, on_delete=models.CASCADE, related_name="quality_reviews")
    stage = models.CharField(max_length=10, choices=STAGE)
    checklist = models.JSONField(default=list, blank=True, help_text="System checks (with their basis) plus the reviewer's own.")
    result = models.CharField(max_length=12, choices=[("pass", "Pass"), ("needs_work", "Needs work")])
    notes = models.TextField(blank=True)
    reviewer = _user()
    reviewed_on = models.DateField()


class CommitteeItem(BaseModel):
    """An item for the audit committee. Meetings themselves live in Risk & Compliance governance (one meetings register)."""
    KIND = [("plan", "Audit plan"), ("report", "Audit report"), ("finding", "Major finding"), ("overdue", "Overdue remediation"),
            ("disagreement", "Management disagreement"), ("limitation", "Scope limitation"), ("risk_acceptance", "Risk acceptance"),
            ("executive_action", "Executive action"), ("other", "Other")]
    organization = _org()
    number = _num()
    kind = models.CharField(max_length=18, choices=KIND)
    title = models.CharField(max_length=200)
    summary = models.TextField(blank=True)
    engagement = models.ForeignKey(Engagement, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    finding = models.ForeignKey(AuditFinding, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    report = models.ForeignKey(AuditReport, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    plan = models.ForeignKey(AuditPlan, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    meeting = models.ForeignKey("grc.GovMeeting", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    decision = models.TextField(blank=True)
    raised_by = _user()
    status = models.CharField(max_length=10, choices=[("proposed", "Proposed"), ("tabled", "Tabled"), ("noted", "Noted"), ("decided", "Decided"),
                                                      ("follow_up", "Follow-up")], default="proposed")

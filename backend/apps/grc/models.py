"""Module 16 — Risk, Compliance & Security: Click's governance, control, assurance and security management layer.

Three linked but distinct domains:
  * Risk — what can go wrong: categories, appetite, risks with inherent / residual / target ratings, assessments (the
    trend history), treatments, time-boxed acceptances, emerging risks and KRIs fed from source systems.
  * Compliance — what must Click comply with and can it prove it: frameworks, requirements (with human applicability
    review), regulatory obligations, policies (versioned, acknowledged), the control library mapped many-to-many to
    requirements and risks, control tests, evidence, assessments, findings, corrective actions, exceptions, certifications.
  * Security — how Click protects people, systems and data: security assets and data assets, threats, vulnerabilities,
    alerts, security incidents (response team, evidence chain of custody, privacy / legal review), security assessments.
Plus third-party risk profiles, business continuity (BIA, plans, recovery tests, crises) and governance (committees,
meetings, decisions, awareness campaigns).

References, never copies: users, roles and access (Identity & Access — the source of truth for authorization), org units
and locations, external organizations and relationships (Partners & Suppliers), contracts and matters (Legal),
projects (project risks stay in Projects; a GRC risk can reference them), operational processes and incidents
(Operations), documents (Documents), approvals (workflows). Never stores secrets: assets record that a secret exists and
its rotation status, never its value. Formal internal audit engagements live in the Audit module."""

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.organization.models import Organization, OrgUnit

USER = settings.AUTH_USER_MODEL
LEVEL = [("very_low", "Very low"), ("low", "Low"), ("moderate", "Moderate"), ("high", "High"), ("critical", "Critical")]
SEV = [("informational", "Informational"), ("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]
FSEV = [("observation", "Observation"), ("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]
CRIT = [("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]
CLASS = [("public", "Public"), ("internal", "Internal"), ("confidential", "Confidential"), ("restricted", "Restricted"),
         ("highly_restricted", "Highly restricted")]
DOMAIN = [("enterprise", "Enterprise / corporate"), ("ride", "Ride"), ("food", "Food"), ("services", "Services"), ("hotels", "Hotels"), ("travel", "Travel"),
          ("shows", "Shows"), ("shop", "Shop"), ("pharmacy", "Pharmacy"), ("parcel", "Parcel"), ("partners", "Partner businesses"), ("drivers", "Drivers"),
          ("providers", "Service providers"), ("customers", "Customers"), ("payments", "Payments"), ("logistics", "Logistics"),
          ("marketplace", "Marketplace"), ("sponsored", "Sponsored discovery"), ("customer_data", "Customer data"), ("partner_data", "Partner data"),
          ("technology", "Technology / platform"), ("business_os", "Business OS")]
OWNERSHIP = [("click", "Click-owned activity"), ("shared", "Marketplace / mediator — shared"), ("third_party", "Third-party-operated (Click keeps governance duties)")]
MONEY = {"max_digits": 16, "decimal_places": 2}


def _num():
    return models.CharField(max_length=24, db_index=True)


def _org():
    return models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")


def _user(name="+", null=True):
    return models.ForeignKey(USER, on_delete=models.PROTECT if not null else models.SET_NULL, null=null, blank=null, related_name=name)


def _fk(to, null=True):
    return models.ForeignKey(to, on_delete=models.SET_NULL if null else models.PROTECT, null=null, blank=null, related_name="+")


class GrcPolicy(BaseModel):
    """Per-organization configuration. Nothing here is company policy until an administrator sets it."""
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="grc_policy")
    likelihood_labels = models.JSONField(default=list, help_text="5 labels, 1 → 5.")
    impact_labels = models.JSONField(default=list, help_text="5 labels, 1 → 5.")
    scoring = models.CharField(max_length=20, default="multiply", choices=[("multiply", "Likelihood × impact"), ("weighted", "Weighted sum"),
                                                                           ("max", "Highest of likelihood / impact")])
    weights = models.JSONField(default=dict, blank=True, help_text='Weighted model: {"likelihood": 0.5, "impact": 0.5}.')
    bands = models.JSONField(default=list, help_text='Score → level, highest first: [[20, "critical"], [12, "high"], [6, "moderate"], [3, "low"], [0, "very_low"]].')
    acceptance_authority = models.JSONField(default=dict, help_text='{"high": "executive", "critical": "executive"} — who must approve accepting a risk at this residual level.')
    acceptance_max_days = models.PositiveIntegerField(default=365)
    exception_max_days = models.PositiveIntegerField(default=180)
    independent_testing = models.BooleanField(default=True, help_text="Control owners can't test their own key controls.")
    vuln_sla_days = models.JSONField(default=dict, help_text='{"critical": 7, "high": 30, "medium": 90, "low": 180, "informational": 365}.')
    escalation_days = models.JSONField(default=list, help_text="Days overdue → level [owner's manager, function head, executive].")
    concentration_pct = models.PositiveIntegerField(default=60, help_text="Flag when one provider carries this share of a service type.")
    posture_weights = models.JSONField(default=dict, blank=True)
    retention = models.JSONField(default=dict, blank=True, help_text="{record type: years}.")
    test_overdue_grace_days = models.PositiveIntegerField(default=14)


class GEvent(BaseModel):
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
# RISK
# =====================================================================================================================
class RiskCategory(BaseModel):
    organization = _org()
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=80)
    security = models.BooleanField(default=False, help_text="Acceptance of risks in this category follows the security route.")
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = [("organization", "code")]
        ordering = ["name"]

    def __str__(self):
        return self.name


class RiskAppetite(BaseModel):
    organization = _org()
    number = _num()
    category = models.ForeignKey(RiskCategory, on_delete=models.CASCADE, null=True, blank=True, related_name="appetites")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    statement = models.TextField()
    tolerance = models.CharField(max_length=12, choices=LEVEL, help_text="Highest residual level accepted without escalation.")
    threshold_score = models.PositiveIntegerField(help_text="Residual score above which the risk is outside appetite.")
    escalation_score = models.PositiveIntegerField(help_text="Residual score at which it goes to the executive.")
    owner = _user()
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "Draft"), ("approved", "Approved"), ("retired", "Retired")])
    approved_by = _user()
    review_on = models.DateField(null=True, blank=True)

    @property
    def title(self):
        return f"{self.category.name if self.category_id else 'Enterprise'}{' · ' + self.org_unit.name if self.org_unit_id else ''}"


class Risk(BaseModel):
    STATUS = [("identified", "Identified"), ("assessed", "Assessed"), ("treatment", "Treatment decided"), ("mitigating", "Mitigating"),
              ("monitoring", "Monitoring"), ("accepted", "Accepted"), ("closed", "Closed")]
    TREATMENT = [("avoid", "Avoid"), ("reduce", "Reduce"), ("transfer", "Transfer"), ("accept", "Accept"), ("share", "Share")]
    TREND = [("increasing", "Increasing"), ("stable", "Stable"), ("decreasing", "Decreasing"), ("unknown", "Unknown")]
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.ForeignKey(RiskCategory, on_delete=models.PROTECT, related_name="risks")
    business_domain = models.CharField(max_length=20, choices=DOMAIN, default="enterprise")
    ownership = models.CharField(max_length=12, choices=OWNERSHIP, default="click")
    shared_with = models.CharField(max_length=200, blank=True, help_text="Who shares the risk (partner, supplier, carrier, customer).")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    location = models.ForeignKey("locations.Location", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    owner = _user()
    control_owner = _user()
    identified_on = models.DateField(null=True, blank=True)
    source = models.CharField(max_length=120, blank=True)
    emerging = models.BooleanField(default=False)
    signal = models.TextField(blank=True, help_text="Emerging risk: what was noticed and where.")
    monitoring_plan = models.TextField(blank=True)
    # inherent (before controls) / residual (after controls) / target (expected after treatment) — never interchangeable
    inherent_likelihood = models.PositiveSmallIntegerField(null=True, blank=True)
    inherent_impact = models.PositiveSmallIntegerField(null=True, blank=True)
    inherent_score = models.PositiveIntegerField(null=True, blank=True)
    inherent_level = models.CharField(max_length=12, choices=LEVEL, blank=True)
    residual_likelihood = models.PositiveSmallIntegerField(null=True, blank=True)
    residual_impact = models.PositiveSmallIntegerField(null=True, blank=True)
    residual_score = models.PositiveIntegerField(null=True, blank=True)
    residual_level = models.CharField(max_length=12, choices=LEVEL, blank=True)
    target_likelihood = models.PositiveSmallIntegerField(null=True, blank=True)
    target_impact = models.PositiveSmallIntegerField(null=True, blank=True)
    target_score = models.PositiveIntegerField(null=True, blank=True)
    target_level = models.CharField(max_length=12, choices=LEVEL, blank=True)
    velocity = models.CharField(max_length=10, blank=True, choices=[("slow", "Slow (months)"), ("moderate", "Moderate (weeks)"), ("fast", "Fast (days)"),
                                                                     ("immediate", "Immediate")])
    exposure = models.DecimalField(null=True, blank=True, **MONEY, help_text="Financial exposure reference (Finance owns the figures).")
    existing_controls = models.TextField(blank=True)
    treatment = models.CharField(max_length=10, choices=TREATMENT, blank=True)
    treatment_plan = models.TextField(blank=True)
    due_on = models.DateField(null=True, blank=True)
    next_review_on = models.DateField(null=True, blank=True)
    trend = models.CharField(max_length=12, choices=TREND, default="unknown")
    outside_appetite = models.BooleanField(default=False)
    classification = models.CharField(max_length=20, choices=CLASS, default="internal")
    status = models.CharField(max_length=12, choices=STATUS, default="identified", db_index=True)
    # links — references, never copies
    process = models.ForeignKey("operations.Process", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    project = models.ForeignKey("projects.Project", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    project_risk = models.ForeignKey("projects.ProjectRisk", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                     help_text="The authoritative project risk this enterprise risk escalates.")
    contract = models.ForeignKey("legal.Contract", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    relationship = models.ForeignKey("relationships.Relationship", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    asset = models.ForeignKey("grc.SecurityAsset", on_delete=models.SET_NULL, null=True, blank=True, related_name="risks")
    incident = models.ForeignKey("grc.SecurityIncident", on_delete=models.SET_NULL, null=True, blank=True, related_name="risks")
    escalation_level = models.PositiveSmallIntegerField(default=0)
    closed_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        indexes = [models.Index(fields=["organization", "status", "residual_level"])]


class RiskAssessment(BaseModel):
    """One assessment of a risk. The series of these is the trend; a trend needs two comparable assessments."""
    organization = _org()
    risk = models.ForeignKey(Risk, on_delete=models.CASCADE, related_name="assessments")
    assessed_by = _user()
    assessed_on = models.DateField()
    reason = models.CharField(max_length=40, default="periodic", choices=[("initial", "Initial"), ("periodic", "Periodic review"), ("incident", "Major incident"),
                                                                          ("control_failure", "Control failure"), ("business_change", "Business / product change"),
                                                                          ("regulation", "Regulation change"), ("third_party", "Third-party change"),
                                                                          ("exposure", "Financial exposure change"), ("kri", "KRI breach")])
    inherent_likelihood = models.PositiveSmallIntegerField()
    inherent_impact = models.PositiveSmallIntegerField()
    residual_likelihood = models.PositiveSmallIntegerField()
    residual_impact = models.PositiveSmallIntegerField()
    inherent_score = models.PositiveIntegerField()
    residual_score = models.PositiveIntegerField()
    residual_level = models.CharField(max_length=12, choices=LEVEL)
    control_effectiveness = models.CharField(max_length=20, blank=True)
    velocity = models.CharField(max_length=10, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-assessed_on", "-created_at"]


class RiskTreatment(BaseModel):
    organization = _org()
    number = _num()
    risk = models.ForeignKey(Risk, on_delete=models.CASCADE, related_name="treatments")
    strategy = models.CharField(max_length=10, choices=Risk.TREATMENT)
    title = models.CharField(max_length=200)
    owner = _user()
    due_on = models.DateField()
    expected_outcome = models.TextField(blank=True)
    cost_reference = models.DecimalField(null=True, blank=True, **MONEY)
    target_score = models.PositiveIntegerField(null=True, blank=True, help_text="Residual score expected once done.")
    evidence = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=12, default="planned", choices=[("planned", "Planned"), ("in_progress", "In progress"), ("implemented", "Implemented"),
                                                                        ("verified", "Verified"), ("cancelled", "Cancelled"), ("overdue", "Overdue")])
    verified_by = _user()


class RiskAcceptance(BaseModel):
    organization = _org()
    number = _num()
    risk = models.ForeignKey(Risk, on_delete=models.PROTECT, related_name="acceptances")
    route = models.CharField(max_length=10, default="business", choices=[("business", "Business risk"), ("security", "Security risk")])
    residual_level = models.CharField(max_length=12, choices=LEVEL, help_text="Level at the time of the request.")
    reason = models.TextField()
    justification = models.TextField()
    compensating_controls = models.TextField(blank=True)
    starts_on = models.DateField()
    expires_on = models.DateField(help_text="Acceptance is never permanent.")
    requested_by = _user()
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved_by = _user()
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "Draft"), ("pending", "Pending approval"), ("approved", "Approved"),
                                                                       ("rejected", "Rejected"), ("expired", "Expired"), ("revoked", "Revoked")])

    @property
    def title(self):
        return f"Accept {self.risk.number}: {self.risk.title}"


class Kri(BaseModel):
    organization = _org()
    number = _num()
    name = models.CharField(max_length=160)
    risk = models.ForeignKey(Risk, on_delete=models.SET_NULL, null=True, blank=True, related_name="kris")
    source = models.CharField(max_length=60, default="manual", help_text="'manual' or a connected metric key.")
    unit = models.CharField(max_length=20, blank=True)
    direction = models.CharField(max_length=6, default="up", choices=[("up", "Higher is worse"), ("down", "Lower is worse")])
    amber = models.DecimalField(max_digits=14, decimal_places=2)
    red = models.DecimalField(max_digits=14, decimal_places=2)
    owner = _user()
    status = models.CharField(max_length=10, default="unknown", choices=[("green", "Within tolerance"), ("amber", "Warning"), ("red", "Breached"),
                                                                         ("unknown", "No data")])
    last_value = models.DecimalField(null=True, blank=True, max_digits=14, decimal_places=2)
    last_on = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    @property
    def title(self):
        return self.name


class KriReading(BaseModel):
    kri = models.ForeignKey(Kri, on_delete=models.CASCADE, related_name="readings")
    on = models.DateField()
    value = models.DecimalField(max_digits=14, decimal_places=2)
    source = models.CharField(max_length=60)
    by = _user()

    class Meta:
        ordering = ["-on", "-created_at"]


# =====================================================================================================================
# COMPLIANCE
# =====================================================================================================================
class Framework(BaseModel):
    organization = _org()
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=160)
    kind = models.CharField(max_length=12, choices=[("regulation", "Law / regulation"), ("standard", "Standard"), ("internal", "Internal control framework"),
                                                    ("contractual", "Contractual / industry")])
    jurisdiction = models.CharField(max_length=80, blank=True, help_text="Country / state — never assumed global.")
    authority = models.CharField(max_length=120, blank=True)
    effective_on = models.DateField(null=True, blank=True)
    review_on = models.DateField(null=True, blank=True)
    owner = _user()
    status = models.CharField(max_length=12, default="active", choices=[("draft", "Under assessment"), ("active", "Active"), ("retired", "Retired")])
    note = models.TextField(blank=True, help_text="Adding a framework is not a claim of certification.")

    class Meta:
        unique_together = [("organization", "code")]

    @property
    def title(self):
        return self.name

    def __str__(self):
        return self.name


class Requirement(BaseModel):
    APPLICABILITY = [("under_review", "Applicability under review"), ("applicable", "Applicable"), ("not_applicable", "Not applicable")]
    organization = _org()
    number = _num()
    framework = models.ForeignKey(Framework, on_delete=models.PROTECT, related_name="requirements")
    reference = models.CharField(max_length=40, blank=True, help_text="Clause / article in the framework.")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    jurisdiction = models.CharField(max_length=80, blank=True)
    applicability = models.CharField(max_length=16, choices=APPLICABILITY, default="under_review")
    applicability_note = models.TextField(blank=True)
    applicability_by = _user()
    owner = _user()
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    effective_on = models.DateField(null=True, blank=True)
    review_on = models.DateField(null=True, blank=True)
    risks = models.ManyToManyField(Risk, blank=True, related_name="requirements")
    compliance = models.CharField(max_length=20, default="pending_assessment", choices=[
        ("compliant", "Compliant"), ("partially_compliant", "Partially compliant"), ("non_compliant", "Non-compliant"),
        ("pending_assessment", "Pending assessment"), ("not_applicable", "Not applicable"), ("under_remediation", "Under remediation")])
    compliance_basis = models.JSONField(default=dict, blank=True, help_text="Why: controls, tests, evidence, findings, exceptions.")
    status = models.CharField(max_length=10, default="active", choices=[("draft", "Draft"), ("active", "Active"), ("retired", "Retired")])


class ComplianceObligation(BaseModel):
    organization = _org()
    number = _num()
    requirement = models.ForeignKey(Requirement, on_delete=models.SET_NULL, null=True, blank=True, related_name="obligations")
    framework = models.ForeignKey(Framework, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    kind = models.CharField(max_length=16, choices=[("filing", "Filing"), ("reporting", "Reporting"), ("certification", "Certification"), ("review", "Review"),
                                                    ("audit", "Audit"), ("assessment", "Assessment"), ("training", "Training"), ("renewal", "Renewal / licence"),
                                                    ("policy_review", "Policy review")])
    title = models.CharField(max_length=200)
    authority = models.CharField(max_length=120, blank=True)
    owner = _user()
    reviewer = _user()
    frequency = models.CharField(max_length=10, default="once", choices=[("once", "Once"), ("monthly", "Monthly"), ("quarterly", "Quarterly"),
                                                                         ("semiannual", "Semi-annual"), ("annual", "Annual")])
    due_on = models.DateField()
    evidence = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=12, default="upcoming", choices=[("upcoming", "Upcoming"), ("due", "Due"), ("submitted", "Submitted"),
                                                                          ("completed", "Completed"), ("overdue", "Overdue"), ("missed", "Missed"),
                                                                          ("cancelled", "Cancelled")])
    completed_by = _user()
    completed_at = models.DateTimeField(null=True, blank=True)
    next_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class Policy(BaseModel):
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=24, choices=[("infosec", "Information security"), ("acceptable_use", "Acceptable use"), ("access", "Access control"),
                                                    ("auth", "Password / authentication"), ("data_protection", "Data protection"), ("incident", "Incident response"),
                                                    ("continuity", "Business continuity"), ("vendor", "Vendor risk"), ("sdlc", "Secure development"),
                                                    ("device", "Device security"), ("remote", "Remote access"), ("privacy", "Privacy"), ("retention", "Retention"),
                                                    ("risk", "Risk management"), ("other", "Other")])
    owner = _user()
    approver = _user()
    audience = models.CharField(max_length=20, default="all_employees", choices=[("all_employees", "All employees"), ("department", "Selected units"),
                                                                                 ("roles", "Selected roles"), ("none", "No acknowledgment")])
    audience_units = models.ManyToManyField(OrgUnit, blank=True, related_name="+")
    requires_ack = models.BooleanField(default=True)
    current_version = models.ForeignKey("grc.PolicyVersion", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    review_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, default="draft", choices=[("draft", "Draft"), ("review", "In review"), ("pending_approval", "Pending approval"),
                                                                       ("published", "Published"), ("revision", "Under revision"), ("retired", "Retired")])
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    requirements = models.ManyToManyField(Requirement, blank=True, related_name="policies")


class PolicyVersion(BaseModel):
    """Approved versions are never overwritten — a revision is a new version."""
    policy = models.ForeignKey(Policy, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    body = models.TextField()
    summary = models.CharField(max_length=300, blank=True)
    sha256 = models.CharField(max_length=64)
    author = _user()
    approved_by = _user()
    effective_on = models.DateField(null=True, blank=True)
    retired_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, default="draft", choices=[("draft", "Draft"), ("approved", "Approved"), ("superseded", "Superseded")])

    class Meta:
        unique_together = [("policy", "version")]
        ordering = ["-version"]


class PolicyAck(BaseModel):
    organization = _org()
    version = models.ForeignKey(PolicyVersion, on_delete=models.CASCADE, related_name="acks")
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    question = models.TextField(blank=True)
    answer = models.TextField(blank=True)

    class Meta:
        unique_together = [("version", "user")]


class Control(BaseModel):
    TYPE = [("preventive", "Preventive"), ("detective", "Detective"), ("corrective", "Corrective"), ("compensating", "Compensating")]
    AUTOMATION = [("manual", "Manual"), ("automated", "Automated"), ("hybrid", "Hybrid")]
    FREQ = [("continuous", "Continuous"), ("realtime", "Real-time"), ("daily", "Daily"), ("weekly", "Weekly"), ("monthly", "Monthly"), ("quarterly", "Quarterly"),
            ("semiannual", "Semi-annual"), ("annual", "Annual"), ("event", "Event-driven")]
    EFFECT = [("effective", "Effective"), ("partially_effective", "Partially effective"), ("ineffective", "Ineffective"), ("not_tested", "Not tested"),
              ("not_applicable", "Not applicable")]
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    objective = models.TextField(blank=True)
    description = models.TextField(blank=True)
    domain = models.CharField(max_length=10, default="compliance", choices=[("risk", "Risk"), ("compliance", "Compliance"), ("security", "Security")])
    owner = _user()
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    control_type = models.CharField(max_length=14, choices=TYPE, default="preventive")
    automation = models.CharField(max_length=10, choices=AUTOMATION, default="manual")
    frequency = models.CharField(max_length=12, choices=FREQ, default="quarterly")
    key_control = models.BooleanField(default=True, help_text="Key controls need independent testing.")
    test_method = models.CharField(max_length=200, blank=True)
    evidence_expected = models.CharField(max_length=300, blank=True)
    effectiveness = models.CharField(max_length=20, choices=EFFECT, default="not_tested")
    last_tested_on = models.DateField(null=True, blank=True)
    next_test_on = models.DateField(null=True, blank=True)
    requirements = models.ManyToManyField(Requirement, blank=True, related_name="controls")
    risks = models.ManyToManyField(Risk, blank=True, related_name="controls")
    policies = models.ManyToManyField(Policy, blank=True, related_name="controls")
    assets = models.ManyToManyField("grc.SecurityAsset", blank=True, related_name="controls")
    status = models.CharField(max_length=10, default="active", choices=[("draft", "Draft"), ("active", "Active"), ("retired", "Retired")])


class ControlTest(BaseModel):
    METHOD = [("inquiry", "Inquiry"), ("observation", "Observation"), ("inspection", "Inspection"), ("reperformance", "Re-performance"),
              ("automated", "Automated check"), ("walkthrough", "Walkthrough")]
    organization = _org()
    number = _num()
    control = models.ForeignKey(Control, on_delete=models.PROTECT, related_name="tests")
    tester = _user()
    planned_on = models.DateField()
    performed_on = models.DateField(null=True, blank=True)
    method = models.CharField(max_length=14, choices=METHOD, default="inspection")
    period = models.CharField(max_length=60, blank=True, help_text="Period the sample covers.")
    sample = models.TextField(blank=True, help_text="Population and sample selected.")
    result = models.CharField(max_length=10, blank=True, choices=[("pass", "Effective"), ("partial", "Partially effective"), ("fail", "Ineffective"),
                                                                  ("na", "Not applicable")])
    exceptions = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    recommendation = models.TextField(blank=True)
    retest_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="retests")
    finding = models.ForeignKey("grc.Finding", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=12, default="planned", choices=[("planned", "Planned"), ("evidence", "Collecting evidence"), ("performed", "Performed"),
                                                                         ("reviewed", "Reviewed"), ("cancelled", "Cancelled")])
    reviewed_by = _user()

    @property
    def title(self):
        return f"Test of {self.control.number} {self.control.title}"


class Evidence(BaseModel):
    """Evidence points at a document (Documents) or a system record; it is never stored twice. Accepted evidence and
    incident evidence can't be changed; incident evidence views are logged (chain of custody)."""
    KIND = [("document", "Document"), ("screenshot", "Screenshot"), ("system_record", "System record"), ("report", "Report"), ("log", "Log"),
            ("approval", "Approval"), ("configuration", "Configuration"), ("certificate", "Certificate"), ("assessment", "Assessment"),
            ("meeting", "Meeting record"), ("forensic", "Forensic artefact")]
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=14, choices=KIND)
    document = models.ForeignKey("documents.Document", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reference = models.CharField(max_length=200, blank=True, help_text="System record / report / ticket reference.")
    source = models.CharField(max_length=120, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)
    collected_on = models.DateField()
    collected_by = _user()
    storage = models.CharField(max_length=120, blank=True)
    classification = models.CharField(max_length=20, choices=CLASS, default="internal")
    valid_until = models.DateField(null=True, blank=True)
    control = models.ForeignKey(Control, on_delete=models.SET_NULL, null=True, blank=True, related_name="evidence")
    requirement = models.ForeignKey(Requirement, on_delete=models.SET_NULL, null=True, blank=True, related_name="evidence")
    test = models.ForeignKey(ControlTest, on_delete=models.SET_NULL, null=True, blank=True, related_name="evidence")
    finding = models.ForeignKey("grc.Finding", on_delete=models.SET_NULL, null=True, blank=True, related_name="evidence")
    action = models.ForeignKey("grc.CorrectiveAction", on_delete=models.SET_NULL, null=True, blank=True, related_name="evidence")
    incident = models.ForeignKey("grc.SecurityIncident", on_delete=models.SET_NULL, null=True, blank=True, related_name="evidence")
    status = models.CharField(max_length=10, default="submitted", choices=[("submitted", "Submitted"), ("accepted", "Accepted"), ("rejected", "Rejected"),
                                                                           ("expired", "Expired")])
    reviewed_by = _user()


class Assessment(BaseModel):
    KIND = [("compliance", "Compliance assessment"), ("gap", "Gap assessment"), ("maturity", "Maturity assessment"), ("external_audit", "External audit"),
            ("regulatory_audit", "Regulatory audit"), ("certification_audit", "Certification audit"), ("security", "Internal security assessment"),
            ("external_security", "External security assessment"), ("pentest", "Penetration test"), ("vulnerability", "Vulnerability assessment"),
            ("config_review", "Configuration review"), ("third_party", "Third-party assessment"), ("supplier_audit", "Supplier audit")]
    organization = _org()
    number = _num()
    kind = models.CharField(max_length=20, choices=KIND)
    title = models.CharField(max_length=200)
    scope = models.TextField()
    objective = models.TextField(blank=True)
    framework = models.ForeignKey(Framework, on_delete=models.SET_NULL, null=True, blank=True, related_name="assessments")
    lead = _user()
    assessor = models.CharField(max_length=160, blank=True, help_text="External firm / assessor name.")
    assessor_org = models.ForeignKey("relationships.ExternalOrganization", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    third_party = models.ForeignKey("grc.ThirdParty", on_delete=models.SET_NULL, null=True, blank=True, related_name="assessments")
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    authorization = models.TextField(blank=True, help_text="Pen tests: who authorized, scope limits and the window.")
    authorized_by = _user()
    questionnaire = models.JSONField(default=dict, blank=True, help_text='Third-party: {"infosec": "yes", "encryption": "partial", …}.')
    score = models.PositiveSmallIntegerField(null=True, blank=True)
    maturity = models.JSONField(default=dict, blank=True, help_text="Maturity: {domain: level 1–5}.")
    conclusion = models.TextField(blank=True)
    report_reference = models.CharField(max_length=200, blank=True)
    classification = models.CharField(max_length=20, choices=CLASS, default="confidential")
    status = models.CharField(max_length=12, default="planned", choices=[("planned", "Planned"), ("authorized", "Authorized"), ("fieldwork", "In progress"),
                                                                         ("reporting", "Reporting"), ("completed", "Completed"), ("cancelled", "Cancelled")])


class Finding(BaseModel):
    SOURCE = [("control_test", "Control test"), ("assessment", "Assessment / audit"), ("incident", "Security incident"), ("vulnerability", "Vulnerability"),
              ("recovery_test", "Recovery test"), ("third_party", "Third-party review"), ("internal_audit", "Internal audit"), ("self_identified", "Self-identified")]
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    description = models.TextField()
    source = models.CharField(max_length=16, choices=SOURCE)
    severity = models.CharField(max_length=12, choices=FSEV)
    domain = models.CharField(max_length=16, default="compliance", choices=[("risk", "Risk"), ("compliance", "Compliance"), ("security", "Security"),
                                                                            ("continuity", "Continuity"), ("third_party", "Third party")])
    assessment = models.ForeignKey(Assessment, on_delete=models.SET_NULL, null=True, blank=True, related_name="findings")
    control = models.ForeignKey(Control, on_delete=models.SET_NULL, null=True, blank=True, related_name="findings")
    requirement = models.ForeignKey(Requirement, on_delete=models.SET_NULL, null=True, blank=True, related_name="findings")
    risk = models.ForeignKey(Risk, on_delete=models.SET_NULL, null=True, blank=True, related_name="findings")
    incident = models.ForeignKey("grc.SecurityIncident", on_delete=models.SET_NULL, null=True, blank=True, related_name="findings")
    third_party = models.ForeignKey("grc.ThirdParty", on_delete=models.SET_NULL, null=True, blank=True, related_name="findings")
    recovery_test = models.ForeignKey("grc.RecoveryTest", on_delete=models.SET_NULL, null=True, blank=True, related_name="findings")
    external_ref = models.CharField(max_length=80, blank=True, help_text="Source record in another module (e.g. an internal audit finding).")
    owner = _user()
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    root_cause = models.TextField(blank=True)
    rca_method = models.CharField(max_length=20, blank=True, choices=[("five_whys", "5 Whys"), ("fishbone", "Fishbone"), ("process", "Process analysis"),
                                                                       ("control_failure", "Control failure analysis"), ("other", "Other")])
    due_on = models.DateField(null=True, blank=True)
    classification = models.CharField(max_length=20, choices=CLASS, default="internal")
    status = models.CharField(max_length=14, default="open", choices=[("open", "Open"), ("action_planned", "Action planned"), ("remediating", "Remediating"),
                                                                      ("verification", "Ready for verification"), ("closed", "Closed"), ("risk_accepted", "Risk accepted"),
                                                                      ("reopened", "Reopened")])
    verified_by = _user()
    verified_on = models.DateField(null=True, blank=True)
    escalation_level = models.PositiveSmallIntegerField(default=0)


class CorrectiveAction(BaseModel):
    organization = _org()
    number = _num()
    finding = models.ForeignKey(Finding, on_delete=models.CASCADE, related_name="actions")
    title = models.CharField(max_length=200)
    plan = models.TextField(blank=True)
    owner = _user()
    due_on = models.DateField()
    status = models.CharField(max_length=12, default="planned", choices=[("planned", "Planned"), ("in_progress", "In progress"), ("implemented", "Implemented"),
                                                                         ("verified", "Verified"), ("rejected", "Verification failed"), ("cancelled", "Cancelled"),
                                                                         ("overdue", "Overdue")])
    implemented_on = models.DateField(null=True, blank=True)
    verified_by = _user()
    verification_note = models.TextField(blank=True)
    remediation_ref = models.CharField(max_length=120, blank=True, help_text="Ticket / work order / project task executing the fix.")
    escalation_level = models.PositiveSmallIntegerField(default=0)


class GrcException(BaseModel):
    KIND = [("compliance", "Compliance exception"), ("security", "Security exception"), ("bcp", "Business continuity exception")]
    organization = _org()
    number = _num()
    kind = models.CharField(max_length=12, choices=KIND)
    category = models.CharField(max_length=20, blank=True, choices=[("temporary_access", "Temporary access"), ("unsupported_software", "Unsupported software"),
                                                                     ("legacy_system", "Legacy system"), ("configuration", "Temporary configuration"),
                                                                     ("policy", "Policy exception"), ("vulnerability", "Vulnerability remediation"),
                                                                     ("control", "Control not operating"), ("other", "Other")])
    title = models.CharField(max_length=200)
    requirement = models.ForeignKey(Requirement, on_delete=models.SET_NULL, null=True, blank=True, related_name="exceptions")
    control = models.ForeignKey(Control, on_delete=models.SET_NULL, null=True, blank=True, related_name="exceptions")
    policy = models.ForeignKey(Policy, on_delete=models.SET_NULL, null=True, blank=True, related_name="exceptions")
    asset = models.ForeignKey("grc.SecurityAsset", on_delete=models.SET_NULL, null=True, blank=True, related_name="exceptions")
    vulnerability = models.ForeignKey("grc.Vulnerability", on_delete=models.SET_NULL, null=True, blank=True, related_name="exceptions")
    reason = models.TextField()
    justification = models.TextField()
    risk_level = models.CharField(max_length=12, choices=LEVEL)
    compensating_control = models.TextField()
    owner = _user()
    requested_by = _user()
    starts_on = models.DateField()
    expires_on = models.DateField()
    renewal_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="renewals")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved_by = _user()
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "Draft"), ("pending", "Pending approval"), ("approved", "Approved"),
                                                                       ("rejected", "Rejected"), ("expired", "Expired"), ("revoked", "Revoked"), ("closed", "Closed")])


class Certification(BaseModel):
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    framework = models.ForeignKey(Framework, on_delete=models.PROTECT, related_name="certifications")
    scope = models.TextField()
    issuer = models.CharField(max_length=160)
    certificate_number = models.CharField(max_length=80, blank=True)
    issued_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    assessment = models.ForeignKey(Assessment, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    evidence = models.ForeignKey(Evidence, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                 help_text="The certificate / report itself. Without accepted evidence the status can't be 'valid'.")
    owner = _user()
    status = models.CharField(max_length=12, default="planned", choices=[("planned", "Planned"), ("in_progress", "Audit in progress"), ("valid", "Valid"),
                                                                         ("suspended", "Suspended"), ("expired", "Expired"), ("withdrawn", "Withdrawn")])


# =====================================================================================================================
# SECURITY
# =====================================================================================================================
class SecurityAsset(BaseModel):
    TYPE = [("computer", "Computer"), ("server", "Server"), ("mobile", "Mobile device"), ("application", "Application"), ("database", "Database"),
            ("api", "API"), ("cloud", "Cloud resource / account"), ("network", "Network infrastructure"), ("storage", "Storage"), ("domain", "Domain"),
            ("saas", "SaaS service")]
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    asset_type = models.CharField(max_length=12, choices=TYPE)
    owner = _user()
    technical_owner = _user()
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    location = models.ForeignKey("locations.Location", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    environment = models.CharField(max_length=12, default="production", choices=[("production", "Production"), ("staging", "Staging"), ("development", "Development"),
                                                                                 ("corporate", "Corporate")])
    provider = models.ForeignKey("relationships.ExternalOrganization", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                 help_text="Cloud / SaaS provider — never hard-coded.")
    external_ref = models.CharField(max_length=120, blank=True, help_text="ID in the IT asset system / cloud inventory.")
    criticality = models.CharField(max_length=10, choices=CRIT, default="medium")
    criticality_basis = models.JSONField(default=dict, blank=True)
    data_classification = models.CharField(max_length=20, choices=CLASS, default="internal")
    internet_exposed = models.BooleanField(default=False)
    dependencies = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="dependents")
    # security configuration (evidence comes from the authoritative system where possible)
    config = models.JSONField(default=dict, blank=True, help_text='{"mfa": "enforced|partial|none|na", "encryption": …, "backup": …, "logging": …, "agent": …}.')
    config_source = models.CharField(max_length=120, blank=True)
    config_checked_on = models.DateField(null=True, blank=True)
    secret_refs = models.JSONField(default=list, blank=True, help_text='Secret existence only: [{"name": "payments-api-key", "store": "vault", "rotated_on": "2026-09-01"}]. Never values.')
    api = models.JSONField(default=dict, blank=True, help_text='APIs: {"auth": "oauth2", "rate_limited": true, "versioned": true, "third_party_access": false, "logging": true}.')
    baseline = models.CharField(max_length=60, blank=True, help_text="Security baseline applied.")
    security_status = models.CharField(max_length=12, default="unknown", choices=[("ok", "Within baseline"), ("attention", "Needs attention"), ("at_risk", "At risk"),
                                                                                  ("unknown", "Not assessed")])
    lifecycle = models.CharField(max_length=12, default="active", choices=[("planned", "Planned"), ("active", "Active"), ("deprecated", "Deprecated"),
                                                                           ("retired", "Retired")])


class DataAsset(BaseModel):
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    classification = models.CharField(max_length=20, choices=CLASS)
    personal_data = models.BooleanField(default=False)
    financial_data = models.BooleanField(default=False)
    credentials = models.BooleanField(default=False, help_text="Contains credentials / secrets — must live in a secret store.")
    owner = _user()
    systems = models.ManyToManyField(SecurityAsset, blank=True, related_name="data_assets")
    location = models.CharField(max_length=120, blank=True, help_text="Where it is stored / region.")
    retention = models.CharField(max_length=80, blank=True)
    handling = models.TextField(blank=True, help_text="Handling requirements implied by the classification.")
    discovered_by = models.CharField(max_length=60, default="declared", help_text="'declared' or an authorized discovery tool.")
    status = models.CharField(max_length=10, default="active", choices=[("active", "Active"), ("retired", "Retired")])


class Threat(BaseModel):
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    source = models.CharField(max_length=120, help_text="Threat intelligence / internal observation / vendor advisory.")
    actor = models.CharField(max_length=80, blank=True)
    tactics = models.CharField(max_length=200, blank=True)
    targets = models.ManyToManyField(SecurityAsset, blank=True, related_name="threats")
    potential_impact = models.TextField(blank=True)
    likelihood = models.PositiveSmallIntegerField(null=True, blank=True)
    controls = models.ManyToManyField(Control, blank=True, related_name="threats")
    detection = models.TextField(blank=True)
    response = models.TextField(blank=True)
    risk = models.ForeignKey(Risk, on_delete=models.SET_NULL, null=True, blank=True, related_name="threats")
    owner = _user()
    status = models.CharField(max_length=12, default="monitoring", choices=[("monitoring", "Monitoring"), ("active", "Active against Click"),
                                                                            ("mitigated", "Mitigated"), ("retired", "Retired")])


class Vulnerability(BaseModel):
    SOURCE = [("scanner", "Scanner"), ("pentest", "Penetration test"), ("bug_bounty", "Researcher / bug report"), ("vendor", "Vendor advisory"),
              ("internal", "Internal review"), ("assessment", "Assessment")]
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    asset = models.ForeignKey(SecurityAsset, on_delete=models.PROTECT, related_name="vulnerabilities")
    severity = models.CharField(max_length=14, choices=SEV)
    cvss = models.DecimalField(null=True, blank=True, max_digits=3, decimal_places=1)
    priority = models.CharField(max_length=10, blank=True, choices=CRIT, help_text="Organizational priority (may differ from CVSS).")
    source = models.CharField(max_length=12, choices=SOURCE)
    reference = models.CharField(max_length=60, blank=True, help_text="CVE / advisory id.")
    component = models.CharField(max_length=160, blank=True)
    technical_details = models.TextField(blank=True)
    remediation = models.TextField(blank=True)
    owner = _user()
    remediation_ref = models.CharField(max_length=120, blank=True, help_text="Ticket / change executing the fix (Technology owns the work).")
    assessment = models.ForeignKey(Assessment, on_delete=models.SET_NULL, null=True, blank=True, related_name="vulnerabilities")
    discovered_on = models.DateField()
    due_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=14, default="discovered", choices=[
        ("discovered", "Discovered"), ("validated", "Validated"), ("prioritized", "Prioritized"), ("assigned", "Assigned"), ("remediating", "Remediating"),
        ("verification", "Verification"), ("closed", "Closed"), ("false_positive", "False positive"), ("exception", "Exception approved")])
    fixed_by = _user()
    verified_by = _user()
    closed_on = models.DateField(null=True, blank=True)


class SecurityAlert(BaseModel):
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    source = models.CharField(max_length=40, help_text="SIEM, EDR, scanner, identity, cloud, application monitoring, network, logs, Business OS.")
    external_id = models.CharField(max_length=120, blank=True)
    severity = models.CharField(max_length=14, choices=SEV)
    asset = models.ForeignKey(SecurityAsset, on_delete=models.SET_NULL, null=True, blank=True, related_name="alerts")
    detected_at = models.DateTimeField()
    owner = _user()
    investigation = models.TextField(blank=True)
    incident = models.ForeignKey("grc.SecurityIncident", on_delete=models.SET_NULL, null=True, blank=True, related_name="alerts")
    status = models.CharField(max_length=14, default="new", choices=[("new", "New"), ("investigating", "Investigating"), ("benign", "Benign / false positive"),
                                                                     ("escalated", "Escalated to incident"), ("closed", "Closed")])


class SecurityIncident(BaseModel):
    TYPE = [("unauthorized_access", "Unauthorized access"), ("malware", "Malware"), ("phishing", "Phishing"), ("data_exposure", "Data exposure"),
            ("credential_compromise", "Credential compromise"), ("account_takeover", "Account takeover"), ("suspicious_activity", "Suspicious activity"),
            ("api_abuse", "API abuse"), ("dos", "Denial of service"), ("lost_device", "Lost device"), ("insider", "Insider risk"),
            ("misconfiguration", "Security misconfiguration"), ("other", "Other")]
    FLOW = [("detected", "Detected"), ("triage", "Triage"), ("classified", "Classified"), ("contained", "Contained"), ("investigating", "Investigating"),
            ("eradicated", "Eradicated"), ("recovering", "Recovering"), ("verifying", "Verifying"), ("closed", "Closed"), ("lessons", "Lessons learned recorded")]
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    incident_type = models.CharField(max_length=22, choices=TYPE)
    detected_at = models.DateTimeField()
    detection_source = models.CharField(max_length=80)
    severity = models.CharField(max_length=14, choices=SEV)
    impact = models.TextField(blank=True)
    assets = models.ManyToManyField(SecurityAsset, blank=True, related_name="incidents")
    affected_systems = models.CharField(max_length=300, blank=True)
    indicators = models.TextField(blank=True, help_text="IOCs — restricted.")
    investigation_notes = models.TextField(blank=True, help_text="Restricted.")
    response_team = models.JSONField(default=list, blank=True, help_text='[{"role": "commander", "user_id": "…"}] — only the roles this incident needs.')
    commander = _user()
    actions = models.JSONField(default=list, blank=True)
    communications = models.JSONField(default=list, blank=True)
    root_cause = models.TextField(blank=True)
    recovery = models.TextField(blank=True)
    lessons = models.TextField(blank=True)
    personal_data_possible = models.BooleanField(default=False)
    privacy_assessment = models.JSONField(default=dict, blank=True, help_text='{"by": …, "outcome": "not_reportable|assess_further|notify", "note": …} — a human decision.')
    legal_impact = models.BooleanField(default=False)
    legal_review = models.JSONField(default=dict, blank=True)
    legal_matter = models.ForeignKey("legal.Matter", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    classification = models.CharField(max_length=20, choices=CLASS, default="restricted")
    status = models.CharField(max_length=14, choices=FLOW, default="detected", db_index=True)
    contained_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    escalated = models.BooleanField(default=False)


# =====================================================================================================================
# THIRD-PARTY RISK
# =====================================================================================================================
class ThirdParty(BaseModel):
    PROFILE = [("driver", "Driver partner"), ("restaurant", "Restaurant partner"), ("hotel", "Hotel partner"), ("pharmacy", "Pharmacy partner"),
               ("merchant", "Shop / merchant partner"), ("service_provider", "Service provider"), ("supplier", "Supplier"), ("logistics", "Logistics provider"),
               ("payment", "Payment provider"), ("cloud", "Cloud provider"), ("saas", "SaaS / software vendor"), ("contractor", "Contractor"),
               ("other", "Other external service")]
    organization = _org()
    number = _num()
    external = models.ForeignKey("relationships.ExternalOrganization", on_delete=models.PROTECT, related_name="+")
    relationship = models.ForeignKey("relationships.Relationship", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    profile = models.CharField(max_length=16, choices=PROFILE)
    service_type = models.CharField(max_length=60, blank=True, help_text="For concentration: payments, cloud hosting, last-mile delivery …")
    services = models.TextField(blank=True)
    criticality = models.CharField(max_length=10, choices=CRIT, default="medium")
    data_access = models.CharField(max_length=20, choices=CLASS, default="internal", help_text="Most sensitive data it can access.")
    personal_data = models.BooleanField(default=False)
    system_access = models.BooleanField(default=False)
    geography = models.CharField(max_length=120, blank=True)
    share_pct = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Share of this service type it carries (for concentration).")
    contract = models.ForeignKey("legal.Contract", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    dpa = models.ForeignKey("legal.Contract", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    contract_terms = models.JSONField(default=dict, blank=True, help_text='{"sla": true, "security_clauses": true, "audit_rights": false, "insurance": true, "incident_notice_hours": 72}.')
    requirements = models.ManyToManyField(Requirement, blank=True, related_name="third_parties")
    owner = _user()
    inherent = models.CharField(max_length=10, choices=CRIT, default="medium")
    rating = models.CharField(max_length=10, choices=CRIT, blank=True)
    rating_basis = models.JSONField(default=dict, blank=True)
    review_on = models.DateField(null=True, blank=True)
    recommendation = models.CharField(max_length=20, blank=True, choices=[("none", "No action"), ("remediate", "Remediation required"),
                                                                          ("restrict", "Restrict relationship"), ("exit", "Consider exit")],
                                      help_text="A recommendation to the business / Legal / Procurement — never applied automatically.")
    status = models.CharField(max_length=14, default="due_diligence", choices=[("due_diligence", "Due diligence"), ("assessment", "Assessment"),
                                                                               ("approved", "Approved"), ("conditional", "Approved with conditions"),
                                                                               ("remediation", "Remediation"), ("review", "Under review"), ("restricted", "Restricted"),
                                                                               ("offboarded", "Offboarded")])
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    @property
    def title(self):
        return f"{self.external.legal_name} — {self.get_profile_display()}"


# =====================================================================================================================
# BUSINESS CONTINUITY
# =====================================================================================================================
class CriticalService(BaseModel):
    """A critical process / service with its business impact analysis."""
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    owner = _user()
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    criticality = models.CharField(max_length=10, choices=CRIT, default="high")
    impact = models.JSONField(default=dict, blank=True, help_text='{"financial": 1–5, "operational": …, "customer": …, "regulatory": …, "reputation": …}.')
    rto_hours = models.DecimalField(null=True, blank=True, max_digits=8, decimal_places=2)
    rpo_hours = models.DecimalField(null=True, blank=True, max_digits=8, decimal_places=2)
    mtd_hours = models.DecimalField(null=True, blank=True, max_digits=8, decimal_places=2, help_text="Maximum tolerable downtime.")
    systems = models.ManyToManyField(SecurityAsset, blank=True, related_name="services")
    third_parties = models.ManyToManyField(ThirdParty, blank=True, related_name="critical_services")
    locations = models.ManyToManyField("locations.Location", blank=True, related_name="+")
    process = models.ForeignKey("operations.Process", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    alternate = models.TextField(blank=True, help_text="Alternate / manual procedures.")
    bia_on = models.DateField(null=True, blank=True)
    review_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "BIA in progress"), ("approved", "BIA approved"), ("retired", "Retired")])


class ContinuityPlan(BaseModel):
    organization = _org()
    number = _num()
    kind = models.CharField(max_length=6, default="bcp", choices=[("bcp", "Business continuity plan"), ("dr", "Disaster recovery plan"), ("crisis", "Crisis plan")])
    title = models.CharField(max_length=200)
    service = models.ForeignKey(CriticalService, on_delete=models.SET_NULL, null=True, blank=True, related_name="plans")
    system = models.ForeignKey(SecurityAsset, on_delete=models.SET_NULL, null=True, blank=True, related_name="dr_plans")
    scenario = models.TextField()
    response = models.TextField(blank=True)
    team = models.JSONField(default=list, blank=True)
    contacts = models.JSONField(default=list, blank=True)
    communication = models.TextField(blank=True)
    steps = models.JSONField(default=list, blank=True)
    backup = models.CharField(max_length=200, blank=True, help_text="DR: backup method and frequency.")
    rto_hours = models.DecimalField(null=True, blank=True, max_digits=8, decimal_places=2)
    rpo_hours = models.DecimalField(null=True, blank=True, max_digits=8, decimal_places=2)
    owner = _user()
    approved_by = _user()
    review_on = models.DateField(null=True, blank=True)
    last_tested_on = models.DateField(null=True, blank=True)
    last_result = models.CharField(max_length=10, blank=True)
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "Draft"), ("review", "In review"), ("approved", "Approved"), ("retired", "Retired")])


class RecoveryTest(BaseModel):
    organization = _org()
    number = _num()
    plan = models.ForeignKey(ContinuityPlan, on_delete=models.PROTECT, related_name="tests")
    kind = models.CharField(max_length=12, default="tabletop", choices=[("tabletop", "Tabletop"), ("walkthrough", "Walkthrough"), ("simulation", "Simulation"),
                                                                        ("failover", "Technical failover"), ("restore", "Backup restore")])
    planned_on = models.DateField()
    performed_on = models.DateField(null=True, blank=True)
    scenario = models.TextField()
    scope = models.TextField(blank=True)
    participants = models.JSONField(default=list, blank=True)
    achieved_rto_hours = models.DecimalField(null=True, blank=True, max_digits=8, decimal_places=2)
    achieved_rpo_hours = models.DecimalField(null=True, blank=True, max_digits=8, decimal_places=2)
    result = models.CharField(max_length=10, blank=True, choices=[("pass", "Passed"), ("partial", "Partially passed"), ("fail", "Failed")])
    failures = models.TextField(blank=True)
    retest_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="retests")
    lead = _user()
    status = models.CharField(max_length=12, default="planned", choices=[("planned", "Planned"), ("performed", "Performed"), ("closed", "Closed"),
                                                                         ("cancelled", "Cancelled")])

    @property
    def title(self):
        return f"{self.get_kind_display()} — {self.plan.title}"


class Crisis(BaseModel):
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    event = models.TextField()
    severity = models.CharField(max_length=10, choices=CRIT)
    commander = _user()
    team = models.JSONField(default=list, blank=True)
    communications = models.JSONField(default=list, blank=True)
    decisions = models.JSONField(default=list, blank=True)
    actions = models.JSONField(default=list, blank=True)
    services = models.ManyToManyField(CriticalService, blank=True, related_name="crises")
    incident = models.ForeignKey(SecurityIncident, on_delete=models.SET_NULL, null=True, blank=True, related_name="crises")
    recovery = models.TextField(blank=True)
    lessons = models.TextField(blank=True)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, default="active", choices=[("active", "Active"), ("stabilized", "Stabilized"), ("recovered", "Recovered"),
                                                                        ("closed", "Closed")])


# =====================================================================================================================
# GOVERNANCE
# =====================================================================================================================
class Committee(BaseModel):
    organization = _org()
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=12, choices=[("risk", "Risk"), ("security", "Security"), ("compliance", "Compliance"), ("audit", "Audit"),
                                                    ("executive", "Executive risk review"), ("other", "Other")])
    chair = _user()
    members = models.ManyToManyField(USER, blank=True, related_name="+")
    charter = models.TextField(blank=True)
    cadence = models.CharField(max_length=40, blank=True)
    is_active = models.BooleanField(default=True)

    @property
    def title(self):
        return self.name


class GovMeeting(BaseModel):
    organization = _org()
    number = _num()
    committee = models.ForeignKey(Committee, on_delete=models.PROTECT, related_name="meetings")
    held_on = models.DateField()
    agenda = models.JSONField(default=list, blank=True)
    minutes = models.TextField(blank=True)
    actions = models.JSONField(default=list, blank=True, help_text='[{"action": …, "owner": …, "due": …}]')
    status = models.CharField(max_length=10, default="planned", choices=[("planned", "Planned"), ("held", "Held"), ("approved", "Minutes approved")])

    @property
    def title(self):
        return f"{self.committee.name} — {self.held_on:%d %b %Y}"


class Decision(BaseModel):
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    decided_on = models.DateField()
    context = models.TextField()
    options = models.JSONField(default=list, blank=True)
    decision = models.TextField()
    decision_maker = _user()
    committee = models.ForeignKey(Committee, on_delete=models.SET_NULL, null=True, blank=True, related_name="decisions")
    meeting = models.ForeignKey(GovMeeting, on_delete=models.SET_NULL, null=True, blank=True, related_name="decisions")
    risk = models.ForeignKey(Risk, on_delete=models.SET_NULL, null=True, blank=True, related_name="decisions")
    policy = models.ForeignKey(Policy, on_delete=models.SET_NULL, null=True, blank=True, related_name="decisions")
    actions = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=12, default="proposed", choices=[("proposed", "Decision required"), ("decided", "Decided"), ("superseded", "Superseded")])


class Awareness(BaseModel):
    organization = _org()
    number = _num()
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, choices=[("security_training", "Security training"), ("privacy_training", "Privacy training"),
                                                    ("phishing", "Phishing simulation"), ("policy_ack", "Policy acknowledgment campaign")])
    audience = models.CharField(max_length=200, blank=True)
    policy = models.ForeignKey(Policy, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    learning_ref = models.CharField(max_length=120, blank=True, help_text="Course in People & HR learning.")
    authorization = models.TextField(blank=True, help_text="Phishing simulations: written authorization and rules of engagement.")
    authorized_by = _user()
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    targeted = models.PositiveIntegerField(default=0)
    completed = models.PositiveIntegerField(default=0)
    failed = models.PositiveIntegerField(default=0, help_text="Simulations: clicked / reported counts are aggregate only.")
    exceptions = models.TextField(blank=True)
    owner = _user()
    status = models.CharField(max_length=12, default="planned", choices=[("planned", "Planned"), ("authorized", "Authorized"), ("running", "Running"),
                                                                         ("completed", "Completed"), ("cancelled", "Cancelled")])

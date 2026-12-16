"""
Analytics & BI records (Module 18). Analytics owns analytical definitions and consumption — never the operational facts.

  Dataset          catalog entry for a governed analytical asset (dataset, data product, table, view, API, event, semantic
                   model): owner, steward, domain, grain, sensitivity, refresh expectation, data dictionary, certification
  KPI / KPIVersion the governed metric definition. `metric_key` points at the one calculation in the semantic layer
                   (apps.bi.semantic) that Home, dashboards, reports, alerts and AI all use; every definition change is a new
                   version with reason, approver and effective date — history is never rewritten
  MetricSnapshot   the analytical layer: platform-wide KPI values materialized per period by the refresh job (with the
                   service identity that computed them) so dashboards don't query operational tables on every view
  Dashboard / Report / ReportSchedule / ReportRun / SavedAnalysis / AnalyticsWorkspace   consumption
  QualityRule / QualityIssue / Reconciliation   trust: rule → failure → issue → owner → resolution → retest
  MetricAlert      threshold alerts with owner, severity, frequency, escalation, suppression and cooldown
  Forecast / Scenario   forecasts (model, inputs, assumptions, confidence, version, accuracy) and what-if scenarios that
                   never touch real records
  Insight / DecisionLog   insight → review → decision → action; generated narrative is labelled as such
  Annotation       comments on dashboards, KPIs and insights (never carries data the reader can't see — it's text only)
"""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.organization.models import Department, Organization

USER = settings.AUTH_USER_MODEL


def _org():
    return models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")


def _user(**kw):
    return models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", **kw)


DOMAINS = [("executive", "Executive"), ("finance", "Finance"), ("sales", "Sales & Commerce"), ("customer", "Customer / CRM"), ("marketing", "Marketing"),
           ("operations", "Operations"), ("procurement", "Procurement"), ("inventory", "Inventory"), ("supply_chain", "Supply chain"),
           ("partners", "Partners"), ("hr", "People & HR"), ("projects", "Projects"), ("risk", "Risk"), ("compliance", "Compliance"),
           ("security", "Security"), ("audit", "Audit"), ("locations", "Locations"), ("support", "Customer support"), ("platform", "Platform")]
SENSITIVITY = [("public", "Public"), ("internal", "Internal"), ("confidential", "Confidential"), ("restricted", "Restricted"),
               ("highly_restricted", "Highly restricted")]
CERTIFICATION = [("draft", "Draft"), ("trusted", "Trusted"), ("certified", "Certified"), ("deprecated", "Deprecated")]
SEVERITY = [("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]
CONFIDENCE = [("low", "Low"), ("medium", "Medium"), ("high", "High")]


class AnalyticsSettings(BaseModel):
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="bi_settings")
    fiscal_year_start_month = models.PositiveSmallIntegerField(default=4, help_text="April for an Indian fiscal year.")
    reporting_currency = models.CharField(max_length=3, default="INR")
    official_reporting_requires_certified = models.BooleanField(default=True, help_text="Executive / regulatory reports may only use certified KPIs.")
    export_row_limit = models.PositiveIntegerField(default=5000)
    restricted_export_requires = models.CharField(max_length=100, default="analytics.restricted.view")
    default_reconciliation_tolerance_pct = models.DecimalField(max_digits=6, decimal_places=2, default=0.5)
    snapshot_history_days = models.PositiveIntegerField(default=730, help_text="Analytics keeps aggregates, not an uncontrolled copy of operational data.")
    alert_default_cooldown_hours = models.PositiveSmallIntegerField(default=24)


class AnalyticsWorkspace(BaseModel):
    KINDS = [("enterprise", "Enterprise"), ("department", "Department"), ("project", "Project"), ("team", "Team"), ("self_service", "Controlled self-service")]
    organization = _org()
    name = models.CharField(max_length=160)
    kind = models.CharField(max_length=14, choices=KINDS, default="department")
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    description = models.TextField(blank=True)
    owner = _user()
    members = models.ManyToManyField(USER, blank=True, related_name="+")
    status = models.CharField(max_length=10, choices=[("active", "Active"), ("archived", "Archived")], default="active")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Dataset(BaseModel):
    KINDS = [("dataset", "Dataset"), ("data_product", "Data product"), ("table", "Table"), ("view", "View"), ("semantic_model", "Semantic model"),
             ("api", "API"), ("event", "Event stream"), ("report_source", "Report source")]
    REFRESH = [("live", "Live (queried from the source on demand)"), ("scheduled", "Scheduled refresh"), ("manual", "Manual")]
    organization = _org()
    number = models.CharField(max_length=20)
    code = models.SlugField(max_length=60)
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=16, choices=KINDS, default="dataset")
    domain = models.CharField(max_length=14, choices=DOMAINS)
    source_module = models.CharField(max_length=40, help_text="Business OS module that owns the facts (the source of truth).")
    description = models.TextField(blank=True)
    owner = _user(help_text="Business / data owner.")
    steward = _user(help_text="Data steward who looks after quality and documentation.")
    grain = models.CharField(max_length=200, blank=True, help_text="One row = … e.g. one order line, one shipment.")
    sensitivity = models.CharField(max_length=18, choices=SENSITIVITY, default="internal")
    read_permission = models.CharField(max_length=100, blank=True, help_text="Permission the source module requires to read the rows (row-level security).")
    refresh_mode = models.CharField(max_length=10, choices=REFRESH, default="live")
    refresh_minutes = models.PositiveIntegerField(default=1440, help_text="Expected refresh interval for scheduled datasets.")
    last_refreshed_at = models.DateTimeField(null=True, blank=True)
    last_refresh_status = models.CharField(max_length=10, choices=[("never", "Never"), ("ok", "Succeeded"), ("failed", "Failed")], default="never")
    last_refresh_error = models.CharField(max_length=300, blank=True)
    upstream = models.JSONField(default=list, blank=True, help_text="Source tables / events / APIs this asset is built from (lineage).")
    transformations = models.JSONField(default=list, blank=True, help_text="Ingestion and transformation steps (lineage).")
    fields = models.JSONField(default=list, blank=True, help_text="Data dictionary: [{name, label, type, definition, sensitivity, allowed, source, transformation, owner}]")
    certification = models.CharField(max_length=12, choices=CERTIFICATION, default="draft")
    certified_by = _user()
    certified_at = models.DateTimeField(null=True, blank=True)
    quality_score = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    quality_detail = models.JSONField(default=dict, blank=True)
    sla = models.CharField(max_length=200, blank=True)
    retention = models.CharField(max_length=200, blank=True, help_text="How long analytical aggregates are kept and why.")
    tags = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=12, choices=[("active", "Active"), ("deprecated", "Deprecated"), ("retired", "Retired")], default="active")

    class Meta:
        ordering = ["domain", "title"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="bi_dataset_code_unique")]

    def __str__(self):
        return self.title


class KPI(BaseModel):
    UNITS = [("count", "Count"), ("money", "Money"), ("percent", "Percent"), ("ratio", "Ratio"), ("days", "Days"), ("hours", "Hours")]
    STATUS = [("draft", "Draft"), ("under_review", "Under review"), ("approved", "Approved"), ("certified", "Certified"), ("deprecated", "Deprecated"),
              ("retired", "Retired")]
    organization = _org()
    number = models.CharField(max_length=20)
    code = models.SlugField(max_length=60)
    title = models.CharField(max_length=200)
    definition = models.TextField()
    formula = models.TextField(help_text="How it is calculated, in business language.")
    purpose = models.TextField(blank=True)
    metric_key = models.CharField(max_length=60, help_text="The governed calculation in the semantic layer.")
    dataset = models.ForeignKey(Dataset, on_delete=models.PROTECT, null=True, blank=True, related_name="kpis")
    domain = models.CharField(max_length=14, choices=DOMAINS)
    business_owner = _user()
    data_owner = _user()
    analytics_owner = _user()
    grain = models.CharField(max_length=160, blank=True)
    dimensions = models.JSONField(default=list, blank=True)
    time_basis = models.CharField(max_length=14, default="event_date", choices=[("event_date", "Event date"), ("point_in_time", "Point in time"),
                                                                              ("period_end", "Period end")])
    unit = models.CharField(max_length=8, choices=UNITS, default="count")
    currency = models.CharField(max_length=3, blank=True)
    direction = models.CharField(max_length=4, choices=[("up", "Higher is better"), ("down", "Lower is better")], default="up")
    target = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    warn_threshold = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    critical_threshold = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    refresh = models.CharField(max_length=8, default="daily", choices=[("live", "Live"), ("hourly", "Hourly"), ("daily", "Daily"), ("weekly", "Weekly"),
                                                                        ("monthly", "Monthly")])
    status = models.CharField(max_length=14, choices=STATUS, default="draft")
    version = models.PositiveIntegerField(default=1)
    effective_from = models.DateField(null=True, blank=True)
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    variant_of = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="variants")
    variant_purpose = models.CharField(max_length=300, blank=True, help_text="Why this approved variant exists alongside the standard KPI.")
    sensitivity = models.CharField(max_length=18, choices=SENSITIVITY, default="internal")
    change_reason = models.CharField(max_length=500, blank=True, help_text="Why the definition is being changed (required for a new version).")

    class Meta:
        ordering = ["domain", "title"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="bi_kpi_code_unique")]

    def __str__(self):
        return self.title


class KPIVersion(BaseModel):
    kpi = models.ForeignKey(KPI, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    snapshot = models.JSONField(default=dict)
    change_summary = models.CharField(max_length=500, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    approved_by = _user()
    effective_from = models.DateField(null=True, blank=True)
    created_by = _user()

    class Meta:
        ordering = ["-version"]
        constraints = [models.UniqueConstraint(fields=["kpi", "version"], name="bi_kpiversion_unique")]


class MetricSnapshot(BaseModel):
    organization = _org()
    kpi = models.ForeignKey(KPI, on_delete=models.CASCADE, related_name="snapshots")
    grain = models.CharField(max_length=6, choices=[("day", "Day"), ("month", "Month")], default="day")
    period_start = models.DateField()
    period_end = models.DateField(help_text="Exclusive.")
    value = models.DecimalField(max_digits=20, decimal_places=4, null=True, blank=True)
    kpi_version = models.PositiveIntegerField(default=1)
    computed_at = models.DateTimeField()
    computed_by = models.CharField(max_length=120, blank=True, help_text="Service identity that computed it.")
    status = models.CharField(max_length=8, choices=[("ok", "OK"), ("failed", "Failed")], default="ok")
    detail = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-period_start"]
        constraints = [models.UniqueConstraint(fields=["kpi", "grain", "period_start"], name="bi_snapshot_unique")]


class Dashboard(BaseModel):
    VIS = [("personal", "Personal"), ("workspace", "Workspace members"), ("enterprise", "Everyone with analytics access")]
    STATUS = [("draft", "Draft"), ("published", "Published"), ("certified", "Certified"), ("deprecated", "Deprecated")]
    organization = _org()
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    domain = models.CharField(max_length=14, choices=DOMAINS, default="executive")
    description = models.TextField(blank=True)
    workspace = models.ForeignKey(AnalyticsWorkspace, on_delete=models.SET_NULL, null=True, blank=True, related_name="dashboards")
    owner = _user()
    visibility = models.CharField(max_length=10, choices=VIS, default="enterprise")
    status = models.CharField(max_length=12, choices=STATUS, default="draft")
    kpis = models.ManyToManyField(KPI, blank=True, related_name="dashboards", help_text="Governed KPIs shown as cards and trends.")
    layout = models.JSONField(default=list, blank=True, help_text="[{kpi, viz: card|line|bar|table, breakdown}] — always governed KPIs, never ad-hoc formulas.")
    version = models.PositiveIntegerField(default=1)
    tags = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["domain", "title"]

    def __str__(self):
        return self.title


class Report(BaseModel):
    KINDS = [("standard", "Standard"), ("operational", "Operational"), ("management", "Management"), ("regulatory", "Regulatory")]
    STATUS = [("draft", "Draft"), ("in_review", "In review"), ("pending_approval", "Pending approval"), ("approved", "Approved"),
              ("published", "Published"), ("retired", "Retired")]
    organization = _org()
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=12, choices=KINDS, default="standard")
    domain = models.CharField(max_length=14, choices=DOMAINS, default="executive")
    description = models.TextField(blank=True)
    owner = _user()
    kpis = models.ManyToManyField(KPI, blank=True, related_name="reports")
    sections = models.JSONField(default=list, blank=True, help_text="[{title, narrative, kpis:[code], notes}]")
    period = models.CharField(max_length=16, default="last_month")
    status = models.CharField(max_length=18, choices=STATUS, default="draft")
    version = models.PositiveIntegerField(default=1)
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    effective_from = models.DateField(null=True, blank=True)
    change_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title


class ReportSchedule(BaseModel):
    organization = _org()
    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="schedules")
    frequency = models.CharField(max_length=10, choices=[("daily", "Daily"), ("weekly", "Weekly"), ("monthly", "Monthly"), ("quarterly", "Quarterly")])
    recipients = models.ManyToManyField(USER, blank=True, related_name="+")
    delivery = models.CharField(max_length=10, choices=[("in_app", "In-app notification"), ("email", "Email (link only)")], default="in_app")
    owner = _user()
    active = models.BooleanField(default=True)
    next_run_at = models.DateTimeField(null=True, blank=True)
    last_run_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["next_run_at"]

    def __str__(self):
        return f"{self.report.title} · {self.get_frequency_display()}"


class ReportRun(BaseModel):
    organization = _org()
    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="runs")
    schedule = models.ForeignKey(ReportSchedule, on_delete=models.SET_NULL, null=True, blank=True, related_name="runs")
    run_by = _user()
    period_label = models.CharField(max_length=80)
    report_version = models.PositiveIntegerField(default=1)
    recipients_count = models.PositiveIntegerField(default=0)
    withheld = models.PositiveIntegerField(default=0, help_text="Recipients who no longer have access and were skipped.")
    status = models.CharField(max_length=10, choices=[("completed", "Completed"), ("failed", "Failed")], default="completed")
    detail = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]


class SavedAnalysis(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=10, choices=[("analysis", "Saved analysis"), ("bookmark", "Bookmark")], default="analysis")
    owner = _user()
    workspace = models.ForeignKey(AnalyticsWorkspace, on_delete=models.SET_NULL, null=True, blank=True, related_name="analyses")
    shared = models.BooleanField(default=False, help_text="Shared analyses are visible to the workspace (or everyone with analytics access).")
    metrics = models.JSONField(default=list, help_text="Governed metric keys.")
    period = models.CharField(max_length=16, default="last_30_days")
    compare = models.CharField(max_length=12, default="previous", choices=[("previous", "Previous period"), ("target", "Target"), ("none", "None")])
    breakdown = models.CharField(max_length=10, default="none", choices=[("none", "None"), ("day", "By day"), ("month", "By month")])
    viz = models.CharField(max_length=10, default="line", choices=[("card", "KPI cards"), ("line", "Line"), ("bar", "Bar"), ("table", "Table")])
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.title


class QualityRule(BaseModel):
    DIMENSIONS = [("accuracy", "Accuracy"), ("completeness", "Completeness"), ("consistency", "Consistency"), ("timeliness", "Timeliness"),
                  ("validity", "Validity"), ("uniqueness", "Uniqueness"), ("reliability", "Reliability")]
    CHECKS = [("not_null", "Required field populated"), ("unique", "No duplicates"), ("min_value", "No values below a minimum"),
              ("allowed", "Only allowed values"), ("not_future", "No dates in the future"), ("freshness", "Dataset refreshed on time"),
              ("orphan", "No orphan relationships")]
    organization = _org()
    number = models.CharField(max_length=20)
    dataset = models.ForeignKey(Dataset, on_delete=models.CASCADE, related_name="quality_rules")
    title = models.CharField(max_length=200)
    dimension = models.CharField(max_length=12, choices=DIMENSIONS)
    check_type = models.CharField(max_length=10, choices=CHECKS)
    model = models.CharField(max_length=80, blank=True, help_text="app_label.Model the rule reads (blank for freshness).")
    field = models.CharField(max_length=80, blank=True)
    value = models.CharField(max_length=300, blank=True, help_text="Minimum value, or allowed values separated by commas.")
    severity = models.CharField(max_length=8, choices=SEVERITY, default="medium")
    critical = models.BooleanField(default=False, help_text="A failing critical rule caps the dataset score — it can never show green.")
    tolerance_pct = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    owner = _user()
    active = models.BooleanField(default=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_passed = models.BooleanField(null=True)
    last_failed = models.PositiveIntegerField(default=0)
    last_total = models.PositiveIntegerField(default=0)
    last_detail = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["dataset__title", "title"]

    def __str__(self):
        return self.title


class QualityIssue(BaseModel):
    STATUS = [("open", "Open"), ("investigating", "Investigating"), ("resolved", "Resolved (awaiting retest)"), ("closed", "Closed")]
    organization = _org()
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    dataset = models.ForeignKey(Dataset, on_delete=models.CASCADE, related_name="quality_issues")
    rule = models.ForeignKey(QualityRule, on_delete=models.SET_NULL, null=True, blank=True, related_name="issues")
    severity = models.CharField(max_length=8, choices=SEVERITY, default="medium")
    owner = _user()
    detected_at = models.DateTimeField()
    failed_records = models.PositiveIntegerField(default=0)
    impact = models.TextField(blank=True)
    resolution = models.TextField(blank=True)
    status = models.CharField(max_length=14, choices=STATUS, default="open")
    retest_passed = models.BooleanField(null=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["status", "-detected_at"]
        constraints = [models.UniqueConstraint(fields=["rule"], condition=~Q(status="closed"), name="bi_issue_one_open_per_rule")]

    def __str__(self):
        return self.title


class Reconciliation(BaseModel):
    organization = _org()
    kpi = models.ForeignKey(KPI, on_delete=models.CASCADE, related_name="reconciliations")
    source_label = models.CharField(max_length=160)
    period_start = models.DateField()
    period_end = models.DateField()
    source_total = models.DecimalField(max_digits=20, decimal_places=4, null=True, blank=True)
    analytical_total = models.DecimalField(max_digits=20, decimal_places=4, null=True, blank=True)
    difference = models.DecimalField(max_digits=20, decimal_places=4, null=True, blank=True)
    tolerance_pct = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    status = models.CharField(max_length=16, choices=[("matched", "Matched"), ("within_tolerance", "Within tolerance"), ("mismatch", "Mismatch"),
                                                      ("not_available", "Not available")])
    explanation = models.CharField(max_length=500, blank=True)
    run_at = models.DateTimeField()

    class Meta:
        ordering = ["-run_at"]


class MetricAlert(BaseModel):
    CONDITIONS = [("below", "Falls below"), ("above", "Rises above"), ("drop_pct", "Drops by more than % vs previous period"),
                  ("rise_pct", "Rises by more than % vs previous period")]
    organization = _org()
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    kpi = models.ForeignKey(KPI, on_delete=models.CASCADE, related_name="alerts")
    condition = models.CharField(max_length=10, choices=CONDITIONS)
    threshold = models.DecimalField(max_digits=18, decimal_places=2)
    period = models.CharField(max_length=16, default="last_30_days")
    severity = models.CharField(max_length=8, choices=SEVERITY, default="medium")
    frequency = models.CharField(max_length=8, choices=[("hourly", "Hourly"), ("daily", "Daily"), ("weekly", "Weekly")], default="daily")
    owner = _user()
    subscribers = models.ManyToManyField(USER, blank=True, related_name="+")
    escalate_to = _user()
    escalate_after_hours = models.PositiveSmallIntegerField(default=48)
    cooldown_hours = models.PositiveSmallIntegerField(default=24)
    suppress_until = models.DateTimeField(null=True, blank=True, help_text="Suppression window (maintenance, known incident).")
    suppress_reason = models.CharField(max_length=300, blank=True)
    active = models.BooleanField(default=True)
    state = models.CharField(max_length=10, choices=[("ok", "OK"), ("triggered", "Triggered"), ("suppressed", "Suppressed")], default="ok")
    last_evaluated_at = models.DateTimeField(null=True, blank=True)
    last_triggered_at = models.DateTimeField(null=True, blank=True)
    last_value = models.CharField(max_length=40, blank=True)
    escalated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title


class Forecast(BaseModel):
    METHODS = [("linear", "Linear trend"), ("moving_average", "Moving average"), ("seasonal_naive", "Seasonal naive (same period last cycle)")]
    organization = _org()
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    kpi = models.ForeignKey(KPI, on_delete=models.PROTECT, related_name="forecasts")
    method = models.CharField(max_length=16, choices=METHODS, default="linear")
    grain = models.CharField(max_length=6, choices=[("day", "Day"), ("month", "Month")], default="month")
    history_periods = models.PositiveSmallIntegerField(default=12)
    horizon = models.PositiveSmallIntegerField(default=3)
    assumptions = models.TextField(blank=True)
    confidence = models.CharField(max_length=6, choices=CONFIDENCE, default="medium")
    owner = _user()
    version = models.PositiveIntegerField(default=1)
    values = models.JSONField(default=list, blank=True, help_text="[{period, value, low, high}] — forecast, never actuals.")
    inputs = models.JSONField(default=list, blank=True, help_text="[{period, value}] actuals used as input.")
    accuracy = models.JSONField(default=dict, blank=True, help_text="{mape, bias, compared} once actuals exist.")
    status = models.CharField(max_length=10, choices=[("draft", "Draft"), ("published", "Published"), ("superseded", "Superseded")], default="draft")
    last_refreshed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class Scenario(BaseModel):
    KINDS = [("base", "Base case"), ("growth", "Growth case"), ("conservative", "Conservative case"), ("expansion", "Expansion case"),
             ("cost_increase", "Cost increase"), ("demand_decline", "Demand decline"), ("new_location", "New location"), ("new_service", "New service"),
             ("new_partner", "New partner"), ("custom", "Custom")]
    organization = _org()
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=16, choices=KINDS, default="custom")
    description = models.TextField(blank=True)
    owner = _user()
    period = models.CharField(max_length=16, default="last_month", help_text="Baseline period the drivers are applied to.")
    drivers = models.JSONField(default=list, help_text="[{kpi: code, change_pct}] — applied to a copy of the baseline, never to records.")
    results = models.JSONField(default=list, blank=True)
    assumptions = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=[("draft", "Draft"), ("reviewed", "Reviewed"), ("archived", "Archived")], default="draft")
    computed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class Insight(BaseModel):
    CATEGORIES = [("trend", "Trend"), ("opportunity", "Opportunity"), ("risk", "Risk"), ("exception", "Exception"), ("anomaly", "Anomaly"),
                  ("performance", "Performance")]
    STATUS = [("new", "New"), ("acknowledged", "Acknowledged"), ("in_review", "In review"), ("actioned", "Actioned"), ("dismissed", "Dismissed"),
              ("resolved", "Resolved")]
    SOURCES = [("rule", "Detection rule"), ("ai", "AI (generated)"), ("analyst", "Analyst")]
    organization = _org()
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=12, choices=CATEGORIES)
    severity = models.CharField(max_length=8, choices=SEVERITY, default="medium")
    module = models.CharField(max_length=40, blank=True, help_text="Affected Business OS module.")
    entity = models.CharField(max_length=200, blank=True, help_text="Affected entity (branch, partner, KPI …).")
    kpi = models.ForeignKey(KPI, on_delete=models.SET_NULL, null=True, blank=True, related_name="insights")
    metric_key = models.CharField(max_length=60, blank=True, help_text="Governed metric the evidence comes from (permission check on read).")
    summary = models.TextField()
    evidence = models.JSONField(default=list, blank=True, help_text="[{label, value}] observed facts.")
    inference = models.TextField(blank=True, help_text="What it may mean — labelled as inference, never as fact.")
    recommendation = models.TextField(blank=True, help_text="Recommended next step — never executed automatically.")
    confidence = models.CharField(max_length=6, choices=CONFIDENCE, default="medium")
    source = models.CharField(max_length=8, choices=SOURCES, default="rule")
    owner = _user()
    status = models.CharField(max_length=12, choices=STATUS, default="new")
    related_action = models.CharField(max_length=300, blank=True, help_text="Task, project, workflow or record the action lives in.")
    resolution = models.TextField(blank=True)
    detected_at = models.DateTimeField()
    acknowledged_by = _user()
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    dedupe_key = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ["status", "-detected_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "dedupe_key"], condition=~Q(dedupe_key="") & ~Q(status__in=["resolved", "dismissed"]),
                                               name="bi_insight_one_open")]

    def __str__(self):
        return self.title


class DecisionLog(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    decision = models.TextField()
    data_used = models.TextField(blank=True)
    assumptions = models.TextField(blank=True)
    decision_maker = _user()
    decided_on = models.DateField()
    expected_outcome = models.TextField(blank=True)
    actual_outcome = models.TextField(blank=True)
    review_on = models.DateField(null=True, blank=True)
    insight = models.ForeignKey(Insight, on_delete=models.SET_NULL, null=True, blank=True, related_name="decisions")
    kpis = models.ManyToManyField(KPI, blank=True, related_name="decisions")
    status = models.CharField(max_length=10, choices=[("recorded", "Recorded"), ("reviewed", "Outcome reviewed")], default="recorded")

    class Meta:
        ordering = ["-decided_on"]

    def __str__(self):
        return self.title


class Annotation(BaseModel):
    organization = _org()
    target_type = models.CharField(max_length=20, choices=[("dashboard", "Dashboard"), ("kpi", "KPI"), ("insight", "Insight"), ("report", "Report")])
    target_id = models.CharField(max_length=64, db_index=True)
    body = models.TextField(max_length=2000)
    point_date = models.DateField(null=True, blank=True, help_text="Annotates a point on a trend (e.g. 'promotion launched').")
    author = _user()

    class Meta:
        ordering = ["-created_at"]


class BEvent(BaseModel):
    """History for every analytics record (registers write here)."""

    organization = _org()
    record_type = models.CharField(max_length=40)
    record_id = models.CharField(max_length=64, db_index=True)
    kind = models.CharField(max_length=20)
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    actor = _user()
    data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]

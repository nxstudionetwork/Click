"""
AI & Automation records (Module 19). This module governs AI and automation; it never becomes a second permission
system, approval engine, task list, notification system or insight store.

  AISettings        organization switches: AI on/off, organization-wide emergency stop, limits, retention, redaction
  AIProvider / AIModel / AICapability   which providers and models are approved, for which capabilities and risk levels
  AIAgent           a named agent with purpose, owner, tools, maximum action level and limits. It acts as its own
                    ServiceAccount with its own Role (the Business OS permission system) — and when a person invokes it,
                    only what *both* may do is allowed
  AIRequest         every assistant / agent request: who, which capability, which tools, sources, denial, confidence,
                    model, size, cost and latency — the AI usage and audit trail (the prompt is stored redacted)
  AIRecommendation  a proposed action. Accepting never executes it silently: it becomes a task or an approval request
  AIEvaluation / AIIncident   quality evaluation of models and capabilities; AI incidents with owner and resolution
  Automation / AutomationVersion   trigger → conditions → actions, risk level, limits, lifecycle and full version history
  AutomationRun     every execution (or dry run) with steps, inputs, outputs, affected records, executor and approvals
  AutomationException   failures with owner, SLA, retry safety and resolution — automation never fails silently
  AutomationTemplate    reusable, configurable starting points
  EmergencyStop     who stopped what (organization, automation, agent, model, category), why, when and recovery
Human tasks use workflows.Task, approvals use the workflows engine, insights use apps.bi.Insight.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.organization.models import Organization

USER = settings.AUTH_USER_MODEL
RISK = [("low", "Low"), ("medium", "Medium"), ("high", "High")]
SEVERITY = [("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]
ACTION_LEVELS = [("read", "Read"), ("recommend", "Recommend"), ("draft", "Draft"), ("request_approval", "Request approval"), ("execute", "Execute"),
                 ("high_risk_execute", "High-risk execute")]
LIFECYCLE = [("draft", "Draft"), ("review", "In review"), ("approved", "Approved"), ("active", "Active"), ("paused", "Paused"), ("deprecated", "Deprecated"),
             ("retired", "Retired")]


def _org():
    return models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")


def _user(**kw):
    return models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", **kw)


class AISettings(BaseModel):
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="ai_settings")
    ai_enabled = models.BooleanField(default=True)
    automation_enabled = models.BooleanField(default=True)
    emergency_stop = models.BooleanField(default=False, help_text="Stops every automation and agent in the organization.")
    max_runs_per_hour = models.PositiveIntegerField(default=200, help_text="Organization-wide automation run ceiling.")
    max_chain_depth = models.PositiveSmallIntegerField(default=3, help_text="An automation started by another may go this deep, never further.")
    monthly_budget = models.DecimalField(max_digits=12, decimal_places=2, default=25000, help_text="AI spend budget (INR) — usage beyond it is refused.")
    redact_prompts = models.BooleanField(default=True, help_text="Store prompts with emails, phone numbers and card-like numbers masked.")
    request_retention_days = models.PositiveIntegerField(default=180)
    assistant_rate_per_hour = models.PositiveSmallIntegerField(default=60, help_text="Per person.")
    disabled_tools = models.JSONField(default=list, blank=True)


class AIProvider(BaseModel):
    KINDS = [("builtin", "Built-in (deterministic, on our servers)"), ("self_hosted", "Self-hosted model"), ("external", "External API")]
    organization = _org()
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=12, choices=KINDS, default="builtin")
    data_location = models.CharField(max_length=120, blank=True, help_text="Where prompts and data are processed.")
    contract_reference = models.CharField(max_length=160, blank=True, help_text="Data-processing agreement (Legal).")
    retains_data = models.BooleanField(default=False, help_text="Does the provider keep prompts or outputs?")
    status = models.CharField(max_length=10, choices=[("approved", "Approved"), ("suspended", "Suspended"), ("retired", "Retired")], default="approved")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class AIModel(BaseModel):
    STATUS = [("evaluating", "Evaluating"), ("approved", "Approved"), ("active", "Active"), ("suspended", "Suspended"), ("retired", "Retired")]
    organization = _org()
    number = models.CharField(max_length=20)
    provider = models.ForeignKey(AIProvider, on_delete=models.PROTECT, related_name="models")
    key = models.CharField(max_length=80)
    name = models.CharField(max_length=160)
    version = models.CharField(max_length=40, blank=True)
    max_risk = models.CharField(max_length=6, choices=RISK, default="low", help_text="Highest-risk capability this model is approved for.")
    cost_per_1k = models.DecimalField(max_digits=10, decimal_places=4, default=0, help_text="INR per 1,000 tokens (estimated).")
    context_window = models.PositiveIntegerField(default=8000)
    evaluation_summary = models.TextField(blank=True)
    approved_by = _user()
    approved_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=STATUS, default="evaluating")
    owner = _user()

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} {self.version}".strip()


class AICapability(BaseModel):
    organization = _org()
    key = models.SlugField(max_length=60)
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    risk = models.CharField(max_length=6, choices=RISK, default="low")
    model = models.ForeignKey(AIModel, on_delete=models.SET_NULL, null=True, blank=True, related_name="capabilities")
    human_review = models.BooleanField(default=False, help_text="A person must review the output before it is used.")
    enabled = models.BooleanField(default=True)
    owner = _user()

    class Meta:
        ordering = ["risk", "name"]
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="ai_capability_key_unique")]

    def __str__(self):
        return self.name


class AIAgent(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20)
    name = models.CharField(max_length=160)
    purpose = models.TextField()
    owner = _user()
    service_account = models.OneToOneField("access.ServiceAccount", on_delete=models.SET_NULL, null=True, blank=True, related_name="ai_agent")
    role = models.ForeignKey("access.Role", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                             help_text="Business OS role the agent acts with — its only source of permissions.")
    modules = models.JSONField(default=list, blank=True)
    tools = models.JSONField(default=list, blank=True, help_text="Approved tool keys the agent may use.")
    max_action = models.CharField(max_length=18, choices=ACTION_LEVELS, default="recommend")
    requires_approval = models.BooleanField(default=True, help_text="Anything beyond a recommendation goes through an approval request.")
    max_actions_per_day = models.PositiveIntegerField(default=50)
    monthly_budget = models.DecimalField(max_digits=10, decimal_places=2, default=2000)
    environment = models.CharField(max_length=12, choices=[("production", "Production"), ("staging", "Staging"), ("sandbox", "Sandbox")], default="production")
    risk = models.CharField(max_length=6, choices=RISK, default="medium")
    status = models.CharField(max_length=12, choices=LIFECYCLE, default="draft")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    stopped = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class AIRequest(BaseModel):
    KINDS = [("assistant", "Assistant"), ("ask", "Ask Business OS"), ("analyst", "AI analyst"), ("agent", "Agent"), ("automation", "Automation"),
             ("builder", "Automation builder")]
    organization = _org()
    number = models.CharField(max_length=20)
    kind = models.CharField(max_length=12, choices=KINDS, default="assistant")
    user = _user()
    agent = models.ForeignKey(AIAgent, on_delete=models.SET_NULL, null=True, blank=True, related_name="requests")
    capability = models.CharField(max_length=60, blank=True)
    prompt = models.TextField(blank=True, help_text="Stored redacted.")
    answer = models.TextField(blank=True)
    tools = models.JSONField(default=list, blank=True)
    sources = models.JSONField(default=list, blank=True)
    denied = models.BooleanField(default=False)
    blocked_reason = models.CharField(max_length=200, blank=True, help_text="Safety control that stopped the request (injection, rate, budget …).")
    confidence = models.CharField(max_length=6, blank=True)
    provider = models.CharField(max_length=60, blank=True)
    model = models.ForeignKey(AIModel, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    tokens = models.PositiveIntegerField(default=0)
    cost = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    feedback = models.CharField(max_length=12, blank=True, choices=[("helpful", "Helpful"), ("not_helpful", "Not helpful"), ("wrong", "Wrong")])
    feedback_note = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "created_at"], name="ai_request_org_created_idx")]


class AIRecommendation(BaseModel):
    STATUS = [("proposed", "Proposed"), ("accepted", "Accepted"), ("in_approval", "Awaiting approval"), ("converted", "Converted to work"),
              ("rejected", "Rejected"), ("expired", "Expired")]
    organization = _org()
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    module = models.CharField(max_length=40, blank=True)
    resource_type = models.CharField(max_length=60, blank=True)
    resource_id = models.CharField(max_length=64, blank=True)
    link = models.CharField(max_length=200, blank=True)
    rationale = models.TextField(help_text="Why — the evidence, labelled as facts and inference.")
    proposed_action = models.JSONField(default=dict, blank=True, help_text="{kind: task|approval|automation, ...} — never executed automatically.")
    action_level = models.CharField(max_length=18, choices=ACTION_LEVELS, default="recommend")
    risk = models.CharField(max_length=6, choices=RISK, default="medium")
    confidence = models.CharField(max_length=6, choices=[("low", "Low"), ("medium", "Medium"), ("high", "High")], default="medium")
    source = models.CharField(max_length=12, choices=[("agent", "Agent"), ("automation", "Automation"), ("ai", "AI analysis"), ("process", "Process intelligence")],
                              default="ai")
    agent = models.ForeignKey(AIAgent, on_delete=models.SET_NULL, null=True, blank=True, related_name="recommendations")
    owner = _user()
    status = models.CharField(max_length=12, choices=STATUS, default="proposed")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    task = models.ForeignKey("workflows.Task", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    decided_by = _user()
    decided_at = models.DateTimeField(null=True, blank=True)
    outcome = models.TextField(blank=True)
    dedupe_key = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ["status", "-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "dedupe_key"], condition=~Q(dedupe_key="") & Q(status="proposed"),
                                               name="ai_rec_one_open")]

    def __str__(self):
        return self.title


class AIEvaluation(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    model = models.ForeignKey(AIModel, on_delete=models.CASCADE, related_name="evaluations")
    capability = models.ForeignKey(AICapability, on_delete=models.SET_NULL, null=True, blank=True, related_name="evaluations")
    test_set = models.CharField(max_length=200, help_text="What was tested (questions, cases, documents).")
    cases = models.PositiveIntegerField(default=0)
    accuracy_pct = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    grounded_pct = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True, help_text="Answers with a valid source.")
    leakage_found = models.BooleanField(default=False, help_text="Any answer exposed data the asker couldn't see.")
    notes = models.TextField(blank=True)
    evaluated_by = _user()
    evaluated_on = models.DateField()
    result = models.CharField(max_length=12, choices=[("pass", "Pass"), ("fail", "Fail"), ("conditional", "Conditional")], default="pass")

    class Meta:
        ordering = ["-evaluated_on"]


class AIIncident(BaseModel):
    STATUS = [("open", "Open"), ("investigating", "Investigating"), ("resolved", "Resolved"), ("closed", "Closed")]
    organization = _org()
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=16, choices=[("wrong_answer", "Wrong / ungrounded answer"), ("data_exposure", "Data exposure"),
                                                    ("prompt_injection", "Prompt injection"), ("bad_action", "Unsafe action"), ("bias", "Bias / unfair output"),
                                                    ("outage", "Model or provider failure"), ("other", "Other")])
    severity = models.CharField(max_length=8, choices=SEVERITY, default="medium")
    request = models.ForeignKey(AIRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name="incidents")
    agent = models.ForeignKey(AIAgent, on_delete=models.SET_NULL, null=True, blank=True, related_name="incidents")
    model = models.ForeignKey(AIModel, on_delete=models.SET_NULL, null=True, blank=True, related_name="incidents")
    description = models.TextField()
    owner = _user()
    reported_by = _user()
    resolution = models.TextField(blank=True)
    status = models.CharField(max_length=14, choices=STATUS, default="open")

    class Meta:
        ordering = ["status", "-created_at"]


class AutomationTemplate(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20)
    name = models.CharField(max_length=160)
    category = models.CharField(max_length=40)
    description = models.TextField(blank=True)
    trigger = models.JSONField(default=dict)
    conditions = models.JSONField(default=dict, blank=True)
    actions = models.JSONField(default=list)
    risk = models.CharField(max_length=6, choices=RISK, default="low")
    status = models.CharField(max_length=10, choices=[("active", "Active"), ("retired", "Retired")], default="active")

    class Meta:
        ordering = ["category", "name"]

    def __str__(self):
        return self.name


class Automation(BaseModel):
    FAILURE = [("stop", "Stop and raise an exception"), ("continue", "Continue with the next step and raise an exception")]
    organization = _org()
    number = models.CharField(max_length=20)
    name = models.CharField(max_length=200)
    purpose = models.TextField()
    category = models.CharField(max_length=40, default="operations")
    owner = _user()
    template = models.ForeignKey(AutomationTemplate, on_delete=models.SET_NULL, null=True, blank=True, related_name="automations")
    trigger = models.JSONField(default=dict, help_text='{"type": "event|schedule|manual", "source": "legal.contract.expiring", "params": {...}}')
    conditions = models.JSONField(default=dict, blank=True, help_text='{"all": [{"field": "...", "op": "gt", "value": 1}, {"any": [...]}, {"not": {...}}]}')
    actions = models.JSONField(default=list, help_text='[{"type": "notify", "params": {...}}, ...] — only catalog actions')
    risk = models.CharField(max_length=6, choices=RISK, default="low")
    max_runs_per_hour = models.PositiveIntegerField(default=30)
    max_records_per_run = models.PositiveIntegerField(default=50)
    cooldown_hours = models.PositiveIntegerField(default=24, help_text="The same record isn't processed again within this window.")
    retry_limit = models.PositiveSmallIntegerField(default=2)
    timeout_seconds = models.PositiveIntegerField(default=60)
    failure_policy = models.CharField(max_length=10, choices=FAILURE, default="stop")
    sla_hours = models.PositiveIntegerField(default=24, help_text="Time to resolve an exception.")
    status = models.CharField(max_length=12, choices=LIFECYCLE, default="draft")
    version = models.PositiveIntegerField(default=1)
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved_by = _user()
    activated_by = _user()
    activated_at = models.DateTimeField(null=True, blank=True)
    review_on = models.DateField(null=True, blank=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    next_run_at = models.DateTimeField(null=True, blank=True)
    stopped = models.BooleanField(default=False, help_text="Emergency-stopped (separate from paused: needs an explicit recovery).")
    change_summary = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class AutomationVersion(BaseModel):
    automation = models.ForeignKey(Automation, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    snapshot = models.JSONField(default=dict)
    change_summary = models.CharField(max_length=300, blank=True)
    author = _user()
    approved_by = _user()
    activated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-version"]
        constraints = [models.UniqueConstraint(fields=["automation", "version"], name="automation_version_unique")]


class AutomationRun(BaseModel):
    STATUS = [("queued", "Queued"), ("running", "Running"), ("waiting", "Waiting"), ("waiting_approval", "Waiting for approval"), ("completed", "Completed"),
              ("failed", "Failed"), ("partial", "Partially completed"), ("cancelled", "Cancelled"), ("timed_out", "Timed out"), ("retrying", "Retrying"),
              ("skipped", "Skipped (conditions not met)")]
    organization = _org()
    number = models.CharField(max_length=20)
    automation = models.ForeignKey(Automation, on_delete=models.CASCADE, related_name="runs")
    version = models.PositiveIntegerField(default=1)
    dry_run = models.BooleanField(default=False)
    trigger = models.JSONField(default=dict, blank=True, help_text="What started it.")
    record_type = models.CharField(max_length=60, blank=True)
    record_id = models.CharField(max_length=64, blank=True)
    record_label = models.CharField(max_length=200, blank=True)
    inputs = models.JSONField(default=dict, blank=True)
    steps = models.JSONField(default=list, blank=True, help_text="[{action, status, output, error, at}]")
    affected = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=18, choices=STATUS, default="queued")
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    executor = models.CharField(max_length=120, blank=True, help_text="Service identity (or the person, for a manual run).")
    started_by = _user()
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    retries = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=500, blank=True)
    depth = models.PositiveSmallIntegerField(default=0)
    chain = models.JSONField(default=list, blank=True, help_text="Automations that led to this run (loop detection).")
    dedupe_key = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["automation", "dedupe_key"], name="automation_run_dedupe_idx")]


class AutomationException(BaseModel):
    STATUS = [("open", "Open"), ("retrying", "Retrying"), ("escalated", "Escalated"), ("resolved", "Resolved"), ("cancelled", "Cancelled")]
    organization = _org()
    number = models.CharField(max_length=20)
    run = models.ForeignKey(AutomationRun, on_delete=models.CASCADE, related_name="exceptions")
    automation = models.ForeignKey(Automation, on_delete=models.CASCADE, related_name="exceptions")
    step = models.CharField(max_length=60, blank=True)
    reason = models.CharField(max_length=500)
    severity = models.CharField(max_length=8, choices=SEVERITY, default="medium")
    owner = _user()
    due_at = models.DateTimeField(null=True, blank=True)
    retry_safe = models.BooleanField(default=True, help_text="False for financial / security / external steps — never retried blindly.")
    root_cause = models.TextField(blank=True)
    resolution = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="open")
    escalated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["status", "-created_at"]


class EmergencyStop(BaseModel):
    SCOPES = [("organization", "Everything (organization)"), ("automation", "One automation"), ("category", "Automation category"), ("agent", "One agent"),
              ("model", "One AI model")]
    organization = _org()
    scope = models.CharField(max_length=12, choices=SCOPES)
    target = models.CharField(max_length=120, blank=True, help_text="Id, category or model key.")
    target_label = models.CharField(max_length=200, blank=True)
    reason = models.CharField(max_length=500)
    stopped_by = _user()
    affected_runs = models.PositiveIntegerField(default=0)
    lifted_by = _user()
    lifted_at = models.DateTimeField(null=True, blank=True)
    recovery = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-created_at"]


class AIEvent(BaseModel):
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

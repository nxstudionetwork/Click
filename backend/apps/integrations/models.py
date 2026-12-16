"""
Integrations (module 23 in this repository): how Click connects its own systems and external systems, exchanges data,
synchronizes records, triggers processes and monitors those connections. It never owns business data — the owning
module stays the source of truth — and it doesn't duplicate identity (service accounts), credentials (Administration),
approvals, audit, notifications or alerts: it calls them.

Provider / connector / connection / credential / integration stay separate (spec §150):

  Provider, Connector  the code catalog (apps.integrations.catalog): the external company and the reusable capability
  Connection           an actual configured account or system for a connector, per environment; health, circuit breaker
  Credential           apps.sysadmin.Credential — where the secret lives (a reference), expiry and rotation
  Integration          the complete business and technical relationship: purpose, owners, pattern, direction, data
                       classification, criticality, SLA, runbook, dependencies, lifecycle and version
  ApiDefinition        the API catalog with versions, audience, scopes, rate limits, deprecation and sunset
  ApiClient            who may call Click's APIs: a service account (apps.access) plus scopes, rate limit and environment
  EventType / Event    the event catalog (owner, schema, version, PII) and the published event stream
  WebhookEndpoint      incoming (signature, timestamp, replay protection, rate limit, schema) and outgoing (signed, retried)
  Subscription / Delivery   who receives which events; each delivery attempt with retries and the dead-letter queue
  InboundMessage       every incoming webhook call, accepted or rejected, with its idempotency key
  Mapping              entity and field mapping, transformations, source of truth, conflict policy, de-duplication keys
  SyncJob / SyncRecord / ExternalLink / SyncConflict   synchronization runs, staged records, identity resolution, conflicts
  ReconciliationRun    Click vs external totals, kept as distinct values (never one "revenue" number)
  IntegrationLog       request and processing log (masked), the source for monitoring
  IntegrationEvent     register history
"""

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.organization.models import Organization

USER = settings.AUTH_USER_MODEL
ENVIRONMENTS = [("sandbox", "Sandbox"), ("staging", "Staging"), ("production", "Production")]
CRITICALITY = [("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]
CLASSIFICATION = [("public", "Public"), ("internal", "Internal"), ("confidential", "Confidential"), ("restricted", "Restricted")]
HEALTH = [("unknown", "Unknown"), ("healthy", "Healthy"), ("degraded", "Degraded"), ("failed", "Failed")]
ERROR_CLASSES = [("authentication", "Authentication"), ("authorization", "Authorization"), ("validation", "Validation"), ("rate_limit", "Rate limit"),
                 ("network", "Network"), ("timeout", "Timeout"), ("provider", "Provider"), ("business", "Business rule"), ("data", "Data / mapping"),
                 ("system", "Click system")]


def _org():
    return models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")


def _user(**kw):
    return models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", **kw)


def _approval():
    return models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


def _partner():
    return models.ForeignKey("partners.Partner", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                             help_text="Set for a partner's own connection; partners never see each other's.")


class Connection(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=120)
    connector = models.CharField(max_length=40, help_text="Connector key from the catalog.")
    environment = models.CharField(max_length=12, default="sandbox", choices=ENVIRONMENTS)
    auth_method = models.CharField(max_length=12, default="api_key", choices=[("api_key", "API key"), ("oauth2", "OAuth 2.0"), ("basic", "Basic"),
                                                                             ("certificate", "Certificate (mTLS)"), ("hmac", "Signed (HMAC)"),
                                                                             ("sftp_key", "SFTP key"), ("none", "None")])
    credential = models.ForeignKey("sysadmin.Credential", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    oauth_scopes = models.JSONField(default=list, blank=True)
    account_ref = models.CharField(max_length=120, blank=True, help_text="Account or merchant ID at the provider (not a secret).")
    base_url = models.CharField(max_length=300, blank=True)
    owner = _user()
    partner = _partner()
    status = models.CharField(max_length=12, default="pending", choices=[("pending", "Pending setup"), ("active", "Active"), ("failed", "Failed"),
                                                                         ("expired", "Authentication expired"), ("revoked", "Revoked")])
    health = models.CharField(max_length=10, default="unknown", choices=HEALTH)
    last_tested_at = models.DateTimeField(null=True, blank=True)
    last_test_result = models.CharField(max_length=300, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_failure_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    circuit = models.CharField(max_length=10, default="closed", choices=[("closed", "Closed"), ("open", "Open"), ("half_open", "Testing recovery")])
    failure_count = models.PositiveIntegerField(default=0)
    circuit_opened_at = models.DateTimeField(null=True, blank=True)
    requests_today = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["name"]


class Integration(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=160)
    connector = models.CharField(max_length=40)
    category = models.CharField(max_length=30, blank=True)
    description = models.TextField(blank=True)
    purpose = models.TextField(blank=True)
    kind = models.CharField(max_length=10, default="external", choices=[("external", "External"), ("internal", "Internal"), ("partner", "Partner"),
                                                                         ("custom", "Custom")])
    connection = models.ForeignKey(Connection, on_delete=models.SET_NULL, null=True, blank=True, related_name="integrations")
    environment = models.CharField(max_length=12, default="sandbox", choices=ENVIRONMENTS)
    owner = _user()
    technical_owner = _user()
    business_owner = _user()
    partner = _partner()
    status = models.CharField(max_length=16, default="draft", choices=[
        ("draft", "Draft"), ("pending_approval", "Pending approval"), ("configuring", "Configuring"), ("testing", "Testing"), ("active", "Active"),
        ("degraded", "Degraded"), ("failed", "Failed"), ("auth_expired", "Authentication expired"), ("suspended", "Suspended"),
        ("maintenance", "Maintenance"), ("deprecated", "Deprecated"), ("retired", "Retired")])
    health = models.CharField(max_length=10, default="unknown", choices=HEALTH)
    version = models.CharField(max_length=20, default="1.0")
    direction = models.CharField(max_length=14, default="outbound", choices=[("inbound", "Inbound"), ("outbound", "Outbound"),
                                                                            ("bidirectional", "Bidirectional")])
    pattern = models.CharField(max_length=12, default="api", choices=[("api", "Real-time API"), ("event", "Event-driven"), ("webhook", "Webhook"),
                                                                       ("batch", "Scheduled batch"), ("file", "File transfer")])
    data_classification = models.CharField(max_length=12, default="internal", choices=CLASSIFICATION)
    personal_data = models.BooleanField(default=False)
    financial = models.BooleanField(default=False)
    criticality = models.CharField(max_length=10, default="medium", choices=CRITICALITY)
    sla_success_pct = models.DecimalField(max_digits=5, decimal_places=2, default=99)
    sla_latency_ms = models.PositiveIntegerField(default=2000)
    sync_every_minutes = models.PositiveIntegerField(null=True, blank=True, help_text="Scheduled synchronization; empty = manual or event-driven.")
    payload_logging = models.BooleanField(default=False, help_text="Keep masked payloads in logs (off by default).")
    log_retention_days = models.PositiveSmallIntegerField(default=30)
    data_residency = models.CharField(max_length=40, default="India")
    documentation = models.CharField(max_length=300, blank=True)
    runbook = models.TextField(blank=True, help_text="Recovery procedure: what to check, who to call, how to fall back.")
    fallback = models.CharField(max_length=200, blank=True)
    dependencies = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="dependents")
    approval = _approval()
    activated_at = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_failure_at = models.DateTimeField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["name"]


class ApiDefinition(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    key = models.CharField(max_length=60)
    name = models.CharField(max_length=120)
    version = models.CharField(max_length=10, default="v1")
    base_path = models.CharField(max_length=160)
    owner_module = models.CharField(max_length=40, blank=True)
    audience = models.CharField(max_length=10, default="internal", choices=[("internal", "Internal"), ("partner", "Partner"), ("public", "Public")])
    scopes = models.JSONField(default=list, blank=True)
    rate_limit_per_min = models.PositiveIntegerField(default=120)
    description = models.TextField(blank=True)
    documentation = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "Draft"), ("active", "Active"), ("deprecated", "Deprecated"),
                                                                       ("retired", "Retired")])
    sunset_on = models.DateField(null=True, blank=True)
    replaced_by = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["key", "version"]
        constraints = [models.UniqueConstraint(fields=["organization", "key", "version"], name="int_api_version_unique")]


class ApiClient(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, default="internal", choices=[("internal", "Internal service"), ("partner", "Partner"),
                                                                         ("external", "External system")])
    service_account = models.OneToOneField("access.ServiceAccount", on_delete=models.SET_NULL, null=True, blank=True, related_name="api_client")
    scopes = models.JSONField(default=list, blank=True, help_text="API scopes, e.g. orders.read")
    rate_limit_per_min = models.PositiveIntegerField(default=60)
    environment = models.CharField(max_length=12, default="sandbox", choices=ENVIRONMENTS)
    owner = _user()
    partner = _partner()
    purpose = models.TextField(blank=True)
    expires_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "Draft"), ("review", "Awaiting approval"), ("active", "Active"),
                                                                       ("suspended", "Suspended"), ("revoked", "Revoked")])
    approval = _approval()
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name"]


class EventType(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    key = models.CharField(max_length=60)
    name = models.CharField(max_length=120)
    owner_module = models.CharField(max_length=40)
    description = models.TextField(blank=True)
    version = models.PositiveSmallIntegerField(default=1)
    schema = models.JSONField(default=dict, blank=True, help_text='{"fields": {"order_id": "string", "amount": "number"}, "required": ["order_id"]}')
    pii_fields = models.JSONField(default=list, blank=True, help_text="Masked in logs and replays.")
    financial = models.BooleanField(default=False, help_text="Replays need approval.")
    status = models.CharField(max_length=12, default="active", choices=[("active", "Active"), ("deprecated", "Deprecated")])

    class Meta:
        ordering = ["key"]
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="int_event_type_unique")]


class Event(BaseModel):
    organization = _org()
    type = models.CharField(max_length=60, db_index=True)
    version = models.PositiveSmallIntegerField(default=1)
    source = models.CharField(max_length=60)
    subject = models.CharField(max_length=120, blank=True)
    data = models.JSONField(default=dict, blank=True)
    idempotency_key = models.CharField(max_length=120)
    sequence = models.PositiveBigIntegerField(default=0)
    occurred_at = models.DateTimeField()

    class Meta:
        ordering = ["-sequence"]
        constraints = [models.UniqueConstraint(fields=["organization", "idempotency_key"], name="int_event_idem_unique")]


class WebhookEndpoint(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=120)
    direction = models.CharField(max_length=8, default="outbound", choices=[("inbound", "Incoming"), ("outbound", "Outgoing")])
    integration = models.ForeignKey(Integration, on_delete=models.SET_NULL, null=True, blank=True, related_name="webhooks")
    url = models.CharField(max_length=300, blank=True, help_text="Outgoing: the receiver's HTTPS URL. Incoming: generated by Click.")
    secret = models.ForeignKey("sysadmin.Credential", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                               help_text="Signing secret (a reference, e.g. env:CLICK_WEBHOOK_SECRET).")
    environment = models.CharField(max_length=12, default="sandbox", choices=ENVIRONMENTS)
    event_types = models.JSONField(default=list, blank=True, help_text="Incoming: the event types accepted.")
    tolerance_seconds = models.PositiveIntegerField(default=300)
    rate_limit_per_min = models.PositiveIntegerField(default=120)
    sandbox_behaviour = models.CharField(max_length=12, default="accept", choices=[("accept", "Accept"), ("timeout", "Time out"),
                                                                                  ("reject", "Reject (400)"), ("unauthorized", "Unauthorized (401)"),
                                                                                  ("error", "Server error (500)")],
                                         help_text="Sandbox only: how the simulated receiver answers.")
    owner = _user()
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "Draft"), ("review", "Awaiting approval"), ("active", "Active"),
                                                                       ("paused", "Paused"), ("disabled", "Disabled")])
    approval = _approval()
    consecutive_failures = models.PositiveIntegerField(default=0)
    disabled_reason = models.CharField(max_length=200, blank=True)
    last_delivery_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name"]


class Subscription(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=120)
    event_type = models.CharField(max_length=60)
    endpoint = models.ForeignKey(WebhookEndpoint, on_delete=models.PROTECT, related_name="subscriptions")
    filter = models.JSONField(default=dict, blank=True, help_text='Only events whose data matches, e.g. {"city": "Hyderabad"}')
    max_attempts = models.PositiveSmallIntegerField(default=6)
    owner = _user()
    status = models.CharField(max_length=10, default="active", choices=[("active", "Active"), ("paused", "Paused"), ("retired", "Retired")])

    class Meta:
        ordering = ["event_type", "name"]


class Delivery(BaseModel):
    @property
    def label(self):  # the record title in lists and drawers
        return f"{self.event.type} → {self.endpoint.name}"

    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="deliveries")
    subscription = models.ForeignKey(Subscription, on_delete=models.SET_NULL, null=True, blank=True, related_name="deliveries")
    endpoint = models.ForeignKey(WebhookEndpoint, on_delete=models.CASCADE, related_name="deliveries")
    status = models.CharField(max_length=20, default="pending", choices=[
        ("pending", "Pending"), ("retrying", "Retrying"), ("delivered", "Delivered"), ("dead_lettered", "Dead-lettered"),
        ("awaiting_approval", "Replay awaiting approval"), ("discarded", "Discarded"), ("resolved", "Resolved")])
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=6)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    response_code = models.PositiveSmallIntegerField(null=True, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    error_class = models.CharField(max_length=14, blank=True, choices=ERROR_CLASSES)
    last_error = models.CharField(max_length=300, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    simulated = models.BooleanField(default=False)
    replay_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="replays")
    approval = _approval()
    resolved_by = _user()
    resolution = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]


class InboundMessage(BaseModel):
    organization = _org()
    endpoint = models.ForeignKey(WebhookEndpoint, on_delete=models.CASCADE, related_name="messages")
    message_id = models.CharField(max_length=120)
    type = models.CharField(max_length=60, blank=True)
    status = models.CharField(max_length=10, choices=[("accepted", "Accepted"), ("rejected", "Rejected"), ("duplicate", "Duplicate")])
    reason = models.CharField(max_length=200, blank=True)
    error_class = models.CharField(max_length=14, blank=True, choices=ERROR_CLASSES)
    signature_valid = models.BooleanField(default=False)
    event = models.ForeignKey(Event, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    data = models.JSONField(default=dict, blank=True, help_text="Masked; kept only when the integration logs payloads.")

    class Meta:
        ordering = ["-created_at"]


class Mapping(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=120)
    integration = models.ForeignKey(Integration, on_delete=models.CASCADE, related_name="mappings")
    click_entity = models.CharField(max_length=30)
    external_entity = models.CharField(max_length=60)
    fields = models.JSONField(default=list, blank=True,
                              help_text='[{"click": "name", "external": "DisplayName", "transform": "trim", "required": true, "authority": "click"}]')
    source_of_truth = models.CharField(max_length=10, default="click", choices=[("click", "Click"), ("external", "External system"),
                                                                                ("field", "Per field")])
    conflict_policy = models.CharField(max_length=12, default="manual", choices=[("source_wins", "Source wins"), ("target_wins", "Target wins"),
                                                                                 ("latest", "Latest update"), ("field", "Field authority"),
                                                                                 ("manual", "Manual resolution")])
    dedupe_keys = models.JSONField(default=list, blank=True, help_text="Click fields that identify the same record, e.g. gstin, email")
    version = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=10, default="draft", choices=[("draft", "Draft"), ("active", "Active"), ("retired", "Retired")])

    class Meta:
        ordering = ["name"]


class SyncJob(BaseModel):
    @property
    def label(self):  # the record title in lists and drawers
        return f"{self.integration.name} · {self.get_mode_display().lower()} sync"

    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    integration = models.ForeignKey(Integration, on_delete=models.CASCADE, related_name="syncs")
    mapping = models.ForeignKey(Mapping, on_delete=models.SET_NULL, null=True, blank=True, related_name="syncs")
    direction = models.CharField(max_length=8, default="import", choices=[("import", "External → Click"), ("export", "Click → External")])
    mode = models.CharField(max_length=12, default="incremental", choices=[("incremental", "Incremental"), ("full", "Full")])
    status = models.CharField(max_length=10, default="queued", choices=[("queued", "Queued"), ("running", "Running"), ("succeeded", "Succeeded"),
                                                                        ("partial", "Partly failed"), ("failed", "Failed"), ("delayed", "Delayed"),
                                                                        ("cancelled", "Cancelled")])
    counts = models.JSONField(default=dict, blank=True)
    cursor_from = models.CharField(max_length=60, blank=True)
    cursor_to = models.CharField(max_length=60, blank=True)
    error = models.CharField(max_length=300, blank=True)
    error_class = models.CharField(max_length=14, blank=True, choices=ERROR_CLASSES)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    triggered_by = _user()

    class Meta:
        ordering = ["-created_at"]


class SyncRecord(BaseModel):
    """A record a sync read or wrote, after mapping and validation. Imports are staged here: the owning module applies them."""
    organization = _org()
    job = models.ForeignKey(SyncJob, on_delete=models.CASCADE, related_name="records")
    entity = models.CharField(max_length=30)
    external_id = models.CharField(max_length=120, blank=True)
    click_id = models.CharField(max_length=64, blank=True)
    action = models.CharField(max_length=10, choices=[("create", "New"), ("update", "Update"), ("skip", "Unchanged"), ("duplicate", "Duplicate"),
                                                      ("conflict", "Conflict"), ("invalid", "Invalid")])
    data = models.JSONField(default=dict, blank=True)
    errors = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["created_at"]


class ExternalLink(BaseModel):
    """Identity resolution: the same record in Click and in the external system."""
    organization = _org()
    integration = models.ForeignKey(Integration, on_delete=models.CASCADE, related_name="links")
    entity = models.CharField(max_length=30)
    click_id = models.CharField(max_length=64, blank=True, help_text="Empty until the owning module applies the staged record.")
    external_id = models.CharField(max_length=120)
    values = models.JSONField(default=dict, blank=True, help_text="Last agreed mapped values — the base for change and conflict detection.")
    checksum = models.CharField(max_length=64, blank=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["integration", "entity", "external_id"], name="int_link_external_unique"),
                       models.UniqueConstraint(fields=["integration", "entity", "click_id"], condition=~models.Q(click_id=""),
                                               name="int_link_click_unique")]


class SyncConflict(BaseModel):
    @property
    def label(self):  # the record title in lists and drawers
        return f"{self.field} on {self.external_id}"

    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    integration = models.ForeignKey(Integration, on_delete=models.CASCADE, related_name="conflicts")
    job = models.ForeignKey(SyncJob, on_delete=models.SET_NULL, null=True, blank=True, related_name="conflicts")
    entity = models.CharField(max_length=30)
    click_id = models.CharField(max_length=64, blank=True)
    external_id = models.CharField(max_length=120, blank=True)
    field = models.CharField(max_length=60)
    click_value = models.JSONField(null=True, blank=True)
    external_value = models.JSONField(null=True, blank=True)
    status = models.CharField(max_length=10, default="open", choices=[("open", "Open"), ("resolved", "Resolved")])
    resolution = models.CharField(max_length=10, blank=True, choices=[("click", "Keep Click value"), ("external", "Take external value"),
                                                                      ("manual", "Manual value")])
    resolved_value = models.JSONField(null=True, blank=True)
    resolved_by = _user()
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class ReconciliationRun(BaseModel):
    @property
    def label(self):  # the record title in lists and drawers
        return f"{self.integration.name} · {self.period_start:%d %b} – {self.period_end:%d %b %Y}"

    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    integration = models.ForeignKey(Integration, on_delete=models.CASCADE, related_name="reconciliations")
    kind = models.CharField(max_length=10, default="records", choices=[("records", "Records"), ("payments", "Payments & settlements")])
    period_start = models.DateField()
    period_end = models.DateField()
    click_totals = models.JSONField(default=dict, blank=True)
    external_totals = models.JSONField(default=dict, blank=True)
    matched = models.PositiveIntegerField(default=0)
    mismatches = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, default="matched", choices=[("matched", "Matched"), ("mismatched", "Mismatches"), ("resolved", "Resolved")])
    run_by = _user()
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]


class IntegrationLog(BaseModel):
    organization = _org()
    integration = models.ForeignKey(Integration, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    connection = models.ForeignKey(Connection, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    api_client = models.ForeignKey(ApiClient, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    kind = models.CharField(max_length=10, choices=[("api", "API call"), ("webhook", "Webhook"), ("event", "Event"), ("sync", "Sync"),
                                                    ("test", "Test"), ("circuit", "Circuit breaker")])
    direction = models.CharField(max_length=8, default="outbound", choices=[("inbound", "Inbound"), ("outbound", "Outbound"), ("internal", "Internal")])
    operation = models.CharField(max_length=120)
    outcome = models.CharField(max_length=8, choices=[("success", "Success"), ("failure", "Failure")])
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    error_class = models.CharField(max_length=14, blank=True, choices=ERROR_CLASSES)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    correlation_id = models.CharField(max_length=64, blank=True)
    summary = models.CharField(max_length=300, blank=True)
    payload = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "created_at"]), models.Index(fields=["organization", "integration", "created_at"])]


class IntegrationEvent(BaseModel):
    organization = _org()
    record_type = models.CharField(max_length=40)
    record_id = models.CharField(max_length=64, db_index=True)
    kind = models.CharField(max_length=20)
    from_status = models.CharField(max_length=24, blank=True)
    to_status = models.CharField(max_length=24, blank=True)
    reason = models.TextField(blank=True)
    actor = _user()

    class Meta:
        ordering = ["-created_at"]

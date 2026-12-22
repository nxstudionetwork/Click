"""
Administration & System Settings records (module 22 in this repository). Administration configures and governs the platform;
it doesn't own business data, and it doesn't duplicate authentication, authorization (access), approvals (workflows),
notifications, communications, audit, documents, search, analytics or AI — it calls them.

  SettingValue      a value for a catalogued setting (apps.sysadmin.catalog) at a scope: organization → region → location →
                    department → user. More specific scopes override broader ones where the setting allows it, and the
                    effective value is always explainable (which scope it came from).
  ConfigChange      every change to a setting, feature flag or module: old → new, reason, risk, approval, schedule, apply,
                    verify, rollback. Low-risk changes apply directly; high-risk ones go through the approval engine.
  FeatureFlag       controlled flags with scope, rollout percentage, kill switch, owner and expiry
  ModuleSetting     module enablement per organization (with the reason); disabled modules leave the sidebar
  CustomField / Picklist / PicklistValue / CustomFieldValue / FormLayout   governed customization
  MaintenanceWindow planned and emergency maintenance with the user-facing message (shown as a banner; optionally read-only)
  Credential        certificates, keys and secrets — the *reference* to where the secret lives, owner, expiry, rotation
  ConfigSnapshot    exported / baseline configuration used for drift detection and import validation
  JobRun            history of scheduled jobs (which command, when, outcome, duration)
  AdminEvent        register history
"""

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.organization.models import Organization

USER = settings.AUTH_USER_MODEL
SCOPES = [("organization", "Organization"), ("region", "Region"), ("location", "Location"), ("department", "Department"), ("user", "User")]
RISK = [("low", "Low"), ("medium", "Medium"), ("high", "High")]


def _org():
    return models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")


def _user(**kw):
    return models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", **kw)


def _approval():
    return models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class SettingValue(BaseModel):
    organization = _org()
    key = models.CharField(max_length=80)
    scope = models.CharField(max_length=14, choices=SCOPES, default="organization")
    scope_id = models.CharField(max_length=64, blank=True, help_text="Blank for the organization scope.")
    scope_label = models.CharField(max_length=160, blank=True)
    value = models.JSONField(null=True)
    version = models.PositiveIntegerField(default=1)
    changed_by = _user()
    change = models.ForeignKey("ConfigChange", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "key", "scope", "scope_id"], name="sysadmin_setting_unique")]


class ConfigChange(BaseModel):
    STATUSES = [("draft", "Draft"), ("review", "In review"), ("approved", "Approved"), ("scheduled", "Scheduled"), ("applied", "Applied"),
                ("completed", "Verified & completed"), ("rejected", "Rejected"), ("cancelled", "Cancelled"), ("failed", "Failed"),
                ("rolled_back", "Rolled back")]
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    target = models.CharField(max_length=12, default="setting", choices=[("setting", "Setting"), ("flag", "Feature flag"), ("module", "Module"),
                                                                         ("numbering", "Numbering"), ("import", "Configuration import")])
    key = models.CharField(max_length=80)
    title = models.CharField(max_length=200)
    scope = models.CharField(max_length=14, choices=SCOPES, default="organization")
    scope_id = models.CharField(max_length=64, blank=True)
    scope_label = models.CharField(max_length=160, blank=True)
    old_value = models.JSONField(null=True, blank=True)
    new_value = models.JSONField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True, help_text="Import: the list of changes it carries.")
    reason = models.TextField()
    risk = models.CharField(max_length=8, choices=RISK, default="low")
    impact = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=12, choices=STATUSES, default="draft")
    approval = _approval()
    requested_by = _user()
    effective_at = models.DateTimeField(null=True, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    applied_by = _user()
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = _user()
    rollback_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="rollbacks")
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]


class FeatureFlag(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    key = models.SlugField(max_length=60)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    kind = models.CharField(max_length=12, default="release", choices=[("release", "Release / beta"), ("ops", "Operational"), ("experiment", "Experiment"),
                                                                        ("permission", "Feature access"), ("kill", "Kill switch")])
    module = models.CharField(max_length=40, blank=True)
    enabled = models.BooleanField(default=False)
    rollout = models.PositiveSmallIntegerField(default=100, help_text="Percentage of people in scope who get it (stable per person).")
    scope = models.CharField(max_length=14, choices=SCOPES, default="organization")
    targets = models.JSONField(default=list, blank=True, help_text="IDs of regions / locations / departments / users when scoped.")
    risk = models.CharField(max_length=8, choices=RISK, default="low")
    owner = _user()
    expires_on = models.DateField(null=True, blank=True, help_text="Temporary flags should be removed after this date.")
    status = models.CharField(max_length=10, default="active", choices=[("active", "Active"), ("retired", "Retired")])

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="sysadmin_flag_unique")]
        ordering = ["key"]


class ModuleSetting(BaseModel):
    organization = _org()
    module = models.CharField(max_length=40)
    enabled = models.BooleanField(default=True)
    reason = models.CharField(max_length=300, blank=True)
    changed_by = _user()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "module"], name="sysadmin_module_unique")]


class Picklist(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    key = models.SlugField(max_length=60)
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, default="active", choices=[("active", "Active"), ("inactive", "Inactive")])

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="sysadmin_picklist_unique")]
        ordering = ["name"]

    def __str__(self):
        return self.name


class PicklistValue(BaseModel):
    picklist = models.ForeignKey(Picklist, on_delete=models.CASCADE, related_name="values")
    value = models.SlugField(max_length=60)
    label = models.CharField(max_length=120)
    order = models.PositiveSmallIntegerField(default=0)
    active = models.BooleanField(default=True, help_text="Values used by records are deactivated, never deleted.")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["picklist", "value"], name="sysadmin_plv_unique")]
        ordering = ["order", "label"]


class CustomField(BaseModel):
    TYPES = [("text", "Text"), ("textarea", "Long text"), ("number", "Number"), ("date", "Date"), ("checkbox", "Yes / no"), ("select", "Picklist"),
             ("email", "Email"), ("url", "Link")]
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    entity = models.CharField(max_length=40, help_text="Which kind of record, e.g. procurement.supplier.")
    key = models.SlugField(max_length=60)
    label = models.CharField(max_length=120)
    type = models.CharField(max_length=10, choices=TYPES, default="text")
    picklist = models.ForeignKey(Picklist, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    required = models.BooleanField(default=False)
    sensitive = models.BooleanField(default=False, help_text="Hidden from people without the entity's sensitive permission.")
    help_text = models.CharField(max_length=200, blank=True)
    owner = _user()
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "Draft"), ("review", "In review"), ("active", "Active"),
                                                                       ("deprecated", "Deprecated")])
    approval = _approval()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "entity", "key"], name="sysadmin_cf_unique")]
        ordering = ["entity", "label"]


class CustomFieldValue(BaseModel):
    field = models.ForeignKey(CustomField, on_delete=models.PROTECT, related_name="values")
    record_id = models.CharField(max_length=64, db_index=True)
    value = models.JSONField(null=True)
    updated_by = _user()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["field", "record_id"], name="sysadmin_cfv_unique")]


class FormLayout(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    entity = models.CharField(max_length=40)
    name = models.CharField(max_length=120)
    sections = models.JSONField(default=list, blank=True, help_text='[{"title": "…", "fields": ["key", …]}] — only known fields.')
    is_default = models.BooleanField(default=False)
    status = models.CharField(max_length=10, default="draft", choices=[("draft", "Draft"), ("active", "Active"), ("retired", "Retired")])

    class Meta:
        ordering = ["entity", "name"]


class MaintenanceWindow(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    title = models.CharField(max_length=160)
    reason = models.TextField()
    kind = models.CharField(max_length=10, default="planned", choices=[("planned", "Planned"), ("emergency", "Emergency")])
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    services = models.JSONField(default=list, blank=True, help_text="Affected modules / services.")
    read_only = models.BooleanField(default=False, help_text="Changes are paused for people without the maintenance permission.")
    message = models.CharField(max_length=300, help_text="What people see.")
    status = models.CharField(max_length=12, default="scheduled", choices=[("scheduled", "Scheduled"), ("active", "In progress"),
                                                                           ("completed", "Completed"), ("cancelled", "Cancelled")])
    administrator = _user()
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-starts_at"]


class Credential(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=12, default="api_key", choices=[("api_key", "API key"), ("certificate", "Certificate"), ("oauth", "OAuth client"),
                                                                       ("password", "Service password"), ("ssh", "SSH / SFTP key"), ("signing", "Signing secret")])
    used_by = models.CharField(max_length=160, blank=True)
    secret_ref = models.CharField(max_length=120, help_text="Where the secret lives (server setting / vault path). Never the secret itself.")
    fingerprint = models.CharField(max_length=64, blank=True, help_text="Last characters or a hash, for identification only.")
    owner = _user()
    environment = models.CharField(max_length=12, default="production", choices=[("development", "Development"), ("test", "Test"),
                                                                                 ("staging", "Staging"), ("production", "Production")])
    issued_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    rotation_days = models.PositiveSmallIntegerField(null=True, blank=True)
    last_rotated_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, default="active", choices=[("active", "Active"), ("revoked", "Revoked"), ("expired", "Expired")])

    class Meta:
        ordering = ["expires_on", "name"]


class ConfigSnapshot(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, default="export", choices=[("export", "Export"), ("baseline", "Baseline"), ("import", "Import")])
    environment = models.CharField(max_length=12, blank=True)
    data = models.JSONField(default=dict)
    checksum = models.CharField(max_length=64)
    created_by = _user()

    class Meta:
        ordering = ["-created_at"]


class JobRun(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    job = models.CharField(max_length=60)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, default="running", choices=[("running", "Running"), ("succeeded", "Succeeded"), ("failed", "Failed")])
    summary = models.CharField(max_length=500, blank=True)
    triggered_by = _user()

    class Meta:
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["job", "started_at"], name="sysadmin_jobrun_job")]


class AdminEvent(BaseModel):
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

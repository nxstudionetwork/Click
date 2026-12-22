"""Administration registers (see apps.access.registers): configuration changes (raised through the change endpoint),
feature flags, picklists, custom fields (approved before use), form layouts, maintenance windows, credentials (references
only — never secrets), configuration snapshots and job runs."""

from __future__ import annotations

from apps.access.registers import F, Kind, Registry

from . import core
from .models import (AdminEvent, ConfigChange, ConfigSnapshot, Credential, CustomField, FeatureFlag, FormLayout, JobRun, MaintenanceWindow, Picklist,
                     SCOPES, RISK)

_n = core._n
NOBODY = "system.nobody.approve"  # set only by the approval engine


def ch(model, name):
    return model._meta.get_field(name).choices


def _unique_key(model, **extra_fields):
    """`defaults` hook: a lowercase key that isn't taken yet (checked before the record is created)."""
    import re

    from apps.core.api.exceptions import DomainError

    def check(ctx, request, data):
        key = str(data.get("key") or "").strip()
        if not re.fullmatch(r"[a-z][a-z0-9_-]{1,59}", key):
            raise DomainError("Key: lowercase letters, digits, hyphens or underscores, starting with a letter.", code="validation_error",
                              details={"key": ["Invalid key."]})
        flt = {"organization": ctx.organization, "key": key, **{f: data.get(f) for f in extra_fields}}
        if model.objects.filter(**flt).exists():
            raise DomainError("That key is already used.", code="validation_error", details={"key": ["Already used."]})
        return {"key": key}

    return check


def _ev(obj, kind, from_, to, actor, reason):
    core.ev(obj, kind, reason, actor, from_, to)


def _picklists(ctx):
    return Picklist.objects.filter(organization=ctx.organization, status="active")


def _entities(ctx):
    return [(k, v[0]) for k, v in core.ENTITIES.items()]


def _modules(ctx):
    from apps.access import registry

    return [(m.key, m.label) for m in registry.MODULES if m.status == "live"]


# ---------------------------------------------------------------------------------------------------------------------
def _change_detail(ctx, c: ConfigChange):
    return {"oldValue": c.old_value, "newValue": c.new_value, "impact": c.impact, "changes": c.payload.get("changes", []) if c.target == "import" else [],
            "approval": str(c.approval_id) if c.approval_id else None, "effectiveAt": c.effective_at, "appliedAt": c.applied_at,
            "appliedBy": _n(c.applied_by), "verifiedAt": c.verified_at, "verifiedBy": _n(c.verified_by), "error": c.error,
            "rollbackOf": {"id": str(c.rollback_of_id), "number": c.rollback_of.number} if c.rollback_of_id else None,
            "actions": [a for a, ok in (("apply", c.status in ("approved", "scheduled") and ctx.has("system.settings.configure")),
                                        ("verify", c.status == "applied" and ctx.has("system.settings.configure")),
                                        ("rollback", c.status in ("applied", "completed") and c.target != "import"),
                                        ("cancel", c.status in ("draft", "review", "approved", "scheduled") and
                                         (c.requested_by_id == ctx.user.pk or ctx.has("system.settings.approve")))) if ok]}


CHANGES = Kind(
    "changes", "Configuration changes", ConfigChange, "system.settings.view", "system.nobody.manage", series="sys_change", create_perm="system.nobody.create",
    desc="Every change to settings, feature flags, modules and numbering: old and new value, reason, risk, approval, apply, verify and rollback.",
    fields=[F("title", "Title", edit=False), F("reason", "Reason", "textarea", half=False, edit=False)],
    columns=[("target", "Type", lambda x: x.get_target_display()), ("scope", "Scope", lambda x: x.scope_label or x.get_scope_display()),
             ("risk", "Risk", lambda x: x.get_risk_display()), ("requestedBy", "Requested by", lambda x: _n(x.requested_by)),
             ("effective", "Effective", lambda x: x.effective_at.isoformat() if x.effective_at else None)],
    statuses={}, detail=_change_detail, filters=("status", "target", "risk"), search=("number", "title", "key", "reason"),
    related=("requested_by", "applied_by", "verified_by", "rollback_of"), event=_ev)


def _flag_detail(ctx, f: FeatureFlag):
    import datetime

    return {"enabled": f.enabled, "rollout": f.rollout, "targets": f.targets, "expired": bool(f.expires_on and f.expires_on < datetime.date.today()),
            "note": "Turn the flag on or off from Feature flags: switching off is immediate, switching on follows the flag's risk."}


def _flag_saved(ctx, request, f: FeatureFlag, data, changed=None):
    if f.scope != "organization" and not f.targets:
        from apps.core.api.exceptions import DomainError

        raise DomainError("Choose who the flag applies to, or make it organization-wide.", code="validation_error", details={"targets": ["Required."]})


FLAGS = Kind(
    "flags", "Feature flags", FeatureFlag, "system.flag.view", "system.flag.manage", series="sys_flag", title_field="name",
    desc="Controlled features with scope, percentage rollout (stable per person), owner, risk and expiry. Switching off is a kill switch.",
    fields=[F("key", "Key", required=True, edit=False, hint="Lowercase, e.g. new-dashboard"), F("name", "Name", required=True),
            F("description", "Description", "textarea", half=False), F("kind", "Kind", "select", options=ch(FeatureFlag, "kind")),
            F("module", "Module", "select", options=_modules), F("risk", "Risk when turned on", "select", options=RISK),
            F("scope", "Applies to", "select", options=[s for s in SCOPES]),
            F("targets", "Targets (IDs of regions, locations, departments or people)", "list", half=False),
            F("owner_id", "Owner", "user"), F("expires_on", "Remove after", "date")],
    columns=[("key", "Key", lambda x: x.key), ("on", "On", lambda x: x.enabled), ("rollout", "Rollout %", lambda x: x.rollout),
             ("scope", "Scope", lambda x: x.get_scope_display()), ("risk", "Risk", lambda x: x.get_risk_display()),
             ("owner", "Owner", lambda x: _n(x.owner)), ("expires", "Expires", lambda x: x.expires_on.isoformat() if x.expires_on else None)],
    statuses={"active": ["retired"]}, reason_on=("retired",), defaults=_unique_key(FeatureFlag), on_create=_flag_saved, on_edit=_flag_saved, detail=_flag_detail,
    filters=("status", "kind", "module", "enabled"), search=("number", "key", "name"), related=("owner",), ordering=("key",), event=_ev)


def _pl_detail(ctx, p: Picklist):
    return {"values": [{"id": str(v.pk), "value": v.value, "label": v.label, "order": v.order, "active": v.active, "inUse": core.picklist_value_in_use(v)}
                       for v in p.values.all()]}


PICKLISTS = Kind(
    "picklists", "Picklists", Picklist, "system.customization.view", "system.customization.manage", series="sys_picklist", title_field="name",
    desc="Governed lists of values for custom fields. Values that records use are deactivated, never deleted.",
    fields=[F("key", "Key", required=True, edit=False), F("name", "Name", required=True), F("description", "Description", half=False)],
    columns=[("key", "Key", lambda x: x.key), ("values", "Values", lambda x: x.values.filter(active=True).count())],
    statuses={"active": ["inactive"], "inactive": ["active"]}, defaults=_unique_key(Picklist), detail=_pl_detail, search=("number", "key", "name"), ordering=("name",), event=_ev)


def _cf_guard(ctx, request, f: CustomField, to, data):
    if to == "review" and f.type == "select" and not f.picklist_id:
        from apps.core.api.exceptions import DomainError

        raise DomainError("Choose the picklist for this field first.", code="validation_error", details={"picklist_id": ["Required."]})


def _cf_after(ctx, request, f: CustomField, from_, to, data):
    if to == "review":
        from apps.workflows import engine

        f.approval = engine.submit(request, "sysadmin.customization", title=f"Custom field {f.number}: {f.label} on {core.ENTITIES[f.entity][0]}"[:160],
                                   description=f"Type {f.get_type_display()}{', required' if f.required else ''}{', sensitive' if f.sensitive else ''}. "
                                               f"{f.help_text}"[:1000], resource_type="sysadmin.custom_field", resource_id=str(f.pk),
                                   metadata={"sod_exclude": [str(request.user.pk)]})
        f.save(update_fields=["approval", "updated_at"])


def _cf_saved(ctx, request, f: CustomField, data, changed=None):
    from apps.core.api.exceptions import DomainError

    if f.entity not in core.ENTITIES:
        raise DomainError("Choose a record type.", code="validation_error", details={"entity": ["Required."]})
    if f.status not in ("draft",) and changed and {"type", "entity", "key", "picklist_id"} & set(changed):
        raise DomainError("Type, record type and key can't change once a field has been approved. Deprecate it and add a new one.",
                          code="invalid_transition", status_code=409)


CUSTOM_FIELDS = Kind(
    "custom-fields", "Custom fields", CustomField, "system.customization.view", "system.customization.manage", series="sys_field", title_field="label",
    desc="Extra fields on business records. Approved before use (never by the person who asked); deprecated rather than deleted so history stays.",
    fields=[F("entity", "Record type", "select", required=True, options=_entities), F("key", "Key", required=True, hint="Lowercase, e.g. gst_category"),
            F("label", "Label", required=True), F("type", "Type", "select", options=ch(CustomField, "type")),
            F("picklist_id", "Picklist", "fk", options=_picklists), F("required", "Required", "checkbox"),
            F("sensitive", "Sensitive (only people who can edit the record see it)", "checkbox"), F("help_text", "Help text", half=False),
            F("owner_id", "Owner", "user")],
    columns=[("entity", "Record type", lambda x: core.ENTITIES.get(x.entity, (x.entity,))[0]), ("key", "Key", lambda x: x.key),
             ("type", "Type", lambda x: x.get_type_display()), ("required", "Required", lambda x: x.required), ("sensitive", "Sensitive", lambda x: x.sensitive)],
    statuses={"draft": ["review"], "review": ["draft", "active"], "active": ["deprecated"], "deprecated": ["active"]},
    status_perm={"active": NOBODY, "review": "system.customization.manage", "deprecated": "system.customization.manage"}, reason_on=("deprecated",),
    guard=_cf_guard, after=_cf_after, defaults=_unique_key(CustomField, entity=True), on_create=_cf_saved, on_edit=_cf_saved, filters=("status", "entity", "type"), search=("number", "key", "label"),
    related=("picklist", "owner"), ordering=("entity", "label"), event=_ev)


def _lay_saved(ctx, request, lay: FormLayout, data, changed=None):
    core.layout_validate(lay)


def _lay_after(ctx, request, lay: FormLayout, from_, to, data):
    if to == "active" and lay.is_default:
        FormLayout.objects.filter(organization=lay.organization, entity=lay.entity, is_default=True, status="active").exclude(pk=lay.pk).update(is_default=False)


LAYOUTS = Kind(
    "layouts", "Form layouts", FormLayout, "system.customization.view", "system.customization.manage", series="sys_layout", title_field="name",
    desc="Sections and field order for record forms. Only known fields — a layout never adds or hides permissions.",
    fields=[F("entity", "Record type", "select", required=True, options=_entities), F("name", "Name", required=True),
            F("sections", "Sections", "json", half=False, hint='[{"title": "Compliance", "fields": ["gst_category"]}]'), F("is_default", "Default", "checkbox")],
    columns=[("entity", "Record type", lambda x: core.ENTITIES.get(x.entity, (x.entity,))[0]), ("sections", "Sections", lambda x: len(x.sections or [])),
             ("default", "Default", lambda x: x.is_default)],
    statuses={"draft": ["active"], "active": ["retired"], "retired": ["draft"]}, on_create=_lay_saved, on_edit=_lay_saved, after=_lay_after,
    filters=("status", "entity"), search=("number", "name"), event=_ev)


def _maint_saved(ctx, request, w: MaintenanceWindow, data, changed=None):
    from apps.core.api.exceptions import DomainError

    if w.ends_at <= w.starts_at:
        raise DomainError("The end must be after the start.", code="validation_error", details={"ends_at": ["After the start."]})
    core.maintenance_changed(w.organization_id)


MAINTENANCE = Kind(
    "maintenance", "Maintenance windows", MaintenanceWindow, "system.maintenance.view", "system.maintenance.manage", series="sys_maint",
    desc="Planned and emergency maintenance: reason, time, affected services and the message people see. Read-only windows pause changes for "
         "everyone except maintenance administrators.",
    fields=[F("title", "Title", required=True), F("kind", "Kind", "select", options=ch(MaintenanceWindow, "kind")),
            F("starts_at", "Starts", "datetime", required=True), F("ends_at", "Ends", "datetime", required=True),
            F("services", "Affected services", "list", half=False), F("message", "Message people see", "textarea", required=True, half=False),
            F("reason", "Reason (internal)", "textarea", required=True, half=False), F("read_only", "Pause changes (read-only)", "checkbox")],
    columns=[("kind", "Kind", lambda x: x.get_kind_display()), ("starts", "Starts", lambda x: x.starts_at.isoformat()),
             ("ends", "Ends", lambda x: x.ends_at.isoformat()), ("readOnly", "Read-only", lambda x: x.read_only),
             ("admin", "Administrator", lambda x: _n(x.administrator))],
    statuses={"scheduled": ["active", "cancelled"], "active": ["completed"]}, reason_on=("cancelled",), guard=core.maint_guard, after=core.maint_after,
    on_create=_maint_saved, on_edit=_maint_saved, filters=("status", "kind"), search=("number", "title"), related=("administrator",),
    ordering=("-starts_at",), event=_ev)


def _cred_saved(ctx, request, c: Credential, data, changed=None):
    core.cred_validate(c)


def _cred_after(ctx, request, c: Credential, from_, to, data):
    from apps.audit.services import record

    record(request, f"system.credential.{to}", category="security", module="system", resource=c, sensitive=True, metadata={"kind": c.kind})


CREDENTIALS = Kind(
    "credentials", "Certificates & credentials", Credential, "system.credential.view", "system.credential.manage", series="sys_cred", title_field="name",
    desc="Where each secret lives (a reference such as env:NAME or vault:path — never the secret), its owner, expiry and rotation.",
    fields=[F("name", "Name", required=True), F("kind", "Kind", "select", options=ch(Credential, "kind")), F("used_by", "Used by"),
            F("secret_ref", "Secret reference", required=True, hint="env:CLICK_SMS_API_KEY or vault:payments/key — never the secret itself"),
            F("fingerprint", "Fingerprint", hint="Last 6 characters or a SHA-256 hash"),
            F("environment", "Environment", "select", options=ch(Credential, "environment")), F("owner_id", "Owner", "user"),
            F("issued_on", "Issued", "date"), F("expires_on", "Expires", "date"), F("rotation_days", "Rotate every (days)", "int"),
            F("last_rotated_on", "Last rotated", "date")],
    columns=[("kind", "Kind", lambda x: x.get_kind_display()), ("usedBy", "Used by", lambda x: x.used_by), ("env", "Environment", lambda x: x.environment),
             ("expires", "Expires", lambda x: x.expires_on.isoformat() if x.expires_on else None), ("health", "Health", lambda x: core.cred_state(x)["health"]),
             ("owner", "Owner", lambda x: _n(x.owner))],
    statuses={"active": ["revoked"]}, reason_on=("revoked",), after=_cred_after, on_create=_cred_saved, on_edit=_cred_saved,
    detail=lambda ctx, c: core.cred_state(c), filters=("status", "kind", "environment"), search=("number", "name", "used_by"), related=("owner",),
    ordering=("expires_on",), event=_ev)

SNAPSHOTS = Kind(
    "snapshots", "Configuration snapshots", ConfigSnapshot, "system.configuration.export", "system.nobody.manage", series="sys_snapshot",
    title_field="name", create_perm="system.nobody.create",
    desc="Exports, baselines for drift detection and imported configurations, with a checksum. They never contain secrets.",
    fields=[F("name", "Name", edit=False)],
    columns=[("kind", "Kind", lambda x: x.get_kind_display()), ("env", "Environment", lambda x: x.environment), ("checksum", "Checksum", lambda x: x.checksum[:12]),
             ("by", "By", lambda x: _n(x.created_by))],
    statuses={}, filters=("kind",), search=("number", "name"), related=("created_by",), event=_ev)

JOB_RUNS = Kind(
    "job-runs", "Job runs", JobRun, "system.job.view", "system.nobody.manage", create_perm="system.nobody.create", title_field="job", number_field="job",
    desc="History of scheduled and manual job runs.",
    fields=[F("job", "Job", edit=False)],
    columns=[("started", "Started", lambda x: x.started_at.isoformat()), ("finished", "Finished", lambda x: x.finished_at.isoformat() if x.finished_at else None),
             ("summary", "Summary", lambda x: x.summary[-160:]), ("by", "Triggered by", lambda x: _n(x.triggered_by) or "Schedule")],
    statuses={}, filters=("status", "job"), search=("job", "summary"), related=("triggered_by",), ordering=("-started_at",))

REGISTRY = Registry("system", [CHANGES, FLAGS, PICKLISTS, CUSTOM_FIELDS, LAYOUTS, MAINTENANCE, CREDENTIALS, SNAPSHOTS, JOB_RUNS], event_model=AdminEvent)

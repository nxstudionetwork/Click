"""
Administration & System Settings rules and services.

* Settings: the effective value is resolved from the most specific scope that sets it (user → department → location →
  region → organization → catalog default) and is always explainable (`explain`). Organization values whose source of
  truth is another record (organization name, time zone, base currency) are written there.
* Change management: every change is a ConfigChange (old → new, reason, risk, impact). Low-risk changes apply directly
  when policy allows; anything else goes draft → review (approval `sysadmin.change`, never by the requester) → approved
  → scheduled / applied → verified & completed. In production only low-risk changes may skip approval, and module
  enablement and configuration imports always need it. Rollback is a new change in the opposite direction and is refused
  when a later change has modified the same thing.
* Turning a feature flag *off* (a kill switch) is always immediate; turning one on follows its risk.
* Disabling a module empties its permissions for everyone (navigation, API, search and Business AI alike) — see
  `disabled_modules`, used by `access.authz`. Core administration modules can't be disabled.
* Secrets never pass through here: credentials record where a secret lives (env:/vault:/secret:/kms: reference), its
  owner, expiry and rotation. Exports never include them.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
from datetime import timedelta

from django.conf import settings as dj
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from . import catalog
from .models import (AdminEvent, ConfigChange, ConfigSnapshot, Credential, CustomField, CustomFieldValue, FeatureFlag, FormLayout, JobRun,
                     MaintenanceWindow, ModuleSetting, Picklist, PicklistValue, SettingValue)

SERIES = {"sys_change": "CHG-", "sys_flag": "FLG-", "sys_field": "CF-", "sys_picklist": "PKL-", "sys_layout": "LAY-", "sys_maint": "MW-",
          "sys_cred": "CRD-", "sys_snapshot": "CFG-"}
RISK_RANK = {"low": 0, "medium": 1, "high": 2}
SECRET_REF = re.compile(r"^(env|vault|secret|kms):[A-Za-z0-9_./-]{2,120}$")
JOB_DENY = {"os_bootstrap"}

# Record types custom fields can be added to: (label, model, view permission, edit permission)
ENTITIES = {
    "procurement.supplier": ("Suppliers", "procurement.Supplier", "procurement.supplier.view", "procurement.supplier.edit"),
    "people.employee": ("Employees", "people.Employee", "people.employee.view", "people.employee.edit"),
    "projects.project": ("Projects", "projects.Project", "projects.project.view", "projects.project.edit"),
    "legal.contract": ("Contracts", "legal.Contract", "legal.contract.view", "legal.contract.edit"),
    "inventory.item": ("Inventory items", "inventory.InventoryItem", "inventory.item.view", "inventory.item.edit"),
}


def _uuidish(v) -> bool:
    from apps.access.registers import _uuidish as u

    return u(v)


def _n(u):
    return (u.full_name or u.email) if u else None


def num(org, key):
    return ledger.next_number(org, key)


def ev(obj, kind, reason="", actor=None, from_="", to=""):
    AdminEvent.objects.create(organization_id=obj.organization_id, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind[:20],
                              from_status=from_ or "", to_status=to or "", reason=(reason or "")[:1000], actor=actor if getattr(actor, "pk", None) else None)


def _bad(msg, field=None, code="validation_error", status=400):
    raise DomainError(msg, code=code, status_code=status, details={field: [msg]} if field else None)


def environment() -> str:
    return getattr(dj, "CLICK_ENVIRONMENT", "") or ("development" if dj.DEBUG else "production")


def is_production() -> bool:
    return environment() == "production"


# ---------------------------------------------------------------------------------------------------------------------
# Scopes and effective values
def scope_label(org, scope, scope_id) -> str:
    if scope == "organization":
        return org.name
    from apps.organization.models import Department, OrgUnit

    if scope in ("region", "location"):
        u = OrgUnit.objects.filter(organization=org, pk=scope_id).first()
        if u is None or (scope == "region" and u.unit_type != "region") or (scope == "location" and u.unit_type not in OrgUnit.SITE_TYPES):
            _bad(f"Choose a {scope} of this organization.", "scopeId")
        return u.name
    if scope == "department":
        d = Department.objects.filter(organization=org, pk=scope_id).first()
        if d is None:
            _bad("Choose a department of this organization.", "scopeId")
        return d.name
    if scope == "user":
        from apps.access.models import OSAccount

        a = OSAccount.objects.filter(organization=org, user_id=scope_id).select_related("user").first()
        if a is None:
            _bad("Choose a person in this organization.", "scopeId")
        return _n(a.user)
    _bad("Unknown scope.", "scope")


def user_chain(org, user) -> list[tuple[str, str]]:
    """[(scope, id)] for a person, most specific first."""
    out = [("user", str(user.pk))]
    from apps.organization.models import OrgUnit
    from apps.people.models import Employee

    emp = Employee.objects.filter(organization=org, user=user).select_related("org_unit", "department").first()
    if emp is not None:
        if emp.department_id:
            out.append(("department", str(emp.department_id)))
        if emp.org_unit_id:
            ids = list(reversed(emp.org_unit.ancestor_ids))
            units = {str(u.pk): u for u in OrgUnit.objects.filter(pk__in=ids)}
            loc = next((i for i in ids if units.get(i) and units[i].unit_type in OrgUnit.SITE_TYPES), None)
            reg = next((i for i in ids if units.get(i) and units[i].unit_type == "region"), None)
            if loc:
                out.append(("location", loc))
            if reg:
                out.append(("region", reg))
    out.append(("organization", ""))
    return out


def explain(org, key, user=None, scope="organization", scope_id="") -> dict:
    """Effective value and where it comes from."""
    s = catalog.BY_KEY.get(key)
    if s is None:
        _bad("Unknown setting.", "key", status=404, code="not_found")
    if not s.editable:
        return {"key": key, "value": s.server(), "source": "server", "sourceLabel": "Server configuration", "chain": []}
    if user is not None:
        chain = user_chain(org, user)
    else:
        idx = catalog.SCOPE_ORDER.index(scope)
        chain = [(scope, scope_id)] + [(x, "") for x in catalog.SCOPE_ORDER[idx + 1:] if x == "organization"]
    chain = [(sc, sid) for sc, sid in chain if sc in s.scopes]
    rows = {(v.scope, v.scope_id): v for v in SettingValue.objects.filter(organization=org, key=key, scope__in=[c[0] for c in chain])}
    steps, value, source, label = [], None, None, None
    for sc, sid in chain:
        v = rows.get((sc, sid))
        steps.append({"scope": sc, "scopeId": sid, "label": v.scope_label if v else (org.name if sc == "organization" else sc.title()),
                      "set": v is not None, "value": v.value if v else None})
        if v is not None and source is None:
            value, source, label = v.value, sc, v.scope_label
    if source is None:
        current = s.current(org) if s.current else None
        value, source, label = (current, "organization", org.name) if current not in (None, "") else (s.default, "default", "Click default")
    return {"key": key, "value": value, "source": source, "sourceLabel": label, "chain": steps}


def effective(org, key, user=None):
    return explain(org, key, user=user)["value"]


def setting_json(org, s: catalog.Setting) -> dict:
    e = explain(org, s.key)
    overrides = SettingValue.objects.filter(organization=org, key=s.key).exclude(scope="organization").count()
    return {"key": s.key, "label": s.label, "group": s.group, "type": s.type, "options": [{"value": a, "label": b} for a, b in s.options],
            "min": s.min, "max": s.max, "scopes": list(s.scopes), "risk": s.risk, "help": s.help, "affects": list(s.affects), "editable": s.editable,
            "default": s.default, "value": e["value"], "source": e["source"], "sourceLabel": e["sourceLabel"], "overrides": overrides,
            "pending": ConfigChange.objects.filter(organization=org, target="setting", key=s.key, status__in=["review", "approved", "scheduled"]).count()}


# ---------------------------------------------------------------------------------------------------------------------
# Change management
def direct_allowed(org, risk: str, target: str) -> bool:
    if target in ("module", "import"):
        return False
    pol = effective(org, "platform.direct_change_max_risk")
    if pol == "none":
        return False
    return RISK_RANK[risk] <= RISK_RANK["low"] or (not is_production() and pol == "medium" and RISK_RANK[risk] <= 1)


def _current(org, target, key, scope="organization", scope_id=""):
    if target == "setting":
        v = SettingValue.objects.filter(organization=org, key=key, scope=scope, scope_id=scope_id).first()
        if v is not None:
            return v.value
        s = catalog.BY_KEY[key]
        return s.current(org) if (s.current and scope == "organization") else None
    if target == "flag":
        f = FeatureFlag.objects.filter(organization=org, key=key).first()
        return {"enabled": f.enabled, "rollout": f.rollout} if f else None
    if target == "module":
        m = ModuleSetting.objects.filter(organization=org, module=key).first()
        return m.enabled if m else True
    if target == "numbering":
        from apps.finance.models import NumberSeries

        ns = NumberSeries.objects.filter(organization=org, key=key).first()
        return {"prefix": ns.prefix, "padding": ns.padding} if ns else {"prefix": ledger.SERIES.get(key, ""), "padding": 6}
    return None


def _validate(org, target, key, value, scope="organization"):
    """Clean value, risk, impact."""
    from apps.access import registry

    if target == "setting":
        s = catalog.BY_KEY.get(key)
        if s is None:
            _bad("Unknown setting.", "key")
        if scope not in s.scopes:
            _bad(f"{s.label} can't be set at the {scope} level.", "scope")
        clean, err = catalog.validate(s, value)
        if err:
            _bad(err, "value")
        if s.guard and scope == "organization" and (msg := s.guard(org, clean)):
            _bad(msg, "value")
        return clean, s.risk, [f"Affects: {', '.join(s.affects)}"] if s.affects else []
    if target == "flag":
        f = FeatureFlag.objects.filter(organization=org, key=key, status="active").first()
        if f is None:
            _bad("Unknown or retired feature flag.", "key")
        if not isinstance(value, dict) or "enabled" not in value:
            _bad("Say whether the flag is on or off.", "value")
        rollout = int(value.get("rollout", f.rollout))
        if not 0 <= rollout <= 100:
            _bad("Rollout is a percentage from 0 to 100.", "value")
        clean = {"enabled": bool(value["enabled"]), "rollout": rollout}
        risk = "low" if not clean["enabled"] else f.risk  # switching off is always safe
        return clean, risk, [f"Module: {f.module}"] if f.module else []
    if target == "module":
        m = registry.MODULE_BY_KEY.get(key)
        if m is None or m.status != "live":
            _bad("Unknown module.", "key")
        if key in catalog.CORE_MODULES:
            _bad("Core administration modules can't be disabled.", "key")
        if not isinstance(value, bool):
            _bad("Say whether the module is enabled.", "value")
        needs = [k for k, deps in catalog.DEPENDS.items() if key in deps and module_enabled(org, k)] if not value else []
        missing = [d for d in catalog.DEPENDS.get(key, ()) if not module_enabled(org, d)] if value else []
        if missing:
            _bad(f"Enable {', '.join(registry.MODULE_BY_KEY[d].label for d in missing)} first.", "value")
        impact = [f"{registry.MODULE_BY_KEY[k].label} depends on it" for k in needs]
        impact.append("Everyone loses access to it (navigation, API, search and Business AI) until it's enabled again; records are kept."
                      if not value else "People regain access according to their roles.")
        return value, "high", impact
    if target == "numbering":
        if key not in ledger.SERIES:
            _bad("Unknown number series.", "key")
        if not isinstance(value, dict):
            _bad("Give a prefix and padding.", "value")
        prefix, padding = str(value.get("prefix", "")).strip().upper(), value.get("padding", 6)
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{0,10}", prefix):
            _bad("Prefix: up to 11 capital letters, digits or hyphens.", "value")
        try:
            padding = int(padding)
        except (TypeError, ValueError):
            _bad("Padding is a number.", "value")
        if not 3 <= padding <= 10:
            _bad("Padding must be between 3 and 10 digits.", "value")
        return {"prefix": prefix, "padding": padding}, "medium", ["New numbers use the new format; existing numbers never change and the sequence "
                                                                 "never goes backwards."]
    _bad("Unknown change type.", "target")


def request_change(ctx, request, data: dict) -> ConfigChange:
    org = ctx.organization
    target = data.get("target") or "setting"
    key = str(data.get("key") or "")
    scope = data.get("scope") or "organization"
    scope_id = str(data.get("scope_id") or data.get("scopeId") or "") if scope != "organization" else ""
    reason = str(data.get("reason") or "").strip()
    if not reason:
        _bad("Give a reason for the change.", "reason")
    perm = {"setting": "system.settings.configure", "flag": "system.flag.manage", "module": "system.module.manage",
            "numbering": "system.settings.configure"}.get(target)
    if perm is None:
        _bad("Unknown change type.", "target")
    ctx.require(perm)
    label = scope_label(org, scope, scope_id) if target == "setting" else org.name
    clean, risk, impact = _validate(org, target, key, data.get("value"), scope)
    old = _current(org, target, key, scope, scope_id)
    if old == clean:
        _bad("That's already the current value.", "value")
    eff = data.get("effective_at") or data.get("effectiveAt")
    from django.utils.dateparse import parse_datetime

    eff_at = parse_datetime(eff) if isinstance(eff, str) and eff else None
    if eff and eff_at is None:
        _bad("Enter a valid date and time.", "effectiveAt")
    if eff_at and timezone.is_naive(eff_at):
        eff_at = timezone.make_aware(eff_at)
    title = {"setting": lambda: catalog.BY_KEY[key].label, "flag": lambda: f"Feature flag {key}", "module": lambda: f"Module {key}",
             "numbering": lambda: f"Numbering {key}"}[target]()
    with transaction.atomic():
        c = ConfigChange.objects.create(organization=org, number=num(org, "sys_change"), target=target, key=key, title=title[:200], scope=scope,
                                        scope_id=scope_id, scope_label=label[:160], old_value=old, new_value=clean, reason=reason[:2000], risk=risk,
                                        impact=impact, requested_by=request.user, effective_at=eff_at,
                                        rollback_of=data.get("_rollback_of"))
        ev(c, "created", reason, request.user, "", "draft")
        record(request, "system.config.change_requested", category="config", module="system", resource=c, old={"value": old}, new={"value": clean}, sensitive=risk == "high",
               metadata={"target": target, "key": key, "risk": risk, "scope": scope})
        submit(ctx, request, c)
    return c


def submit(ctx, request, c: ConfigChange):
    if c.status != "draft":
        _bad("Only draft changes can be submitted.", code="invalid_transition", status=409)
    if direct_allowed(c.organization, c.risk, c.target) and not (c.effective_at and c.effective_at > timezone.now()):
        apply_change(c, request.user)
        return
    if direct_allowed(c.organization, c.risk, c.target):
        _set(c, "scheduled", request.user, "Scheduled (low risk, no approval needed)")
        return
    from apps.workflows import engine

    req = engine.submit(request, "sysadmin.change", title=f"{c.number}: {c.title} ({c.get_risk_display()} risk)"[:160],
                        description=f"{c.reason}\n\nFrom: {json.dumps(c.old_value, ensure_ascii=False)[:300]}\nTo: "
                                    f"{json.dumps(c.new_value, ensure_ascii=False)[:300]}"[:1000],
                        resource_type="sysadmin.change", resource_id=str(c.pk),
                        metadata={"risk": c.risk, "target": c.target, "key": c.key, "sod_exclude": [str(request.user.pk)]})
    c.approval = req
    _set(c, "review", request.user, "Submitted for approval")


def _set(c, to, actor, reason=""):
    old = c.status
    c.status = to
    c.save()
    ev(c, "status", reason, actor, old, to)


def module_enabled(org, key) -> bool:
    return key not in disabled_modules(org.pk)


def disabled_modules(org_id) -> frozenset:
    if not org_id:
        return frozenset()
    ck = f"sysadmin:disabled:{org_id}"
    got = cache.get(ck)
    if got is None:
        got = frozenset(ModuleSetting.objects.filter(organization_id=org_id, enabled=False).values_list("module", flat=True))
        cache.set(ck, got, 60)
    return got


def _apply_one(org, target, key, scope, scope_id, scope_label_, value, actor, change=None):
    if target == "setting":
        s = catalog.BY_KEY[key]
        if change is not None and change.payload.get("remove"):
            SettingValue.objects.filter(organization=org, key=key, scope=scope, scope_id=scope_id).delete()
            return
        clean, err = catalog.validate(s, value)
        if err:
            raise DomainError(err, code="validation_error")
        if s.guard and scope == "organization" and (msg := s.guard(org, clean)):
            raise DomainError(msg, code="validation_error")
        sv, created = SettingValue.objects.get_or_create(organization=org, key=key, scope=scope, scope_id=scope_id,
                                                         defaults={"value": clean, "scope_label": scope_label_, "changed_by": actor, "change": change})
        if not created:
            sv.value, sv.version, sv.changed_by, sv.change, sv.scope_label = clean, sv.version + 1, actor, change, scope_label_
            sv.save()
        if s.apply and scope == "organization":
            s.apply(org, clean)
    elif target == "flag":
        f = FeatureFlag.objects.get(organization=org, key=key)
        f.enabled, f.rollout = bool(value["enabled"]), int(value.get("rollout", f.rollout))
        f.save(update_fields=["enabled", "rollout", "updated_at"])
    elif target == "module":
        ModuleSetting.objects.update_or_create(organization=org, module=key, defaults={"enabled": bool(value), "changed_by": actor,
                                                                                      "reason": (change.reason if change else "")[:300]})
        cache.delete(f"sysadmin:disabled:{org.pk}")
    elif target == "numbering":
        from apps.finance.models import NumberSeries

        ns, _ = NumberSeries.objects.get_or_create(organization=org, key=key, defaults={"prefix": value["prefix"]})
        ns.prefix, ns.padding = value["prefix"], value["padding"]  # next_value never moves: numbers are never reused
        ns.save(update_fields=["prefix", "padding", "updated_at"])


def apply_change(c: ConfigChange, actor):
    try:
        with transaction.atomic():
            if c.target == "import":
                for item in c.payload.get("changes", []):
                    _apply_one(c.organization, item["target"], item["key"], item.get("scope", "organization"), item.get("scopeId", ""),
                               item.get("scopeLabel", ""), item["value"], actor, c)
            else:
                _apply_one(c.organization, c.target, c.key, c.scope, c.scope_id, c.scope_label, c.new_value, actor, c)
            c.applied_at, c.applied_by = timezone.now(), actor
            _set(c, "applied", actor, "Applied")
            if c.rollback_of_id:
                orig = c.rollback_of
                _set(orig, "rolled_back", actor, f"Rolled back by {c.number}")
    except DomainError as e:
        c.error = str(e.detail if hasattr(e, "detail") else e)[:300]
        _set(c, "failed", actor, c.error)
        return
    record(None, "system.config.applied", category="config", actor=actor, organization=c.organization, module="system", resource=c,
           old={"value": c.old_value}, new={"value": c.new_value} if c.target != "import" else {"changes": len(c.payload.get("changes", []))},
           metadata={"target": c.target, "key": c.key, "scope": c.scope, "risk": c.risk})
    if c.requested_by_id and c.requested_by_id != getattr(actor, "pk", None):
        notify(c.requested_by, "system", f"Configuration change applied: {c.title}"[:160], link=f"/administration/changes?open={c.pk}", module="system")


def change_action(ctx, request, c: ConfigChange, action: str, data: dict):
    if action == "cancel":
        if c.status not in ("draft", "review", "approved", "scheduled"):
            _bad("Only changes that haven't been applied can be cancelled.", code="invalid_transition", status=409)
        if c.requested_by_id != request.user.pk:
            ctx.require("system.settings.approve")
        if c.approval_id and c.status == "review":
            from apps.workflows import engine

            try:
                engine.cancel(request, c.approval, reason="Configuration change cancelled")
            except DomainError:  # the approval may already be decided; the change is cancelled either way
                pass
        _set(c, "cancelled", request.user, str(data.get("reason") or "Cancelled"))
    elif action == "apply":  # an approved change whose time has come, applied by an administrator now
        if c.status not in ("approved", "scheduled"):
            _bad("Only approved or scheduled changes can be applied.", code="invalid_transition", status=409)
        ctx.require("system.settings.configure")
        apply_change(c, request.user)
    elif action == "verify":
        if c.status != "applied":
            _bad("Only applied changes can be verified.", code="invalid_transition", status=409)
        ctx.require("system.settings.configure")
        c.verified_at, c.verified_by = timezone.now(), request.user
        _set(c, "completed", request.user, str(data.get("note") or "Verified"))
    elif action == "rollback":
        if c.status not in ("applied", "completed") or c.target == "import":
            _bad("Only applied setting, flag, module or numbering changes can be rolled back.", code="invalid_transition", status=409)
        if _current(c.organization, c.target, c.key, c.scope, c.scope_id) != c.new_value:
            _bad("A later change has modified this since. Roll back that change first.", code="conflict", status=409)
        if c.old_value is None:
            if c.target != "setting":
                _bad("There's no earlier value to return to.", code="invalid_transition", status=409)
            ctx.require("system.settings.configure")
            reason = f"Rollback of {c.number}: {data.get('reason') or ''}".strip()
            with transaction.atomic():  # the setting wasn't set before: the rollback removes the value so it inherits again
                r = ConfigChange.objects.create(organization=c.organization, number=num(c.organization, "sys_change"), target="setting", key=c.key,
                                                title=f"{c.title} (back to inherited)"[:200], scope=c.scope, scope_id=c.scope_id, scope_label=c.scope_label,
                                                old_value=c.new_value, new_value=None, payload={"remove": True}, reason=reason[:2000], risk=c.risk,
                                                impact=c.impact, requested_by=request.user, rollback_of=c)
                ev(r, "created", reason, request.user, "", "draft")
                submit(ctx, request, r)
            return r
        return request_change(ctx, request, {"target": c.target, "key": c.key, "scope": c.scope, "scopeId": c.scope_id, "value": c.old_value,
                                             "reason": f"Rollback of {c.number}: {data.get('reason') or ''}".strip(), "_rollback_of": c})
    else:
        _bad("Unknown action.", code="not_found", status=404)
    return c


@on_decision("sysadmin.change")
def _change_decided(req, outcome):
    if outcome == "resubmitted":
        return
    c = ConfigChange.objects.filter(pk=req.resource_id, approval_id=req.pk, status="review").first()
    if c is None:
        return
    from apps.assurance.core import decider

    who = decider(req)
    if outcome != "approved":
        _set(c, "rejected", who, f"Approval {outcome}")
        return
    if c.effective_at and c.effective_at > timezone.now():
        _set(c, "scheduled", who, "Approved; scheduled")
    else:
        _set(c, "approved", who, "Approved")
        apply_change(c, who)


def run_scheduled(org=None) -> int:
    qs = ConfigChange.objects.filter(status="scheduled", effective_at__lte=timezone.now())
    if org is not None:
        qs = qs.filter(organization=org)
    n = 0
    for c in qs.select_related("organization", "requested_by"):
        apply_change(c, c.requested_by)
        n += 1
    return n


# ---------------------------------------------------------------------------------------------------------------------
# Feature flags
def _bucket(key, user_id) -> int:
    return int(hashlib.sha256(f"{key}:{user_id}".encode()).hexdigest()[:8], 16) % 100


def flag_on(org, key, user=None) -> bool:
    f = FeatureFlag.objects.filter(organization=org, key=key, status="active").first()
    return bool(f and _flag_for(org, f, user, user_chain(org, user) if user else []))


def _flag_for(org, f: FeatureFlag, user, chain) -> bool:
    if not f.enabled:
        return False
    if f.scope != "organization":
        ids = {sid for sc, sid in chain if sc == f.scope}
        if not ids & {str(t) for t in f.targets or []}:
            return False
    if f.rollout >= 100:
        return True
    return user is not None and _bucket(f.key, user.pk) < f.rollout


def flags_for(org, user) -> list[str]:
    chain = user_chain(org, user)
    return [f.key for f in FeatureFlag.objects.filter(organization=org, status="active", enabled=True) if _flag_for(org, f, user, chain)]


# ---------------------------------------------------------------------------------------------------------------------
# Customization
def entity_model(entity):
    from django.apps import apps

    if entity not in ENTITIES:
        _bad("Custom fields aren't available for that record type.", "entity")
    return apps.get_model(ENTITIES[entity][1])


def custom_values(ctx, entity, record_id) -> list[dict]:
    label, _m, view, edit = ENTITIES.get(entity) or _bad("Unknown record type.", "entity")
    ctx.require(view)
    model = entity_model(entity)
    if not model.objects.filter(organization=ctx.organization, pk=record_id).exists():
        _bad("Record not found.", code="not_found", status=404)
    vals = {v.field_id: v.value for v in CustomFieldValue.objects.filter(field__organization=ctx.organization, field__entity=entity, record_id=str(record_id))}
    out = []
    for f in CustomField.objects.filter(organization=ctx.organization, entity=entity, status__in=["active", "deprecated"]).select_related("picklist"):
        hidden = f.sensitive and not ctx.has(edit)
        out.append({"id": str(f.pk), "key": f.key, "label": f.label, "type": f.type, "required": f.required, "help": f.help_text,
                    "deprecated": f.status == "deprecated", "sensitive": f.sensitive, "hidden": hidden,
                    "value": None if hidden else vals.get(f.pk),
                    "options": [{"value": v.value, "label": v.label} for v in f.picklist.values.filter(active=True)] if f.picklist_id else []})
    return out


def save_custom_values(ctx, request, entity, record_id, values: dict):
    label, _m, view, edit = ENTITIES.get(entity) or _bad("Unknown record type.", "entity")
    ctx.require(edit)
    model = entity_model(entity)
    if not model.objects.filter(organization=ctx.organization, pk=record_id).exists():
        _bad("Record not found.", code="not_found", status=404)
    fields = {f.key: f for f in CustomField.objects.filter(organization=ctx.organization, entity=entity, status="active").select_related("picklist")}
    errors = {}
    clean = {}
    for k, raw in (values or {}).items():
        f = fields.get(k)
        if f is None:
            errors[k] = ["Unknown or inactive field."]
            continue
        v, err = _field_value(f, raw)
        if err:
            errors[k] = [err]
        else:
            clean[f] = v
    for k, f in fields.items():
        if f.required and k in (values or {}) and clean.get(f) in (None, ""):
            errors[k] = ["This field is required."]
    if errors:
        raise DomainError("Check the highlighted fields.", code="validation_error", details=errors)
    with transaction.atomic():
        for f, v in clean.items():
            CustomFieldValue.objects.update_or_create(field=f, record_id=str(record_id), defaults={"value": v, "updated_by": request.user})
    record(request, "system.custom_fields.saved", category="data", module="system", resource_type=entity, resource_id=str(record_id), metadata={"entity": entity, "record": str(record_id), "fields": [f.key for f in clean]})


def _field_value(f: CustomField, raw):
    if raw in (None, ""):
        return None, None
    if f.type == "number":
        try:
            return float(raw), None
        except (TypeError, ValueError):
            return None, "Enter a number."
    if f.type == "checkbox":
        return bool(raw), None
    if f.type == "date":
        from django.utils.dateparse import parse_date

        d = parse_date(str(raw))
        return (d.isoformat(), None) if d else (None, "Enter a date.")
    if f.type == "select":
        ok = f.picklist_id and f.picklist.values.filter(value=str(raw), active=True).exists()
        return (str(raw), None) if ok else (None, "Choose one of the listed values.")
    v = str(raw).strip()
    if f.type == "email" and ("@" not in v or " " in v):
        return None, "Enter a valid email address."
    if f.type == "url" and not re.match(r"^https?://", v):
        return None, "Enter a link starting with https://."
    if len(v) > (4000 if f.type == "textarea" else 300):
        return None, "That's too long."
    return v, None


def layout_validate(lay: FormLayout):
    model = entity_model(lay.entity)
    known = {f.name for f in model._meta.get_fields() if getattr(f, "concrete", False)} | set(
        CustomField.objects.filter(organization=lay.organization, entity=lay.entity).values_list("key", flat=True))
    if not isinstance(lay.sections, list):
        _bad("Sections must be a list.", "sections")
    for sec in lay.sections:
        if not isinstance(sec, dict) or not str(sec.get("title", "")).strip() or not isinstance(sec.get("fields"), list):
            _bad('Each section needs a title and a list of fields: {"title": "…", "fields": ["…"]}.', "sections")
        bad = [x for x in sec["fields"] if x not in known]
        if bad:
            _bad(f"Unknown fields: {', '.join(map(str, bad))}.", "sections")


@on_decision("sysadmin.customization")
def _field_decided(req, outcome):
    if outcome == "resubmitted":
        return
    f = CustomField.objects.filter(pk=req.resource_id, approval_id=req.pk, status="review").first()
    if f is None:
        return
    from apps.assurance.core import decider

    who = decider(req)
    old = f.status
    f.status = "active" if outcome == "approved" else "draft"
    f.save(update_fields=["status", "updated_at"])
    ev(f, "status", f"Approval {outcome}", who, old, f.status)
    if f.owner_id and outcome == "approved":
        notify(f.owner, "approval_result", f"Custom field approved: {f.label}"[:160], link=f"/administration/custom-fields?open={f.pk}", module="system")

def picklist_value_in_use(v: PicklistValue) -> bool:
    return CustomFieldValue.objects.filter(field__picklist=v.picklist, value=v.value).exists()


# ---------------------------------------------------------------------------------------------------------------------
# Maintenance and system status
def active_maintenance(org):
    now = timezone.now()
    return MaintenanceWindow.objects.filter(organization=org, status="active").order_by("-starts_at").first() or \
        MaintenanceWindow.objects.filter(organization=org, status="scheduled", starts_at__lte=now, ends_at__gt=now).first()


def read_only_now(org_id) -> bool:
    if not org_id:
        return False
    ck = f"sysadmin:ro:{org_id}"
    got = cache.get(ck)
    if got is None:
        now = timezone.now()
        got = MaintenanceWindow.objects.filter(organization_id=org_id, read_only=True, status="active", ends_at__gt=now).exists()
        cache.set(ck, got, 30)
    return got


def maintenance_changed(org_id):
    cache.delete(f"sysadmin:ro:{org_id}")


def notices(org) -> list[dict]:
    now = timezone.now()
    hours = effective(org, "platform.maintenance_notice_hours") or 24
    out = []
    for w in MaintenanceWindow.objects.filter(organization=org, status__in=["scheduled", "active"], ends_at__gt=now,
                                              starts_at__lte=now + timedelta(hours=int(hours))).order_by("starts_at"):
        out.append({"id": str(w.pk), "kind": w.kind, "active": w.status == "active", "title": w.title, "message": w.message, "readOnly": w.read_only,
                    "startsAt": w.starts_at, "endsAt": w.ends_at, "services": w.services})
    return out


def maint_guard(ctx, request, w: MaintenanceWindow, to, data):
    if to == "active" and w.kind == "emergency":
        ctx.require("system.maintenance.manage")


def maint_after(ctx, request, w: MaintenanceWindow, from_, to, data):
    if to == "active":
        w.administrator = request.user
    if to in ("completed", "cancelled"):
        w.ended_at = timezone.now()
    w.save()
    maintenance_changed(w.organization_id)
    record(request, f"system.maintenance.{to}", category="config", module="system", resource=w, metadata={"read_only": w.read_only, "kind": w.kind})


def run_maintenance(org) -> int:
    now = timezone.now()
    n = 0
    for w in MaintenanceWindow.objects.filter(organization=org, status="scheduled", starts_at__lte=now, ends_at__gt=now):
        w.status = "active"
        w.save(update_fields=["status", "updated_at"])
        ev(w, "status", "Started at the scheduled time", None, "scheduled", "active")
        n += 1
    for w in MaintenanceWindow.objects.filter(organization=org, status="active", ends_at__lte=now):
        w.status, w.ended_at = "completed", now
        w.save(update_fields=["status", "ended_at", "updated_at"])
        ev(w, "status", "Ended at the scheduled time", None, "active", "completed")
        n += 1
    if n:
        maintenance_changed(org.pk)
    return n


# ---------------------------------------------------------------------------------------------------------------------
# Credentials
def cred_validate(c: Credential):
    if not SECRET_REF.match(c.secret_ref or ""):
        _bad("Give where the secret is kept, e.g. env:CLICK_SMS_API_KEY or vault:payments/razorpay — never the secret itself.", "secret_ref")
    fp = c.fingerprint or ""
    if fp and not (len(fp) <= 6 or re.fullmatch(r"[0-9a-f]{64}", fp)):
        _bad("Fingerprint: the last 6 characters or a SHA-256 hash only.", "fingerprint")
    if c.expires_on and c.issued_on and c.expires_on < c.issued_on:
        _bad("Expiry must be after the issue date.", "expires_on")


def cred_state(c: Credential, today=None) -> dict:
    today = today or timezone.localdate()
    days = (c.expires_on - today).days if c.expires_on else None
    rot_due = None
    if c.rotation_days:
        base = c.last_rotated_on or c.issued_on
        if base:
            rot_due = (base + timedelta(days=c.rotation_days) - today).days
    return {"daysToExpiry": days, "rotationDueIn": rot_due,
            "health": "expired" if days is not None and days < 0 else "expiring" if days is not None and days <= 30 else
            "rotation_due" if rot_due is not None and rot_due <= 0 else "ok"}


# ---------------------------------------------------------------------------------------------------------------------
# Export, import and drift (never secrets)
def export_data(org) -> dict:
    from apps.finance.models import NumberSeries

    return {
        "format": "click-business-os-config/1",
        "settings": sorted([{"key": v.key, "scope": v.scope, "scopeId": v.scope_id, "scopeLabel": v.scope_label, "value": v.value}
                            for v in SettingValue.objects.filter(organization=org)], key=lambda x: (x["key"], x["scope"], x["scopeId"])),
        "flags": sorted([{"key": f.key, "name": f.name, "enabled": f.enabled, "rollout": f.rollout, "scope": f.scope, "risk": f.risk}
                         for f in FeatureFlag.objects.filter(organization=org, status="active")], key=lambda x: x["key"]),
        "modules": sorted([{"module": m.module, "enabled": m.enabled} for m in ModuleSetting.objects.filter(organization=org)], key=lambda x: x["module"]),
        "numbering": sorted([{"key": n.key, "prefix": n.prefix, "padding": n.padding} for n in NumberSeries.objects.filter(organization=org)],
                            key=lambda x: x["key"]),
        "picklists": sorted([{"key": p.key, "name": p.name, "values": [[v.value, v.label, v.active] for v in p.values.all()]}
                             for p in Picklist.objects.filter(organization=org)], key=lambda x: x["key"]),
        "customFields": sorted([{"entity": f.entity, "key": f.key, "label": f.label, "type": f.type, "status": f.status}
                                for f in CustomField.objects.filter(organization=org)], key=lambda x: (x["entity"], x["key"])),
    }


def checksum(data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def snapshot(org, user, name, kind="export") -> ConfigSnapshot:
    number = num(org, "sys_snapshot")  # taken first, so the snapshot includes its own number series and doesn't show as drift
    data = export_data(org)
    return ConfigSnapshot.objects.create(organization=org, number=number, name=name[:120], kind=kind, environment=environment(),
                                         data=data, checksum=checksum(data), created_by=user)


def drift(org) -> dict:
    base = ConfigSnapshot.objects.filter(organization=org, kind="baseline").order_by("-created_at").first()
    if base is None:
        return {"baseline": None, "differences": []}
    now = export_data(org)
    diffs = []
    for section, ident in (("settings", lambda x: (x["key"], x["scope"], x["scopeId"])), ("flags", lambda x: x["key"]),
                           ("modules", lambda x: x["module"]), ("numbering", lambda x: x["key"]), ("picklists", lambda x: x["key"]),
                           ("customFields", lambda x: (x["entity"], x["key"]))):
        a = {ident(x): x for x in base.data.get(section, [])}
        b = {ident(x): x for x in now.get(section, [])}
        for k in sorted(set(a) | set(b), key=str):
            if a.get(k) != b.get(k):
                diffs.append({"section": section, "item": k if isinstance(k, str) else " · ".join(map(str, k)),
                              "change": "added" if k not in a else "removed" if k not in b else "changed", "baseline": a.get(k), "current": b.get(k)})
    return {"baseline": {"id": str(base.pk), "number": base.number, "name": base.name, "createdAt": base.created_at}, "differences": diffs}


def validate_import(org, data) -> dict:
    """Dry run: what an import would change, and what's wrong with it. Only settings, flags and numbering are importable."""
    errors, changes = [], []
    if not isinstance(data, dict) or data.get("format") != "click-business-os-config/1":
        return {"valid": False, "errors": ["This isn't a Click Business OS configuration export."], "changes": []}
    for i, s in enumerate(data.get("settings") or []):
        try:
            if s.get("scope", "organization") != "organization":
                continue  # scoped values refer to records of the source environment; they aren't imported
            clean, risk, _ = _validate(org, "setting", s.get("key"), s.get("value"))
            if _current(org, "setting", s["key"]) != clean:
                changes.append({"target": "setting", "key": s["key"], "scope": "organization", "scopeId": "", "scopeLabel": org.name, "value": clean,
                                "from": _current(org, "setting", s["key"])})
        except DomainError as e:
            errors.append(f"settings[{i}] {s.get('key')}: {_msg(e)}")
    for i, f in enumerate(data.get("flags") or []):
        try:
            clean, _r, _ = _validate(org, "flag", f.get("key"), {"enabled": f.get("enabled"), "rollout": f.get("rollout", 100)})
            if _current(org, "flag", f["key"]) != clean:
                changes.append({"target": "flag", "key": f["key"], "value": clean, "from": _current(org, "flag", f["key"])})
        except DomainError as e:
            errors.append(f"flags[{i}] {f.get('key')}: {_msg(e)}")
    for i, n in enumerate(data.get("numbering") or []):
        try:
            clean, _r, _ = _validate(org, "numbering", n.get("key"), {"prefix": n.get("prefix"), "padding": n.get("padding")})
            if _current(org, "numbering", n["key"]) != clean:
                changes.append({"target": "numbering", "key": n["key"], "value": clean, "from": _current(org, "numbering", n["key"])})
        except DomainError as e:
            errors.append(f"numbering[{i}] {n.get('key')}: {_msg(e)}")
    return {"valid": not errors, "errors": errors, "changes": changes}


def _msg(e: DomainError) -> str:
    d = getattr(e, "detail", None)
    return str(d if not isinstance(d, dict) else d.get("message", d))[:200]


def request_import(ctx, request, data, reason) -> ConfigChange:
    ctx.require("system.configuration.import")
    org = ctx.organization
    res = validate_import(org, data)
    if not res["valid"]:
        raise DomainError("The import has errors. Fix them and try again.", code="validation_error", details={"import": res["errors"]})
    if not res["changes"]:
        _bad("Nothing would change: this configuration matches the current one.")
    if not str(reason or "").strip():
        _bad("Give a reason for the import.", "reason")
    with transaction.atomic():
        c = ConfigChange.objects.create(organization=org, number=num(org, "sys_change"), target="import", key="import",
                                        title=f"Configuration import ({len(res['changes'])} changes)", payload={"changes": res["changes"]},
                                        reason=str(reason)[:2000], risk="high", impact=[f"{x['target']} {x['key']}" for x in res["changes"]][:50],
                                        requested_by=request.user)
        ConfigSnapshot.objects.create(organization=org, number=num(org, "sys_snapshot"), name=f"Import {c.number}", kind="import",
                                      environment=environment(), data=data, checksum=checksum(data), created_by=request.user)
        ev(c, "created", c.reason, request.user, "", "draft")
        record(request, "system.config.import_requested", category="config", module="system", resource=c, sensitive=True, metadata={"changes": len(res["changes"])})
        submit(ctx, request, c)
    return c


# ---------------------------------------------------------------------------------------------------------------------
# Jobs and health
def jobs() -> list[str]:
    from django.core.management import get_commands

    return sorted(k for k, app in get_commands().items() if k.startswith("os_") and k not in JOB_DENY and app.startswith("apps."))


def run_job(org, name, user=None) -> JobRun:
    from django.core.management import call_command

    if name not in jobs():
        _bad("Unknown job.", "job", code="not_found", status=404)
    run = JobRun.objects.create(organization=org, job=name, started_at=timezone.now(), triggered_by=user)
    out = io.StringIO()
    try:
        call_command(name, stdout=out, stderr=out)
        run.status = "succeeded"
    except Exception as e:  # noqa: BLE001 - a job failure is recorded, not raised
        run.status = "failed"
        out.write(f"\n{type(e).__name__}: {str(e)[:200]}")
    run.finished_at = timezone.now()
    run.summary = out.getvalue().strip()[-500:]
    run.save()
    return run


def disk() -> dict:
    try:
        u = shutil.disk_usage(str(dj.MEDIA_ROOT if getattr(dj, "MEDIA_ROOT", "") else dj.BASE_DIR))
    except OSError:  # pragma: no cover
        return {}
    return {"totalGb": round(u.total / 2**30, 1), "freeGb": round(u.free / 2**30, 1), "freePct": round(u.free * 100 / u.total, 1)}


def health(org) -> dict:
    from apps.workspace.views import health_checks

    checks = health_checks()
    d = disk()
    if d:
        status = "error" if d["freeGb"] < 1 else "warning" if d["freeGb"] < 5 or d["freePct"] < 10 else "ok"
        checks.append({"key": "storage", "label": "Server storage", "status": status, "detail": f"{d['freeGb']} GB free of {d['totalGb']} GB"})
    try:
        cache.set("sysadmin:ping", 1, 5)
        ok = cache.get("sysadmin:ping") == 1
    except Exception:  # noqa: BLE001
        ok = False
    checks.append({"key": "cache", "label": "Cache", "status": "ok" if ok else "error", "detail": dj.CACHES["default"]["BACKEND"].rsplit(".", 1)[-1]})
    since = timezone.now() - timedelta(hours=24)
    failed = JobRun.objects.filter(organization=org, status="failed", started_at__gte=since).count()
    checks.append({"key": "jobs", "label": "Scheduled jobs (24 h)", "status": "warning" if failed else "ok",
                   "detail": f"{failed} failed" if failed else "No failures recorded"})
    queues = []
    try:
        from apps.comms.models import Delivery

        q = Delivery.objects.filter(organization=org, status="queued").count()
        queues.append({"key": "deliveries", "label": "Communication deliveries", "waiting": q, "link": "/communications/health"})
    except ImportError:  # pragma: no cover
        pass
    try:
        from apps.automation.models import AutomationRun

        q = AutomationRun.objects.filter(organization=org, status__in=["queued", "running"]).count()
        queues.append({"key": "automation", "label": "Automation runs", "waiting": q, "link": "/ai"})
    except ImportError:  # pragma: no cover - optional module
        pass
    overall = "error" if any(c["status"] == "error" for c in checks) else "warning" if any(c["status"] == "warning" for c in checks) else "ok"
    return {"status": overall, "checks": checks, "queues": queues, "disk": d, "environment": environment(), "checkedAt": timezone.now()}

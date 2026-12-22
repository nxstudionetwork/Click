"""Administration & System Settings API (/api/v1/os/admin/*). The web app shows it at /administration.

Administration home, settings with inheritance and explanation, change management (request, approve through the
approval engine, apply, verify, roll back), feature flags, module enablement with dependencies, numbering, picklists,
custom fields and their values, maintenance, credentials (references only), health, diagnostics, jobs, configuration
export / import / drift and settings search. `me` gives every signed-in person their flags, notices and personal
regional preferences. Registers are served under r/<kind>."""

from __future__ import annotations

import platform
from datetime import timedelta

import django
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.finance.views import FinView

from . import catalog, core
from .models import (AdminEvent, ConfigChange, ConfigSnapshot, Credential, FeatureFlag, JobRun, MaintenanceWindow, ModuleSetting, Picklist,
                     PicklistValue)
from .regs import CHANGES, REGISTRY

P = "/administration"
NAV = [
    ("overview", "Overview", [("home", "Administration home", P, "system.health.view|system.settings.view"),
                              ("search", "Search settings", f"{P}/search", "system.settings.view")]),
    ("config", "Configuration", [("settings", "Settings", f"{P}/settings", "system.settings.view"),
                                 ("changes", "Changes", f"{P}/changes", "system.settings.view"),
                                 ("numbering", "Numbering", f"{P}/numbering", "system.settings.view"),
                                 ("modules", "Modules", f"{P}/modules", "system.module.view"),
                                 ("flags", "Feature flags", f"{P}/flags", "system.flag.view"),
                                 ("directory", "Module settings", f"{P}/directory", "system.settings.view")]),
    ("custom", "Customization", [("fields", "Custom fields", f"{P}/custom-fields", "system.customization.view"),
                                 ("picklists", "Picklists", f"{P}/picklists", "system.customization.view"),
                                 ("layouts", "Form layouts", f"{P}/layouts", "system.customization.view")]),
    ("platform", "Platform", [("health", "System health", f"{P}/health", "system.health.view"),
                              ("jobs", "Jobs & queues", f"{P}/jobs", "system.job.view"),
                              ("maintenance", "Maintenance", f"{P}/maintenance", "system.maintenance.view"),
                              ("credentials", "Certificates & credentials", f"{P}/credentials", "system.credential.view"),
                              ("diagnostics", "Diagnostics", f"{P}/diagnostics", "system.diagnostics.view")]),
    ("governance", "Governance", [("config-io", "Export, import & drift", f"{P}/configuration", "system.configuration.export"),
                                  ("history", "Change history", f"{P}/history", "system.settings.view")]),
]
PERSONAL = ("regional.date_format", "regional.time_format", "regional.week_start", "regional.number_format")  # time zone, language and theme: Identity


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _bad(msg, field=None):
    raise DomainError(msg, code="validation_error", details={field: [msg]} if field else None)


def _change_json(ctx, c):
    return {**REGISTRY.row(ctx, CHANGES, c), "detail": CHANGES.detail(ctx, c)}


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"environment": core.environment(),
                         "sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        if not (ctx.has("system.health.view") or ctx.has("system.settings.view")):
            ctx.require("system.settings.view")
        org = ctx.organization
        today = timezone.localdate()
        out = {"environment": core.environment(), "production": core.is_production()}
        attention = []
        if ctx.has("system.health.view"):
            h = core.health(org)
            out["health"] = {"status": h["status"], "issues": [c for c in h["checks"] if c["status"] != "ok"], "disk": h["disk"], "queues": h["queues"]}
        if ctx.has("system.settings.view"):
            chg = ConfigChange.objects.filter(organization=org)
            out["changes"] = {"review": chg.filter(status="review").count(), "scheduled": chg.filter(status="scheduled").count(),
                              "toVerify": chg.filter(status="applied").count(), "failed": chg.filter(status="failed").count(),
                              "recent": [{"id": str(c.pk), "number": c.number, "title": c.title, "status": c.status, "risk": c.risk,
                                          "at": c.updated_at} for c in chg.order_by("-updated_at")[:6]]}
            if out["changes"]["failed"]:
                attention.append({"severity": "high", "text": f"{out['changes']['failed']} configuration change(s) failed", "path": f"{P}/changes?status=failed"})
            if out["changes"]["toVerify"]:
                attention.append({"severity": "low", "text": f"{out['changes']['toVerify']} applied change(s) to verify", "path": f"{P}/changes?status=applied"})
        if ctx.has("system.flag.view"):
            flags = FeatureFlag.objects.filter(organization=org, status="active")
            expired = flags.filter(expires_on__lt=today).count()
            out["flags"] = {"active": flags.count(), "on": flags.filter(enabled=True).count(), "expired": expired}
            if expired:
                attention.append({"severity": "medium", "text": f"{expired} feature flag(s) past their removal date", "path": f"{P}/flags"})
        if ctx.has("system.credential.view"):
            creds = [c for c in Credential.objects.filter(organization=org, status="active") if core.cred_state(c, today)["health"] != "ok"]
            out["credentials"] = {"attention": len(creds)}
            if creds:
                attention.append({"severity": "high" if any(core.cred_state(c, today)["health"] == "expired" for c in creds) else "medium",
                                  "text": f"{len(creds)} certificate(s) or credential(s) expiring, expired or due for rotation", "path": f"{P}/credentials"})
        if ctx.has("system.maintenance.view"):
            out["maintenance"] = core.notices(org) + [
                {"id": str(w.pk), "title": w.title, "startsAt": w.starts_at, "endsAt": w.ends_at, "active": False, "kind": w.kind, "readOnly": w.read_only,
                 "message": w.message, "services": w.services}
                for w in MaintenanceWindow.objects.filter(organization=org, status="scheduled", starts_at__gt=timezone.now() + timedelta(
                    hours=int(core.effective(org, "platform.maintenance_notice_hours") or 24)))[:3]]
        if ctx.has("system.job.view"):
            failed = JobRun.objects.filter(organization=org, status="failed", started_at__gte=timezone.now() - timedelta(hours=24)).count()
            out["jobs"] = {"failed24h": failed, "runs24h": JobRun.objects.filter(organization=org, started_at__gte=timezone.now() - timedelta(hours=24)).count()}
            if failed:
                attention.append({"severity": "medium", "text": f"{failed} job run(s) failed in the last 24 hours", "path": f"{P}/jobs"})
        if ctx.has("system.configuration.export"):
            d = core.drift(org)
            out["drift"] = {"baseline": d["baseline"], "differences": len(d["differences"])}
            if d["differences"]:
                attention.append({"severity": "low", "text": f"{len(d['differences'])} difference(s) from the configuration baseline", "path": f"{P}/configuration"})
        if ctx.has("system.module.view"):
            out["modulesDisabled"] = ModuleSetting.objects.filter(organization=org, enabled=False).count()
        out["attention"] = attention
        return Response(out)


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("system.settings.view")
        org = ctx.organization
        groups = [{"key": g, "label": lbl, "settings": [core.setting_json(org, s) for s in catalog.SETTINGS if s.group == g]} for g, lbl in catalog.GROUPS]
        return Response({"groups": groups, "canChange": ctx.has("system.settings.configure"), "production": core.is_production(),
                         "directPolicy": core.effective(org, "platform.direct_change_max_risk"),
                         "directory": [{"module": m, "label": lbl, "path": p, "description": d} for m, lbl, p, d in catalog.MODULE_SETTINGS
                                       if core.module_enabled(org, m)]})


class SettingDetailView(FinView):
    def get(self, request, key):
        ctx = self.authz
        ctx.require("system.settings.view")
        org = ctx.organization
        s = catalog.BY_KEY.get(key)
        if s is None:
            raise DomainError("Unknown setting.", code="not_found", status_code=404)
        out = core.setting_json(org, s)
        from .models import SettingValue

        out["values"] = [{"scope": v.scope, "scopeId": v.scope_id, "scopeLabel": v.scope_label, "value": v.value, "version": v.version,
                          "changedBy": core._n(v.changed_by), "changedAt": v.updated_at}
                         for v in SettingValue.objects.filter(organization=org, key=key).select_related("changed_by").order_by("scope")]
        out["history"] = [{"id": str(c.pk), "number": c.number, "status": c.status, "scope": c.scope_label, "old": c.old_value, "new": c.new_value,
                           "reason": c.reason, "by": core._n(c.requested_by), "at": c.created_at}
                          for c in ConfigChange.objects.filter(organization=org, target="setting", key=key).select_related("requested_by")[:30]]
        uid = request.query_params.get("user")
        if uid:
            from apps.access.models import OSAccount

            a = OSAccount.objects.filter(organization=org, user_id=uid).select_related("user").first() if core._uuidish(uid) else None
            if a is None:
                _bad("Choose a person in this organization.", "user")
            out["explain"] = {**core.explain(org, key, user=a.user), "for": core._n(a.user)}
        return Response(out)


class ScopeOptionsView(FinView):
    """Regions, locations and departments that settings and flags can target."""

    def get(self, request):
        ctx = self.authz
        if not (ctx.has("system.settings.view") or ctx.has("system.flag.view")):
            ctx.require("system.settings.view")
        from apps.organization.models import Department, OrgUnit

        units = OrgUnit.objects.filter(organization=ctx.organization, is_active=True) if hasattr(OrgUnit, "is_active") else \
            OrgUnit.objects.filter(organization=ctx.organization)
        return Response({"region": [{"value": str(u.pk), "label": u.name} for u in units.filter(unit_type="region").order_by("name")],
                         "location": [{"value": str(u.pk), "label": u.name} for u in units.filter(unit_type__in=list(OrgUnit.SITE_TYPES)).order_by("name")],
                         "department": [{"value": str(d.pk), "label": d.name} for d in Department.objects.filter(organization=ctx.organization).order_by("name")]})


class ChangesView(FinView):
    def post(self, request):
        ctx = self.authz
        c = core.request_change(ctx, request, request.data)
        c.refresh_from_db()
        return Response(_change_json(ctx, c), status=201)


class ChangeActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        c = REGISTRY.get(ctx, CHANGES, pk)
        res = core.change_action(ctx, request, c, action, request.data)
        res.refresh_from_db()
        return Response(_change_json(ctx, res))


class FlagToggleView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        ctx.require("system.flag.manage")
        f = FeatureFlag.objects.filter(organization=ctx.organization, pk=pk, status="active").first()
        if f is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        c = core.request_change(ctx, request, {"target": "flag", "key": f.key, "reason": request.data.get("reason"),
                                               "value": {"enabled": request.data.get("enabled"), "rollout": request.data.get("rollout", f.rollout)},
                                               "effectiveAt": request.data.get("effectiveAt") or request.data.get("effective_at")})
        c.refresh_from_db()
        return Response(_change_json(ctx, c), status=201)


class ModulesView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("system.module.view")
        from apps.access import registry

        org = ctx.organization
        off = {m.module: m for m in ModuleSetting.objects.filter(organization=org).select_related("changed_by")}
        live = [m for m in registry.MODULES if m.status == "live"]
        rows = []
        for m in live:
            s = off.get(m.key)
            rows.append({"key": m.key, "name": m.label, "category": m.group, "path": m.path, "enabled": s.enabled if s else True,
                         "core": m.key in catalog.CORE_MODULES, "dependsOn": [registry.MODULE_BY_KEY[d].label for d in catalog.DEPENDS.get(m.key, ())],
                         "usedBy": [registry.MODULE_BY_KEY[k].label for k, deps in catalog.DEPENDS.items() if m.key in deps],
                         "reason": s.reason if s else "", "changedBy": core._n(s.changed_by) if s else None, "changedAt": s.updated_at if s else None,
                         "pending": ConfigChange.objects.filter(organization=org, target="module", key=m.key, status__in=["review", "approved", "scheduled"]).count()})
        return Response({"results": rows, "canManage": ctx.has("system.module.manage")})


class NumberingView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("system.settings.view")
        from apps.finance.models import NumberSeries

        have = {n.key: n for n in NumberSeries.objects.filter(organization=ctx.organization)}
        rows = []
        for key in sorted(ledger.SERIES):
            n = have.get(key)
            prefix, padding = (n.prefix, n.padding) if n else (ledger.SERIES[key], 6)
            rows.append({"key": key, "prefix": prefix, "padding": padding, "nextValue": n.next_value if n else 1,
                         "example": f"{prefix}{(n.next_value if n else 1):0{padding}d}", "used": n is not None and n.next_value > 1})
        return Response({"results": rows, "canChange": ctx.has("system.settings.configure"),
                         "note": "Numbers are gap-free and never reused: the next value can't be changed here and never goes backwards."})


class PicklistValuesView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        ctx.require("system.customization.manage")
        p = Picklist.objects.filter(organization=ctx.organization, pk=pk).first()
        if p is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        import re

        value = str(request.data.get("value") or "").strip().lower()
        label = str(request.data.get("label") or "").strip()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,59}", value):
            _bad("Value: lowercase letters, digits, hyphens or underscores.", "value")
        if not label:
            _bad("Give a label.", "label")
        if p.values.filter(value=value).exists():
            _bad("That value already exists. Reactivate it instead.", "value")
        v = PicklistValue.objects.create(picklist=p, value=value, label=label[:120], order=int(request.data.get("order") or p.values.count() + 1))
        core.ev(p, "value_added", f"{value} · {label}", request.user)
        return Response({"id": str(v.pk)}, status=201)


class PicklistValueView(FinView):
    def patch(self, request, pk):
        ctx = self.authz
        ctx.require("system.customization.manage")
        v = PicklistValue.objects.filter(picklist__organization=ctx.organization, pk=pk).select_related("picklist").first()
        if v is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        if "label" in request.data:
            v.label = str(request.data["label"]).strip()[:120] or v.label
        if "order" in request.data:
            v.order = int(request.data["order"] or 0)
        if "active" in request.data:
            v.active = bool(request.data["active"])
        v.save()
        core.ev(v.picklist, "value_edited", f"{v.value}: {'active' if v.active else 'inactive'}", request.user)
        return Response({"ok": True})

    def delete(self, request, pk):
        ctx = self.authz
        ctx.require("system.customization.manage")
        v = PicklistValue.objects.filter(picklist__organization=ctx.organization, pk=pk).select_related("picklist").first()
        if v is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        if core.picklist_value_in_use(v):
            raise DomainError("Records use this value, so it can only be deactivated.", code="in_use", status_code=409)
        core.ev(v.picklist, "value_removed", v.value, request.user)
        v.delete()
        return Response(status=204)


class CustomValuesView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"fields": core.custom_values(ctx, request.query_params.get("entity", ""), request.query_params.get("record", ""))})

    def put(self, request):
        ctx = self.authz
        core.save_custom_values(ctx, request, request.data.get("entity", ""), request.data.get("record", ""), request.data.get("values") or {})
        return Response({"fields": core.custom_values(ctx, request.data.get("entity", ""), request.data.get("record", ""))})

    post = put


class MeView(FinView):
    """For every signed-in person: feature flags, system notices and personal regional preferences."""

    def get(self, request):
        ctx = self.authz
        org = ctx.organization
        prefs = []
        for k in PERSONAL:
            e = core.explain(org, k, user=request.user)
            prefs.append({"key": k, "label": catalog.BY_KEY[k].label, "value": e["value"], "mine": e["source"] == "user",
                          "options": [{"value": a, "label": b} for a, b in catalog.BY_KEY[k].options]})
        return Response({"flags": core.flags_for(org, request.user), "notices": core.notices(org), "readOnly": core.read_only_now(org.pk),
                         "preferences": prefs})

    def put(self, request):
        """Personal preferences take effect at once: they only affect the person themself."""
        ctx = self.authz
        org = ctx.organization
        from .models import SettingValue

        for k, v in (request.data.get("preferences") or {}).items():
            s = catalog.BY_KEY.get(k)
            if s is None or k not in PERSONAL or "user" not in s.scopes:
                _bad("That preference can't be set personally.", k)
            if v in (None, ""):
                SettingValue.objects.filter(organization=org, key=k, scope="user", scope_id=str(request.user.pk)).delete()
                continue
            clean, err = catalog.validate(s, v)
            if err:
                _bad(err, k)
            SettingValue.objects.update_or_create(organization=org, key=k, scope="user", scope_id=str(request.user.pk),
                                                  defaults={"value": clean, "scope_label": core._n(request.user)[:160], "changed_by": request.user})
        return self.get(request)

    post = put  # the shared API client sends POST


class HealthView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("system.health.view")
        from apps.access.models import OSSession

        h = core.health(ctx.organization)
        h["activeSessions"] = OSSession.objects.filter(revoked_at__isnull=True, expires_at__gt=timezone.now()).count()
        return Response(h)


class DiagnosticsView(FinView):
    """Safe diagnostics: versions, environment, migrations, modules. Never secrets, connection strings or keys."""

    def get(self, request):
        ctx = self.authz
        ctx.require("system.diagnostics.view")
        from django.conf import settings as dj
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        from apps.access import registry

        ex = MigrationExecutor(connection)
        pending = ex.migration_plan(ex.loader.graph.leaf_nodes())
        record(request, "system.diagnostics.viewed", category="security", module="system")
        return Response({"environment": core.environment(), "debug": dj.DEBUG, "python": platform.python_version(), "django": django.get_version(),
                         "database": connection.vendor, "timeZone": dj.TIME_ZONE, "serverTime": timezone.now(),
                         "pendingMigrations": [f"{m.app_label}.{m.name}" for m, _ in pending][:50],
                         "modules": {"live": sum(1 for m in registry.MODULES if m.status == "live"),
                                     "disabled": sorted(core.disabled_modules(ctx.organization.pk))},
                         "permissions": len(registry.PERMISSIONS), "jobs": core.jobs(), "cache": dj.CACHES["default"]["BACKEND"].rsplit(".", 1)[-1],
                         "storage": core.disk(), "emailBackend": dj.EMAIL_BACKEND.rsplit(".", 1)[-1]})


class JobsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("system.job.view")
        org = ctx.organization
        rows = []
        for name in core.jobs():
            last = JobRun.objects.filter(Q(organization=org) | Q(organization__isnull=True), job=name).first()
            rows.append({"job": name, "lastRun": last.started_at if last else None, "status": last.status if last else None,
                         "durationSeconds": round((last.finished_at - last.started_at).total_seconds(), 1) if last and last.finished_at else None,
                         "summary": last.summary[-200:] if last else ""})
        h = core.health(org)
        return Response({"jobs": rows, "queues": h["queues"], "canRun": ctx.has("system.job.run")})


class JobRunView(FinView):
    def post(self, request, name):
        ctx = self.authz
        ctx.require("system.job.run")
        run = core.run_job(ctx.organization, name, request.user)
        record(request, "system.job.run", category="config", module="system", resource_type="job", resource_id=name, outcome="success" if run.status == "succeeded" else "failure")
        return Response({"id": str(run.pk), "status": run.status, "summary": run.summary})


class ExportView(FinView):
    def post(self, request):
        ctx = self.authz
        ctx.require("system.configuration.export")
        kind = "baseline" if request.data.get("baseline") else "export"
        if kind == "baseline":
            ctx.require("system.settings.configure")
        snap = core.snapshot(ctx.organization, request.user, str(request.data.get("name") or f"Configuration {timezone.localdate():%d %b %Y}"), kind)
        record(request, f"system.configuration.{kind}", category="export", module="system", resource=snap, sensitive=True)
        return Response({"id": str(snap.pk), "number": snap.number, "checksum": snap.checksum, "data": snap.data}, status=201)


class SnapshotDownloadView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        ctx.require("system.configuration.export")
        snap = ConfigSnapshot.objects.filter(organization=ctx.organization, pk=pk).first()
        if snap is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        import json

        record(request, "system.configuration.downloaded", category="export", module="system", resource=snap, sensitive=True)
        resp = HttpResponse(json.dumps({**snap.data, "checksum": snap.checksum}, indent=2, ensure_ascii=False, default=str), content_type="application/json")
        resp["Content-Disposition"] = f'attachment; filename="{snap.number}.json"'
        return resp


class DriftView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("system.configuration.export")
        return Response(core.drift(ctx.organization))


class ImportView(FinView):
    def post(self, request, mode):
        ctx = self.authz
        ctx.require("system.configuration.import")
        data = request.data.get("data")
        if mode == "validate":
            return Response(core.validate_import(ctx.organization, data))
        if mode != "submit":
            raise DomainError("Not found.", code="not_found", status_code=404)
        c = core.request_import(ctx, request, data, request.data.get("reason"))
        c.refresh_from_db()
        return Response(_change_json(ctx, c), status=201)


class HistoryView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("system.settings.view")
        qs = AdminEvent.objects.filter(organization=ctx.organization).select_related("actor")
        if t := request.query_params.get("type"):
            qs = qs.filter(record_type=t)
        return Response({"results": [{"type": e.record_type, "record": e.record_id, "kind": e.kind, "from": e.from_status, "to": e.to_status,
                                      "reason": e.reason, "by": core._n(e.actor) or "System", "at": e.created_at} for e in qs[:200]],
                         "auditPath": "/settings/audit" if ctx.has("audit.event.view") else None})


class SearchView(FinView):
    """Search across settings, module settings, feature flags and administration pages — only what the person may see."""

    def get(self, request):
        ctx = self.authz
        ctx.require("system.settings.view")
        q = (request.query_params.get("q") or "").strip().lower()
        if len(q) < 2:
            return Response({"results": []})
        out = []
        for s in catalog.SETTINGS:
            hay = f"{s.key} {s.label} {s.help} {' '.join(s.affects)} {dict(catalog.GROUPS)[s.group]}".lower()
            if q in hay:
                out.append({"type": "setting", "title": s.label, "subtitle": dict(catalog.GROUPS)[s.group], "path": f"{P}/settings?key={s.key}"})
        for m, lbl, path, desc in catalog.MODULE_SETTINGS:
            if q in f"{lbl} {desc}".lower() and core.module_enabled(ctx.organization, m):
                out.append({"type": "module", "title": lbl, "subtitle": desc, "path": path})
        if ctx.has("system.flag.view"):
            for f in FeatureFlag.objects.filter(organization=ctx.organization).filter(Q(key__icontains=q) | Q(name__icontains=q))[:10]:
                out.append({"type": "flag", "title": f.name, "subtitle": f"Feature flag · {'on' if f.enabled else 'off'}", "path": f"{P}/flags?open={f.pk}"})
        for _k, _l, items in NAV:
            for key, label, path, perm in items:
                if q in label.lower() and _allowed(ctx, perm):
                    out.append({"type": "page", "title": label, "subtitle": "Administration", "path": path})
        return Response({"results": out[:40]})

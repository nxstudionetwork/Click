"""Administration in global search, Business AI and alerts. Search finds settings, flags and administration pages only
for people who can see them; credentials appear by name only."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import catalog, core
from .models import ConfigChange, Credential, FeatureFlag, JobRun


def _settings(ctx, q, n):
    ql = q.lower()
    return [{"id": s.key, "title": s.label, "subtitle": f"Setting · {dict(catalog.GROUPS)[s.group]}", "path": f"/administration/settings?key={s.key}"}
            for s in catalog.SETTINGS if ql in f"{s.label} {s.key} {s.help}".lower()][:n]


def _flags(ctx, q, n):
    qs = FeatureFlag.objects.filter(organization=ctx.organization).filter(Q(key__icontains=q) | Q(name__icontains=q) | Q(number__iexact=q))
    return [{"id": str(f.pk), "title": f.name, "subtitle": f"Feature flag · {'on' if f.enabled else 'off'} · {f.rollout}%",
             "path": f"/administration/flags?open={f.pk}"} for f in qs[:n]]


def _changes(ctx, q, n):
    qs = ConfigChange.objects.filter(organization=ctx.organization).filter(Q(number__iexact=q) | Q(title__icontains=q))
    return [{"id": str(c.pk), "title": f"{c.number} · {c.title}", "subtitle": f"Configuration change · {c.get_status_display()}",
             "path": f"/administration/changes?open={c.pk}"} for c in qs[:n]]


for _p in (search_mod.Provider("setting", "Settings", "system.settings.view", _settings),
           search_mod.Provider("feature_flag", "Feature flags", "system.flag.view", _flags),
           search_mod.Provider("config_change", "Configuration changes", "system.settings.view", _changes)):
    search_mod.PROVIDERS[_p.type] = _p


def _ai_admin(ctx, q):
    org = ctx.organization
    h = core.health(org)
    issues = [f"{c['label']}: {c['detail']}" for c in h["checks"] if c["status"] != "ok"]
    review = ConfigChange.objects.filter(organization=org, status="review").count()
    parts = [f"System health is {h['status']}" + (f" ({'; '.join(issues[:3])})" if issues else "")]
    if review:
        parts.append(f"{review} configuration change(s) waiting for approval")
    if ctx.has("system.credential.view"):
        due = [c.name for c in Credential.objects.filter(organization=org, status="active") if core.cred_state(c)["health"] != "ok"]
        if due:
            parts.append(f"credentials needing attention: {', '.join(due[:3])}")
    return {"answer": "; ".join(parts) + ".", "link": "/administration"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("administration", "System health & configuration", "system.health.view",
                ("system health", "platform status", "configuration change", "feature flag", "maintenance", "certificate", "credential expiry", "disk"),
                _ai_admin),
]


@alerts_mod.detector("system.credentials", category="security", source="Administration", permission="system.credential.view")
def _credentials(org):
    out = []
    today = timezone.localdate()
    for c in Credential.objects.filter(organization=org, status="active"):
        st = core.cred_state(c, today)
        if st["health"] == "expired":
            out.append(alerts_mod.Found(f"expired:{c.pk}", "critical", f"{c.name} expired {-st['daysToExpiry']} day(s) ago",
                                        link=f"/administration/credentials?open={c.pk}"))
        elif st["health"] == "expiring":
            out.append(alerts_mod.Found(f"expiring:{c.pk}", "high" if st["daysToExpiry"] <= 7 else "medium",
                                        f"{c.name} expires in {st['daysToExpiry']} day(s)", link=f"/administration/credentials?open={c.pk}",
                                        metric=Decimal(st["daysToExpiry"])))
        elif st["health"] == "rotation_due":
            out.append(alerts_mod.Found(f"rotation:{c.pk}", "medium", f"{c.name} is due for rotation", link=f"/administration/credentials?open={c.pk}"))
    return out


@alerts_mod.detector("system.health", category="technology", source="Administration", permission="system.health.view")
def _health(org):
    out = []
    d = core.disk()
    if d and (d["freeGb"] < 5 or d["freePct"] < 10):
        out.append(alerts_mod.Found("storage", "critical" if d["freeGb"] < 1 else "high", f"Server storage low: {d['freeGb']} GB free",
                                    link="/administration/health", metric=Decimal(str(d["freeGb"]))))
    failed = JobRun.objects.filter(organization=org, status="failed", started_at__gte=timezone.now() - timedelta(hours=24)).count()
    if failed:
        out.append(alerts_mod.Found("jobs", "medium", f"{failed} job run(s) failed in the last 24 hours", link="/administration/jobs", metric=Decimal(failed)))
    return out


@alerts_mod.detector("system.configuration", category="technology", source="Administration", permission="system.settings.view")
def _configuration(org):
    out = []
    failed = ConfigChange.objects.filter(organization=org, status="failed").count()
    if failed:
        out.append(alerts_mod.Found("failed", "high", f"{failed} configuration change(s) failed", link="/administration/changes?status=failed"))
    stale = FeatureFlag.objects.filter(organization=org, status="active", expires_on__lt=timezone.localdate()).count()
    if stale:
        out.append(alerts_mod.Found("flags", "low", f"{stale} feature flag(s) past their removal date", link="/administration/flags"))
    return out

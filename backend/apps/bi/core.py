"""
Analytics rules and services.

* Visibility: KPIs, datasets, dashboards, analyses and insights are filtered for the reader; values always come from the
  semantic layer as that reader (row-level security of the source module). Restricted assets need
  analytics.restricted.view. Personal dashboards and analyses are the owner's alone.
* Governance: a KPI definition is edited only while draft / under review; certified definitions change through a new
  version (reason, approver, effective date) — the old definition is preserved. Certification needs owners, a
  definition, a formula and a documented dataset. Management and regulatory reports go through the approval engine and
  may only use certified KPIs (configurable).
* Jobs run as a service identity ("Click Analytics service", a ServiceAccount with its own role), never as a person.
* Forecasts are labelled as forecasts with method, inputs, assumptions, confidence, version and accuracy; scenarios work
  on a copy of the baseline and never touch records; anomalies are alerts, not proof; AI never claims causation.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from django.apps import apps as django_apps
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.workflows import engine
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from . import semantic
from .models import (KPI, AnalyticsSettings, AnalyticsWorkspace, BEvent, Dashboard, Dataset, Forecast, Insight, KPIVersion, MetricAlert, MetricSnapshot,
                     QualityIssue, QualityRule, Reconciliation, Report, ReportRun, ReportSchedule, SavedAnalysis, Scenario)

SERIES = {"bi_dataset": "DST-", "bi_kpi": "KPI-", "bi_dashboard": "DSH-", "bi_report": "RPT-", "bi_analysis": "ANL-", "bi_rule": "DQR-",
          "bi_issue": "DQI-", "bi_alert": "MAL-", "bi_forecast": "FCT-", "bi_scenario": "WIF-", "bi_insight": "INS-", "bi_decision": "BDL-"}
RESTRICTED = ("restricted", "highly_restricted")
DEFINITION_FIELDS = ("title", "definition", "formula", "metric_key", "dataset_id", "grain", "dimensions", "time_basis", "unit", "currency", "direction",
                     "target", "warn_threshold", "critical_threshold")
SERVICE_NAME = "Click Analytics service"
SERVICE_ROLE = "analytics-service"
FORECAST_LABEL = "Forecast — not actual results."


def num(org, key):
    return ledger.next_number(org, key)


def settings_for(org) -> AnalyticsSettings:
    s, _ = AnalyticsSettings.objects.get_or_create(organization=org)
    return s


def ev(obj, kind, summary="", actor=None, from_="", to="", **data):
    BEvent.objects.create(organization_id=obj.organization_id, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind,
                          from_status=from_ or "", to_status=to or "", reason=summary[:500], actor=actor if getattr(actor, "pk", None) else None, data=data)


def _n(u):
    return (u.full_name or u.email) if u else None


# ---------------------------------------------------------------------------------------------------------------------
# Service identity for scheduled work
# ---------------------------------------------------------------------------------------------------------------------
def service_context(org, name=SERVICE_NAME, role_key=SERVICE_ROLE):
    """AuthContext of the module's service account (created on first use, bound to its role). Jobs never borrow a
    person's identity, and what they can read is exactly the role's grants."""
    from apps.access.authz import AuthContext
    from apps.access.models import Role, RoleAssignment, ServiceAccount

    svc = ServiceAccount.objects.filter(organization=org, name=name, revoked_at__isnull=True).select_related("user").first()
    if svc is None:
        svc, _key = ServiceAccount.issue(organization=org, name=name, description="Scheduled analytics jobs (refresh, quality, alerts, reports).")
    role = Role.objects.filter(organization=org, key=role_key, is_active=True).first()
    if role is not None:
        RoleAssignment.objects.get_or_create(user=svc.user, role=role, is_active=True, defaults={"note": "Service identity"})
    return AuthContext(svc.user, None, service=svc)


def user_context(user):
    from apps.access.authz import load_context

    return load_context(user) if user is not None and user.is_active else None


# ---------------------------------------------------------------------------------------------------------------------
# Visibility
# ---------------------------------------------------------------------------------------------------------------------
def restricted_ok(ctx) -> bool:
    return ctx.has("analytics.restricted.view")


def kpis_q(ctx, qs=None):
    qs = qs if qs is not None else KPI.objects.filter(organization=ctx.organization)
    if not restricted_ok(ctx):
        qs = qs.exclude(sensitivity__in=RESTRICTED)
    return qs


def datasets_q(ctx, qs=None):
    qs = qs if qs is not None else Dataset.objects.filter(organization=ctx.organization)
    if not restricted_ok(ctx):
        qs = qs.exclude(sensitivity__in=RESTRICTED)
    return qs


def member_of(ctx, ws: AnalyticsWorkspace | None) -> bool:
    if ws is None:
        return True
    if ws.owner_id == ctx.user.pk or ws.members.filter(pk=ctx.user.pk).exists():
        return True
    emp = ctx.employee
    return bool(ws.kind == "department" and ws.department_id and emp and emp.department_id == ws.department_id)


def workspace_ids(ctx) -> list:
    emp = ctx.employee
    q = Q(owner=ctx.user) | Q(members=ctx.user) | Q(kind="enterprise")
    if emp is not None and emp.department_id:
        q |= Q(kind="department", department_id=emp.department_id)
    return list(AnalyticsWorkspace.objects.filter(organization=ctx.organization).filter(q).values_list("pk", flat=True).distinct())


def dashboards_q(ctx, qs=None):
    qs = qs if qs is not None else Dashboard.objects.filter(organization=ctx.organization)
    mine = Q(owner=ctx.user)
    shared = Q(visibility="enterprise") | Q(visibility="workspace", workspace_id__in=workspace_ids(ctx))
    if not ctx.has("analytics.dashboard.edit"):
        shared &= ~Q(status="draft")
    return qs.filter(mine | shared)


def analyses_q(ctx, qs=None):
    qs = qs if qs is not None else SavedAnalysis.objects.filter(organization=ctx.organization)
    return qs.filter(Q(owner=ctx.user) | (Q(shared=True) & (Q(workspace__isnull=True) | Q(workspace_id__in=workspace_ids(ctx)))))


def insights_q(ctx, qs=None):
    qs = qs if qs is not None else Insight.objects.filter(organization=ctx.organization)
    hidden = [k for k in semantic.measures() if not semantic.can_see(ctx, k)]
    return qs.exclude(metric_key__in=hidden)


def visible_kpi(ctx, pk) -> KPI:
    k = kpis_q(ctx).filter(pk=pk).first() if ctx.has("analytics.kpi.view") else None
    if k is None:
        raise DomainError("Not found.", code="not_found", status_code=404)
    return k


# ---------------------------------------------------------------------------------------------------------------------
# KPI values, freshness and definitions
# ---------------------------------------------------------------------------------------------------------------------
def freshness(ds: Dataset | None) -> dict:
    """Honest freshness: live datasets say so; scheduled ones say how late they are. Nothing stale is shown as current."""
    now = timezone.now()
    if ds is None:
        return {"mode": "live", "label": "Calculated live from the source", "status": "live", "delay_minutes": 0}
    if ds.refresh_mode == "live":
        return {"mode": "live", "label": "Calculated live from the source module", "status": "live", "delay_minutes": 0, "last": ds.last_refreshed_at}
    if not ds.last_refreshed_at:
        return {"mode": ds.refresh_mode, "label": "Never refreshed", "status": "never", "delay_minutes": None, "last": None}
    expected = ds.last_refreshed_at + timedelta(minutes=ds.refresh_minutes)
    age = int((now - ds.last_refreshed_at).total_seconds() // 60)
    late = int((now - expected).total_seconds() // 60)
    if ds.last_refresh_status == "failed":
        return {"mode": ds.refresh_mode, "label": f"Last refresh failed — data from {age} min ago", "status": "failed", "delay_minutes": max(late, 0),
                "last": ds.last_refreshed_at, "expected": expected}
    if late > 0:
        return {"mode": ds.refresh_mode, "label": f"Refresh delayed by {late} minutes", "status": "delayed", "delay_minutes": late,
                "last": ds.last_refreshed_at, "expected": expected}
    return {"mode": ds.refresh_mode, "label": f"Updated {age} minutes ago" if age < 120 else f"Updated {age // 60} hours ago", "status": "fresh",
            "delay_minutes": 0, "last": ds.last_refreshed_at, "expected": expected}


def kpi_definition(k: KPI) -> dict:
    return {"id": str(k.pk), "number": k.number, "code": k.code, "title": k.title, "definition": k.definition, "formula": k.formula, "purpose": k.purpose,
            "metric": k.metric_key, "source": semantic.measures().get(k.metric_key).source if k.metric_key in semantic.measures() else "",
            "dataset": {"id": str(k.dataset_id), "title": k.dataset.title, "number": k.dataset.number} if k.dataset_id else None,
            "owners": {"business": _n(k.business_owner), "data": _n(k.data_owner), "analytics": _n(k.analytics_owner)},
            "grain": k.grain, "time_basis": k.get_time_basis_display(), "unit": k.unit, "currency": k.currency, "status": k.status,
            "status_label": k.get_status_display(), "version": k.version, "effective_from": k.effective_from, "refresh": k.get_refresh_display(),
            "certified": k.status == "certified", "variant_of": k.variant_of.title if k.variant_of_id else None, "variant_purpose": k.variant_purpose}


def _band(k: KPI, value) -> str | None:
    if value in (None, "") or k.target is None:
        return None
    try:
        v = Decimal(str(value))
    except InvalidOperation:
        return None
    up = k.direction == "up"
    if k.critical_threshold is not None and ((v < k.critical_threshold) if up else (v > k.critical_threshold)):
        return "critical"
    if k.warn_threshold is not None and ((v < k.warn_threshold) if up else (v > k.warn_threshold)):
        return "warning"
    return "on_target" if ((v >= k.target) if up else (v <= k.target)) else "below_target"


def kpi_card(ctx, k: KPI, per) -> dict | None:
    """The governed value for this reader, with definition, freshness and target status. None = reader may not see it."""
    if not semantic.can_see(ctx, k.metric_key):
        return None
    r = semantic.compute(ctx, k.metric_key, per)
    return {**kpi_definition(k), "value": r.get("value"), "previous": r.get("previous"), "delta_pct": r.get("delta_pct"), "series": r.get("series", []),
            "format": r.get("format"), "note": r.get("note"), "error": r.get("error"), "drill": r.get("drill"), "good_when": r.get("good_when"),
            "point_in_time": r.get("point_in_time"), "target": k.target, "band": _band(k, r.get("value")), "freshness": freshness(k.dataset),
            "period": per.label}


def cards(ctx, kpis, per) -> tuple[list, int]:
    out, hidden = [], 0
    for k in kpis:
        c = kpi_card(ctx, k, per)
        if c is None:
            hidden += 1
        else:
            out.append(c)
    return out, hidden


def history(k: KPI, grain="month", n=12) -> list[dict]:
    rows = list(MetricSnapshot.objects.filter(kpi=k, grain=grain, status="ok").order_by("-period_start")[:n])
    return [{"period": r.period_start.isoformat(), "value": str(r.value) if r.value is not None else None, "computed_at": r.computed_at,
             "version": r.kpi_version} for r in reversed(rows)]


def snapshot_kpi(org, ctx, k: KPI, start: date, end: date, grain: str):
    from apps.workspace.periods import resolve

    per = resolve("custom", start=start.isoformat(), end=(end - timedelta(days=1)).isoformat())
    try:
        r = semantic.compute(ctx, k.metric_key, per)
        val, status, detail = r.get("value"), ("failed" if r.get("error") else "ok"), (r.get("error") or "")
    except DomainError as e:
        val, status, detail = None, "failed", str(e)[:300]
    MetricSnapshot.objects.update_or_create(kpi=k, grain=grain, period_start=start, defaults={
        "organization": org, "period_end": end, "value": Decimal(str(val)) if val not in (None, "") else None, "kpi_version": k.version,
        "computed_at": timezone.now(), "computed_by": SERVICE_NAME, "status": status, "detail": detail})
    return status


def month_starts(n: int, today: date | None = None) -> list[date]:
    today = today or timezone.localdate()
    out, d = [], today.replace(day=1)
    for _ in range(n):
        out.append(d)
        d = (d - timedelta(days=1)).replace(day=1)
    return list(reversed(out))


def _next_month(d: date) -> date:
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1)


def refresh(org, months: int = 13) -> dict:
    """Materialize monthly KPI snapshots for platform-wide measures and mark scheduled datasets refreshed (or failed)."""
    ctx = service_context(org)
    done = failed = 0
    by_ds: dict = {}
    for k in KPI.objects.filter(organization=org).exclude(status__in=["retired"]).select_related("dataset"):
        if not semantic.snapshotable(k.metric_key) or not semantic.can_see(ctx, k.metric_key):
            continue
        for start in month_starts(months):
            st = snapshot_kpi(org, ctx, k, start, _next_month(start), "month")
            done, failed = (done + 1, failed) if st == "ok" else (done, failed + 1)
            if k.dataset_id:
                by_ds.setdefault(k.dataset_id, []).append(st)
    now = timezone.now()
    for ds in Dataset.objects.filter(organization=org, refresh_mode="scheduled"):
        sts = by_ds.get(ds.pk, ["ok"])
        ok = all(s == "ok" for s in sts)
        ds.last_refresh_status = "ok" if ok else "failed"
        ds.last_refresh_error = "" if ok else "One or more KPI calculations failed; see the snapshots."
        if ok:
            ds.last_refreshed_at = now
        ds.save(update_fields=["last_refresh_status", "last_refresh_error", "last_refreshed_at", "updated_at"])
    keep = timezone.localdate() - timedelta(days=settings_for(org).snapshot_history_days)
    MetricSnapshot.objects.filter(organization=org, period_start__lt=keep).delete()  # aggregates only, by retention policy
    return {"snapshots": done, "failed": failed}


# ---------------------------------------------------------------------------------------------------------------------
# KPI governance
# ---------------------------------------------------------------------------------------------------------------------
def kpi_snapshot(k: KPI) -> dict:
    return {f: (str(getattr(k, f)) if getattr(k, f) is not None else None) for f in DEFINITION_FIELDS}


def kpi_guard(ctx, request, k, to, data):
    if to in ("approved",):
        raise DomainError("KPIs are approved through the approval inbox — submit it for approval.", code="use_approval", status_code=409)
    if to == "certified":
        missing = [lbl for lbl, ok in (("business owner", k.business_owner_id), ("data owner", k.data_owner_id), ("definition", k.definition.strip()),
                                       ("formula", k.formula.strip()), ("dataset", k.dataset_id)) if not ok]
        if missing:
            raise DomainError("Certification needs: " + ", ".join(missing) + ".", code="incomplete", status_code=409)
        if k.dataset and k.dataset.certification not in ("trusted", "certified"):
            raise DomainError("Certify or trust the KPI's dataset first.", code="dataset_not_certified", status_code=409)
        if k.metric_key not in semantic.measures():
            raise DomainError("The KPI's calculation isn't in the semantic layer.", code="unknown_metric", status_code=409)


def kpi_after(ctx, request, k, frm, to, data):
    if to == "certified":
        KPIVersion.objects.update_or_create(kpi=k, version=k.version, defaults={
            "snapshot": kpi_snapshot(k), "change_summary": "Certified", "reason": k.change_reason, "approved_by": request.user,
            "effective_from": k.effective_from or timezone.localdate(), "created_by": request.user})
        if not k.effective_from:
            k.effective_from = timezone.localdate()
            k.save(update_fields=["effective_from", "updated_at"])
    if to in ("deprecated", "retired"):
        affected = list(k.dashboards.values_list("title", flat=True)) + list(k.reports.values_list("title", flat=True))
        if affected and k.business_owner_id:
            notify(k.business_owner, "business", f"KPI {k.number} {k.get_status_display().lower()}", body="Used by: " + ", ".join(affected[:6]),
                   link=f"/analytics/kpis?open={k.pk}", module="analytics")


def kpi_editable(ctx, k) -> bool:
    return k.status in ("draft", "under_review")


def submit_kpi(request, ctx, k: KPI):
    if k.status != "under_review":
        raise DomainError("Move the KPI to review before submitting it for approval.", code="invalid_state", status_code=409)
    if not k.definition.strip() or not k.formula.strip():
        raise DomainError("A KPI needs a definition and a formula.", code="incomplete", status_code=409)
    if k.version > 1 and not k.change_reason.strip():
        raise DomainError("Say why the definition is changing.", code="reason_required", status_code=409)
    req = engine.submit(request, "analytics.kpi", title=f"KPI {k.number} v{k.version}: {k.title}", description=k.definition[:300],
                        resource_type="analytics.kpi", resource_id=str(k.pk), metadata={"version": k.version, "metric": k.metric_key,
                                                                                         "sod_exclude": [str(request.user.pk)]})
    k.approval = req
    k.save(update_fields=["approval", "updated_at"])
    ev(k, "submitted", f"Submitted v{k.version} for approval", request.user)
    return req


@on_decision("analytics.kpi")
def _kpi_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):
        return
    k = KPI.objects.filter(pk=req.resource_id, approval_id=req.pk).first()
    if k is None:
        return
    from apps.assurance.core import decider

    old = k.status
    if outcome == "approved":
        k.status = "approved"
        k.effective_from = k.effective_from or timezone.localdate()
        KPIVersion.objects.update_or_create(kpi=k, version=k.version, defaults={
            "snapshot": kpi_snapshot(k), "change_summary": f"Approved ({req.reference})", "reason": k.change_reason, "approved_by": decider(req),
            "effective_from": k.effective_from, "created_by": req.requested_by})
    else:
        k.status = "draft"
    k.save(update_fields=["status", "effective_from", "updated_at"])
    ev(k, "status", f"Approval {outcome}", decider(req), old, k.status)


def revise_kpi(request, ctx, k: KPI, reason: str):
    """Start a new version of an approved / certified KPI. The current definition is preserved as a version first."""
    ctx.require("analytics.kpi.manage")
    if k.status not in ("approved", "certified"):
        raise DomainError("Only approved or certified KPIs are revised; edit drafts directly.", code="invalid_state", status_code=409)
    if not reason.strip():
        raise DomainError("Say why the definition is changing.", code="validation_error", details={"reason": ["Required."]})
    with transaction.atomic():
        KPIVersion.objects.get_or_create(kpi=k, version=k.version, defaults={"snapshot": kpi_snapshot(k), "change_summary": "Preserved before revision",
                                                                             "effective_from": k.effective_from, "created_by": request.user})
        old = k.status
        k.version += 1
        k.status, k.change_reason, k.approval, k.effective_from = "draft", reason.strip()[:500], None, None
        k.save()
        ev(k, "revised", f"v{k.version} started: {reason[:200]}", request.user, old, "draft")
    record(request, "analytics.kpi.revised", category="config", module="analytics", resource=k, new={"version": k.version, "reason": reason[:200]})
    return k


# ---------------------------------------------------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------------------------------------------------
def report_guard(ctx, request, r, to, data):
    if to == "approved":
        raise DomainError("Management and regulatory reports are approved through the approval inbox.", code="use_approval", status_code=409)
    if to == "published":
        if r.kind in ("management", "regulatory") and r.status != "approved":
            raise DomainError("This report needs approval before it is published.", code="approval_required", status_code=409)
        check_report_kpis(r)


def check_report_kpis(r: Report):
    s = settings_for(r.organization)
    if s.official_reporting_requires_certified and r.kind in ("management", "regulatory"):
        bad = [k.number for k in r.kpis.all() if k.status != "certified"]
        if bad:
            raise DomainError(f"Official reports may only use certified KPIs: {', '.join(bad)} are not certified.", code="uncertified_kpi", status_code=409)


def report_after(ctx, request, r, frm, to, data):
    if to == "published":
        r.effective_from = timezone.localdate()
        r.save(update_fields=["effective_from", "updated_at"])


def submit_report(request, ctx, r: Report):
    if r.kind not in ("management", "regulatory"):
        raise DomainError("Only management and regulatory reports need approval; publish standard reports directly.", code="not_needed", status_code=409)
    if r.status != "in_review":
        raise DomainError("Move the report to review first.", code="invalid_state", status_code=409)
    check_report_kpis(r)
    req = engine.submit(request, "analytics.report", title=f"Report {r.number} v{r.version}: {r.title}", description=r.description[:300],
                        resource_type="analytics.report", resource_id=str(r.pk), metadata={"kind": r.kind, "sod_exclude": [str(request.user.pk)]})
    old = r.status
    r.approval, r.status = req, "pending_approval"
    r.save(update_fields=["approval", "status", "updated_at"])
    ev(r, "status", "Submitted for approval", request.user, old, "pending_approval")
    return req


@on_decision("analytics.report")
def _report_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):
        return
    r = Report.objects.filter(pk=req.resource_id, approval_id=req.pk).first()
    if r is None:
        return
    from apps.assurance.core import decider

    old = r.status
    r.status = "approved" if outcome == "approved" else "in_review"
    r.save(update_fields=["status", "updated_at"])
    ev(r, "status", f"Approval {outcome}", decider(req), old, r.status)


def report_data(ctx, r: Report, per) -> dict:
    """Every number computed for the reader; sections keep their narrative; KPIs the reader can't see are withheld."""
    kp = {k.code: k for k in kpis_q(ctx, r.kpis.all().select_related("dataset", "business_owner", "data_owner", "analytics_owner"))}
    sections, withheld = [], 0
    for s in (r.sections or [{"title": "Key metrics", "kpis": list(kp)}]):
        items = []
        for code in s.get("kpis", []):
            k = kp.get(code)
            c = kpi_card(ctx, k, per) if k else None
            if c is None:
                withheld += 1
            else:
                items.append(c)
        sections.append({"title": s.get("title", ""), "narrative": s.get("narrative", ""), "notes": s.get("notes", ""), "kpis": items})
    return {"id": str(r.pk), "number": r.number, "title": r.title, "kind": r.kind, "version": r.version, "status": r.status, "period": per.label,
            "generated_at": timezone.now(), "sections": sections, "withheld": withheld,
            "note": "Figures are calculated for you with your access. Finance remains the accounting source of truth."}


def run_report(r: Report, schedule: ReportSchedule | None = None, by=None) -> ReportRun:
    """Deliver a link to each recipient who can still open the report. The data is computed when they open it, with
    their own access — a schedule never mails numbers someone isn't allowed to see."""
    recipients = list(schedule.recipients.filter(is_active=True)) if schedule else ([by] if by else [])
    per = semantic.period(r.period)
    sent = withheld = 0
    for u in recipients:
        c = user_context(u)
        if c is None or not c.has("analytics.report.view") or r.status not in ("published", "approved"):
            withheld += 1
            continue
        notify(u, "business", f"Report ready: {r.title}", body=f"{per.label} · v{r.version}", link=f"/analytics/reports/{r.pk}", module="analytics",
               dedupe_key=f"bi-run:{r.pk}:{u.pk}:{timezone.localdate()}")
        sent += 1
    run = ReportRun.objects.create(organization=r.organization, report=r, schedule=schedule, run_by=by, period_label=per.label, report_version=r.version,
                                   recipients_count=sent, withheld=withheld)
    if schedule:
        schedule.last_run_at = timezone.now()
        schedule.next_run_at = next_run(schedule.frequency, schedule.last_run_at)
        schedule.save(update_fields=["last_run_at", "next_run_at", "updated_at"])
    return run


def next_run(freq: str, frm: datetime | None = None) -> datetime:
    frm = frm or timezone.now()
    base = datetime.combine(frm.date(), time(7, 0), tzinfo=frm.tzinfo)
    days = {"daily": 1, "weekly": 7, "monthly": 30, "quarterly": 91}.get(freq, 7)
    return base + timedelta(days=days)


def run_due_schedules(org) -> int:
    n = 0
    for s in ReportSchedule.objects.filter(organization=org, active=True, next_run_at__lte=timezone.now()).select_related("report"):
        run_report(s.report, s)
        n += 1
    return n


# ---------------------------------------------------------------------------------------------------------------------
# Data quality
# ---------------------------------------------------------------------------------------------------------------------
def _model(label):
    try:
        return django_apps.get_model(label)
    except (LookupError, ValueError):
        raise DomainError("Unknown model for the rule.", code="bad_rule")


def evaluate_rule(rule: QualityRule) -> tuple[bool, int, int, str]:
    """(passed, failed, total, detail). Counts only — never copies records."""
    org = rule.organization
    if rule.check_type == "freshness":
        f = freshness(rule.dataset)
        ok = f["status"] in ("live", "fresh")
        return ok, 0 if ok else 1, 1, f["label"]
    M = _model(rule.model)
    names = {f.name for f in M._meta.get_fields()}
    qs = M.objects.all()
    if "organization" in names:
        qs = qs.filter(organization=org)
    total = qs.count()
    fld = rule.field
    if fld.split("__")[0] not in names:
        raise DomainError(f"{rule.model} has no field {fld}.", code="bad_rule")
    if rule.check_type == "not_null":
        bad = qs.filter(Q(**{f"{fld}__isnull": True}) | Q(**{fld: ""}) if _is_text(M, fld) else Q(**{f"{fld}__isnull": True})).count()
    elif rule.check_type == "unique":
        dup = qs.exclude(**{f"{fld}__isnull": True}).values(fld).annotate(c=Count("pk")).filter(c__gt=1)
        bad = sum(r["c"] - 1 for r in dup)
    elif rule.check_type == "min_value":
        bad = qs.filter(**{f"{fld}__lt": Decimal(rule.value or "0")}).count()
    elif rule.check_type == "allowed":
        allowed = [v.strip() for v in rule.value.split(",") if v.strip()]
        bad = qs.exclude(**{f"{fld}__in": allowed}).count()
    elif rule.check_type == "not_future":
        bad = qs.filter(**{f"{fld}__gt": timezone.now()}).count()
    elif rule.check_type == "orphan":
        bad = qs.filter(**{f"{fld}__isnull": True}).count()
    else:
        raise DomainError("Unknown check.", code="bad_rule")
    pct = (Decimal(bad) / Decimal(total) * 100) if total else Decimal(0)
    passed = bad == 0 or pct <= rule.tolerance_pct
    return passed, bad, total, f"{bad} of {total} records fail ({pct.quantize(Decimal('0.1'))}%)."


def _is_text(M, fld):
    try:
        return M._meta.get_field(fld).get_internal_type() in ("CharField", "TextField", "SlugField", "EmailField")
    except Exception:
        return False


def score_dataset(ds: Dataset) -> None:
    """Weighted by dimension; a failing critical rule caps the score below the 'good' band so it can never show green."""
    rules = list(ds.quality_rules.filter(active=True, last_run_at__isnull=False))
    if not rules:
        ds.quality_score, ds.quality_detail = None, {"basis": "No quality rules have run yet."}
    else:
        by_dim: dict = {}
        for r in rules:
            frac = Decimal(1) if r.last_passed else (Decimal(1) - Decimal(r.last_failed) / Decimal(max(r.last_total, 1)))
            by_dim.setdefault(r.dimension, []).append(max(frac, Decimal(0)))
        dims = {d: round(float(sum(v) / len(v)) * 100, 1) for d, v in by_dim.items()}
        score = round(sum(dims.values()) / len(dims), 1)
        crit = [r.number for r in rules if r.critical and not r.last_passed]
        if crit:
            score = min(score, 59.0)
        ds.quality_score = Decimal(str(score))
        ds.quality_detail = {"dimensions": dims, "critical_failing": crit, "rules": len(rules), "failing": sum(1 for r in rules if not r.last_passed),
                             "basis": "Average of rule pass-rates per dimension; a failing critical rule caps the score at 59."}
    ds.save(update_fields=["quality_score", "quality_detail", "updated_at"])


def run_quality(org, dataset=None) -> dict:
    qs = QualityRule.objects.filter(organization=org, active=True).select_related("dataset", "owner")
    if dataset is not None:
        qs = qs.filter(dataset=dataset)
    passed = failed = 0
    touched = set()
    for r in qs:
        try:
            ok, bad, total, detail = evaluate_rule(r)
        except DomainError as e:
            ok, bad, total, detail = False, 0, 0, f"Rule could not run: {e}"
        r.last_run_at, r.last_passed, r.last_failed, r.last_total, r.last_detail = timezone.now(), ok, bad, total, detail[:300]
        r.save(update_fields=["last_run_at", "last_passed", "last_failed", "last_total", "last_detail", "updated_at"])
        touched.add(r.dataset_id)
        issue = QualityIssue.objects.filter(rule=r).exclude(status="closed").first()
        if ok:
            passed += 1
            if issue and issue.status == "resolved":  # retest passed → close
                issue.retest_passed, issue.status = True, "closed"
                issue.save(update_fields=["retest_passed", "status", "updated_at"])
                ev(issue, "status", "Retest passed", None, "resolved", "closed")
        else:
            failed += 1
            if issue is None:
                try:
                    issue = QualityIssue.objects.create(organization=org, number=num(org, "bi_issue"), title=f"{r.title} failing"[:200], dataset=r.dataset,
                                                        rule=r, severity=r.severity, owner=r.owner or r.dataset.steward or r.dataset.owner,
                                                        detected_at=timezone.now(), failed_records=bad, impact=f"{r.dataset.title}: {detail}"[:2000])
                except IntegrityError:
                    continue
                if issue.owner:
                    notify(issue.owner, "business", f"Data quality issue {issue.number}: {r.title}", body=detail, link=f"/analytics/quality?open={issue.pk}",
                           module="analytics", priority="important" if r.severity in ("high", "critical") else "normal")
            else:
                if issue.status == "resolved":  # retest failed → reopen
                    issue.retest_passed, issue.status = False, "open"
                    ev(issue, "status", "Retest failed", None, "resolved", "open")
                issue.failed_records = bad
                issue.save(update_fields=["retest_passed", "status", "failed_records", "updated_at"])
    for ds in Dataset.objects.filter(pk__in=touched):
        score_dataset(ds)
    return {"passed": passed, "failed": failed}


# ---------------------------------------------------------------------------------------------------------------------
# Reconciliation (analytics vs the authoritative source)
# ---------------------------------------------------------------------------------------------------------------------
def reconcile(org) -> int:
    """Re-computes last month's figure from the source module and compares it with the stored analytical snapshot."""
    ctx = service_context(org)
    tol = settings_for(org).default_reconciliation_tolerance_pct
    start = month_starts(2)[0]
    end = _next_month(start)
    n = 0
    for k in KPI.objects.filter(organization=org, status__in=["approved", "certified"]):
        if not semantic.snapshotable(k.metric_key) or not semantic.can_see(ctx, k.metric_key):
            continue
        snap = MetricSnapshot.objects.filter(kpi=k, grain="month", period_start=start).first()
        per = semantic.period("custom", start.isoformat(), (end - timedelta(days=1)).isoformat())
        src = semantic.compute(ctx, k.metric_key, per).get("value")
        a = snap.value if snap else None
        if src in (None, "") or a is None:
            status, diff, expl = "not_available", None, "No snapshot or no source value for the period."
        else:
            s = Decimal(str(src))
            diff = a - s
            pct = abs(diff) / abs(s) * 100 if s else (Decimal(0) if diff == 0 else Decimal(100))
            status = "matched" if diff == 0 else ("within_tolerance" if pct <= tol else "mismatch")
            expl = "" if diff == 0 else ("Late-arriving or corrected source records since the snapshot was taken." if status != "mismatch"
                                         else "Difference above tolerance — the snapshot is refreshed; investigate source corrections.")
        Reconciliation.objects.create(organization=org, kpi=k, source_label=f"{semantic.measure(k.metric_key).source} (live)", period_start=start,
                                      period_end=end, source_total=Decimal(str(src)) if src not in (None, "") else None, analytical_total=a,
                                      difference=diff, tolerance_pct=tol, status=status, explanation=expl, run_at=timezone.now())
        if status == "mismatch":
            snapshot_kpi(org, ctx, k, start, end, "month")
        n += 1
    return n


# ---------------------------------------------------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------------------------------------------------
FREQ_HOURS = {"hourly": 1, "daily": 24, "weekly": 168}


def evaluate_alert(a: MetricAlert, force=False) -> str:
    """Evaluated as the alert's owner (their access); subscribers are told only if they may see the metric."""
    now = timezone.now()
    if not a.active:
        return "inactive"
    if a.suppress_until and a.suppress_until > now:
        if a.state != "suppressed":
            a.state = "suppressed"
            a.save(update_fields=["state", "updated_at"])
        return "suppressed"
    if not force and a.last_evaluated_at and a.last_evaluated_at > now - timedelta(hours=FREQ_HOURS.get(a.frequency, 24)):
        return "not_due"
    owner_ctx = user_context(a.owner)
    if owner_ctx is None or not semantic.can_see(owner_ctx, a.kpi.metric_key):
        a.last_evaluated_at, a.last_value = now, ""
        a.save(update_fields=["last_evaluated_at", "last_value", "updated_at"])
        return "no_access"
    r = semantic.compute(owner_ctx, a.kpi.metric_key, semantic.period(a.period))
    v, prev = r.get("value"), r.get("previous")
    hit = False
    if v not in (None, ""):
        val = Decimal(str(v))
        if a.condition == "below":
            hit = val < a.threshold
        elif a.condition == "above":
            hit = val > a.threshold
        elif prev not in (None, "", "0", "0.00", 0):
            ch = (val - Decimal(str(prev))) / abs(Decimal(str(prev))) * 100
            hit = (ch <= -a.threshold) if a.condition == "drop_pct" else (ch >= a.threshold)
    a.last_evaluated_at, a.last_value = now, str(v)[:40] if v is not None else ""
    if hit:
        cooled = a.last_triggered_at is None or a.last_triggered_at < now - timedelta(hours=a.cooldown_hours)
        if a.state != "triggered" or cooled:
            a.last_triggered_at = now
            recips = {a.owner, *a.subscribers.all()}
            for u in recips:
                c = user_context(u)
                if c is not None and semantic.can_see(c, a.kpi.metric_key):
                    notify(u, "business", f"Analytics alert: {a.title}", body=f"{a.kpi.title} is {v} ({a.get_condition_display().lower()} {a.threshold}).",
                           link=f"/analytics/alerts?open={a.pk}", module="analytics", priority="critical" if a.severity == "critical" else
                           "important" if a.severity == "high" else "normal", dedupe_key=f"bi-alert:{a.pk}:{now:%Y%m%d%H}")
        if a.state == "triggered" and not a.escalated_at and a.escalate_to_id and a.last_triggered_at and \
                a.last_triggered_at < now - timedelta(hours=a.escalate_after_hours):
            c = user_context(a.escalate_to)
            if c is not None and semantic.can_see(c, a.kpi.metric_key):
                notify(a.escalate_to, "business", f"Escalated analytics alert: {a.title}", body=f"Still triggered: {a.kpi.title} is {v}.",
                       link=f"/analytics/alerts?open={a.pk}", module="analytics", priority="important")
            a.escalated_at = now
        a.state = "triggered"
    else:
        a.state, a.escalated_at = "ok", None
    a.save()
    return a.state


def evaluate_alerts(org) -> dict:
    out: dict = {}
    for a in MetricAlert.objects.filter(organization=org, active=True).select_related("kpi", "owner", "escalate_to"):
        st = evaluate_alert(a)
        out[st] = out.get(st, 0) + 1
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Forecasting and scenarios
# ---------------------------------------------------------------------------------------------------------------------
def _fit(values: list[float], method: str, horizon: int) -> tuple[list[float], float]:
    n = len(values)
    if method == "moving_average":
        w = values[-3:] if n >= 3 else values
        pred = [sum(w) / len(w)] * horizon
        fitted = [sum(values[max(0, i - 3):i]) / max(1, len(values[max(0, i - 3):i])) for i in range(1, n)]
        resid = [values[i] - fitted[i - 1] for i in range(1, n)]
    elif method == "seasonal_naive" and n >= 12:
        pred = [values[n - 12 + (h % 12)] for h in range(horizon)]
        resid = [values[i] - values[i - 12] for i in range(12, n)]
    else:
        xs = list(range(n))
        mx, my = sum(xs) / n, sum(values) / n
        sxx = sum((x - mx) ** 2 for x in xs) or 1
        b = sum((x - mx) * (y - my) for x, y in zip(xs, values)) / sxx
        a = my - b * mx
        pred = [a + b * (n + h) for h in range(horizon)]
        resid = [y - (a + b * x) for x, y in zip(xs, values)]
    sd = math.sqrt(sum(r * r for r in resid) / max(1, len(resid) - 1)) if resid else 0.0
    return pred, sd


def refresh_forecast(f: Forecast, ctx) -> Forecast:
    k = f.kpi
    if not semantic.can_see(ctx, k.metric_key):
        raise DomainError("You can't see the KPI this forecast is based on.", code="forbidden", status_code=403)
    starts = month_starts(f.history_periods + 1)[:-1]  # complete months only
    snaps = {s.period_start: s.value for s in MetricSnapshot.objects.filter(kpi=k, grain="month", period_start__in=starts, status="ok")}
    inputs = []
    for st in starts:
        v = snaps.get(st)
        if v is None:
            per = semantic.period("custom", st.isoformat(), (_next_month(st) - timedelta(days=1)).isoformat())
            raw = semantic.compute(ctx, k.metric_key, per).get("value")
            v = Decimal(str(raw)) if raw not in (None, "") else None
        if v is not None:
            inputs.append({"period": st.isoformat(), "value": str(v)})
    vals = [float(x["value"]) for x in inputs]
    if len(vals) < 3:
        raise DomainError("At least three complete periods of actuals are needed to forecast.", code="not_enough_history", status_code=409)
    pred, sd = _fit(vals, f.method, f.horizon)
    nxt = _next_month(starts[-1])
    out = []
    for h, p in enumerate(pred):
        band = 1.96 * sd * math.sqrt(h + 1)
        out.append({"period": nxt.isoformat(), "value": round(p, 2), "low": round(p - band, 2), "high": round(p + band, 2)})
        nxt = _next_month(nxt)
    # accuracy of the values this forecast produced earlier, against actuals that have since arrived
    acc = []
    for old in f.values or []:
        actual = next((float(x["value"]) for x in inputs if x["period"] == old["period"]), None)
        if actual is not None:
            acc.append((old["value"], actual))
    if acc:
        errs = [abs(p - a) / abs(a) for p, a in acc if a]
        f.accuracy = {"mape": round(sum(errs) / len(errs) * 100, 1) if errs else None, "bias": round(sum(p - a for p, a in acc) / len(acc), 2),
                      "compared": len(acc), "basis": "Earlier forecast values compared with actuals that have arrived since."}
    cv = (sd / (sum(vals) / len(vals))) if sum(vals) else 1
    f.confidence = "high" if cv < 0.1 else "medium" if cv < 0.3 else "low"
    f.inputs, f.values, f.last_refreshed_at = inputs, out, timezone.now()
    f.save()
    return f


def compute_scenario(s: Scenario, ctx) -> Scenario:
    per = semantic.period(s.period)
    kp = {k.code: k for k in kpis_q(ctx)}
    res = []
    for d in s.drivers or []:
        k = kp.get(str(d.get("kpi", "")))
        if k is None or not semantic.can_see(ctx, k.metric_key):
            res.append({"kpi": d.get("kpi"), "error": "Not available to you."})
            continue
        try:
            pct = Decimal(str(d.get("change_pct", 0)))
        except InvalidOperation:
            raise DomainError("Driver changes must be numbers.", code="validation_error")
        base = semantic.compute(ctx, k.metric_key, per).get("value")
        if base in (None, ""):
            res.append({"kpi": k.code, "title": k.title, "error": "No baseline value."})
            continue
        b = Decimal(str(base))
        res.append({"kpi": k.code, "title": k.title, "baseline": str(b), "change_pct": str(pct), "scenario": str((b * (1 + pct / 100)).quantize(Decimal("0.01"))),
                    "difference": str((b * pct / 100).quantize(Decimal("0.01")))})
    s.results, s.computed_at = res, timezone.now()
    s.save(update_fields=["results", "computed_at", "updated_at"])
    return s


# ---------------------------------------------------------------------------------------------------------------------
# Insights (rule-based detection; generated narrative is labelled)
# ---------------------------------------------------------------------------------------------------------------------
def _insight(org, key, **kw):
    if Insight.objects.filter(organization=org, dedupe_key=key).exclude(status__in=["resolved", "dismissed"]).exists():
        return None
    try:
        return Insight.objects.create(organization=org, number=num(org, "bi_insight"), detected_at=timezone.now(), dedupe_key=key, **kw)
    except IntegrityError:
        return None


def detect_insights(org) -> int:
    """Month-on-month movement vs the prior three months, KPIs past their critical threshold, failing critical data. An
    anomaly is an alert, not proof — evidence is facts, the inference is labelled, the recommendation is never executed."""
    n = 0
    starts = month_starts(5)[:-1]  # four complete months
    for k in KPI.objects.filter(organization=org, status__in=["approved", "certified"]):
        snaps = {s.period_start: s.value for s in MetricSnapshot.objects.filter(kpi=k, grain="month", period_start__in=starts, status="ok")}
        if len(snaps) < 4 or any(v is None for v in snaps.values()):
            continue
        last, prior = snaps[starts[-1]], [snaps[s] for s in starts[:-1]]
        avg = sum(prior) / len(prior)
        if not avg:
            continue
        ch = (last - avg) / abs(avg) * 100
        if abs(ch) >= 20:
            good = (ch > 0) == (k.direction == "up")
            cat = "opportunity" if good else ("anomaly" if abs(ch) >= 40 else "trend")
            if _insight(org, f"mom:{k.code}:{starts[-1]}", title=f"{k.title} {'up' if ch > 0 else 'down'} {abs(ch):.0f}% vs the prior three months"[:200],
                        category=cat, severity="low" if good else ("high" if abs(ch) >= 40 else "medium"), module=semantic.DOMAIN_OF.get(k.metric_key, ""),
                        entity=k.title, kpi=k, metric_key=k.metric_key, source="rule", owner=k.business_owner or k.analytics_owner,
                        summary=f"{k.title} for {starts[-1]:%B %Y} was {last:.2f}, against a {avg:.2f} average for the three months before.",
                        evidence=[{"label": f"{s:%b %Y}", "value": str(snaps[s])} for s in starts],
                        inference="A movement of this size is unusual for this KPI. It does not by itself establish a cause.",
                        recommendation="Review the drill-down by period and location, and check the data quality of the source dataset.",
                        confidence="medium"):
                n += 1
    for issue in QualityIssue.objects.filter(organization=org, status__in=["open", "investigating"], severity__in=["high", "critical"]).select_related("dataset"):
        if _insight(org, f"dq:{issue.pk}", title=f"Data quality issue affects {issue.dataset.title}"[:200], category="exception", severity=issue.severity,
                    module="platform", entity=issue.dataset.title, source="rule", owner=issue.owner,
                    summary=f"{issue.number}: {issue.title}. Figures built on this dataset may be unreliable until it is resolved.",
                    evidence=[{"label": "Failing records", "value": str(issue.failed_records)}], recommendation="Resolve the issue, then let the retest close it.",
                    confidence="high"):
            n += 1
    return n


# ---------------------------------------------------------------------------------------------------------------------
# Lineage and impact
# ---------------------------------------------------------------------------------------------------------------------
def lineage_for_kpi(ctx, k: KPI) -> dict:
    ds = k.dataset
    nodes, edges = [], []

    def add(nid, kind, label, link=""):
        nodes.append({"id": nid, "kind": kind, "label": label, "link": link})

    m = semantic.measures().get(k.metric_key)
    if ds is not None:
        for i, u in enumerate(ds.upstream or []):
            add(f"src{i}", "source", str(u))
            edges.append([f"src{i}", "ing"])
        add("ing", "ingestion", "Read live from the source module" if ds.refresh_mode == "live" else f"Refresh job ({ds.get_refresh_mode_display()})")
        prev = "ing"
        for i, t in enumerate(ds.transformations or []):
            add(f"t{i}", "transformation", str(t))
            edges.append([prev, f"t{i}"])
            prev = f"t{i}"
        add("ds", "dataset", f"{ds.number} · {ds.title}", f"/analytics/catalog?open={ds.pk}")
        edges.append([prev, "ds"])
    add("sem", "semantic", f"Semantic layer: {m.label if m else k.metric_key}")
    if ds is not None:
        edges.append(["ds", "sem"])
    add("kpi", "metric", f"{k.number} · {k.title} (v{k.version})", f"/analytics/kpis?open={k.pk}")
    edges.append(["sem", "kpi"])
    for d in dashboards_q(ctx, k.dashboards.all()):
        add(f"d{d.pk}", "dashboard", f"{d.number} · {d.title}", f"/analytics/dashboards/{d.pk}")
        edges.append(["kpi", f"d{d.pk}"])
    if ctx.has("analytics.report.view"):
        for r in k.reports.all():
            add(f"r{r.pk}", "report", f"{r.number} · {r.title}", f"/analytics/reports/{r.pk}")
            edges.append(["kpi", f"r{r.pk}"])
    for a in k.alerts.all():
        add(f"a{a.pk}", "alert", f"{a.number} · {a.title}")
        edges.append(["kpi", f"a{a.pk}"])
    for f in k.forecasts.all():
        add(f"f{f.pk}", "forecast", f"{f.number} · {f.title}")
        edges.append(["kpi", f"f{f.pk}"])
    add("ai", "ai", "Ask Data & Business AI (same governed definition)")
    edges.append(["kpi", "ai"])
    if m is not None and m.drill:
        add("home", "embedded", "Home Business Pulse / module analytics (same calculation)")
        edges.append(["sem", "home"])
    return {"nodes": nodes, "edges": edges}


def impact(ctx, obj) -> dict:
    """What depends on a dataset or KPI — shown before a change and in the change review."""
    if isinstance(obj, Dataset):
        kpis = list(obj.kpis.all())
    else:
        kpis = [obj] + list(obj.variants.all())
    return {"kpis": [{"id": str(k.pk), "label": f"{k.number} · {k.title}", "status": k.status} for k in kpis],
            "dashboards": sorted({f"{d.number} · {d.title}" for k in kpis for d in k.dashboards.all()}),
            "reports": sorted({f"{r.number} · {r.title}" for k in kpis for r in k.reports.all()}),
            "alerts": sorted({f"{a.number} · {a.title}" for k in kpis for a in k.alerts.all()}),
            "forecasts": sorted({f"{f.number} · {f.title}" for k in kpis for f in k.forecasts.all()}),
            "ai": ["Ask Data and Business AI use these KPIs' definitions"] if kpis else [],
            "apis": [f"/api/v1/os/analytics/kpis/{k.pk}/card" for k in kpis]}


# ---------------------------------------------------------------------------------------------------------------------
# Ask Data — natural language → governed metric → validated query → answer with evidence and source
# ---------------------------------------------------------------------------------------------------------------------
PERIOD_WORDS = [("today", "today"), ("yesterday", "yesterday"), ("this week", "this_week"), ("last week", "last_week"), ("this month", "this_month"),
                ("last month", "last_month"), ("this quarter", "quarter"), ("quarter", "quarter"), ("this year", "year"), ("ytd", "year"),
                ("year to date", "year"), ("last 30 days", "last_30_days"), ("30 days", "last_30_days")]
SYNONYMS = {"gmv": "gmv", "gtv": "gmv", "transaction value": "gmv", "revenue": "click_revenue", "click revenue": "click_revenue", "commission": "commission",
            "platform fee": "platform_fees", "partner earning": "partner_earnings", "partner payout": "partner_earnings", "gateway": "gateway_costs",
            "discount": "click_discounts", "tax": "tax_collected", "orders": "orders", "order": "orders", "booking": "bookings", "ride": "rides",
            "new customer": "customers", "signup": "customers", "active partner": "partners", "partner application": "partner_apps",
            "refund": "refunds", "failed payment": "failed_payments", "ticket": "open_tickets", "support": "open_tickets", "headcount": "headcount",
            "employees": "headcount", "project": "projects_active", "projects at risk": "projects_at_risk", "delayed project": "projects_at_risk",
            "risk": "high_risks", "audit finding": "audit_findings_open", "audit action": "audit_actions_overdue", "contract": "contracts_expiring",
            "purchase order": "po_spend", "procurement spend": "po_spend", "campaign": "campaign_spend", "marketing spend": "campaign_spend",
            "churn": "at_risk_customers", "at risk customer": "at_risk_customers", "stock": "stock_units", "inventory": "stock_units",
            "shipment": "shipments", "expense": "expenses"}
CAUSAL = re.compile(r"\b(why|cause|caused|because|reason)\b", re.I)


def ask(ctx, question: str) -> dict:
    q = (question or "").strip()[:500]
    ql = q.lower()
    if not q:
        raise DomainError("Ask a question about a metric.", code="validation_error")
    per_key = next((v for w, v in PERIOD_WORDS if w in ql), None)
    per = semantic.period(per_key or "last_30_days")
    found = []  # (position in the question, key) — longest phrases claim their words first, answers follow the question's order
    for word, key in sorted(SYNONYMS.items(), key=lambda kv: -len(kv[0])):
        pos = ql.find(word)
        if pos >= 0:
            found.append((pos, key))
            ql = ql[:pos] + " " * len(word) + ql[pos + len(word):]
    hits = []
    for _, key in sorted(found):
        if key not in hits and key in semantic.measures():
            hits.append(key)
    if not hits:
        return {"kind": "clarify", "answer": "I couldn't match that to a governed metric. Try one of these.",
                "options": [semantic.measure(k).label for k in list(semantic.measures())[:10] if semantic.can_see(ctx, k)],
                "assumptions": [], "confidence": None}
    denied = [h for h in hits if not semantic.can_see(ctx, h)]
    allowed = [h for h in hits if semantic.can_see(ctx, h)]
    if not allowed:
        return {"kind": "denied", "answer": f"You don't have access to {semantic.measure(denied[0]).label.lower()}, so I can't answer that.",
                "confidence": None}
    answers = []
    for key in allowed[:3]:
        r = semantic.compute(ctx, key, per)
        k = kpis_q(ctx).filter(metric_key=key, status__in=["certified", "approved"]).order_by("-status").first()
        series = r.get("series") or []
        move = None
        if len(series) >= 2:
            diffs = [(series[i]["t"], float(series[i]["v"]) - float(series[i - 1]["v"])) for i in range(1, len(series))]
            t, d = max(diffs, key=lambda x: abs(x[1]))
            move = {"when": t, "change": round(d, 2)}
        answers.append({"metric": key, "label": r.get("label"), "value": r.get("value"), "format": r.get("format"), "previous": r.get("previous"),
                        "delta_pct": r.get("delta_pct"), "note": r.get("note"), "point_in_time": r.get("point_in_time"),
                        "source": {"metric": r.get("source"), "kpi": f"{k.number} · {k.title} v{k.version} ({k.get_status_display()})" if k else None,
                                   "dataset": k.dataset.title if k and k.dataset_id else None, "governed": bool(k)},
                        "largest_move": move, "drill": f"/analytics/kpis?open={k.pk}" if k else r.get("drill")})
    first = answers[0]
    fmt = (lambda v: f"₹{Decimal(str(v)):,.2f}" if first["format"] == "money" else str(v)) if first["value"] not in (None, "") else (lambda v: "not available")
    when = "right now" if first["point_in_time"] else f"for {per.label.lower()}"
    text = f"{first['label']} {when}: {fmt(first['value'])}."
    if first["delta_pct"] is not None:
        text += f" That is {'up' if first['delta_pct'] >= 0 else 'down'} {abs(first['delta_pct'])}% on the previous period."
    for extra in answers[1:]:
        if extra["value"] not in (None, ""):
            v = f"₹{Decimal(str(extra['value'])):,.2f}" if extra["format"] == "money" else str(extra["value"])
            text += f" {extra['label']}: {v} — a separate figure, not part of the first."
    explanation = "Figures as recorded; a change on its own does not explain its cause." if first["delta_pct"] is not None else ""
    if CAUSAL.search(q):
        explanation = ("The figures show what changed and when, not why. The largest single movement is listed as evidence; it does not by itself "
                       "establish a cause. Drill down by period or location to investigate.")
    conf = "high" if first["source"]["governed"] and first["value"] not in (None, "") else "medium" if first["value"] not in (None, "") else "low"
    assumptions = ["Point-in-time count: the period does not apply." if first["point_in_time"] else
                   f"Period: {per.label}" + ("" if per_key else " (no period in the question, so the default was used)")]
    if len(allowed) > 1:
        assumptions.append("Several metrics matched; each is shown separately and never added together.")
    if denied:
        assumptions.append(f"{len(denied)} matching metric(s) are outside your access and were left out.")
    return {"kind": "answer", "answer": text, "evidence": answers, "comparison": "Previous period of the same length", "explanation": explanation,
            "confidence": conf, "assumptions": assumptions, "labels": {"fact": "Observed fact", "inference": "AI inference", "recommendation": "Recommendation"}}

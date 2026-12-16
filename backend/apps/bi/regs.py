"""Analytics registers (see apps.access.registers). Catalog, KPIs, dashboards, reports, schedules, saved analyses, data
quality, alerts, forecasts, scenarios, insights, decisions and workspaces. Restricted assets are hidden from anyone without
analytics.restricted.view; personal dashboards and analyses stay with their owner; KPI and report values are never stored
here — they come from the semantic layer for the reader."""

from __future__ import annotations

from django.db.models import Q
from django.utils import timezone

from apps.access.registers import F, Kind, Registry
from apps.core.api.exceptions import DomainError

from . import core, semantic
from .models import (DOMAINS, KPI, SENSITIVITY, SEVERITY, AnalyticsWorkspace, BEvent, Dashboard, Dataset, DecisionLog, Forecast, Insight, MetricAlert,
                     QualityIssue, QualityRule, Report, ReportSchedule, SavedAnalysis, Scenario)


def _n(u):
    return (u.full_name or u.email) if u else None


def ch(model, name):
    return model._meta.get_field(name).choices


def _ev(obj, kind, from_, to, actor, reason):
    BEvent.objects.create(organization_id=obj.organization_id, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind,
                          from_status=from_ or "", to_status=to or "", reason=(reason or "")[:500], actor=actor if getattr(actor, "pk", None) else None)


USERF = lambda name, label, **kw: F(name, label, "user", **kw)  # noqa: E731
NUMT = lambda x: f"{x.number} · {x.title}"  # noqa: E731
PERIODS = [("today", "Today"), ("yesterday", "Yesterday"), ("this_week", "This week"), ("last_week", "Last week"), ("this_month", "This month"),
           ("last_month", "Last month"), ("quarter", "This quarter"), ("year", "This year"), ("last_30_days", "Last 30 days")]
DOMAIN = F("domain", "Domain", "select", required=True, options=DOMAINS)
SENS = F("sensitivity", "Sensitivity", "select", options=SENSITIVITY, hint="Restricted and highly restricted assets need analytics.restricted.view.")
METRIC = F("metric_key", "Governed calculation (semantic layer)", "select", required=True, half=False, options=lambda ctx: semantic.options(ctx))
WS = F("workspace_id", "Workspace", "fk", options=lambda ctx: AnalyticsWorkspace.objects.filter(pk__in=core.workspace_ids(ctx)), label_of=lambda w: w.name)


def _kpi_opts(ctx):
    return core.kpis_q(ctx).exclude(status__in=["retired"])


def _kpi_multi(name, label, certified=False):
    def opts(ctx):
        qs = _kpi_opts(ctx)
        if certified:
            qs = qs.filter(status__in=["approved", "certified"])
        return [(str(k.pk), f"{k.number} · {k.title} ({k.get_status_display()})") for k in qs[:300]]
    return F(name, label, "multiselect", half=False, options=opts)


KPIF = F("kpi_id", "KPI", "fk", required=True, options=_kpi_opts, label_of=NUMT)
DSF = F("dataset_id", "Dataset", "fk", options=lambda ctx: core.datasets_q(ctx).exclude(status="retired"), label_of=NUMT)


def _restricted(ctx, qs):
    return qs if core.restricted_ok(ctx) else qs.exclude(sensitivity__in=core.RESTRICTED)


# =====================================================================================================================
# CATALOG
# =====================================================================================================================
def _ds_guard(ctx, request, ds, to, data):
    if to == "retired" and ds.kpis.exclude(status__in=["retired", "deprecated"]).exists():
        raise DomainError("Active KPIs still use this dataset — retire or move them first.", code="in_use", status_code=409)


def _ds_detail(ctx, ds):
    return {"freshness": core.freshness(ds), "quality": {"score": ds.quality_score, "detail": ds.quality_detail},
            "dictionary": ds.fields, "upstream": ds.upstream, "transformations": ds.transformations, "impact": core.impact(ctx, ds),
            "rules": [{"id": str(r.pk), "number": r.number, "title": r.title, "dimension": r.get_dimension_display(), "passed": r.last_passed,
                       "detail": r.last_detail, "critical": r.critical} for r in ds.quality_rules.all()],
            "issues": [{"id": str(i.pk), "number": i.number, "title": i.title, "severity": i.severity, "status": i.get_status_display()}
                       for i in ds.quality_issues.exclude(status="closed")],
            "certified_by": _n(ds.certified_by), "certified_at": ds.certified_at}


DATASETS = Kind(
    "datasets", "Data catalog", Dataset, "analytics.catalog.view", "analytics.catalog.manage", series="bi_dataset",
    desc="Every governed analytical asset with its owner, steward, grain, sensitivity, refresh expectation, data dictionary, lineage and certification. "
         "The source module stays the owner of the facts.",
    fields=[F("title", "Title", required=True, half=False), F("code", "Code", required=True, hint="Short unique key, e.g. platform-transactions"),
            F("kind", "Asset type", "select", options=ch(Dataset, "kind")), DOMAIN, F("source_module", "Source module (owner of the facts)", required=True),
            F("description", "Description", "textarea", half=False), USERF("owner_id", "Owner"), USERF("steward_id", "Data steward"),
            F("grain", "Grain (one row = …)"), SENS, F("read_permission", "Row-level permission in the source"),
            F("refresh_mode", "Refresh", "select", options=ch(Dataset, "refresh_mode")), F("refresh_minutes", "Expected refresh interval (minutes)", "int"),
            F("upstream", "Upstream sources (lineage)", "list", half=False), F("transformations", "Transformation steps (lineage)", "list", half=False),
            F("fields", "Data dictionary", "json", half=False, hint='[{"name":"gross","label":"Gross value","type":"money","definition":"…","sensitivity":"internal"}]'),
            F("sla", "Freshness / availability SLA"), F("retention", "Retention"), F("tags", "Tags", "list")],
    columns=[("domain", "Domain", lambda x: x.get_domain_display()), ("source", "Source", lambda x: x.source_module),
             ("cert", "Certification", lambda x: x.get_certification_display()), ("q", "Quality", lambda x: str(x.quality_score) if x.quality_score is not None else "—"),
             ("fresh", "Freshness", lambda x: core.freshness(x)["label"]), ("owner", "Owner", lambda x: _n(x.owner)), ("sens", "Sensitivity", lambda x: x.get_sensitivity_display())],
    statuses={"active": ["deprecated"], "deprecated": ["active", "retired"]}, reason_on=("deprecated", "retired"), guard=_ds_guard, visible=_restricted,
    detail=_ds_detail, filters=("domain", "status", "sensitivity", "refresh_mode"), search=("title", "code", "description", "source_module"),
    related=("owner", "steward"), ordering=("domain", "title"), event=_ev)


# =====================================================================================================================
# KPIs
# =====================================================================================================================
def _kpi_defaults(ctx, request, data):
    k = str(data.get("metric_key") or "")
    return {"domain": data.get("domain") or semantic.DOMAIN_OF.get(k, "platform")}


def _kpi_created(ctx, request, k, data):
    if k.variant_of_id and not k.variant_purpose.strip():
        raise DomainError("Say why this variant exists alongside the standard KPI.", code="validation_error", details={"variant_purpose": ["Required."]})
    if k.metric_key in semantic.measures():
        m = semantic.measure(k.metric_key)
        if not k.unit or k.unit == "count":
            k.unit = "money" if m.fmt == "money" else k.unit
        k.save(update_fields=["unit", "updated_at"])
    dup = KPI.objects.filter(organization=k.organization, metric_key=k.metric_key, variant_of__isnull=True).exclude(pk=k.pk)
    if dup.exists() and not k.variant_of_id:
        raise DomainError(f"{dup.first().number} already defines this calculation. Create an approved variant of it instead of a duplicate.",
                          code="duplicate_kpi", status_code=409)


def _kpi_edited(ctx, request, k, data, changed):
    if changed and k.status == "under_review" and k.approval_id:
        raise DomainError("The KPI is out for approval; withdraw it before changing the definition.", code="locked", status_code=409)


def _kpi_detail(ctx, k):
    per = semantic.period("last_30_days")
    card = core.kpi_card(ctx, k, per)
    return {"definition": core.kpi_definition(k), "value": card, "history": core.history(k) if semantic.snapshotable(k.metric_key) else [],
            "versions": [{"version": v.version, "summary": v.change_summary, "reason": v.reason, "approved_by": _n(v.approved_by), "effective_from": v.effective_from,
                          "snapshot": v.snapshot, "at": v.created_at} for v in k.versions.select_related("approved_by")],
            "lineage": core.lineage_for_kpi(ctx, k), "impact": core.impact(ctx, k), "measure": semantic.describe(k.metric_key) if k.metric_key in semantic.measures() else None,
            "variants": [{"id": str(v.pk), "label": NUMT(v), "purpose": v.variant_purpose, "status": v.get_status_display()} for v in k.variants.all()],
            "approval": {"id": str(k.approval_id), "status": k.approval.status, "reference": k.approval.reference} if k.approval_id else None,
            "reconciliations": [{"period": r.period_start, "source": r.source_total, "analytics": r.analytical_total, "difference": r.difference, "status": r.status,
                                 "explanation": r.explanation} for r in k.reconciliations.all()[:6]],
            "can_submit": ctx.has("analytics.kpi.manage") and k.status == "under_review" and not k.approval_id,
            "can_revise": ctx.has("analytics.kpi.manage") and k.status in ("approved", "certified")}


KPIS = Kind(
    "kpis", "KPI center", KPI, "analytics.kpi.view", "analytics.kpi.manage", series="bi_kpi",
    desc="One governed definition per business metric — definition, formula, owners, grain, time basis, targets and thresholds — pointing at the single "
         "calculation every screen uses. Approved and certified definitions change only through a new version.",
    fields=[F("title", "KPI", required=True, half=False), F("code", "Code", required=True, edit=False), METRIC,
            F("definition", "Business definition", "textarea", required=True, half=False), F("formula", "Formula (business language)", "textarea", required=True, half=False),
            F("purpose", "Why we track it", "textarea", half=False), DSF, DOMAIN, USERF("business_owner_id", "Business owner"), USERF("data_owner_id", "Data owner"),
            USERF("analytics_owner_id", "Analytics owner"), F("grain", "Grain"), F("dimensions", "Allowed dimensions", "list"),
            F("time_basis", "Time basis", "select", options=ch(KPI, "time_basis")), F("unit", "Unit", "select", options=KPI.UNITS), F("currency", "Currency", max=3),
            F("direction", "Direction", "select", options=ch(KPI, "direction")), F("target", "Target", "number"), F("warn_threshold", "Warning threshold", "number"),
            F("critical_threshold", "Critical threshold", "number"), F("refresh", "Refresh", "select", options=ch(KPI, "refresh")), SENS,
            F("variant_of_id", "Approved variant of", "fk", options=lambda ctx: core.kpis_q(ctx).filter(variant_of__isnull=True), label_of=NUMT),
            F("variant_purpose", "Variant purpose", half=False), F("change_reason", "Reason for this version", half=False)],
    columns=[("domain", "Domain", lambda x: x.get_domain_display()), ("ver", "Version", lambda x: f"v{x.version}"),
             ("owner", "Business owner", lambda x: _n(x.business_owner)), ("target", "Target", lambda x: str(x.target) if x.target is not None else "—"),
             ("source", "Source", lambda x: semantic.measures()[x.metric_key].source if x.metric_key in semantic.measures() else "—"),
             ("variant", "Variant of", lambda x: x.variant_of.number if x.variant_of_id else "")],
    statuses={"draft": ["under_review", "retired"], "under_review": ["draft"], "approved": ["certified", "deprecated"], "certified": ["deprecated"],
              "deprecated": ["certified", "retired"]},
    status_perm={"certified": "analytics.kpi.approve", "deprecated": "analytics.kpi.approve", "retired": "analytics.kpi.approve"},
    reason_on=("deprecated", "retired"), guard=core.kpi_guard, after=core.kpi_after, can_edit=lambda ctx, k: core.kpi_editable(ctx, k), visible=_restricted,
    defaults=_kpi_defaults, on_create=_kpi_created, on_edit=_kpi_edited, detail=_kpi_detail, filters=("domain", "status", "sensitivity"),
    search=("title", "code", "definition"), related=("business_owner", "dataset", "variant_of", "approval"), ordering=("domain", "title"), event=_ev)


# =====================================================================================================================
# DASHBOARDS, REPORTS, SCHEDULES, ANALYSES
# =====================================================================================================================
def _dash_defaults(ctx, request, data):
    return {"owner": request.user}


def _dash_guard(ctx, request, d, to, data):
    if to == "certified":
        bad = [k.number for k in d.kpis.all() if k.status != "certified"]
        if bad:
            raise DomainError(f"A certified dashboard may only show certified KPIs: {', '.join(bad)}.", code="uncertified_kpi", status_code=409)
    if to == "published" and d.visibility == "workspace" and not d.workspace_id:
        raise DomainError("Choose the workspace the dashboard is shared with.", code="validation_error", details={"workspace_id": ["Required."]})


def _dash_can_edit(ctx, d):
    return d.owner_id == ctx.user.pk or (ctx.has("analytics.dashboard.edit") and d.visibility != "personal")


def _dash_edited(ctx, request, d, data, changed):
    if changed and d.status in ("published", "certified"):
        d.version += 1
        if d.status == "certified" and any(k in changed for k in ("kpis", "layout")):
            d.status = "published"  # a changed certified dashboard needs re-certification
        d.save(update_fields=["version", "status", "updated_at"])


DASHBOARDS = Kind(
    "dashboards", "Dashboards", Dashboard, "analytics.dashboard.view", "analytics.dashboard.create", series="bi_dashboard",
    desc="Dashboards are built only from governed KPIs. Values are calculated for each viewer, so the same dashboard shows each person only what they "
         "may see. Certified dashboards may only show certified KPIs.",
    fields=[F("title", "Dashboard", required=True, half=False), DOMAIN, F("description", "Description", "textarea", half=False),
            F("visibility", "Shared with", "select", options=ch(Dashboard, "visibility")), WS, _kpi_multi("kpis", "KPIs"),
            F("layout", "Layout", "json", half=False, hint='[{"kpi":"gtv","viz":"line"},{"kpi":"orders","viz":"card"}] — by KPI code'), F("tags", "Tags", "list")],
    columns=[("domain", "Domain", lambda x: x.get_domain_display()), ("vis", "Shared with", lambda x: x.get_visibility_display()),
             ("kpis", "KPIs", lambda x: x.kpis.count()), ("owner", "Owner", lambda x: _n(x.owner)), ("ver", "Version", lambda x: f"v{x.version}")],
    statuses={"draft": ["published"], "published": ["certified", "deprecated", "draft"], "certified": ["published", "deprecated"], "deprecated": ["published"]},
    status_perm={"certified": "analytics.kpi.approve", "published": "analytics.dashboard.edit"}, reason_on=("deprecated",), guard=_dash_guard,
    visible=lambda ctx, qs: core.dashboards_q(ctx, qs), can_edit=_dash_can_edit, defaults=_dash_defaults, on_edit=_dash_edited,
    filters=("domain", "status", "visibility"), search=("title", "description"), related=("owner", "workspace"), ordering=("domain", "title"), event=_ev,
    create_perm="analytics.dashboard.create")


def _report_detail(ctx, r):
    return {"approval": {"id": str(r.approval_id), "status": r.approval.status, "reference": r.approval.reference} if r.approval_id else None,
            "runs": [{"at": x.created_at, "period": x.period_label, "version": x.report_version, "recipients": x.recipients_count, "withheld": x.withheld,
                      "by": _n(x.run_by) or "Schedule"} for x in r.runs.select_related("run_by")[:10]],
            "schedules": [{"id": str(s.pk), "frequency": s.get_frequency_display(), "next": s.next_run_at, "active": s.active,
                           "recipients": s.recipients.count()} for s in r.schedules.all()],
            "can_submit": ctx.has("analytics.report.create") and r.kind in ("management", "regulatory") and r.status == "in_review",
            "uncertified": [k.number for k in r.kpis.all() if k.status != "certified"]}


def _report_edited(ctx, request, r, data, changed):
    if changed and r.status in ("published", "approved"):
        r.version += 1
        if r.kind in ("management", "regulatory"):
            r.status = "in_review"  # an approved official report changes only through review and approval again
        r.save(update_fields=["version", "status", "updated_at"])


REPORTS = Kind(
    "reports", "Reports", Report, "analytics.report.view", "analytics.report.create", series="bi_report",
    desc="Standard, operational, management and regulatory reports. Management and regulatory reports go through approval and use certified KPIs only.",
    fields=[F("title", "Report", required=True, half=False), F("kind", "Type", "select", required=True, options=ch(Report, "kind")), DOMAIN,
            F("description", "Purpose", "textarea", half=False), _kpi_multi("kpis", "KPIs"),
            F("sections", "Sections", "json", half=False, hint='[{"title":"Revenue","narrative":"…","kpis":["click-revenue"]}] — by KPI code'),
            F("period", "Default period", "select", options=PERIODS), USERF("owner_id", "Owner"), F("change_note", "What changed in this version", half=False)],
    columns=[("kind", "Type", lambda x: x.get_kind_display()), ("domain", "Domain", lambda x: x.get_domain_display()), ("ver", "Version", lambda x: f"v{x.version}"),
             ("owner", "Owner", lambda x: _n(x.owner)), ("eff", "Effective", lambda x: x.effective_from.isoformat() if x.effective_from else None)],
    statuses={"draft": ["in_review"], "in_review": ["draft", "published"], "approved": ["published"], "published": ["retired"], "retired": ["draft"]},
    status_perm={"published": "analytics.report.create"}, reason_on=("retired",), guard=core.report_guard, after=core.report_after,
    on_edit=_report_edited, detail=_report_detail, filters=("kind", "domain", "status"), search=("title", "description"), related=("owner", "approval"),
    ordering=("title",), event=_ev)


def _sched_defaults(ctx, request, data):
    return {"owner": request.user, "next_run_at": core.next_run(str(data.get("frequency") or "weekly"))}


def _sched_guard_create(ctx, request, s, data):
    if s.report.status not in ("published", "approved"):
        raise DomainError("Only published reports can be scheduled.", code="invalid_state", status_code=409)


SCHEDULES = Kind(
    "schedules", "Report schedules", ReportSchedule, "analytics.report.view", "analytics.report.create", number_field="id", title_field="report",
    desc="Scheduled delivery sends a link, never the data: each recipient sees the report with their own access, and anyone who lost access is skipped.",
    fields=[F("report_id", "Report", "fk", required=True, edit=False, options=lambda ctx: Report.objects.filter(organization=ctx.organization,
                                                                                                                 status__in=["published", "approved"]), label_of=NUMT),
            F("frequency", "Frequency", "select", required=True, options=ch(ReportSchedule, "frequency")),
            F("delivery", "Delivery", "select", options=ch(ReportSchedule, "delivery")),
            F("recipients", "Recipients", "multiselect", half=False, options=lambda ctx: [(str(a.user_id), a.user.full_name or a.user.email) for a in __import__(
                "apps.access.models", fromlist=["OSAccount"]).OSAccount.objects.filter(organization=ctx.organization).select_related("user")[:500]]),
            F("active", "Active", "checkbox")],
    columns=[("report", "Report", lambda x: x.report.title), ("freq", "Frequency", lambda x: x.get_frequency_display()),
             ("next", "Next run", lambda x: x.next_run_at.isoformat() if x.next_run_at else None), ("rcp", "Recipients", lambda x: x.recipients.count()),
             ("active", "Active", lambda x: "Yes" if x.active else "Paused")],
    defaults=_sched_defaults, on_create=_sched_guard_create, filters=("frequency",), search=("report__title",), related=("report",),
    ordering=("next_run_at",), event=_ev)


ANALYSES = Kind(
    "analyses", "Saved analyses", SavedAnalysis, "analytics.explore.view", "analytics.explore.view", series="bi_analysis",
    desc="Self-service analyses and bookmarks over governed metrics. Personal unless shared; shared analyses are recalculated for each viewer.",
    fields=[F("title", "Title", required=True, half=False), F("kind", "Type", "select", options=ch(SavedAnalysis, "kind")),
            F("metrics", "Metrics", "multiselect", required=True, half=False, options=lambda ctx: [(k, lbl) for k, lbl in semantic.options(ctx) if semantic.can_see(ctx, k)]),
            F("period", "Period", "select", options=PERIODS), F("compare", "Compare with", "select", options=ch(SavedAnalysis, "compare")),
            F("breakdown", "Breakdown", "select", options=ch(SavedAnalysis, "breakdown")), F("viz", "Visualization", "select", options=ch(SavedAnalysis, "viz")),
            F("shared", "Share", "checkbox"), WS, F("notes", "Notes", "textarea", half=False)],
    columns=[("kind", "Type", lambda x: x.get_kind_display()), ("m", "Metrics", lambda x: len(x.metrics or [])), ("period", "Period", lambda x: x.period),
             ("owner", "Owner", lambda x: _n(x.owner)), ("shared", "Shared", lambda x: "Yes" if x.shared else "Personal")],
    visible=lambda ctx, qs: core.analyses_q(ctx, qs), can_edit=lambda ctx, a: a.owner_id == ctx.user.pk, defaults=lambda ctx, r, d: {"owner": r.user},
    filters=("kind",), search=("title", "notes"), related=("owner",), ordering=("-updated_at",), event=_ev)


# =====================================================================================================================
# QUALITY
# =====================================================================================================================
RULES = Kind(
    "rules", "Data quality rules", QualityRule, "analytics.quality.view", "analytics.quality.manage", series="bi_rule",
    desc="Rules check counts in the source records (nothing is copied). A failing rule raises an issue with an owner; a resolved issue closes only "
         "when the retest passes. A failing critical rule caps the dataset's score so it can never show green.",
    fields=[F("dataset_id", "Dataset", "fk", required=True, options=lambda ctx: core.datasets_q(ctx), label_of=NUMT), F("title", "Rule", required=True, half=False),
            F("dimension", "Quality dimension", "select", required=True, options=ch(QualityRule, "dimension")),
            F("check_type", "Check", "select", required=True, options=ch(QualityRule, "check_type")),
            F("model", "Source model (app.Model)", hint="e.g. finance.TransactionBreakdown — blank for freshness"), F("field", "Field"),
            F("value", "Minimum / allowed values"), F("severity", "Severity", "select", options=SEVERITY), F("critical", "Critical rule", "checkbox"),
            F("tolerance_pct", "Tolerance %", "number"), USERF("owner_id", "Owner"), F("active", "Active", "checkbox")],
    columns=[("ds", "Dataset", lambda x: x.dataset.title), ("dim", "Dimension", lambda x: x.get_dimension_display()),
             ("res", "Last result", lambda x: "Never run" if x.last_passed is None else ("Pass" if x.last_passed else "Fail")),
             ("detail", "Detail", lambda x: x.last_detail), ("crit", "Critical", lambda x: "Yes" if x.critical else "")],
    filters=("dimension", "check_type", "dataset_id"), search=("title", "model", "field"), related=("dataset", "owner"), ordering=("dataset__title", "title"),
    visible=lambda ctx, qs: qs.filter(dataset__in=core.datasets_q(ctx)), event=_ev)


def _issue_guard(ctx, request, i, to, data):
    if to == "resolved":
        if not (data.get("resolution") or i.resolution).strip():
            raise DomainError("Describe the resolution.", code="validation_error", details={"resolution": ["Required."]})
        i.resolution = (data.get("resolution") or i.resolution)[:2000]
        i.resolved_at = timezone.now()


ISSUES = Kind(
    "issues", "Data quality issues", QualityIssue, "analytics.quality.view", "analytics.quality.manage", series="bi_issue",
    desc="Rule → failure → issue → owner → resolution → retest. Closing happens automatically when the retest passes.",
    fields=[F("title", "Issue", required=True, half=False), F("dataset_id", "Dataset", "fk", required=True, edit=False, options=lambda ctx: core.datasets_q(ctx),
                                                                   label_of=NUMT),
            F("severity", "Severity", "select", options=SEVERITY), USERF("owner_id", "Owner"), F("impact", "Business impact", "textarea", half=False),
            F("resolution", "Resolution", "textarea", half=False)],
    columns=[("ds", "Dataset", lambda x: x.dataset.title), ("sev", "Severity", lambda x: x.get_severity_display()), ("failed", "Failed records", lambda x: x.failed_records),
             ("owner", "Owner", lambda x: _n(x.owner)), ("det", "Detected", lambda x: x.detected_at.date().isoformat())],
    statuses={"open": ["investigating", "resolved"], "investigating": ["resolved", "open"], "resolved": ["investigating"]},
    guard=_issue_guard, defaults=lambda ctx, r, d: {"detected_at": timezone.now()}, filters=("status", "severity", "dataset_id"),
    search=("title", "impact"), related=("dataset", "owner", "rule"), ordering=("status", "-detected_at"),
    visible=lambda ctx, qs: qs.filter(dataset__in=core.datasets_q(ctx)), event=_ev)


# =====================================================================================================================
# ALERTS, FORECASTS, SCENARIOS
# =====================================================================================================================
def _alert_created(ctx, request, a, data):
    if not semantic.can_see(ctx, a.kpi.metric_key):
        raise DomainError("You can't alert on a KPI you can't see.", code="forbidden", status_code=403)


def _alert_visible(ctx, qs):
    if ctx.has("analytics.kpi.manage"):
        return qs.filter(kpi__in=core.kpis_q(ctx))
    return qs.filter(Q(owner=ctx.user) | Q(subscribers=ctx.user)).distinct()


ALERTS = Kind(
    "alerts", "Metric alerts", MetricAlert, "analytics.kpi.view", "analytics.kpi.view", series="bi_alert",
    desc="Threshold and change alerts on governed KPIs with owner, severity, frequency, escalation, cooldown and suppression. Evaluated with the "
         "owner's access; subscribers are told only if they may see the KPI.",
    fields=[F("title", "Alert", required=True, half=False), KPIF, F("condition", "Condition", "select", required=True, options=ch(MetricAlert, "condition")),
            F("threshold", "Threshold", "number", required=True), F("period", "Period evaluated", "select", options=PERIODS),
            F("severity", "Severity", "select", options=SEVERITY), F("frequency", "Check", "select", options=ch(MetricAlert, "frequency")),
            F("subscribers", "Also notify", "multiselect", half=False, options=lambda ctx: [(str(a.user_id), a.user.full_name or a.user.email) for a in __import__(
                "apps.access.models", fromlist=["OSAccount"]).OSAccount.objects.filter(organization=ctx.organization).select_related("user")[:500]]),
            USERF("escalate_to_id", "Escalate to"), F("escalate_after_hours", "Escalate after (hours)", "int"), F("cooldown_hours", "Cooldown (hours)", "int"),
            F("suppress_until", "Suppress until", "datetime"), F("suppress_reason", "Suppression reason", half=False), F("active", "Active", "checkbox")],
    columns=[("kpi", "KPI", lambda x: x.kpi.title), ("cond", "Condition", lambda x: f"{x.get_condition_display()} {x.threshold}"),
             ("state", "State", lambda x: x.get_state_display()), ("last", "Last value", lambda x: x.last_value or "—"),
             ("sev", "Severity", lambda x: x.get_severity_display()), ("owner", "Owner", lambda x: _n(x.owner))],
    visible=_alert_visible, can_edit=lambda ctx, a: a.owner_id == ctx.user.pk or ctx.has("analytics.kpi.manage"),
    defaults=lambda ctx, r, d: {"owner": r.user, "cooldown_hours": core.settings_for(ctx.organization).alert_default_cooldown_hours}, on_create=_alert_created,
    filters=("state", "severity"), search=("title", "kpi__title"), related=("kpi", "owner"), ordering=("title",), event=_ev, number_field="number")


def _fc_detail(ctx, f):
    return {"label": core.FORECAST_LABEL, "method": f.get_method_display(), "inputs": f.inputs, "values": f.values, "accuracy": f.accuracy,
            "confidence": f.get_confidence_display(), "assumptions": f.assumptions, "refreshed": f.last_refreshed_at, "version": f.version}


FORECASTS = Kind(
    "forecasts", "Forecasts", Forecast, "analytics.forecast.view", "analytics.forecast.manage", series="bi_forecast",
    desc="Forecasts of governed KPIs — always labelled as forecasts, with method, inputs, assumptions, confidence interval, version and measured accuracy.",
    fields=[F("title", "Forecast", required=True, half=False), KPIF, F("method", "Method", "select", options=ch(Forecast, "method")),
            F("history_periods", "Months of history", "int"), F("horizon", "Months ahead", "int"), F("assumptions", "Assumptions", "textarea", half=False),
            USERF("owner_id", "Owner")],
    columns=[("kpi", "KPI", lambda x: x.kpi.title), ("method", "Method", lambda x: x.get_method_display()), ("conf", "Confidence", lambda x: x.get_confidence_display()),
             ("mape", "Error (MAPE)", lambda x: f"{x.accuracy.get('mape')}%" if (x.accuracy or {}).get("mape") is not None else "—"), ("ver", "Version", lambda x: f"v{x.version}")],
    statuses={"draft": ["published"], "published": ["superseded"]}, detail=_fc_detail,
    visible=lambda ctx, qs: qs.filter(kpi__in=core.kpis_q(ctx)).filter(kpi__metric_key__in=[k for k in semantic.measures() if semantic.can_see(ctx, k)]),
    filters=("status", "method"), search=("title", "kpi__title"), related=("kpi", "owner"), event=_ev)


SCENARIOS = Kind(
    "scenarios", "Scenarios (what-if)", Scenario, "analytics.forecast.view", "analytics.forecast.manage", series="bi_scenario",
    desc="What-if scenarios apply driver changes to a copy of the baseline. They never change operational records.",
    fields=[F("title", "Scenario", required=True, half=False), F("kind", "Type", "select", options=ch(Scenario, "kind")),
            F("description", "Description", "textarea", half=False), F("period", "Baseline period", "select", options=PERIODS),
            F("drivers", "Drivers", "json", half=False, hint='[{"kpi":"orders","change_pct":10},{"kpi":"gateway-costs","change_pct":5}] — by KPI code'),
            F("assumptions", "Assumptions", "textarea", half=False)],
    columns=[("kind", "Type", lambda x: x.get_kind_display()), ("drivers", "Drivers", lambda x: len(x.drivers or [])), ("owner", "Owner", lambda x: _n(x.owner)),
             ("computed", "Computed", lambda x: x.computed_at.isoformat() if x.computed_at else "Not yet")],
    statuses={"draft": ["reviewed", "archived"], "reviewed": ["archived", "draft"], "archived": ["draft"]},
    defaults=lambda ctx, r, d: {"owner": r.user}, detail=lambda ctx, s: {"results": s.results, "note": "Scenario figures are hypothetical — not forecasts, not actuals."},
    filters=("kind", "status"), search=("title", "description"), related=("owner",), event=_ev)


# =====================================================================================================================
# INSIGHTS, DECISIONS, WORKSPACES
# =====================================================================================================================
def _ins_guard(ctx, request, i, to, data):
    if to == "acknowledged":
        i.acknowledged_by, i.acknowledged_at = request.user, timezone.now()
    if to in ("resolved", "dismissed") and not (data.get("resolution") or data.get("reason") or i.resolution).strip():
        raise DomainError("Record the outcome.", code="validation_error", details={"resolution": ["Required."]})
    if to in ("resolved", "dismissed"):
        i.resolution = (data.get("resolution") or data.get("reason") or i.resolution)[:2000]
    if to == "actioned" and not (data.get("related_action") or i.related_action).strip():
        raise DomainError("Link the task, project or workflow that carries the action.", code="validation_error", details={"related_action": ["Required."]})
    if to == "actioned":
        i.related_action = (data.get("related_action") or i.related_action)[:300]


def _ins_detail(ctx, i):
    return {"evidence": i.evidence, "inference": i.inference, "recommendation": i.recommendation, "source": i.get_source_display(),
            "labels": {"evidence": "Observed facts", "inference": "Inference (not proof)", "recommendation": "Recommendation — never executed automatically"},
            "decisions": [{"number": d.number, "title": d.title, "on": d.decided_on} for d in i.decisions.all()],
            "acknowledged": {"by": _n(i.acknowledged_by), "at": i.acknowledged_at} if i.acknowledged_at else None}


INSIGHTS = Kind(
    "insights", "Insights", Insight, "analytics.insight.view", "analytics.insight.manage", series="bi_insight",
    desc="Insight → review → decision → action → outcome. Evidence, inference and recommendation are kept apart; AI-generated text is labelled.",
    fields=[F("title", "Insight", required=True, half=False), F("category", "Category", "select", required=True, options=ch(Insight, "category")),
            F("severity", "Severity", "select", options=SEVERITY), F("module", "Affected module"), F("entity", "Affected entity"),
            F("kpi_id", "KPI", "fk", options=_kpi_opts, label_of=NUMT), F("summary", "Summary", "textarea", required=True, half=False),
            F("inference", "Inference (labelled)", "textarea", half=False), F("recommendation", "Recommendation", "textarea", half=False),
            F("confidence", "Confidence", "select", options=ch(Insight, "confidence")), USERF("owner_id", "Owner"),
            F("related_action", "Related task / project / workflow", half=False), F("resolution", "Outcome", "textarea", half=False)],
    columns=[("cat", "Category", lambda x: x.get_category_display()), ("sev", "Severity", lambda x: x.get_severity_display()), ("src", "Source", lambda x: x.get_source_display()),
             ("owner", "Owner", lambda x: _n(x.owner)), ("at", "Detected", lambda x: x.detected_at.date().isoformat())],
    statuses={"new": ["acknowledged", "dismissed"], "acknowledged": ["in_review", "actioned", "dismissed"], "in_review": ["actioned", "dismissed"],
              "actioned": ["resolved"], "dismissed": ["new"], "resolved": []},
    guard=_ins_guard, visible=lambda ctx, qs: core.insights_q(ctx, qs), detail=_ins_detail,
    defaults=lambda ctx, r, d: {"source": "analyst", "detected_at": timezone.now(), "metric_key": (KPI.objects.filter(pk=d.get("kpi_id")).values_list(
        "metric_key", flat=True).first() or "") if d.get("kpi_id") else ""},
    filters=("status", "category", "severity"), search=("title", "summary", "entity"), related=("owner", "kpi"), ordering=("status", "-detected_at"), event=_ev)


def _decision_guard(ctx, request, d, to, data):
    if to == "reviewed":
        d.actual_outcome = (data.get("actual_outcome") or d.actual_outcome).strip()[:5000]
        if not d.actual_outcome:
            raise DomainError("Record the actual outcome first.", code="validation_error", details={"actual_outcome": ["Required."]})


DECISIONS = Kind(
    "decisions", "Decision log", DecisionLog, "analytics.insight.view", "analytics.insight.manage", series="bi_decision",
    desc="Important decisions with the data and assumptions they relied on, who decided, the expected outcome and — at review — the actual outcome.",
    fields=[F("title", "Decision", required=True, half=False), F("decision", "What was decided", "textarea", required=True, half=False),
            F("data_used", "Data used", "textarea", half=False), F("assumptions", "Assumptions", "textarea", half=False), USERF("decision_maker_id", "Decision maker"),
            F("decided_on", "Decided on", "date", required=True), F("expected_outcome", "Expected outcome", "textarea", half=False),
            F("review_on", "Review outcome on", "date"), F("actual_outcome", "Actual outcome", "textarea", half=False),
            F("insight_id", "From insight", "fk", options=lambda ctx: core.insights_q(ctx), label_of=NUMT), _kpi_multi("kpis", "KPIs")],
    columns=[("by", "Decided by", lambda x: _n(x.decision_maker)), ("on", "On", lambda x: x.decided_on.isoformat()),
             ("review", "Review", lambda x: x.review_on.isoformat() if x.review_on else None)],
    statuses={"recorded": ["reviewed"], "reviewed": []}, guard=_decision_guard,
    filters=("status",), search=("title", "decision"), related=("decision_maker",), ordering=("-decided_on",), event=_ev)


WORKSPACES = Kind(
    "workspaces", "Analytics workspaces", AnalyticsWorkspace, "analytics.workspace.view", "analytics.workspace.manage", number_field="name", title_field="name",
    desc="Enterprise, department, project and team workspaces. Sharing a dashboard or analysis with a workspace shares it with its members only.",
    fields=[F("name", "Workspace", required=True, half=False), F("kind", "Type", "select", options=ch(AnalyticsWorkspace, "kind")),
            F("department_id", "Department", "fk", options=lambda ctx: __import__("apps.organization.models", fromlist=["Department"]).Department.objects.filter(
                organization=ctx.organization), label_of=lambda d: d.name),
            F("description", "Description", "textarea", half=False), USERF("owner_id", "Owner"),
            F("members", "Members", "multiselect", half=False, options=lambda ctx: [(str(a.user_id), a.user.full_name or a.user.email) for a in __import__(
                "apps.access.models", fromlist=["OSAccount"]).OSAccount.objects.filter(organization=ctx.organization).select_related("user")[:500]])],
    columns=[("kind", "Type", lambda x: x.get_kind_display()), ("owner", "Owner", lambda x: _n(x.owner)), ("members", "Members", lambda x: x.members.count()),
             ("dash", "Dashboards", lambda x: x.dashboards.count())],
    statuses={"active": ["archived"], "archived": ["active"]}, filters=("kind", "status"), search=("name", "description"), related=("owner",),
    ordering=("name",), event=_ev)


REGISTRY = Registry("analytics", [DATASETS, KPIS, DASHBOARDS, REPORTS, SCHEDULES, ANALYSES, RULES, ISSUES, ALERTS, FORECASTS, SCENARIOS, INSIGHTS, DECISIONS,
                                  WORKSPACES], event_model=BEvent)

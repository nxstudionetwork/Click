"""Analytics API (/api/v1/os/analytics/*): command center, executive view, Click financial separation, KPI cards and
governance actions (submit, revise), dashboards and reports rendered for the reader, report approval and runs, the
self-service explorer (+ CSV export within limits), catalog certification, data quality runs, freshness, reconciliation,
alerts, forecasts, scenarios, insight detection, annotations, Ask Data and settings. Registers are served under r/<kind>."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.utils import timezone
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView, _csv

from . import core, semantic
from .models import Annotation, Reconciliation
from .regs import REGISTRY

P = "/analytics"
NAV = [
    ("overview", "Overview", [("home", "Command center", P, None), ("executive", "Executive overview", f"{P}/executive", "analytics.business.view"),
                              ("finance", "Click financials", f"{P}/financials", "finance.overview.view"), ("ask", "Ask Data", f"{P}/ask", "analytics.explore.view")]),
    ("metrics", "Metrics", [("kpis", "KPI center", f"{P}/kpis", "analytics.kpi.view"), ("measures", "Metric definitions", f"{P}/measures", "analytics.kpi.view"),
                            ("alerts", "Alerts", f"{P}/alerts", "analytics.kpi.view")]),
    ("consume", "Dashboards & reports", [("dashboards", "Dashboards", f"{P}/dashboards", "analytics.dashboard.view"),
                                         ("reports", "Reports", f"{P}/reports", "analytics.report.view"), ("schedules", "Schedules", f"{P}/schedules", "analytics.report.view"),
                                         ("explore", "Explore", f"{P}/explore", "analytics.explore.view"), ("analyses", "Saved analyses", f"{P}/analyses", "analytics.explore.view")]),
    ("plan", "Forecasting & planning", [("forecasts", "Forecasts", f"{P}/forecasts", "analytics.forecast.view"),
                                        ("scenarios", "Scenarios", f"{P}/scenarios", "analytics.forecast.view")]),
    ("insight", "Insights & decisions", [("insights", "Insights", f"{P}/insights", "analytics.insight.view"),
                                         ("decisions", "Decision log", f"{P}/decisions", "analytics.insight.view")]),
    ("trust", "Data trust", [("catalog", "Data catalog", f"{P}/catalog", "analytics.catalog.view"), ("quality", "Data quality", f"{P}/quality", "analytics.quality.view"),
                             ("issues", "Quality issues", f"{P}/issues", "analytics.quality.view"), ("freshness", "Freshness & reconciliation", f"{P}/freshness",
                                                                                                         "analytics.catalog.view")]),
    ("admin", "Administration", [("workspaces", "Workspaces", f"{P}/workspaces", "analytics.workspace.view"), ("settings", "Settings", f"{P}/settings",
                                                                                                         "analytics.settings.view")]),
]
FINANCE_KEYS = ["gmv", "click_revenue", "commission", "platform_fees", "partner_earnings", "gateway_costs", "click_discounts", "tax_collected", "refunds"]
SETTINGS_FIELDS = ("fiscal_year_start_month", "reporting_currency", "official_reporting_requires_certified", "export_row_limit",
                   "default_reconciliation_tolerance_pct", "snapshot_history_days", "alert_default_cooldown_hours")


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _n(u):
    return (u.full_name or u.email) if u else None


def qs(ctx, kind):
    k = REGISTRY.kind(kind)
    return REGISTRY.qs(ctx, k) if ctx.has(k.view) else k.model.objects.none()


def _get(ctx, kind, pk):
    return REGISTRY.get(ctx, REGISTRY.kind(kind), pk)


def _period(request):
    q = request.query_params
    return semantic.period(q.get("period") or "last_30_days", q.get("start"), q.get("end"))


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    """Analytics command center: certified KPIs the reader can see, attention items, trust status and recent activity."""

    def get(self, request):
        ctx = self.authz
        per = _period(request)
        out = {"period": per.as_dict(), "attention": []}
        if ctx.has("analytics.kpi.view"):
            ks = core.kpis_q(ctx).filter(status="certified").select_related("dataset", "business_owner", "data_owner", "analytics_owner")[:12]
            out["kpis"], out["hidden"] = core.cards(ctx, ks, per)
            alerts = qs(ctx, "alerts").filter(state="triggered")
            out["alerts"] = [{"id": str(a.pk), "number": a.number, "title": a.title, "kpi": a.kpi.title, "value": a.last_value, "severity": a.severity}
                             for a in alerts[:6]]
            if alerts.exists():
                out["attention"].append({"label": f"{alerts.count()} analytics alert(s) triggered", "link": f"{P}/alerts?state=triggered", "tone": "danger"})
            out["governance"] = {s: core.kpis_q(ctx).filter(status=s).count() for s in ("draft", "under_review", "approved", "certified", "deprecated")}
        if ctx.has("analytics.insight.view"):
            ins = qs(ctx, "insights").filter(status__in=["new", "acknowledged", "in_review"])
            out["insights"] = [{"id": str(i.pk), "number": i.number, "title": i.title, "category": i.get_category_display(), "severity": i.severity,
                                "source": i.get_source_display()} for i in ins[:6]]
        if ctx.has("analytics.quality.view"):
            iss = qs(ctx, "issues").exclude(status="closed")
            out["quality"] = {"open": iss.count(), "critical": iss.filter(severity="critical").count(),
                              "datasets": [{"id": str(d.pk), "title": d.title, "score": d.quality_score, "freshness": core.freshness(d)["label"],
                                            "status": core.freshness(d)["status"]} for d in core.datasets_q(ctx).exclude(status="retired")[:8]]}
            if out["quality"]["critical"]:
                out["attention"].append({"label": f"{out['quality']['critical']} critical data quality issue(s) — figures may be unreliable",
                                         "link": f"{P}/issues", "tone": "danger"})
        if ctx.has("analytics.catalog.view"):
            late = [d for d in core.datasets_q(ctx).filter(refresh_mode="scheduled") if core.freshness(d)["status"] in ("delayed", "failed", "never")]
            if late:
                out["attention"].append({"label": f"{len(late)} dataset(s) delayed or failed to refresh", "link": f"{P}/freshness", "tone": "warning"})
        if ctx.has("analytics.dashboard.view"):
            out["dashboards"] = [{"id": str(d.pk), "number": d.number, "title": d.title, "domain": d.get_domain_display(), "status": d.status}
                                 for d in core.dashboards_q(ctx).exclude(status__in=["draft", "deprecated"]).order_by("-updated_at")[:6]]
        if ctx.has("analytics.kpi.manage"):
            pend = core.kpis_q(ctx).filter(status="under_review")
            if pend.exists():
                out["attention"].append({"label": f"{pend.count()} KPI definition(s) under review", "link": f"{P}/kpis?status=under_review", "tone": "info"})
        return Response(out)


class ExecutiveView(FinView):
    """Executive overview: every governed measure the reader can see, grouped by domain. Hidden measures are simply absent."""

    def get(self, request):
        ctx = self.authz
        ctx.require("analytics.business.view")
        per = _period(request)
        keys = [k for k in semantic.measures() if semantic.can_see(ctx, k)]
        vals = {r["key"]: r for r in __import__("apps.workspace.pulse", fromlist=["compute"]).compute(ctx, keys, per)}
        groups: dict = {}
        for k, r in vals.items():
            groups.setdefault(semantic.DOMAIN_OF.get(k, "platform"), []).append(r)
        return Response({"period": per.as_dict(), "groups": [{"domain": d, "label": dict(__import__("apps.bi.models", fromlist=["DOMAINS"]).DOMAINS).get(d, d.title()),
                                                                "metrics": ms} for d, ms in sorted(groups.items())],
                         "note": "Each figure is calculated with your access. Finance is the accounting authority for money."})


class FinancialsView(FinView):
    """Click is a mediator: gross transaction value, Click revenue, commission, platform fees and partner earnings are
    distinct figures — never added together or substituted for each other."""

    def get(self, request):
        ctx = self.authz
        ctx.require("finance.overview.view")
        per = _period(request)
        keys = [k for k in FINANCE_KEYS if semantic.can_see(ctx, k)]
        rows = __import__("apps.workspace.pulse", fromlist=["compute"]).compute(ctx, keys, per)
        return Response({"period": per.as_dict(), "metrics": rows, "explanations": {
            "gmv": "Gross transaction value: what customers paid through Click for partner services. Most of it belongs to partners.",
            "click_revenue": "Click's own revenue: commission and fees Click earns. This is Click's top line, not GTV.",
            "commission": "Commission retained by Click on partner transactions.", "platform_fees": "Platform fees charged to partners.",
            "partner_earnings": "What partners earned — owed to partners, never Click revenue.", "gateway_costs": "Payment gateway costs borne by Click.",
            "click_discounts": "Discounts funded by Click.", "tax_collected": "Tax collected on transactions — a liability, not revenue.",
            "refunds": "Refunds issued to customers."},
            "note": "Finance remains the source of truth for accounting. Values here come from Finance's transaction breakdown."})


class MeasuresView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("analytics.kpi.view")
        out = []
        for k in semantic.measures():
            d = semantic.describe(k)
            d["visible"] = semantic.can_see(ctx, k)
            d["kpis"] = [{"id": str(x.pk), "number": x.number, "title": x.title, "status": x.status} for x in core.kpis_q(ctx).filter(metric_key=k)]
            out.append(d)
        return Response({"results": sorted(out, key=lambda x: (x["domain"], x["label"]))})


# ---------------------------------------------------------------------------------------------------------------------
# KPIs
# ---------------------------------------------------------------------------------------------------------------------
class KPICardView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        k = core.visible_kpi(ctx, pk)
        c = core.kpi_card(ctx, k, _period(request))
        if c is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        return Response({**c, "history": core.history(k) if semantic.snapshotable(k.metric_key) else []})


class KPIActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        k = _get(ctx, "kpis", pk)
        if action == "submit":
            ctx.require("analytics.kpi.manage")
            req = core.submit_kpi(request, ctx, k)
            return Response({"approval": str(req.pk), "reference": req.reference})
        if action == "revise":
            core.revise_kpi(request, ctx, k, str(request.data.get("reason") or ""))
            return Response(REGISTRY.row(ctx, REGISTRY.kind("kpis"), k))
        raise DomainError("Unknown action.", code="not_found", status_code=404)


# ---------------------------------------------------------------------------------------------------------------------
# Dashboards and reports (rendered for the reader)
# ---------------------------------------------------------------------------------------------------------------------
class DashboardDataView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        d = _get(ctx, "dashboards", pk)
        per = _period(request)
        kp = {k.code: k for k in core.kpis_q(ctx, d.kpis.all().select_related("dataset", "business_owner", "data_owner", "analytics_owner"))}
        layout = d.layout or [{"kpi": c, "viz": "card"} for c in kp]
        tiles, withheld = [], 0
        for t in layout:
            k = kp.get(str(t.get("kpi", "")))
            c = core.kpi_card(ctx, k, per) if k else None
            if c is None:
                withheld += 1
                continue
            tiles.append({**c, "viz": t.get("viz", "card")})
        notes = [{"body": a.body, "date": a.point_date, "by": _n(a.author), "at": a.created_at}
                 for a in Annotation.objects.filter(organization=ctx.organization, target_type="dashboard", target_id=str(d.pk)).select_related("author")[:30]]
        return Response({"id": str(d.pk), "number": d.number, "title": d.title, "description": d.description, "status": d.status, "version": d.version,
                         "certified": d.status == "certified", "period": per.as_dict(), "tiles": tiles, "withheld": withheld, "annotations": notes,
                         "owner": _n(d.owner), "can_edit": REGISTRY.kind("dashboards").can_edit(ctx, d) and ctx.has("analytics.dashboard.create")})


class ReportDataView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        r = _get(ctx, "reports", pk)
        if r.status not in ("published", "approved") and not ctx.has("analytics.report.create"):
            raise DomainError("Not found.", code="not_found", status_code=404)
        per = semantic.period(request.query_params.get("period") or r.period, request.query_params.get("start"), request.query_params.get("end"))
        data = core.report_data(ctx, r, per)
        if request.query_params.get("export") == "csv":
            ctx.require("analytics.report.export")
            rows = [{"section": s["title"], "kpi": c["title"], "code": c["code"], "value": c["value"], "previous": c["previous"], "change_pct": c["delta_pct"],
                     "target": c["target"], "period": data["period"], "kpi_version": c["version"], "certified": c["certified"], "freshness": c["freshness"]["label"]}
                    for s in data["sections"] for c in s["kpis"]]
            record(request, "analytics.report.exported", category="export", module="analytics", resource=r, new={"rows": len(rows), "period": data["period"]})
            return _csv(rows, f"{r.number}-{per.key}")
        return Response(data)


class ReportActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        r = _get(ctx, "reports", pk)
        if action == "submit":
            ctx.require("analytics.report.create")
            req = core.submit_report(request, ctx, r)
            return Response({"approval": str(req.pk), "reference": req.reference})
        if action == "run":
            ctx.require("analytics.report.create")
            if r.status not in ("published", "approved"):
                raise DomainError("Only published reports can be run.", code="invalid_state", status_code=409)
            run = core.run_report(r, None, by=request.user)
            record(request, "analytics.report.run", category="data", module="analytics", resource=r, new={"recipients": run.recipients_count})
            return Response({"recipients": run.recipients_count, "withheld": run.withheld})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


# ---------------------------------------------------------------------------------------------------------------------
# Self-service explorer
# ---------------------------------------------------------------------------------------------------------------------
class ExploreView(FinView):
    """Governed metrics only — no free-form formulas, no raw tables. Each metric is computed with the reader's access;
    asking for one they can't see is refused, not silently zeroed."""

    def _run(self, ctx, data):
        ctx.require("analytics.explore.view")
        keys = [str(k) for k in (data.get("metrics") or [])][:8]
        if not keys:
            raise DomainError("Pick at least one metric.", code="validation_error", details={"metrics": ["Required."]})
        denied = [k for k in keys if not semantic.can_see(ctx, k)]
        if denied:
            raise DomainError("You don't have access to one or more of these metrics.", code="forbidden", status_code=403)
        per = semantic.period(data.get("period") or "last_30_days", data.get("start"), data.get("end"))
        rows = __import__("apps.workspace.pulse", fromlist=["compute"]).compute(ctx, keys, per)
        compare = data.get("compare") or "previous"
        if compare == "target":
            tg = {k.metric_key: k.target for k in core.kpis_q(ctx).filter(metric_key__in=keys, status__in=["approved", "certified"])}
            for r in rows:
                r["target"] = tg.get(r["key"])
        return per, rows

    def post(self, request):
        ctx = self.authz
        per, rows = self._run(ctx, request.data)
        return Response({"period": per.as_dict(), "results": rows, "governed": True,
                         "note": "Only governed metrics can be explored; each is the same calculation used across Business OS."})


class ExploreExportView(ExploreView):
    """GET ?metrics=a,b&period=… — same rules as the explorer, plus export permission, the row limit and an audit record."""

    def get(self, request):
        ctx = self.authz
        ctx.require("analytics.explore.export")
        q = request.query_params
        per, rows = self._run(ctx, {"metrics": [m for m in (q.get("metrics") or "").split(",") if m], "period": q.get("period"), "start": q.get("start"),
                                    "end": q.get("end")})
        limit = core.settings_for(ctx.organization).export_row_limit
        out = []
        for r in rows:
            for p in r.get("series") or [{"t": per.label, "v": r["value"]}]:
                out.append({"metric": r["label"], "key": r["key"], "period": p["t"], "value": p["v"], "source": r["source"]})
        if len(out) > limit:
            raise DomainError(f"The export would have {len(out)} rows; the limit is {limit}. Narrow the period.", code="export_limit", status_code=409)
        record(request, "analytics.explore.exported", category="export", module="analytics", new={"metrics": [r["key"] for r in rows], "rows": len(out),
                                                                                                    "period": per.key})
        return _csv(out, f"analytics-{per.key}")


class AskView(FinView):
    def post(self, request):
        ctx = self.authz
        ctx.require("analytics.explore.view")
        q = str(request.data.get("question") or "")
        ans = core.ask(ctx, q)
        record(request, "analytics.ask", category="data", module="analytics", new={"question": q[:200], "kind": ans["kind"],
                                                                                  "metrics": [e["metric"] for e in ans.get("evidence", [])]})
        return Response({**ans, "question": q})


# ---------------------------------------------------------------------------------------------------------------------
# Trust: catalog, quality, freshness, reconciliation
# ---------------------------------------------------------------------------------------------------------------------
class DatasetActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        ds = _get(ctx, "datasets", pk)
        if action == "certify":
            ctx.require("analytics.catalog.certify")
            level = str(request.data.get("level") or "certified")
            if level not in ("trusted", "certified", "draft"):
                raise DomainError("Choose trusted, certified or draft.", code="validation_error")
            if level != "draft":
                missing = [x for x, okk in (("owner", ds.owner_id), ("steward", ds.steward_id), ("grain", ds.grain.strip()), ("data dictionary", ds.fields),
                                            ("description", ds.description.strip())) if not okk]
                if missing:
                    raise DomainError("Certification needs: " + ", ".join(missing) + ".", code="incomplete", status_code=409)
                crit = ds.quality_rules.filter(active=True, critical=True, last_passed=False)
                if level == "certified" and crit.exists():
                    raise DomainError("A critical quality rule is failing — fix it before certifying.", code="quality_failing", status_code=409)
            old = ds.certification
            ds.certification = level
            ds.certified_by, ds.certified_at = (request.user, timezone.now()) if level != "draft" else (None, None)
            ds.save(update_fields=["certification", "certified_by", "certified_at", "updated_at"])
            core.ev(ds, "certification", f"{old} → {level}", request.user, old, level)
            record(request, "analytics.dataset.certified", category="config", module="analytics", resource=ds, old={"level": old}, new={"level": level})
            return Response(REGISTRY.row(ctx, REGISTRY.kind("datasets"), ds))
        if action == "quality":
            ctx.require("analytics.quality.manage")
            res = core.run_quality(ctx.organization, ds)
            return Response(res)
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class QualityView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("analytics.quality.view")
        dss = core.datasets_q(ctx).exclude(status="retired")
        return Response({"datasets": [{"id": str(d.pk), "number": d.number, "title": d.title, "score": d.quality_score, "detail": d.quality_detail,
                                       "certification": d.get_certification_display(), "freshness": core.freshness(d)} for d in dss],
                         "issues": {s: qs(ctx, "issues").filter(status=s).count() for s in ("open", "investigating", "resolved")},
                         "can_run": ctx.has("analytics.quality.manage")})

    def post(self, request):
        ctx = self.authz
        ctx.require("analytics.quality.manage")
        res = core.run_quality(ctx.organization)
        record(request, "analytics.quality.run", category="data", module="analytics", new=res)
        return Response(res)


class FreshnessView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("analytics.catalog.view")
        recs = Reconciliation.objects.filter(organization=ctx.organization, kpi__in=core.kpis_q(ctx)).select_related("kpi")[:40]
        return Response({"datasets": [{"id": str(d.pk), "number": d.number, "title": d.title, "source": d.source_module, "mode": d.get_refresh_mode_display(),
                                       "freshness": core.freshness(d), "error": d.last_refresh_error} for d in core.datasets_q(ctx).exclude(status="retired")],
                         "reconciliations": [{"kpi": r.kpi.title, "source": r.source_label, "period": r.period_start, "source_total": r.source_total,
                                              "analytical_total": r.analytical_total, "difference": r.difference, "tolerance_pct": r.tolerance_pct,
                                              "status": r.get_status_display(), "explanation": r.explanation, "at": r.run_at} for r in recs
                                             if semantic.can_see(ctx, r.kpi.metric_key)]})


# ---------------------------------------------------------------------------------------------------------------------
# Alerts, forecasts, scenarios, insights, annotations
# ---------------------------------------------------------------------------------------------------------------------
class AlertActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        a = _get(ctx, "alerts", pk)
        if action == "evaluate":
            if not (a.owner_id == ctx.user.pk or ctx.has("analytics.kpi.manage")):
                raise DomainError("Only the owner can test this alert.", code="forbidden", status_code=403)
            return Response({"state": core.evaluate_alert(a, force=True), "value": a.last_value})
        if action == "suppress":
            if not (a.owner_id == ctx.user.pk or ctx.has("analytics.kpi.manage")):
                raise DomainError("Only the owner can suppress this alert.", code="forbidden", status_code=403)
            reason = str(request.data.get("reason") or "").strip()
            hours = int(request.data.get("hours") or 24)
            if not reason:
                raise DomainError("Give a reason.", code="validation_error", details={"reason": ["Required."]})
            a.suppress_until, a.suppress_reason, a.state = timezone.now() + timedelta(hours=min(max(hours, 1), 720)), reason[:300], "suppressed"
            a.save(update_fields=["suppress_until", "suppress_reason", "state", "updated_at"])
            record(request, "analytics.alert.suppressed", category="config", module="analytics", resource=a, new={"hours": hours, "reason": reason[:200]})
            return Response({"state": a.state, "until": a.suppress_until})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class ForecastActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        f = _get(ctx, "forecasts", pk)
        ctx.require("analytics.forecast.manage")
        if action == "refresh":
            if f.status == "published" and f.values:
                f.version += 1
            core.refresh_forecast(f, ctx)
            core.ev(f, "refreshed", f"v{f.version} refreshed", request.user)
            return Response({"values": f.values, "inputs": f.inputs, "accuracy": f.accuracy, "confidence": f.confidence, "label": core.FORECAST_LABEL})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class ScenarioActionView(FinView):
    def post(self, request, pk, action):
        ctx = self.authz
        s = _get(ctx, "scenarios", pk)
        ctx.require("analytics.forecast.manage")
        if action == "compute":
            core.compute_scenario(s, ctx)
            return Response({"results": s.results, "computed_at": s.computed_at, "note": "Hypothetical — no records were changed."})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class InsightDetectView(FinView):
    def post(self, request):
        ctx = self.authz
        ctx.require("analytics.insight.manage")
        n = core.detect_insights(ctx.organization)
        return Response({"created": n})


class AnnotationsView(FinView):
    TARGETS = {"dashboard": "dashboards", "kpi": "kpis", "insight": "insights", "report": "reports"}

    def _target(self, ctx, t, pk):
        if t not in self.TARGETS:
            raise DomainError("Unknown target.", code="validation_error")
        return _get(ctx, self.TARGETS[t], pk)

    def get(self, request):
        ctx = self.authz
        t, pk = request.query_params.get("target", ""), request.query_params.get("id", "")
        self._target(ctx, t, pk)
        return Response({"results": [{"id": str(a.pk), "body": a.body, "date": a.point_date, "by": _n(a.author), "at": a.created_at}
                                     for a in Annotation.objects.filter(organization=ctx.organization, target_type=t, target_id=pk).select_related("author")[:100]]})

    def post(self, request):
        ctx = self.authz
        t, pk = str(request.data.get("target", "")), str(request.data.get("id", ""))
        obj = self._target(ctx, t, pk)
        body = str(request.data.get("body") or "").strip()[:2000]
        if not body:
            raise DomainError("Write a comment.", code="validation_error", details={"body": ["Required."]})
        from django.utils.dateparse import parse_date

        a = Annotation.objects.create(organization=ctx.organization, target_type=t, target_id=str(obj.pk), body=body,
                                      point_date=parse_date(str(request.data.get("date") or "")[:10]) if request.data.get("date") else None, author=request.user)
        return Response({"id": str(a.pk)}, status=201)


# ---------------------------------------------------------------------------------------------------------------------
# Settings and jobs
# ---------------------------------------------------------------------------------------------------------------------
class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("analytics.settings.view")
        s = core.settings_for(ctx.organization)
        return Response({**{f: getattr(s, f) for f in SETTINGS_FIELDS}, "can_configure": ctx.has("analytics.settings.configure"),
                         "service_identity": core.SERVICE_NAME})

    def patch(self, request):
        ctx = self.authz
        ctx.require("analytics.settings.configure")
        s = core.settings_for(ctx.organization)
        old, d = {}, request.data
        for f in SETTINGS_FIELDS:
            if f not in d:
                continue
            v = d[f]
            try:
                if f == "fiscal_year_start_month":
                    v = int(v)
                    assert 1 <= v <= 12
                elif f == "reporting_currency":
                    v = str(v).upper()
                    assert len(v) == 3 and v.isalpha()
                elif f == "official_reporting_requires_certified":
                    v = v in (True, "true", 1, "1")
                elif f in ("export_row_limit", "snapshot_history_days", "alert_default_cooldown_hours"):
                    v = int(v)
                    assert 1 <= v <= {"export_row_limit": 100000, "snapshot_history_days": 3650, "alert_default_cooldown_hours": 720}[f]
                elif f == "default_reconciliation_tolerance_pct":
                    v = Decimal(str(v))
                    assert Decimal(0) <= v <= Decimal(50)
            except (AssertionError, ValueError, TypeError, InvalidOperation):
                raise DomainError("Invalid value.", code="validation_error", details={f: ["Invalid value."]})
            old[f] = str(getattr(s, f))
            setattr(s, f, v)
        s.save()
        record(request, "analytics.settings.updated", category="config", module="analytics", old=old, new={k: str(getattr(s, k)) for k in old})
        return self.get(request)


class JobsView(FinView):
    """Run the scheduled jobs now (refresh, quality, reconciliation, alerts, schedules, insights) — as the service identity."""

    def post(self, request):
        ctx = self.authz
        ctx.require("analytics.settings.configure")
        out = run_jobs(ctx.organization)
        record(request, "analytics.jobs.run", category="config", module="analytics", new={k: str(v)[:100] for k, v in out.items()})
        return Response(out)


def run_jobs(org) -> dict:
    return {"refresh": core.refresh(org), "quality": core.run_quality(org), "reconciliation": core.reconcile(org), "alerts": core.evaluate_alerts(org),
            "schedules": core.run_due_schedules(org), "insights": core.detect_insights(org)}

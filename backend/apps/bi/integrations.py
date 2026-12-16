"""Analytics in global search, Business AI and alerts.

Search and AI read through the same registers and semantic layer the screens use, so restricted assets, personal
dashboards and metric permissions apply unchanged. The AI tool answers from governed metrics only, shows the source and
definition, and never claims causation from a correlation.
"""

from decimal import Decimal

from django.db.models import Q

from apps.core.api.exceptions import DomainError
from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core
from .models import Dataset, MetricAlert, QualityIssue


def _qs(ctx, key):
    from .regs import REGISTRY

    try:
        return REGISTRY.qs(ctx, REGISTRY.kind(key))
    except DomainError:
        return None


def _provider(type_, label, key, perm, path, sub, fields=("title",)):
    def run(ctx, q, n):
        qs = _qs(ctx, key)
        if qs is None:
            return []
        cond = Q(number__iexact=q)
        for f in fields:
            cond |= Q(**{f"{f}__icontains": q})
        return [{"id": str(o.pk), "title": f"{o.number} · {o.title}", "subtitle": sub(o), "path": path(o)} for o in qs.filter(cond)[:n]]

    return search_mod.Provider(type_, label, perm, run)


for _p in (
    _provider("bi_kpi", "KPIs", "kpis", "analytics.kpi.view", lambda o: f"/analytics/kpis?open={o.pk}",
              lambda o: f"KPI · {o.get_status_display()} · v{o.version}", ("title", "code", "definition")),
    _provider("bi_dashboard", "Dashboards", "dashboards", "analytics.dashboard.view", lambda o: f"/analytics/dashboards/{o.pk}",
              lambda o: f"Dashboard · {o.get_domain_display()}"),
    _provider("bi_report", "Reports", "reports", "analytics.report.view", lambda o: f"/analytics/reports/{o.pk}",
              lambda o: f"Report · {o.get_kind_display()} · {o.get_status_display()}"),
    _provider("bi_dataset", "Datasets", "datasets", "analytics.catalog.view", lambda o: f"/analytics/catalog?open={o.pk}",
              lambda o: f"Dataset · {o.get_certification_display()} · {o.source_module}", ("title", "code", "description")),
    _provider("bi_insight", "Insights", "insights", "analytics.insight.view", lambda o: f"/analytics/insights?open={o.pk}",
              lambda o: f"Insight · {o.get_category_display()} · {o.get_status_display()}", ("title", "summary")),
):
    search_mod.PROVIDERS[_p.type] = _p


# --- Business AI ----------------------------------------------------------------------------------------------------------
def _ai_metric(ctx, q):
    a = core.ask(ctx, q)
    if a["kind"] != "answer":
        return {"answer": a["answer"] + (" Options: " + ", ".join(a.get("options", [])[:6]) if a.get("options") else ""), "link": "/analytics/ask"}
    src = a["evidence"][0]["source"]
    gov = f" Source: {src['kpi']}." if src.get("kpi") else f" Source: {src.get('metric') or 'semantic layer'} (no certified KPI yet)."
    return {"answer": f"Fact: {a['answer']}{gov} {a['explanation']} Confidence: {a['confidence']}.", "link": a["evidence"][0].get("drill") or "/analytics"}


def _ai_quality(ctx, q):
    qs = _qs(ctx, "issues")
    if qs is None:
        return {"answer": "You don't have access to data quality.", "link": "/analytics"}
    open_ = qs.exclude(status="closed").select_related("dataset")
    if not open_.exists():
        return {"answer": "Fact: no open data quality issues you can see.", "link": "/analytics/quality"}
    top = "; ".join(f"{i.number} {i.dataset.title} ({i.get_severity_display().lower()})" for i in open_.order_by("-severity")[:5])
    return {"answer": f"Fact: {open_.count()} open data quality issue(s): {top}. Figures built on these datasets may be unreliable.", "link": "/analytics/issues"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("analytics_quality", "Data quality", "analytics.quality.view", ("data quality", "dqi-", "bad data", "stale data"), _ai_quality),
    # no blanket permission: each metric is checked on its own (semantic layer), so a question about a metric the person
    # can't see is answered "no access to <metric>" while everything they can see still works
    ai_mod.Tool("analytics_metric", "Governed business metrics", None,
                ("kpi", "gtv", "click revenue", "commission", "partner earning", "platform fee", "take rate", "metric trend"), _ai_metric),
]


# --- alerts -------------------------------------------------------------------------------------------------------------------
@alerts_mod.detector("analytics.quality", category="operations", source="Analytics", permission="analytics.quality.view")
def _quality(org):
    n = QualityIssue.objects.filter(organization=org, severity__in=["high", "critical"]).exclude(status="closed").exclude(
        dataset__sensitivity__in=core.RESTRICTED).count()
    if not n:
        return []
    return [alerts_mod.Found("quality", "high", f"{n} high-severity data quality issue(s) open", link="/analytics/issues", metric=Decimal(n))]


@alerts_mod.detector("analytics.freshness", category="operations", source="Analytics", permission="analytics.catalog.view")
def _freshness(org):
    late = [d for d in Dataset.objects.filter(organization=org, refresh_mode="scheduled", status="active").exclude(sensitivity__in=core.RESTRICTED)
            if core.freshness(d)["status"] in ("delayed", "failed")]
    if not late:
        return []
    return [alerts_mod.Found("freshness", "medium", f"{len(late)} analytics dataset(s) delayed or failed", link="/analytics/freshness", metric=Decimal(len(late)))]


@alerts_mod.detector("analytics.alerts", category="operations", source="Analytics", permission="analytics.kpi.manage")
def _triggered(org):
    n = MetricAlert.objects.filter(organization=org, state="triggered", severity__in=["high", "critical"]).exclude(kpi__sensitivity__in=core.RESTRICTED).count()
    if not n:
        return []
    return [alerts_mod.Found("triggered", "high", f"{n} high-severity KPI alert(s) triggered", link="/analytics/alerts", metric=Decimal(n))]

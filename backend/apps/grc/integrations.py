"""Risk, Compliance & Security in global search, Business AI, alerts and documents.

Everything here reads through the same registers the screens use, so scope, classification (restricted / highly
restricted) and investigation-only detail apply unchanged. AI answers are labelled as facts, signals or recommendations
from records; they never accept a risk, approve an exception, close a finding, mark a control effective or declare
anything "compliant" or "secure".
"""

from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.core.api.exceptions import DomainError
from apps.documents import access as doc_access
from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core
from .models import ControlTest, CorrectiveAction, Kri, Risk, SecurityIncident, ThirdParty, Vulnerability


def _qs(ctx, key):
    from .regs import REGISTRY

    try:
        return REGISTRY.qs(ctx, REGISTRY.kind(key))
    except DomainError:
        return None


# --- search -------------------------------------------------------------------------------------------------------------
def _provider(type_, label, key, perm, path, sub):
    def run(ctx, q, n):
        qs = _qs(ctx, key)
        if qs is None:
            return []
        qs = qs.filter(Q(number__iexact=q) | Q(title__icontains=q))
        return [{"id": str(o.pk), "title": f"{o.number} · {o.title}", "subtitle": sub(o), "path": f"/risk/{path}?open={o.pk}"} for o in qs[:n]]

    return search_mod.Provider(type_, label, perm, run)


for _p in (
    _provider("grc_risk", "Risks", "risks", "risk.risk.view", "risks", lambda o: f"Risk · {o.get_residual_level_display() if o.residual_level else 'not assessed'}"),
    _provider("grc_control", "Controls", "controls", "risk.control.view", "controls", lambda o: f"Control · {o.get_effectiveness_display()}"),
    _provider("grc_policy", "Policies", "policies", "risk.policy.view", "policies", lambda o: f"Policy · {o.get_status_display()}"),
    _provider("grc_finding", "Findings", "findings", "risk.finding.view", "findings", lambda o: f"Finding · {o.get_severity_display()} · {o.get_status_display()}"),
    _provider("grc_vulnerability", "Vulnerabilities", "vulnerabilities", "risk.vulnerability.view", "vulnerabilities",
              lambda o: f"Vulnerability · {o.get_severity_display()} · {o.get_status_display()}"),
    _provider("grc_incident", "Security incidents", "incidents", None, "incidents", lambda o: f"Incident · {o.get_severity_display()} · {o.get_status_display()}"),
):
    search_mod.PROVIDERS[_p.type] = _p


# --- Business AI ----------------------------------------------------------------------------------------------------------
NOTE = " (From records — not a certification, legal opinion or approval.)"


def _ai_risks(ctx, q):
    qs = _qs(ctx, "risks")
    if qs is None:
        return {"answer": "You don't have access to the risk register.", "link": "/risk"}
    top = list(qs.exclude(status="closed").exclude(residual_score__isnull=True).order_by("-residual_score")[:6])
    out = qs.exclude(status="closed").filter(outside_appetite=True).count()
    unassessed = qs.exclude(status="closed").filter(residual_score__isnull=True).count()
    if not top:
        return {"answer": "Fact: no assessed open risks you can see." + NOTE, "link": "/risk/risks"}
    facts = "; ".join(f"{r.number} {r.title} (residual {r.residual_score}, {r.get_residual_level_display().lower()}, trend {r.trend or '—'})" for r in top)
    rec = []
    if out:
        rec.append(f"{out} risk(s) are outside appetite — treat, escalate or seek acceptance")
    if unassessed:
        rec.append(f"{unassessed} open risk(s) have no assessment yet")
    return {"answer": f"Fact — top residual risks: {facts}." + (f" Recommendation: {'; '.join(rec)}." if rec else "") + NOTE, "link": "/risk/risks"}


def _ai_compliance(ctx, q):
    if not ctx.has("risk.compliance.view"):
        return {"answer": "You don't have access to compliance.", "link": "/risk"}
    p = core.posture(ctx.organization)["compliance"]
    st = p["by_status"]
    pct = f"{p['compliant_pct']}%" if p["compliant_pct"] is not None else "not yet measurable"
    gaps = st.get("non_compliant", 0) + st.get("partially_compliant", 0)
    return {"answer": f"Fact: {p['requirements']} applicable requirements; compliant {pct} ({p['basis']}). Signal: {gaps} requirement(s) non- or partially "
                      f"compliant, {st.get('pending_assessment', 0)} pending assessment." + NOTE, "link": "/risk/requirements"}


def _ai_overdue(ctx, q):
    qs = _qs(ctx, "actions")
    if qs is None:
        return {"answer": "You don't have access to corrective actions.", "link": "/risk"}
    over = list(qs.filter(status="overdue").select_related("finding").order_by("due_on")[:8])
    if not over:
        return {"answer": "Fact: no overdue corrective actions you can see." + NOTE, "link": "/risk/actions"}
    today = timezone.localdate()
    return {"answer": "Fact — overdue actions: " + "; ".join(f"{a.number} {a.title} ({(today - a.due_on).days} days late, finding {a.finding.number if a.finding_id else '—'})"
                                                            for a in over) + "." + NOTE, "link": "/risk/actions?status=overdue"}


def _ai_security(ctx, q):
    if not ctx.has("risk.security.view") and not ctx.has("risk.vulnerability.view"):
        return {"answer": "You don't have access to security.", "link": "/risk"}
    s = core.posture(ctx.organization)["security"]
    mfa = f"{s['mfa_coverage_pct']}% ({s['mfa_basis']})" if s["mfa_coverage_pct"] is not None else "unknown — no assets report MFA status"
    return {"answer": f"Signal — security indicators: {s['open_vulnerabilities']} open vulnerabilities ({s['critical_vulnerabilities']} critical, "
                      f"{s['overdue_vulnerabilities']} past SLA); {s['open_incidents']} open incidents; MFA coverage {mfa}. {core.NOT_A_CERTIFICATE}",
            "link": "/risk/vulnerabilities"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("grc_risks", "Top risks", "risk.risk.view", ("top risk", "risk register", "outside appetite", "residual risk", "rsk-"), _ai_risks),
    ai_mod.Tool("grc_compliance", "Compliance status", "risk.compliance.view", ("compliance", "compliant", "requirement", "framework", "gap"), _ai_compliance),
    ai_mod.Tool("grc_overdue", "Overdue corrective actions", "risk.action.view", ("overdue action", "corrective action", "remediation", "capa"), _ai_overdue),
    ai_mod.Tool("grc_security", "Security indicators", "risk.security.view", ("vulnerabilit", "security posture", "mfa", "security incident"), _ai_security),
]


# --- alerts (org-wide counts only; restricted incidents are counted, never described) ---------------------------------
@alerts_mod.detector("grc.appetite", category="security", source="Risk & Compliance", permission="risk.risk.view")
def _appetite(org):
    n = Risk.objects.filter(organization=org, outside_appetite=True).exclude(status__in=["closed", "accepted"]).exclude(classification__in=core.RESTRICTED).count()
    if not n:
        return []
    return [alerts_mod.Found("appetite", "high", f"{n} risk(s) outside appetite without treatment or acceptance", link="/risk/risks?outside=true", metric=Decimal(n))]


@alerts_mod.detector("grc.actions", category="security", source="Risk & Compliance", permission="risk.action.view")
def _actions(org):
    n = CorrectiveAction.objects.filter(organization=org, status="overdue").count()
    if not n:
        return []
    return [alerts_mod.Found("actions", "high" if n >= 5 else "medium", f"{n} corrective action(s) overdue", link="/risk/actions?status=overdue", metric=Decimal(n))]


@alerts_mod.detector("grc.vulnerabilities", category="security", source="Security", permission="risk.vulnerability.view")
def _vulns(org):
    n = Vulnerability.objects.filter(organization=org, severity="critical", due_on__lt=timezone.localdate()).exclude(
        status__in=["closed", "false_positive", "exception"]).count()
    if not n:
        return []
    return [alerts_mod.Found("vulnerabilities", "critical", f"{n} critical vulnerabilit{'y' if n == 1 else 'ies'} past the remediation SLA",
                             link="/risk/vulnerabilities?severity=critical", metric=Decimal(n))]


@alerts_mod.detector("grc.incidents", category="security", source="Security", permission="risk.incident.view")
def _incidents(org):
    n = SecurityIncident.objects.filter(organization=org, severity__in=["critical", "high"]).exclude(status__in=["closed", "lessons", "verifying"]).count()
    if not n:
        return []
    return [alerts_mod.Found("incidents", "high", f"{n} high or critical security incident(s) open", link="/risk/incidents", metric=Decimal(n))]


@alerts_mod.detector("grc.kris", category="security", source="Risk & Compliance", permission="risk.kri.view")
def _kris(org):
    n = Kri.objects.filter(organization=org, is_active=True, status="red").count()
    if not n:
        return []
    return [alerts_mod.Found("kris", "medium", f"{n} key risk indicator(s) breached", link="/risk/kris?status=red", metric=Decimal(n))]


@alerts_mod.detector("grc.tests", category="security", source="Risk & Compliance", permission="risk.control.view")
def _tests(org):
    n = ControlTest.objects.filter(organization=org, status="planned", planned_on__lt=timezone.localdate()).count()
    if not n:
        return []
    return [alerts_mod.Found("tests", "low", f"{n} control test(s) past their planned date", link="/risk/tests?status=planned", metric=Decimal(n))]


@alerts_mod.detector("grc.third_parties", category="security", source="Third-party risk", permission="risk.third_party.view")
def _third(org):
    n = ThirdParty.objects.filter(organization=org, rating__in=["high", "critical"]).exclude(status="offboarded").count()
    if not n:
        return []
    return [alerts_mod.Found("third_parties", "medium", f"{n} third part{'y' if n == 1 else 'ies'} rated high or critical risk", link="/risk/third-parties",
                             metric=Decimal(n))]


# --- documents: files follow the owning record's visibility; editors may upload; nobody archives evidence of closed work --
def _doc(key, manage_perm, closed=()):
    def check(ctx, resource_id, action, document=None):
        qs = _qs(ctx, key)
        o = qs.filter(pk=resource_id).first() if qs is not None and resource_id else None
        if o is None:
            return False
        if action == "view":
            return True
        if action == "archive" and getattr(o, "status", "") in closed:
            return False
        return ctx.has(manage_perm) or ctx.user.pk in {getattr(o, f, None) for f in ("owner_id", "commander_id", "submitted_by_id", "tester_id")}

    return check


for _t, _k, _perm, _closed in (
    ("grc.risk", "risks", "risk.risk.edit", ()),
    ("grc.control", "controls", "risk.control.edit", ()),
    ("grc.test", "tests", "risk.control_test.manage", ("reviewed",)),
    ("grc.evidence", "evidence", "risk.evidence.approve", ("accepted",)),
    ("grc.policy", "policies", "risk.policy.edit", ("published",)),
    ("grc.assessment", "assessments", "risk.assessment.manage", ("completed",)),
    ("grc.finding", "findings", "risk.finding.edit", ("closed",)),
    ("grc.action", "actions", "risk.action.manage", ("verified", "closed")),
    ("grc.incident", "incidents", "risk.incident.manage", ("closed", "lessons")),
    ("grc.third_party", "third-parties", "risk.third_party.manage", ()),
    ("grc.plan", "plans", "risk.continuity.manage", ()),
):
    doc_access.register(_t)(_doc(_k, _perm, _closed))

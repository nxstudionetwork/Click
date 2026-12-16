"""Audit registers (see apps.access.registers). Each declares its fields, status flow, scope and the independence rules it
must respect. Visibility always runs through the engagement: confidential engagements are invisible to anyone without
assurance.confidential.view who isn't on the team, and external auditors see only their engagements and what was
explicitly shared with them — never working papers, interviews or internal notes."""

from __future__ import annotations

from django.db.models import Q
from django.utils import timezone

from apps.access.registers import F, Kind, Registry
from apps.audit.services import record
from apps.core.api.exceptions import DomainError

from . import core
from .models import (AEvent, AuditableEntity, AuditAction, AuditEvidence, AuditFinding, AuditorProfile, AuditPlan, AuditReport, AuditTemplate, CommitteeItem,
                     Engagement, EvidenceRequest, Interview, Methodology, Procedure, Sample, ScopeLimitation, WorkingPaper)


def _n(u):
    return (u.full_name or u.email) if u else None


def ch(model, name):
    return model._meta.get_field(name).choices


def org(model, **kw):
    return lambda ctx: model.objects.filter(organization=ctx.organization, **kw)


def _imp(path, name):
    return getattr(__import__(path, fromlist=[name]), name)


def _ev(obj, kind, from_, to, actor, reason):
    AEvent.objects.create(organization_id=obj.organization_id, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind, from_status=from_ or "",
                          to_status=to or "", reason=reason or "", actor=actor if getattr(actor, "pk", None) else None)


USERF = lambda name, label, **kw: F(name, label, "user", **kw)  # noqa: E731
UNIT = F("org_unit_id", "Business unit", "fk", options=lambda ctx: _imp("apps.organization.models", "OrgUnit").objects.filter(organization=ctx.organization),
         label_of=lambda u: u.name)
LOC = F("location_id", "Location / branch", "fk", options=lambda ctx: _imp("apps.locations.models", "Location").objects.filter(organization=ctx.organization),
        label_of=lambda x: x.name)
NUMT = lambda x: f"{x.number} · {x.title}"  # noqa: E731
ENG = lambda **kw: F("engagement_id", "Engagement", "fk", required=True, edit=False, options=lambda ctx: core.visible_engagements(ctx).exclude(  # noqa: E731
    status__in=["closed", "cancelled"]), label_of=NUMT, **kw)


def _grc(name, label, model, perm, **kw):
    def opts(ctx):
        m = _imp("apps.grc.models", model)
        return m.objects.filter(organization=ctx.organization) if ctx.has(perm) else m.objects.none()
    return F(name, label, "fk", options=opts, label_of=NUMT, **kw)


def _grc_multi(name, label, model, perm):
    return F(name, label, "multiselect", half=False, options=lambda ctx: [(str(x.pk), NUMT(x)) for x in _imp("apps.grc.models", model).objects.filter(
        organization=ctx.organization)[:500]] if ctx.has(perm) else [])


def through_engagement(internal_only=False, shared_field=None, owner_field=None):
    """Child records follow their engagement's visibility. External auditors: nothing internal; only shared items."""
    def vis(ctx, qs):
        q = Q(engagement__in=core.visible_engagements(ctx))
        if owner_field:
            q |= Q(**{f"{owner_field}_id": ctx.user.pk})
        qs = qs.filter(q)
        if core.is_external(ctx):
            if internal_only:
                return qs.none()
            if shared_field:
                qs = qs.filter(**{shared_field: True})
        return qs
    return vis


def _frozen(e: Engagement):
    return e.status in ("final_report", "follow_up", "closed", "cancelled")


# =====================================================================================================================
# UNIVERSE & PLANNING
# =====================================================================================================================
def _entity_saved(ctx, request, ent, data, *rest):
    core.prioritize(ent)


def _entity_detail(ctx, ent):
    today = timezone.localdate()
    eng = core.visible_engagements(ctx).filter(entity=ent).order_by("-planned_start")
    fs = AuditFinding.objects.filter(entity=ent, engagement__in=eng).exclude(status="draft")
    return {"priority_basis": ent.priority_basis, "overdue": bool(ent.next_audit_due and ent.next_audit_due < today),
            "history": [{"id": str(e.pk), "number": e.number, "title": e.title, "status": e.get_status_display(), "conclusion": e.conclusion,
                         "end": e.actual_end or e.planned_end} for e in eng[:20]],
            "findings": {"open": fs.filter(status__in=core.OPEN_FINDING).count(), "repeat": fs.filter(repeat_of__isnull=False).count(), "total": fs.count()},
            "note": core.NOT_ASSURANCE}


UNIVERSE = Kind(
    "universe", "Audit universe", AuditableEntity, "assurance.universe.view", "assurance.universe.manage", series="aud_entity",
    desc="Everything that could be audited — referencing the authoritative records (org units, locations, processes, systems, projects, partners, suppliers). "
         "Priority is risk-based and explained.",
    fields=[F("title", "Auditable entity", required=True, half=False), F("kind", "Type", "select", required=True, options=ch(AuditableEntity, "kind")),
            F("description", "Description", "textarea", half=False), USERF("owner_id", "Owner (management)"), UNIT, LOC,
            F("legal_entity_id", "Legal entity", "fk", options=lambda ctx: _imp("apps.legal.models", "LegalEntity").objects.filter(organization=ctx.organization),
              label_of=lambda x: x.legal_name),
            F("process_id", "Business process (Operations)", "fk", options=lambda ctx: _imp("apps.operations.models", "Process").objects.filter(
                organization=ctx.organization), label_of=lambda p: p.name),
            F("project_id", "Project", "fk", options=lambda ctx: _imp("apps.projects.core", "visible_projects")(ctx) if ctx.has("projects.project.view")
              else _imp("apps.projects.models", "Project").objects.none(), label_of=NUMT),
            F("external_org_id", "Partner / supplier / third party", "fk", options=lambda ctx: _imp("apps.relationships.models", "ExternalOrganization").objects.filter(
                organization=ctx.organization), label_of=lambda x: x.legal_name),
            _grc("asset_id", "System / application (Security)", "SecurityAsset", "risk.security.view"),
            _grc_multi("risks", "Related risks", "Risk", "risk.risk.view"), _grc_multi("controls", "Related controls", "Control", "risk.control.view"),
            F("criticality", "Business criticality", "select", options=ch(AuditableEntity, "criticality")),
            F("factors", "Planning factors (1–5)", "json", half=False, hint='{"regulatory": 4, "financial": 3, "security": 2, "operational": 3, "management_request": true}'),
            F("frequency_months", "Audit frequency (months, blank = by priority)", "int"), F("last_audited_on", "Last audited", "date")],
    columns=[("kind", "Type", lambda x: x.get_kind_display()), ("pri", "Priority", lambda x: x.get_priority_display() or "—"),
             ("score", "Score", lambda x: x.priority_score), ("last", "Last audit", lambda x: x.last_audited_on.isoformat() if x.last_audited_on else "Never"),
             ("next", "Next due", lambda x: x.next_audit_due.isoformat() if x.next_audit_due else None), ("owner", "Owner", lambda x: _n(x.owner))],
    statuses={"active": ["retired"], "retired": ["active"]}, reason_on=("retired",), on_create=_entity_saved, on_edit=_entity_saved, detail=_entity_detail,
    filters=("kind", "priority", "status", "org_unit_id"), search=("title", "description"), related=("owner",), ordering=("-priority_score", "title"), event=_ev)


def _plan_guard(ctx, request, p, to, data):
    if to == "closed" and not p.year_end_summary.strip():
        raise DomainError("Write the year-end review summary first.", code="validation_error", details={"year_end_summary": ["Required."]})


def _plan_detail(ctx, p):
    eng = core.visible_engagements(ctx).filter(plan=p)
    hours = sum(e.budget_hours for e in eng.exclude(status="cancelled"))
    return {"engagements": [{"id": str(e.pk), "number": e.number, "title": e.title, "type": e.get_audit_type_display(), "priority": e.priority,
                             "status": e.get_status_display(), "start": e.planned_start, "end": e.planned_end, "hours": e.budget_hours} for e in eng.order_by("planned_start")],
            "hours": {"planned": hours, "capacity": p.capacity_hours, "over": hours > p.capacity_hours if p.capacity_hours else None},
            "changes": [{"kind": c.get_kind_display(), "reason": c.reason, "status": c.get_status_display(), "by": _n(c.requested_by), "at": c.created_at,
                         "engagement": c.engagement.number if c.engagement_id else None} for c in p.changes.select_related("requested_by", "engagement")[:50]],
            "status_counts": {s: eng.filter(status=s).count() for s in ("proposed", "approved", "scheduled", "planning", "fieldwork", "closed", "cancelled")}}


PLANS = Kind(
    "plans", "Annual audit plans", AuditPlan, "assurance.plan.view", "assurance.plan.edit", create_perm="assurance.plan.create", series="aud_plan",
    desc="Risk-based annual plans. Approved through the approval engine; every change after approval has a reason, an approver and a date.",
    fields=[F("year", "Audit year", "int", required=True), F("title", "Title", required=True), F("objective", "Objective", "textarea", half=False),
            USERF("owner_id", "Plan owner"), F("capacity_hours", "Audit hours available", "int"), F("budget_reference", "Budget reference (Finance)"),
            F("year_end_summary", "Year-end review", "textarea", half=False, create=False)],
    columns=[("year", "Year", lambda p: p.year), ("v", "Version", lambda p: p.version), ("owner", "Owner", lambda p: _n(p.owner)),
             ("n", "Audits", lambda p: p.engagements.exclude(status="cancelled").count())],
    statuses={"draft": ["risk_assessment"], "risk_assessment": ["planning"], "planning": ["review"], "review": ["planning"], "pending_approval": [],
              "approved": ["active"], "active": ["completed"], "completed": ["year_end_review"], "year_end_review": ["closed"], "closed": []},
    status_perm={"closed": "assurance.plan.approve"}, guard=_plan_guard, detail=_plan_detail,
    can_edit=lambda ctx, p: p.status not in ("pending_approval", "closed"), filters=("status", "year"), ordering=("-year",), related=("owner",), event=_ev)


METHODOLOGIES = Kind(
    "methodologies", "Methodologies", Methodology, "assurance.settings.view", "assurance.settings.configure", title_field="name",
    desc="Versioned methodology. Engagements keep the version that applied when planning began.",
    fields=[F("code", "Code", required=True), F("name", "Name", required=True), F("version", "Version", "int", required=True),
            F("phases", "Phases (one per line)", "list", half=False), F("standards", "Standards followed", "textarea", half=False), USERF("owner_id", "Owner"),
            F("effective_on", "Effective", "date"), F("review_on", "Review by", "date")],
    columns=[("code", "Code", lambda m: m.code), ("v", "Version", lambda m: m.version), ("eff", "Effective", lambda m: m.effective_on.isoformat() if m.effective_on else None)],
    statuses={"draft": ["approved"], "approved": ["retired"], "retired": []}, status_perm={"approved": "assurance.plan.approve"},
    guard=lambda ctx, r, m, to, d: (setattr(m, "approved_by", ctx.user), setattr(m, "effective_on", m.effective_on or timezone.localdate())) if to == "approved" else None,
    can_edit=lambda ctx, m: m.status == "draft", ordering=("code", "-version"), event=_ev)

TEMPLATES = Kind(
    "templates", "Audit templates", AuditTemplate, "assurance.settings.view", "assurance.settings.configure", title_field="name",
    desc="Starting programs by audit type. Copying a template adds procedures — never results.",
    fields=[F("name", "Name", required=True), F("audit_type", "Audit type", "select", required=True, options=ch(AuditTemplate, "audit_type")),
            F("objective", "Objective", "textarea", half=False),
            F("procedures", "Procedures", "json", half=False, hint='[{"title": "Inspect supplier onboarding files", "type": "inspection", "objective": "…", "evidence": "…"}]'),
            F("is_active", "Active", "checkbox")],
    columns=[("type", "Type", lambda t: t.get_audit_type_display()), ("n", "Procedures", lambda t: len(t.procedures or []))],
    filters=("audit_type",), ordering=("audit_type", "name"), event=_ev)


# =====================================================================================================================
# ENGAGEMENTS
# =====================================================================================================================
def _eng_defaults(ctx, request, data):
    year = int(str(data.get("planned_start") or timezone.localdate().isoformat())[:4])
    out = {"number": core.engagement_number(ctx.organization, year)}
    if not data.get("methodology_id"):
        m = Methodology.objects.filter(organization=ctx.organization, status="approved").order_by("-version").first()
        if m:
            out["methodology"] = m
    return out


def _eng_created(ctx, request, e, data):
    if e.template_id and not e.procedures.exists():
        from_template(ctx, e)
    if e.audit_type in ("fraud",) and e.classification == "internal":
        e.classification, e.confidential_reason = "audit_confidential", e.confidential_reason or "fraud"
        e.save(update_fields=["classification", "confidential_reason", "updated_at"])
    if not e.manager_id and e.lead_id != request.user.pk and ctx.has("assurance.engagement.edit"):
        e.manager = request.user  # whoever sets up and staffs the audit supervises it
        e.save(update_fields=["manager", "updated_at"])
    if e.lead_id:
        core.add_member(request, _Ctx(ctx), e, {"user_id": str(e.lead_id), "role": "lead"})


class _Ctx:
    """Staffing the lead at creation is part of creating the engagement."""
    def __init__(self, ctx):
        self._c = ctx

    def has(self, code):
        return True if code == "assurance.engagement.edit" else self._c.has(code)

    def __getattr__(self, n):
        return getattr(self._c, n)


def from_template(ctx, e):
    t = e.template
    for i, p in enumerate(t.procedures or [], start=1):
        typ = p.get("type") if p.get("type") in dict(Procedure.TYPE) else "inspection"
        Procedure.objects.create(organization=e.organization, number=core.num(e.organization, "aud_proc"), engagement=e, sequence=i, title=str(p.get("title"))[:200],
                                 procedure_type=typ, objective=str(p.get("objective") or ""), evidence_required=str(p.get("evidence") or ""))


def _eng_detail(ctx, e):
    team = [{"id": str(m.pk), "user_id": str(m.user_id), "name": _n(m.user), "role": m.get_role_display(), "role_key": m.role, "hours": m.hours_planned,
             "independence": m.independence, "independence_label": m.get_independence_display(), "declared_on": m.declared_on,
             "system_conflicts": (m.declaration or {}).get("system", []), "waiver": m.waiver_reason} for m in e.team.select_related("user")]
    me = core.member(e, ctx.user)
    procs = e.procedures.all()
    ext = core.is_external(ctx)
    out = {
        "team": team, "me": {"on_team": core.on_team(e, ctx.user), "independence": me.independence if me else None, "external": ext},
        "progress": {"procedures": procs.count(), "performed": procs.filter(status__in=["performed", "reviewed"]).count(), "reviewed": procs.filter(status="reviewed").count(),
                     "requests_open": e.requests.filter(status__in=core.OPEN_REQUEST).count(),
                     "requests_overdue": e.requests.filter(status__in=core.OPEN_REQUEST, due_on__lt=timezone.localdate()).count(),
                     "findings": e.findings.exclude(status="draft").count(), "draft_findings": e.findings.filter(status="draft").count(),
                     "hours_logged": float(sum(t.hours for t in e.time.all()))},
        "methodology": e.methodology_snapshot or ({"code": e.methodology.code, "version": e.methodology.version, "phases": e.methodology.phases} if e.methodology_id else None),
        "links": {"risks": [NUMT(r) for r in e.risks.all()], "controls": [NUMT(c) for c in e.controls.all()], "requirements": [NUMT(r) for r in e.requirements.all()],
                  "incidents": [NUMT(i) for i in e.incidents.all()] if ctx.has("risk.incident.view") else [],
                  "contract": NUMT(e.contract) if e.contract_id and ctx.has("legal.contract.view") else None,
                  "project": NUMT(e.project) if e.project_id else None},
    }
    if not ext:
        out["scope_changes"] = [{"field": c.field, "before": c.before[:300], "after": c.after[:300], "reason": c.reason, "status": c.get_status_display(),
                                 "by": _n(c.requested_by), "at": c.created_at} for c in e.scope_changes.select_related("requested_by")[:50]]
        out["limitations"] = [{"id": str(s.pk), "evidence": s.requested_evidence, "reason": s.reason, "impact": s.impact, "alternative": s.alternative_procedure,
                               "effect": s.get_conclusion_impact_display(), "significant": s.significant} for s in e.limitations.all()]
        out["quality"] = {"checks": core.quality_checks(e), "reviews": [{"stage": q.get_stage_display(), "result": q.get_result_display(), "notes": q.notes,
                                                                          "by": _n(q.reviewer), "on": q.reviewed_on} for q in e.quality_reviews.select_related("reviewer")]}
        out["conclusions"] = core.policy(e.organization).conclusions
    if e.classification in core.CONFIDENTIAL:
        record(None, "assurance.engagement.viewed", category="security", module="assurance", actor=ctx.user, organization=ctx.organization, resource=e, sensitive=True)
        _ev(e, "viewed", None, None, ctx.user, "Confidential engagement opened")
    return out


def _eng_visible(ctx, qs):
    return qs.filter(pk__in=core.visible_engagements(ctx).values("pk"))


ENGAGEMENTS = Kind(
    "engagements", "Audit engagements", Engagement, "assurance.engagement.view", "assurance.engagement.edit", create_perm="assurance.engagement.create",
    desc="Proposed → approved → planning → fieldwork → review → draft report → management response → final report → follow-up → closed. "
         "Objective, scope and criteria come first; scope is fixed once fieldwork starts (changes need approval).",
    fields=[F("title", "Audit title", required=True, half=False), F("audit_type", "Audit type", "select", required=True, options=ch(Engagement, "audit_type")),
            F("plan_id", "Annual plan", "fk", options=org(AuditPlan), label_of=lambda p: f"{p.year} · {p.title}"),
            F("entity_id", "Auditable entity", "fk", options=org(AuditableEntity, status="active"), label_of=NUMT),
            F("priority", "Priority", "select", options=ch(Engagement, "priority")),
            F("objective", "Objective", "textarea", required=True, half=False), F("scope_in", "In scope", "textarea", half=False),
            F("scope_out", "Out of scope", "textarea", half=False), F("population", "Population / transactions", "textarea", half=False),
            F("criteria", "Criteria", "json", half=False, hint='[{"kind": "policy", "ref": "POL-000003", "title": "Access control policy"}]'),
            F("period_kind", "Audit period", "select", options=ch(Engagement, "period_kind")), F("period_start", "Period from", "date"),
            F("period_end", "Period to", "date"), F("planned_start", "Planned start", "date"), F("planned_end", "Planned end", "date"),
            F("budget_hours", "Budgeted hours", "int"), USERF("lead_id", "Audit lead"), USERF("manager_id", "Audit manager"), USERF("reviewer_id", "Reviewer"),
            USERF("sponsor_id", "Auditee sponsor (management)"),
            F("external_firm_id", "External audit firm", "fk", options=lambda ctx: _imp("apps.relationships.models", "ExternalOrganization").objects.filter(
                organization=ctx.organization), label_of=lambda x: x.legal_name),
            F("cost_reference", "External cost reference (Finance)", sensitive="assurance.engagement.approve"),
            F("methodology_id", "Methodology", "fk", options=org(Methodology, status="approved"), label_of=lambda m: f"{m.name} v{m.version}"),
            F("template_id", "Start from template", "fk", options=org(AuditTemplate, is_active=True), label_of=lambda t: t.name, edit=False),
            UNIT, LOC,
            F("legal_entity_id", "Legal entity", "fk", options=lambda ctx: _imp("apps.legal.models", "LegalEntity").objects.filter(organization=ctx.organization),
              label_of=lambda x: x.legal_name),
            F("project_id", "Project", "fk", options=lambda ctx: _imp("apps.projects.core", "visible_projects")(ctx) if ctx.has("projects.project.view")
              else _imp("apps.projects.models", "Project").objects.none(), label_of=NUMT),
            F("contract_id", "Contract (audit rights)", "fk", options=lambda ctx: _imp("apps.legal.core", "visible_contracts")(ctx) if ctx.has("legal.contract.view")
              else _imp("apps.legal.models", "Contract").objects.none(),
              label_of=NUMT),
            F("relationship_id", "Partner / supplier relationship", "fk", options=lambda ctx: _imp("apps.relationships.models", "Relationship").objects.filter(
                organization=ctx.organization).select_related("external"), label_of=lambda r: str(r)),
            _grc_multi("risks", "Risks in scope", "Risk", "risk.risk.view"), _grc_multi("controls", "Controls in scope", "Control", "risk.control.view"),
            _grc_multi("requirements", "Requirements in scope", "Requirement", "risk.compliance.view"),
            _grc_multi("incidents", "Related security incidents", "SecurityIncident", "risk.incident.view"),
            F("classification", "Classification", "select", options=ch(Engagement, "classification")),
            F("confidential_reason", "Confidential because", "select", options=ch(Engagement, "confidential_reason"), sensitive="assurance.confidential.view"),
            F("allegation", "Allegation and source (fraud)", "textarea", half=False, sensitive="assurance.confidential.view"),
            F("conclusion", "Conclusion", create=False, edit=False), F("lessons", "Lessons learned", "textarea", half=False, create=False)],
    columns=[("type", "Type", lambda e: e.get_audit_type_display()), ("pri", "Priority", lambda e: e.get_priority_display()),
             ("entity", "Entity", lambda e: e.entity.title if e.entity_id else None), ("lead", "Lead", lambda e: _n(e.lead)),
             ("start", "Planned", lambda e: e.planned_start.isoformat() if e.planned_start else None), ("conclusion", "Conclusion", lambda e: e.conclusion or None)],
    statuses=core.ENGAGEMENT_FLOW, reason_on=("cancelled",), guard=core.engagement_guard, after=core.engagement_after,
    status_perm={"approved": "assurance.engagement.approve", "closed": "assurance.engagement.approve", "cancelled": "assurance.engagement.approve"},
    defaults=_eng_defaults, on_create=_eng_created, on_edit=core.engagement_saved, visible=_eng_visible, detail=_eng_detail,
    can_edit=lambda ctx, e: e.status not in ("closed", "cancelled") and (core.on_team(e, ctx.user) or ctx.has("assurance.engagement.approve")
                                    or core.org_wide(ctx, "assurance.engagement.edit")),
    filters=("status", "audit_type", "priority", "plan_id", "entity_id"), search=("title", "objective"), related=("lead", "entity"),
    ordering=("-planned_start", "-created_at"), event=_ev)


LIMITATIONS = Kind(
    "limitations", "Scope limitations", ScopeLimitation, "assurance.fieldwork.view", "assurance.fieldwork.manage",
    title_field="requested_evidence", desc="Evidence the auditors couldn't obtain — recorded, never hidden, and reflected in the conclusion.",
    fields=[ENG(), F("requested_evidence", "Evidence requested", required=True, half=False), F("reason", "Why it was unavailable", "textarea", required=True, half=False),
            F("impact", "Impact on the audit", "textarea", required=True, half=False), F("alternative_procedure", "Alternative procedure", "textarea", half=False),
            F("management_response", "Management response", "textarea", half=False),
            F("conclusion_impact", "Effect on the conclusion", "select", options=ch(ScopeLimitation, "conclusion_impact")), F("significant", "Significant", "checkbox")],
    columns=[("eng", "Engagement", lambda s: s.engagement.number), ("eff", "Effect", lambda s: s.get_conclusion_impact_display()),
             ("sig", "Significant", lambda s: "Yes" if s.significant else "No")],
    defaults=lambda ctx, r, d: {"recorded_by": ctx.user}, visible=through_engagement(internal_only=True),
    on_create=core.limitation_saved,
    filters=("engagement_id",), related=("engagement",), ordering=("-created_at",), event=_ev)


# =====================================================================================================================
# FIELDWORK
# =====================================================================================================================
def _child_defaults(ctx, request, data, **extra):
    e = core.visible_engagements(ctx).filter(pk=data.get("engagement_id")).first()
    if e is None:
        raise DomainError("Choose an engagement you can see.", code="validation_error", details={"engagement_id": ["Required."]})
    core.require_team(ctx, e)
    if _frozen(e):
        raise DomainError("This engagement's report is final — fieldwork records are frozen.", code="frozen", status_code=409)
    return extra


def _proc_defaults(ctx, request, data):
    out = _child_defaults(ctx, request, data)
    out["sequence"] = Procedure.objects.filter(engagement_id=data.get("engagement_id")).count() + 1
    return out


PROCEDURES = Kind(
    "procedures", "Audit program & procedures", Procedure, "assurance.fieldwork.view", "assurance.fieldwork.manage", series="aud_proc",
    desc="The audit program. Each procedure has an objective, criteria and the evidence it needs; it's performed by an independent auditor and reviewed by someone else. "
         "Testing a control here never changes the control record in Risk & Compliance.",
    fields=[ENG(), F("title", "Procedure", required=True, half=False), F("procedure_type", "Type", "select", required=True, options=ch(Procedure, "procedure_type")),
            F("objective", "Objective", "textarea", half=False), F("criteria", "Criteria", "textarea", half=False),
            _grc("control_id", "Control tested (Risk & Compliance)", "Control", "risk.control.view"), _grc("risk_id", "Risk addressed", "Risk", "risk.risk.view"),
            _grc("requirement_id", "Requirement", "Requirement", "risk.compliance.view"), USERF("assigned_to_id", "Responsible auditor"),
            F("evidence_required", "Evidence required", "textarea", half=False), F("hours_planned", "Hours planned", "number"),
            F("design_assessment", "Control design", "select", options=ch(Procedure, "design_assessment"), create=False),
            F("result", "Result", "select", options=ch(Procedure, "result"), create=False), F("result_note", "Exceptions / explanation", "textarea", half=False, create=False),
            F("conclusion", "Conclusion", "textarea", half=False, create=False)],
    columns=[("eng", "Engagement", lambda p: p.engagement.number), ("type", "Type", lambda p: p.get_procedure_type_display()),
             ("ctl", "Control", lambda p: p.control.number if p.control_id else None), ("who", "Auditor", lambda p: _n(p.assigned_to)),
             ("res", "Result", lambda p: p.get_result_display() or None)],
    statuses={"planned": ["in_progress"], "in_progress": ["performed"], "returned": ["in_progress", "performed"], "performed": ["reviewed", "returned"], "reviewed": []},
    reason_on=("returned",), status_perm={"reviewed": "assurance.workpaper.review", "returned": "assurance.workpaper.review"},
    guard=core.procedure_guard, after=core.procedure_after, defaults=_proc_defaults, visible=through_engagement(internal_only=True),
    can_edit=lambda ctx, p: p.status in ("planned", "in_progress", "returned") and not _frozen(p.engagement),
    filters=("engagement_id", "status", "procedure_type", "result", "assigned_to_id"), search=("title", "objective"), related=("engagement", "control", "assigned_to"),
    ordering=("engagement_id", "sequence"), event=_ev)

SAMPLES = Kind(
    "samples", "Sampling", Sample, "assurance.fieldwork.view", "assurance.fieldwork.manage", series="aud_sample", title_field="population",
    desc="Population, size, method and the items selected — reproducible (random selections keep their seed).",
    fields=[ENG(), F("procedure_id", "Procedure", "fk", options=lambda ctx: Procedure.objects.filter(engagement__in=core.visible_engagements(ctx)), label_of=NUMT),
            F("population", "Population (what and where from)", required=True, half=False), F("population_size", "Population size", "int"),
            F("population_items", "Population items (one per line)", "list", half=False), F("sample_size", "Sample size", "int"),
            F("method", "Method", "select", required=True, options=ch(Sample, "method")), F("selection", "Selection / rationale", "textarea", half=False),
            F("period_start", "Sample period from", "date"), F("period_end", "Sample period to", "date"),
            F("results", "Results", "json", half=False, create=False, hint='[{"item": "PO-000123", "result": "exception", "note": "No approval"}]'),
            F("exceptions", "Exceptions found", "int", create=False)],
    columns=[("eng", "Engagement", lambda s: s.engagement.number), ("m", "Method", lambda s: s.get_method_display()),
             ("n", "Sample / population", lambda s: f"{s.sample_size} / {s.population_size}"), ("x", "Exceptions", lambda s: s.exceptions)],
    statuses={"planned": ["selected"], "selected": ["tested"], "tested": []},
    guard=lambda ctx, r, s, to, d: core.require_independent(ctx, s.engagement), defaults=_child_defaults, visible=through_engagement(internal_only=True),
    can_edit=lambda ctx, s: s.status != "tested" and not _frozen(s.engagement), filters=("engagement_id", "method", "status"), related=("engagement",), event=_ev)


def _paper_defaults(ctx, request, data):
    out = _child_defaults(ctx, request, data)
    out["prepared_by"] = ctx.user
    return out


PAPERS = Kind(
    "papers", "Working papers", WorkingPaper, "assurance.workpaper.view", "assurance.workpaper.manage", series="aud_paper",
    desc="Planning notes, test sheets, walkthroughs, process maps, analysis and conclusions. Audit-only; a reviewed paper is locked — corrections are a new version.",
    fields=[ENG(), F("procedure_id", "Procedure", "fk", options=lambda ctx: Procedure.objects.filter(engagement__in=core.visible_engagements(ctx)), label_of=NUMT),
            F("kind", "Type", "select", required=True, options=ch(WorkingPaper, "kind")), F("title", "Title", required=True, half=False),
            F("body", "Content", "textarea", half=False),
            F("structure", "Structured content", "json", half=False,
              hint='Walkthrough: {"process": "…", "person": "…", "system": "…", "input": "…", "activity": "…", "control": "…", "output": "…", "evidence": "…", "exceptions": "…"}'),
            F("evidence_refs", "Evidence references (one per line)", "list", half=False)],
    columns=[("eng", "Engagement", lambda w: w.engagement.number), ("kind", "Type", lambda w: w.get_kind_display()), ("v", "Version", lambda w: w.version),
             ("by", "Prepared by", lambda w: _n(w.prepared_by)), ("rev", "Reviewed by", lambda w: _n(w.reviewed_by))],
    statuses={"draft": ["prepared"], "returned": ["prepared"], "prepared": ["reviewed", "returned"], "reviewed": [], "superseded": []}, reason_on=("returned",),
    status_perm={"reviewed": "assurance.workpaper.review", "returned": "assurance.workpaper.review"}, guard=core.paper_guard, defaults=_paper_defaults,
    visible=through_engagement(internal_only=True),
    can_edit=lambda ctx, w: w.status in ("draft", "returned") and ctx.user.pk == w.prepared_by_id and not _frozen(w.engagement),
    filters=("engagement_id", "kind", "status"), search=("title", "body"), related=("engagement", "prepared_by", "reviewed_by"), event=_ev)

INTERVIEWS = Kind(
    "interviews", "Interviews", Interview, "assurance.fieldwork.view", "assurance.fieldwork.manage", series="aud_interview", title_field="topic",
    desc="Who was interviewed, when, by whom and about what. Notes are restricted to people with working-paper access.",
    fields=[ENG(), F("procedure_id", "Procedure", "fk", options=lambda ctx: Procedure.objects.filter(engagement__in=core.visible_engagements(ctx)), label_of=NUMT),
            USERF("interviewee_id", "Interviewee"), F("interviewee_name", "Interviewee (if not a user)"), F("interviewee_role", "Role"),
            F("held_on", "Date", "date", required=True), USERF("auditor_id", "Auditor"), F("topic", "Topic", required=True, half=False),
            F("notes", "Notes", "textarea", half=False, sensitive="assurance.workpaper.view"), F("evidence_refs", "Evidence references", "list", half=False),
            F("follow_ups", "Follow-up actions", "textarea", half=False), F("sensitive", "Sensitive", "checkbox")],
    columns=[("eng", "Engagement", lambda i: i.engagement.number), ("who", "Interviewee", lambda i: _n(i.interviewee) or i.interviewee_name),
             ("on", "Date", lambda i: i.held_on.isoformat()), ("aud", "Auditor", lambda i: _n(i.auditor))],
    defaults=_child_defaults, visible=lambda ctx, qs: through_engagement(internal_only=True)(ctx, qs if ctx.has("assurance.workpaper.view") else qs.filter(sensitive=False)),
    can_edit=lambda ctx, i: not _frozen(i.engagement), filters=("engagement_id",), related=("engagement", "interviewee", "auditor"), ordering=("-held_on",), event=_ev)


def _req_defaults(ctx, request, data):
    out = _child_defaults(ctx, request, data)
    from apps.users.models import User

    owner = User.objects.filter(pk=data.get("owner_id")).first()
    e = Engagement.objects.get(pk=data["engagement_id"])
    if owner is not None and core.on_team(e, owner):
        raise DomainError("Evidence is requested from the business, not from the audit team.", code="validation_error", details={"owner_id": ["On the audit team."]})
    out["requested_by"] = ctx.user
    return out


REQUESTS = Kind(
    "requests", "Evidence requests", EvidenceRequest, "assurance.fieldwork.view", "assurance.fieldwork.manage", series="aud_request",
    desc="Requested → acknowledged → in progress → submitted → under review → accepted / resubmission → closed. Overdue requests notify, then escalate; they never "
         "become findings without an auditor's assessment.",
    fields=[ENG(), F("procedure_id", "Procedure", "fk", options=lambda ctx: Procedure.objects.filter(engagement__in=core.visible_engagements(ctx)), label_of=NUMT),
            F("title", "Item", required=True, half=False), F("description", "Description", "textarea", half=False),
            F("evidence_required", "Evidence required", "textarea", required=True, half=False), USERF("owner_id", "Owner (business)", required=True),
            F("due_on", "Due", "date", required=True), F("priority", "Priority", "select", options=ch(EvidenceRequest, "priority")),
            F("response", "Owner's response", "textarea", half=False, create=False, edit=False)],
    columns=[("eng", "Engagement", lambda r: r.engagement.number), ("owner", "Owner", lambda r: _n(r.owner)), ("due", "Due", lambda r: r.due_on.isoformat()),
             ("pri", "Priority", lambda r: r.get_priority_display()), ("late", "Overdue", lambda r: r.status in core.OPEN_REQUEST and r.due_on < timezone.localdate())],
    statuses=core.REQUEST_FLOW, guard=core.request_guard, defaults=_req_defaults, on_create=core.request_saved, visible=through_engagement(internal_only=True),
    can_edit=lambda ctx, r: r.status in ("requested", "acknowledged", "in_progress", "resubmission") and not _frozen(r.engagement),
    filters=("engagement_id", "status", "owner_id", "priority"), search=("title",), related=("engagement", "owner"), ordering=("due_on",), event=_ev)


def _evidence_defaults(ctx, request, data):
    out = _child_defaults(ctx, request, data)
    out.update({"uploaded_by": ctx.user, "collected_on": data.get("collected_on") or timezone.localdate()})
    return out


def _visible_docs(ctx):
    from apps.documents import access as doc_access
    from apps.documents.models import Document

    docs = Document.objects.filter(organization=ctx.organization, resource_type__startswith="assurance.").order_by("-created_at")[:300]
    return Document.objects.filter(pk__in=[d.pk for d in docs if doc_access.allowed(ctx, d.resource_type, d.resource_id, "view", d)])


def _evidence_saved(ctx, request, x, data, *rest):
    if not (x.document_id or x.reference.strip()):
        raise DomainError("Link a document or give the system / report reference.", code="validation_error", details={"reference": ["Required."]})
    if x.document_id:
        from apps.documents import access as doc_access

        if not doc_access.allowed(ctx, x.document.resource_type, x.document.resource_id, "view", x.document):
            raise DomainError("You can't reference a document you can't open.", code="forbidden", status_code=403)
    if not x.sha256:
        digest = x.document.versions.order_by("-version").values_list("sha256", flat=True).first() if x.document_id else None
        x.sha256 = digest or core.sha(f"{x.kind}|{x.reference}|{x.collected_on}|{x.title}")
        x.save(update_fields=["sha256", "updated_at"])
    if not rest:
        record(request, "assurance.evidence.added", category="data", module="assurance", resource=x, new={"kind": x.kind, "sha256": x.sha256})


def _evidence_detail(ctx, x):
    if x.classification in core.CONFIDENTIAL or x.engagement.classification in core.CONFIDENTIAL:
        record(None, "assurance.evidence.viewed", category="security", module="assurance", actor=ctx.user, organization=ctx.organization, resource=x, sensitive=True)
        _ev(x, "viewed", None, None, ctx.user, "Confidential evidence viewed")
    hist = []
    cur = x
    while cur.supersedes_id and len(hist) < 20:
        cur = cur.supersedes
        hist.append({"id": str(cur.pk), "version": cur.version, "status": cur.get_status_display(), "at": cur.created_at, "by": _n(cur.uploaded_by)})
    return {"versions": hist, "document": str(x.document_id) if x.document_id else None, "sha256": x.sha256,
            "access_log": [{"by": _n(a.actor), "at": a.created_at} for a in AEvent.objects.filter(record_type="auditevidence", record_id=str(x.pk), kind="viewed")
                           .select_related("actor")[:30]] if not core.is_external(ctx) else []}


EVIDENCE = Kind(
    "evidence", "Evidence index", AuditEvidence, "assurance.evidence.view", "assurance.fieldwork.manage", series="aud_evidence",
    desc="Every item points at a document or system record. Accepted evidence is frozen — a replacement is a new version and the old one is kept. "
         "Views of confidential evidence are logged.",
    fields=[ENG(), F("procedure_id", "Procedure", "fk", options=lambda ctx: Procedure.objects.filter(engagement__in=core.visible_engagements(ctx)), label_of=NUMT),
            F("title", "Evidence", required=True, half=False), F("kind", "Type", "select", required=True, options=ch(AuditEvidence, "kind")),
            F("description", "Description", "textarea", half=False),
            F("document_id", "Document (Documents)", "fk", options=lambda ctx: _visible_docs(ctx), label_of=lambda d: d.title,
              hint="Upload the file on the evidence or engagement, then link it here."),
            F("reference", "System reference"), F("source", "Source"), F("collected_on", "Collected", "date"), USERF("provided_by_id", "Provided by"),
            F("classification", "Classification", "select", options=ch(AuditEvidence, "classification")), F("sha256", "SHA-256 (if computed)"),
            F("shared_externally", "Share with external auditors", "checkbox", sensitive="assurance.engagement.edit")],
    columns=[("eng", "Engagement", lambda x: x.engagement.number), ("kind", "Type", lambda x: x.get_kind_display()), ("v", "Version", lambda x: x.version),
             ("src", "Source", lambda x: x.source or None), ("on", "Collected", lambda x: x.collected_on.isoformat())],
    statuses={"submitted": ["accepted", "rejected"], "rejected": [], "accepted": [], "superseded": []}, reason_on=("rejected",),
    status_perm={"accepted": "assurance.evidence.review", "rejected": "assurance.evidence.review"}, guard=core.evidence_guard, after=core.evidence_after,
    defaults=_evidence_defaults, on_create=_evidence_saved, on_edit=_evidence_saved, detail=_evidence_detail,
    visible=lambda ctx, qs: through_engagement(shared_field="shared_externally")(ctx, qs).filter(**({"status": "accepted"} if core.is_external(ctx) else {})),
    can_edit=lambda ctx, x: x.status == "submitted" and ctx.user.pk == x.uploaded_by_id,
    filters=("engagement_id", "status", "kind", "procedure_id"), search=("title", "reference"), related=("engagement", "uploaded_by"), event=_ev)


# =====================================================================================================================
# FINDINGS & ACTIONS
# =====================================================================================================================
def _finding_defaults(ctx, request, data):
    out = _child_defaults(ctx, request, data)
    out["raised_by"] = ctx.user
    return out


def _finding_detail(ctx, f):
    ext = core.is_external(ctx)
    out = {
        "structure": {"criteria": f.criteria, "condition": f.condition, "cause": f.cause, "effect": f.effect, "risk": f.risk_statement, "recommendation": f.recommendation},
        "responses": [{"id": str(r.pk), "position": r.get_position_display(), "position_key": r.position, "disputes": r.disputes, "explanation": r.explanation,
                       "action_plan": r.action_plan, "target": r.target_date, "by": _n(r.responded_by), "at": r.created_at, "auditor": r.auditor_position,
                       "reviewer_decision": r.reviewer_decision, "status": r.get_status_display()} for r in f.responses.select_related("responded_by")],
        "actions": [{"id": str(a.pk), "number": a.number, "title": a.title, "plan": a.plan, "owner": _n(a.owner), "due": a.due_on, "status": a.get_status_display(),
                     "status_key": a.status, "progress": a.progress} for a in f.actions.select_related("owner")],
        "validations": [{"number": v.number, "result": v.get_result_display(), "test": v.test_performed, "conclusion": v.conclusion, "by": _n(v.auditor),
                         "on": v.performed_on, "evidence": [x.number for x in v.evidence.all()]} for v in f.validations.select_related("auditor")],
        "extensions": [{"number": x.number, "from": x.original_due_on, "to": x.new_due_on, "reason": x.reason, "risk": x.risk, "status": x.get_status_display(),
                        "by": _n(x.requested_by), "decided_by": _n(x.decided_by)} for x in f.extensions.select_related("requested_by", "decided_by")],
        "evidence": [{"id": str(x.pk), "number": x.number, "title": x.title, "status": x.get_status_display()} for x in AuditEvidence.objects.filter(
            Q(finding=f) | Q(action__finding=f)).exclude(status="superseded")],
        "disagreement": f.disagreement or None, "repeat_of": {"id": str(f.repeat_of_id), "number": f.repeat_of.number, "title": f.repeat_of.title} if f.repeat_of_id else None,
        "repeat_candidates": f.repeat_candidates if f.status == "draft" else [],
        "repeats": [{"number": r.number, "engagement": r.engagement.number} for r in f.repeats.select_related("engagement")],
        "rating_factors": f.rating_factors, "due_basis": f.get_due_basis_display(), "original_due": f.original_due_on,
        "me": {"owner": ctx.user.pk == f.owner_id, "on_team": core.on_team(f.engagement, ctx.user), "can_validate": ctx.has("assurance.action.validate")},
    }
    if ext:
        out.pop("repeat_candidates")
    return out


def _finding_visible(ctx, qs):
    qs = through_engagement(shared_field="shared_externally", owner_field="owner")(ctx, qs)
    if core.is_external(ctx) or not ctx.has("assurance.finding.create"):
        qs = qs.exclude(status="draft")  # drafts are the audit team's working material
    return qs


FINDINGS = Kind(
    "findings", "Audit findings", AuditFinding, "assurance.finding.view", "assurance.finding.edit", create_perm="assurance.finding.create", series="aud_finding",
    desc="Criteria, condition, cause, effect, risk and recommendation — kept separate. Issued by a reviewer, not the author; management responds; actions are "
         "validated by audit before closure. Repeat findings are detected and escalated.",
    fields=[ENG(), F("procedure_id", "From procedure", "fk", options=lambda ctx: Procedure.objects.filter(engagement__in=core.visible_engagements(ctx)), label_of=NUMT),
            F("title", "Finding", required=True, half=False), F("category", "Category"),
            F("severity", "Severity", "select", required=True, options=ch(AuditFinding, "severity")),
            F("criteria", "Criteria — what should happen", "textarea", required=True, half=False), F("condition", "Condition — what happened", "textarea", required=True, half=False),
            F("cause", "Cause — why", "textarea", half=False), F("effect", "Effect — impact", "textarea", half=False),
            F("risk_statement", "Risk — why it matters", "textarea", half=False), F("recommendation", "Recommendation", "textarea", half=False),
            F("rating_factors", "Rating factors (1–5)", "json", half=False, hint='{"likelihood": 3, "impact": 4, "control_failure": 4, "regulatory": 2, "security": 1}'),
            F("root_cause_category", "Root cause category", "select", options=ch(AuditFinding, "root_cause_category")),
            F("root_cause_method", "Root cause method", "select", options=ch(AuditFinding, "root_cause_method")),
            F("root_cause_analysis", "Root cause analysis", "json", half=False, hint='{"whys": ["…", "…"]} or {"people": "…", "process": "…", "technology": "…"}'),
            USERF("owner_id", "Management owner"), UNIT, LOC, _grc("control_id", "Control", "Control", "risk.control.view"),
            _grc("risk_id", "Risk (Risk & Compliance)", "Risk", "risk.risk.view"), _grc("requirement_id", "Requirement", "Requirement", "risk.compliance.view"),
            _grc("grc_action_id", "Linked GRC corrective action", "CorrectiveAction", "risk.action.view", create=False),
            F("due_on", "Due (blank = standard by severity)", "date"), F("due_basis", "Due-date basis", "select", options=ch(AuditFinding, "due_basis")),
            F("shared_externally", "Share with external auditors", "checkbox", sensitive="assurance.engagement.edit")],
    columns=[("eng", "Engagement", lambda f: f.engagement.number), ("sev", "Severity", lambda f: f.get_severity_display()), ("owner", "Owner", lambda f: _n(f.owner)),
             ("due", "Due", lambda f: f.due_on.isoformat() if f.due_on else None), ("rep", "Repeat", lambda f: f.repeat_of.number if f.repeat_of_id else None),
             ("late", "Overdue", lambda f: bool(f.due_on and f.due_on < timezone.localdate() and f.status in core.OPEN_FINDING))],
    statuses={"draft": ["open"], "open": ["closed", "accepted_risk"], "management_response": ["action_in_progress", "closed", "accepted_risk"],
              "action_in_progress": ["awaiting_validation", "accepted_risk"], "action_complete": ["awaiting_validation"],
              "awaiting_validation": ["action_in_progress"], "validated": ["closed", "reopened"], "closed": ["reopened"], "accepted_risk": ["reopened"],
              "reopened": ["action_in_progress", "accepted_risk"]},
    reason_on=("reopened", "accepted_risk"),
    status_perm={"open": "assurance.finding.approve", "closed": "assurance.action.validate", "accepted_risk": "assurance.finding.approve",
                 "reopened": "assurance.action.validate"},
    guard=core.finding_guard, after=core.finding_after, defaults=_finding_defaults, on_create=core.finding_saved, on_edit=core.finding_saved, detail=_finding_detail,
    visible=_finding_visible,
    can_edit=lambda ctx, f: f.status == "draft" and core.on_team(f.engagement, ctx.user),
    filters=("engagement_id", "status", "severity", "owner_id", "org_unit_id", "root_cause_category"), search=("title", "condition", "category"),
    related=("engagement", "owner", "repeat_of"), ordering=("-created_at",), event=_ev)


def _action_defaults(ctx, request, data):
    f = AuditFinding.objects.filter(pk=data.get("finding_id"), engagement__in=core.visible_engagements(ctx)).first()
    if f is None:
        raise DomainError("Choose the finding.", code="validation_error", details={"finding_id": ["Required."]})
    if f.status in ("draft", "closed", "accepted_risk"):
        raise DomainError("Actions belong to issued, open findings.", code="invalid_state", status_code=409)
    return {"original_due_on": data.get("due_on")}


ACTIONS = Kind(
    "actions", "Corrective actions", AuditAction, "assurance.action.view", "assurance.action.manage", series="aud_action",
    desc="Management's actions: owner, plan, due date, evidence. 'Complete' is management's claim; audit validates before the finding closes.",
    fields=[F("finding_id", "Finding", "fk", required=True, edit=False, options=lambda ctx: AuditFinding.objects.filter(
                engagement__in=core.visible_engagements(ctx)).exclude(status__in=["draft", "closed", "accepted_risk"]), label_of=NUMT),
            F("title", "Action", required=True, half=False), F("plan", "Plan", "textarea", required=True, half=False), F("root_cause", "Root cause addressed", "textarea", half=False),
            USERF("owner_id", "Responsible (management)", required=True), F("supporting_team", "Supporting team"),
            F("priority", "Priority", "select", options=ch(AuditAction, "priority")), F("dependencies", "Dependencies", "textarea", half=False),
            F("due_on", "Due", "date", required=True, edit=False), F("progress", "Progress %", "int", create=False),
            F("implementation_note", "Implementation", "textarea", half=False, create=False)],
    columns=[("f", "Finding", lambda a: a.finding.number), ("owner", "Owner", lambda a: _n(a.owner)), ("due", "Due", lambda a: a.due_on.isoformat()),
             ("p", "Progress", lambda a: f"{a.progress}%")],
    statuses=core.ACTION_FLOW, reason_on=("cancelled",), status_perm={"cancelled": "assurance.action.validate"}, guard=core.action_guard, after=core.action_after,
    defaults=_action_defaults,
    visible=lambda ctx, qs: qs.filter(Q(finding__engagement__in=core.visible_engagements(ctx)) | Q(owner_id=ctx.user.pk)) if not core.is_external(ctx)
    else qs.filter(finding__engagement__in=core.visible_engagements(ctx), finding__shared_externally=True),
    can_edit=lambda ctx, a: a.status in ("planned", "in_progress", "overdue") and ctx.user.pk in (a.owner_id, a.finding.owner_id),
    filters=("status", "owner_id", "priority"), search=("title", "plan"), related=("finding", "owner"), ordering=("due_on",), event=_ev)


# =====================================================================================================================
# REPORTS, AUDITORS, COMMITTEE
# =====================================================================================================================
def _report_defaults(ctx, request, data):
    if data.get("engagement_id"):
        _child_defaults(ctx, request, data)
        e = Engagement.objects.get(pk=data["engagement_id"])
        if e.status not in ("review", "draft_report", "management_response"):
            raise DomainError("Reports are drafted after fieldwork review.", code="invalid_state", status_code=409)
        live = e.reports.filter(kind=data.get("kind") or "engagement").exclude(status="superseded")
        if live.exists():
            raise DomainError("This engagement already has a report — edit it, or version a final one.", code="duplicate", status_code=409)
        return {"prepared_by": ctx.user, "methodology": (e.methodology_snapshot or {}).get("name", "")}
    if not ctx.has("assurance.committee.view"):
        raise DomainError("Executive and committee reports need audit committee access.", code="forbidden", status_code=403)
    return {"prepared_by": ctx.user}


def _report_visible(ctx, qs):
    eng = core.visible_engagements(ctx)
    q = Q(engagement__in=eng)
    if ctx.has("assurance.committee.view"):
        q |= Q(engagement__isnull=True)
    qs = qs.filter(q)
    return qs.filter(status="final") if core.is_external(ctx) else qs


def _report_detail(ctx, r):
    e = r.engagement
    live = core.report_snapshot(e, r) if (e and r.status != "final") else r.snapshot
    return {"content": live, "sha256": r.sha256 or None, "frozen": r.status == "final", "finalized_by": _n(r.finalized_by), "finalized_on": r.finalized_on,
            "quality": core.quality_checks(e) if e and not core.is_external(ctx) else None,
            "conclusions": core.policy(r.organization).conclusions}


REPORTS = Kind(
    "reports", "Audit reports", AuditReport, "assurance.report.view", "assurance.report.create", series="aud_report",
    desc="Draft → quality review → management review → final approval. A final report is frozen with a content hash; corrections are new versions.",
    fields=[F("engagement_id", "Engagement", "fk", edit=False, options=lambda ctx: core.visible_engagements(ctx).filter(
                status__in=["review", "draft_report", "management_response"]), label_of=NUMT),
            F("kind", "Report type", "select", options=ch(AuditReport, "kind"), edit=False), F("title", "Title", required=True, half=False),
            F("executive_summary", "Executive summary", "textarea", half=False), F("methodology", "Methodology", "textarea", half=False),
            F("overall_conclusion", "Overall conclusion", "select", options=lambda ctx: [tuple(c) for c in core.policy(ctx.organization).conclusions]),
            F("conclusion_rationale", "Why this conclusion", "textarea", half=False), F("positive_observations", "Positive observations", "textarea", half=False),
            F("limitations", "Limitations", "textarea", half=False), F("distribution", "Distribution", "textarea", half=False)],
    columns=[("eng", "Engagement", lambda r: r.engagement.number if r.engagement_id else "—"), ("kind", "Type", lambda r: r.get_kind_display()),
             ("v", "Version", lambda r: r.version), ("c", "Conclusion", lambda r: r.overall_conclusion or None),
             ("fin", "Final", lambda r: r.finalized_on.isoformat() if r.finalized_on else None)],
    statuses=core.REPORT_FLOW, guard=core.report_guard, defaults=_report_defaults, on_create=core.report_saved, on_edit=core.report_saved,
    visible=_report_visible, detail=_report_detail, can_edit=lambda ctx, r: r.status == "draft",
    filters=("status", "kind", "engagement_id"), search=("title",), related=("engagement",), ordering=("-created_at",), event=_ev)


def _auditor_detail(ctx, a):
    eng = Engagement.objects.filter(core.team_q(a.user_id), organization=a.organization).distinct()
    active = eng.exclude(status__in=["closed", "cancelled"])
    from django.db.models import Sum

    from .models import TimeEntry

    year = timezone.localdate().year
    hours = TimeEntry.objects.filter(user_id=a.user_id, organization=a.organization, on__year=year).aggregate(h=Sum("hours"))["h"] or 0
    from .models import TeamMember

    planned = sum(TeamMember.objects.filter(user_id=a.user_id, engagement__in=active).values_list("hours_planned", flat=True))
    return {"active": [{"number": e.number, "title": e.title, "status": e.get_status_display()} for e in active[:20]],
            "capacity": {"hours_year": a.capacity_hours, "planned_open": planned, "logged_this_year": float(hours)},
            "independence_conflicts": TeamMember.objects.filter(user_id=a.user_id, independence="conflict").count()}


AUDITORS = Kind(
    "auditors", "Auditors", AuditorProfile, "assurance.auditor.view", "assurance.auditor.manage", title_field="user",
    desc="Internal and external auditors: skills, certifications, capacity and the areas they managed (independence cooling-off).",
    fields=[USERF("user_id", "Auditor", required=True, edit=False), F("kind", "Type", "select", options=ch(AuditorProfile, "kind")),
            F("firm_id", "Firm (external)", "fk", options=lambda ctx: _imp("apps.relationships.models", "ExternalOrganization").objects.filter(organization=ctx.organization),
              label_of=lambda x: x.legal_name), F("title", "Title"),
            F("skills", "Skills", "multiselect", options=[(s, s.replace("_", " ").capitalize()) for s in (
                "finance", "it", "cybersecurity", "compliance", "procurement", "operations", "data", "legal", "hr", "supply_chain", "project_management", "fraud")]),
            F("certifications", "Certifications (one per line)", "list", half=False), F("capacity_hours", "Capacity (hours / year)", "int"),
            F("managed_units", "Areas managed or operated", "multiselect", half=False, options=lambda ctx: [(str(u.pk), u.name) for u in _imp(
                "apps.organization.models", "OrgUnit").objects.filter(organization=ctx.organization)]),
            F("managed_until", "Managed until", "date"), F("is_active", "Active", "checkbox")],
    columns=[("kind", "Type", lambda a: a.get_kind_display()), ("skills", "Skills", lambda a: ", ".join(a.skills or [])), ("cap", "Capacity", lambda a: a.capacity_hours)],
    detail=_auditor_detail, filters=("kind",), related=("user",), ordering=("kind",), event=_ev)

COMMITTEE = Kind(
    "committee", "Audit committee items", CommitteeItem, "assurance.committee.view", "assurance.committee.manage", series="aud_committee",
    desc="Plans, reports, major and repeat findings, overdue remediation, disagreements and scope limitations for the audit committee. Meetings are held in "
         "Risk & Compliance governance.",
    fields=[F("kind", "Item", "select", required=True, options=ch(CommitteeItem, "kind")), F("title", "Title", required=True, half=False),
            F("summary", "Summary", "textarea", half=False),
            F("engagement_id", "Engagement", "fk", options=lambda ctx: core.visible_engagements(ctx), label_of=NUMT),
            F("meeting_id", "Meeting (governance)", "fk", options=lambda ctx: _imp("apps.grc.models", "GovMeeting").objects.filter(organization=ctx.organization)
              if ctx.has("risk.governance.view") else _imp("apps.grc.models", "GovMeeting").objects.none(), label_of=lambda m: f"{m.number} · {m.title}" if hasattr(m, "title") else m.number),
            F("decision", "Decision / direction", "textarea", half=False, create=False)],
    columns=[("kind", "Item", lambda c: c.get_kind_display()), ("eng", "Engagement", lambda c: c.engagement.number if c.engagement_id else None),
             ("mtg", "Meeting", lambda c: c.meeting.number if c.meeting_id else None)],
    statuses={"proposed": ["tabled"], "tabled": ["noted", "decided"], "decided": ["follow_up"], "noted": [], "follow_up": ["decided"]},
    defaults=lambda ctx, r, d: {"raised_by": ctx.user},
    visible=lambda ctx, qs: qs.filter(Q(engagement__isnull=True) | Q(engagement__in=core.visible_engagements(ctx))),
    filters=("status", "kind"), search=("title",), related=("engagement",), event=_ev)


REGISTRY = Registry("assurance", [UNIVERSE, PLANS, METHODOLOGIES, TEMPLATES, ENGAGEMENTS, LIMITATIONS, PROCEDURES, SAMPLES, PAPERS, INTERVIEWS, REQUESTS,
                                  EVIDENCE, FINDINGS, ACTIONS, REPORTS, AUDITORS, COMMITTEE])

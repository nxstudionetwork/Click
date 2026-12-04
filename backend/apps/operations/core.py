"""Operations services: work lifecycle with control rules (approved SOP versions, required checklists and evidence,
dependencies, review), assignment with conflict detection (partners are not employees), SLA tracking and escalation,
incidents with an independent reviewer, exceptions (critical ones approved by someone else), corrective / preventive
actions verified by someone other than the owner, capacity vs demand, plans and improvements through approval, daily
operations, the control tower and configured KPIs."""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.workflows import engine
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from .models import (ChecklistTemplate, CorrectiveAction, CapacitySlot, Improvement, Incident, Kpi, OperatingPlan, OpsException, OpsPolicy, Process, SlaRule, Sop,
                     WorkEvent, WorkItem)

EVENTS: list = []
OP_TYPES = ("branch", "service", "field", "delivery", "warehouse", "partner", "customer_service", "back_office", "administrative", "technical",
            "facility", "inspection", "maintenance", "event", "launch", "emergency")
OPEN = ("draft", "ready", "assigned", "accepted", "in_progress", "blocked", "pending_review")


def get(qs, pk):
    obj = qs.filter(pk=pk).first()
    if obj is None:
        raise DomainError("Not found.", code="not_found", status_code=404)
    return obj


def policy(org) -> OpsPolicy:
    p, _ = OpsPolicy.objects.get_or_create(organization=org, defaults={"escalation_levels": [{"after_minutes_overdue": 0, "notify": "owner"},
                                                                                             {"after_minutes_overdue": 60, "notify": "manager"},
                                                                                             {"after_minutes_overdue": 240, "notify": "director"}]})
    return p


def num(org, key):
    return ledger.next_number(org, key)


def _dt(v, field):
    if v in (None, ""):
        return None
    d = v if hasattr(v, "tzinfo") else parse_datetime(str(v))
    if d is None:
        raise DomainError("Enter a valid date and time.", code="validation_error", details={field: ["Invalid."]})
    return timezone.make_aware(d) if timezone.is_naive(d) else d


def emit(name, **payload):
    for fn in EVENTS:
        try:
            fn(name, payload)
        except Exception:
            pass


def log(w: WorkItem, kind, summary, actor=None, **data):
    WorkEvent.objects.create(work=w, kind=kind, summary=summary[:300], data={k: str(v) for k, v in data.items()}, actor=actor)


def scoped(ctx, qs, code, owner="owner"):
    s = ctx.scope(code)
    q = s.q(unit="org_unit", owner=owner)
    if not s.org_wide and s.own:
        q |= Q(assignee_id=ctx.user.pk) if hasattr(qs.model, "assignee") else Q()
    return qs.filter(q)


# ---------------------------------------------------------------------------------------------------------------------
# Work
# ---------------------------------------------------------------------------------------------------------------------
def _sla(org, work_type, priority):
    rules = SlaRule.objects.filter(organization=org, is_active=True)
    for r in (rules.filter(work_type=work_type, priority=priority), rules.filter(work_type=work_type, priority=""), rules.filter(work_type="", priority=priority)):
        x = r.first()
        if x:
            return x
    return None


def create_work(request, ctx, d: dict, *, created_by=None) -> WorkItem:
    ctx.require("operations.task.create")
    if not str(d.get("title") or "").strip():
        raise DomainError("Give the work a title.", code="validation_error", details={"title": ["Required."]})
    kind = d.get("kind") or "task"
    if kind not in dict(WorkItem.KINDS):
        raise DomainError("Unknown kind.", code="validation_error")
    if d.get("operation_type") and d["operation_type"] not in OP_TYPES:
        raise DomainError("Unknown operation type.", code="validation_error")
    from apps.locations.models import Branch, Location

    loc = get(Location.objects.filter(organization=ctx.organization), d["location_id"]) if d.get("location_id") else None
    br = get(Branch.objects.filter(organization=ctx.organization), d["branch_id"]) if d.get("branch_id") else None
    if br and loc is None:
        loc = br.location
    if loc is not None and loc.status in ("closed", "decommissioned", "archived"):
        raise DomainError("That location is closed; it can't take new work.", code="closed_location", status_code=409)
    proc = get(Process.objects.filter(organization=ctx.organization, status="approved"), d["process_id"]) if d.get("process_id") else None
    sop = None
    if d.get("sop_id"):
        sop = Sop.objects.filter(organization=ctx.organization, pk=d["sop_id"]).first()
        today = timezone.localdate()
        if sop is None or sop.status != "approved" or (sop.review_on and sop.review_on < today):
            raise DomainError("Only an approved, in-date SOP version can be used.", code="sop_not_approved", status_code=409)
    checklist = []
    if d.get("checklist_template_id"):
        tpl = get(ChecklistTemplate.objects.filter(organization=ctx.organization, is_active=True), d["checklist_template_id"])
        checklist = [{**i, "status": "pending", "note": "", "by": None, "at": None} for i in tpl.items]
    priority = d.get("priority") or "medium"
    rule = _sla(ctx.organization, str(d.get("work_type") or ""), priority)
    now = timezone.now()
    with transaction.atomic():
        w = WorkItem.objects.create(organization=ctx.organization, number=num(ctx.organization, "ops_work"), kind=kind, operation_type=d.get("operation_type") or "branch",
                                    work_type=str(d.get("work_type") or "")[:40], title=str(d["title"])[:200], instructions=str(d.get("instructions") or "")[:5000],
                                    location=loc, branch=br, org_unit_id=d.get("org_unit_id") or (loc.org_unit_id if loc else None) or (ctx.employee.org_unit_id if ctx.employee else None),
                                    service=str(d.get("service") or "")[:30], process=proc, process_version=proc.version if proc else None, sop=sop, priority=priority,
                                    status="ready", owner_id=d.get("owner_id") or request.user.pk, planned_start=_dt(d.get("planned_start"), "plannedStart"),
                                    planned_end=_dt(d.get("planned_end"), "plannedEnd"), due_at=_dt(d.get("due_at"), "dueAt"), sla_rule=rule,
                                    sla_due=(now + timedelta(minutes=rule.completion_minutes)) if rule else None, sla_state="ok" if rule else "none",
                                    related_type=str(d.get("related_type") or "")[:40], related_id=str(d.get("related_id") or "")[:64],
                                    related_label=str(d.get("related_label") or "")[:120], customer_impact=bool(d.get("customer_impact")), checklist=checklist,
                                    cost_reference=str(d.get("cost_reference") or "")[:120], materials_reference=str(d.get("materials_reference") or "")[:200],
                                    asset_reference=str(d.get("asset_reference") or "")[:120], plan_id=d.get("plan_id") or None, created_by=created_by or request.user)
        if d.get("depends_on"):
            w.depends_on.set(WorkItem.objects.filter(organization=ctx.organization, pk__in=d["depends_on"]))
        log(w, "created", f"{w.get_kind_display()} created", request.user, sla=w.sla_due or "")
    emit("OperationCreated", work=str(w.pk))
    if d.get("assignee_id") or d.get("partner_id") or d.get("team_id"):
        assign(request, ctx, w, d)
    return w




def conflicts(user_id, start, end, exclude=None):
    if not (user_id and start and end):
        return []
    qs = WorkItem.objects.filter(assignee_id=user_id, status__in=["assigned", "accepted", "in_progress"], planned_start__lt=end, planned_end__gt=start)
    if exclude:
        qs = qs.exclude(pk=exclude)
    return [{"number": x.number, "title": x.title, "from": x.planned_start, "to": x.planned_end} for x in qs[:5]]


def assign(request, ctx, w: WorkItem, d: dict) -> WorkItem:
    ctx.require("operations.task.assign")
    if w.status not in ("ready", "assigned", "blocked", "accepted"):
        raise DomainError(f"Can't assign work that is {w.get_status_display().lower()}.", code="invalid_state", status_code=409)
    start, end = _dt(d.get("planned_start"), "plannedStart") or w.planned_start, _dt(d.get("planned_end"), "plannedEnd") or w.planned_end
    old = {"assignee": str(w.assignee or w.partner or w.team or "")}
    if d.get("partner_id"):
        from apps.partners.models import Partner

        p = Partner.objects.filter(pk=d["partner_id"]).first()
        if p is None or p.status != "active":
            raise DomainError("That partner isn't active.", code="partner_unavailable", status_code=409)
        w.partner, w.assignee, w.team, w.resource_type = p, None, None, "partner"  # a partner is not an employee — no user permissions are granted
    elif d.get("team_id"):
        w.team_id, w.assignee, w.partner, w.resource_type = d["team_id"], None, None, "team"
    else:
        from apps.users.models import User

        u = User.objects.filter(pk=d.get("assignee_id"), os_account__organization=ctx.organization, is_active=True).first()
        if u is None:
            raise DomainError("Choose an active Business OS user.", code="validation_error", details={"assigneeId": ["Not found."]})
        clash = conflicts(u.pk, start, end, exclude=w.pk)
        if clash and not d.get("override_conflict"):
            raise DomainError(f"{u.full_name or u.email} is already scheduled then.", code="schedule_conflict", status_code=409, details={"conflicts": clash})
        w.assignee, w.partner, w.team = u, None, None
        w.resource_type = d.get("resource_type") or "employee"
    w.planned_start, w.planned_end = start, end
    if w.status == "ready":
        w.status = "assigned"
    w.save()
    log(w, "assigned", f"Assigned to {w.assignee or w.partner or w.team}", request.user, override=bool(d.get("override_conflict")), **old)
    if w.assignee and w.assignee_id != request.user.pk:
        notify(w.assignee, "ops.assignment", f"New work: {w.title}", link=f"/operations/queue?open={w.pk}", module="operations")
    record(request, "operations.work.assigned", category="data", module="operations", resource=w, old=old, new={"to": str(w.assignee or w.partner or w.team)})
    emit("OperationAssigned", work=str(w.pk))
    return w


def _can_act(ctx, w):
    return ctx.scope("operations.task.edit").org_wide or w.assignee_id == ctx.user.pk or w.owner_id == ctx.user.pk or ctx.has("operations.task.assign")


def transition(request, ctx, w: WorkItem, to: str, note="") -> WorkItem:
    if not _can_act(ctx, w):
        raise DomainError("Only the assignee, the owner or a coordinator can change this work.", code="permission_denied", status_code=403)
    if to not in WorkItem.FLOW.get(w.status, set()):
        raise DomainError(f"Can't move work from {w.status} to {to}.", code="invalid_transition", status_code=409)
    pol = policy(w.organization)
    if to == "in_progress":
        pending = [x.number for x in w.depends_on.exclude(status="completed")]
        if pending:
            raise DomainError(f"Waiting on {', '.join(pending)}.", code="dependency_open", status_code=409)
        w.started_at = w.started_at or timezone.now()
    if to == "blocked":
        if not note.strip():
            raise DomainError("Say what is blocking it.", code="validation_error", details={"note": ["Required."]})
        w.blocked_reason = note[:300]
    if to in ("completed", "pending_review"):
        if pol.require_checklist_to_complete:
            missing = [i["label"] for i in w.checklist if i.get("required") and i.get("status") != "done"]
            if missing:
                raise DomainError("Complete the required checklist items first: " + ", ".join(missing[:5]), code="checklist_incomplete", status_code=409)
        need = [i["label"] for i in w.checklist if i.get("required") and i.get("evidence") in ("photo", "signature") and not i.get("evidence_ref")]
        if need:
            raise DomainError("Evidence is required for: " + ", ".join(need[:5]), code="evidence_required", status_code=409)
        if w.kind in ("work_order", "inspection") and to == "completed" and w.status != "pending_review":
            raise DomainError("Work orders and inspections go to review before completion.", code="review_required", status_code=409)
        if to == "completed" and w.status == "pending_review" and w.assignee_id == request.user.pk:
            raise DomainError("Someone other than the person who did the work reviews it.", code="segregation_of_duties", status_code=403)
    old = w.status
    w.status = to
    if to == "completed":
        w.completed_at = timezone.now()
        if w.sla_due:
            w.sla_state = "met" if w.completed_at <= w.sla_due else "breached"
        if note:
            w.result = note[:5000]
    if to == "failed":
        w.result = note[:5000]
    w.save()
    log(w, "status", f"{old} → {to}" + (f": {note[:200]}" if note else ""), request.user)
    emit({"in_progress": "OperationStarted", "blocked": "OperationBlocked", "completed": "OperationCompleted"}.get(to, "OperationChanged"), work=str(w.pk))
    if to == "failed" or (to == "blocked" and w.priority in ("critical", "high")):
        raise_exception(None, w.organization, "quality" if to == "failed" else "missing_resource", f"{w.number}: {w.title} {to}", work=w, priority=w.priority,
                        cause=note, actor=request.user)
    return w


def check_item(request, ctx, w: WorkItem, key: str, status: str, note="", evidence_ref="") -> WorkItem:
    if not _can_act(ctx, w):
        raise DomainError("Only the assignee or owner updates the checklist.", code="permission_denied", status_code=403)
    item = next((i for i in w.checklist if i["key"] == key), None)
    if item is None:
        raise DomainError("Unknown checklist item.", code="not_found", status_code=404)
    if status not in ("done", "failed", "na", "pending"):
        raise DomainError("Unknown status.", code="validation_error")
    if status == "na" and item.get("required"):
        raise DomainError("A required step can't be skipped.", code="validation_error")
    if status == "done" and item.get("evidence") in ("photo", "signature", "note") and not (evidence_ref or note).strip():
        raise DomainError(f"This step needs {item['evidence']} evidence.", code="evidence_required", details={"evidenceRef": ["Required."]})
    item.update(status=status, note=note[:500], evidence_ref=evidence_ref[:200], by=str(request.user), at=timezone.now().isoformat())
    w.save(update_fields=["checklist", "updated_at"])
    if status == "failed":
        raise_exception(None, w.organization, "failed_checklist", f"{w.number}: “{item['label']}” failed", work=w, priority=w.priority,
                        cause=item.get("failure_action") or note, actor=request.user)
    return w


def add_evidence(request, ctx, w: WorkItem, d: dict) -> dict:
    """Tamper-aware: each entry carries a hash of its content and the previous entry's hash (a simple chain)."""
    if not _can_act(ctx, w):
        raise DomainError("Only the assignee or owner adds evidence.", code="permission_denied", status_code=403)
    kind = d.get("kind")
    if kind not in ("photo", "video", "signature", "document", "note", "location"):
        raise DomainError("Choose the evidence kind.", code="validation_error")
    entry = {"kind": kind, "ref": str(d.get("ref") or "")[:200], "note": str(d.get("note") or "")[:500], "at": timezone.now().isoformat(), "by": str(request.user),
             "lat": d.get("lat"), "lng": d.get("lng")}
    prev = w.evidence[-1]["sha256"] if w.evidence else ""
    entry["sha256"] = hashlib.sha256((prev + json.dumps(entry, sort_keys=True, default=str)).encode()).hexdigest()
    w.evidence = [*w.evidence, entry]
    w.save(update_fields=["evidence", "updated_at"])
    log(w, "evidence", f"{kind} evidence added", request.user)
    return entry


def evidence_intact(w: WorkItem) -> bool:
    prev = ""
    for e in w.evidence:
        body = {k: v for k, v in e.items() if k != "sha256"}
        if hashlib.sha256((prev + json.dumps(body, sort_keys=True, default=str)).encode()).hexdigest() != e.get("sha256"):
            return False
        prev = e["sha256"]
    return True


def sla_sweep(org) -> dict:
    """Mark at-risk / breached SLAs and escalate through the configured levels (notifications only; nothing is reassigned)."""
    pol, now = policy(org), timezone.now()
    out = {"at_risk": 0, "breached": 0, "escalated": 0}
    for w in WorkItem.objects.filter(organization=org, status__in=OPEN, sla_due__isnull=False).select_related("sla_rule", "owner", "org_unit")[:5000]:
        total = (w.sla_due - w.created_at).total_seconds() or 1
        used = (now - w.created_at).total_seconds() / total * 100
        state = "breached" if now > w.sla_due else "at_risk" if used >= pol.sla_warn_pct else "ok"
        if state != w.sla_state:
            w.sla_state = state
            w.save(update_fields=["sla_state", "updated_at"])
            out[state] = out.get(state, 0) + 1
            if state == "at_risk":
                emit("SLAAtRisk", work=str(w.pk))
            if state == "breached":
                emit("SLABreached", work=str(w.pk))
                raise_exception(None, org, "sla_breach", f"{w.number}: SLA breached — {w.title}", work=w, priority=w.priority)
        if state == "breached":
            overdue = (now - w.sla_due).total_seconds() / 60
            levels = [i for i, lv in enumerate(pol.escalation_levels or []) if overdue >= lv.get("after_minutes_overdue", 0)]
            lvl = (max(levels) + 1) if levels else 0
            if lvl > w.escalation_level:
                who = pol.escalation_levels[lvl - 1].get("notify")
                target = w.owner if who == "owner" else (w.org_unit.manager if w.org_unit_id and w.org_unit.manager_id else w.owner)
                if target:
                    notify(target, "ops.escalation", f"Escalation L{lvl}: {w.title} is past its SLA", link=f"/operations/queue?open={w.pk}", module="operations")
                w.escalation_level = lvl
                w.save(update_fields=["escalation_level", "updated_at"])
                log(w, "escalated", f"Escalated to level {lvl} ({who})")
                out["escalated"] += 1
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Exceptions, incidents, corrective actions
# ---------------------------------------------------------------------------------------------------------------------
def raise_exception(request, org, kind, title, *, work=None, priority="medium", cause="", actor=None, location=None, owner=None) -> OpsException:
    open_ = OpsException.objects.filter(organization=org, kind=kind, work=work, status__in=["open", "pending_approval", "actioned"]).first() if work else None
    if open_:
        return open_
    e = OpsException.objects.create(organization=org, number=num(org, "ops_exception"), kind=kind, title=title[:200], cause=cause[:5000], priority=priority, work=work,
                                    location=location or (work.location if work else None), org_unit=work.org_unit if work else None,
                                    owner=owner or (work.owner if work else actor), raised_by=actor, deadline=timezone.now() + timedelta(hours=24))
    emit("ExceptionCreated", exception=str(e.pk))
    if e.owner and (actor is None or e.owner_id != getattr(actor, "pk", None)):
        notify(e.owner, "operations.exception", f"Exception: {e.title}", link="/operations/exceptions", module="operations")
    return e


def resolve_exception(request, ctx, e: OpsException, resolution: str) -> OpsException:
    ctx.require("operations.exception.manage")
    if not resolution.strip():
        raise DomainError("Record the resolution.", code="validation_error", details={"resolution": ["Required."]})
    if e.status in ("resolved", "rejected", "pending_approval"):
        raise DomainError("This exception isn't open.", code="invalid_state", status_code=409)
    e.resolution, e.resolved_by = resolution[:5000], request.user
    if e.priority in ("critical", "high"):
        # SoD: a critical / high exception is approved by someone other than the person resolving it.
        e.status = "pending_approval"
        e.approval = engine.submit(request, "operations.exception", title=f"Exception {e.number}: {e.title}", description=resolution[:300],
                                   org_unit=e.org_unit, resource_type="operations.exception", resource_id=str(e.pk))
    else:
        e.status = "resolved"
    e.save()
    record(request, "operations.exception.resolved", category="data", module="operations", resource=e, new={"status": e.status})
    return e


@on_decision("operations.exception")
def _exception_decided(req, outcome):
    e = OpsException.objects.filter(pk=req.resource_id).first()
    if e and e.status == "pending_approval":
        e.status = "resolved" if outcome == "approved" else "actioned"
        e.save(update_fields=["status", "updated_at"])


def create_incident(request, ctx, d: dict) -> Incident:
    ctx.require("operations.incident.create")
    if not str(d.get("title") or "").strip() or d.get("severity") not in ("critical", "high", "medium", "low") or d.get("category") not in dict(Incident.CATEGORIES):
        raise DomainError("Title, category and severity are required.", code="validation_error")
    from apps.locations.models import Location

    loc = get(Location.objects.filter(organization=ctx.organization), d["location_id"]) if d.get("location_id") else None
    i = Incident.objects.create(organization=ctx.organization, number=num(ctx.organization, "ops_incident"), title=str(d["title"])[:200], category=d["category"],
                                severity=d["severity"], description=str(d.get("description") or "")[:5000], location=loc,
                                org_unit_id=(loc.org_unit_id if loc else None) or (ctx.employee.org_unit_id if ctx.employee else None),
                                service=str(d.get("service") or "")[:30], partner_id=d.get("partner_id") or None, owner_id=d.get("owner_id") or request.user.pk,
                                customer_impact=bool(d.get("customer_impact")), partner_impact=bool(d.get("partner_impact")), impact=str(d.get("impact") or "")[:5000],
                                detected_at=_dt(d.get("detected_at"), "detectedAt") or timezone.now(), reported_by=request.user,
                                timeline=[{"at": timezone.now().isoformat(), "by": str(request.user), "entry": "Incident logged"}])
    record(request, "operations.incident.created", category="data", module="operations", resource=i, new={"severity": i.severity})
    emit("IncidentCreated", incident=str(i.pk))
    if i.severity in ("critical", "high"):
        from apps.access.authz import holders_of

        for u in holders_of("operations.incident.manage", ctx.organization)[:15]:
            if u.pk != request.user.pk:
                notify(u, "operations.incident", f"{i.get_severity_display()} incident: {i.title}", link=f"/operations/incidents?open={i.pk}", module="operations")
    return i


def incident_step(request, ctx, i: Incident, to: str, d: dict) -> Incident:
    ctx.require("operations.incident.manage")
    if to not in Incident.FLOW.get(i.status, set()):
        raise DomainError(f"Can't move an incident from {i.status} to {to}.", code="invalid_transition", status_code=409)
    if to == "assigned":
        if not d.get("commander_id") and not d.get("owner_id"):
            raise DomainError("Name the owner or incident commander.", code="validation_error")
        i.owner_id = d.get("owner_id") or i.owner_id
        i.commander_id = d.get("commander_id") or i.commander_id
    if to == "resolved":
        if not str(d.get("resolution") or "").strip():
            raise DomainError("Record the resolution.", code="validation_error", details={"resolution": ["Required."]})
        i.resolution, i.resolved_at = str(d["resolution"])[:5000], timezone.now()
    if to in ("verified", "closed") and i.severity in ("critical", "high") and policy(i.organization).require_review_to_close_critical:
        if request.user.pk in (i.owner_id, i.commander_id):
            raise DomainError("A critical / high incident is verified and closed by an independent reviewer.", code="segregation_of_duties", status_code=403)
        i.reviewer = request.user
    if to == "closed":
        if i.severity in ("critical", "high") and not i.root_cause.get("root"):
            raise DomainError("Record the root cause before closing.", code="root_cause_required", status_code=409)
        i.closed_at = timezone.now()
    if to == "reviewed" and not CorrectiveAction.objects.filter(source_type="incident", source_id=str(i.pk)).exists() and i.severity in ("critical", "high"):
        raise DomainError("Create at least one corrective or preventive action first.", code="capa_required", status_code=409)
    old, i.status = i.status, to
    i.timeline = [*i.timeline, {"at": timezone.now().isoformat(), "by": str(request.user), "entry": f"{old} → {to}" + (f": {d.get('note')}" if d.get("note") else "")}]
    i.save()
    record(request, f"operations.incident.{to}", category="data", module="operations", resource=i)
    emit({"resolved": "IncidentResolved", "assigned": "IncidentEscalated"}.get(to, "IncidentChanged"), incident=str(i.pk))
    return i


def create_capa(request, ctx, d: dict) -> CorrectiveAction:
    ctx.require("operations.quality.manage")
    if d.get("kind") not in ("corrective", "preventive") or d.get("source_type") not in dict(CorrectiveAction._meta.get_field("source_type").choices):
        raise DomainError("Choose the kind and source.", code="validation_error")
    if not str(d.get("action") or "").strip() or not d.get("due_on"):
        raise DomainError("Describe the action and when it is due.", code="validation_error")
    c = CorrectiveAction.objects.create(organization=ctx.organization, number=num(ctx.organization, "ops_capa"), kind=d["kind"], source_type=d["source_type"],
                                        source_id=str(d.get("source_id") or "")[:64], source_label=str(d.get("source_label") or "")[:60], action=str(d["action"])[:5000],
                                        owner_id=d.get("owner_id") or request.user.pk, due_on=d["due_on"])
    emit("CorrectiveActionCreated", capa=str(c.pk))
    return c


def capa_step(request, ctx, c: CorrectiveAction, to: str, d: dict) -> CorrectiveAction:
    flow = {"open": {"in_progress", "done", "cancelled"}, "in_progress": {"done", "cancelled"}, "done": {"verified", "in_progress"}}
    if to not in flow.get(c.status, set()):
        raise DomainError(f"Can't move from {c.status} to {to}.", code="invalid_transition", status_code=409)
    if to == "done":
        if c.owner_id != request.user.pk:
            ctx.require("operations.quality.manage")
        if not (d.get("evidence") or c.evidence):
            raise DomainError("Attach evidence that the action was done.", code="evidence_required", details={"evidence": ["Required."]})
        c.evidence = [*c.evidence, {"note": str(d.get("evidence"))[:500], "at": timezone.now().isoformat(), "by": str(request.user)}]
    if to == "verified":
        ctx.require("operations.quality.manage")
        if c.owner_id == request.user.pk:
            raise DomainError("Someone other than the owner verifies it.", code="segregation_of_duties", status_code=403)
        c.verified_by, c.verified_at = request.user, timezone.now()
    c.status = to
    c.save()
    if to == "verified":
        emit("CorrectiveActionCompleted", capa=str(c.pk))
    return c


# ---------------------------------------------------------------------------------------------------------------------
# Processes, SOPs, plans, improvements — approval by someone else
# ---------------------------------------------------------------------------------------------------------------------
def new_version(request, ctx, model, code, d: dict):
    ctx.require("operations.process.manage")
    prev = model.objects.filter(organization=ctx.organization, code=code).order_by("-version").first()
    if prev and model.objects.filter(organization=ctx.organization, code=code, status="pending_approval").exists():
        raise DomainError("A version is already awaiting approval.", code="duplicate_request", status_code=409)
    if prev and not str(d.get("change_reason") or "").strip() and model is Process:
        raise DomainError("Say why the process changes.", code="validation_error", details={"changeReason": ["Required."]})
    steps = d.get("steps") or []
    if not steps:
        raise DomainError("Add the steps.", code="validation_error", details={"steps": ["Required."]})
    fields = {"name": str(d.get("name") or (prev.name if prev else code))[:150], "steps": steps, "owner_id": d.get("owner_id") or request.user.pk,
              "review_on": d.get("review_on") or None, "created_by": request.user, "status": "pending_approval"}
    if model is Process:
        fields.update(purpose=str(d.get("purpose") or "")[:5000], trigger=str(d.get("trigger") or "")[:200], kpis=d.get("kpis") or [], controls=d.get("controls") or [],
                      change_reason=str(d.get("change_reason") or "")[:300], maturity=d.get("maturity") or (prev.maturity if prev else "manual"))
    else:
        fields.update(safety_notes=str(d.get("safety_notes") or "")[:5000], evidence_requirements=d.get("evidence_requirements") or [], process_id=d.get("process_id") or None)
    with transaction.atomic():
        obj = model.objects.create(organization=ctx.organization, code=code.upper()[:30], version=(prev.version + 1) if prev else 1, **fields)
        obj.approval = engine.submit(request, "operations.process", title=f"{'Process' if model is Process else 'SOP'} {obj.code} v{obj.version}: {obj.name}",
                                     description=fields.get("change_reason") or "New version", resource_type=f"operations.{model.__name__.lower()}",
                                     resource_id=str(obj.pk))
        obj.save(update_fields=["approval", "updated_at"])
    record(request, f"operations.{model.__name__.lower()}.submitted", category="config", module="operations", resource=obj, new={"version": obj.version})
    return obj


@on_decision("operations.process")
def _process_decided(req, outcome):
    for model in (Process, Sop):
        obj = model.objects.filter(pk=req.resource_id).first()
        if obj and obj.status == "pending_approval":
            if outcome == "approved":
                model.objects.filter(organization=obj.organization, code=obj.code, status="approved").update(status="retired")
                obj.status, obj.effective_from = "approved", timezone.localdate()
            else:
                obj.status = "draft"
            obj.save()


@on_decision("operations.plan")
def _plan_decided(req, outcome):
    p = OperatingPlan.objects.filter(pk=req.resource_id).first() or Improvement.objects.filter(pk=req.resource_id).first()
    if p and p.status == "pending_approval":
        p.status = "approved" if outcome == "approved" else ("draft" if isinstance(p, OperatingPlan) else "rejected")
        p.save(update_fields=["status", "updated_at"])


def submit_for_approval(request, ctx, obj, title):
    if obj.status not in ("draft", "idea"):
        raise DomainError("Only a draft can be submitted.", code="invalid_state", status_code=409)
    obj.approval = engine.submit(request, "operations.plan", title=title, description=getattr(obj, "objective", "") or getattr(obj, "problem", ""),
                                 resource_type=f"operations.{type(obj).__name__.lower()}", resource_id=str(obj.pk))
    obj.status = "pending_approval"
    obj.save(update_fields=["approval", "status", "updated_at"])
    return obj


# ---------------------------------------------------------------------------------------------------------------------
# Capacity, daily operations, control tower, KPIs
# ---------------------------------------------------------------------------------------------------------------------
def capacity(org, start, days=7, location=None) -> list[dict]:
    pol = policy(org)
    qs = CapacitySlot.objects.filter(organization=org, date__gte=start, date__lt=start + timedelta(days=days)).select_related("location")
    if location:
        qs = qs.filter(location=location)
    out = []
    for c in qs.order_by("date", "location__code")[:2000]:
        demand = c.expected_demand if c.expected_demand is not None else c.reserved
        util = round((c.used + c.reserved) * 100 / c.available) if c.available else None
        need = round(demand * 100 / c.available) if c.available and demand is not None else None
        state = "shortage" if (need or 0) > 100 else "warning" if (util or 0) >= pol.capacity_warn_pct or (need or 0) >= pol.capacity_warn_pct else \
            "underused" if util is not None and util < pol.capacity_low_pct else "ok"
        out.append({"id": str(c.pk), "date": c.date, "location": c.location.code, "location_name": c.location.name, "service": c.service, "resource_type": c.resource_type,
                    "unit": c.unit, "available": c.available, "reserved": c.reserved, "used": c.used, "remaining": max(c.available - c.used - c.reserved, 0),
                    "expected_demand": c.expected_demand, "utilization_pct": util, "demand_pct": need, "state": state, "source": c.source})
    return out


def daily(ctx) -> dict:
    org, now = ctx.organization, timezone.now()
    today, tomorrow = timezone.localdate(), timezone.localdate() + timedelta(days=1)
    w = scoped(ctx, WorkItem.objects.filter(organization=org), "operations.task.view")
    td = w.filter(Q(planned_start__date=today) | Q(due_at__date=today) | Q(status__in=["in_progress", "blocked"]))
    return {"as_of": now, "today": {"planned": td.filter(status__in=["ready", "assigned", "accepted"]).count(), "active": td.filter(status="in_progress").count(),
                                     "completed": w.filter(completed_at__date=today).count(), "blocked": td.filter(status="blocked").count(),
                                     "delayed": w.filter(status__in=OPEN, due_at__lt=now).count(), "critical": td.filter(priority="critical").exclude(status__in=["completed", "cancelled"]).count(),
                                     "inspections": td.filter(kind="inspection").count(), "site_visits": td.filter(kind__in=["field", "site_visit"]).count()},
            "incidents_open": Incident.objects.filter(organization=org).exclude(status__in=["closed", "reviewed"]).count(),
            "exceptions_open": OpsException.objects.filter(organization=org, status__in=["open", "actioned", "pending_approval"]).count(),
            "tomorrow": {"planned": w.filter(Q(planned_start__date=tomorrow) | Q(due_at__date=tomorrow)).exclude(status__in=["completed", "cancelled"]).count(),
                         "capacity": [c for c in capacity(org, tomorrow, 1) if c["state"] in ("shortage", "warning")]},
            "freshness": "Live from Business OS records at the time of the request; source modules may lag."}


def control_tower(ctx) -> dict:
    """Operations + Inventory + Supply Chain + Support + Locations in one view, each block from its source module."""
    org, now = ctx.organization, timezone.now()
    out = {"as_of": now, "operations": daily(ctx)["today"], "blocks": []}
    w = WorkItem.objects.filter(organization=org, status__in=OPEN)
    out["sla"] = {"at_risk": w.filter(sla_state="at_risk").count(), "breached": w.filter(sla_state="breached").count()}
    out["by_location"] = [{"location": r["location__code"], "name": r["location__name"], "open": r["n"], "breached": r["b"], "critical": r["c"]}
                          for r in w.exclude(location__isnull=True).values("location__code", "location__name").annotate(
                              n=Count("pk"), b=Count("pk", filter=Q(sla_state="breached")), c=Count("pk", filter=Q(priority="critical"))).order_by("-b", "-n")[:15]]
    if ctx.has("inventory.stock.view"):
        from apps.inventory.models import FulfillmentOrder

        f = FulfillmentOrder.objects.filter(organization=org)
        out["blocks"].append({"key": "inventory", "label": "Fulfillment (Inventory)", "items": {"backordered": f.filter(status="backordered").count(),
                                                                                                 "picking": f.filter(status="picking").count()}})
    if ctx.has("supply_chain.shipment.view"):
        from apps.supplychain.models import LogisticsException, Shipment

        out["blocks"].append({"key": "supply_chain", "label": "Shipments (Supply Chain)", "items": {
            "in_transit": Shipment.objects.filter(organization=org, status__in=["in_transit", "out_for_delivery"]).count(),
            "exceptions": LogisticsException.objects.filter(organization=org).exclude(status__in=["resolved", "closed"]).count()}})
    if ctx.has("cx.ticket.view"):
        from apps.support.models import SupportTicket

        out["blocks"].append({"key": "support", "label": "Customer Support", "items": {"open": SupportTicket.objects.exclude(status__in=["resolved", "closed"]).count(),
                                                                                        "urgent": SupportTicket.objects.filter(priority="urgent").exclude(
                                                                                            status__in=["resolved", "closed"]).count()}})
    if ctx.has("operations.order.view"):
        from apps.orders.models import Order

        stale = Order.objects.filter(status__in=["placed", "confirmed", "preparing"], created_at__lt=now - timedelta(minutes=45)).count()
        out["blocks"].append({"key": "orders", "label": "Customer orders", "items": {"stale_over_45m": stale}})
    if ctx.has("locations.location.view"):
        from apps.locations.models import Blackout, Branch

        out["blocks"].append({"key": "locations", "label": "Locations", "items": {
            "branches_temporarily_closed": Branch.objects.filter(organization=org, status="temporarily_closed").count(),
            "active_blackouts": Blackout.objects.filter(organization=org, starts_at__lte=now).filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now)).count()}})
    out["incidents"] = [{"id": str(i.pk), "number": i.number, "title": i.title, "severity": i.severity, "status": i.status, "location": i.location.code if i.location_id else None}
                        for i in Incident.objects.filter(organization=org).exclude(status__in=["closed", "reviewed"]).select_related("location")[:10]]
    return out


def _range(days):
    return timezone.now() - timedelta(days=days)


KPI_FORMULAS = {
    "sla_compliance_pct": ("SLA met ÷ completed with SLA", lambda org, d: _ratio(WorkItem.objects.filter(organization=org, completed_at__gte=_range(d), sla_state="met").count(),
                                                                              WorkItem.objects.filter(organization=org, completed_at__gte=_range(d), sla_state__in=["met", "breached"]).count())),
    "first_time_right_pct": ("Passed quality first time ÷ quality-checked", lambda org, d: _ratio(
        WorkItem.objects.filter(organization=org, completed_at__gte=_range(d), quality_result="pass").count(),
        WorkItem.objects.filter(organization=org, completed_at__gte=_range(d)).exclude(quality_result="").count())),
    "completion_rate_pct": ("Completed ÷ (completed + failed + cancelled)", lambda org, d: _ratio(
        WorkItem.objects.filter(organization=org, updated_at__gte=_range(d), status="completed").count(),
        WorkItem.objects.filter(organization=org, updated_at__gte=_range(d), status__in=["completed", "failed", "cancelled"]).count())),
    "incidents": ("Incidents logged", lambda org, d: Incident.objects.filter(organization=org, detected_at__gte=_range(d)).count()),
    "exceptions": ("Exceptions raised", lambda org, d: OpsException.objects.filter(organization=org, created_at__gte=_range(d)).count()),
    "overdue_capa": ("Corrective actions overdue", lambda org, d: CorrectiveAction.objects.filter(organization=org, status__in=["open", "in_progress"],
                                                                                                due_on__lt=timezone.localdate()).count()),
    "avg_completion_hours": ("Average hours from start to completion", lambda org, d: _avg_hours(org, d)),
}


def _ratio(a, b):
    return round(Decimal(a) * 100 / b, 1) if b else None


def _avg_hours(org, d):
    rows = WorkItem.objects.filter(organization=org, completed_at__gte=_range(d), started_at__isnull=False).values_list("started_at", "completed_at")[:5000]
    hrs = [(c - s).total_seconds() / 3600 for s, c in rows]
    return round(Decimal(sum(hrs) / len(hrs)), 1) if hrs else None


def kpis(org, days=30) -> list[dict]:
    out = []
    for k in Kpi.objects.filter(organization=org, is_active=True):
        f = KPI_FORMULAS.get(k.formula)
        val = f[1](org, days) if f else None
        status = None
        if val is not None and k.target is not None:
            good = val >= k.target if k.higher_is_better else val <= k.target
            warn = k.threshold is not None and ((val < k.threshold) if k.higher_is_better else (val > k.threshold))
            status = "on_target" if good else ("critical" if warn else "below_target")
        out.append({"key": k.key, "name": k.name, "definition": k.definition, "formula": k.formula, "value": val, "target": k.target, "threshold": k.threshold,
                    "status": status, "owner": str(k.owner) if k.owner_id else None, "frequency": k.frequency})
    return out


def bottlenecks(org) -> list[dict]:
    now = timezone.now()
    out = []
    for r in WorkItem.objects.filter(organization=org, status="blocked").values("location__code", "blocked_reason").annotate(n=Count("pk")).order_by("-n")[:8]:
        out.append({"where": r["location__code"] or "—", "why": r["blocked_reason"] or "blocked", "count": r["n"], "kind": "blocked work"})
    for r in WorkItem.objects.filter(organization=org, status="pending_review", updated_at__lt=now - timedelta(hours=24)).values("process__name").annotate(n=Count("pk"))[:5]:
        out.append({"where": r["process__name"] or "Reviews", "why": "waiting for review > 24 h", "count": r["n"], "kind": "approval / review"})
    from apps.workflows.models import ApprovalRequest

    stuck = ApprovalRequest.objects.filter(organization=org, status="pending", created_at__lt=now - timedelta(hours=48), policy__module="operations").count() \
        if hasattr(ApprovalRequest, "policy") else 0
    if stuck:
        out.append({"where": "Approvals", "why": "operations approvals pending > 48 h", "count": stuck, "kind": "approval"})
    return out

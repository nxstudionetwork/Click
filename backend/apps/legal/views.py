"""Legal API (/api/v1/os/legal/*): command center, contract workspace and actions (versions, checklist, risk confirmation,
approval, signature, execution, amendment / renewal, termination), obligation evidence, analytics and settings. Registers
are served under r/<kind>."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView

from . import core
from .models import Contract, Deadline, LegalRequest, Matter, Obligation
from .regs import REGISTRY

NAV = [
    ("overview", "Overview", [("home", "Command center", "/legal", None), ("requests", "Legal requests", "/legal/requests", None)]),
    ("contracts", "Contracts", [("contracts", "Contracts", "/legal/contracts", "legal.contract.view"),
                                ("obligations", "Obligations", "/legal/obligations", "legal.obligation.view"),
                                ("renewals", "Renewals & expiry", "/legal/renewals", "legal.contract.view")]),
    ("matters", "Matters", [("matters", "Legal matters", "/legal/matters", "legal.matter.view"), ("deadlines", "Deadlines & notices", "/legal/deadlines", "legal.matter.view"),
                            ("holds", "Legal holds", "/legal/holds", "legal.hold.view"), ("counsel", "External counsel", "/legal/counsel", "legal.counsel.view")]),
    ("library", "Library & entities", [("library", "Templates & clauses", "/legal/library", "legal.template.view"),
                                       ("entities", "Entities & signatories", "/legal/entities", "legal.entity.view"), ("ip", "IP & registrations", "/legal/ip", "legal.ip.view")]),
    ("insight", "Insight", [("analytics", "Legal analytics", "/legal/analytics", "legal.analytics.view")]),
    ("admin", "Administration", [("settings", "Legal settings", "/legal/settings", "legal.settings.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _n(u):
    return (u.full_name or u.email) if u else None


def contract_card(ctx, c: Contract):
    out = {"id": str(c.pk), "number": c.number, "title": c.title, "type": c.contract_type.name, "status": c.status, "status_label": c.get_status_display(),
           "party": c.party, "ends_on": c.ends_on, "risk": c.risk_level, "owner": _n(c.owner), "classification": c.classification,
           "notice_deadline": core.notice_deadline(c), "renewal_type": c.renewal_type, "renewal_decision": c.renewal_decision or None}
    if ctx.has("legal.contract.edit"):
        out["value"] = c.value
    return out


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        today = timezone.localdate()
        out = {"attention": []}
        if ctx.has("legal.contract.view") or core.visible_contracts(ctx).exists():
            cs = core.visible_contracts(ctx).select_related("contract_type", "counterparty", "owner")
            soon = cs.filter(status__in=["active", "expiring"], ends_on__lte=today + timedelta(days=90), ends_on__gte=today)
            out["contracts"] = {"active": cs.filter(status__in=["active", "expiring", "executed"]).count(), "drafting": cs.filter(status__in=core.EDITABLE).count(),
                                "pending_approval": cs.filter(status="pending_approval").count(), "pending_signature": cs.filter(status="pending_signature").count(),
                                "expiring_90": soon.count(), "high_risk": cs.filter(status__in=core.LIVE, risk_level__in=["high", "critical"]).count()}
            out["expiring"] = [contract_card(ctx, c) for c in soon.order_by("ends_on")[:10]]
            auto = [c for c in cs.filter(status__in=["active", "expiring"], renewal_type="automatic", renewal_decision="") if core.notice_deadline(c)
                    and today <= core.notice_deadline(c) <= today + timedelta(days=60)]
            if auto:
                out["attention"].append({"label": f"{len(auto)} auto-renewing contract(s) with a notice deadline in 60 days", "link": "/legal/renewals", "tone": "warning"})
        if ctx.has("legal.obligation.view"):
            ob = REGISTRY.qs(ctx, REGISTRY.kind("obligations"))
            out["obligations"] = {"due_7": ob.filter(status__in=["upcoming", "due"], due_on__lte=today + timedelta(days=7)).count(),
                                  "overdue": ob.filter(status="overdue").count(), "breached": ob.filter(status="breached").count(),
                                  "to_review": ob.filter(status__in=["submitted", "under_review"]).count()}
            if out["obligations"]["overdue"]:
                out["attention"].append({"label": f"{out['obligations']['overdue']} overdue obligation(s)", "link": "/legal/obligations?status=overdue", "tone": "danger"})
        if ctx.has("legal.matter.view"):
            ms = core.visible_matters(ctx)
            out["matters"] = {"open": ms.exclude(status__in=["closed", "lessons"]).count(), "litigation": ms.filter(kind__in=["litigation", "dispute", "claim"])
                              .exclude(status__in=["closed", "lessons"]).count(), "high_risk": ms.filter(risk__in=["high", "critical"]).exclude(status__in=["closed", "lessons"]).count()}
            dl = Deadline.objects.filter(organization=ctx.organization, status="open", due_on__lte=today + timedelta(days=14)).filter(
                Q(matter__in=ms) | Q(contract__in=core.visible_contracts(ctx))).select_related("matter", "contract", "owner").order_by("due_on")
            out["deadlines"] = [{"id": str(d.pk), "title": d.title, "kind": d.get_kind_display(), "due_on": d.due_on, "owner": _n(d.owner),
                                 "of": d.matter.number if d.matter_id else d.contract.number if d.contract_id else None, "overdue": d.due_on < today} for d in dl[:12]]
            late = sum(1 for d in out["deadlines"] if d["overdue"])
            if late:
                out["attention"].append({"label": f"{late} legal deadline(s) passed", "link": "/legal/deadlines", "tone": "danger"})
        if ctx.has("legal.request.manage"):
            rq = REGISTRY.qs(ctx, REGISTRY.kind("requests"))
            out["requests"] = {"new": rq.filter(status__in=["new", "triage"]).count(), "mine": rq.filter(assignee_id=ctx.user.pk).exclude(
                status__in=["resolved", "closed", "rejected"]).count(), "waiting": rq.filter(status="waiting_info").count()}
        out["my_requests"] = [{"id": str(r.pk), "number": r.number, "title": r.title, "status": r.status, "status_label": r.get_status_display()}
                              for r in LegalRequest.objects.filter(organization=ctx.organization, requester=ctx.user).order_by("-created_at")[:5]]
        return Response(out)


class ContractView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        c = core.get_contract(ctx, pk)
        from apps.workflows.models import ApprovalRequest

        appr = {str(a.pk): a for a in ApprovalRequest.objects.filter(pk__in=list((c.approvals or {}).values()))}
        manage = core.can_manage(ctx, c) and ctx.has("legal.contract.edit")
        out = {"contract": contract_card(ctx, c), "can_manage": manage, "purpose": c.purpose, "relation": c.relation,
               "parent": {"id": str(c.parent_id), "number": c.parent.number, "title": c.parent.title} if c.parent_id else None,
               "children": [{"id": str(x.pk), "number": x.number, "title": x.title, "relation": x.relation, "status": x.get_status_display()} for x in c.children.all()],
               "dates": {"signed_on": c.signed_on, "effective_on": c.effective_on, "starts_on": c.starts_on, "ends_on": c.ends_on, "notice_deadline": core.notice_deadline(c)},
               "terms": {"governing_law": c.governing_law, "jurisdiction": c.jurisdiction, "payment_terms": c.payment_terms, "liability_cap": c.liability_cap,
                         "renewal_type": c.get_renewal_type_display(), "notice_days": c.notice_days, "data_processing": c.data_processing, "non_standard": c.non_standard},
               "entity": c.legal_entity.legal_name if c.legal_entity_id else None,
               "risk": {"level": c.risk_level, "score": c.risk_score, "factors": (c.risk_factors or {}).get("factors", []), "suggested": (c.risk_factors or {}).get("suggested"),
                        "confirmed_by": _n(c.risk_confirmed_by)},
               "checklist": [{"item": k, **(c.checklist.get(k) or {})} for k in (c.contract_type.checklist or [])],
               "required_signoffs": [{"key": k, "label": core.SIGNOFFS[k][0]} for k in core.required_signoffs(c)],
               "approvals": [{"signoff": k, "id": v, "status": appr[v].status if v in appr else None} for k, v in (c.approvals or {}).items()],
               "signatures": [{k: s.get(k) for k in ("party", "name", "title", "at", "method", "reference", "version")} for s in c.signatures],
               "versions": [{"id": str(v.pk), "version": v.version, "kind": v.get_kind_display(), "summary": v.summary, "sha256": v.sha256[:16], "author": _n(v.author),
                             "at": v.created_at, "has_document": bool(v.document_id)} for v in c.versions.select_related("author")],
               "integrity": core.integrity(c), "gaps": core.approval_gaps(c) if c.status in core.EDITABLE else [],
               "termination": c.termination or None, "hold": bool(core.on_hold(c.organization, "legal.contract", c.pk)),
               "can_sign": c.status == "pending_signature" and core.signatory_for(ctx, c, request.user) is not None,
               "related": {"procurement": c.procurement_contract.number if c.procurement_contract_id else None,
                           "account": c.account.external.legal_name if c.account_id else None, "project": c.project.number if c.project_id else None}}
        return Response(out)

    def post(self, request, pk, action):
        ctx = self.authz
        c = core.get_contract(ctx, pk)
        d = request.data
        if action == "submit":
            core.submit(request, ctx, c)
        elif action == "version":
            core.add_version(request, ctx, c, d)
        elif action == "checklist":
            core.require_manage(ctx, c)
            if c.status not in core.EDITABLE:
                raise DomainError("The checklist is locked once sent for approval.", code="locked", status_code=409)
            item = str(d.get("item") or "")
            if item not in (c.contract_type.checklist or []):
                raise DomainError("Unknown checklist item.", code="validation_error")
            c.checklist = {**c.checklist, item: {"done": bool(d.get("done")), "note": str(d.get("note") or "")[:300], "by": _n(request.user)}}
            c.save(update_fields=["checklist", "updated_at"])
        elif action == "confirm-risk":
            ctx.require("legal.legal_signoff.approve")
            level = d.get("level")
            if level not in core.RISK_ORDER:
                raise DomainError("Choose a risk level.", code="validation_error")
            if c.status not in core.EDITABLE:
                raise DomainError("Risk is confirmed before approval.", code="locked", status_code=409)
            old, c.risk_level, c.risk_confirmed_by = c.risk_level, level, request.user
            c.save(update_fields=["risk_level", "risk_confirmed_by", "updated_at"])
            core.ev(c, "risk", f"Risk confirmed {level} (suggested {(c.risk_factors or {}).get('suggested')})", request.user)
            record(request, "legal.contract.risk_confirmed", category="data", module="legal", resource=c, old={"risk": old}, new={"risk": level})
        elif action == "sign":
            core.sign(request, ctx, c, d)
        elif action == "execute":
            core.execute(request, ctx, c)
        elif action in ("amendment", "addendum", "renewal"):
            n = core.child(request, ctx, c, action, d)
            return Response({"id": str(n.pk), "number": n.number}, status=201)
        elif action == "renewal-decision":
            core.require_manage(ctx, c)
            dec = d.get("decision")
            if dec not in ("renew", "renegotiate", "not_renew"):
                raise DomainError("Choose renew, renegotiate or do not renew.", code="validation_error")
            if dec == "renew":
                n = core.child(request, ctx, c, "renewal", d)
                return Response({"id": str(n.pk), "number": n.number}, status=201)
            c.renewal_decision = dec
            c.save(update_fields=["renewal_decision", "updated_at"])
            core.ev(c, "renewal", f"Decision: {dec}", request.user)
        elif action == "terminate":
            core.request_termination(request, ctx, c, d)
        elif action == "reassess":
            core.require_manage(ctx, c)
            core.assess(c)
        else:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        c.refresh_from_db()
        return Response(contract_card(ctx, c))


class VersionView(FinView):
    def get(self, request, pk, vid):
        ctx = self.authz
        c = core.get_contract(ctx, pk)
        v = c.versions.filter(pk=vid).first()
        if v is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        prev = c.versions.filter(version__lt=v.version).order_by("-version").first()
        import difflib

        diff = list(difflib.unified_diff((prev.body if prev else "").splitlines(), v.body.splitlines(), lineterm="", n=1))[:400] if v.body else []
        return Response({"version": v.version, "kind": v.get_kind_display(), "body": v.body, "sha256": v.sha256, "diff": diff,
                         "document_id": str(v.document_id) if v.document_id else None})


class ObligationEvidenceView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        o = REGISTRY.get(ctx, REGISTRY.kind("obligations"), pk)
        if ctx.user.pk not in (o.owner_id, o.reviewer_id) and not core.can_manage(ctx, o.contract):
            raise DomainError("Only the owner, the reviewer or the contract manager adds evidence.", code="forbidden", status_code=403)
        kind = request.data.get("kind") or "document"
        ref = str(request.data.get("reference") or "").strip()
        if kind not in ("document", "report", "certificate", "invoice", "system", "approval", "audit") or not ref:
            raise DomainError("Give the evidence type and a reference.", code="validation_error")
        o.evidence = [*o.evidence, {"kind": kind, "reference": ref[:160], "note": str(request.data.get("note") or "")[:300], "by": _n(request.user),
                                    "at": timezone.now().isoformat()}]
        o.save(update_fields=["evidence", "updated_at"])
        core.ev(o, "evidence", f"{kind}: {ref[:80]}", request.user)
        return Response(REGISTRY.row(ctx, REGISTRY.kind("obligations"), o))


class RenewalsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("legal.contract.view")
        today = timezone.localdate()
        days = min(max(int(request.query_params.get("days") or 180), 30), 730)
        cs = core.visible_contracts(ctx).filter(status__in=["active", "expiring", "executed"], ends_on__isnull=False, ends_on__lte=today + timedelta(days=days)).select_related(
            "contract_type", "counterparty", "owner").order_by("ends_on")
        rows = [contract_card(ctx, c) for c in cs]
        return Response({"rows": rows, "days": days, "auto_renewing": sum(1 for r in rows if r["renewal_type"] == "automatic"),
                         "note": "The system never renews or terminates by itself. Decide before the notice deadline."})


class AnalyticsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("legal.analytics.view")
        cs = core.visible_contracts(ctx)
        today = timezone.localdate()
        live = cs.filter(status__in=core.LIVE)
        executed = cs.filter(signed_on__isnull=False)
        cycle = [(c.signed_on - c.created_at.date()).days for c in executed.only("signed_on", "created_at")[:500] if c.signed_on]
        ob = Obligation.objects.filter(contract__in=cs)
        done = ob.filter(status="completed")
        on_time = sum(1 for o in done.only("due_on", "completed_at") if o.completed_at and o.completed_at.date() <= o.due_on)
        out = {"by_status": dict(cs.values_list("status").annotate(n=Count("id"))), "by_type": list(cs.values("contract_type__name").annotate(n=Count("id")).order_by("-n")),
               "by_risk": dict(live.values_list("risk_level").annotate(n=Count("id"))),
               "cycle_days_avg": round(sum(cycle) / len(cycle), 1) if cycle else None,
               "obligations": {"total": ob.count(), "completed_on_time_pct": round(on_time * 100 / done.count()) if done.count() else None,
                               "overdue": ob.filter(status="overdue").count(), "breached": ob.filter(status="breached").count()},
               "renewals_next_12m": [{"month": f"{mo:%b %Y}", "count": live.filter(ends_on__year=mo.year, ends_on__month=mo.month).count()}
                                     for mo in (core._add_months(today.replace(day=1), m) for m in range(12))],
               "matters": dict(core.visible_matters(ctx).values_list("kind").annotate(n=Count("id"))) if ctx.has("legal.matter.view") else None}
        if ctx.has("legal.contract.edit"):
            out["value_live"] = live.aggregate(s=Sum("value"))["s"] or Decimal(0)
        if ctx.has("legal.spend.view"):
            out["spend_reference"] = Matter.objects.filter(pk__in=core.visible_matters(ctx).values("pk")).aggregate(s=Sum("spend_reference"))["s"] or Decimal(0)
        return Response(out)


SETTINGS_FIELDS = ("renewal_reminder_days", "finance_signoff_from", "executive_signoff_from", "strict_sod_from_risk", "obligation_escalation_days", "risk_weights",
                   "retention")


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("legal.settings.view")
        p = core.policy(ctx.organization)
        return Response({**{f: getattr(p, f) for f in SETTINGS_FIELDS}, "can_configure": ctx.has("legal.settings.configure"),
                         "signoffs": [{"key": k, "label": v[0], "permission": v[1]} for k, v in core.SIGNOFFS.items()]})

    def patch(self, request):
        ctx = self.authz
        ctx.require("legal.settings.configure")
        p = core.policy(ctx.organization)
        d, old = request.data, {}
        for f in SETTINGS_FIELDS:
            if f not in d:
                continue
            v = d[f]
            if f in ("renewal_reminder_days", "obligation_escalation_days"):
                try:
                    v = sorted({int(x) for x in (v if isinstance(v, list) else str(v).replace(",", " ").split())}, reverse=f == "renewal_reminder_days")
                except ValueError:
                    raise DomainError("Use whole numbers of days.", code="validation_error", details={f: ["Numbers only."]}) from None
                if not v or any(x <= 0 or x > 730 for x in v):
                    raise DomainError("Days are between 1 and 730.", code="validation_error", details={f: ["1–730."]})
            if f == "strict_sod_from_risk" and v not in core.RISK_ORDER:
                raise DomainError("Unknown risk level.", code="validation_error")
            old[f] = str(getattr(p, f))
            setattr(p, f, v)
        p.save()
        record(request, "legal.settings.updated", category="config", module="legal", old=old, new={k: str(getattr(p, k)) for k in old})
        return self.get(request)

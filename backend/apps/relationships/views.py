"""/api/v1/os/partners/* — Partners & Suppliers. Ownership details are field-protected; bank details never appear
(they stay with the partner app's payout approval and Procurement's bank-change approval); external portal users see
only their own organization's records."""

from __future__ import annotations

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.parsers import CamelCaseJSONParser
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView, _csv, _page

from . import core, extras, quality
from .models import (ComplianceDocument, ComplianceRule, Contact, CorrectiveAction, Dispute, ExternalOrganization, ExternalUser, LifecycleAction, Location,
                     Offboarding, OnboardingCase, OnboardingTemplate, Relationship, RelationshipFlag, ScorecardTemplate, Sla, SlaBreach, SupplierTerms,
                     VerificationCheck)

NAV = [
    ("overview", "Overview", [("home", "Command center", "/partners", None), ("risk", "Risk & flags", "/partners/risk", "partners.risk.view")]),
    ("partner_app", "Partner App", [("accounts", "Partner accounts", "/partners/accounts", "partners.partner.view"),
                                    ("verify", "Waiting for review", "/partners/accounts?status=attention", "partners.verification.approve"),
                                    ("support", "Partner support requests", "/partners/support", "cx.ticket.view|partners.case.view|cx.ticket.edit")]),
    ("directory", "Directory", [("orgs", "Organizations", "/partners/organizations", "partners.organization.view"),
                                ("partners", "Partners", "/partners/relationships?side=partner", "partners.organization.view"),
                                ("suppliers", "Suppliers", "/partners/relationships?side=supplier", "partners.organization.view"),
                                ("carriers", "Carriers & 3PL", "/partners/relationships?side=carrier", "partners.organization.view")]),
    ("lifecycle", "Lifecycle", [("onboarding", "Applications & onboarding", "/partners/onboarding", "partners.onboarding.view"),
                                ("compliance", "Documents & expiry", "/partners/compliance", "partners.compliance.view"),
                                ("actions", "Suspensions & changes", "/partners/lifecycle", "partners.lifecycle.request|partners.lifecycle.approve")]),
    ("performance", "Performance", [("performance", "Scorecards & SLAs", "/partners/performance", "partners.performance.view"),
                                    ("cases", "Corrective actions & disputes", "/partners/cases", "partners.case.view")]),
    ("commercial", "Commercial", [("terms", "Supplier terms", "/partners/terms", "partners.terms.view"),
                                  ("agreements", "Partner commission (Finance)", "/finance/agreements", "finance.commission.view")]),
    ("insight", "Insight", [("analytics", "Analytics & concentration", "/partners/analytics", "partners.analytics.view")]),
    ("portal", "Supplier portal", [("portal", "My orders", "/partners/portal", "partners.portal.use")]),
    ("admin", "Administration", [("settings", "Templates & rules", "/partners/settings", "partners.settings.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _rels(ctx, code="partners.organization.view"):
    s = ctx.require(code)
    qs = Relationship.objects.filter(organization=ctx.organization)
    return qs if s.org_wide else qs.filter(s.q(unit="org_unit", owner="owner", organization=None))


def org_row(o: ExternalOrganization):
    return {"id": str(o.pk), "code": o.code, "name": str(o), "legal_name": o.legal_name, "type": o.get_org_type_display(), "city": o.city, "tax_id": o.tax_id,
            "status": o.status, "risk_level": o.risk_level, "relationships": [{"id": str(r.pk), "kind": r.kind, "kind_label": r.get_kind_display(), "status": r.status}
                                                                               for r in o.relationships.all()]}


def rel_row(r: Relationship):
    return {"id": str(r.pk), "number": r.number, "organization": str(r.external), "organization_id": str(r.external_id), "kind": r.kind,
            "kind_label": r.get_kind_display(), "side": r.side, "status": r.status, "status_label": r.get_status_display(), "stage": r.stage, "category": r.category,
            "risk_level": r.risk_level, "linked": (r.partner.partner_code if r.partner_id else str(r.supplier.code) if r.supplier_id else r.carrier.code if r.carrier_id else None),
            "restrictions": r.restrictions, "owner": r.owner.full_name if r.owner_id else None, "since": r.activated_at}


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        external = ctx.kind == "partner"  # partner logins use the Partner App, not Click's oversight screens
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if not (external and k == "partner_app") and (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm) and not (
                                          a == "home" and not ctx.has("partners.organization.view"))])]})


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("partners.organization.view")
        return Response(quality.home(ctx))


class LookupsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("partners.organization.view")
        from apps.partners.models import Partner
        from apps.procurement.models import Supplier
        from apps.supplychain.models import Carrier

        linked = Relationship.objects.filter(organization=ctx.organization)
        return Response({
            "kinds": [{"value": v, "label": lbl} for v, lbl in Relationship.Kind.choices], "statuses": [{"value": v, "label": lbl} for v, lbl in Relationship.Status.choices],
            "checks": VerificationChecks, "templates": [{"code": t.code, "name": t.name} for t in OnboardingTemplate.objects.filter(organization=ctx.organization)],
            "unlinked_partners": [{"id": str(p.pk), "name": p.business_name or str(p), "status": p.status} for p in Partner.objects.exclude(
                pk__in=linked.filter(partner__isnull=False).values("partner_id"))[:300]],
            "unlinked_suppliers": [{"id": str(s.pk), "name": str(s)} for s in Supplier.objects.filter(organization=ctx.organization).exclude(
                pk__in=linked.filter(supplier__isnull=False).values("supplier_id"))[:300]],
            "unlinked_carriers": [{"id": str(c.pk), "name": c.name} for c in Carrier.objects.filter(organization=ctx.organization).exclude(
                pk__in=linked.filter(carrier__isnull=False).values("carrier_id"))[:300]],
        })


VerificationChecks = [{"value": c, "label": c.replace("_", " ").capitalize()} for c in VerificationCheck.CHECKS]


class OrganizationsView(FinView):
    parser_classes = [CamelCaseJSONParser, MultiPartParser, FormParser]

    def get(self, request):
        ctx = self.authz
        ctx.require("partners.organization.view")
        qs = ExternalOrganization.objects.filter(organization=ctx.organization).prefetch_related("relationships")
        if q := request.query_params.get("q", "").strip():
            qs = qs.filter(Q(legal_name__icontains=q) | Q(trading_name__icontains=q) | Q(code__iexact=q) | Q(tax_id__iexact=q) | Q(pan__iexact=q))
        if st := request.query_params.get("status"):
            qs = qs.filter(status=st)
        if request.query_params.get("export") == "csv":
            ctx.require("partners.organization.export")
            record(request, "partners.organizations.export", category="export", module="partners")
            return _csv([{k: v for k, v in org_row(o).items() if k != "relationships"} for o in qs[:50000]], "organizations")
        return _page(self, qs, org_row)

    def post(self, request):
        if "file" in request.FILES or request.data.get("import"):
            return Response(extras.import_organizations(request, self.authz, request.FILES.get("file"),
                                                        dry_run=str(request.data.get("dry_run", "true")).lower() != "false"))
        if request.data.get("check_duplicates"):
            self.authz.require("partners.organization.create")
            return Response({"duplicates": core.duplicates(self.authz.organization, request.data)})
        if request.data.get("link_existing"):
            self.authz.require("partners.settings.configure")
            return Response({"linked": core.link_existing(self.authz.organization)})
        return Response(org_row(core.create_org(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class OrganizationDetailView(FinView):
    def get(self, request, pk, action=None):
        ctx = self.authz
        ctx.require("partners.organization.view")
        o = core.get(ExternalOrganization.objects.filter(organization=ctx.organization), pk)
        if action == "graph":
            return Response(extras.graph(ctx, o))
        if action:
            raise DomainError("Unknown view.", code="not_found", status_code=404)
        return Response({**org_row(o), "trading_name": o.trading_name, "org_type": o.org_type, "industry": o.industry, "business_category": o.business_category,
                         "registration_number": o.registration_number, "pan": o.pan, "country": o.country, "state": o.state, "address": o.address,
                         "postal_code": o.postal_code, "website": o.website, "domain": o.domain, "phone": o.phone, "email": o.email,
                         "ownership": o.ownership if ctx.has("partners.ownership.view") else None,
                         "contacts": [{"id": str(c.pk), "name": c.name, "designation": c.designation, "phone": c.phone, "email": c.email,
                                       "responsibilities": c.responsibilities, "channel": c.preferred_channel, "active": c.is_active, "has_access": bool(c.user_id)}
                                      for c in o.contacts.all()],
                         "locations": [{"id": str(x.pk), "name": x.name, "kind": x.kind, "city": x.city, "address": x.address, "service_area": x.service_area,
                                        "capacity": x.capacity, "hours": x.operating_hours, "active": x.is_active} for x in o.locations.all()],
                         "relationships_full": [rel_row(r) for r in o.relationships.select_related("partner", "supplier", "carrier", "owner", "external")],
                         "flags": [{"kind": f.kind, "severity": f.severity, "status": f.status, "description": f.description} for f in o.flags.all()[:20]]})

    def patch(self, request, pk):
        ctx = self.authz
        o = core.get(ExternalOrganization.objects.filter(organization=ctx.organization), pk)
        return Response(org_row(core.update_org(request, ctx, o, request.data)))

    def post(self, request, pk, action):
        ctx = self.authz
        o = core.get(ExternalOrganization.objects.filter(organization=ctx.organization), pk)
        d = request.data
        if action == "relationships":
            r = core.create_relationship(request, ctx, o, d)
            return Response(rel_row(r), status=status.HTTP_201_CREATED)
        ctx.require("partners.organization.edit")
        if action == "contacts":
            if not str(d.get("name", "")).strip():
                raise DomainError("Enter the contact's name.", code="validation_error")
            c = Contact.objects.create(external=o, name=str(d["name"])[:150], designation=str(d.get("designation", ""))[:100], phone=str(d.get("phone", ""))[:20],
                                       email=str(d.get("email", ""))[:254], responsibilities=d.get("responsibilities") or [], preferred_channel=d.get("preferred_channel") or "email")
            return Response({"id": str(c.pk)}, status=status.HTTP_201_CREATED)
        if action == "locations":
            x = Location.objects.create(external=o, name=str(d.get("name") or "Location")[:150], kind=d.get("kind") or "branch", address=str(d.get("address", ""))[:300],
                                        city=str(d.get("city", ""))[:80], state=str(d.get("state", ""))[:80], postal_code=str(d.get("postal_code", ""))[:12],
                                        service_area=d.get("service_area") or [], capacity=d.get("capacity") or {}, operating_hours=d.get("operating_hours") or {})
            return Response({"id": str(x.pk)}, status=status.HTTP_201_CREATED)
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class RelationshipsView(FinView):
    def get(self, request):
        ctx = self.authz
        qs = _rels(ctx).select_related("external", "partner", "supplier", "carrier", "owner")
        p = request.query_params
        side = p.get("side")
        if side == "partner":
            qs = qs.filter(kind__in=Relationship.PARTNER_KINDS)
        elif side == "supplier":
            qs = qs.filter(kind__in=Relationship.SUPPLIER_KINDS)
        elif side == "carrier":
            qs = qs.filter(kind__in=Relationship.CARRIER_KINDS)
        for f in ("status", "kind", "risk_level"):
            if v := p.get(f):
                qs = qs.filter(**{f: v})
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(external__legal_name__icontains=q) | Q(number__iexact=q) | Q(category__icontains=q))
        if p.get("export") == "csv":
            ctx.require("partners.organization.export")
            return _csv([rel_row(r) for r in qs[:50000]], f"relationships-{side or 'all'}")
        return _page(self, qs, rel_row)


class RelationshipDetailView(FinView):
    def get(self, request, pk, action=None):
        """Partner 360 / Supplier 360 — sections shown depend on the relationship type and the viewer's permissions."""
        ctx = self.authz
        if action:
            raise DomainError("Unknown view.", code="not_found", status_code=404)
        r = core.get(_rels(ctx).select_related("external", "partner", "supplier", "carrier", "owner"), pk)
        out = {**rel_row(r), "commercial_model": r.commercial_model, "territory": r.territory, "capabilities": r.capabilities, "effective_from": r.effective_from,
               "effective_to": r.effective_to, "responsibilities": r.responsibilities, "readiness": core.readiness(r)}
        case = r.onboarding.order_by("-created_at").first()
        if ctx.has("partners.onboarding.view"):
            out["onboarding"] = {"id": str(case.pk), "number": case.number, "status": case.status, "items": case.items} if case else None
        if ctx.has("partners.compliance.view"):
            out["checks"] = [{"check": c.check_key, "status": c.status, "method": c.method, "evidence": c.evidence, "by": c.checked_by.full_name if c.checked_by_id else None,
                              "at": c.checked_at, "provider": c.provider or None} for c in r.checks.select_related("checked_by")]
            out["required_checks"], out["required_documents"] = core.required_checks(r), core.required_documents(r)
            out["documents"] = [{"id": str(d.pk), "type": d.doc_type, "number": d.number, "expires": d.expires_on, "status": d.status, "document_id": str(d.document_id) if d.document_id else None,
                                 "verified_by": d.verified_by.full_name if d.verified_by_id else None} for d in r.documents.select_related("verified_by")]
            if r.partner_id:
                out["partner_app_documents"] = [{"key": d.key, "status": d.status, "expires": d.expires_on} for d in r.partner.documents.all()]
        if ctx.has("partners.risk.view"):
            ra = r.risk_assessments.order_by("-created_at").first()
            out["risk"] = {"score": ra.score, "level": ra.level, "factors": ra.factors, "mitigation": ra.mitigation, "at": ra.created_at} if ra else None
            out["flags"] = [{"id": str(f.pk), "kind": f.kind, "severity": f.severity, "status": f.status, "description": f.description} for f in r.flags.all()[:20]]
        if ctx.has("partners.performance.view"):
            sc = r.scorecards.order_by("-created_at").first()
            out["scorecard"] = {"overall": sc.overall, "scores": sc.scores, "basis": sc.basis, "period": [sc.period_start, sc.period_end]} if sc else None
            out["measured"] = quality.measured(r, 90)
            out["slas"] = [{"id": str(s.pk), "metric": s.metric, "target": s.target, "unit": s.unit, "direction": s.direction, "status": s.status,
                            "breaches_30d": s.breaches.filter(occurred_at__gte=_ago(30)).count()}
                           for s in r.slas.all()]
        if ctx.has("partners.case.view"):
            out["corrective_actions"] = [{"id": str(c.pk), "number": c.number, "issue": c.issue, "status": c.status, "owner": c.owner.full_name if c.owner_id else None,
                                          "due": c.due_date, "history": c.history} for c in r.corrective_actions.select_related("owner")]
            out["disputes"] = [{"id": str(x.pk), "number": x.number, "issue": x.issue, "amount": x.amount, "status": x.status, "resolution": x.resolution}
                               for x in r.disputes.all()]
            out["complaints"] = quality.complaints(r, 30)
        out["actions"] = [{"id": str(a.pk), "action": a.get_action_display(), "reason": a.reason, "status": a.status, "details": a.details, "effective": a.effective_date,
                           "by": a.requested_by.full_name, "at": a.created_at} for a in r.actions.select_related("requested_by").order_by("-created_at")]
        ob = Offboarding.objects.filter(relationship=r).first()
        out["offboarding"] = {"id": str(ob.pk), "status": ob.status, "checklist": ob.checklist} if ob else None
        if r.supplier_id and ctx.has("partners.terms.view"):
            out["terms"] = [{"id": str(t.pk), "payment_terms_days": t.payment_terms_days, "lead_time_days": t.lead_time_days, "moq": t.moq, "delivery_terms": t.delivery_terms,
                             "discounts": t.discounts, "rebates": t.rebates, "status": t.status, "valid_from": t.valid_from} for t in r.supplier_terms.order_by("-created_at")]
            from apps.procurement.models import PurchaseOrder

            out["purchase_orders"] = [{"number": p.number, "status": p.get_status_display(), "total": p.total, "expected": p.expected_delivery}
                                      for p in PurchaseOrder.objects.filter(supplier=r.supplier).order_by("-created_at")[:20]] if ctx.has("procurement.order.view") else []
        if r.partner_id and ctx.has("finance.commission.view"):
            from apps.finance.models import PartnerAgreement

            out["agreements"] = [{"code": a.code, "model": a.get_commercial_model_display(), "commission_pct": a.commission_pct, "platform_fee_pct": a.platform_fee_pct,
                                  "status": a.status} for a in PartnerAgreement.objects.filter(partner=r.partner).order_by("-created_at")[:10]]
        out["users"] = [{"user": u.user.full_name, "role": u.role, "active": u.is_active} for u in r.users.select_related("user")]
        if r.partner_id:
            out["partner_app_users"] = [{"user": m.user.full_name, "role": m.get_role_display(), "active": m.is_active} for m in r.partner.memberships.select_related("user")]
        return Response(out)

    def post(self, request, pk, action):
        ctx = self.authz
        r = core.get(_rels(ctx).select_related("external", "partner", "supplier", "carrier"), pk)
        d = request.data
        handlers = {
            "onboarding": lambda: core.start_onboarding(request, ctx, r, d.get("template")),
            "item": lambda: core.update_item(request, ctx, core.get(OnboardingCase.objects.filter(relationship=r), d.get("case_id")), d.get("key"), d.get("status"),
                                             str(d.get("note", "")), str(d.get("evidence", ""))),
            "check": lambda: core.record_check(request, ctx, r, d), "document": lambda: core.add_document(request, ctx, r, d),
            "activate": lambda: core.submit_activation(request, ctx, r), "risk": lambda: core.assess_risk(request, ctx, r, d.get("factors"), str(d.get("mitigation", ""))),
            "scorecard": lambda: (ctx.require("partners.performance.manage"), quality.compute_scorecard(r, int(d.get("days") or 90)))[1],
            "sla": lambda: quality.create_sla(request, ctx, r, d), "capa": lambda: quality.open_capa(request, ctx, r, d),
            "dispute": lambda: quality.open_dispute(request, ctx, r, d), "lifecycle": lambda: core.request_action(request, ctx, r, d),
            "terms": lambda: core.propose_terms(request, ctx, r, d), "user": lambda: _link_user(request, ctx, r, d),
        }
        fn = handlers.get(action)
        if fn is None:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        obj = fn()
        return Response({"id": str(getattr(obj, "pk", "")), "number": getattr(obj, "number", None), "approval_id": str(obj.approval_id) if getattr(obj, "approval_id", None) else None},
                        status=status.HTTP_201_CREATED)


def _link_user(request, ctx, r, d):
    """Grant portal access: the account itself is created / managed in Identity & Access; this only links it."""
    ctx.require("partners.organization.edit")
    from apps.users.models import User

    user = User.objects.filter(email__iexact=str(d.get("email", "")).strip()).first()
    if user is None:
        raise DomainError("Create or invite the account in Identity & Access first, then link it here.", code="not_found", status_code=404)
    if hasattr(user, "os_account") and user.os_account.kind == "employee":
        raise DomainError("Click employees can't be linked as external users.", code="validation_error")
    link, _ = ExternalUser.objects.update_or_create(relationship=r, user=user, defaults={"external": r.external, "role": d.get("role") or "operations", "is_active": True})
    record(request, "partners.external_user.linked", category="security", module="partners", resource=r, new={"user": user.email, "role": link.role})
    return link


class SubActionView(FinView):
    """Actions on child records: document verification, SLA breaches, CAPA steps, dispute updates, offboarding steps, flags."""

    def post(self, request, kind, pk):
        ctx = self.authz
        org = ctx.organization
        d = request.data
        if kind == "documents":
            obj = core.verify_document(request, ctx, core.get(ComplianceDocument.objects.filter(relationship__organization=org), pk), d.get("status"), str(d.get("note", "")))
        elif kind == "slas":
            obj = quality.record_breach(request, ctx, core.get(Sla.objects.filter(relationship__organization=org), pk), d)
        elif kind == "capa":
            obj = quality.advance_capa(request, ctx, core.get(CorrectiveAction.objects.filter(organization=org), pk), d)
        elif kind == "disputes":
            obj = quality.update_dispute(request, ctx, core.get(Dispute.objects.filter(organization=org), pk), d)
        elif kind == "offboarding":
            obj = core.offboarding_step(request, ctx, core.get(Offboarding.objects.filter(organization=org), pk), int(d.get("index", -1)), bool(d.get("done")), str(d.get("note", "")))
        elif kind == "flags":
            ctx.require("partners.risk.manage")
            obj = core.get(RelationshipFlag.objects.filter(organization=org), pk)
            if d.get("status") not in ("investigating", "resolved", "dismissed") or (d["status"] != "investigating" and len(str(d.get("resolution", "")).strip()) < 5):
                raise DomainError("Choose investigating, or resolve / dismiss with what was found.", code="validation_error")
            obj.status, obj.resolution, obj.owner = d["status"], str(d.get("resolution", ""))[:500], request.user
            obj.save()
            record(request, "partners.flag.updated", category="data", module="partners", resource=obj, new={"status": obj.status})
        else:
            raise DomainError("Unknown record.", code="not_found", status_code=404)
        return Response({"id": str(obj.pk), "status": getattr(obj, "status", None)})


class ListsView(FinView):
    """Cross-relationship lists: onboarding, compliance expiry, lifecycle actions, performance, cases, terms, flags."""

    def get(self, request, kind):
        ctx = self.authz
        org = ctx.organization
        if kind == "onboarding":
            rels = _rels(ctx, "partners.onboarding.view")
            return Response({"results": [{"relationship_id": str(c.relationship_id), "organization": str(c.relationship.external), "kind": c.relationship.get_kind_display(),
                                          "number": c.number, "status": c.status, "done": sum(1 for i in c.items if i.get("status") in ("done", "waived", "na")),
                                          "total": len(c.items), "readiness": core.readiness(c.relationship)}
                                         for c in OnboardingCase.objects.filter(relationship__in=rels).select_related("relationship__external").order_by("-created_at")[:200]],
                             "applications": [rel_row(r) for r in rels.filter(status__in=["application", "under_review"]).select_related("external", "partner", "supplier", "carrier", "owner")[:200]]})
        if kind == "compliance":
            ctx.require("partners.compliance.view")
            return Response({"results": core.document_expiry(org), "missing": extras.missing_documents(org)})
        if kind == "lifecycle":
            if not (ctx.has("partners.lifecycle.request") or ctx.has("partners.lifecycle.approve")):
                raise DomainError("You don't have access to this.", code="forbidden", status_code=403)
            return Response({"results": [{"id": str(a.pk), "relationship_id": str(a.relationship_id), "organization": str(a.relationship.external), "action": a.get_action_display(),
                                          "reason": a.reason, "status": a.status, "details": a.details, "effective": a.effective_date, "by": a.requested_by.full_name,
                                          "approval_id": str(a.approval_id) if a.approval_id else None, "at": a.created_at}
                                         for a in LifecycleAction.objects.filter(organization=org).select_related("relationship__external", "requested_by").order_by("-created_at")[:300]],
                             "offboarding": [{"id": str(o.pk), "organization": str(o.relationship.external), "status": o.status, "checklist": o.checklist}
                                             for o in Offboarding.objects.filter(organization=org).select_related("relationship__external")]})
        if kind == "performance":
            ctx.require("partners.performance.view")
            rows = []
            for r in _rels(ctx, "partners.performance.view").filter(status__in=["active", "restricted", "temporarily_suspended"]).select_related("external")[:300]:
                sc = r.scorecards.order_by("-created_at").first()
                rows.append({"id": str(r.pk), "organization": str(r.external), "kind": r.get_kind_display(), "side": r.side, "overall": sc.overall if sc else None,
                             "scores": sc.scores if sc else {}, "at": sc.created_at if sc else None,
                             "breaches": SlaBreach.objects.filter(sla__relationship=r).count()})
            return Response({"results": rows, "weights": {t.side: t.weights for t in ScorecardTemplate.objects.filter(organization=org)}})
        if kind == "cases":
            ctx.require("partners.case.view")
            return Response({"capa": [{"id": str(c.pk), "number": c.number, "organization": str(c.relationship.external), "issue": c.issue, "status": c.status,
                                       "owner": c.owner.full_name if c.owner_id else None, "due": c.due_date}
                                      for c in CorrectiveAction.objects.filter(organization=org).select_related("relationship__external", "owner").order_by("-created_at")[:300]],
                             "disputes": [{"id": str(x.pk), "number": x.number, "organization": str(x.relationship.external), "parties": x.get_parties_display(), "issue": x.issue,
                                           "amount": x.amount, "status": x.status, "resolution": x.resolution}
                                          for x in Dispute.objects.filter(organization=org).select_related("relationship__external").order_by("-created_at")[:300]]})
        if kind == "terms":
            ctx.require("partners.terms.view")
            return Response({"results": [{"id": str(t.pk), "relationship_id": str(t.relationship_id), "organization": str(t.relationship.external),
                                          "payment_terms_days": t.payment_terms_days, "lead_time_days": t.lead_time_days, "moq": t.moq, "status": t.status,
                                          "valid_from": t.valid_from} for t in SupplierTerms.objects.filter(relationship__organization=org).select_related("relationship__external")
                                         .order_by("-created_at")[:300]]})
        if kind == "flags":
            ctx.require("partners.risk.view")
            return Response({"results": [{"id": str(f.pk), "kind": f.kind, "severity": f.severity, "status": f.status, "description": f.description,
                                          "relationship_id": str(f.relationship_id) if f.relationship_id else None, "resolution": f.resolution, "at": f.created_at}
                                         for f in RelationshipFlag.objects.filter(organization=org).order_by("-created_at")[:300]],
                             "high_risk": [rel_row(r) for r in _rels(ctx, "partners.risk.view").filter(risk_level__in=["high", "critical"]).select_related(
                                 "external", "partner", "supplier", "carrier", "owner")[:100]]})
        if kind == "analytics":
            ctx.require("partners.analytics.view")
            rels = Relationship.objects.filter(organization=org)
            return Response({"by_kind_status": list(rels.values("kind", "status").annotate(n=Count("id")).order_by("kind")),
                             "activation": {"applied_90d": rels.filter(created_at__gte=_ago(90)).count(), "activated_90d": rels.filter(activated_at__gte=_ago(90)).count()},
                             "concentration": quality.concentration(org), "risk": list(rels.values("risk_level").annotate(n=Count("id"))),
                             "expiring_documents": len([d for d in core.document_expiry(org) if d["days_left"] <= 30])})
        raise DomainError("Unknown list.", code="not_found", status_code=404)

    def post(self, request, kind):
        ctx = self.authz
        if kind == "flags":
            ctx.require("partners.risk.manage")
            return Response({"flagged": quality.detect(ctx.organization)})
        raise DomainError("Unknown list.", code="not_found", status_code=404)


def _ago(days):
    return timezone.now() - timedelta(days=days)


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("partners.settings.view")
        org = ctx.organization
        return Response({"templates": [{"id": str(t.pk), "code": t.code, "name": t.name, "applies_to": t.applies_to, "items": t.items}
                                       for t in OnboardingTemplate.objects.filter(organization=org)],
                         "rules": [{"id": str(x.pk), "name": x.name, "kinds": x.kinds, "country": x.country, "category": x.category, "min_risk": x.min_risk,
                                    "checks": x.required_checks, "documents": x.required_documents, "note": x.note, "active": x.is_active}
                                   for x in ComplianceRule.objects.filter(organization=org)],
                         "scorecards": {t.side: t.weights for t in ScorecardTemplate.objects.filter(organization=org)}})

    def post(self, request):
        ctx = self.authz
        ctx.require("partners.settings.configure")
        org, d = ctx.organization, request.data
        if d.get("kind") == "rule":
            obj = ComplianceRule.objects.create(organization=org, name=str(d.get("name", "Rule"))[:120], kinds=d.get("kinds") or [], country=str(d.get("country", ""))[:2],
                                                category=str(d.get("category", ""))[:80], min_risk=d.get("min_risk") or "", required_checks=d.get("checks") or [],
                                                required_documents=d.get("documents") or [], note=str(d.get("note", ""))[:300])
        elif d.get("kind") == "scorecard":
            w = {k: int(v) for k, v in (d.get("weights") or {}).items() if int(v) > 0}
            if sum(w.values()) != 100:
                raise DomainError("Weights must add up to 100.", code="validation_error")
            obj, _ = ScorecardTemplate.objects.update_or_create(organization=org, side=d.get("side"), defaults={"weights": w})
        elif d.get("kind") == "template":
            items = [{"key": str(i.get("key"))[:40], "label": str(i.get("label"))[:120], "section": str(i.get("section") or "General")[:40], "required": bool(i.get("required"))}
                     for i in d.get("items") or [] if i.get("key") and i.get("label")]
            if not items:
                raise DomainError("Add checklist items.", code="validation_error")
            obj, _ = OnboardingTemplate.objects.update_or_create(organization=org, code=str(d.get("code", "")).strip()[:30], defaults={
                "name": str(d.get("name", ""))[:120], "applies_to": d.get("applies_to") or [], "items": items})
        else:
            raise DomainError("Unknown setting.", code="validation_error")
        record(request, f"partners.settings.{d.get('kind')}", category="config", module="partners", resource=obj, new={"kind": d.get("kind")})
        return Response({"id": str(obj.pk)}, status=status.HTTP_201_CREATED)


class PortalView(FinView):
    def get(self, request):
        ctx = self.authz
        link = quality.portal_link(ctx)
        r = link.relationship
        sc = r.scorecards.order_by("-created_at").first()
        return Response({"organization": str(link.external), "relationship": r.get_kind_display(), "role": link.role, "orders": quality.portal_orders(ctx),
                         "performance": {"overall": sc.overall, "scores": sc.scores} if sc else None,
                         "documents": [{"type": d.doc_type, "status": d.status, "expires": d.expires_on} for d in r.documents.all()]})

    def post(self, request, pk=None, action=None):
        ctx = self.authz
        if action == "confirm":
            po = quality.portal_confirm(request, ctx, pk, request.data)
            return Response({"number": po.number, "status": po.status, "confirmation": po.confirmation})
        raise DomainError("Unknown action.", code="not_found", status_code=404)

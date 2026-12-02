"""Marketing API (/api/v1/os/marketing/*). Customer data appears only as counts and masked samples; exports are
permission-checked and audited; consent is enforced on every send."""

from __future__ import annotations

from datetime import timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView, _csv, _page

from . import core
from .models import (CHANNELS, AbuseFlag, Audience, Campaign, Collaborator, Content, Experiment, Journey, LeadForm, MarketingEvent, Program, Send, Touchpoint)

NAV = [
    ("overview", "Overview", [("home", "Marketing home", "/marketing", None), ("calendar", "Calendar", "/marketing/calendar", "marketing.campaign.view")]),
    ("plan", "Strategy & planning", [("programs", "Plans & programmes", "/marketing/programs", "marketing.plan.view")]),
    ("campaigns", "Campaigns", [("campaigns", "Campaigns", "/marketing/campaigns", "marketing.campaign.view"),
                                ("audiences", "Audiences", "/marketing/audiences", "marketing.audience.view"),
                                ("content", "Content & brand", "/marketing/content", "marketing.content.view"),
                                ("journeys", "Journeys & automation", "/marketing/journeys", "marketing.automation.view")]),
    ("growth", "Growth channels", [("ads", "Sponsored placements", "/marketing/advertising", "marketing.sponsored.view"),
                                   ("referrals", "Referrals, affiliates & events", "/marketing/referrals", "marketing.campaign.view")]),
    ("insight", "Insight", [("analytics", "Analytics & attribution", "/marketing/analytics", "marketing.analytics.view")]),
    ("admin", "Administration", [("settings", "Channels, caps & brand", "/marketing/settings", "marketing.settings.view")]),
]


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _name(u):
    return (u.full_name or u.email) if u else None


def camp_row(c: Campaign):
    return {"id": str(c.pk), "number": c.number, "name": c.name, "kind": c.kind, "kind_label": c.get_kind_display(), "objective": c.objective, "channels": c.channels,
            "status": c.status, "starts_at": c.starts_at, "ends_at": c.ends_at, "budget": c.budget, "click_contribution": c.click_contribution,
            "partner_contribution": c.partner_contribution, "spent": c.spent, "owner": _name(c.owner), "audience": c.audience.name if c.audience_id else None,
            "program": c.program.name if c.program_id else None, "partner": str(c.partner) if c.partner_id else None,
            "promotion": c.promotion.name if c.promotion_id else None, "emergency_stopped": c.emergency_stopped,
            "approval_id": str(c.approval_id) if c.approval_id else None}


def camps(ctx):
    return Campaign.objects.filter(organization=ctx.organization).filter(ctx.scope("marketing.campaign.view").q(unit="org_unit", owner="owner")).select_related(
        "audience", "program", "partner", "promotion", "owner")


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("marketing.campaign.view")
        org, now = ctx.organization, timezone.now()
        c = camps(ctx)
        since = now - timedelta(days=30)
        sends = Send.objects.filter(organization=org, created_at__gte=since)
        tp = Touchpoint.objects.filter(organization=org, occurred_at__gte=since)
        spend = c.filter(status__in=["active", "completed", "paused"]).aggregate(b=Sum("budget"), s=Sum("spent"))
        conv = tp.filter(kind="conversion").aggregate(n=Count("pk"), v=Sum("value"))
        sent = sends.filter(status="sent").count()
        out = {"active": c.filter(status="active").count(), "scheduled": c.filter(status__in=["scheduled", "approved"]).count(),
               "pending_approval": c.filter(status="pending_approval").count(), "spend": spend["s"] or 0, "budget": spend["b"] or 0,
               "sent_30d": sent, "suppressed_30d": sends.filter(status="suppressed").count(), "leads_30d": tp.filter(kind="lead").count(),
               "conversions_30d": conv["n"] or 0, "attributed_value_30d": conv["v"] or 0,
               "label": "Attributed value is a marketing model on order transaction value — not Finance revenue.",
               "attention": []}
        over = [x.number for x in c.filter(status="active") if x.budget and x.spent > x.budget]
        if over:
            out["attention"].append({"label": f"{len(over)} active campaigns over budget", "link": "/marketing/campaigns?status=active", "tone": "warning"})
        flags = AbuseFlag.objects.filter(organization=org, status="open").count()
        if flags:
            out["attention"].append({"label": f"{flags} abuse patterns to investigate", "link": "/marketing/referrals", "tone": "warning"})
        if ctx.has("marketing.sponsored.approve"):
            from apps.discover.models import AdCampaign

            n = AdCampaign.objects.filter(status="in_review").count()
            if n:
                out["attention"].append({"label": f"{n} sponsored placements waiting for review", "link": "/marketing/advertising", "tone": "info"})
        return Response(out)


class LookupsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("marketing.campaign.view")
        from apps.crm import core as crm
        from apps.crm.models import Segment
        from apps.locations.models import Location
        from apps.partners.models import Partner
        from apps.sales.models import Promotion

        org = ctx.organization
        return Response({"types": [{"value": k, "label": v} for k, v in Campaign.TYPES],
                         "channels": [{"value": k, "label": v} for k, v in CHANNELS],
                         "audiences": [{"id": str(a.pk), "name": a.name} for a in Audience.objects.filter(organization=org)],
                         "segments": [{"id": str(s.pk), "name": s.name} for s in Segment.objects.filter(organization=org, is_active=True)],
                         "programs": [{"id": str(p.pk), "name": p.name} for p in Program.objects.filter(organization=org).exclude(status="closed")],
                         "promotions": [{"id": str(p.pk), "name": f"{p.name} ({p.status})"} for p in Promotion.objects.filter(organization=org, status__in=["active", "scheduled"])],
                         "partners": [{"id": str(p.pk), "name": p.business_name} for p in Partner.objects.filter(status="active").order_by("business_name")[:300]],
                         "locations": [{"id": str(x.pk), "name": f"{x.code} · {x.name}"} for x in Location.objects.filter(organization=org, status="active")[:500]],
                         "content": [{"id": str(x.pk), "name": f"{x.title} ({x.status})"} for x in Content.objects.filter(organization=org, status__in=["approved", "published"])],
                         "fields": [{"key": k, "label": v[0], "type": v[1], "ops": crm.OPS[v[1]]} for k, v in crm.FIELDS.items()],
                         "triggers": [{"value": k, "label": v} for k, v in Journey.TRIGGERS],
                         "campaigns_ready": [{"id": str(c.pk), "name": f"{c.number} · {c.name}"} for c in Campaign.objects.filter(
                             organization=org, status__in=["approved", "scheduled", "active"])]})


class ProgramsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("marketing.plan.view")
        qs = Program.objects.filter(organization=ctx.organization).select_related("owner").annotate(n=Count("campaigns"), spent=Sum("campaigns__spent"))
        return _page(self, qs, lambda p: {"id": str(p.pk), "number": p.number, "kind": p.kind, "name": p.name, "objective": p.objective, "business_objective": p.business_objective,
                                          "starts_on": p.starts_on, "ends_on": p.ends_on, "budget": p.budget, "campaigns": p.n, "spent": p.spent or 0, "status": p.status,
                                          "owner": _name(p.owner), "kpis": p.kpis})

    def post(self, request, pk=None, action=None):
        ctx, d = self.authz, request.data
        ctx.require("marketing.plan.manage")
        if pk is None:
            if d.get("kind") not in ("annual", "quarterly", "monthly", "program") or not d.get("name") or not d.get("starts_on") or not d.get("ends_on"):
                raise DomainError("Kind, name and dates are required.", code="validation_error")
            p = Program.objects.create(organization=ctx.organization, number=core.num(ctx.organization, "mkt_program"), kind=d["kind"], name=str(d["name"])[:200],
                                       objective=str(d.get("objective") or "")[:5000], business_objective=str(d.get("business_objective") or "")[:200],
                                       starts_on=d["starts_on"], ends_on=d["ends_on"], budget=d.get("budget") or 0, kpis=d.get("kpis") or [], owner=request.user,
                                       parent_id=d.get("parent_id") or None)
            return Response({"id": str(p.pk), "number": p.number}, status=status.HTTP_201_CREATED)
        p = core.get(Program.objects.filter(organization=ctx.organization), pk)
        if action != "submit" or p.status != "draft":
            raise DomainError("Only a draft can be submitted.", code="invalid_state", status_code=409)
        from apps.workflows import engine

        p.approval = engine.submit(request, "marketing.plan", title=f"{p.get_kind_display()} {p.number}: {p.name}", description=p.objective[:300],
                                   resource_type="marketing.program", resource_id=str(p.pk))
        p.status = "pending_approval"
        p.save(update_fields=["approval", "status", "updated_at"])
        return Response({"status": p.status})


class AudiencesView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("marketing.audience.view")
        qs = Audience.objects.filter(organization=ctx.organization).select_related("segment", "owner")
        return _page(self, qs, lambda a: {"id": str(a.pk), "number": a.number, "name": a.name, "segment": a.segment.name if a.segment_id else None, "rules": a.rules,
                                          "suppressions": a.suppressions, "city": a.city, "estimated_size": a.estimated_size, "estimated_at": a.estimated_at,
                                          "sensitive": a.sensitive, "owner": _name(a.owner)})

    def post(self, request, pk=None, action=None):
        ctx, d = self.authz, request.data
        ctx.require("marketing.audience.manage")
        if pk is None:
            if not str(d.get("name") or "").strip() or not (d.get("segment_id") or d.get("rules")):
                raise DomainError("Name it and choose a segment or rules.", code="validation_error")
            bad = [s for s in (d.get("suppressions") or []) if s not in ("purchased_recently", "subscribed", "contacted_recently", "active_complaint", "internal", "risk_restricted")]
            if bad:
                raise DomainError(f"Unknown suppression: {', '.join(bad)}.", code="validation_error")
            a = Audience(organization=ctx.organization, number=core.num(ctx.organization, "mkt_audience"), name=str(d["name"])[:150], segment_id=d.get("segment_id") or None,
                         rules=d.get("rules") or {}, suppressions=d.get("suppressions") or ["internal"], city=str(d.get("city") or "")[:80],
                         sensitive=bool(d.get("sensitive")), owner=request.user)
            if a.rules:
                core._rule_q(ctx.organization, a.rules)  # validates
            a.save()
            record(request, "marketing.audience.created", category="data", module="marketing", resource=a, new={"rules": a.rules, "suppressions": a.suppressions})
            return Response({"id": str(a.pk), **core.estimate(ctx.organization, a)}, status=status.HTTP_201_CREATED)
        a = core.get(Audience.objects.filter(organization=ctx.organization), pk)
        if action == "estimate":
            return Response(core.estimate(ctx.organization, a))
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class CampaignsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("marketing.campaign.view")
        p = request.query_params
        qs = camps(ctx)
        for f in ("status", "kind"):
            if v := p.get(f):
                qs = qs.filter(**{f: v})
        if v := p.get("channel"):
            qs = qs.filter(channels__contains=[v])
        if q := p.get("q", "").strip():
            qs = qs.filter(Q(number__iexact=q) | Q(name__icontains=q))
        if p.get("calendar"):
            start = timezone.now() - timedelta(days=7)
            qs = qs.filter(ends_at__gte=start).order_by("starts_at")
            content = Content.objects.filter(organization=ctx.organization, publish_on__gte=start).order_by("publish_on")[:200]
            return Response({"campaigns": [camp_row(c) for c in qs[:300]],
                             "content": [{"id": str(x.pk), "title": x.title, "channel": x.channel, "publish_on": x.publish_on, "status": x.status} for x in content]})
        if p.get("export") == "csv":
            ctx.require("marketing.campaign.export")
            record(request, "marketing.campaigns.export", category="export", module="marketing")
            return _csv([{k: v for k, v in camp_row(c).items() if k != "channels"} for c in qs[:20000]], "campaigns")
        return _page(self, qs, camp_row)

    def post(self, request):
        return Response(camp_row(core.create_campaign(request, self.authz, request.data)), status=status.HTTP_201_CREATED)


class CampaignDetailView(FinView):
    def _get(self, pk):
        ctx = self.authz
        ctx.require("marketing.campaign.view")
        return core.get(camps(ctx), pk)

    def get(self, request, pk, action=None):
        c = self._get(pk)
        exps = []
        for e in c.experiments.all():
            rows = core.experiment_results(e)
            exps.append({"id": str(e.pk), "name": e.name, "tests": e.tests, "variants": e.variants, "metric": e.metric, "status": e.status, "winner": e.winner,
                         "results": rows, "significance": core.significance(rows, e.metric)})
        return Response({**camp_row(c), "brief": c.brief, "message": c.message, "utm": c.utm, "kpis": c.kpis, "cities": c.cities, "service": c.service,
                         "content": c.content.title if c.content_id else None, "stop_reason": c.stop_reason, "finance_reference": c.finance_reference,
                         "metrics": core.campaign_metrics(c), "experiments": exps,
                         "journeys": [{"id": str(j.pk), "name": j.name, "status": j.status} for j in c.journeys.all()],
                         "next": sorted(Campaign.FLOW.get(c.status, set()))})

    def patch(self, request, pk):
        ctx, c, d = self.authz, self._get(pk), request.data
        ctx.require("marketing.campaign.edit")
        if c.status in ("active", "completed", "archived") and any(k in d for k in ("audience_id", "channels", "budget")):
            raise DomainError("Audience, channels and budget can't change on a live campaign — pause and re-approve.", code="locked", status_code=409)
        old = {}
        for f in ("brief", "message", "kpis", "cities"):
            if f in d:
                old[f] = getattr(c, f)
                setattr(c, f, d[f] or ({} if f in ("brief", "message") else []))
        for f in ("audience_id", "content_id", "program_id"):
            if f in d:
                old[f] = str(getattr(c, f) or "")
                setattr(c, f, d[f] or None)
        if "channels" in d:
            c.channels = d["channels"] or c.channels
        if "budget" in d:
            c.budget = d["budget"]
        if "spent" in d or "finance_reference" in d:
            c.spent = d.get("spent", c.spent)
            c.finance_reference = str(d.get("finance_reference") or c.finance_reference)[:60]
        if c.status in ("approved", "scheduled") and any(k in d for k in ("audience_id", "budget", "channels", "message")):
            c.status = "planning"  # a material change after approval needs a new approval
        c.save()
        record(request, "marketing.campaign.changed", category="data", module="marketing", resource=c, old={k: str(v) for k, v in old.items()},
               new={k: str(v) for k, v in d.items()})
        return Response(camp_row(c))

    def post(self, request, pk, action=None):
        ctx, c, d = self.authz, self._get(pk), request.data
        if action == "submit":
            return Response(camp_row(core.submit_campaign(request, ctx, c)))
        if action == "step":
            return Response(camp_row(core.step(request, ctx, c, str(d.get("to") or ""), str(d.get("reason") or ""))))
        if action == "run":
            return Response(core.run_campaign(request, ctx, c))
        if action == "stop":
            return Response(camp_row(core.emergency_stop(request, ctx, c, str(d.get("reason") or ""))))
        if action == "experiment":
            ctx.require("marketing.campaign.edit")
            vs = d.get("variants") or []
            if len(vs) < 2 or not str(d.get("name") or "").strip():
                raise DomainError("Name the test and give at least two variants.", code="validation_error")
            e = Experiment.objects.create(organization=ctx.organization, campaign=c, name=str(d["name"])[:150], tests=d.get("tests") or "copy",
                                          variants=[{**v, "key": v.get("key") or chr(65 + i)} for i, v in enumerate(vs)], metric=d.get("metric") or "conversion",
                                          status="running")
            return Response({"id": str(e.pk)}, status=status.HTTP_201_CREATED)
        if action == "winner":
            ctx.require("marketing.campaign.edit")
            e = core.get(c.experiments.all(), d.get("experiment_id"))
            from apps.workflows import engine

            e.winner, e.status = str(d.get("winner") or "")[:10], "winner_pending"
            e.approval = engine.submit(request, "marketing.plan", title=f"Deploy variant {e.winner} of {e.name}", description=str(core.significance(core.experiment_results(e), e.metric)),
                                       resource_type="marketing.experiment", resource_id=str(e.pk))
            e.save()
            return Response({"status": e.status})
        if action == "touch":
            ctx.require("marketing.campaign.edit")
            if d.get("kind") not in ("impression", "click", "lead", "signup"):
                raise DomainError("Unknown touch.", code="validation_error")
            Touchpoint.objects.create(organization=ctx.organization, campaign=c, kind=d["kind"], channel=d.get("channel") or "", occurred_at=timezone.now(),
                                      collaborator_id=d.get("collaborator_id") or None, dedupe_key=str(d.get("dedupe_key") or "")[:80])
            return Response({"ok": True}, status=status.HTTP_201_CREATED)
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class ContentView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("marketing.content.view")
        qs = Content.objects.filter(organization=ctx.organization).select_related("owner", "campaign")
        for f in ("status", "kind"):
            if v := request.query_params.get(f):
                qs = qs.filter(**{f: v})
        if request.query_params.get("brand"):
            qs = qs.filter(is_brand_asset=True)
        return _page(self, qs, lambda x: {"id": str(x.pk), "kind": x.kind, "title": x.title, "body": x.body, "status": x.status, "version": x.version, "owner": _name(x.owner),
                                          "campaign": x.campaign.name if x.campaign_id else None, "is_brand_asset": x.is_brand_asset, "needs_legal": x.needs_legal,
                                          "expires_on": x.expires_on, "usage_rights": x.usage_rights, "reviews": x.reviews, "tags": x.tags, "channel": x.channel,
                                          "publish_on": x.publish_on, "next": sorted(Content.FLOW.get(x.status, set()))})

    def post(self, request, pk=None, action=None):
        ctx, d = self.authz, request.data
        if pk is None:
            ctx.require("marketing.content.create")
            if d.get("kind") not in dict(Content.KINDS) or not str(d.get("title") or "").strip():
                raise DomainError("Kind and title are required.", code="validation_error")
            x = Content.objects.create(organization=ctx.organization, kind=d["kind"], title=str(d["title"])[:200], body=str(d.get("body") or "")[:20000],
                                       document_id=d.get("document_id") or None, campaign_id=d.get("campaign_id") or None, is_brand_asset=bool(d.get("is_brand_asset")),
                                       tags=d.get("tags") or [], usage_rights=str(d.get("usage_rights") or "")[:200], expires_on=d.get("expires_on") or None,
                                       needs_legal=bool(d.get("needs_legal")), owner=request.user, channel=d.get("channel") or "", publish_on=d.get("publish_on") or None)
            return Response({"id": str(x.pk)}, status=status.HTTP_201_CREATED)
        x = core.get(Content.objects.filter(organization=ctx.organization), pk)
        if action == "step":
            if x.owner_id == request.user.pk and d.get("to") in ("internal_review",):
                ctx.require("marketing.content.edit")
            return Response({"status": core.content_step(request, ctx, x, str(d.get("to") or ""), str(d.get("note") or "")).status})
        raise DomainError("Unknown action.", code="not_found", status_code=404)


class JourneysView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("marketing.automation.view")
        qs = Journey.objects.filter(organization=ctx.organization).select_related("campaign", "owner").annotate(
            runs_active=Count("runs", filter=Q(runs__status__in=["running", "waiting"])), runs_goal=Count("runs", filter=Q(runs__status="goal")),
            runs_total=Count("runs"))
        return _page(self, qs, lambda j: {"id": str(j.pk), "name": j.name, "trigger": j.trigger, "trigger_config": j.trigger_config, "steps": j.steps, "goal": j.goal,
                                          "status": j.status, "version": j.version, "campaign": j.campaign.name if j.campaign_id else None, "owner": _name(j.owner),
                                          "active": j.runs_active, "goal_reached": j.runs_goal, "total": j.runs_total})

    def post(self, request, pk=None, action=None):
        ctx, d = self.authz, request.data
        ctx.require("marketing.automation.manage")
        if pk is None:
            if d.get("trigger") not in dict(Journey.TRIGGERS) or not d.get("steps") or not str(d.get("name") or "").strip():
                raise DomainError("Name, trigger and steps are required.", code="validation_error")
            for s in d["steps"]:
                if s.get("type") not in ("wait", "condition", "send", "goal", "exit"):
                    raise DomainError(f"Unknown step type {s.get('type')}.", code="validation_error")
                if s["type"] == "send" and s.get("channel") not in core.CONSENT_PURPOSE:
                    raise DomainError("Journey messages go through owned channels (in-app, push, email, SMS, WhatsApp).", code="validation_error")
            j = Journey.objects.create(organization=ctx.organization, name=str(d["name"])[:150], trigger=d["trigger"], trigger_config=d.get("trigger_config") or {},
                                       steps=d["steps"], goal=str(d.get("goal") or "")[:120], campaign_id=d.get("campaign_id") or None, owner=request.user)
            return Response({"id": str(j.pk)}, status=status.HTTP_201_CREATED)
        j = core.get(Journey.objects.filter(organization=ctx.organization), pk)
        if action == "activate":
            if j.campaign_id and j.campaign.status not in ("approved", "active", "scheduled"):
                raise DomainError("Its campaign must be approved first.", code="not_approved", status_code=409)
            if j.campaign_id is None:
                raise DomainError("Link the journey to an approved campaign (approval and budget control).", code="validation_error")
            j.status = "active"
        elif action == "pause":
            j.status = "paused"
        else:
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        j.save(update_fields=["status", "updated_at"])
        record(request, f"marketing.journey.{action}", category="data", module="marketing", resource=j)
        return Response({"status": j.status})


class AdvertisingView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("marketing.sponsored.view")
        from apps.discover.models import AdCampaign, AdEvent

        st = request.query_params.get("status") or "in_review"
        qs = AdCampaign.objects.filter(status=st).select_related("partner").order_by("-created_at")
        ev = {(r["campaign_id"], r["kind"]): (r["n"], r["c"]) for r in AdEvent.objects.filter(campaign__in=qs[:200]).values("campaign_id", "kind").annotate(
            n=Count("pk"), c=Sum("cost"))}
        rows = [{"id": str(a.pk), "name": a.name, "advertiser": a.partner.business_name, "placement": a.get_placement_display(), "pricing": a.pricing, "max_bid": a.max_bid,
                 "daily_budget": a.daily_budget, "total_budget": a.total_budget, "spent": a.spent, "status": a.status, "status_reason": a.status_reason,
                 "starts_at": a.starts_at, "ends_at": a.ends_at, "headline": a.headline, "cities": a.cities,
                 "impressions": ev.get((a.pk, "impression"), (0, 0))[0], "clicks": ev.get((a.pk, "click"), (0, 0))[0],
                 "conversions": ev.get((a.pk, "conversion"), (0, 0))[0]} for a in qs[:200]]
        return Response({"results": rows, "note": "Ranking and the auction run in Discover; sponsored results are always labelled. Review checks policy and quality — "
                                                  "money never buys a guaranteed position."})

    def post(self, request, pk, action):
        ctx = self.authz
        from apps.discover.models import AdCampaign

        ad = core.get(AdCampaign.objects.select_related("partner"), pk)
        if action not in ("approve", "reject"):
            raise DomainError("Unknown action.", code="not_found", status_code=404)
        ad = core.review_ad(request, ctx, ad, action == "approve", str(request.data.get("reason") or ""))
        return Response({"status": ad.status})


class GrowthView(FinView):
    """Referrals (from the referrals ledger), affiliates / influencers, events, lead forms and abuse flags."""

    def get(self, request):
        ctx = self.authz
        ctx.require("marketing.campaign.view")
        from apps.referrals.models import Referral

        org = ctx.organization
        ref = Referral.objects.values("status").annotate(n=Count("pk"))
        return Response({"referrals": {r["status"]: r["n"] for r in ref},
                         "collaborators": [{"id": str(x.pk), "kind": x.kind, "name": x.name, "platform": x.platform, "code": x.code, "status": x.status,
                                            "contract_reference": x.contract_reference, "commission_rule": x.commission_rule,
                                            "conversions": Touchpoint.objects.filter(collaborator=x, kind="conversion").count(),
                                            "clicks": Touchpoint.objects.filter(collaborator=x, kind="click").count()} for x in Collaborator.objects.filter(organization=org)],
                         "events": [{"id": str(e.pk), "name": e.name, "kind": e.kind, "starts_at": e.starts_at, "registrations": e.registrations, "attendance": e.attendance,
                                     "leads": e.leads, "campaign": e.campaign.name if e.campaign_id else None} for e in MarketingEvent.objects.filter(organization=org).select_related("campaign")[:100]],
                         "forms": [{"id": str(f.pk), "slug": f.slug, "title": f.title, "campaign": f.campaign.name, "submissions": f.submissions, "active": f.is_active}
                                   for f in LeadForm.objects.filter(organization=org).select_related("campaign")],
                         "flags": [{"id": str(f.pk), "kind": f.kind, "kind_label": f.get_kind_display(), "subject": f.subject, "evidence": f.evidence, "status": f.status,
                                    "at": f.created_at} for f in AbuseFlag.objects.filter(organization=org).exclude(status="dismissed")[:100]]})

    def post(self, request, pk=None, action=None):
        ctx, d = self.authz, request.data
        what = d.get("what")
        ctx.require("marketing.campaign.edit")
        if what == "collaborator":
            if d.get("kind") not in ("affiliate", "influencer") or not d.get("name") or not d.get("code"):
                raise DomainError("Kind, name and tracking code are required.", code="validation_error")
            x = Collaborator.objects.create(organization=ctx.organization, kind=d["kind"], name=str(d["name"])[:150], platform=str(d.get("platform") or "")[:60],
                                            code=str(d["code"]).upper()[:30], contract_reference=str(d.get("contract_reference") or "")[:80],
                                            commission_rule=str(d.get("commission_rule") or "")[:200])
            return Response({"id": str(x.pk)}, status=status.HTTP_201_CREATED)
        if what == "event":
            if not d.get("name") or not d.get("starts_at"):
                raise DomainError("Name and date are required.", code="validation_error")
            e = MarketingEvent.objects.create(organization=ctx.organization, name=str(d["name"])[:150], kind=d.get("kind") or "launch", campaign_id=d.get("campaign_id") or None,
                                              location_id=d.get("location_id") or None, starts_at=d["starts_at"], cost_reference=str(d.get("cost_reference") or "")[:80])
            return Response({"id": str(e.pk)}, status=status.HTTP_201_CREATED)
        if what == "form":
            c = core.get(camps(ctx), d.get("campaign_id"))
            if not d.get("slug") or not d.get("consent_text"):
                raise DomainError("Slug and consent text are required.", code="validation_error")
            f = LeadForm.objects.create(organization=ctx.organization, slug=str(d["slug"])[:60], title=str(d.get("title") or c.name)[:150], campaign=c,
                                        consent_text=str(d["consent_text"])[:300], lead_type=d.get("lead_type") or "b2b")
            return Response({"id": str(f.pk)}, status=status.HTTP_201_CREATED)
        if what == "lead":
            # A lead captured by a form: becomes a Sales lead (Sales owns progression), attributed to the campaign.
            f = core.get(LeadForm.objects.filter(organization=ctx.organization, is_active=True), d.get("form_id"))
            from apps.sales import core as sales

            lead = sales.create_lead(request, ctx, {"name": d.get("name"), "company": d.get("company"), "email": d.get("email"), "phone": d.get("phone"),
                                                    "source": "campaign", "campaign": f.campaign.number, "lead_type": f.lead_type,
                                                    "consent_to_contact": bool(d.get("consent")), "interest": d.get("interest") or f.title})
            Touchpoint.objects.create(organization=ctx.organization, campaign=f.campaign, kind="lead", occurred_at=timezone.now(), dedupe_key=f"lead:{lead.pk}")
            f.submissions += 1
            f.save(update_fields=["submissions", "updated_at"])
            return Response({"lead": lead.number}, status=status.HTTP_201_CREATED)
        if what == "detect":
            return Response({"flags": core.detect_abuse(ctx.organization)})
        if what == "flag":
            f = core.get(AbuseFlag.objects.filter(organization=ctx.organization), d.get("flag_id"))
            if d.get("status") not in ("investigating", "dismissed", "confirmed") or (d["status"] != "investigating" and not str(d.get("resolution") or "").strip()):
                raise DomainError("Choose the outcome and record what was found.", code="validation_error")
            f.status, f.resolution = d["status"], str(d.get("resolution") or "")[:300]
            f.save(update_fields=["status", "resolution", "updated_at"])
            record(request, "marketing.flag.reviewed", category="security", module="marketing", resource=f, new={"status": f.status})
            return Response({"status": f.status})
        raise DomainError("Unknown action.", code="validation_error")


class AnalyticsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("marketing.analytics.view")
        org = ctx.organization
        days = int(request.query_params.get("days") or 30)
        model = request.query_params.get("model") or "last_touch"
        if model not in ("first_touch", "last_touch", "linear", "position", "time_decay"):
            raise DomainError("Unknown attribution model.", code="validation_error")
        since = timezone.now() - timedelta(days=days)
        sends = Send.objects.filter(organization=org, created_at__gte=since)
        tp = Touchpoint.objects.filter(organization=org, occurred_at__gte=since)
        channel = []
        for r in sends.values("channel").annotate(sent=Count("pk", filter=Q(status="sent")), suppressed=Count("pk", filter=Q(status="suppressed")),
                                                  clicks=Count("pk", filter=Q(clicked_at__isnull=False))):
            conv = tp.filter(kind="conversion", channel=r["channel"]).aggregate(n=Count("pk"), v=Sum("value"))
            channel.append({**r, "conversions": conv["n"] or 0, "attributed_value": conv["v"] or 0,
                            "conversion_rate_pct": round((conv["n"] or 0) * 100 / r["sent"], 2) if r["sent"] else None})
        spend = Campaign.objects.filter(organization=org, starts_at__gte=since - timedelta(days=60)).aggregate(s=Sum("spent"))["s"] or 0
        from apps.crm import core as crm

        new_customers = crm.customers().filter(created_at__gte=since).count()
        suppress = list(sends.filter(status="suppressed").values("reason").annotate(n=Count("pk")).order_by("-n"))
        funnel = {"sent": sends.filter(status="sent").count(), "clicked": sends.filter(clicked_at__isnull=False).count(), "leads": tp.filter(kind="lead").count(),
                  "signups": tp.filter(kind="signup").count(), "converted": tp.filter(kind="conversion").count()}
        return Response({"channels": channel, "funnel": funnel, "suppression_reasons": suppress, "attribution": core.attribution(org, model, days),
                         "cac": {"spend_reported": spend, "new_customers": new_customers, "cac": round(spend / new_customers, 2) if new_customers and spend else None,
                                 "note": "CAC = reported marketing spend ÷ new customers in the period. Align the definition with Finance before external use."},
                         "campaigns": [{**camp_row(c), "metrics": core.campaign_metrics(c)} for c in camps(ctx).filter(starts_at__gte=since - timedelta(days=60))[:30]],
                         "label": "Attributed value and ROAS are analytical (order transaction value), not Finance-recognised revenue."})


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("marketing.settings.view")
        s = core.settings_for(ctx.organization)
        return Response({"weekly_frequency_cap": s.weekly_frequency_cap, "quiet_start": s.quiet_start, "quiet_end": s.quiet_end,
                         "contacted_cooldown_days": s.contacted_cooldown_days, "budget_approval_threshold": s.budget_approval_threshold,
                         "channels_enabled": s.channels_enabled, "brand_guidelines": s.brand_guidelines})

    def patch(self, request):
        ctx, d = self.authz, request.data
        ctx.require("marketing.settings.configure")
        s = core.settings_for(ctx.organization)
        for f in ("weekly_frequency_cap", "quiet_start", "quiet_end", "contacted_cooldown_days"):
            if f in d:
                setattr(s, f, int(d[f]))
        if not (0 <= s.quiet_start <= 23 and 0 <= s.quiet_end <= 23):
            raise DomainError("Hours are 0–23.", code="validation_error")
        if "channels_enabled" in d:
            s.channels_enabled = [c for c in d["channels_enabled"] if c in core.CONSENT_PURPOSE]
        if "brand_guidelines" in d:
            s.brand_guidelines = d["brand_guidelines"] or {}
        if "budget_approval_threshold" in d:
            s.budget_approval_threshold = d["budget_approval_threshold"]
        s.save()
        record(request, "marketing.settings.changed", category="config", module="marketing", new={k: str(v) for k, v in d.items()})
        return self.get(request)

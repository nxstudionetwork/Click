"""Marketing in search, Business AI and alerts. AI analyses and suggests — it never sends, approves, changes budgets or
overrides consent."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.workflows.hooks import on_decision
from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core
from .models import AbuseFlag, Campaign, Experiment, Program, Send


def _s_campaigns(ctx, q, n):
    qs = Campaign.objects.filter(organization=ctx.organization).filter(ctx.scope("marketing.campaign.view").q(unit="org_unit", owner="owner")).filter(
        Q(number__iexact=q) | Q(name__icontains=q))
    return [{"id": str(c.pk), "title": f"{c.name} ({c.number})", "subtitle": f"Campaign · {c.get_kind_display()} · {c.status}", "path": f"/marketing/campaigns?open={c.pk}"}
            for c in qs[:n]]


search_mod.PROVIDERS["mkt_campaign"] = search_mod.Provider("mkt_campaign", "Campaigns", "marketing.campaign.view", _s_campaigns)


@on_decision("marketing.plan")
def _plan_decided(req, outcome):
    p = Program.objects.filter(pk=req.resource_id).first()
    if p and p.status == "pending_approval":
        p.status = "approved" if outcome == "approved" else "draft"
        p.save(update_fields=["status", "updated_at"])
        return
    e = Experiment.objects.filter(pk=req.resource_id).first()
    if e and e.status == "winner_pending":
        if outcome == "approved":
            v = next((x for x in e.variants if x.get("key") == e.winner), None)
            if v:
                c = e.campaign
                c.message = {**c.message, **{k: v[k] for k in ("title", "body") if v.get(k)}}
                c.save(update_fields=["message", "updated_at"])
            e.status = "deployed"
        else:
            e.status = "concluded"
        e.save(update_fields=["status", "updated_at"])


def _ai_under(ctx, q):
    rows = []
    for c in Campaign.objects.filter(organization=ctx.organization, status__in=["active", "paused"]):
        m = core.campaign_metrics(c)
        if m["sent"] >= 50 and (m["conversions"] * 100 / m["sent"]) < 1:
            rows.append(f"{c.name} ({m['conversions']} conversions from {m['sent']} sends)")
        elif c.budget and c.spent > c.budget:
            rows.append(f"{c.name} over budget (₹{c.spent} of ₹{c.budget})")
    if not rows:
        return {"answer": "No active campaign looks underperforming or over budget.", "link": "/marketing/campaigns"}
    return {"answer": "Needs attention: " + "; ".join(rows[:6]) + ". Suggestions only — budget and content changes need approval.", "link": "/marketing/campaigns"}


def _ai_week(ctx, q):
    now = timezone.now()
    qs = Campaign.objects.filter(organization=ctx.organization, starts_at__lte=now + timedelta(days=7), ends_at__gte=now).exclude(status__in=["cancelled", "archived"])
    if not qs:
        return {"answer": "No campaigns scheduled or running this week.", "link": "/marketing/calendar"}
    return {"answer": "This week: " + "; ".join(f"{c.name} ({c.status}, {', '.join(c.channels)})" for c in qs[:8]) + ".", "link": "/marketing/calendar"}


def _ai_suppression(ctx, q):
    r = Send.objects.filter(organization=ctx.organization, created_at__gte=timezone.now() - timedelta(days=30), status="suppressed").values("reason").annotate(
        n=Count("pk")).order_by("-n")[:5]
    if not r:
        return {"answer": "No messages were suppressed in the last 30 days.", "link": "/marketing/analytics"}
    return {"answer": "Suppressed (30 days): " + ", ".join(f"{x['reason']} {x['n']}" for x in r) + ". Consent is never overridden.", "link": "/marketing/analytics"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("mkt_under", "Underperforming campaigns", "marketing.campaign.view", ("underperforming", "over budget", "campaign performance"), _ai_under),
    ai_mod.Tool("mkt_week", "Campaigns this week", "marketing.campaign.view", ("scheduled this week", "campaigns this week", "marketing calendar"), _ai_week),
    ai_mod.Tool("mkt_suppression", "Why messages were suppressed", "marketing.analytics.view", ("suppressed", "consent", "frequency cap"), _ai_suppression),
]


@alerts_mod.detector("marketing.budget", category="finance", source="Marketing", permission="marketing.campaign.view")
def _budget(org):
    over = [c for c in Campaign.objects.filter(organization=org, status="active") if c.budget and c.spent > c.budget]
    if not over:
        return []
    return [alerts_mod.Found("budget", "medium", f"{len(over)} active campaigns over budget", link="/marketing/campaigns?status=active", metric=Decimal(len(over)))]


@alerts_mod.detector("marketing.abuse", category="security", source="Marketing", permission="marketing.analytics.view")
def _abuse(org):
    n = AbuseFlag.objects.filter(organization=org, status="open").count()
    if not n:
        return []
    return [alerts_mod.Found("abuse", "medium", f"{n} marketing abuse patterns to investigate", link="/marketing/referrals", action="Investigate; a flag is not an accusation.",
                             metric=Decimal(n), risk=True)]

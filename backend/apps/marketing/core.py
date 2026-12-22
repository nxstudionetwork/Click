"""Marketing services: audiences (CRM rule engine + nesting + suppressions + channel consent), campaign approval / launch /
emergency stop, consent-checked and capped sends through the customer notification service, journeys, attribution
(labelled analytical), experiments, sponsored-ad review and abuse detection."""

from __future__ import annotations

import hashlib
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance import ledger
from apps.workflows import engine
from apps.workflows.hooks import on_decision

from .models import AbuseFlag, Audience, Campaign, Content, Experiment, Journey, JourneyRun, MarketingSettings, Send, Touchpoint

EVENTS: list = []
CONSENT_PURPOSE = {"email": "marketing_email", "sms": "marketing_sms", "whatsapp": "marketing_whatsapp", "push": "marketing_push", "in_app": "marketing_push"}
EXPLICIT_OPT_IN = ("email", "sms", "whatsapp")  # these need a recorded grant; in-app / push need no withdrawal
ZERO = Decimal("0")


def get(qs, pk):
    obj = qs.filter(pk=pk).first()
    if obj is None:
        raise DomainError("Not found.", code="not_found", status_code=404)
    return obj


def settings_for(org) -> MarketingSettings:
    s, _ = MarketingSettings.objects.get_or_create(organization=org, defaults={"channels_enabled": ["in_app", "push", "whatsapp"]})
    return s


def num(org, key):
    return ledger.next_number(org, key)


def emit(name, **payload):
    for fn in EVENTS:
        try:
            fn(name, payload)
        except Exception:
            pass


# ---------------------------------------------------------------------------------------------------------------------
# Audiences
# ---------------------------------------------------------------------------------------------------------------------
def _rule_q(org, node):
    """Nested AND / OR / NOT over CRM's whitelisted fields (reuses crm.core.segment_queryset — no second rule engine)."""
    from apps.crm import core as crm
    from apps.crm.models import Segment

    if "field" in node:
        crm.validate_rules([node])
        seg = Segment(organization=org, kind="dynamic", rules=[node], match="all")
        return Q(pk__in=crm.segment_queryset(org, seg).values("pk"))
    op, rules = node.get("op", "and"), node.get("rules") or []
    if not rules:
        raise DomainError("A group needs at least one rule.", code="validation_error")
    qs = [_rule_q(org, r) for r in rules]
    if op == "not":
        out = Q()
        for q in qs:
            out &= ~q
        return out
    out = qs[0]
    for q in qs[1:]:
        out = (out & q) if op == "and" else (out | q)
    return out


def _consent_ok_ids(org, channel):
    """Customers whose latest consent for the channel's purpose allows marketing."""
    from apps.crm.models import ConsentRecord

    purpose = CONSENT_PURPOSE.get(channel)
    latest = {}
    for cid, granted in ConsentRecord.objects.filter(purpose=purpose).order_by("created_at").values_list("customer_id", "granted"):
        latest[cid] = granted
    return {c for c, g in latest.items() if g}, {c for c, g in latest.items() if not g}


def audience_queryset(org, a: Audience, channel: str | None = None, campaign=None):
    from apps.crm import core as crm
    from apps.crm.models import CustomerLink

    qs = crm.customers().exclude(pk__in=CustomerLink.objects.filter(is_active=True).values("secondary_id"))
    if a.segment_id:
        qs = qs.filter(pk__in=crm.segment_queryset(org, a.segment).values("pk"))
    if a.rules:
        qs = qs.filter(_rule_q(org, a.rules))
    if a.city:
        qs = qs.filter(addresses__city__iexact=a.city)
    now = timezone.now()
    for s in a.suppressions:
        if s == "purchased_recently":
            qs = qs.exclude(orders__created_at__gte=now - timedelta(days=7))
        elif s == "subscribed":
            from apps.sales.models import Subscription

            qs = qs.exclude(pk__in=Subscription.objects.filter(status__in=["active", "trial"], customer__isnull=False).values("customer_id"))
        elif s == "contacted_recently":
            recent = Send.objects.filter(status="sent", created_at__gte=now - timedelta(days=settings_for(org).contacted_cooldown_days))
            if campaign is not None:
                recent = recent.exclude(campaign=campaign)  # this campaign's own sends don't suppress its other channels
            qs = qs.exclude(pk__in=recent.values("customer_id"))
        elif s == "active_complaint":
            from apps.support.models import SupportTicket

            qs = qs.exclude(pk__in=SupportTicket.objects.exclude(status__in=["resolved", "closed"]).values("customer_id"))
        elif s == "internal":
            qs = qs.exclude(user__email__iendswith="@click.dev").exclude(user__email__iendswith="@example.com")
        elif s == "risk_restricted":
            from apps.crm.models import CustomerHealth

            qs = qs.exclude(pk__in=CustomerHealth.objects.exclude(status="active").values("customer_id"))
    from apps.crm.models import CustomerHealth

    qs = qs.exclude(pk__in=CustomerHealth.objects.filter(status__in=["suspended", "deactivated", "restricted"]).values("customer_id"))
    if channel:
        granted, withdrawn = _consent_ok_ids(org, channel)
        qs = qs.filter(pk__in=granted) if channel in EXPLICIT_OPT_IN else qs.exclude(pk__in=withdrawn)
    return qs.distinct()


def estimate(org, a: Audience) -> dict:
    total = audience_queryset(org, a).count()
    by_channel = {ch: audience_queryset(org, a, ch).count() for ch in ("in_app", "push", "email", "sms", "whatsapp")}
    a.estimated_size, a.estimated_at = total, timezone.now()
    a.save(update_fields=["estimated_size", "estimated_at", "updated_at"])
    return {"total": total, "reachable_by_channel": by_channel, "note": "Reachable = audience minus suppressions minus people without consent for that channel."}


# ---------------------------------------------------------------------------------------------------------------------
# Campaigns
# ---------------------------------------------------------------------------------------------------------------------
def create_campaign(request, ctx, d: dict) -> Campaign:
    ctx.require("marketing.campaign.create")
    if not str(d.get("name") or "").strip() or d.get("kind") not in dict(Campaign.TYPES) or not str(d.get("objective") or "").strip():
        raise DomainError("Name, type and objective are required.", code="validation_error")
    from django.utils.dateparse import parse_datetime

    st, en = parse_datetime(str(d.get("starts_at") or "")), parse_datetime(str(d.get("ends_at") or ""))
    if not st or not en or en <= st:
        raise DomainError("Set a start and an end after it.", code="validation_error", details={"endsAt": ["After the start."]})
    st, en = (timezone.make_aware(x) if timezone.is_naive(x) else x for x in (st, en))
    budget = Decimal(str(d.get("budget") or 0))
    click_c, partner_c = Decimal(str(d.get("click_contribution") or budget)), Decimal(str(d.get("partner_contribution") or 0))
    if click_c + partner_c != budget:
        raise DomainError("Click and partner contributions must add up to the budget.", code="validation_error", details={"partnerContribution": ["Check the split."]})
    if partner_c and not d.get("partner_id"):
        raise DomainError("Name the partner who co-funds it.", code="validation_error", details={"partnerId": ["Required."]})
    channels = [c for c in (d.get("channels") or []) if c]
    if not channels:
        raise DomainError("Choose at least one channel.", code="validation_error", details={"channels": ["Required."]})
    promo = None
    if d.get("promotion_id"):
        from apps.sales.models import Promotion

        promo = get(Promotion.objects.filter(organization=ctx.organization).exclude(status__in=["declined", "ended"]), d["promotion_id"])
    c = Campaign.objects.create(organization=ctx.organization, number=num(ctx.organization, "mkt_campaign"), name=str(d["name"])[:200], kind=d["kind"],
                                objective=str(d["objective"])[:300], program_id=d.get("program_id") or None, brief=d.get("brief") or {},
                                audience_id=d.get("audience_id") or None, channels=channels, service=str(d.get("service") or "")[:40], partner_id=d.get("partner_id") or None,
                                promotion=promo, location_id=d.get("location_id") or None, cities=d.get("cities") or [], budget=budget, click_contribution=click_c,
                                partner_contribution=partner_c, starts_at=st, ends_at=en, kpis=d.get("kpis") or [], message=d.get("message") or {},
                                utm={"source": "click", "medium": channels[0], "campaign": str(d["name"]).lower().replace(" ", "-")[:40]},
                                owner=request.user, org_unit=ctx.employee.org_unit if ctx.employee else None)
    record(request, "marketing.campaign.created", category="data", module="marketing", resource=c, new={"number": c.number, "budget": budget})
    emit("CampaignCreated", campaign=str(c.pk))
    return c


def submit_campaign(request, ctx, c: Campaign) -> Campaign:
    ctx.require("marketing.campaign.edit")
    if c.status not in ("draft", "planning", "rejected"):
        raise DomainError("Only a draft can be submitted.", code="invalid_state", status_code=409)
    missing = [x for x, ok in (("audience", c.audience_id or c.kind in ("awareness", "sponsored", "content", "event")), ("message", c.message.get("title") or c.content_id),
                               ("brief", c.brief.get("key_message"))) if not ok]
    if missing:
        raise DomainError("Complete the campaign first: " + ", ".join(missing), code="incomplete", status_code=409, details={"missing": missing})
    if c.content_id and c.content.status not in ("approved", "published"):
        raise DomainError("The creative must be approved first.", code="content_not_approved", status_code=409)
    if c.promotion_id and c.promotion.status not in ("active", "scheduled"):
        raise DomainError("The offer isn't approved in Sales yet.", code="promotion_not_approved", status_code=409)
    c.approval = engine.submit(request, "marketing.campaign", title=f"Campaign {c.number}: {c.name}", amount=c.budget,
                               description=f"{c.get_kind_display()} · {', '.join(c.channels)} · budget ₹{c.budget} (Click ₹{c.click_contribution}, partner ₹{c.partner_contribution})"
                                           + (" · sensitive audience" if c.audience_id and c.audience.sensitive else ""),
                               org_unit=c.org_unit, resource_type="marketing.campaign", resource_id=str(c.pk))
    c.status = "pending_approval"
    c.save(update_fields=["approval", "status", "updated_at"])
    return c


@on_decision("marketing.campaign")
def _campaign_decided(req, outcome):
    c = Campaign.objects.filter(pk=req.resource_id).first()
    if c and c.status == "pending_approval":
        c.status = "approved" if outcome == "approved" else "rejected"
        c.save(update_fields=["status", "updated_at"])
        if outcome == "approved":
            emit("CampaignApproved", campaign=str(c.pk))


def step(request, ctx, c: Campaign, to: str, reason="") -> Campaign:
    if to in ("active", "scheduled"):
        ctx.require("marketing.campaign.launch")
    else:
        ctx.require("marketing.campaign.edit")
    if c.emergency_stopped and to in ("active", "scheduled"):
        raise DomainError("This campaign was emergency-stopped; it needs a new approval.", code="stopped", status_code=409)
    if to not in Campaign.FLOW.get(c.status, set()):
        raise DomainError(f"Can't move a {c.status} campaign to {to}.", code="invalid_transition", status_code=409)
    old, c.status = c.status, to
    if to == "active":
        c.launched_by = request.user
    c.save()
    record(request, f"marketing.campaign.{to}", category="data", module="marketing", resource=c, old={"status": old}, new={"status": to, "reason": reason[:200]})
    emit({"active": "CampaignLaunched", "paused": "CampaignPaused", "completed": "CampaignCompleted"}.get(to, "CampaignChanged"), campaign=str(c.pk))
    return c


def emergency_stop(request, ctx, c: Campaign, reason: str) -> Campaign:
    ctx.require("marketing.settings.configure")
    if not reason.strip():
        raise DomainError("Give the reason.", code="validation_error", details={"reason": ["Required."]})
    c.emergency_stopped, c.stop_reason = True, reason[:300]
    if c.status in ("active", "scheduled"):
        c.status = "paused"
    c.save()
    for j in c.journeys.filter(status="active"):
        j.status = "paused"
        j.save(update_fields=["status", "updated_at"])
    record(request, "marketing.campaign.emergency_stop", category="security", module="marketing", resource=c, new={"reason": reason[:200]})
    return c


def _local_hour(now):
    import zoneinfo

    return now.astimezone(zoneinfo.ZoneInfo("Asia/Kolkata")).hour


def deliver(org, customer, channel, *, campaign=None, journey=None, step_key="", variant="", title="", body="", link_path="") -> Send:
    """The only path to a customer: consent → relationship status → frequency cap → quiet hours → channel → send. Every
    attempt is logged (sent / suppressed with reason / not sent / failed). Unique keys stop duplicate sends."""
    s = settings_for(org)
    now = timezone.now()
    reason = ""
    granted, withdrawn = _consent_ok_ids(org, channel) if channel in CONSENT_PURPOSE else (set(), set())
    if channel in EXPLICIT_OPT_IN and customer.pk not in granted:
        reason = "no consent for this channel"
    elif customer.pk in withdrawn:
        reason = "consent withdrawn"
    from apps.crm.models import CustomerHealth

    if not reason and CustomerHealth.objects.filter(customer=customer, status__in=["suspended", "restricted", "deactivated"]).exists():
        reason = "relationship restricted"
    if not reason and Send.objects.filter(customer=customer, status="sent", created_at__gte=now - timedelta(days=7)).count() >= s.weekly_frequency_cap:
        reason = "weekly frequency cap"
    h = _local_hour(now)
    if not reason and (h >= s.quiet_start or h < s.quiet_end):
        reason = "quiet hours"
    status_ = "suppressed" if reason else ("sent" if channel in (s.channels_enabled or []) else "not_sent")
    if status_ == "not_sent":
        reason = "no provider configured for this channel"
    try:
        with transaction.atomic():
            snd = Send.objects.create(organization=org, campaign=campaign, journey=journey, step_key=step_key, variant=variant, customer=customer, channel=channel,
                                      status=status_, reason=reason)
    except IntegrityError:
        return Send.objects.filter(Q(campaign=campaign, customer=customer, channel=channel) if campaign else Q(journey=journey, step_key=step_key, customer=customer)).first()
    if status_ == "sent":
        from apps.notifications.services import notify as customer_notify

        try:
            n = customer_notify(customer, "offers", title[:120] or "Offer from Click", body=body[:300], link_path=link_path if link_path.startswith("/") else "")
            if n is None:
                snd.status, snd.reason = "suppressed", "customer muted offers"
            else:
                snd.notification_id = n.pk
        except Exception as e:  # keep the attempt and its reason
            snd.status, snd.reason = "failed", str(e)[:120]
        snd.save(update_fields=["status", "reason", "notification_id", "updated_at"])
    return snd


def run_campaign(request, ctx, c: Campaign, limit=5000) -> dict:
    """Execute an approved, active campaign on owned channels (in batches; safe to repeat)."""
    ctx.require("marketing.campaign.launch")
    if c.status != "active" or c.emergency_stopped:
        raise DomainError("Only an active campaign can be sent.", code="invalid_state", status_code=409)
    if not (c.starts_at <= timezone.now() < c.ends_at):
        raise DomainError("Outside the campaign's dates.", code="outside_window", status_code=409)
    if c.audience_id is None:
        raise DomainError("Choose an audience.", code="validation_error")
    exp = c.experiments.filter(status="running").first()
    out = {"sent": 0, "suppressed": 0, "not_sent": 0, "failed": 0}
    members = list(audience_queryset(c.organization, c.audience, campaign=c)[:limit])  # one audience per run, for every channel
    for ch in [x for x in c.channels if x in ("in_app", "push", "email", "sms", "whatsapp")]:
        for cust in members:
            variant, title, body = "", c.message.get("title", ""), c.message.get("body", "")
            if exp and exp.variants:
                v = pick_variant(exp, cust.pk)
                variant, title, body = v["key"], v.get("title") or title, v.get("body") or body
            snd = deliver(c.organization, cust, ch, campaign=c, variant=variant, title=title, body=body, link_path=c.message.get("link_path", ""))
            out[snd.status] = out.get(snd.status, 0) + 1
    record(request, "marketing.campaign.sent", category="data", module="marketing", resource=c, new=out)
    return out


def pick_variant(exp: Experiment, customer_id):
    total = sum(int(v.get("weight") or 1) for v in exp.variants) or 1
    h = int(hashlib.sha256(f"{exp.pk}:{customer_id}".encode()).hexdigest(), 16) % total
    acc = 0
    for v in exp.variants:
        acc += int(v.get("weight") or 1)
        if h < acc:
            return v
    return exp.variants[-1]


def experiment_results(exp: Experiment) -> list[dict]:
    rows = []
    for v in exp.variants:
        sends = Send.objects.filter(campaign=exp.campaign, variant=v["key"], status="sent")
        n = sends.count()
        clicks = sends.filter(clicked_at__isnull=False).count()
        conv = Touchpoint.objects.filter(campaign=exp.campaign, kind="conversion", customer_id__in=sends.values("customer_id")).count()
        rows.append({"variant": v["key"], "sent": n, "clicks": clicks, "conversions": conv, "click_rate": round(clicks * 100 / n, 2) if n else None,
                     "conversion_rate": round(conv * 100 / n, 2) if n else None})
    return rows


def significance(rows, metric) -> dict | None:
    """Two-proportion z-test between the best two variants (indicative; shown with its sample size)."""
    import math

    key = "clicks" if metric == "click" else "conversions"
    r = sorted([x for x in rows if x["sent"]], key=lambda x: x[key] / x["sent"], reverse=True)
    if len(r) < 2:
        return None
    a, b = r[0], r[1]
    p1, p2 = a[key] / a["sent"], b[key] / b["sent"]
    p = (a[key] + b[key]) / (a["sent"] + b["sent"])
    se = math.sqrt(p * (1 - p) * (1 / a["sent"] + 1 / b["sent"])) if 0 < p < 1 else 0
    z = (p1 - p2) / se if se else 0
    conf = round(math.erf(abs(z) / math.sqrt(2)) * 100, 1)
    return {"leader": a["variant"], "runner_up": b["variant"], "confidence_pct": conf, "sample": a["sent"] + b["sent"]}


# ---------------------------------------------------------------------------------------------------------------------
# Attribution (analytical model — never accounting revenue)
# ---------------------------------------------------------------------------------------------------------------------
def record_conversions(org, window_days=7) -> int:
    """Orders placed within the window after a sent campaign message become conversion touchpoints (value = order
    transaction value, labelled as such)."""
    from apps.orders.models import Order

    made = 0
    since = timezone.now() - timedelta(days=30)
    for s in Send.objects.filter(organization=org, status="sent", created_at__gte=since, campaign__isnull=False).select_related("campaign")[:20000]:
        for o in Order.objects.filter(customer_id=s.customer_id, created_at__gt=s.created_at, created_at__lte=s.created_at + timedelta(days=window_days)).exclude(
                status__in=["cancelled", "awaiting_payment"]):
            try:
                with transaction.atomic():
                    Touchpoint.objects.create(organization=org, campaign=s.campaign, customer_id=s.customer_id, kind="conversion", channel=s.channel, order=o,
                                              value=o.total, occurred_at=o.created_at, dedupe_key=f"order:{o.pk}")
                    made += 1
            except IntegrityError:
                pass
    return made


def attribution(org, model="last_touch", days=30) -> dict:
    """Distribute each converted order's value across the campaigns that touched the customer before it."""
    from apps.orders.models import Order

    since = timezone.now() - timedelta(days=days)
    credit, convs = {}, Touchpoint.objects.filter(organization=org, kind="conversion", occurred_at__gte=since).select_related("order")
    seen = set()
    for t in convs:
        if t.order_id in seen:
            continue
        seen.add(t.order_id)
        touches = list(Send.objects.filter(organization=org, customer_id=t.customer_id, status="sent", campaign__isnull=False,
                                           created_at__lt=t.occurred_at, created_at__gte=t.occurred_at - timedelta(days=30)).order_by("created_at").values_list(
            "campaign_id", "created_at"))
        if not touches:
            continue
        n, val = len(touches), Decimal(t.value)
        if model == "first_touch":
            weights = [1] + [0] * (n - 1)
        elif model == "last_touch":
            weights = [0] * (n - 1) + [1]
        elif model == "linear":
            weights = [1] * n
        elif model == "position":
            weights = [0.4] + [0.2 / max(n - 2, 1)] * max(n - 2, 0) + [0.4] if n > 2 else [0.5, 0.5][:n] if n == 2 else [1]
        else:  # time_decay: half-life 7 days
            weights = [0.5 ** ((t.occurred_at - at).days / 7) for _, at in touches]
        tot = sum(weights) or 1
        for (cid, _), w in zip(touches, weights):
            credit[cid] = credit.get(cid, ZERO) + val * Decimal(str(w / tot))
    camps = {str(c.pk): c for c in Campaign.objects.filter(pk__in=credit.keys())}
    return {"model": model, "days": days, "label": "Marketing-attributed transaction value (analytical model) — not Finance revenue.",
            "results": sorted([{"campaign": camps[str(k)].name, "number": camps[str(k)].number, "attributed_value": round(v, 2)} for k, v in credit.items()],
                              key=lambda r: -r["attributed_value"]), "conversions": len(seen)}


def campaign_metrics(c: Campaign) -> dict:
    s = c.sends.values("status").annotate(n=Count("pk"))
    by = {r["status"]: r["n"] for r in s}
    sent = by.get("sent", 0)
    clicks = c.sends.filter(clicked_at__isnull=False).count() + c.touchpoints.filter(kind="click").count()
    conv = c.touchpoints.filter(kind="conversion")
    cv = conv.aggregate(n=Count("pk"), v=Sum("value"))
    leads = c.touchpoints.filter(kind="lead").count()
    out = {"sent": sent, "suppressed": by.get("suppressed", 0), "not_sent": by.get("not_sent", 0), "failed": by.get("failed", 0), "clicks": clicks,
           "ctr_pct": round(clicks * 100 / sent, 2) if sent else None, "leads": leads, "conversions": cv["n"] or 0, "attributed_value": cv["v"] or ZERO,
           "spent": c.spent, "cpl": round(c.spent / leads, 2) if leads and c.spent else None, "cpa": round(c.spent / cv["n"], 2) if cv["n"] and c.spent else None,
           "roas": round((cv["v"] or ZERO) / c.spent, 2) if c.spent else None, "budget_used_pct": round(c.spent * 100 / c.budget, 1) if c.budget else None}
    if c.ad_campaign_id:
        from apps.discover.models import AdEvent

        ev = {r["kind"]: (r["n"], r["c"]) for r in AdEvent.objects.filter(campaign_id=c.ad_campaign_id).values("kind").annotate(n=Count("pk"), c=Sum("cost"))}
        out["sponsored"] = {k: {"count": n, "cost": cst} for k, (n, cst) in ev.items()}
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Journeys
# ---------------------------------------------------------------------------------------------------------------------
def _trigger_candidates(org, j: Journey):
    from apps.crm import core as crm
    from apps.orders.models import Order

    now = timezone.now()
    cfg = j.trigger_config or {}
    c = crm.customers()
    if j.trigger == "customer_registered":
        return c.filter(created_at__gte=now - timedelta(days=1))
    if j.trigger == "first_order":
        firsts = Order.objects.exclude(status__in=["cancelled", "awaiting_payment"]).values("customer_id").annotate(n=Count("pk")).filter(n=1).values("customer_id")
        return c.filter(pk__in=firsts, orders__created_at__gte=now - timedelta(days=1)).distinct()
    if j.trigger == "order_completed":
        return c.filter(orders__status="delivered", orders__delivered_at__gte=now - timedelta(days=1)).distinct()
    if j.trigger == "customer_inactive":
        days = int(cfg.get("days") or 30)
        recent = Order.objects.filter(created_at__gte=now - timedelta(days=days)).values("customer_id")
        return c.filter(orders__isnull=False).exclude(pk__in=recent).distinct()
    if j.trigger == "cart_abandoned":
        from apps.carts.models import Cart

        hrs = int(cfg.get("hours") or 2)
        carts = Cart.objects.filter(updated_at__lte=now - timedelta(hours=hrs), updated_at__gte=now - timedelta(days=2), items__isnull=False).values("customer_id")
        return c.filter(pk__in=carts).exclude(orders__created_at__gte=now - timedelta(hours=hrs)).distinct()
    if j.trigger == "subscription_expiring":
        from apps.sales.models import Subscription

        return c.filter(pk__in=Subscription.objects.filter(status="active", renews_on__lte=timezone.localdate() + timedelta(days=7)).values("customer_id"))
    return c.none()


def run_journeys(org) -> dict:
    out = {"enrolled": 0, "advanced": 0, "sent": 0}
    now = timezone.now()
    for j in Journey.objects.filter(organization=org, status="active"):
        if j.campaign_id and (j.campaign.emergency_stopped or j.campaign.status not in ("active",)):
            continue
        for cust in _trigger_candidates(org, j)[:2000]:
            try:
                with transaction.atomic():
                    JourneyRun.objects.create(journey=j, customer=cust, next_at=now, history=[{"at": now.isoformat(), "event": "enrolled"}])
                    out["enrolled"] += 1
            except IntegrityError:
                pass
        for run in j.runs.filter(status__in=["running", "waiting"], next_at__lte=now)[:5000]:
            out["advanced"] += _advance(org, j, run, out)
    return out


def _advance(org, j: Journey, run: JourneyRun, out) -> int:
    from apps.crm import core as crm
    from apps.crm.models import Segment

    now = timezone.now()
    while run.step < len(j.steps):
        st = j.steps[run.step]
        t = st.get("type")
        key = f"s{run.step}"
        if t == "wait":
            if run.status != "waiting":
                run.status, run.next_at = "waiting", now + timedelta(hours=float(st.get("hours") or 24))
                run.save()
                return 1
            run.status = "running"
        elif t == "condition":
            seg = Segment(organization=org, kind="dynamic", rules=[{"field": st["field"], "op": st["op"], "value": st.get("value")}], match="all")
            if not crm.segment_queryset(org, seg).filter(pk=run.customer_id).exists():
                run.status, run.history = "exited", [*run.history, {"at": now.isoformat(), "event": f"condition failed at {key}"}]
                run.save()
                return 1
        elif t == "send":
            snd = deliver(org, run.customer, st.get("channel") or "in_app", journey=j, step_key=key, title=st.get("title", ""), body=st.get("body", ""),
                          link_path=st.get("link_path", ""))
            run.history = [*run.history, {"at": now.isoformat(), "event": f"{key} {snd.status}{' (' + snd.reason + ')' if snd.reason else ''}"}]
            out["sent"] += snd.status == "sent"
        elif t == "goal":
            from apps.orders.models import Order

            started = parse_iso(run.history[0]["at"]) if run.history else run.created_at
            if Order.objects.filter(customer_id=run.customer_id, created_at__gte=started).exists():
                run.status, run.history = "goal", [*run.history, {"at": now.isoformat(), "event": "goal reached"}]
                run.save()
                return 1
        elif t == "exit":
            break
        run.step += 1
    run.status = "exited" if run.status not in ("goal",) else run.status
    run.save()
    return 1


def parse_iso(s):
    from django.utils.dateparse import parse_datetime

    return parse_datetime(s)


# ---------------------------------------------------------------------------------------------------------------------
# Content, sponsored ads, abuse
# ---------------------------------------------------------------------------------------------------------------------
def content_step(request, ctx, c: Content, to: str, note="") -> Content:
    if to not in Content.FLOW.get(c.status, set()):
        raise DomainError(f"Can't move content from {c.status} to {to}.", code="invalid_transition", status_code=409)
    reviewing = c.status in ("internal_review", "brand_review", "legal_review") and to not in ("draft",)
    if reviewing or to == "published":
        ctx.require("marketing.content.approve")
        if c.owner_id == request.user.pk:
            raise DomainError("Someone other than the author reviews and publishes it.", code="segregation_of_duties", status_code=403)
    if c.status == "brand_review" and to == "approved" and c.needs_legal:
        raise DomainError("This content needs legal / compliance review first.", code="legal_required", status_code=409)
    if to == "published" and c.expires_on and c.expires_on < timezone.localdate():
        raise DomainError("Usage rights have expired.", code="expired", status_code=409)
    c.reviews = [*c.reviews, {"stage": c.status, "to": to, "by": str(request.user), "note": note[:300], "at": timezone.now().isoformat()}]
    c.status = to
    c.save(update_fields=["status", "reviews", "updated_at"])
    record(request, f"marketing.content.{to}", category="data", module="marketing", resource=c)
    return c


def review_ad(request, ctx, ad, approve: bool, reason="") -> object:
    """Sponsored placement review. Advertising never overrides safety, legal or quality rules; sponsored content stays
    labelled in the app (engine)."""
    ctx.require("marketing.sponsored.approve")
    if ad.status != "in_review":
        raise DomainError("Only ads in review can be decided.", code="invalid_state", status_code=409)
    if approve:
        if ad.partner.status != "active":
            raise DomainError("The advertiser isn't an active partner.", code="ineligible", status_code=409)
        if ad.ends_at <= timezone.now():
            raise DomainError("The ad's dates have passed.", code="ineligible", status_code=409)
        ad.status, ad.status_reason = "active", ""
    else:
        if not reason.strip():
            raise DomainError("Say why it's rejected (the partner sees this).", code="validation_error", details={"reason": ["Required."]})
        ad.status, ad.status_reason = "rejected", reason[:200]
    ad.save(update_fields=["status", "status_reason", "updated_at"])
    record(request, "marketing.ad.reviewed", category="data", module="marketing", resource=ad, new={"status": ad.status})
    return ad


def detect_abuse(org) -> int:
    from apps.discover.models import AdEvent
    from apps.referrals.models import Referral
    from apps.sales.models import Lead

    made, now = 0, timezone.now()

    def flag(kind, subject, evidence, campaign=None):
        nonlocal made
        _, created = AbuseFlag.objects.get_or_create(organization=org, kind=kind, subject=subject[:200], status__in=["open", "investigating"],
                                                     defaults={"evidence": evidence, "campaign": campaign, "status": "open"})
        made += created

    for r in Referral.objects.filter(created_at__gte=now - timedelta(days=1)).values("referrer__customer_code").annotate(n=Count("pk")).filter(n__gte=10):
        flag("referral_abuse", f"Referrer {r['referrer__customer_code']}", {"referrals_24h": r["n"]})
    for r in Lead.objects.filter(organization=org, created_at__gte=now - timedelta(days=1), source="campaign").exclude(phone="").values("phone").annotate(
            n=Count("pk")).filter(n__gte=3):
        flag("fake_leads", f"Phone ending {r['phone'][-4:]}", {"leads_24h": r["n"]})
    for r in AdEvent.objects.filter(kind="click", created_at__gte=now - timedelta(hours=1)).values("campaign__name", "viewer").annotate(n=Count("pk")).filter(n__gte=15):
        flag("click_fraud", f"Ad {r['campaign__name']}", {"clicks_1h_one_viewer": r["n"]})
    today = AdEvent.objects.filter(created_at__gte=now - timedelta(days=1)).aggregate(c=Sum("cost"))["c"] or ZERO
    week = AdEvent.objects.filter(created_at__gte=now - timedelta(days=8), created_at__lt=now - timedelta(days=1)).aggregate(c=Sum("cost"))["c"] or ZERO
    if week and today > 3 * (week / 7) and today > 1000:
        flag("spend_spike", f"Sponsored spend {timezone.localdate()}", {"today": str(today), "daily_avg_7d": str(round(week / 7, 2))})
    return made

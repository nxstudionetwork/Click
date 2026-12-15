"""
Buddy's operational questions in Click Business OS, added through Business AI's extension point
(apps.workspace.ai.EXTRA_TOOLS). Each tool declares the permission it needs (and whether it needs organization-wide
scope); apps.workspace.ai checks that before it runs, so a question's wording can never reach data the person can't
see. Every figure is counted from the service tables at the moment of asking; nothing is estimated or invented.

    cancellations   "Which city has the most cancellations?"          operations.order.view (org-wide)
    delays          "Why are food orders delayed in Hyderabad?"       operations.order.view (org-wide)
    complaints      "Show me partner complaints"                      cx.ticket.view
    growth          "Which service is growing fastest?"               analytics.business.view (org-wide)
    buddy           "How is Buddy doing?"                             cx.buddy.view
    briefing        "Create a report for today's management meeting"  only the sections this person may see
"""

from __future__ import annotations

import re
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from apps.workspace.ai import EXTRA_TOOLS, TOOLS, Tool, allowed_tools

STAGE = {"placed": "waiting for the store to accept", "confirmed": "accepted, not started", "preparing": "being prepared",
         "ready": "ready, waiting for pickup", "out_for_delivery": "out for delivery"}
SERVICE_WORDS = {"food": "restaurant", "restaurant": "restaurant", "grocery": "grocery", "groceries": "grocery", "shop": "retail", "shopping": "retail"}


def _city(q: str) -> str | None:
    from apps.stores.models import Store

    for c in Store.objects.order_by().values_list("city", flat=True).distinct():
        if c and re.search(rf"\b{re.escape(c.lower())}\b", q.lower()):
            return c
    return None


def _cancellations(ctx, q):
    from apps.orders.models import Order

    since = timezone.now() - timedelta(days=7)
    rows = (Order.objects.filter(created_at__gte=since).values("store__city")
            .annotate(total=Count("id"), cancelled=Count("id", filter=Q(status="cancelled"))).filter(cancelled__gt=0).order_by("-cancelled"))
    rows = list(rows[:6])
    if not rows:
        return {"answer": "No orders were cancelled in the last 7 days."}
    top = rows[0]
    return {"answer": f"Most cancellations in the last 7 days: {top['store__city']} — {top['cancelled']} of {top['total']} orders "
                      f"({round(top['cancelled'] * 100 / top['total'])}%).",
            "items": [{"title": r["store__city"] or "Unknown city", "subtitle": f"{r['cancelled']} cancelled · {r['total']} orders · "
                       f"{round(r['cancelled'] * 100 / r['total'])}%", "path": "/m/operations"} for r in rows]}


def _delays(ctx, q):
    from apps.orders.models import Order

    now = timezone.now()
    qs = Order.objects.filter(status__in=list(STAGE), estimated_delivery_at__lt=now)
    city = _city(q)
    if city:
        qs = qs.filter(store__city__iexact=city)
    kind = next((v for k, v in SERVICE_WORDS.items() if re.search(rf"\b{k}\b", q.lower())), None)
    if kind:
        qs = qs.filter(store__store_type=kind)
    where = " ".join(x for x in [{"restaurant": "food", "grocery": "grocery", "retail": "shop"}.get(kind or "", ""), "orders", f"in {city}" if city else ""] if x)
    total = qs.count()
    if not total:
        return {"answer": f"No {where} are running late right now."}
    by_stage = list(qs.values("status").annotate(n=Count("id")).order_by("-n"))
    by_store = list(qs.values("store__name").annotate(n=Count("id")).order_by("-n")[:5])
    main = by_stage[0]
    why = f"Most are stuck {STAGE[main['status']]} ({main['n']} of {total})"
    if by_store and by_store[0]["n"] > 1:
        why += f"; {by_store[0]['store__name']} alone has {by_store[0]['n']}"
    return {"answer": f"{total} {where} are past their promised time. {why}. That’s where the delay is — the data can’t tell me the cause "
                      "inside the store, so the store or ops should be contacted.",
            "items": [{"title": STAGE[r["status"]].capitalize(), "subtitle": f"{r['n']} late", "path": "/m/operations"} for r in by_stage]
            + [{"title": r["store__name"], "subtitle": f"{r['n']} late orders", "path": "/m/operations"} for r in by_store]}


def _complaints(ctx, q):
    from apps.support.models import SupportTicket

    qs = SupportTicket.objects.exclude(status__in=["resolved", "closed"])
    who = "partner" if re.search(r"\bpartners?\b", q.lower()) else "customer" if re.search(r"\bcustomers?\b", q.lower()) else ""
    if who == "partner":
        qs = qs.filter(partner__isnull=False)
    elif who == "customer":
        qs = qs.filter(customer__isnull=False)
    total = qs.count()
    if not total:
        return {"answer": f"No open {who + ' ' if who else ''}complaints."}
    cats = list(qs.values("category").annotate(n=Count("id")).order_by("-n")[:5])
    label = dict(SupportTicket.Category.choices)
    urgent = qs.filter(priority="urgent").count()
    return {"answer": f"{total} open {who + ' ' if who else ''}complaint{'s' if total != 1 else ''}" + (f", {urgent} urgent" if urgent else "")
                      + f". Most are about {label.get(cats[0]['category'], cats[0]['category']).lower()} ({cats[0]['n']}).",
            "items": [{"title": label.get(c["category"], c["category"]), "subtitle": f"{c['n']} open", "path": "/m/support"} for c in cats]}


def _growth(ctx, q):
    from django.apps import apps as registry

    now = timezone.now()
    this, last = (now - timedelta(days=7), now), (now - timedelta(days=14), now - timedelta(days=7))
    sources = [("Food", "orders.Order", {"store__store_type": "restaurant"}), ("Groceries", "orders.Order", {"store__store_type": "grocery"}),
               ("Shop", "orders.Order", {"store__store_type": "retail"}), ("Ride", "rides.Ride", {}), ("Hotels", "hotels.HotelBooking", {}),
               ("Travel", "travel.TravelBooking", {}), ("Shows", "bookings.Booking", {}), ("Bookings", "experiences.ExperienceBooking", {}),
               ("Services", "professionals.ServiceBooking", {}), ("Parcel", "parcels.ParcelOrder", {})]
    rows = []
    for label, path, f in sources:
        m = registry.get_model(path)
        a = m.objects.filter(created_at__gte=this[0], created_at__lt=this[1], **f).count()
        b = m.objects.filter(created_at__gte=last[0], created_at__lt=last[1], **f).count()
        rows.append((label, a, b, ((a - b) * 100 / b) if b else (None if not a else float("inf"))))
    active = [r for r in rows if r[1] or r[2]]
    if not active:
        return {"answer": "No activity in any service over the last two weeks."}
    ranked = sorted(active, key=lambda r: (r[3] is not None, r[3] if r[3] is not None else 0, r[1]), reverse=True)
    top = ranked[0]
    def pct(r):
        return "new this week" if r[3] == float("inf") else "flat" if r[3] is None else f"{'+' if r[3] >= 0 else ''}{round(r[3])}%"
    return {"answer": f"Fastest growing this week: {top[0]} — {top[1]} vs {top[2]} the week before ({pct(top)}).",
            "items": [{"title": r[0], "subtitle": f"{r[1]} this week · {r[2]} last week · {pct(r)}", "path": "/m/operations"} for r in ranked]}


def _buddy(ctx, q):
    from .os_views import summary

    s = summary(7)
    f, o = s["feedback"], s["outcomes"]
    parts = [f"Last 7 days: {o['replies']} Buddy replies"]
    if o["understood_pct"] is not None:
        parts.append(f"understood {o['understood_pct']}%")
    if f["helpful_pct"] is not None:
        parts.append(f"{f['helpful_pct']}% of rated replies helpful ({f['up']} 👍 / {f['down']} 👎)")
    answer = ", ".join(parts) + "."
    lr = s["learning"]
    if lr["approved"]:
        answer += f" Buddy reads {lr['approved']} learned phrasing{'s' if lr['approved'] != 1 else ''} ({lr['auto_approved']} learned on its own)."
    if lr["retired"]:
        answer += f" {lr['retired']} retired itself after going wrong."
    p = s["partner"]
    if p["answers"]:
        answer += f" Partner Buddy: {p['answers']} answers, understood {p['understood_pct']}%."
    if s["review"]:
        answer += f" {len(s['review'])} learned phrasing{'s' if len(s['review']) != 1 else ''} waiting for review."
    if s["wanted"]:
        answer += f" Most asked-for thing Click didn’t have: “{s['wanted'][0]['phrase']}”."
    return {"answer": answer, "items": [{"title": x["phrase"], "subtitle": f"→ {x['meaning']} · {x['teachers']} customers", "path": "/buddy"}
                                        for x in s["review"][:5]]}


def _demand(ctx, q):
    """What customers asked Buddy for that Click had nothing for — a supply / partner-acquisition signal."""
    from .os_views import summary

    wanted = summary(30)["wanted"]
    if not wanted:
        return {"answer": "In the last 30 days Buddy found something on Click for everything customers asked about.", "items": []}
    top = ", ".join(f"“{x['phrase']}” ({x['no_results']})" for x in wanted[:3])
    return {"answer": f"Customers asked Buddy for these, and Click had nothing: {top}. Worth checking with partner acquisition.",
            "items": [{"title": x["phrase"], "subtitle": f"Asked {x['no_results']} time{'s' if x['no_results'] != 1 else ''}", "path": "/buddy?tab=wanted"}
                      for x in wanted[:8]]}


def _briefing(ctx, q):
    allowed = {t.key for t in allowed_tools(ctx)}
    parts, skipped = [], []
    for key, label in [("business", "Business"), ("operations", "Operations"), ("delays", "Delays"), ("cancellations", "Cancellations"),
                       ("complaints", "Complaints"), ("growth", "Growth"), ("buddy", "Buddy"), ("approvals", "Approvals")]:
        tool = next((t for t in (*EXTRA_TOOLS, *TOOLS) if t.key == key), None)
        if tool is None:
            continue
        if key not in allowed:
            skipped.append(label.lower())
            continue
        try:
            parts.append(f"{label}: {tool.run(ctx, q)['answer']}")
        except Exception as e:  # one section failing never sinks the brief
            parts.append(f"{label}: unavailable ({e.__class__.__name__}).")
    lead = f"Brief for {timezone.localtime():%a %d %b, %I:%M %p}."
    tail = f" Not included (outside your access): {', '.join(skipped)}." if skipped else ""
    return {"answer": lead + " " + " ".join(parts) + tail, "items": [{"title": p.split(":", 1)[0], "subtitle": p.split(":", 1)[1].strip()[:140], "path": "/home"} for p in parts]}


def register() -> None:
    if any(t.key == "briefing" for t in EXTRA_TOOLS):
        return
    EXTRA_TOOLS[:0] = [
        Tool("briefing", "Management brief", None, ("management meeting", "meeting report", "daily brief", "report for today", "today's report",
                                                     "summary of today", "brief me"), _briefing),
        Tool("delays", "Late orders", "operations.order.view", ("delayed", "delays", "running late", "late orders", "orders late"), _delays, org_wide=True),
        Tool("cancellations", "Cancellations by city", "operations.order.view", ("cancellation", "cancelled", "canceled"), _cancellations, org_wide=True),
        Tool("complaints", "Open complaints", "cx.ticket.view", ("complaint", "complaints", "grievance"), _complaints),
        Tool("buddy", "Buddy feedback & learning", "cx.buddy.view", ("buddy doing", "buddy feedback", "buddy learning", "how is buddy",
                                                                       "buddy performance"), _buddy),
        Tool("demand", "What customers ask for that Click doesn't have", "cx.buddy.view",
             ("asking for", "don't have", "dont have", "missing services", "unmet demand", "customers want", "customers looking for"), _demand),
        Tool("growth", "Service growth", "analytics.business.view", ("growing", "growth", "fastest"), _growth, org_wide=True),
    ]

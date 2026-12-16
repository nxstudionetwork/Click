"""
Buddy in the Click Partner App. The same Buddy layer, a partner-scoped surface: it reads only through the Partner
workspace contract (apps.partners.workspace — every partner type's provider), for the partner resolved from the
signed-in member on the server, and answers within that member's role (owner / manager / staff, apps.partners.team).

    "How's today going?"              Home: context line, today's numbers, what needs action
    "Today's orders are getting delayed"  work past its answer-by time or waiting longest, with where to act
    "Show me today's bookings"        today's queue (arrivals, check-ins, bookings — whatever the workspace calls work)
    "Which products are running low?" the workspace's inventory view (stores, shops, pharmacies)
    "Where should I go next?"         drivers / delivery partners: the active job's next stop, then open requests
    "How much did I earn this week?"  managers and owners only — the same rule as the Earnings page

It never acts (the Work page's own buttons do, with their own checks), and it refuses anything outside the partner's
own business — other partners, platform figures, Business OS — whatever the wording.
"""

from __future__ import annotations

import re
from datetime import datetime

from django.utils import timezone

from . import lang, learning

PLATFORM = re.compile(r"\b(other (partners?|restaurants?|hotels?|stores?|drivers?|businesses)|competitors?|platform|click('s)? (revenue|gmv|data|numbers)|"
                      r"business os|all (partners|restaurants|hotels|stores|drivers)|customer'?s? (phone|number|address|email)|admin|commission rates? of)\b")
EARN = re.compile(r"\b(earn(ed|ings)?|sales|revenue|income|made|payout|money)\b")
DELAY = re.compile(r"\b(delay(ed|s)?|late|slow|behind|stuck|waiting too long|overdue|pending)\b")
STOCK = re.compile(r"\b(stock|running low|low|out of|inventory|restock|sold out)\b")
NEXT = re.compile(r"\b(where (should|do) i go|next (stop|trip|ride|delivery|job|pickup)|navigate|go next)\b")
TODAY = re.compile(r"\b(bookings?|reservations?|arrivals?|check[- ]?ins?|orders?|today'?s? (work|queue)|jobs?|deliveries|trips?|requests?)\b")
SUMMARY = re.compile(r"\b(summary|summari[sz]e|how('?s| is) (today|it going|business)|overview|status|today)\b")


def _membership(user):
    from apps.partners.team import LEVEL, membership_of

    m = membership_of(user)
    return m, (LEVEL.get(m.role, 0) if m else 0)


def _items(rows: list, n: int = 5) -> list[dict]:
    out = []
    for w in rows[:n]:
        d = w if isinstance(w, dict) else w.as_dict()
        out.append({"title": d["title"], "subtitle": " · ".join(x for x in [d.get("status_label"), d.get("subtitle"), d.get("ref")] if x),
                    "path": d.get("link") or "/work"})
    return out


def _overdue(rows) -> list:
    now = timezone.now()
    late = []
    for w in rows:
        d = w if isinstance(w, dict) else w.as_dict()
        dl = d.get("deadline")
        if dl and datetime.fromisoformat(dl) < now:
            late.append(d)
    return late


def answer(user, question: str) -> dict:
    """The answer, plus internal keys the view strips: `outcome` and `lesson` (the learned phrasing used, if any)."""
    q = lang.normalise(question.strip()[:500]).lower()
    lesson = learning.rewrite(None, q, surface="partner")  # a partner phrasing a reviewer taught Buddy in Business OS
    if lesson:
        q = lesson.meaning.lower()
    out = _answer(user, q, lesson)
    out["lesson"] = lesson
    return out


def _answer(user, q: str, lesson) -> dict:
    from apps.partners import workspace
    from apps.partners.team import MANAGER, LEVEL

    m, level = _membership(user)
    if m is None or not m.partner.is_onboarded:
        return {"answer": "Finish setting up your Partner profile first — then I can help with your business.", "items": [], "actions": []}
    partner = m.partner
    if PLATFORM.search(q):
        return {"answer": "I can only see your own business on Click — not other partners, customers’ personal details or Click’s platform "
                          "figures.", "items": [], "actions": [], "denied": True}
    provider = workspace.provider_for(partner)
    state, message = provider.connection()
    if state != "live":
        return {"answer": message or "Your workspace isn’t live yet.", "items": [], "actions": []}
    noun = provider.config.get("work_noun", "work")

    if EARN.search(q):
        if level < LEVEL[MANAGER]:
            return {"answer": "Earnings are for managers and the owner of this business. Ask the owner if you need them.", "items": [], "actions": [], "denied": True}
        days = 7 if re.search(r"\bweek\b", q) else 30 if re.search(r"\bmonth\b", q) else 1
        e = workspace.build_earnings(partner, days)
        span = "today" if days == 1 else f"in the last {days} days"
        return {"answer": f"{e['label']} {span}: ₹{float(e['total']):,.2f} from {e['count']} {e.get('count_label') or noun}." + (f" {e['note']}" if e.get("note") else ""),
                "items": [], "actions": [{"label": "Open earnings", "path": "/earnings"}]}

    views = {v["key"]: v for v in provider.views()}
    if STOCK.search(q) and not DELAY.search(q):
        key = next((k for k in ("inventory", "stock", "low") if k in views), None)
        if key is None:
            return {"answer": "Your workspace doesn’t track stock on Click, so I can’t tell what’s running low.", "items": [], "actions": []}
        rows = provider.work(key, limit=20)
        if not rows:
            return {"answer": "Nothing is low or out of stock right now. 👍", "items": [], "actions": []}
        out = sum(1 for r in rows if r.status == "out_of_stock")
        return {"answer": f"{len(rows)} item{'s' if len(rows) != 1 else ''} need restocking" + (f", {out} already out of stock" if out else "") + ".",
                "items": _items(rows, 8), "actions": [{"label": "Open inventory alerts", "path": f"/work?view={key}"}]}

    if NEXT.search(q):
        active = provider.active()
        nav = next((w for w in active if w.navigate), None)
        if nav:
            return {"answer": f"Next: {nav.navigate.get('label') or nav.title} — {nav.status_label.lower()} for {nav.title}.",
                    "items": _items([nav]), "actions": [{"label": "Open the job", "path": nav.link or "/work"}]}
        incoming = provider.action_required()
        if incoming:
            return {"answer": f"No active {noun} right now. {len(incoming)} request{'s' if len(incoming) != 1 else ''} waiting for you.",
                    "items": _items(incoming), "actions": [{"label": "Open requests", "path": "/work"}]}
        on = workspace.availability_state(partner, provider)
        return {"answer": "Nothing assigned right now." + ("" if on.get("is_on") else " You’re offline — go online to receive requests."),
                "items": [], "actions": [{"label": "Open Home", "path": "/home"}]}

    if DELAY.search(q):
        need, active = provider.action_required(), provider.active()
        late = _overdue([*need, *active])
        waiting = [w.as_dict() for w in need]
        if not late and not waiting:
            return {"answer": f"Nothing is running late — no {noun} is past its time right now.", "items": [], "actions": []}
        lead = (f"{len(late)} {noun} {'is' if len(late) == 1 else 'are'} past the time they should have been handled. " if late else "") + \
            (f"{len(waiting)} waiting for you to act. " if waiting else "")
        tip = "Accept or update the oldest first; if you’re overloaded, pause new orders from Home so delays don’t grow." if waiting else \
            "Mark progress on the oldest first so customers see the right status."
        return {"answer": lead + tip, "items": _items(late or waiting), "actions": [{"label": "Open work queue", "path": "/work"}]}

    if TODAY.search(q) and not SUMMARY.search(q.replace("today", "")):
        rows = [*provider.action_required(), *provider.active(), *provider.incoming()]
        if not rows:
            return {"answer": f"No {noun} on your queue right now.", "items": [], "actions": [{"label": "Open work", "path": "/work"}]}
        return {"answer": f"{len(rows)} {noun} on your queue now: {len(provider.action_required())} need action, {len(provider.active())} in progress.",
                "items": _items(rows, 8), "actions": [{"label": "Open work", "path": "/work"}]}

    if SUMMARY.search(q) or not q:
        home = workspace.build_home(partner)
        metrics = home["metrics"]["data"] if home["metrics"]["status"] == "ok" else []
        parts = [f"{x['label']}: {x['display']}" for x in metrics]
        need = home["action_required"]["data"] if home["action_required"]["status"] == "ok" else []
        lead = home["context"] or "Here’s today."
        return {"answer": lead + (" " + "; ".join(parts) + "." if parts else ""), "items": _items(need),
                "actions": [{"label": "Open Home", "path": "/home"}]}

    learning.record_miss(q, "not_understood", surface="partner")  # shows in Business OS → Buddy, where it can be taught
    if lesson:
        learning.lesson_missed(lesson)
    return {"answer": "I can summarise today, find delays, show today’s queue, check low stock, tell a driver where to go next, and (for "
                      "managers) show earnings. Try “How’s today going?”", "items": [], "actions": [
        {"label": "How’s today?", "prompt": "How's today going?"}, {"label": "Anything delayed?", "prompt": "Is anything delayed?"}],
            "outcome": "not_understood"}

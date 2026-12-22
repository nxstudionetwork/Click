"""Legal in global search, Business AI, alerts and documents. Search, AI and alerts use the same visibility as the
screens (scope, involvement, classification, privilege). AI summarises dates, obligations and status; it never gives legal
advice, approves, signs, renews or terminates, and never reads privileged material the person can't open."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.documents import access as doc_access
from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core
from .models import Contract, Deadline, LegalHold, Matter, Obligation


def _s_contracts(ctx, q, n):
    qs = core.visible_contracts(ctx).filter(Q(number__iexact=q) | Q(title__icontains=q) | Q(counterparty__legal_name__icontains=q) | Q(counterparty_name__icontains=q))
    return [{"id": str(c.pk), "title": f"{c.number} · {c.title}", "subtitle": f"Contract · {c.get_status_display()}", "path": f"/legal/contracts/{c.pk}"}
            for c in qs.select_related("counterparty")[:n]]


def _s_matters(ctx, q, n):
    qs = core.visible_matters(ctx).filter(Q(number__iexact=q) | Q(title__icontains=q) | Q(case_number__iexact=q))
    return [{"id": str(m.pk), "title": f"{m.number} · {m.title}", "subtitle": f"Matter · {m.get_kind_display()} · {m.get_status_display()}",
             "path": f"/legal/matters?open={m.pk}"} for m in qs[:n]]


for _p in (search_mod.Provider("legal_contract", "Contracts", None, _s_contracts), search_mod.Provider("legal_matter", "Legal matters", "legal.matter.view", _s_matters)):
    search_mod.PROVIDERS[_p.type] = _p

NOT_ADVICE = " (A summary of records — not legal advice.)"


def _ai_renewals(ctx, q):
    today = timezone.localdate()
    cs = [c for c in core.visible_contracts(ctx).filter(status__in=["active", "expiring"], ends_on__isnull=False) if core.notice_deadline(c)
          and today <= core.notice_deadline(c) <= today + timedelta(days=90)]
    if not cs:
        return {"answer": "No notice deadlines in the next 90 days for contracts you can see." + NOT_ADVICE, "link": "/legal/renewals"}
    cs.sort(key=core.notice_deadline)
    return {"answer": "Notice deadlines: " + "; ".join(f"{c.number} {c.title} — notice by {core.notice_deadline(c):%d %b}"
                                                      + (" (auto-renews)" if c.renewal_type == "automatic" else "") for c in cs[:8]) + "." + NOT_ADVICE,
            "link": "/legal/renewals"}


def _ai_obligations(ctx, q):
    ob = Obligation.objects.filter(contract__in=core.visible_contracts(ctx), status__in=["due", "overdue", "breached"]).select_related("contract").order_by("due_on")[:8]
    if not ob:
        return {"answer": "No obligations are due, overdue or breached." + NOT_ADVICE, "link": "/legal/obligations"}
    return {"answer": "Obligations needing action: " + "; ".join(f"{o.number} {o.title} ({o.contract.number}, {o.get_status_display().lower()}, due {o.due_on:%d %b})"
                                                                 for o in ob) + "." + NOT_ADVICE, "link": "/legal/obligations"}


def _ai_contract(ctx, q):
    words = [w for w in q.replace("?", " ").split() if w.upper().startswith("CTR-")]
    c = core.visible_contracts(ctx).filter(number__iexact=words[0]).first() if words else None
    if c is None:
        return {"answer": "Name the contract number (CTR-…) you can access." + NOT_ADVICE, "link": "/legal/contracts"}
    nd = core.notice_deadline(c)
    return {"answer": f"{c.number} {c.title}: {c.get_status_display()}, counterparty {c.party}, {c.get_renewal_type_display().lower()}, "
                      f"ends {c.ends_on or '—'}, notice {c.notice_days} days{f' (by {nd:%d %b %Y})' if nd else ''}, risk {c.risk_level}, "
                      f"{c.obligations.exclude(status__in=['completed', 'waived', 'cancelled']).count()} open obligations." + NOT_ADVICE,
            "link": f"/legal/contracts/{c.pk}"}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("legal_renewals", "Contract renewals & notice deadlines", "legal.contract.view", ("renewal", "notice deadline", "expiring contract", "auto-renew"), _ai_renewals),
    ai_mod.Tool("legal_obligations", "Contract obligations", "legal.obligation.view", ("obligation", "overdue obligation", "breach"), _ai_obligations),
    ai_mod.Tool("legal_contract", "Contract summary", "legal.contract.view", ("ctr-", "summarise contract", "summarize contract", "contract status"), _ai_contract),
]


@alerts_mod.detector("legal.obligations", category="legal", source="Legal", permission="legal.obligation.view")
def _obligations(org):
    over = Obligation.objects.filter(organization=org, status__in=["overdue", "breached"], contract__classification__in=["public", "internal"]).count()
    if not over:
        return []
    return [alerts_mod.Found("obligations", "high", f"{over} contract obligation(s) overdue or breached", link="/legal/obligations?status=overdue", metric=Decimal(over))]


@alerts_mod.detector("legal.notice", category="legal", source="Legal", permission="legal.contract.view")
def _notice(org):
    today = timezone.localdate()
    n = sum(1 for c in Contract.objects.filter(organization=org, status__in=["active", "expiring"], renewal_type="automatic", renewal_decision="",
                                               ends_on__isnull=False, classification__in=["public", "internal"])
            if core.notice_deadline(c) and today <= core.notice_deadline(c) <= today + timedelta(days=30))
    if not n:
        return []
    return [alerts_mod.Found("notice", "medium", f"{n} auto-renewing contract(s) reach their notice deadline within 30 days", link="/legal/renewals",
                             metric=Decimal(n))]


@alerts_mod.detector("legal.deadlines", category="legal", source="Legal", permission="legal.matter.view")
def _deadlines(org):
    n = Deadline.objects.filter(organization=org, status="open", due_on__lt=timezone.localdate()).exclude(matter__classification="privileged").count()
    if not n:
        return []
    return [alerts_mod.Found("deadlines", "high", f"{n} legal deadline(s) passed without an outcome", link="/legal/deadlines", metric=Decimal(n))]


# --- documents: contract and matter files follow the record's visibility; held records can't be archived ---------------
@doc_access.register("legal.contract")
def _doc_contract(ctx, resource_id, action, document=None):
    c = core.visible_contracts(ctx).filter(pk=resource_id).first() if resource_id else None
    if c is None:
        return False
    if action == "view":
        return True
    if action == "archive" and core.on_hold(c.organization, "legal.contract", c.pk):
        return False
    if action == "upload" and c.status not in core.EDITABLE + ("pending_signature",):
        return core.can_manage(ctx, c) and action == "upload" and c.status in core.LIVE  # executed copies / evidence only
    return core.can_manage(ctx, c)


@doc_access.register("legal.matter")
def _doc_matter(ctx, resource_id, action, document=None):
    m = core.visible_matters(ctx).filter(pk=resource_id).first() if resource_id else None
    if m is None:
        return False
    if action == "archive" and LegalHold.objects.filter(matter=m, status="active").exists():
        return False
    return action == "view" or ctx.user.pk == m.owner_id or m.team.filter(pk=ctx.user.pk).exists() or ctx.has("legal.matter.manage")


@doc_access.register("legal.obligation")
def _doc_obligation(ctx, resource_id, action, document=None):
    o = Obligation.objects.filter(organization=ctx.organization, pk=resource_id, contract__in=core.visible_contracts(ctx)).first() if resource_id else None
    if o is None:
        return False
    return action in ("view", "upload") and (action == "view" or ctx.user.pk in (o.owner_id, o.reviewer_id) or core.can_manage(ctx, o.contract)) or (
        action == "verify" and ctx.user.pk != o.owner_id and core.can_manage(ctx, o.contract))

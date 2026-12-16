"""Documents & Knowledge in global search, Business AI, alerts and automation.

Everything reads through the same access rules as the library (classification, department, shares, published-only for
readers), so search results, AI answers and alerts never reveal a document someone can't open. Automation sources only
expose public and internal documents: run logs and notifications go to automation owners who may not be cleared for more."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.workspace import ai as ai_mod
from apps.workspace import alerts as alerts_mod
from apps.workspace import search as search_mod

from . import core
from .models import Disposition, KnowledgeArticle, LibraryDocument


def _docs(ctx, q, n):
    qs = core.docs_for(ctx).exclude(status="disposed")
    cond = Q(number__iexact=q) | Q(title__icontains=q) | Q(tags__contains=[q.lower()])
    return [{"id": str(d.pk), "title": f"{d.number} · {d.title}", "subtitle": f"{d.doc_type.name} · {d.get_status_display()}"
             + (f" · v{d.published_version.label}" if d.published_version_id else ""), "path": f"/documents/library?open={d.pk}"}
            for d in qs.filter(cond).select_related("doc_type", "published_version")[:n]]


def _articles(ctx, q, n):
    qs = core.articles_for(ctx)
    cond = Q(number__iexact=q) | Q(title__icontains=q) | Q(published_version__title__icontains=q) | Q(tags__contains=[q.lower()])
    return [{"id": str(a.pk), "title": f"{a.number} · {a.published_version.title if a.published_version_id else a.title}",
             "subtitle": f"{a.get_kind_display()} · " + (f"v{a.published_version.label}" if a.published_version_id else a.get_status_display()),
             "path": f"/documents/knowledge?open={a.pk}"} for a in qs.filter(cond).select_related("published_version")[:n]]


def _terms(ctx, q, n):
    return [{"id": str(t.pk), "title": t.term, "subtitle": f"Glossary · {t.definition[:80]}", "path": f"/documents/glossary?open={t.pk}"}
            for t in core.terms_for(ctx).filter(Q(term__icontains=q) | Q(synonyms__contains=[q.lower()]))[:n]]


for _p in (search_mod.Provider("document", "Documents", "documents.document.view", _docs),
           search_mod.Provider("knowledge", "Knowledge", "documents.document.view", _articles),
           search_mod.Provider("glossary", "Business glossary", "documents.document.view", _terms)):
    search_mod.PROVIDERS[_p.type] = _p


def _ai_knowledge(ctx, q):
    r = core.ask(ctx, q)
    lead = r.get("lead") or {}
    return {"answer": r["answer"], "link": lead.get("path") or "/documents/ask", "sources": r.get("sources", [])}


ai_mod.EXTRA_TOOLS += [
    ai_mod.Tool("knowledge", "Approved knowledge", "documents.document.view",
                ("sop", "procedure", "how do i", "how to", "policy", "glossary", "definition of", "what does", "knowledge", "guideline", "playbook"),
                _ai_knowledge),
]


@alerts_mod.detector("documents.expiring", category="compliance", source="Documents & Knowledge", permission="documents.record.view")
def _expiring(org):
    today = timezone.localdate()
    live = LibraryDocument.objects.filter(organization=org).exclude(status__in=["archived", "disposed", "retired", "superseded"])
    expired = live.filter(expires_on__lt=today).count()
    soon = live.filter(expires_on__gte=today, expires_on__lte=today + timedelta(days=30)).count()
    out = []
    if expired:
        out.append(alerts_mod.Found("expired", "high", f"{expired} document(s) have expired", link="/documents/library?status=published",
                                    metric=Decimal(expired)))
    if soon:
        out.append(alerts_mod.Found("expiring", "medium", f"{soon} document(s) expire within 30 days", link="/documents", metric=Decimal(soon)))
    return out


@alerts_mod.detector("documents.reviews", category="compliance", source="Documents & Knowledge", permission="documents.knowledge.approve")
def _reviews(org):
    today = timezone.localdate()
    n = LibraryDocument.objects.filter(organization=org, status="review_due", review_on__lt=today - timedelta(days=14)).count()
    n += KnowledgeArticle.objects.filter(organization=org, status="review_due", review_on__lt=today - timedelta(days=14)).count()
    if not n:
        return []
    return [alerts_mod.Found("overdue", "medium", f"{n} document / knowledge review(s) more than two weeks overdue", link="/documents/reviews",
                             metric=Decimal(n))]


@alerts_mod.detector("documents.ownerless", category="compliance", source="Documents & Knowledge", permission="documents.knowledge.approve")
def _ownerless(org):
    n = KnowledgeArticle.objects.filter(organization=org, kind__in=["sop", "procedure", "playbook"], published_version__isnull=False).filter(
        Q(owner__isnull=True) | Q(owner__is_active=False)).count()
    if not n:
        return []
    return [alerts_mod.Found("ownerless", "high", f"{n} published SOP / procedure(s) have no active owner", link="/documents/quality", metric=Decimal(n))]


@alerts_mod.detector("documents.dispositions", category="compliance", source="Documents & Knowledge", permission="documents.record.manage")
def _dispositions(org):
    n = Disposition.objects.filter(organization=org, status__in=["proposed", "blocked"]).count()
    if not n:
        return []
    return [alerts_mod.Found("dispositions", "medium", f"{n} record(s) at the end of retention need a decision", link="/documents/records/dispositions",
                             metric=Decimal(n))]


# --- automation trigger sources (registered into AI & Automation's catalog) ---
def _src_expiring(org, p):
    today = timezone.localdate()
    days = int(p.get("days") or 60)
    for d in LibraryDocument.objects.filter(organization=org, classification__in=["public", "internal"], expires_on__gte=today,
                                            expires_on__lte=today + timedelta(days=days)).exclude(
            status__in=["archived", "disposed", "retired", "superseded"]).select_related("owner", "doc_type"):
        yield {"record_type": "documents.library", "id": d.pk, "label": f"{d.number} · {d.title}", "link": f"/documents/library?open={d.pk}", "owner": d.owner,
               "fields": {"days_left": (d.expires_on - today).days, "type": d.doc_type.key, "status": d.status}}


def _src_review(org, p):
    for d in LibraryDocument.objects.filter(organization=org, classification__in=["public", "internal"], status="review_due").select_related("owner",
                                                                                                                                         "doc_type"):
        yield {"record_type": "documents.library", "id": d.pk, "label": f"{d.number} · {d.title}", "link": f"/documents/library?open={d.pk}", "owner": d.owner,
               "fields": {"type": d.doc_type.key, "days_overdue": (timezone.localdate() - d.review_on).days if d.review_on else 0}}


try:
    from apps.automation import core as auto_core

    for _s in (auto_core.Source("documents.document.expiring", "Document nearing expiry", "documents", "documents.document.view", ("days_left", "type", "status"),
                                _src_expiring, {"days": 60}),
               auto_core.Source("documents.review.due", "Document review due", "documents", "documents.document.view", ("type", "days_overdue"), _src_review)):
        auto_core.SOURCES.setdefault(_s.key, _s)
except ImportError:  # automation not installed
    pass

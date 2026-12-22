"""Documents & Knowledge API (/api/v1/os/knowledge/*). The web app shows it at /documents.

Home and My Work, upload with duplicate check, new versions, preview and controlled download (published version for
readers, watermark on confidential text, audited), version comparison, AI-assisted metadata, sharing (external links
only when switched on), favourites, global search with saved searches, Ask Knowledge, knowledge quality and usage,
policies (from GRC), the policy → SOP → control graph, template generation, request fulfilment, legal-hold release,
disposition, files attached across modules, settings and jobs. Registers are served under r/<kind>."""

from __future__ import annotations

import mimetypes
from datetime import timedelta

from django.db.models import Count, F, Q, Sum
from django.http import FileResponse, HttpResponse
from django.utils import timezone
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.finance.views import FinView

from . import core
from .models import (Disposition, DocTemplate, DocumentRequest, DocumentReview, DocumentShare, Favorite, KnowledgeArticle, KnowledgeFeedback, LegalHold,
                     LibraryDocument, SearchLog)
from .regs import REGISTRY

P = "/documents"
NAV = [
    ("docs", "Documents", [("home", "Home", P, None), ("library", "Library", f"{P}/library", "documents.document.view"),
                           ("mine", "My documents", f"{P}/library?scope=mine", "documents.document.view"),
                           ("shared", "Shared with me", f"{P}/library?scope=shared", "documents.document.view"),
                           ("favorites", "Favorites", f"{P}/library?scope=favorites", "documents.document.view"),
                           ("files", "Files across modules", f"{P}/files", "documents.document.view"),
                           ("requests", "Document requests", f"{P}/requests", "documents.document.view"),
                           ("reviews", "Reviews", f"{P}/reviews", "documents.document.view"),
                           ("templates", "Templates", f"{P}/templates", "documents.template.view")]),
    ("knowledge", "Knowledge", [("knowledge", "Knowledge base", f"{P}/knowledge", "documents.document.view"),
                                ("ask", "Ask Knowledge", f"{P}/ask", "documents.document.view"),
                                ("policies", "Policies", f"{P}/policies", "documents.document.view"),
                                ("glossary", "Glossary", f"{P}/glossary", "documents.document.view"),
                                ("feedback", "Feedback", f"{P}/feedback", "documents.document.view"),
                                ("quality", "Knowledge quality", f"{P}/quality", "documents.knowledge.approve")]),
    ("records", "Records", [("records", "Records", f"{P}/records", "documents.record.view"),
                            ("retention", "Retention policies", f"{P}/records/retention", "documents.record.view"),
                            ("holds", "Legal holds", f"{P}/records/holds", "documents.record.view"),
                            ("dispositions", "Disposition", f"{P}/records/dispositions", "documents.record.view")]),
    ("discover", "Search", [("search", "Search", f"{P}/search", "documents.document.view")]),
    ("admin", "Administration", [("types", "Document types", f"{P}/types", "documents.settings.configure"),
                                 ("taxonomy", "Taxonomy", f"{P}/taxonomy", "documents.settings.configure"),
                                 ("shares", "Shares & links", f"{P}/shares", "documents.document.share"),
                                 ("usage", "Usage", f"{P}/usage", "documents.knowledge.approve"),
                                 ("settings", "Settings", f"{P}/settings", "documents.settings.view")]),
]
SETTINGS_FIELDS = ("expiry_thresholds", "max_upload_mb", "allow_external_sharing", "external_link_max_days", "default_review_months", "stale_after_days",
                   "watermark_confidential")


def _allowed(ctx, perm):
    return perm is None or any(ctx.has(p) for p in perm.split("|"))


def _doc(ctx, pk) -> LibraryDocument:
    return REGISTRY.get(ctx, REGISTRY.kind("documents"), pk)


def _row(d: LibraryDocument):
    return {"id": str(d.pk), "number": d.number, "title": d.title, "status": d.status, "statusLabel": d.get_status_display(),
            "classification": d.classification, "type": d.doc_type.name, "owner": core._n(d.owner), "updatedAt": d.updated_at,
            "version": d.published_version.label if d.published_version_id else None, "expiresOn": d.expires_on, "reviewOn": d.review_on}


class NavView(FinView):
    def get(self, request):
        ctx = self.authz
        return Response({"sections": [{"key": k, "label": lbl, "items": vis} for k, lbl, items in NAV
                                      if (vis := [{"key": a, "label": b, "path": c} for a, b, c, perm in items if _allowed(ctx, perm)])]})


class HomeView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("documents.document.view")
        today = timezone.localdate()
        docs = core.docs_for(ctx).select_related("doc_type", "owner", "published_version")
        s = core.settings_for(ctx.organization)
        horizon = today + timedelta(days=max(s.expiry_thresholds or [90]))
        u = ctx.user
        mine = docs.filter(Q(owner=u) | Q(author=u))
        out = {
            "kpis": {"total": docs.exclude(status__in=["archived", "disposed"]).count(),
                     "recent": docs.filter(created_at__gte=timezone.now() - timedelta(days=30)).count(),
                     "inReview": docs.filter(status="review").count(), "awaitingPublish": docs.filter(status="approved").count(),
                     "expiring": docs.filter(expires_on__gte=today, expires_on__lte=horizon).exclude(status__in=["archived", "disposed"]).count(),
                     "expired": docs.filter(expires_on__lt=today).exclude(status__in=["archived", "disposed", "retired", "superseded"]).count(),
                     "reviewDue": docs.filter(status="review_due").count(), "published": docs.filter(published_version__isnull=False).count(),
                     "articles": core.articles_for(ctx).filter(published_version__isnull=False).count()},
            "byClassification": dict(docs.exclude(status="disposed").values_list("classification").annotate(n=Count("id"))),
            "byType": list(docs.exclude(status="disposed").values("doc_type__name").annotate(n=Count("id")).order_by("-n")[:8]),
            "myWork": {
                "drafts": [_row(d) for d in mine.filter(status__in=["draft", "changes_requested"])[:8]],
                "reviews": [{"id": str(r.pk), "number": r.number, "document": f"{r.document.number} · {r.document.title}", "due": r.due_on}
                            for r in DocumentReview.objects.filter(organization=ctx.organization, reviewer=u, status="open").select_related("document")[:8]],
                "expiring": [_row(d) for d in mine.filter(expires_on__isnull=False, expires_on__lte=horizon).exclude(
                    status__in=["archived", "disposed", "retired", "superseded"]).order_by("expires_on")[:8]],
                "requests": [{"id": str(r.pk), "number": r.number, "title": r.title, "due": r.due_on, "status": r.get_status_display()}
                             for r in DocumentRequest.objects.filter(organization=ctx.organization, owner=u, status__in=["open", "in_progress", "rejected"])[:8]],
                "needsMetadata": [_row(d) for d in mine.filter(Q(description="") | Q(department__isnull=True)).exclude(status__in=["archived", "disposed"])[:8]],
            },
            "recentlyPublished": [_row(d) for d in docs.filter(published_version__isnull=False).order_by("-published_version__published_at")[:8]],
            "recentlyUpdated": [_row(d) for d in docs.order_by("-updated_at")[:8]],
            "sharedWithMe": [_row(d) for d in docs.filter(pk__in=core.share_doc_ids(ctx)).exclude(owner=u)[:8]],
            "canCreate": ctx.has("documents.document.create"),
        }
        if ctx.has("documents.record.view"):
            out["records"] = {"records": docs.filter(is_record=True).count(), "holds": LegalHold.objects.filter(organization=ctx.organization, status="active").count(),
                              "retentionDue": docs.filter(is_record=True, retention_end__lte=today + timedelta(days=90)).exclude(status="disposed").count(),
                              "dispositions": Disposition.objects.filter(organization=ctx.organization, status__in=["proposed", "in_approval", "approved",
                                                                                                                      "blocked"]).count()}
        if ctx.has("documents.settings.view"):
            from apps.documents.models import DocumentVersion

            out["storage"] = {"bytes": DocumentVersion.objects.filter(document__organization=ctx.organization).aggregate(s=Sum("size"))["s"] or 0,
                              "files": DocumentVersion.objects.filter(document__organization=ctx.organization).count()}
        return Response(out)


class LibraryView(FinView):
    """Scoped lists the register can't express: mine, shared with me, favorites, recent, archived."""

    def get(self, request):
        ctx = self.authz
        ctx.require("documents.document.view")
        scope = request.query_params.get("scope", "all")
        docs = core.docs_for(ctx).select_related("doc_type", "owner", "published_version")
        u = ctx.user
        if scope == "mine":
            docs = docs.filter(Q(owner=u) | Q(author=u))
        elif scope == "shared":
            docs = docs.filter(pk__in=core.share_doc_ids(ctx)).exclude(owner=u)
        elif scope == "favorites":
            docs = docs.filter(pk__in=Favorite.objects.filter(user=u, document__isnull=False).values("document_id"))
        elif scope == "recent":
            docs = docs.filter(updated_at__gte=timezone.now() - timedelta(days=14))
        elif scope == "archived":
            docs = docs.filter(status__in=["archived", "retired", "superseded"])
        elif scope == "published":
            docs = docs.filter(published_version__isnull=False).exclude(status__in=["archived", "disposed", "retired", "superseded"])
        return Response({"results": [_row(d) for d in docs.order_by("-updated_at")[:200]]})


class UploadView(FinView):
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        ctx = self.authz
        files = request.FILES.getlist("file") or request.FILES.getlist("files")
        if not files:
            raise DomainError("Choose a file.", code="validation_error", details={"file": ["Choose a file."]})
        if len(files) > 20:
            raise DomainError("Upload up to 20 files at a time.", code="validation_error")
        out, errors = [], []
        for f in files:
            data = request.data.copy()
            if len(files) > 1:
                data["title"] = ""
            try:
                d, dups = core.create_with_file(ctx, request, data, f)
                out.append({**_row(d), "possibleDuplicates": dups})
            except DomainError as e:
                if len(files) == 1:
                    raise
                errors.append({"file": f.name, "error": str(e.detail if hasattr(e, "detail") else e)})
        return Response({"results": out, "errors": errors}, status=201)


class VersionUploadView(FinView):
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        ctx = self.authz
        d = _doc(ctx, pk)
        f = request.FILES.get("file")
        if f is None:
            raise DomainError("Choose a file.", code="validation_error", details={"file": ["Choose a file."]})
        v = core.add_file(ctx, request, d, f, major=str(request.data.get("major", "")).lower() in ("1", "true", "yes"), notes=str(request.data.get("notes", "")))
        return Response({"version": v.label, "state": v.state, "possibleDuplicates": core.duplicates(ctx, v.sha256, "", exclude=d.pk)}, status=201)


def _serve(ctx, request, d: LibraryDocument, label, inline: bool):
    v = core.readable_version(ctx, d, label)
    if v is None:
        raise DomainError("No readable version yet.", code="not_found", status_code=404)
    sf = core.version_file(d, v)
    sensitive = d.classification not in ("public", "internal")
    LibraryDocument.objects.filter(pk=d.pk).update(**({"views": F("views") + 1} if inline else {"downloads": F("downloads") + 1}))
    if sensitive or not inline:
        record(request, "documents.library.download" if not inline else "documents.library.preview", category="data", module="documents", resource=d,
               metadata={"version": v.label}, sensitive=sensitive)
    if sf is None or not sf.file:
        text = v.text or ""
        if sensitive and core.settings_for(d.organization).watermark_confidential:
            text = f"[{core.watermark(ctx, d)}]\n\n{text}"
        resp = HttpResponse(text, content_type="text/plain; charset=utf-8")
        resp["Content-Disposition"] = f'{"inline" if inline else "attachment"}; filename="{d.number}-v{v.label}.txt"'
    elif sf.content_type == "text/plain" and sensitive and core.settings_for(d.organization).watermark_confidential:
        body = sf.file.open("rb").read().decode("utf-8", errors="replace")
        resp = HttpResponse(f"[{core.watermark(ctx, d)}]\n\n{body}", content_type="text/plain; charset=utf-8")
        resp["Content-Disposition"] = f'{"inline" if inline else "attachment"}; filename="{sf.file_name}"'
    else:
        resp = FileResponse(sf.file.open("rb"), content_type=sf.content_type or mimetypes.guess_type(sf.file_name)[0] or "application/octet-stream")
        resp["Content-Disposition"] = f'{"inline" if inline else "attachment"}; filename="{sf.file_name}"'
    if sensitive:
        resp["X-Click-Classification"] = d.classification
        resp["X-Click-Watermark"] = core.watermark(ctx, d)[:200]
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, no-store"
    return resp


class DownloadView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        return _serve(ctx, request, _doc(ctx, pk), request.query_params.get("version"), inline=request.query_params.get("inline") == "1")


class PreviewView(FinView):
    """What the browser can show: text inline (watermarked if confidential), PDFs and images through the inline download."""

    def get(self, request, pk):
        ctx = self.authz
        d = _doc(ctx, pk)
        v = core.readable_version(ctx, d, request.query_params.get("version"))
        if v is None:
            return Response({"available": False, "reason": "No published version yet."})
        sf = core.version_file(d, v)
        ctype = sf.content_type if sf else "text/plain"
        LibraryDocument.objects.filter(pk=d.pk).update(views=F("views") + 1)
        sensitive = d.classification not in ("public", "internal")
        if sensitive:
            record(request, "documents.library.preview", category="data", module="documents", resource=d, metadata={"version": v.label}, sensitive=True)
        out = {"available": True, "version": v.label, "state": v.state, "authoritative": v.state == "published", "contentType": ctype,
               "fileName": sf.file_name if sf else f"{d.number}.txt", "size": sf.size if sf else len(v.text or ""), "classification": d.classification,
               "watermark": core.watermark(ctx, d) if sensitive else None}
        if ctype == "text/plain":
            out["text"] = (v.text or "")[:core.MAX_TEXT_PREVIEW]
            out["mode"] = "text"
        elif ctype == "application/pdf" or ctype.startswith("image/"):
            out["mode"] = "pdf" if ctype == "application/pdf" else "image"
        else:
            out["mode"] = "download"
            out["reason"] = "This file type can't be previewed in the browser — download it securely instead."
        return Response(out)


class CompareView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        return Response(core.compare(ctx, _doc(ctx, pk), request.query_params.get("a", ""), request.query_params.get("b", "")))


class AssistView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        d = _doc(ctx, pk)
        return Response(core.assist(ctx, d))


class ShareView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        d = _doc(ctx, pk)
        s, token = core.share(ctx, request, d, request.data)
        out = {"id": str(s.pk), "kind": s.kind, "expiresAt": s.expires_at}
        if token:
            out["link"] = f"/api/v1/os/knowledge/shared/{token}"
            out["note"] = "Copy this link now — it is shown only once. It expires automatically and can be revoked."
        return Response(out, status=201)


class RevokeShareView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        s = DocumentShare.objects.filter(pk=pk, organization=ctx.organization).select_related("document").first()
        if s is None or not core.can_see_doc(ctx, s.document):
            raise DomainError("Not found.", code="not_found", status_code=404)
        if not (ctx.user.pk in (s.document.owner_id, s.shared_by_id) or ctx.has("documents.document.share")):
            raise DomainError("You can't revoke this share.", code="permission_denied", status_code=403)
        if s.revoked_at is None:
            s.revoked_at, s.revoked_by = timezone.now(), request.user
            s.save(update_fields=["revoked_at", "revoked_by", "updated_at"])
            record(request, "documents.library.share_revoked", category="access", module="documents", resource=s.document, new={"kind": s.kind})
            core.ev(s.document, "unshared", f"{s.get_kind_display()} share revoked", request.user)
        return Response({"ok": True})


class ExternalShareView(APIView):
    """An expiring external link (only when an administrator has turned external sharing on). View-only unless the share allows
    download; every opening is counted and logged on the document."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_scope = "search"

    def get(self, request, token):
        s = core.external_share(token)
        if s is None:
            return Response({"detail": "This link is not available."}, status=404)
        d = s.document
        v = d.published_version
        if request.query_params.get("download") == "1":
            if not s.can_download:
                return Response({"detail": "This link is view-only."}, status=403)
            sf = core.version_file(d, v)
            if sf is None or not sf.file:
                resp = HttpResponse(v.text or "", content_type="text/plain; charset=utf-8")
            else:
                resp = FileResponse(sf.file.open("rb"), content_type=sf.content_type)
                resp["Content-Disposition"] = f'attachment; filename="{sf.file_name}"'
            resp["Cache-Control"] = "private, no-store"
            resp["X-Content-Type-Options"] = "nosniff"
            return resp
        return Response({"number": d.number, "title": d.title, "version": v.label, "effectiveOn": d.effective_on, "organization": s.organization.name,
                         "text": (v.text or "")[:core.MAX_TEXT_PREVIEW] if v.text else None, "canDownload": s.can_download,
                         "expiresAt": s.expires_at, "sharedFor": s.recipient_label})


class FavoriteView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        kind = request.data.get("kind", "document")
        if kind == "article":
            a = REGISTRY.get(ctx, REGISTRY.kind("articles"), pk)
            fav = Favorite.objects.filter(organization=ctx.organization, user=ctx.user, article=a).first()
            if fav:
                fav.delete()
                return Response({"favorite": False})
            Favorite.objects.create(organization=ctx.organization, user=ctx.user, article=a)
            return Response({"favorite": True})
        d = _doc(ctx, pk)
        fav = Favorite.objects.filter(organization=ctx.organization, user=ctx.user, document=d).first()
        if fav:
            fav.delete()
            return Response({"favorite": False})
        Favorite.objects.create(organization=ctx.organization, user=ctx.user, document=d)
        return Response({"favorite": True})


class ArticleReadView(FinView):
    def get(self, request, pk):
        ctx = self.authz
        a = REGISTRY.get(ctx, REGISTRY.kind("articles"), pk)
        KnowledgeArticle.objects.filter(pk=a.pk).update(views=F("views") + 1)
        return Response(core.art_payload(ctx, a, working_copy=request.query_params.get("working") == "1"))


class SearchView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("documents.document.view")
        qp = request.query_params
        filters = {k: qp.get(k) for k in ("classification", "status", "doc_type_id", "department_id", "folder_id", "tag", "kind") if qp.get(k)}
        return Response(core.search(ctx, qp.get("q", ""), scope=qp.get("scope", "all"), filters=filters))


class AskView(FinView):
    def post(self, request):
        ctx = self.authz
        ctx.require("documents.document.view")
        return Response(core.ask(ctx, str(request.data.get("question") or "")))


class QualityView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("documents.knowledge.approve")
        return Response(core.quality(ctx))


class UsageView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("documents.knowledge.approve")
        org = ctx.organization
        since = timezone.now() - timedelta(days=90)
        docs = core.docs_for(ctx)
        logs = SearchLog.objects.filter(organization=org, created_at__gte=since)
        return Response({
            "mostViewed": [_row(d) | {"views": d.views, "downloads": d.downloads} for d in docs.order_by("-views").select_related("doc_type", "owner",
                                                                                                                                  "published_version")[:10]],
            "mostDownloaded": [_row(d) | {"downloads": d.downloads} for d in docs.filter(downloads__gt=0).order_by("-downloads").select_related(
                "doc_type", "owner", "published_version")[:10]],
            "topArticles": [{"id": str(a.pk), "number": a.number, "title": a.title, "views": a.views, "helpful": a.helpful, "notHelpful": a.not_helpful}
                            for a in core.articles_for(ctx).order_by("-views")[:10]],
            "searches": logs.count(), "unanswered": logs.filter(answered=False).count(),
            "topQueries": list(logs.values("query").annotate(n=Count("id")).order_by("-n")[:10]),
            "failedQueries": list(logs.filter(answered=False).values("query").annotate(n=Count("id")).order_by("-n")[:10]),
            "feedback": dict(KnowledgeFeedback.objects.filter(organization=org, created_at__gte=since).values_list("kind").annotate(n=Count("id"))),
        })


class PoliciesView(FinView):
    """Policies live in GRC (owner, versions, approval, acknowledgement). Here: what applies to me, my acknowledgement, and the SOPs
    and documents that implement each policy."""

    def get(self, request):
        ctx = self.authz
        ctx.require("documents.document.view")
        from apps.grc.models import Policy, PolicyAck

        qs = Policy.objects.filter(organization=ctx.organization, current_version__isnull=False).select_related("current_version", "owner")
        if not ctx.has("risk.policy.view"):
            unit = getattr(getattr(ctx, "employee", None), "org_unit_id", None)
            qs = qs.filter(current_version__status="approved").filter(Q(audience="all_employees") | (Q(audience_units=unit) if unit else Q(pk__in=[])))
        acks = {a.version_id: a for a in PolicyAck.objects.filter(user=ctx.user, version__policy__in=qs)}
        out = []
        for p in qs.distinct()[:200]:
            cv = p.current_version
            ack = acks.get(cv.pk)
            sops = core.articles_for(ctx, KnowledgeArticle.objects.filter(organization=ctx.organization, policy=p))
            out.append({"id": str(p.pk), "title": p.title, "kind": p.get_kind_display(), "version": cv.version, "effectiveOn": cv.effective_on,
                        "reviewOn": p.review_on, "owner": core._n(p.owner), "status": p.get_status_display(), "requiresAck": p.requires_ack,
                        "acknowledged": bool(ack and ack.acknowledged_at), "ackDue": bool(p.requires_ack and not (ack and ack.acknowledged_at)),
                        "summary": cv.summary, "sops": [{"id": str(a.pk), "number": a.number, "title": a.title} for a in sops[:10]]})
        return Response({"results": out, "manageLink": "/risk/policies" if ctx.has("risk.policy.view") else None, "ackLink": "/risk/my-policies"})


class GraphView(FinView):
    """Policy → SOP / knowledge → controls → risks / evidence → documents, for traceability."""

    def get(self, request):
        ctx = self.authz
        ctx.require("documents.document.view")
        from apps.grc.models import Policy

        pid = request.query_params.get("policy")
        pols = Policy.objects.filter(organization=ctx.organization, current_version__isnull=False)
        if not ctx.has("risk.policy.view"):
            pols = pols.filter(current_version__status="approved", audience="all_employees")
        if pid:
            pols = pols.filter(pk=pid)
        nodes, edges = [], []
        for p in pols[:30]:
            pn = f"policy:{p.pk}"
            nodes.append({"id": pn, "type": "policy", "label": p.title})
            for a in core.articles_for(ctx, KnowledgeArticle.objects.filter(organization=ctx.organization, policy=p)).prefetch_related("controls",
                                                                                                                                    "related_documents"):
                an = f"article:{a.pk}"
                nodes.append({"id": an, "type": a.kind, "label": f"{a.number} · {a.title}", "path": f"/documents/knowledge?open={a.pk}"})
                edges.append({"from": pn, "to": an})
                if ctx.has("risk.control.view"):
                    for c in a.controls.all()[:20]:
                        cn = f"control:{c.pk}"
                        nodes.append({"id": cn, "type": "control", "label": c.title})
                        edges.append({"from": an, "to": cn})
                for d in core.docs_for(ctx, a.related_documents.all())[:20]:
                    dn = f"document:{d.pk}"
                    nodes.append({"id": dn, "type": "document", "label": f"{d.number} · {d.title}", "path": f"/documents/library?open={d.pk}"})
                    edges.append({"from": an, "to": dn})
        seen, uniq = set(), []
        for n in nodes:
            if n["id"] not in seen:
                seen.add(n["id"])
                uniq.append(n)
        return Response({"nodes": uniq, "edges": edges})


class GenerateView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        t = REGISTRY.get(ctx, REGISTRY.kind("templates"), pk)
        d = core.generate(ctx, request, t, request.data)
        return Response(_row(d), status=201)


class RequestFulfilView(FinView):
    """The assignee uploads the requested document: a new controlled document (or a new version of the linked one)."""

    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        ctx = self.authz
        r = REGISTRY.get(ctx, REGISTRY.kind("requests"), pk)
        if not (r.owner_id == ctx.user.pk or ctx.has("documents.request.manage")):
            raise DomainError("Only the person the request is assigned to can upload for it.", code="permission_denied", status_code=403)
        if r.status not in ("open", "in_progress", "rejected"):
            raise DomainError("This request is closed.", code="invalid_transition", status_code=409)
        f = request.FILES.get("file")
        if f is None:
            raise DomainError("Choose a file.", code="validation_error", details={"file": ["Choose a file."]})
        if r.document_id and core.can_edit_doc(ctx, r.document):
            core.add_file(ctx, request, r.document, f, notes=f"For request {r.number}")
            d = r.document
        else:
            data = request.data.copy()
            data.setdefault("doc_type_id", str(r.doc_type_id or ""))
            data.setdefault("title", r.title)
            d, _ = core.create_with_file(ctx, request, data, f)
            if r.related and isinstance(r.related, dict) and r.related.get("type") in core.LINK_TYPES:
                d.links = core._links([r.related])
                d.save(update_fields=["links", "updated_at"])
        r.document, r.status = d, "submitted"
        r.response = str(request.data.get("response") or r.response)[:4000]
        r.save()
        core.ev(r, "status", "Document uploaded", request.user, "", "submitted")
        if r.requester_id:
            core.notify(r.requester, "business", f"Document request {r.number} submitted", body=r.title, link=f"/documents/requests?open={r.pk}",
                        module="documents")
        return Response({"request": r.number, "document": _row(d)}, status=201)


class HoldReleaseView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        h = REGISTRY.get(ctx, REGISTRY.kind("holds"), pk)
        core.release_hold(ctx, request, h, str(request.data.get("reason") or ""))
        return Response({"ok": True, "status": h.status})


class DispositionExecuteView(FinView):
    def post(self, request, pk):
        ctx = self.authz
        x = REGISTRY.get(ctx, REGISTRY.kind("dispositions"), pk)
        x = core.execute_disposition(ctx, request, x)
        return Response({"status": x.status, "certificate": x.certificate})


class FilesView(FinView):
    """Files attached to records across Business OS (HR, legal, assurance …). Each module's own rules decide what you see."""

    def get(self, request):
        ctx = self.authz
        ctx.require("documents.document.view")
        from apps.documents import access
        from apps.documents.models import Document

        q = request.query_params.get("q", "").strip()
        qs = Document.objects.filter(organization=ctx.organization, status="active").exclude(resource_type=core.STORE_TYPE).select_related("uploaded_by")
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(category__icontains=q))
        out = []
        for d in qs.order_by("-created_at")[:600]:
            if access.allowed(ctx, d.resource_type, d.resource_id, "view", d):
                out.append({"id": str(d.pk), "title": d.title, "module": d.module, "record": d.resource_type, "category": d.category,
                            "sensitivity": d.sensitivity, "expiresOn": d.expires_on, "verification": d.verification, "version": d.current_version,
                            "uploadedBy": core._n(d.uploaded_by), "createdAt": d.created_at, "download": f"/api/v1/os/documents/{d.pk}/download"})
            if len(out) >= 100:
                break
        return Response({"results": out, "note": "Attachments stay governed by the module that owns the record."})


class SettingsView(FinView):
    def get(self, request):
        ctx = self.authz
        ctx.require("documents.settings.view")
        s = core.settings_for(ctx.organization)
        return Response({f: getattr(s, f) for f in SETTINGS_FIELDS} | {"canConfigure": ctx.has("documents.settings.configure")})

    def patch(self, request):
        ctx = self.authz
        ctx.require("documents.settings.configure")
        s = core.settings_for(ctx.organization)
        before = {f: getattr(s, f) for f in SETTINGS_FIELDS}
        d = request.data
        if "expiry_thresholds" in d:
            try:
                th = sorted({int(x) for x in d["expiry_thresholds"]}, reverse=True)
            except (TypeError, ValueError):
                raise DomainError("Thresholds are whole numbers of days.", code="validation_error", details={"expiry_thresholds": ["Whole days."]})
            if not th or any(x < 1 or x > 730 for x in th):
                raise DomainError("Thresholds must be between 1 and 730 days.", code="validation_error", details={"expiry_thresholds": ["1–730 days."]})
            s.expiry_thresholds = th
        for f, (lo, hi) in {"max_upload_mb": (1, 50), "external_link_max_days": (1, 90), "default_review_months": (1, 60), "stale_after_days": (30, 3650)}.items():
            if f in d:
                try:
                    v = int(d[f])
                except (TypeError, ValueError):
                    raise DomainError("Use a whole number.", code="validation_error", details={f: ["Use a whole number."]})
                if not lo <= v <= hi:
                    raise DomainError(f"Between {lo} and {hi}.", code="validation_error", details={f: [f"Between {lo} and {hi}."]})
                setattr(s, f, v)
        for f in ("allow_external_sharing", "watermark_confidential"):
            if f in d:
                setattr(s, f, str(d[f]).lower() in ("true", "1", "yes"))
        s.save()
        after = {f: getattr(s, f) for f in SETTINGS_FIELDS}
        record(request, "documents.settings.changed", category="config", module="documents", old=before, new=after)
        return Response(after)


class JobsView(FinView):
    def post(self, request):
        ctx = self.authz
        ctx.require("documents.settings.configure")
        out = core.sweep(ctx.organization)
        record(request, "documents.jobs.run", category="config", module="documents", new=out)
        return Response(out)


_ = (JSONParser, DocTemplate)

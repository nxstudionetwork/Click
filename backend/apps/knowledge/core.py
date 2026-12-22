"""
Documents & Knowledge rules and services.

Access
* Classification decides who may see a controlled document, on top of `documents.document.view`:
    public / internal       anyone who can view documents
    confidential            the document's department, or `documents.confidential.view`
    restricted              the document's department *and* `documents.confidential.view`
    highly restricted       only the owner, the author and people it is explicitly shared with
  Owners, authors and active shares always see it. Readers see only documents with a published version, and they read
  that published version — a draft revision never leaks to them. Drafts are visible to the owner, author, open reviewers
  and approvers (still within classification). Search, Ask Knowledge, the Business AI tool, alerts and automation sources
  all go through the same rules, so nothing reaches anyone through a side door.
* Files are stored by `apps.documents` (resource type "knowledge.document"); its checker below applies these rules, and
  only people who may see drafts may fetch arbitrary file versions from the shared store.

Lifecycle
* Draft → In review (approval engine when the type requires it) → Approved → Published → Review due → Superseded / Retired
  → Archived → Disposed (only through an approved disposition, never while a legal hold applies). A new upload starts a
  new version; the published version stays authoritative until the new one is approved and published.
"""

from __future__ import annotations

import difflib
import hashlib
import re
import secrets
from collections import Counter
from datetime import date, timedelta

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone

from apps.audit.services import record
from apps.core.api.exceptions import DomainError
from apps.documents import access as store_access
from apps.documents.models import Document as StoreDoc
from apps.documents.models import DocumentVersion as StoreVersion
from apps.finance import ledger
from apps.workflows.hooks import on_decision
from apps.workspace.notify import notify

from .models import (CLASS_ORDER, CLASSIFICATION, ArticleVersion, Disposition, DocTemplate, DocumentRequest, DocumentReview, DocumentShare, DocumentType, GlossaryTerm,
                     KnowledgeArticle, KnowledgeEvent, KnowledgeSettings, LegalHold, LibraryDocument, LibraryVersion, SearchLog)

SERIES = {"kn_article": "KB-", "kn_review": "DRV-", "kn_request": "DRQ-", "kn_hold": "LH-", "kn_disp": "DSP-D-", "kn_term": "TERM-", "kn_tpl": "TPL-",
          "kn_feedback": "KFB-", "kn_retention": "RET-"}
STORE_TYPE = "knowledge.document"
RELEASED = ("published", "review_due", "superseded", "retired", "archived")
EDITABLE_STATES = ("draft", "changes_requested")
LINK_TYPES = {"crm.customer": "Customer", "partners.partner": "Partner", "procurement.supplier": "Supplier", "legal.contract": "Contract",
              "procurement.po": "Purchase order", "finance.invoice": "Invoice", "projects.project": "Project", "people.employee": "Employee",
              "assets.asset": "Asset", "grc.control": "Compliance control", "risk.risk": "Risk", "assurance.finding": "Audit finding",
              "support.case": "Support case", "risk.incident": "Security incident"}
TEXT_EXT = (".txt", ".md", ".csv")
MAX_TEXT_PREVIEW = 200_000


def num(org, key):
    return ledger.next_number(org, key)


def settings_for(org) -> KnowledgeSettings:
    s, created = KnowledgeSettings.objects.get_or_create(organization=org)
    if created or not s.expiry_thresholds:
        s.expiry_thresholds = s.expiry_thresholds or [90, 60, 30, 7]
        s.save(update_fields=["expiry_thresholds", "updated_at"])
    return s


def doc_number(org, doc_type: DocumentType) -> str:
    key = f"kn.{doc_type.prefix.lower()}"
    ledger.SERIES.setdefault(key, f"{doc_type.prefix.upper()}-")
    return ledger.next_number(org, key)


def ev(obj, kind, reason="", actor=None, from_="", to=""):
    KnowledgeEvent.objects.create(organization_id=obj.organization_id, record_type=type(obj).__name__.lower(), record_id=str(obj.pk), kind=kind[:20],
                                  from_status=from_ or "", to_status=to or "", reason=(reason or "")[:1000],
                                  actor=actor if getattr(actor, "pk", None) else None)


def _bad(msg, code="validation_error", field=None):
    raise DomainError(msg, code=code, details={field: [msg]} if field else None)


# ---------------------------------------------------------------------------------------------------------------------
# Access
def _dept(ctx):
    emp = getattr(ctx, "employee", None)
    return getattr(emp, "department_id", None)


def _role_keys(ctx):
    try:
        return {r.key for r in ctx.roles}
    except Exception:  # service contexts
        return set()


def share_doc_ids(ctx):
    now = timezone.now()
    q = Q(kind="user", user=ctx.user) | Q(kind="role", role_key__in=list(_role_keys(ctx)) or ["-"])
    if _dept(ctx):
        q |= Q(kind="department", department_id=_dept(ctx))
    if ctx.has("documents.document.view"):
        q |= Q(kind="organization")
    return DocumentShare.objects.filter(organization=ctx.organization, revoked_at__isnull=True).exclude(kind="external").filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)).filter(q).values("document_id")


def clearance_q(ctx, prefix=""):
    """Classification gate (without owner / share exceptions)."""
    p = prefix
    if not (ctx.has("documents.document.view") or ctx.has("documents.knowledge.view")):
        return Q(pk__in=[])
    conf = ctx.has("documents.confidential.view")
    dept = _dept(ctx)
    q = Q(**{f"{p}classification__in": ["public", "internal"]})
    if conf:
        q |= Q(**{f"{p}classification": "confidential"})
        if dept:
            q |= Q(**{f"{p}classification": "restricted", f"{p}department_id": dept})
    elif dept:
        q |= Q(**{f"{p}classification": "confidential", f"{p}department_id": dept})
    return q


def sees_drafts(ctx) -> bool:
    return ctx.has("documents.document.approve") or ctx.has("documents.document.publish")


def doc_q(ctx) -> Q:
    u = ctx.user
    own = Q(owner=u) | Q(author=u)
    shared = Q(pk__in=share_doc_ids(ctx))
    if sees_drafts(ctx):  # approvers and publishers see drafts within their clearance
        return own | shared | clearance_q(ctx)
    reach = Q(published_version__isnull=False) | Q(pk__in=DocumentReview.objects.filter(reviewer=u, status="open").values("document_id"))
    if ctx.has("documents.record.view"):  # records managers see official records whether or not they were published
        reach |= Q(is_record=True)
    return own | shared | (reach & clearance_q(ctx))


def docs_for(ctx, qs=None):
    qs = qs if qs is not None else LibraryDocument.objects.filter(organization=ctx.organization)
    qs = qs.filter(doc_q(ctx)).distinct()
    if not ctx.has("documents.record.view"):
        qs = qs.exclude(status="disposed")
    return qs


def can_see_doc(ctx, d: LibraryDocument) -> bool:
    return docs_for(ctx, LibraryDocument.objects.filter(pk=d.pk)).exists()


def can_see_working(ctx, d: LibraryDocument) -> bool:
    """The working (unpublished) version: owner, author, open reviewer, approvers — within classification."""
    if ctx.user.pk in (d.owner_id, d.author_id):
        return True
    if DocumentReview.objects.filter(document=d, reviewer=ctx.user, status="open").exists():
        return True
    return sees_drafts(ctx) and can_see_doc(ctx, d)


def can_edit_doc(ctx, d: LibraryDocument) -> bool:
    if d.status in ("disposed", "archived"):
        return False
    if not ctx.has("documents.document.edit") and not ctx.has("documents.document.create"):
        return False
    return ctx.user.pk in (d.owner_id, d.author_id) or (ctx.has("documents.document.edit") and can_see_doc(ctx, d))


@store_access.register(STORE_TYPE)
def _store_check(ctx, resource_id, action, document=None):
    d = LibraryDocument.objects.filter(pk=resource_id, organization=ctx.organization).first() if re.fullmatch(r"[0-9a-f-]{36}", str(resource_id)) else None
    if d is None:
        return False
    if action == "view":  # the shared store serves any version, so only people who may see drafts use it directly
        return can_see_working(ctx, d)
    if action in ("upload", "upload_restricted"):
        return can_edit_doc(ctx, d)
    return False


def article_q(ctx) -> Q:
    u = ctx.user
    own = Q(owner=u) | Q(author=u) | Q(reviewer=u)
    if ctx.has("documents.knowledge.approve"):
        return own | clearance_q(ctx)
    roles = list(_role_keys(ctx))
    audience = Q(audience_roles=[])
    for r in roles:
        audience |= Q(audience_roles__contains=[r])
    return own | (Q(published_version__isnull=False) & clearance_q(ctx) & audience)


def articles_for(ctx, qs=None):
    qs = qs if qs is not None else KnowledgeArticle.objects.filter(organization=ctx.organization)
    return qs.filter(article_q(ctx)).distinct()


def terms_for(ctx, qs=None):
    qs = qs if qs is not None else GlossaryTerm.objects.filter(organization=ctx.organization)
    if ctx.has("documents.knowledge.edit") or ctx.has("documents.knowledge.approve"):
        return qs
    if not (ctx.has("documents.document.view") or ctx.has("documents.knowledge.view")):
        return qs.none()
    return qs.filter(Q(approved_by__isnull=False) | Q(owner=ctx.user)).exclude(status="retired")


# ---------------------------------------------------------------------------------------------------------------------
# Files and versions
def sniff(upload) -> str:
    from apps.documents.views import sniff as store_sniff

    try:
        return store_sniff(upload)
    except DomainError:
        if upload.name.lower().endswith(TEXT_EXT):
            head = upload.read(4096)
            upload.seek(0)
            try:
                head.decode("utf-8")
                return "text/plain"
            except UnicodeDecodeError:
                pass
        raise DomainError("Upload a PDF, image, Word (.docx) or plain-text file.", code="file_type")


def digest(upload) -> str:
    h = hashlib.sha256()
    for chunk in upload.chunks():
        h.update(chunk)
    upload.seek(0)
    return h.hexdigest()


def check_size(org, upload):
    limit = settings_for(org).max_upload_mb * 1024 * 1024
    if upload.size > limit:
        raise DomainError(f"Files must be {settings_for(org).max_upload_mb} MB or smaller.", code="file_too_large")
    if upload.size == 0:
        raise DomainError("The file is empty.", code="validation_error")


def new_store(org, user, title, classification) -> StoreDoc:
    sens = "normal" if classification in ("public", "internal") else ("confidential" if classification == "confidential" else "restricted")
    return StoreDoc.objects.create(organization=org, module="documents", resource_type=STORE_TYPE, resource_id="pending", category="library",
                                   title=title[:160], sensitivity=sens, uploaded_by=user)


def sync_store(d: LibraryDocument):
    sens = "normal" if d.classification in ("public", "internal") else ("confidential" if d.classification == "confidential" else "restricted")
    StoreDoc.objects.filter(pk=d.store_id).update(title=d.title[:160], sensitivity=sens, expires_on=d.expires_on, resource_id=str(d.pk),
                                                  retain_until=d.retention_end, status="archived" if d.status in ("archived", "disposed") else "active")


def _store_put(d: LibraryDocument, upload, ctype, sha, user, note="") -> int:
    store = StoreDoc.objects.select_for_update().get(pk=d.store_id)
    n = (store.versions.order_by("-version").values_list("version", flat=True).first() or 0) + 1
    StoreVersion.objects.create(document=store, version=n, file=upload, file_name=upload.name[:200], content_type=ctype, size=upload.size, sha256=sha,
                                uploaded_by=user, note=note[:200])
    store.current_version = n
    store.save(update_fields=["current_version", "updated_at"])
    return n


def latest(d: LibraryDocument) -> LibraryVersion | None:
    return d.lversions.order_by("-major", "-minor").first()


def working(d: LibraryDocument) -> LibraryVersion | None:
    v = latest(d)
    return v if v and v.state in ("draft", "rejected", "in_review", "approved") else None


def _text_of(upload, ctype) -> str:
    if ctype != "text/plain":
        return ""
    data = upload.read(MAX_TEXT_PREVIEW)
    upload.seek(0)
    return data.decode("utf-8", errors="replace")


def duplicates(ctx, sha: str = "", title: str = "", exclude=None) -> list[dict]:
    """Possible duplicates among documents this person can see. Never reveals documents they can't."""
    out, seen = [], set()
    base = docs_for(ctx)
    if exclude is not None:
        base = base.exclude(pk=exclude)
    if sha:
        ids = LibraryVersion.objects.filter(sha256=sha, document__organization=ctx.organization).values("document_id")
        for d in base.filter(pk__in=ids)[:5]:
            seen.add(d.pk)
            out.append({"id": str(d.pk), "number": d.number, "title": d.title, "match": "identical file"})
    if title:
        t = title.lower().strip()
        for d in base.exclude(pk__in=seen).only("pk", "number", "title")[:2000]:
            r = difflib.SequenceMatcher(None, t, d.title.lower()).ratio()
            if r >= 0.88:
                out.append({"id": str(d.pk), "number": d.number, "title": d.title, "match": f"similar title ({int(r * 100)}%)"})
            if len(out) >= 8:
                break
    return out


def add_file(ctx, request, d: LibraryDocument, upload, *, major=False, notes="") -> LibraryVersion:
    """A new file never replaces the published version: it becomes (or refreshes) the working draft version."""
    if not can_edit_doc(ctx, d):
        raise DomainError("You can't add versions to this document.", code="permission_denied", status_code=403)
    if d.status in ("review", "approved"):
        raise DomainError("This version is in approval. Withdraw it to draft before uploading a new file.", code="locked", status_code=409)
    check_size(d.organization, upload)
    ctype = sniff(upload)
    sha = digest(upload)
    text = _text_of(upload, ctype)
    with transaction.atomic():
        d = LibraryDocument.objects.select_for_update().get(pk=d.pk)
        fv = _store_put(d, upload, ctype, sha, request.user, notes)
        w = working(d)
        if w is not None and w.state in ("draft", "rejected") and not major:
            w.file_version, w.sha256, w.text, w.state, w.notes = fv, sha, text or w.text, "draft", (notes or w.notes)[:300]
            w.author = request.user
            w.save()
            v = w
        else:
            top = latest(d)
            if top is None:
                mj, mn = 1, 0
            elif major:
                mj, mn = top.major + 1, 0
            else:
                mj, mn = top.major, top.minor + 1
            v = LibraryVersion.objects.create(document=d, major=mj, minor=mn, file_version=fv, sha256=sha, text=text, notes=notes[:300], author=request.user,
                                              metadata=snapshot_meta(d))
        if d.status in ("published", "review_due", "changes_requested"):
            prev = d.status
            d.status = "draft"
            ev(d, "status", f"New version {v.label} started", request.user, prev, "draft")
        d.save()
    record(request, "documents.library.version", category="data", module="documents", resource=d,
           new={"version": v.label, "sha256": sha[:16]}, sensitive=d.classification not in ("public", "internal"))
    ev(d, "version", f"Version {v.label} uploaded ({upload.name[:80]})", request.user)
    return v


def snapshot_meta(d: LibraryDocument) -> dict:
    return {"title": d.title, "classification": d.classification, "type": d.doc_type.name if d.doc_type_id else None, "owner": str(d.owner_id or ""),
            "department": str(d.department_id or ""), "effective_on": str(d.effective_on or ""), "review_on": str(d.review_on or ""),
            "expires_on": str(d.expires_on or ""), "tags": list(d.tags or []), "metadata": d.metadata or {}}


def create_with_file(ctx, request, data, upload) -> tuple[LibraryDocument, list]:
    if not ctx.has("documents.document.create"):
        raise DomainError("You can't add documents.", code="permission_denied", status_code=403)
    t = DocumentType.objects.filter(organization=ctx.organization, pk=data.get("doc_type_id") or data.get("doc_type"), status="active").first() \
        if data.get("doc_type_id") or data.get("doc_type") else None
    if t is None:
        _bad("Choose a document type.", field="doc_type_id")
    check_size(ctx.organization, upload)
    ctype = sniff(upload)
    sha = digest(upload)
    title = str(data.get("title") or upload.name).strip()[:200]
    cls = data.get("classification") if data.get("classification") in CLASS_ORDER else t.default_classification
    dups = duplicates(ctx, sha, title)
    text = _text_of(upload, ctype)  # before storing: saving the file consumes the upload
    with transaction.atomic():
        store = new_store(ctx.organization, request.user, title, cls)
        d = LibraryDocument.objects.create(organization=ctx.organization, number=doc_number(ctx.organization, t), store=store, doc_type=t, title=title,
                                           description=str(data.get("description") or "")[:5000], owner=request.user, author=request.user,
                                           department_id=_dept(ctx), classification=cls, is_record=t.is_record, retention=t.retention,
                                           folder_id=data.get("folder_id") or None, tags=_tags(data.get("tags")),
                                           duplicate_of_id=dups[0]["id"] if dups else None)
        fv = _store_put(d, upload, ctype, sha, request.user, "Original upload")
        LibraryVersion.objects.create(document=d, major=1, minor=0, file_version=fv, sha256=sha, text=text, author=request.user,
                                      notes="Original upload", metadata=snapshot_meta(d))
        apply_retention(d)
        d.save()
        sync_store(d)
    record(request, "documents.library.upload", category="data", module="documents", resource=d,
           new={"number": d.number, "title": d.title, "classification": cls, "sha256": sha[:16]}, sensitive=cls not in ("public", "internal"))
    ev(d, "created", f"Uploaded {upload.name[:80]}" + (f" — possible duplicate of {dups[0]['number']}" if dups else ""), request.user, "", "draft")
    return d, dups


def _tags(v):
    if isinstance(v, str):
        v = [x for x in re.split(r"[,;]", v)]
    return sorted({str(x).strip().lower()[:30] for x in (v or []) if str(x).strip()})[:20]


def apply_retention(d: LibraryDocument):
    p = d.retention
    if not (d.is_record and p and p.status == "active"):
        return
    if p.trigger == "creation" and not d.retention_start:
        d.retention_start = (d.created_at.date() if d.created_at else timezone.localdate())
    if d.retention_start:
        y, m = divmod(d.retention_start.month - 1 + p.period_months, 12)
        day = min(d.retention_start.day, 28)
        d.retention_end = date(d.retention_start.year + y, m + 1, day)


def on_hold(d: LibraryDocument) -> bool:
    return d.holds.filter(status="active").exists()


def version_file(d: LibraryDocument, v: LibraryVersion | None):
    if v is None or not v.file_version:
        return None
    return StoreVersion.objects.filter(document_id=d.store_id, version=v.file_version).first()


def readable_version(ctx, d: LibraryDocument, label: str | None = None) -> LibraryVersion | None:
    """Readers get the published version; people who may see the working copy may pick any version."""
    if label:
        if not can_see_working(ctx, d):
            if d.published_version and d.published_version.label == label:
                return d.published_version
            raise DomainError("Only the published version is available to you.", code="permission_denied", status_code=403)
        mj, _, mn = label.partition(".")
        return d.lversions.filter(major=int(mj or 0), minor=int(mn or 0)).first() if mj.isdigit() and (mn or "0").isdigit() else None
    if d.published_version_id:
        return d.published_version
    return latest(d) if can_see_working(ctx, d) else None


def watermark(ctx, d: LibraryDocument) -> str:
    label = dict(CLASSIFICATION)[d.classification]
    who = ctx.user.full_name or ctx.user.email
    return f"{label.upper()} · {ctx.organization.name} · {who} · {timezone.localtime().strftime('%d %b %Y %H:%M')}"


# ---------------------------------------------------------------------------------------------------------------------
# Lifecycle (document register hooks)
def doc_guard(ctx, request, d: LibraryDocument, to, data):
    if to == "review":
        w = working(d)
        if w is None:
            _bad("Upload a file or write the content before submitting.")
        if not d.owner_id:
            _bad("A document needs an owner before review.", field="owner_id")
    if to == "approved":
        if d.doc_type.requires_approval:
            raise DomainError("This document type is approved through the approval engine — it moves to Approved when approvers decide.",
                              code="invalid_transition", status_code=409)
        if ctx.user.pk in (d.owner_id, d.author_id) or (working(d) and working(d).author_id == ctx.user.pk):
            raise DomainError("Someone other than the author or owner must approve.", code="sod_conflict", status_code=409)
    if to == "published":
        w = working(d)
        if w is None or w.state != "approved":
            _bad("Only an approved version can be published.")
    if to == "superseded" and not d.superseded_by_id:
        _bad("Set the document that supersedes this one first.", field="superseded_by_id")
    if to == "published" and d.status == "archived" and not d.published_version_id:
        _bad("This document was never published — restore it to draft.")


def doc_after(ctx, request, d: LibraryDocument, from_, to, data):
    w = working(d)
    now = timezone.now()
    if to == "review" and w is not None:
        w.state = "in_review"
        if not w.text and d.body:
            w.text = d.body
        w.metadata = snapshot_meta(d)
        w.save()
        if d.doc_type.requires_approval:
            from apps.workflows import engine

            req = engine.submit(request, "documents.publish", title=f"{d.number} v{w.label}: {d.title}"[:160],
                                description=(d.change_summary or d.description or "")[:1000], resource_type="documents.library", resource_id=str(d.pk),
                                metadata={"version": w.label, "classification": d.classification, "sod_exclude": [str(request.user.pk)]})
            d.approval = req
            d.save(update_fields=["approval", "updated_at"])
    elif to == "draft" and from_ in ("review", "approved", "changes_requested") and w is not None:
        w.state = "draft"
        w.save(update_fields=["state", "updated_at"])
    elif to == "approved" and w is not None:
        w.state, w.approved_by, w.approved_at = "approved", request.user, now
        w.save()
    elif to == "published" and from_ in ("approved",) and w is not None:
        publish(d, w, request.user)
    elif to in ("archived", "retired"):
        sync_store(d)
    elif to == "published" and from_ in ("review_due", "archived"):
        if from_ == "review_due" and d.doc_type.review_months:
            d.review_on = timezone.localdate() + timedelta(days=30 * d.doc_type.review_months)
            d.save(update_fields=["review_on", "updated_at"])
        sync_store(d)


def publish(d: LibraryDocument, v: LibraryVersion, user):
    now = timezone.now()
    if d.published_version_id and d.published_version_id != v.pk:
        LibraryVersion.objects.filter(pk=d.published_version_id).update(state="superseded")
    v.state, v.published_at = "published", now
    if not v.text and d.body:
        v.text = d.body
    v.save()
    d.published_version = v
    d.status = "published"
    d.effective_on = d.effective_on if d.effective_on and d.effective_on >= timezone.localdate() else timezone.localdate()
    if d.doc_type.review_months:
        d.review_on = timezone.localdate() + timedelta(days=30 * d.doc_type.review_months)
    apply_retention(d)
    d.save()
    sync_store(d)
    if d.owner_id and d.owner_id != getattr(user, "pk", None):
        notify(d.owner, "business", f"Published: {d.number} v{v.label}", body=d.title, link=f"/documents/library?open={d.pk}", module="documents")
    ev(d, "published", f"Version {v.label} published", user)


@on_decision("documents.publish")
def _publish_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):
        if outcome == "changes_requested":
            d = LibraryDocument.objects.filter(pk=req.resource_id, approval_id=req.pk, status="review").first()
            if d:
                d.status = "changes_requested"
                d.save(update_fields=["status", "updated_at"])
                LibraryVersion.objects.filter(document=d, state="in_review").update(state="rejected")
        return
    d = LibraryDocument.objects.filter(pk=req.resource_id, approval_id=req.pk).first()
    if d is None or d.status != "review":
        return
    from apps.assurance.core import decider

    who = decider(req)
    w = working(d)
    if outcome == "approved":
        d.status = "approved"
        if w:
            w.state, w.approved_by, w.approved_at = "approved", who, timezone.now()
            w.save()
        if d.owner_id:
            notify(d.owner, "approval_result", f"Approved: {d.number} — ready to publish", link=f"/documents/library?open={d.pk}", module="documents")
    else:
        d.status = "changes_requested"
        if w:
            w.state = "rejected"
            w.save(update_fields=["state", "updated_at"])
    d.save(update_fields=["status", "updated_at"])
    ev(d, "status", f"Approval {outcome}", who, "review", d.status)


def doc_edited(ctx, request, d: LibraryDocument, data, changed):
    if "body" in changed and d.status not in EDITABLE_STATES:
        raise DomainError("Upload or start a new version to change published content.", code="locked", status_code=409)
    if "links" in changed:
        for x in d.links or []:
            if not isinstance(x, dict) or x.get("type") not in LINK_TYPES or not str(x.get("id") or "").strip():
                _bad("Each related record needs a known type and an id.", field="links")
    if "tags" in changed:
        d.tags = _tags(d.tags)
    if d.classification not in CLASS_ORDER:
        _bad("Unknown classification.", field="classification")
    if {"retention_id", "retention", "retention_start", "is_record"} & set(changed):
        apply_retention(d)
    d.save()
    sync_store(d)
    if "classification" in changed:
        record(request, "documents.library.classification", category="security", module="documents", resource=d, old={"classification": changed["classification"]["from"]},
               new={"classification": d.classification})


def doc_created(ctx, request, d: LibraryDocument, data):
    d.store.resource_id = str(d.pk)
    d.store.save(update_fields=["resource_id", "updated_at"])
    if d.body:
        LibraryVersion.objects.create(document=d, major=1, minor=0, text=d.body, author=request.user, notes="Created", metadata=snapshot_meta(d))
    d.tags = _tags(d.tags)
    apply_retention(d)
    d.save()
    sync_store(d)


def doc_defaults(ctx, request, data):
    t = DocumentType.objects.filter(organization=ctx.organization, pk=data.get("doc_type_id") or data.get("doc_type")).first() \
        if (data.get("doc_type_id") or data.get("doc_type")) else None
    if t is None:
        _bad("Choose a document type.", field="doc_type_id")
    title = str(data.get("title") or "Untitled")
    cls = data.get("classification") if data.get("classification") in CLASS_ORDER else t.default_classification
    store = new_store(ctx.organization, request.user, title, cls)
    out = {"store": store, "number": doc_number(ctx.organization, t), "author": request.user, "is_record": t.is_record or bool(data.get("is_record")),
           "classification": cls}
    if not data.get("owner_id"):
        out["owner"] = request.user
    if not data.get("department_id") and _dept(ctx):
        out["department_id"] = _dept(ctx)
    if not data.get("retention_id") and t.retention_id:
        out["retention_id"] = t.retention_id
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Sharing
def share(ctx, request, d: LibraryDocument, data) -> tuple[DocumentShare, str | None]:
    if not (ctx.user.pk == d.owner_id or ctx.has("documents.document.share")):
        raise DomainError("Only the owner or someone allowed to share documents can share this.", code="permission_denied", status_code=403)
    kind = data.get("kind")
    if kind not in dict(DocumentShare.KINDS):
        _bad("Choose who to share with.", field="kind")
    if kind in ("organization", "role", "department") and d.classification == "highly_restricted":
        _bad("Highly restricted documents can only be shared with named people.", field="kind")
    if kind == "organization" and d.classification in ("confidential", "restricted"):
        _bad("Confidential and restricted documents can't be shared with the whole organization.", field="kind")
    s = DocumentShare(organization=ctx.organization, document=d, kind=kind, shared_by=request.user, can_download=bool(data.get("can_download")))
    token = None
    exp = data.get("expires_at") or data.get("expires_on")
    if exp:
        from django.utils.dateparse import parse_date, parse_datetime

        from datetime import datetime, time

        day = parse_date(str(exp))
        dt = parse_datetime(str(exp)) or (timezone.make_aware(datetime.combine(day, time(23, 59))) if day else None)
        if not dt or dt <= timezone.now():
            _bad("The expiry must be in the future.", field="expires_at")
        s.expires_at = dt
    if kind == "user":
        from apps.access.models import OSAccount

        acct = OSAccount.objects.filter(organization=ctx.organization, user_id=data.get("user_id") or data.get("user")).select_related("user").first()
        if acct is None:
            _bad("Choose a person in your organization.", field="user_id")
        s.user = acct.user
    elif kind == "department":
        from apps.organization.models import Department

        dep = Department.objects.filter(organization=ctx.organization, pk=data.get("department_id")).first() if data.get("department_id") else None
        if dep is None:
            _bad("Choose a department.", field="department_id")
        s.department = dep
    elif kind == "role":
        from apps.access.models import Role

        if not Role.objects.filter(organization=ctx.organization, key=str(data.get("role_key") or "")).exists():
            _bad("Choose a role.", field="role_key")
        s.role_key = str(data["role_key"])
    elif kind == "external":
        st = settings_for(ctx.organization)
        if not st.allow_external_sharing:
            raise DomainError("External sharing is turned off for your organization.", code="external_sharing_off", status_code=409)
        if d.classification not in ("public", "internal"):
            _bad("Only public or internal documents can be shared externally.", field="kind")
        if not d.published_version_id:
            _bad("Only a published document can be shared externally.", field="kind")
        if not ctx.has("documents.document.share"):
            raise DomainError("External links need the document sharing permission.", code="permission_denied", status_code=403)
        max_exp = timezone.now() + timedelta(days=st.external_link_max_days)
        s.expires_at = min(s.expires_at or max_exp, max_exp)
        s.recipient_label = str(data.get("recipient_label") or "")[:120]
        if not s.recipient_label:
            _bad("Say who the link is for.", field="recipient_label")
        token = secrets.token_urlsafe(24)
        s.token_hash = hashlib.sha256(token.encode()).hexdigest()
    s.save()
    record(request, "documents.library.shared", category="access", module="documents", resource=d,
           new={"kind": kind, "to": s.recipient_label or (s.user.email if s.user_id else s.role_key or str(s.department_id or "organization")),
                "expires": str(s.expires_at or ""), "download": s.can_download})
    ev(d, "shared", f"Shared with {s.get_kind_display().lower()}" + (f" ({s.recipient_label})" if s.recipient_label else ""), request.user)
    return s, token


def external_share(token: str) -> DocumentShare | None:
    h = hashlib.sha256(token.encode()).hexdigest()
    s = DocumentShare.objects.filter(token_hash=h, kind="external", revoked_at__isnull=True).select_related("document", "document__published_version",
                                                                                                          "organization").first()
    if s is None or (s.expires_at and s.expires_at <= timezone.now()):
        return None
    d = s.document
    if d.classification not in ("public", "internal") or not d.published_version_id or d.status in ("archived", "disposed", "retired"):
        return None
    if not settings_for(s.organization).allow_external_sharing:
        return None
    DocumentShare.objects.filter(pk=s.pk).update(access_count=F("access_count") + 1, last_access_at=timezone.now())
    ev(d, "external", f"External link opened ({s.recipient_label})")
    return s


# ---------------------------------------------------------------------------------------------------------------------
# Records: legal holds and disposition
def hold_created(ctx, request, h: LegalHold, data):
    for d in h.documents.all().select_related("owner"):
        ev(d, "legal_hold", f"Legal hold {h.number} placed: {h.name}", request.user)
        if d.owner_id:
            notify(d.owner, "business", f"Legal hold placed on {d.number}", body=f"{h.name}. Do not dispose of or alter this record.",
                   link=f"/documents/library?open={d.pk}", module="documents", priority="important")
    Disposition.objects.filter(document__in=h.documents.all(), status__in=["proposed", "in_approval", "approved"]).update(status="blocked")
    record(request, "documents.hold.placed", category="data", module="documents", resource=h, new={"documents": h.documents.count(), "matter": h.matter})


def release_hold(ctx, request, h: LegalHold, reason: str):
    ctx.require("documents.record.manage")
    if h.status != "active":
        raise DomainError("This hold is already released.", code="invalid_transition", status_code=409)
    if not reason.strip():
        _bad("Give a reason for releasing the hold.", field="reason")
    h.status, h.released_by, h.released_at, h.release_reason = "released", request.user, timezone.now(), reason[:2000]
    h.save()
    for d in h.documents.all():
        ev(d, "hold_released", f"Legal hold {h.number} released: {reason[:200]}", request.user)
    record(request, "documents.hold.released", category="data", module="documents", resource=h, new={"reason": reason[:200]})
    ev(h, "status", reason, request.user, "active", "released")


def disp_guard(ctx, request, x: Disposition, to, data):
    if to in ("in_approval", "approved", "completed") and on_hold(x.document):
        raise DomainError("A legal hold applies to this record — it can't be disposed of.", code="legal_hold", status_code=409)
    if to == "approved":
        raise DomainError("Dispositions are approved through the approval engine.", code="invalid_transition", status_code=409)


def disp_after(ctx, request, x: Disposition, from_, to, data):
    if to == "in_approval":
        from apps.workflows import engine

        req = engine.submit(request, "documents.disposition", title=f"Disposition {x.number}: {x.document.number} ({x.get_action_display()})"[:160],
                            description=x.reason[:1000], resource_type="documents.disposition", resource_id=str(x.pk),
                            metadata={"document": x.document.number, "action": x.action, "sod_exclude": [str(request.user.pk)]})
        x.approval = req
        x.save(update_fields=["approval", "updated_at"])


@on_decision("documents.disposition")
def _disp_decided(req, outcome):
    if outcome in ("changes_requested", "resubmitted"):
        return
    x = Disposition.objects.filter(pk=req.resource_id, approval_id=req.pk, status="in_approval").first()
    if x is None:
        return
    from apps.assurance.core import decider

    x.decided_by = decider(req)
    x.status = "approved" if outcome == "approved" else "rejected"
    x.save(update_fields=["status", "decided_by", "updated_at"])
    ev(x, "status", f"Approval {outcome}", x.decided_by, "in_approval", x.status)


def execute_disposition(ctx, request, x: Disposition) -> Disposition:
    ctx.require("documents.record.dispose")
    if x.status != "approved":
        raise DomainError("Only an approved disposition can be carried out.", code="invalid_transition", status_code=409)
    d = x.document
    if on_hold(d):
        x.status = "blocked"
        x.save(update_fields=["status", "updated_at"])
        raise DomainError("A legal hold now applies to this record — disposal stopped.", code="legal_hold", status_code=409)
    with transaction.atomic():
        files = []
        for v in StoreVersion.objects.filter(document_id=d.store_id):
            files.append({"version": v.version, "file": v.file_name, "sha256": v.sha256, "size": v.size})
        cert = {"document": d.number, "title": d.title, "type": d.doc_type.name, "classification": d.classification, "action": x.action,
                "reason": x.reason, "retention": d.retention.name if d.retention_id else None, "retention_end": str(d.retention_end or ""),
                "approved_by": (x.decided_by.full_name or x.decided_by.email) if x.decided_by_id else None, "approval": str(x.approval_id or ""),
                "carried_out_by": request.user.full_name or request.user.email, "at": timezone.now().isoformat(), "files": files}
        cert["sha256"] = hashlib.sha256(repr(sorted(cert.items())).encode()).hexdigest()
        prev = d.status
        if x.action == "dispose":
            for v in StoreVersion.objects.filter(document_id=d.store_id):
                if v.file:
                    v.file.delete(save=False)
                    StoreVersion.objects.filter(pk=v.pk).update(file="")  # the record keeps no pointer to a deleted file
            LibraryVersion.objects.filter(document=d).update(text="")
            d.body, d.status = "", "disposed"
        else:
            d.status = "archived"
        d.save()
        sync_store(d)
        x.status, x.completed_at, x.certificate = "completed", timezone.now(), cert
        x.save()
    record(request, f"documents.disposition.{x.action}", category="data", module="documents", resource=d, old={"status": prev},
           new={"status": d.status, "certificate": cert["sha256"][:16]}, sensitive=True)
    ev(d, "disposition", f"{x.get_action_display()} under {x.number}", request.user, prev, d.status)
    return x


# ---------------------------------------------------------------------------------------------------------------------
# Knowledge articles
def art_guard(ctx, request, a: KnowledgeArticle, to, data):
    if to == "review":
        if not (a.body.strip() or (a.sop or {}).get("steps")):
            _bad("Write the content before submitting.", field="body")
        if not a.owner_id:
            _bad("Knowledge needs an owner.", field="owner_id")
        if a.kind in ("sop", "procedure", "playbook") and not a.reviewer_id:
            _bad("SOPs, procedures and playbooks need a reviewer.", field="reviewer_id")
        if a.translation_of_id and a.language == a.translation_of.language:
            _bad("A translation needs a different language from its source.", field="language")
    if to == "published":
        v = a.versions.filter(state="approved").first()
        if v is None:
            _bad("Only an approved version can be published.")
    if to == "approved":
        raise DomainError("Articles are approved through the approval engine.", code="invalid_transition", status_code=409)


def _art_snapshot(a: KnowledgeArticle, user, major=False) -> ArticleVersion:
    top = a.versions.first()
    v = a.versions.filter(state__in=["draft", "rejected"]).first()
    if v is None:
        if top is None:
            mj, mn = 1, 0
        elif major:
            mj, mn = top.major + 1, 0
        else:
            mj, mn = top.major, top.minor + 1
        v = ArticleVersion(article=a, major=mj, minor=mn)
    v.title, v.summary, v.body, v.sop, v.author, v.state, v.notes = a.title, a.summary, a.body, a.sop or {}, user, "in_review", a.change_summary[:300]
    v.save()
    return v


def art_after(ctx, request, a: KnowledgeArticle, from_, to, data):
    if to == "review":
        v = _art_snapshot(a, request.user, major=bool(data.get("major")))
        from apps.workflows import engine

        req = engine.submit(request, "documents.article", title=f"{a.number} v{v.label}: {a.title}"[:160], description=(a.change_summary or a.summary)[:1000],
                            resource_type="documents.article", resource_id=str(a.pk),
                            metadata={"kind": a.kind, "version": v.label, "sod_exclude": [str(request.user.pk)]})
        a.approval = req
        a.save(update_fields=["approval", "updated_at"])
    elif to == "published":
        v = a.versions.filter(state="approved").first()
        if a.published_version_id and a.published_version_id != v.pk:
            ArticleVersion.objects.filter(pk=a.published_version_id).update(state="superseded")
        v.state, v.published_at = "published", timezone.now()
        v.save()
        a.published_version = v
        a.effective_on = timezone.localdate() if not a.effective_on or a.effective_on < timezone.localdate() else a.effective_on
        a.review_on = timezone.localdate() + timedelta(days=30 * (a.review_months or 12))
        a.save()
        if a.translation_of_id:
            ev(a.translation_of, "translation", f"Approved translation ({a.language}) published: {a.number}", request.user)
    elif to == "draft":
        a.versions.filter(state="in_review").update(state="draft")


@on_decision("documents.article")
def _article_decided(req, outcome):
    if outcome == "resubmitted":
        return
    a = KnowledgeArticle.objects.filter(pk=req.resource_id, approval_id=req.pk, status="review").first()
    if a is None:
        return
    from apps.assurance.core import decider

    who = decider(req)
    v = a.versions.filter(state="in_review").first()
    if outcome == "approved":
        a.status = "approved"
        if v:
            v.state, v.approved_by, v.approved_at = "approved", who, timezone.now()
            v.save()
    else:
        a.status = "changes_requested"
        if v:
            v.state = "rejected"
            v.save(update_fields=["state", "updated_at"])
    a.save(update_fields=["status", "updated_at"])
    ev(a, "status", f"Approval {outcome}", who, "review", a.status)
    if a.owner_id:
        notify(a.owner, "approval_result", f"{a.number}: {a.get_status_display()}", link=f"/documents/knowledge?open={a.pk}", module="documents")


def art_edited(ctx, request, a: KnowledgeArticle, data, changed):
    content = {"title", "summary", "body", "sop"} & set(changed)
    if content and a.status in ("published", "review_due", "approved"):
        prev = a.status
        a.status = "draft"  # the published version stays live until the revision is approved and published
        a.versions.filter(state="approved").update(state="draft")
        ev(a, "status", "Revision started — the published version stays live", request.user, prev, "draft")
    if a.status == "review" and content:
        raise DomainError("This article is in approval — withdraw it to draft first.", code="locked", status_code=409)
    a.tags = _tags(a.tags)
    a.save()


def art_created(ctx, request, a: KnowledgeArticle, data):
    a.tags = _tags(a.tags)
    a.save()


def art_payload(ctx, a: KnowledgeArticle, *, working_copy=False) -> dict:
    v = a.published_version
    use_working = working_copy and (ctx.user.pk in (a.owner_id, a.author_id, a.reviewer_id) or ctx.has("documents.knowledge.approve"))
    src = a if use_working or v is None else v
    return {"id": str(a.pk), "number": a.number, "kind": a.kind, "kindLabel": a.get_kind_display(), "title": src.title, "summary": src.summary,
            "body": src.body, "sop": src.sop, "version": v.label if v and not use_working else ("working copy" if use_working else None),
            "effectiveOn": a.effective_on, "reviewOn": a.review_on, "owner": _n(a.owner), "reviewer": _n(a.reviewer),
            "category": str(a.category) if a.category_id else None, "status": a.status, "statusLabel": a.get_status_display(),
            "authoritative": bool(v) and not use_working, "classification": a.classification, "language": a.language, "tags": a.tags,
            "translations": [{"id": str(t.pk), "language": t.language, "number": t.number} for t in articles_for(ctx, a.translations.all())],
            "documents": [{"id": str(d.pk), "number": d.number, "title": d.title} for d in docs_for(ctx, a.related_documents.all())],
            "policy": {"id": str(a.policy_id), "title": a.policy.title} if a.policy_id else None,
            "controls": [{"id": str(c.pk), "title": c.title} for c in a.controls.all()[:20]], "references": a.references,
            "helpful": a.helpful, "notHelpful": a.not_helpful}


def _n(u):
    return (u.full_name or u.email) if u else None


# ---------------------------------------------------------------------------------------------------------------------
# Glossary and templates
def term_edited(ctx, request, t: GlossaryTerm, data, changed):
    if "definition" in changed and t.approved_by_id and t.status in ("approved", "review"):
        old = changed["definition"]["from"]
        t.history = [*(t.history or []), {"version": t.version, "definition": old, "at": timezone.now().isoformat(),
                                          "approved_by": _n(t.approved_by)}][-20:]
        t.version += 1
        t.status = "draft"
    t.synonyms = _tags(t.synonyms)
    t.save()


def term_after(ctx, request, t: GlossaryTerm, from_, to, data):
    if to == "review":
        from apps.workflows import engine

        req = engine.submit(request, "documents.glossary", title=f"Glossary: {t.term} v{t.version}"[:160], description=t.definition[:1000],
                            resource_type="documents.glossary", resource_id=str(t.pk), metadata={"sod_exclude": [str(request.user.pk)]})
        t.approval = req
        t.save(update_fields=["approval", "updated_at"])


def term_guard(ctx, request, t, to, data):
    if to == "approved":
        raise DomainError("Glossary terms are approved through the approval engine.", code="invalid_transition", status_code=409)
    if to == "review" and not t.owner_id:
        _bad("A glossary term needs an owner.", field="owner_id")


@on_decision("documents.glossary")
def _term_decided(req, outcome):
    if outcome == "resubmitted":
        return
    t = GlossaryTerm.objects.filter(pk=req.resource_id, approval_id=req.pk, status="review").first()
    if t is None:
        return
    from apps.assurance.core import decider

    who = decider(req)
    t.status = "approved" if outcome == "approved" else "draft"
    if outcome == "approved":
        t.approved_by = who
    t.save(update_fields=["status", "approved_by", "updated_at"])
    ev(t, "status", f"Approval {outcome}", who, "review", t.status)


PLACEHOLDER = re.compile(r"\{\{\s*([a-z][a-z0-9_]{0,40})\s*\}\}")


def tpl_validate(t: DocTemplate):
    declared = {str(f.get("key")) for f in (t.fields or []) if isinstance(f, dict)}
    bad = [k for k in declared if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", k)]
    if bad:
        _bad(f"Field keys must be lower_case: {', '.join(bad)}.", field="fields")
    used = set(PLACEHOLDER.findall(t.body))
    undeclared = used - declared
    if undeclared:
        _bad(f"Declare every placeholder in fields: {', '.join(sorted(undeclared))}.", field="fields")


def tpl_created(ctx, request, t, data):
    tpl_validate(t)


def tpl_edited(ctx, request, t: DocTemplate, data, changed):
    tpl_validate(t)
    if {"body", "fields"} & set(changed) and t.status == "approved":
        t.version += 1
        t.status = "draft"
        t.save(update_fields=["version", "status", "updated_at"])


def tpl_guard(ctx, request, t, to, data):
    if to == "approved":
        raise DomainError("Templates are approved through the approval engine.", code="invalid_transition", status_code=409)


def tpl_after(ctx, request, t: DocTemplate, from_, to, data):
    if to == "review":
        from apps.workflows import engine

        req = engine.submit(request, "documents.template", title=f"Template {t.number} v{t.version}: {t.name}"[:160], description=t.body[:1000],
                            resource_type="documents.template", resource_id=str(t.pk), metadata={"sod_exclude": [str(request.user.pk)]})
        t.approval = req
        t.save(update_fields=["approval", "updated_at"])


@on_decision("documents.template")
def _tpl_decided(req, outcome):
    if outcome == "resubmitted":
        return
    t = DocTemplate.objects.filter(pk=req.resource_id, approval_id=req.pk, status="review").first()
    if t is None:
        return
    t.status = "approved" if outcome == "approved" else "draft"
    t.save(update_fields=["status", "updated_at"])
    from apps.assurance.core import decider

    ev(t, "status", f"Approval {outcome}", decider(req), "review", t.status)


def generate(ctx, request, t: DocTemplate, data) -> LibraryDocument:
    ctx.require("documents.template.use")
    ctx.require("documents.document.create")
    if t.status != "approved":
        raise DomainError("Only approved templates can be used.", code="invalid_transition", status_code=409)
    values = data.get("values") or {}
    if not isinstance(values, dict):
        _bad("Values must be a set of field: value pairs.", field="values")
    out = {}
    for f in t.fields or []:
        k = str(f.get("key"))
        v = str(values.get(k, "")).strip()[:2000]
        if f.get("required") and not v:
            _bad(f"Fill in {f.get('label') or k}.", field=k)
        out[k] = v
    extra = set(values) - set(out)
    if extra:
        _bad(f"Unknown fields: {', '.join(sorted(extra))}.", field="values")
    body = PLACEHOLDER.sub(lambda m: out.get(m.group(1), ""), t.body)
    dtype = t.doc_type or DocumentType.objects.filter(organization=ctx.organization, status="active").order_by("name").first()
    if dtype is None:
        _bad("Set up a document type first.")
    title = str(data.get("title") or f"{t.name} — {timezone.localdate():%d %b %Y}")[:200]
    with transaction.atomic():
        store = new_store(ctx.organization, request.user, title, dtype.default_classification)
        d = LibraryDocument.objects.create(organization=ctx.organization, number=doc_number(ctx.organization, dtype), store=store, doc_type=dtype, title=title,
                                           body=body, owner=request.user, author=request.user, department_id=_dept(ctx),
                                           classification=dtype.default_classification, is_record=dtype.is_record, retention=dtype.retention,
                                           metadata={"template": t.number, "template_version": t.version}, links=_links(data.get("links")))
        f = ContentFile(body.encode("utf-8"), name=f"{d.number}.txt")
        sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
        fv = _store_put(d, f, "text/plain", sha, request.user, f"Generated from {t.number} v{t.version}")
        LibraryVersion.objects.create(document=d, major=1, minor=0, file_version=fv, sha256=sha, text=body, author=request.user,
                                      notes=f"Generated from {t.number} v{t.version}", metadata=snapshot_meta(d))
        apply_retention(d)
        d.save()
        sync_store(d)
        DocTemplate.objects.filter(pk=t.pk).update(usage_count=F("usage_count") + 1)
    record(request, "documents.library.generated", category="data", module="documents", resource=d, new={"template": t.number, "number": d.number})
    ev(d, "created", f"Generated from template {t.number} v{t.version} — a draft that still follows the approval rules", request.user, "", "draft")
    return d


def _links(v):
    out = []
    for x in v or []:
        if isinstance(x, dict) and x.get("type") in LINK_TYPES and str(x.get("id") or "").strip():
            out.append({"type": x["type"], "id": str(x["id"])[:64], "label": str(x.get("label") or "")[:120]})
    return out[:30]


# ---------------------------------------------------------------------------------------------------------------------
# Search and Ask Knowledge
STOP = set("a an the of to in on for and or is are was be by with how do does what when where who which i we my our can should please about "
           "from this that it at as me you your".split())


def _tokens(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w not in STOP and len(w) > 1]


def _snippet(text: str, terms: list[str], width=180) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    low = t.lower()
    pos = min([p for p in (low.find(x) for x in terms) if p >= 0] or [0])
    start = max(0, pos - 60)
    return ("…" if start else "") + t[start:start + width] + ("…" if start + width < len(t) else "")


def search(ctx, q: str, *, scope="all", filters=None, limit=30, log=True) -> dict:
    q = (q or "").strip()[:200]
    filters = filters or {}
    terms = _tokens(q)
    out = {"documents": [], "articles": [], "terms": []}
    if not q:
        return out
    exact = q.upper()
    if scope in ("all", "documents"):
        qs = docs_for(ctx).select_related("doc_type", "owner", "published_version")
        for k in ("classification", "status", "doc_type_id", "department_id", "folder_id"):
            if filters.get(k):
                qs = qs.filter(**{k: filters[k]})
        if filters.get("tag"):
            qs = qs.filter(tags__contains=[str(filters["tag"]).lower()])
        cond = Q(number__iexact=q) | Q(title__icontains=q) | Q(description__icontains=q)
        for t in terms[:6]:
            cond |= Q(title__icontains=t) | Q(tags__contains=[t]) | Q(published_version__text__icontains=t)
        hits = []
        for d in qs.filter(cond)[:200]:
            text = d.published_version.text if d.published_version_id else (d.body if can_see_working(ctx, d) else "")
            score = (100 if d.number.upper() == exact else 0) + sum(3 * (t in d.title.lower()) + (t in (text or "").lower()) + 2 * (t in d.tags)
                                                                    for t in terms)
            hits.append((score, d, text))
        hits.sort(key=lambda x: -x[0])
        out["documents"] = [{"id": str(d.pk), "number": d.number, "title": d.title, "type": d.doc_type.name, "status": d.status,
                             "statusLabel": d.get_status_display(), "classification": d.classification, "owner": _n(d.owner),
                             "version": d.published_version.label if d.published_version_id else None,
                             "snippet": _snippet(text or d.description, terms)} for _, d, text in hits[:limit]]
    if scope in ("all", "knowledge"):
        qs = articles_for(ctx).select_related("published_version", "owner", "category")
        if filters.get("kind"):
            qs = qs.filter(kind=filters["kind"])
        cond = Q(number__iexact=q) | Q(title__icontains=q)
        for t in terms[:6]:
            cond |= Q(title__icontains=t) | Q(summary__icontains=t) | Q(tags__contains=[t]) | Q(published_version__body__icontains=t) | \
                Q(published_version__title__icontains=t)
        hits = []
        for a in qs.filter(cond)[:200]:
            v = a.published_version
            title, body = (v.title, v.body) if v else (a.title, a.body)
            score = sum(3 * (t in title.lower()) + (t in (body or "").lower()) + 2 * (t in a.tags) for t in terms) + (2 if v else 0)
            hits.append((score, a, title, body))
        hits.sort(key=lambda x: -x[0])
        out["articles"] = [{"id": str(a.pk), "number": a.number, "title": title, "kind": a.get_kind_display(), "status": a.status,
                            "version": a.published_version.label if a.published_version_id else None, "authoritative": bool(a.published_version_id),
                            "snippet": _snippet(body or a.summary, terms)} for _, a, title, body in hits[:limit]]
        tq = Q(term__icontains=q)
        for t in terms[:6]:
            tq |= Q(term__icontains=t) | Q(synonyms__contains=[t])
        out["terms"] = [{"id": str(t.pk), "term": t.term, "definition": t.definition[:300], "version": t.version, "status": t.status}
                        for t in terms_for(ctx).filter(tq)[:10]]
    if log:
        n = len(out["documents"]) + len(out["articles"]) + len(out["terms"])
        SearchLog.objects.create(organization=ctx.organization, user=ctx.user, query=q, scope=scope, results=n, answered=n > 0)
    return out


def _grc_policies(ctx, terms):
    from apps.grc.models import Policy

    qs = Policy.objects.filter(organization=ctx.organization, current_version__isnull=False, current_version__status="approved").select_related(
        "current_version")
    if not ctx.has("risk.policy.view"):
        emp = getattr(ctx, "employee", None)
        unit = getattr(emp, "org_unit_id", None)
        qs = qs.filter(Q(audience="all_employees") | Q(audience_units=unit) if unit else Q(audience="all_employees"))
    out = []
    for p in qs.distinct()[:200]:
        text = f"{p.title} {p.current_version.summary} {p.current_version.body}".lower()
        score = sum(3 * (t in p.title.lower()) + (t in text) for t in terms)
        if score:
            out.append((score, p))
    return sorted(out, key=lambda x: -x[0])


def ask(ctx, question: str, *, log=True) -> dict:
    """Answer only from approved, published knowledge the asker may read. No authoritative source → say so."""
    q = (question or "").strip()[:300]
    terms = _tokens(q)
    if not terms:
        return {"answered": False, "answer": "Ask a question, for example “How do I onboard a new supplier?”", "sources": []}
    want_policy = bool({"policy", "limit", "allowed", "rule", "rules", "must"} & set(terms))
    want_sop = bool({"how", "steps", "process", "onboard", "procedure"} & set(_tokens(q.replace("How", "how"))) or q.lower().startswith("how"))
    cands = []
    for a in articles_for(ctx).filter(published_version__isnull=False).select_related("published_version", "owner")[:2000]:
        v = a.published_version
        hay_t, hay_b = v.title.lower(), f"{v.summary} {v.body} {' '.join(a.tags)} {_sop_text(v.sop)}".lower()
        score = sum(3 * (t in hay_t) + (t in hay_b) for t in terms)
        if a.kind in ("sop", "procedure", "howto") and want_sop:
            score += 2
        if score:
            cands.append((score, "article", a))
    for score, p in _grc_policies(ctx, terms):
        cands.append((score + (2 if want_policy else 0), "policy", p))
    for t in terms_for(ctx).filter(approved_by__isnull=False)[:1000]:
        if t.term.lower() in q.lower() or any(s in terms for s in t.synonyms):
            cands.append((6, "term", t))
    for d in docs_for(ctx).filter(published_version__isnull=False, doc_type__group__in=["corporate", "compliance", "operations", "security"]).select_related(
            "published_version", "doc_type")[:1000]:
        txt = d.published_version.text.lower()
        score = sum(3 * (t in d.title.lower()) + (t in txt) for t in terms)
        if score >= 3:
            cands.append((score - 1, "document", d))
    cands.sort(key=lambda x: -x[0])
    threshold = max(3, len(terms))
    good = [c for c in cands if c[0] >= threshold][:5]
    sources = [_source(kind, x) for _, kind, x in good]
    if log:
        SearchLog.objects.create(organization=ctx.organization, user=ctx.user, query=q, scope="ask", results=len(sources), answered=bool(good))
    if not good:
        return {"answered": False, "answer": "There is no approved knowledge that answers this yet. Nothing has been guessed — ask the knowledge owner, "
                                             "or request an article.", "sources": [], "suggest": "request_article"}
    top_kind, top = good[0][1], good[0][2]
    lead = sources[0]
    if top_kind == "article":
        v = top.published_version
        body = _sop_text(v.sop) if top.kind == "sop" and (v.sop or {}).get("steps") else (v.summary or _snippet(v.body, terms, 400))
        answer = f"According to {top.get_kind_display()} {top.number} “{v.title}” v{v.label} (effective {_d(top.effective_on)}): {body}"
    elif top_kind == "policy":
        cv = top.current_version
        answer = f"According to the policy “{top.title}” v{cv.version} (effective {_d(cv.effective_on)}): {cv.summary or _snippet(cv.body, terms, 400)}"
    elif top_kind == "term":
        answer = f"Business glossary — {top.term} (v{top.version}): {top.definition}"
    else:
        answer = f"According to {top.number} “{top.title}” v{top.published_version.label}: {_snippet(top.published_version.text, terms, 400)}"
    policies = [s for s in sources if s["type"] == "policy"]
    if len(policies) > 1:
        answer += " Several policies may apply — check each source's version, effective date and audience below."
    return {"answered": True, "answer": answer, "sources": sources, "lead": lead}


def _sop_text(sop) -> str:
    steps = (sop or {}).get("steps") or []
    return " → ".join(str(s.get("title") or s) if isinstance(s, dict) else str(s) for s in steps[:12])


def _d(x):
    return x.strftime("%d %b %Y") if x else "—"


def _source(kind, x) -> dict:
    if kind == "article":
        return {"type": "article", "id": str(x.pk), "number": x.number, "title": x.published_version.title, "version": x.published_version.label,
                "effectiveOn": x.effective_on, "kind": x.get_kind_display(), "path": f"/documents/knowledge?open={x.pk}"}
    if kind == "policy":
        return {"type": "policy", "id": str(x.pk), "title": x.title, "version": str(x.current_version.version), "effectiveOn": x.current_version.effective_on,
                "audience": x.get_audience_display(), "path": "/risk/my-policies"}
    if kind == "term":
        return {"type": "term", "id": str(x.pk), "title": x.term, "version": str(x.version), "path": f"/documents/glossary?open={x.pk}"}
    return {"type": "document", "id": str(x.pk), "number": x.number, "title": x.title, "version": x.published_version.label,
            "effectiveOn": x.effective_on, "path": f"/documents/library?open={x.pk}"}


# ---------------------------------------------------------------------------------------------------------------------
# Document intelligence (assistance, never authoritative)
CLASS_HINTS = [("highly_restricted", ("salary", "compensation", "payroll", "bank account", "ifsc", "aadhaar", "passport", "investigation", "privileged")),
               ("restricted", ("security incident", "vulnerability", "password", "medical", "disciplinary", "pan ")),
               ("confidential", ("contract", "pricing", "strategy", "board", "confidential", "customer list", "margin"))]
DATE_RX = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[ /-](?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[ /-]\d{4})\b", re.I)


def assist(ctx, d: LibraryDocument) -> dict:
    v = readable_version(ctx, d)
    text = (v.text if v else "") or (d.body if can_see_working(ctx, d) else "") or ""
    low = text.lower()
    suggested_cls = next((c for c, words in CLASS_HINTS if any(w in low for w in words)), None)
    words = [w for w in _tokens(text) if len(w) > 3 and not w.isdigit()]
    tags = [w for w, _ in Counter(words).most_common(6)]
    types = []
    for t in DocumentType.objects.filter(organization=ctx.organization, status="active"):
        if t.name.lower() in low or t.key.replace("-", " ") in low:
            types.append(t.name)
    missing = [lbl for ok, lbl in ((d.owner_id, "owner"), (d.department_id, "department"), (d.review_on or not d.doc_type.review_months, "review date"),
                                   (d.expires_on or not d.doc_type.tracks_expiry, "expiry date"), (d.retention_id or not d.is_record, "retention policy"),
                                   (d.description, "description")) if not ok]
    for f in d.doc_type.metadata_fields or []:
        if f.get("required") and not (d.metadata or {}).get(f.get("key")):
            missing.append(f.get("label") or f.get("key"))
    sentences = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text).strip())
    return {"assistance": True, "note": "AI-assisted suggestions — not part of the authoritative document. An authorised person decides.",
            "summary": " ".join(sentences[:3])[:600] if text else "No readable text in this version (OCR is not configured), so nothing to summarise.",
            "suggestedClassification": suggested_cls if suggested_cls and CLASS_ORDER.index(suggested_cls) > CLASS_ORDER.index(d.classification) else None,
            "suggestedTags": [t for t in tags if t not in (d.tags or [])], "suggestedTypes": types[:3], "keyDates": sorted(set(DATE_RX.findall(text)))[:10],
            "missing": missing, "duplicates": duplicates(ctx, v.sha256 if v else "", d.title, exclude=d.pk)}


def compare(ctx, d: LibraryDocument, a: str, b: str) -> dict:
    if not can_see_working(ctx, d):
        raise DomainError("Comparing versions needs access to the document's working versions.", code="permission_denied", status_code=403)
    va, vb = readable_version(ctx, d, a), readable_version(ctx, d, b)
    if va is None or vb is None:
        raise DomainError("Version not found.", code="not_found", status_code=404)
    diff = list(difflib.unified_diff((va.text or "").splitlines(), (vb.text or "").splitlines(), lineterm="", n=1))[:400]
    meta = {k: {"from": va.metadata.get(k), "to": vb.metadata.get(k)} for k in set(va.metadata) | set(vb.metadata) if va.metadata.get(k) != vb.metadata.get(k)}
    return {"from": va.label, "to": vb.label, "sameFile": va.sha256 == vb.sha256 and bool(va.sha256), "diff": diff,
            "added": sum(1 for x in diff if x.startswith("+") and not x.startswith("+++")),
            "removed": sum(1 for x in diff if x.startswith("-") and not x.startswith("---")), "metadata": meta,
            "approvals": {va.label: _n(va.approved_by), vb.label: _n(vb.approved_by)},
            "note": "Text comparison of extracted text; for files without text only the hash and metadata are compared. Assistance, not a legal conclusion."}


# ---------------------------------------------------------------------------------------------------------------------
# Quality, usage and scheduled work
def quality(ctx) -> dict:
    org = ctx.organization
    s = settings_for(org)
    today = timezone.localdate()
    arts = articles_for(ctx)
    stale_cut = timezone.now() - timedelta(days=s.stale_after_days)
    pub = arts.filter(published_version__isnull=False)
    dup = []
    titles = list(pub.values_list("pk", "number", "title")[:800])
    for i, (pk, n, t) in enumerate(titles):
        for pk2, n2, t2 in titles[i + 1:]:
            if difflib.SequenceMatcher(None, t.lower(), t2.lower()).ratio() > 0.9:
                dup.append({"a": n, "b": n2, "title": t})
    gaps = list(SearchLog.objects.filter(organization=org, answered=False, created_at__gte=timezone.now() - timedelta(days=90)).values("query").annotate(
        n=Count("id")).order_by("-n")[:15])
    docs = docs_for(ctx)
    return {
        "stale": [_ai(a) for a in pub.filter(updated_at__lt=stale_cut)[:20]],
        "noOwner": [_ai(a) for a in arts.filter(Q(owner__isnull=True) | Q(owner__is_active=False))[:20]] +
                   [{"id": str(d.pk), "number": d.number, "title": d.title, "type": "document"} for d in docs.filter(
                       Q(owner__isnull=True) | Q(owner__is_active=False)).exclude(status__in=["archived", "disposed"])[:20]],
        "reviewOverdue": [_ai(a) for a in arts.filter(review_on__lt=today, status__in=["published", "review_due"])[:20]] +
                         [{"id": str(d.pk), "number": d.number, "title": d.title, "type": "document", "reviewOn": d.review_on}
                          for d in docs.filter(review_on__lt=today, status__in=["published", "review_due"])[:20]],
        "duplicates": dup[:10],
        "lowUsage": [_ai(a) for a in pub.filter(views=0, published_version__published_at__lt=timezone.now() - timedelta(days=30))[:20]],
        "negativeFeedback": [_ai(a) | {"notHelpful": a.not_helpful} for a in pub.filter(not_helpful__gt=F("helpful"))[:20]],
        "brokenReferences": [_ai(a) for a in arts.filter(related_documents__status__in=["archived", "disposed", "retired", "superseded"]).distinct()[:20]],
        "unanswered": [{"query": g["query"], "count": g["n"]} for g in gaps],
        "gaps": [{"query": g["query"], "count": g["n"], "recommend": "Create knowledge article"} for g in gaps if g["n"] >= 2],
        "note": "Flags are suggestions. Knowledge owners decide what to change; nothing is edited automatically.",
    }


def _ai(a):
    return {"id": str(a.pk), "number": a.number, "title": a.title, "type": a.get_kind_display(), "owner": _n(a.owner), "reviewOn": a.review_on}


def sweep(org) -> dict:
    """Daily: expiry alerts at the configured thresholds, review-due flags and review tasks, retention-end dispositions."""
    from apps.workflows.models import Task

    s = settings_for(org)
    today = timezone.localdate()
    out = {"expiry": 0, "reviews": 0, "dispositions": 0, "articles": 0, "requests": 0}
    live = LibraryDocument.objects.filter(organization=org).exclude(status__in=["archived", "disposed", "retired", "superseded"]).select_related("owner")
    for d in live.filter(expires_on__isnull=False, expires_on__lte=today + timedelta(days=max(s.expiry_thresholds or [90]))):
        days = (d.expires_on - today).days
        hit = "expired" if days < 0 else next((t for t in sorted(s.expiry_thresholds) if days <= t), None)
        if hit is None or not d.owner_id:
            continue
        n = notify(d.owner, "deadline", f"{d.number} {'has expired' if hit == 'expired' else f'expires in {days} days'}", body=d.title,
                   link=f"/documents/library?open={d.pk}", module="documents", priority="important" if hit in ("expired", 7) else "normal",
                   dedupe_key=f"kn-exp-{d.pk}-{hit}-{d.expires_on}")
        out["expiry"] += 1 if n else 0
    for d in live.filter(status="published", review_on__isnull=False, review_on__lte=today):
        d.status = "review_due"
        d.save(update_fields=["status", "updated_at"])
        ev(d, "status", "Scheduled review is due", None, "published", "review_due")
        if not d.reviews.filter(status="open").exists():
            reviewer = d.owner
            task = None
            if reviewer:
                task = Task.objects.create(organization=org, title=f"Review {d.number}: {d.title}"[:160], description="Scheduled document review.",
                                           assignee=reviewer, created_by=reviewer, module="documents", link_path="/documents/reviews",
                                           source_type="documents.library", source_id=str(d.pk), due_at=timezone.now() + timedelta(days=14))
            DocumentReview.objects.create(organization=org, number=num(org, "kn_review"), document=d, reviewer=reviewer, due_on=today + timedelta(days=14),
                                          task=task)
        out["reviews"] += 1
    for a in KnowledgeArticle.objects.filter(organization=org, status="published", review_on__lte=today).select_related("owner"):
        a.status = "review_due"
        a.save(update_fields=["status", "updated_at"])
        ev(a, "status", "Scheduled review is due", None, "published", "review_due")
        if a.owner_id:
            notify(a.owner, "deadline", f"Review due: {a.number} {a.title}"[:160], link=f"/documents/knowledge?open={a.pk}", module="documents",
                   dedupe_key=f"kn-art-review-{a.pk}-{a.review_on}")
        out["articles"] += 1
    for d in LibraryDocument.objects.filter(organization=org, is_record=True, retention_end__lt=today).exclude(status="disposed").exclude(
            dispositions__status__in=["proposed", "in_approval", "approved", "blocked"]).select_related("retention"):
        action = "dispose" if d.retention and d.retention.end_action == "dispose" else "archive"
        x = Disposition.objects.create(organization=org, number=num(org, "kn_disp"), document=d, action=action,
                                       reason=f"Retention period ended on {d.retention_end:%d %b %Y} under {d.retention.name if d.retention else 'policy'}.",
                                       status="blocked" if on_hold(d) else "proposed")
        ev(x, "created", "Proposed by the retention schedule", None, "", x.status)
        out["dispositions"] += 1
    if out["dispositions"]:
        _notify_perm(org, "documents.record.manage", f"{out['dispositions']} record(s) reached the end of retention", "/documents/records/dispositions")
    for r in DocumentRequest.objects.filter(organization=org, status__in=["open", "in_progress"], due_on__lt=today).select_related("owner"):
        if r.owner_id:
            notify(r.owner, "deadline", f"Document request overdue: {r.number}", body=r.title, link=f"/documents/requests?open={r.pk}", module="documents",
                   dedupe_key=f"kn-req-{r.pk}-{today}")
            out["requests"] += 1
    return out


def _notify_perm(org, perm, title, link):
    from apps.access.models import RoleAssignment

    users = {ra.user for ra in RoleAssignment.objects.filter(role__organization=org, role__is_active=True, role__grants__permission__code=perm
                                                             ).select_related("user").distinct()[:20]}
    for u in users:
        notify(u, "business", title, link=link, module="documents", dedupe_key=f"kn-{perm}-{timezone.localdate()}-{title[:40]}")

"""Documents & Knowledge registers (see apps.access.registers): library documents, document types, folders, reviews,
requests, shares, retention policies, legal holds, dispositions, knowledge articles, taxonomy, glossary, templates,
feedback, saved searches and the search log. Every list goes through the same access rules as search and AI."""

from __future__ import annotations

from django.db.models import Q
from django.utils import timezone

from apps.access.registers import F, Kind, Registry
from apps.core.api.exceptions import DomainError

from . import core
from .models import (ARTICLE_KINDS, CLASSIFICATION, PRIORITY, TYPE_GROUPS, Disposition, DocTemplate, DocumentRequest, DocumentReview, DocumentShare, DocumentType, Favorite,
                     Folder, GlossaryTerm, KnowledgeArticle, KnowledgeEvent, KnowledgeFeedback, LegalHold, LibraryDocument, RetentionPolicy, SavedSearch,
                     SearchLog, TaxonomyNode)

_n = core._n
USERF = lambda name, label, **kw: F(name, label, "user", **kw)  # noqa: E731


def _depts(ctx):
    from apps.organization.models import Department

    return Department.objects.filter(organization=ctx.organization).order_by("name")


def _types(ctx):
    return DocumentType.objects.filter(organization=ctx.organization, status="active")


def _folders(ctx):
    return Folder.objects.filter(organization=ctx.organization, status="active")


def _retention(ctx):
    return RetentionPolicy.objects.filter(organization=ctx.organization, status="active")


def _visible_docs(ctx):
    return core.docs_for(ctx).exclude(status="disposed")


def _taxonomy(ctx):
    return TaxonomyNode.objects.filter(organization=ctx.organization, status="active").select_related("parent")


def _visible_articles(ctx):
    return core.articles_for(ctx)


def _grc_policies(ctx):
    from apps.grc.models import Policy

    return Policy.objects.filter(organization=ctx.organization) if ctx.has("risk.policy.view") else Policy.objects.none()


def _grc_controls(ctx):
    from apps.grc.models import Control

    return Control.objects.filter(organization=ctx.organization) if ctx.has("risk.control.view") or ctx.has("compliance.control.view") \
        else Control.objects.none()


def ch(model, name):
    return model._meta.get_field(name).choices


def _ev(obj, kind, from_, to, actor, reason):
    core.ev(obj, kind, reason, actor, from_, to)


# ---------------------------------------------------------------------------------------------------------------------
def _doc_detail(ctx, d: LibraryDocument):
    working = core.can_see_working(ctx, d)
    pv = d.published_version
    versions = d.lversions.select_related("author", "approved_by")
    if not working:
        versions = versions.filter(state__in=["published", "superseded"])
    out = {
        "type": d.doc_type.name, "typeGroup": d.doc_type.group, "requiresApproval": d.doc_type.requires_approval,
        "publishedVersion": pv.label if pv else None, "publishedAt": pv.published_at.isoformat() if pv and pv.published_at else None,
        "workingVersion": (core.working(d).label if core.working(d) else None) if working else None, "canSeeWorking": working,
        "canEdit": core.can_edit_doc(ctx, d), "canShare": ctx.user.pk == d.owner_id or ctx.has("documents.document.share"),
        "versions": [{"label": v.label, "state": v.state, "stateLabel": v.get_state_display(), "author": _n(v.author), "approvedBy": _n(v.approved_by),
                      "notes": v.notes, "hasFile": bool(v.file_version), "sha256": v.sha256[:16], "at": v.created_at.isoformat(),
                      "publishedAt": v.published_at.isoformat() if v.published_at else None} for v in versions[:30]],
        "links": [{**x, "typeLabel": core.LINK_TYPES.get(x.get("type"), x.get("type"))} for x in d.links or []],
        "holds": [{"number": h.number, "name": h.name} for h in d.holds.filter(status="active")] if ctx.has("documents.record.view") else [],
        "onHold": core.on_hold(d), "isRecord": d.is_record, "retentionEnd": d.retention_end,
        "reviews": [{"number": r.number, "reviewer": _n(r.reviewer), "due": r.due_on, "status": r.get_status_display(), "outcome": r.get_outcome_display()}
                    for r in d.reviews.select_related("reviewer")[:10]],
        "articles": [{"id": str(a.pk), "number": a.number, "title": a.title} for a in core.articles_for(ctx, d.articles.all())[:10]],
        "favorite": Favorite.objects.filter(user=ctx.user, document=d).exists(),
        "duplicateOf": ({"id": str(d.duplicate_of_id), "number": d.duplicate_of.number}
                        if d.duplicate_of_id and core.can_see_doc(ctx, d.duplicate_of) else None),
        "approval": str(d.approval_id) if d.approval_id and working else None,
        "views": d.views, "downloads": d.downloads,
    }
    if out["canShare"]:
        out["shares"] = [{"id": str(s.pk), "kind": s.get_kind_display(), "to": s.recipient_label or (_n(s.user) if s.user_id else s.role_key or
                                                                                                    (s.department.name if s.department_id else "Everyone")),
                          "expires": s.expires_at.isoformat() if s.expires_at else None, "download": s.can_download, "revoked": bool(s.revoked_at),
                          "opened": s.access_count} for s in d.shares.select_related("user", "department")[:30]]
    return out


DOCUMENTS = Kind(
    "documents", "Document library", LibraryDocument, "documents.document.view", "documents.document.edit", create_perm="documents.document.create",
    desc="Controlled documents with a stable number, owner, classification, versions and lifecycle. Readers always get the published version; a "
         "revision stays a draft until it is approved and published. Upload files from the document drawer.",
    fields=[F("title", "Title", required=True, half=False), F("doc_type_id", "Document type", "fk", required=True, options=_types, edit=False),
            F("description", "Description", "textarea", half=False), F("body", "Content (text)", "textarea", half=False, sensitive="documents.document.create",
                                                                       hint="Optional authored text. Files are added as versions."),
            F("classification", "Classification", "select", options=CLASSIFICATION), F("folder_id", "Folder", "fk", options=_folders),
            USERF("owner_id", "Owner"), F("department_id", "Department", "fk", options=_depts), F("location", "Location"),
            F("effective_on", "Effective date", "date"), F("review_on", "Review date", "date"), F("expires_on", "Expiry date", "date"),
            F("language", "Language"), F("tags", "Tags", "list"), F("metadata", "Metadata", "json", half=False, hint="Fields set up on the document type."),
            F("links", "Related records", "json", half=False, hint='[{"type": "legal.contract", "id": "…", "label": "…"}] — types: '
                                                                     + ", ".join(core.LINK_TYPES)),
            F("is_record", "Official record", "checkbox"), F("retention_id", "Retention policy", "fk", options=_retention),
            F("retention_start", "Retention start", "date", hint="For triggers other than creation (contract end, exit …)."),
            F("superseded_by_id", "Superseded by", "fk", options=_visible_docs, label_of=lambda x: f"{x.number} · {x.title}"),
            F("change_summary", "Change summary", half=False)],
    columns=[("type", "Type", lambda x: x.doc_type.name), ("class", "Classification", lambda x: x.get_classification_display()),
             ("version", "Version", lambda x: x.published_version.label if x.published_version_id else "—"), ("owner", "Owner", lambda x: _n(x.owner)),
             ("review", "Review", lambda x: x.review_on.isoformat() if x.review_on else None),
             ("expires", "Expires", lambda x: x.expires_on.isoformat() if x.expires_on else None), ("updated", "Updated", lambda x: x.updated_at.isoformat())],
    statuses={"draft": ["review", "archived"], "review": ["draft", "approved"], "changes_requested": ["draft", "review"], "approved": ["published", "draft"],
              "published": ["review_due", "superseded", "retired", "archived"], "review_due": ["published", "retired", "archived"],
              "superseded": ["archived"], "retired": ["archived"], "archived": ["draft", "published"], "disposed": []},
    status_perm={"approved": "documents.document.approve", "published": "documents.document.publish", "archived": "documents.document.archive",
                 "retired": "documents.document.publish", "superseded": "documents.document.publish", "review_due": "documents.document.publish",
                 "review": "documents.document.create", "draft": "documents.document.create"},
    reason_on=("retired", "archived"), guard=core.doc_guard, after=core.doc_after, defaults=core.doc_defaults, on_create=core.doc_created,
    on_edit=core.doc_edited, can_edit=core.can_edit_doc, visible=lambda ctx, qs: core.docs_for(ctx, qs), detail=_doc_detail,
    filters=("status", "doc_type_id", "classification", "folder_id", "department_id", "is_record"), search=("number", "title", "description"),
    related=("doc_type", "owner", "published_version"), ordering=("-updated_at",), event=_ev)


TYPES = Kind(
    "types", "Document types", DocumentType, "documents.document.view", "documents.settings.configure", title_field="name", number_field="key",
    desc="Configurable types: identifier prefix, whether publishing needs approval, review cycle, expiry tracking, default classification, "
         "retention and extra metadata fields.",
    fields=[F("name", "Name", required=True), F("key", "Key", required=True, edit=False, hint="lower-case, e.g. supplier-certificate"),
            F("group", "Group", "select", options=TYPE_GROUPS), F("prefix", "ID prefix", hint="DOC, POL, SOP, REC …"),
            F("description", "Description", half=False), F("requires_approval", "Publishing needs approval", "checkbox"),
            F("review_months", "Review every (months)", "int"), F("tracks_expiry", "Tracks expiry", "checkbox"),
            F("default_classification", "Default classification", "select", options=CLASSIFICATION), F("retention_id", "Retention policy", "fk", options=_retention),
            F("is_record", "Official record", "checkbox"), F("metadata_fields", "Metadata fields", "json", half=False,
                                                              hint='[{"key": "gstin", "label": "GSTIN", "type": "text", "required": true}]')],
    columns=[("group", "Group", lambda x: x.get_group_display()), ("prefix", "Prefix", lambda x: x.prefix), ("approval", "Approval", lambda x: x.requires_approval),
             ("review", "Review (months)", lambda x: x.review_months), ("class", "Default class", lambda x: x.get_default_classification_display()),
             ("docs", "Documents", lambda x: x.documents.count())],
    statuses={"active": ["retired"], "retired": ["active"]}, filters=("status", "group"), search=("name", "key"), ordering=("group", "name"), event=_ev)


FOLDERS = Kind(
    "folders", "Folders", Folder, "documents.document.view", "documents.document.create", title_field="name", number_field="name",
    desc="Optional nested folders. Documents are found by type, metadata, tags and related records as much as by folder.",
    fields=[F("name", "Name", required=True), F("parent_id", "Inside", "fk", options=_folders), USERF("owner_id", "Owner"),
            F("department_id", "Department", "fk", options=_depts), F("description", "Description", half=False)],
    columns=[("parent", "Inside", lambda x: x.parent.name if x.parent_id else None), ("owner", "Owner", lambda x: _n(x.owner)),
             ("docs", "Documents", lambda x: x.documents.count())],
    statuses={"active": ["archived"], "archived": ["active"]}, defaults=lambda ctx, request, data: {"owner": request.user} if not data.get("owner_id") else {},
    filters=("status",), search=("name",), ordering=("name",), event=_ev)


def _review_guard(ctx, request, r: DocumentReview, to, data):
    if to == "completed":
        if r.reviewer_id != ctx.user.pk and not ctx.has("documents.document.approve"):
            raise DomainError("Only the reviewer can complete this review.", code="permission_denied", status_code=403)
        if not (data.get("outcome") or r.outcome):
            raise DomainError("Choose the review outcome.", code="validation_error", details={"outcome": ["Choose the review outcome."]})


def _review_after(ctx, request, r: DocumentReview, from_, to, data):
    if to != "completed":
        return
    from datetime import timedelta

    r.outcome = data.get("outcome") or r.outcome
    r.comments = str(data.get("comments") or r.comments)[:4000]
    r.completed_at = timezone.now()
    d = r.document
    months = d.doc_type.review_months or core.settings_for(d.organization).default_review_months
    r.next_review_on = timezone.localdate() + timedelta(days=30 * months)
    r.save()
    if r.task_id:
        from apps.workflows.models import Task

        Task.objects.filter(pk=r.task_id).update(status="done", completed_at=timezone.now())
    if r.outcome == "no_change" and d.status in ("review_due", "published"):
        prev = d.status
        d.status, d.review_on = "published", r.next_review_on
        d.save(update_fields=["status", "review_on", "updated_at"])
        core.ev(d, "reviewed", f"Review {r.number}: no change needed; next review {r.next_review_on:%d %b %Y}", request.user, prev, "published")
    else:
        core.ev(d, "reviewed", f"Review {r.number}: {r.get_outcome_display()}", request.user)
        if d.owner_id and d.owner_id != request.user.pk:
            core.notify(d.owner, "business", f"Review of {d.number}: {r.get_outcome_display()}", link=f"/documents/library?open={d.pk}", module="documents")


REVIEWS = Kind(
    "reviews", "Document reviews", DocumentReview, "documents.document.view", "documents.document.edit", series="kn_review", create_perm="documents.document.publish",
    desc="Scheduled and requested reviews with reviewer, due date, outcome and next review date. Reviews are opened automatically when a document's "
         "review date arrives.",
    fields=[F("document_id", "Document", "fk", required=True, options=_visible_docs, label_of=lambda x: f"{x.number} · {x.title}", edit=False),
            USERF("reviewer_id", "Reviewer", required=True), F("due_on", "Due", "date", required=True),
            F("outcome", "Outcome", "select", options=ch(DocumentReview, "outcome"), create=False), F("comments", "Comments", "textarea", half=False)],
    columns=[("doc", "Document", lambda x: f"{x.document.number} · {x.document.title}"), ("reviewer", "Reviewer", lambda x: _n(x.reviewer)),
             ("due", "Due", lambda x: x.due_on.isoformat()), ("outcome", "Outcome", lambda x: x.get_outcome_display() or None)],
    statuses={"open": ["completed", "cancelled"], "completed": [], "cancelled": []},
    status_perm={"completed": "documents.document.view", "cancelled": "documents.document.publish"}, guard=_review_guard, after=_review_after,
    visible=lambda ctx, qs: qs.filter(document__in=core.docs_for(ctx)) if ctx.has("documents.document.publish")
    else qs.filter(Q(reviewer=ctx.user) | Q(document__owner=ctx.user)),
    filters=("status",), search=("number", "document__title", "document__number"), related=("document", "reviewer"), ordering=("status", "due_on"), event=_ev)


def _req_after(ctx, request, r: DocumentRequest, from_, to, data):
    if to == "submitted" and r.requester_id:
        core.notify(r.requester, "business", f"Document request {r.number} submitted", body=r.title, link=f"/documents/requests?open={r.pk}",
                    module="documents")
    if to in ("accepted", "rejected") and r.owner_id:
        core.notify(r.owner, "business", f"Document request {r.number} {to}", body=str(data.get("reason") or ""), link=f"/documents/requests?open={r.pk}",
                    module="documents")


def _req_guard(ctx, request, r: DocumentRequest, to, data):
    if to == "submitted" and not r.document_id:
        raise DomainError("Attach the document first (upload it from the request).", code="validation_error")
    if to in ("accepted", "rejected") and r.owner_id == ctx.user.pk and r.requester_id != ctx.user.pk:
        raise DomainError("The requester or a document manager accepts the submission.", code="sod_conflict", status_code=409)
    if to in ("accepted", "rejected") and not (r.requester_id == ctx.user.pk or ctx.has("documents.request.manage")):
        raise DomainError("Only the requester or a document manager can accept or reject.", code="permission_denied", status_code=403)
    if to in ("in_progress", "submitted") and not (r.owner_id == ctx.user.pk or ctx.has("documents.request.manage")):
        raise DomainError("Only the person the request is assigned to can do this.", code="permission_denied", status_code=403)


def _req_created(ctx, request, r: DocumentRequest, data):
    if r.owner_id:
        core.notify(r.owner, "task_assigned", f"Document requested: {r.title}"[:160], body=r.reason[:300], link=f"/documents/requests?open={r.pk}",
                    module="documents", priority="important" if r.priority in ("high", "urgent") else "normal")


REQUESTS = Kind(
    "requests", "Document requests", DocumentRequest, "documents.document.view", "documents.document.view", series="kn_request",
    create_perm="documents.document.view",
    desc="Ask someone to upload, review, approve or update a document, or to provide missing evidence. The assignee uploads from the request; the "
         "requester accepts it.",
    fields=[F("title", "What is needed", required=True, half=False), F("kind", "Request type", "select", options=DocumentRequest.KINDS),
            F("doc_type_id", "Document type", "fk", options=_types), USERF("owner_id", "Assigned to", required=True), F("due_on", "Due", "date"),
            F("priority", "Priority", "select", options=PRIORITY), F("reason", "Reason", "textarea", half=False),
            F("related", "For record", "json", half=False, hint='{"type": "procurement.supplier", "id": "…", "label": "…"}'),
            F("response", "Response", "textarea", half=False, create=False)],
    columns=[("kind", "Type", lambda x: x.get_kind_display()), ("requester", "Requested by", lambda x: _n(x.requester)), ("owner", "Assigned to", lambda x: _n(x.owner)),
             ("due", "Due", lambda x: x.due_on.isoformat() if x.due_on else None), ("priority", "Priority", lambda x: x.get_priority_display()),
             ("doc", "Document", lambda x: x.document.number if x.document_id else None)],
    statuses={"open": ["in_progress", "submitted", "cancelled"], "in_progress": ["submitted", "cancelled"], "submitted": ["accepted", "rejected"],
              "rejected": ["in_progress", "cancelled"], "accepted": [], "cancelled": []},
    status_perm={k: "documents.document.view" for k in ("in_progress", "submitted", "accepted", "rejected", "cancelled")}, reason_on=("rejected", "cancelled"),
    guard=_req_guard, after=_req_after, on_create=_req_created, defaults=lambda ctx, request, data: {"requester": request.user},
    visible=lambda ctx, qs: qs if ctx.has("documents.request.manage") else qs.filter(Q(requester=ctx.user) | Q(owner=ctx.user)),
    can_edit=lambda ctx, r: r.status in ("open", "in_progress", "rejected") and (ctx.user.pk in (r.requester_id, r.owner_id) or ctx.has("documents.request.manage")),
    filters=("status", "kind", "priority"), search=("number", "title", "reason"), related=("requester", "owner", "document"), event=_ev)


SHARES = Kind(
    "shares", "Shares & external links", DocumentShare, "documents.document.share", "documents.document.share", create_perm="documents.nobody.create",
    title_field="recipient_label", number_field="kind",
    desc="Every active and revoked share: who it is for, expiry, download rights and how often external links were opened. Share from a document.",
    fields=[], columns=[("doc", "Document", lambda x: f"{x.document.number} · {x.document.title}"), ("kind", "Type", lambda x: x.get_kind_display()),
                        ("to", "With", lambda x: x.recipient_label or (_n(x.user) if x.user_id else x.role_key or (x.department.name if x.department_id else "Everyone"))),
                        ("expires", "Expires", lambda x: x.expires_at.isoformat() if x.expires_at else None), ("opened", "Opened", lambda x: x.access_count),
                        ("revoked", "Revoked", lambda x: x.revoked_at.isoformat() if x.revoked_at else None)],
    can_edit=lambda ctx, x: False, filters=("kind",), search=("recipient_label", "document__title"), related=("document", "user", "department"),
    visible=lambda ctx, qs: qs.filter(document__in=core.docs_for(ctx)), event=_ev)


RETENTION = Kind(
    "retention", "Retention policies", RetentionPolicy, "documents.record.view", "documents.record.manage", series="kn_retention", title_field="name",
    desc="Configurable retention: category, period, trigger and what happens at the end. Periods are set by your organization for its laws and "
         "jurisdictions — none are built in as rules. Nothing is disposed of without an approved disposition.",
    fields=[F("name", "Name", required=True), F("category", "Record category", required=True), F("period_months", "Retain for (months)", "int", required=True),
            F("trigger", "Retention starts at", "select", options=RetentionPolicy.TRIGGERS), F("end_action", "At the end", "select",
                                                                                               options=ch(RetentionPolicy, "end_action")),
            F("jurisdiction", "Jurisdiction"), F("legal_reference", "Legal / policy reference"), USERF("owner_id", "Owner"),
            F("business_purpose", "Business purpose", "textarea", half=False)],
    columns=[("category", "Category", lambda x: x.category), ("months", "Months", lambda x: x.period_months), ("trigger", "Trigger", lambda x: x.get_trigger_display()),
             ("end", "At end", lambda x: x.get_end_action_display()), ("jur", "Jurisdiction", lambda x: x.jurisdiction or None),
             ("records", "Records", lambda x: x.documents.count())],
    statuses={"draft": ["active", "retired"], "active": ["retired"], "retired": ["active"]}, filters=("status", "trigger"), search=("name", "category"),
    ordering=("category", "name"), event=_ev)


def _hold_guard(ctx, request, h, to, data):
    raise DomainError("Release a hold with its reason from the hold.", code="invalid_transition", status_code=409)


HOLDS = Kind(
    "holds", "Legal holds", LegalHold, "documents.record.view", "documents.record.manage", series="kn_hold", title_field="name",
    desc="A hold preserves records for a matter: it blocks disposition, notifies owners and is recorded until released with a reason.",
    fields=[F("name", "Name", required=True), F("matter", "Matter"), F("reason", "Reason", "textarea", required=True, half=False),
            F("documents", "Records", "multiselect", options=lambda ctx: [(str(d.pk), f"{d.number} · {d.title}") for d in core.docs_for(ctx)[:500]])],
    columns=[("matter", "Matter", lambda x: x.matter or None), ("docs", "Records", lambda x: x.documents.count()), ("by", "Placed by", lambda x: _n(x.placed_by)),
             ("released", "Released", lambda x: x.released_at.isoformat() if x.released_at else None)],
    statuses={"active": [], "released": []}, guard=_hold_guard, defaults=lambda ctx, request, data: {"placed_by": request.user}, on_create=core.hold_created,
    can_edit=lambda ctx, h: h.status == "active", filters=("status",), search=("number", "name", "matter"), related=("placed_by",), event=_ev,
    detail=lambda ctx, h: {"documents": [{"id": str(d.pk), "number": d.number, "title": d.title} for d in h.documents.all()[:200]],
                           "releaseReason": h.release_reason, "releasedBy": _n(h.released_by)})


DISPOSITIONS = Kind(
    "dispositions", "Dispositions", Disposition, "documents.record.view", "documents.record.manage", series="kn_disp", title_field="reason",
    desc="End-of-retention decisions. Proposed by the retention schedule or a records manager, approved through the approval engine, blocked by any "
         "legal hold, and carried out with a disposition certificate. Disposal keeps the record's metadata and file hashes.",
    fields=[F("document_id", "Record", "fk", required=True, options=_visible_docs, label_of=lambda x: f"{x.number} · {x.title}", edit=False),
            F("action", "Action", "select", options=ch(Disposition, "action")), F("reason", "Reason", "textarea", required=True, half=False)],
    columns=[("doc", "Record", lambda x: f"{x.document.number} · {x.document.title}"), ("action", "Action", lambda x: x.get_action_display()),
             ("end", "Retention ended", lambda x: x.document.retention_end.isoformat() if x.document.retention_end else None),
             ("by", "Decided by", lambda x: _n(x.decided_by)), ("done", "Completed", lambda x: x.completed_at.isoformat() if x.completed_at else None)],
    statuses={"proposed": ["in_approval", "rejected"], "in_approval": ["approved"], "approved": [], "blocked": ["proposed"], "rejected": ["proposed"],
              "completed": []},
    guard=core.disp_guard, after=core.disp_after, defaults=lambda ctx, request, data: {"proposed_by": request.user},
    can_edit=lambda ctx, x: x.status in ("proposed", "rejected"), filters=("status", "action"), search=("number", "reason", "document__number"),
    related=("document", "decided_by"), event=_ev, detail=lambda ctx, x: {"certificate": x.certificate, "onHold": core.on_hold(x.document),
                                                                           "approval": str(x.approval_id) if x.approval_id else None})


def _art_detail(ctx, a: KnowledgeArticle):
    working = ctx.user.pk in (a.owner_id, a.author_id, a.reviewer_id) or ctx.has("documents.knowledge.approve")
    vs = a.versions.select_related("author", "approved_by")
    if not working:
        vs = vs.filter(state__in=["published", "superseded"])
    return {"published": core.art_payload(ctx, a), "canSeeWorking": working,
            "versions": [{"label": v.label, "state": v.get_state_display(), "author": _n(v.author), "approvedBy": _n(v.approved_by), "notes": v.notes,
                          "at": v.created_at.isoformat()} for v in vs[:30]],
            "feedback": [{"kind": f.get_kind_display(), "comment": f.comment, "status": f.get_status_display(), "at": f.created_at.isoformat()}
                         for f in a.feedback.all()[:20]] if working else []}


ARTICLES = Kind(
    "articles", "Knowledge base", KnowledgeArticle, "documents.document.view", "documents.knowledge.edit", series="kn_article",
    create_perm="documents.knowledge.create",
    desc="Articles, SOPs, procedures, guidelines, FAQs, playbooks and lessons learned. Only approved, published versions are shown as authoritative to "
         "people and to AI; a revision stays a draft until approved.",
    fields=[F("title", "Title", required=True, half=False), F("kind", "Type", "select", options=ARTICLE_KINDS),
            F("category_id", "Category", "fk", options=_taxonomy), F("summary", "Summary", "textarea", half=False, sensitive="documents.knowledge.create"),
            F("body", "Content", "textarea", half=False, sensitive="documents.knowledge.create"),
            F("sop", "SOP structure", "json", half=False, sensitive="documents.knowledge.create",
              hint='{"purpose", "scope", "preconditions", "roles": [], "systems": [], "steps": [{"title", "detail", "module", "path"}], "decisions", '
                   '"exceptions", "controls", "kpis"}'),
            USERF("owner_id", "Owner"), USERF("reviewer_id", "Reviewer"), F("department_id", "Department", "fk", options=_depts),
            F("classification", "Classification", "select", options=CLASSIFICATION), F("review_months", "Review every (months)", "int"),
            F("effective_on", "Effective date", "date"), F("audience_roles", "Audience (role keys)", "list", hint="Empty = everyone who can read knowledge."),
            F("tags", "Tags", "list"), F("modules", "Related modules", "list"), F("language", "Language"),
            F("translation_of_id", "Translation of", "fk", options=_visible_articles, label_of=lambda x: f"{x.number} · {x.title}"),
            F("related_documents", "Related documents", "multiselect", options=lambda ctx: [(str(d.pk), f"{d.number} · {d.title}") for d in _visible_docs(ctx)[:500]]),
            F("policy_id", "Related policy (GRC)", "fk", options=_grc_policies, label_of=lambda x: x.title),
            F("controls", "Related controls", "multiselect", options=lambda ctx: [(str(c.pk), c.title) for c in _grc_controls(ctx)[:300]]),
            F("superseded_by_id", "Superseded by", "fk", options=_visible_articles, label_of=lambda x: f"{x.number} · {x.title}"),
            F("references", "References", "textarea", half=False), F("change_summary", "Change summary", half=False)],
    columns=[("kind", "Type", lambda x: x.get_kind_display()), ("category", "Category", lambda x: str(x.category) if x.category_id else None),
             ("version", "Published", lambda x: x.published_version.label if x.published_version_id else "—"), ("owner", "Owner", lambda x: _n(x.owner)),
             ("review", "Review", lambda x: x.review_on.isoformat() if x.review_on else None), ("lang", "Language", lambda x: x.language)],
    statuses={"draft": ["review", "archived"], "review": ["draft", "approved"], "changes_requested": ["draft", "review"], "approved": ["published", "draft"],
              "published": ["review_due", "superseded", "archived"], "review_due": ["published", "archived"], "superseded": ["archived"],
              "archived": ["draft"]},
    status_perm={"approved": "documents.knowledge.approve", "published": "documents.knowledge.approve", "archived": "documents.knowledge.approve",
                 "superseded": "documents.knowledge.approve", "review_due": "documents.knowledge.approve"},
    reason_on=("archived",), guard=core.art_guard, after=core.art_after, on_create=core.art_created, on_edit=core.art_edited,
    defaults=lambda ctx, request, data: {"author": request.user, **({} if data.get("owner_id") else {"owner": request.user})},
    can_edit=lambda ctx, a: a.status not in ("review", "archived", "superseded") and (ctx.user.pk in (a.owner_id, a.author_id) or ctx.has("documents.knowledge.approve")),
    visible=lambda ctx, qs: core.articles_for(ctx, qs), detail=_art_detail, filters=("status", "kind", "category_id", "classification"),
    search=("number", "title", "summary"), related=("owner", "category", "published_version"), ordering=("title",), event=_ev)


TAXONOMY = Kind(
    "taxonomy", "Taxonomy", TaxonomyNode, "documents.document.view", "documents.settings.configure", title_field="name", number_field="name",
    desc="The controlled knowledge taxonomy. Administrators add, rename and retire categories.",
    fields=[F("name", "Name", required=True), F("parent_id", "Parent", "fk", options=_taxonomy), USERF("owner_id", "Owner"),
            F("description", "Description", half=False)],
    columns=[("parent", "Parent", lambda x: x.parent.name if x.parent_id else None), ("owner", "Owner", lambda x: _n(x.owner)),
             ("articles", "Articles", lambda x: x.articles.count())],
    statuses={"active": ["retired"], "retired": ["active"]}, filters=("status",), search=("name",), ordering=("name",), event=_ev)


GLOSSARY = Kind(
    "glossary", "Business glossary", GlossaryTerm, "documents.document.view", "documents.knowledge.edit", series="kn_term", title_field="term",
    create_perm="documents.knowledge.create",
    desc="One approved definition per business term, with owner, synonyms, related KPI and modules. Changing an approved definition starts a new "
         "version that is approved again; earlier definitions are kept.",
    fields=[F("term", "Term", required=True), F("definition", "Definition", "textarea", required=True, half=False), USERF("owner_id", "Owner"),
            F("department_id", "Department", "fk", options=_depts), F("related_kpi", "Related KPI (Analytics key)"), F("synonyms", "Synonyms", "list"),
            F("modules", "Modules", "list"), F("examples", "Examples", "textarea", half=False)],
    columns=[("def", "Definition", lambda x: x.definition[:120]), ("owner", "Owner", lambda x: _n(x.owner)), ("kpi", "KPI", lambda x: x.related_kpi or None),
             ("v", "Version", lambda x: x.version)],
    statuses={"draft": ["review", "retired"], "review": ["draft", "approved"], "approved": ["retired"], "retired": ["draft"]},
    status_perm={"approved": "documents.knowledge.approve", "retired": "documents.knowledge.approve"}, reason_on=("retired",), guard=core.term_guard,
    after=core.term_after, on_edit=core.term_edited, defaults=lambda ctx, request, data: {} if data.get("owner_id") else {"owner": request.user},
    can_edit=lambda ctx, t: t.status != "review", visible=lambda ctx, qs: core.terms_for(ctx, qs), filters=("status",), search=("term", "definition"),
    ordering=("term",), event=_ev, detail=lambda ctx, t: {"history": t.history, "approvedBy": _n(t.approved_by)})


TEMPLATES = Kind(
    "templates", "Templates", DocTemplate, "documents.template.view", "documents.template.create", series="kn_tpl", title_field="name",
    create_perm="documents.template.create",
    desc="Approved templates with declared {{placeholders}}. Generating from a template creates a draft document that still follows the approval rules.",
    fields=[F("name", "Name", required=True), F("category", "Category"), F("doc_type_id", "Creates document type", "fk", options=_types),
            F("language", "Language"), USERF("owner_id", "Owner"), F("body", "Template text", "textarea", required=True, half=False,
                                                                       hint="Use {{field_key}} placeholders."),
            F("fields", "Fields", "json", half=False, hint='[{"key": "employee_name", "label": "Employee name", "required": true}]')],
    columns=[("category", "Category", lambda x: x.category or None), ("v", "Version", lambda x: x.version), ("owner", "Owner", lambda x: _n(x.owner)),
             ("used", "Used", lambda x: x.usage_count)],
    statuses={"draft": ["review", "retired"], "review": ["draft", "approved"], "approved": ["retired"], "retired": ["draft"]},
    status_perm={"approved": "documents.template.approve", "retired": "documents.template.approve"}, guard=core.tpl_guard, after=core.tpl_after,
    on_create=core.tpl_created, on_edit=core.tpl_edited, can_edit=lambda ctx, t: t.status != "review",
    defaults=lambda ctx, request, data: {} if data.get("owner_id") else {"owner": request.user},
    visible=lambda ctx, qs: qs if ctx.has("documents.template.create") else qs.filter(status="approved"), filters=("status",), search=("name", "category"),
    ordering=("name",), event=_ev, detail=lambda ctx, t: {"fields": t.fields, "body": t.body, "canUse": t.status == "approved" and ctx.has("documents.template.use")})


def _fb_created(ctx, request, f: KnowledgeFeedback, data):
    if f.article_id is None and f.document_id is None:
        raise DomainError("Choose the article or document.", code="validation_error")
    if f.article_id and not core.articles_for(ctx, KnowledgeArticle.objects.filter(pk=f.article_id)).exists():
        raise DomainError("Not found.", code="not_found", status_code=404)
    if f.document_id and not core.can_see_doc(ctx, f.document):
        raise DomainError("Not found.", code="not_found", status_code=404)
    if f.article_id and f.kind in ("helpful", "not_helpful"):
        from django.db.models import F as DF

        KnowledgeArticle.objects.filter(pk=f.article_id).update(**{f.kind: DF(f.kind) + 1})
    owner = f.article.owner if f.article_id else (f.document.owner if f.document_id else None)
    if owner and f.kind not in ("helpful",):
        core.notify(owner, "business", f"Knowledge feedback: {f.get_kind_display()}", body=f.comment[:300],
                    link="/documents/feedback", module="documents", dedupe_key=f"kn-fb-{f.pk}")


FEEDBACK = Kind(
    "feedback", "Knowledge feedback", KnowledgeFeedback, "documents.document.view", "documents.knowledge.edit", series="kn_feedback", title_field="comment",
    create_perm="documents.document.view",
    desc="Helpful / not helpful, missing, outdated or incorrect information and update requests. Owners review feedback; nobody edits authoritative "
         "content through feedback.",
    fields=[F("article_id", "Article", "fk", options=_visible_articles, label_of=lambda x: f"{x.number} · {x.title}", edit=False),
            F("document_id", "Document", "fk", options=_visible_docs, label_of=lambda x: f"{x.number} · {x.title}", edit=False),
            F("kind", "Feedback", "select", options=KnowledgeFeedback.KINDS, required=True, edit=False), F("comment", "Comment", "textarea", half=False, edit=False),
            F("response", "Owner response", "textarea", half=False, create=False)],
    columns=[("on", "On", lambda x: x.article.number if x.article_id else (x.document.number if x.document_id else None)),
             ("kind", "Feedback", lambda x: x.get_kind_display()), ("by", "From", lambda x: _n(x.user))],
    statuses={"open": ["reviewed", "actioned"], "reviewed": ["actioned"], "actioned": []}, on_create=_fb_created,
    defaults=lambda ctx, request, data: {"user": request.user},
    visible=lambda ctx, qs: qs if ctx.has("documents.knowledge.approve") else qs.filter(Q(user=ctx.user) | Q(article__owner=ctx.user) | Q(document__owner=ctx.user)),
    can_edit=lambda ctx, f: (f.article_id and f.article.owner_id == ctx.user.pk) or ctx.has("documents.knowledge.approve"),
    filters=("status", "kind"), search=("comment",), related=("article", "document", "user"), event=_ev)


SAVED = Kind(
    "saved", "Saved searches", SavedSearch, "documents.document.view", "documents.document.view", title_field="name", number_field="name",
    create_perm="documents.document.view", desc="Your saved searches.",
    fields=[F("name", "Name", required=True), F("query", "Search"), F("filters", "Filters", "json", half=False)],
    columns=[("q", "Search", lambda x: x.query)], defaults=lambda ctx, request, data: {"user": request.user},
    visible=lambda ctx, qs: qs.filter(user=ctx.user), filters=(), search=("name", "query"), ordering=("name",), event=_ev)


SEARCHES = Kind(
    "searches", "Search log", SearchLog, "documents.knowledge.approve", "documents.knowledge.approve", create_perm="documents.nobody.create",
    title_field="query", number_field="scope",
    desc="What people searched and asked, and whether anything answered it — the source for knowledge-gap detection.", fields=[],
    columns=[("scope", "Where", lambda x: x.scope), ("results", "Results", lambda x: x.results), ("answered", "Answered", lambda x: x.answered),
             ("at", "When", lambda x: x.created_at.isoformat())],
    can_edit=lambda ctx, x: False, filters=("scope", "answered"), search=("query",), event=_ev)


REGISTRY = Registry("documents", [DOCUMENTS, TYPES, FOLDERS, REVIEWS, REQUESTS, SHARES, RETENTION, HOLDS, DISPOSITIONS, ARTICLES, TAXONOMY, GLOSSARY,
                                  TEMPLATES, FEEDBACK, SAVED, SEARCHES], event_model=KnowledgeEvent)

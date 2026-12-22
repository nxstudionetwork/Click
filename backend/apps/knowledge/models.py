"""
Documents & Knowledge records (Module 20). Files, versions and per-record attachments stay in `apps.documents` (the
central store every module already uses); policies, policy versions and acknowledgements stay in GRC. This module adds
the controlled-document layer on top:

  KnowledgeSettings   expiry alert thresholds, upload limits, external sharing switch, re-acknowledgement rule
  DocumentType        configurable types with identifier prefix, lifecycle (approval needed?), review cycle, retention
  Folder              optional nested folders — documents are found by metadata and relationships, not only folders
  LibraryDocument     a controlled document: stable number (DOC-/SOP-/REC-…), type, owner, department, classification,
                      lifecycle, metadata, tags, related records, record / retention / legal-hold state. Its files live in
                      a documents.Document (resource_type "knowledge.document") so storage, hashing and download are shared
  LibraryVersion      major.minor versions with state (draft → in review → approved → published → superseded). The
                      published version is a pointer: a new draft never replaces it until it is itself approved and published
  DocumentReview      scheduled reviews (reviewer, due date, outcome, next review)
  DocumentRequest     "please upload / review / update this document" with owner, due date, priority and fulfilment
  DocumentShare       controlled sharing: user, department, role, organization, or an expiring external link (off by default)
  RetentionPolicy / LegalHold / Disposition   records management: configurable retention, holds that block disposal, and
                      disposal only through an approved disposition with a certificate
  KnowledgeArticle / ArticleVersion   articles, SOPs, procedures, FAQs, playbooks… with their own versioned lifecycle
  TaxonomyNode, GlossaryTerm         controlled taxonomy and the business glossary (one definition per term)
  DocTemplate         approved templates with declared placeholders, used to generate drafts
  KnowledgeFeedback, SearchLog, SavedSearch, Favorite, KnowledgeEvent   feedback, search analytics, personal lists, history
Approvals use the workflows engine, tasks use workflows.Task, audit uses apps.audit.
"""

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.organization.models import Organization

USER = settings.AUTH_USER_MODEL
CLASSIFICATION = [("public", "Public"), ("internal", "Internal"), ("confidential", "Confidential"), ("restricted", "Restricted"),
                  ("highly_restricted", "Highly restricted")]
CLASS_ORDER = [c for c, _ in CLASSIFICATION]
DOC_STATUS = [("draft", "Draft"), ("review", "In review"), ("changes_requested", "Changes requested"), ("approved", "Approved"), ("published", "Published"),
              ("review_due", "Review due"), ("superseded", "Superseded"), ("retired", "Retired"), ("archived", "Archived"), ("disposed", "Disposed")]
VERSION_STATE = [("draft", "Draft"), ("in_review", "In review"), ("approved", "Approved"), ("published", "Published"), ("superseded", "Superseded"),
                 ("rejected", "Changes requested")]
TYPE_GROUPS = [(g, g.title()) for g in ("corporate", "finance", "hr", "procurement", "legal", "operations", "projects", "compliance", "security", "other")]
ARTICLE_KINDS = [("article", "Article"), ("sop", "SOP"), ("procedure", "Procedure"), ("guideline", "Guideline"), ("faq", "FAQ"), ("playbook", "Playbook"),
                 ("howto", "How-to guide"), ("troubleshooting", "Troubleshooting"), ("lessons", "Lessons learned"), ("best_practice", "Best practice"),
                 ("onboarding", "Onboarding")]
PRIORITY = [("low", "Low"), ("normal", "Normal"), ("high", "High"), ("urgent", "Urgent")]


def _org():
    return models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")


def _user(**kw):
    return models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", **kw)


def _dept():
    return models.ForeignKey("organization.Department", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


def _approval():
    return models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class KnowledgeSettings(BaseModel):
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="knowledge_settings")
    expiry_thresholds = models.JSONField(default=list, blank=True, help_text="Days before expiry to alert, e.g. [90, 60, 30, 7].")
    max_upload_mb = models.PositiveSmallIntegerField(default=10)
    allow_external_sharing = models.BooleanField(default=False, help_text="External links stay off until an administrator turns them on.")
    external_link_max_days = models.PositiveSmallIntegerField(default=14)
    default_review_months = models.PositiveSmallIntegerField(default=12)
    stale_after_days = models.PositiveSmallIntegerField(default=365, help_text="Published knowledge not updated for this long is flagged as stale.")
    watermark_confidential = models.BooleanField(default=True)


class DocumentType(BaseModel):
    organization = _org()
    key = models.SlugField(max_length=40)
    name = models.CharField(max_length=80)
    group = models.CharField(max_length=12, choices=TYPE_GROUPS, default="other")
    prefix = models.CharField(max_length=6, default="DOC", help_text="Identifier prefix: DOC, POL, SOP, REC …")
    description = models.CharField(max_length=300, blank=True)
    requires_approval = models.BooleanField(default=True, help_text="Publishing needs an approved version (approval engine).")
    review_months = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Scheduled review cycle; blank = none.")
    tracks_expiry = models.BooleanField(default=False)
    default_classification = models.CharField(max_length=20, choices=CLASSIFICATION, default="internal")
    retention = models.ForeignKey("knowledge.RetentionPolicy", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    is_record = models.BooleanField(default=False, help_text="Documents of this type are official records.")
    metadata_fields = models.JSONField(default=list, blank=True, help_text='Extra metadata: [{"key", "label", "type", "required"}].')
    status = models.CharField(max_length=10, default="active", choices=[("active", "Active"), ("retired", "Retired")])

    class Meta:
        ordering = ["group", "name"]
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="kn_doctype_key")]

    def __str__(self):
        return self.name


class Folder(BaseModel):
    organization = _org()
    name = models.CharField(max_length=120)
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="children")
    owner = _user()
    department = _dept()
    description = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, default="active", choices=[("active", "Active"), ("archived", "Archived")])

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class RetentionPolicy(BaseModel):
    TRIGGERS = [("creation", "Creation date"), ("contract_end", "Contract end"), ("employee_exit", "Employee exit"), ("case_closure", "Case closure"),
                ("project_closure", "Project closure"), ("transaction_completion", "Transaction completion"), ("manual", "Set manually")]
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=60, help_text="Record category, e.g. Financial records.")
    business_purpose = models.CharField(max_length=300, blank=True)
    period_months = models.PositiveIntegerField(help_text="Configure to applicable law and policy — no period is built in as a rule.")
    trigger = models.CharField(max_length=24, choices=TRIGGERS, default="creation")
    end_action = models.CharField(max_length=10, default="review", choices=[("review", "Review"), ("archive", "Archive"), ("dispose", "Dispose")])
    jurisdiction = models.CharField(max_length=60, blank=True)
    legal_reference = models.CharField(max_length=200, blank=True)
    owner = _user()
    status = models.CharField(max_length=10, default="draft", choices=[("draft", "Draft"), ("active", "Active"), ("retired", "Retired")])

    class Meta:
        ordering = ["category", "name"]

    def __str__(self):
        return self.name


class LibraryDocument(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, db_index=True)
    store = models.OneToOneField("documents.Document", on_delete=models.PROTECT, related_name="library")
    doc_type = models.ForeignKey(DocumentType, on_delete=models.PROTECT, related_name="documents")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    body = models.TextField(blank=True, help_text="Authored text (generated or written documents). Files are versions in the store.")
    folder = models.ForeignKey(Folder, on_delete=models.SET_NULL, null=True, blank=True, related_name="documents")
    owner = _user()
    author = _user()
    department = _dept()
    location = models.CharField(max_length=80, blank=True)
    classification = models.CharField(max_length=20, choices=CLASSIFICATION, default="internal")
    status = models.CharField(max_length=20, choices=DOC_STATUS, default="draft")
    published_version = models.ForeignKey("knowledge.LibraryVersion", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    effective_on = models.DateField(null=True, blank=True)
    review_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    language = models.CharField(max_length=10, default="en")
    tags = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    links = models.JSONField(default=list, blank=True, help_text='Related business records: [{"type", "id", "label"}].')
    is_record = models.BooleanField(default=False)
    retention = models.ForeignKey(RetentionPolicy, on_delete=models.SET_NULL, null=True, blank=True, related_name="documents")
    retention_start = models.DateField(null=True, blank=True)
    retention_end = models.DateField(null=True, blank=True)
    superseded_by = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approval = _approval()
    duplicate_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                     help_text="Possible duplicate flagged on upload — authorised users decide.")
    views = models.PositiveIntegerField(default=0)
    downloads = models.PositiveIntegerField(default=0)
    change_summary = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["organization", "status"], name="kn_doc_status"), models.Index(fields=["organization", "expires_on"], name="kn_doc_exp")]

    def __str__(self):
        return f"{self.number} · {self.title}"


class LibraryVersion(BaseModel):
    document = models.ForeignKey(LibraryDocument, on_delete=models.CASCADE, related_name="lversions")
    major = models.PositiveSmallIntegerField(default=0)
    minor = models.PositiveSmallIntegerField(default=1)
    file_version = models.PositiveIntegerField(null=True, blank=True, help_text="documents.DocumentVersion.version holding the file.")
    text = models.TextField(blank=True, help_text="Body snapshot for comparison.")
    sha256 = models.CharField(max_length=64, blank=True)
    state = models.CharField(max_length=12, choices=VERSION_STATE, default="draft")
    notes = models.CharField(max_length=300, blank=True)
    metadata = models.JSONField(default=dict, blank=True, help_text="Metadata snapshot at this version.")
    author = _user()
    approved_by = _user()
    approved_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-major", "-minor"]
        constraints = [models.UniqueConstraint(fields=["document", "major", "minor"], name="kn_version_unique")]

    @property
    def label(self):
        return f"{self.major}.{self.minor}"


class DocumentReview(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    document = models.ForeignKey(LibraryDocument, on_delete=models.CASCADE, related_name="reviews")
    reviewer = _user()
    due_on = models.DateField()
    status = models.CharField(max_length=12, default="open", choices=[("open", "Open"), ("completed", "Completed"), ("cancelled", "Cancelled")])
    outcome = models.CharField(max_length=16, blank=True, choices=[("no_change", "No change needed"), ("revise", "Revision needed"), ("retire", "Retire")])
    comments = models.TextField(blank=True)
    next_review_on = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    task = models.ForeignKey("workflows.Task", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["due_on"]


class DocumentRequest(BaseModel):
    KINDS = [("upload", "Upload a document"), ("review", "Review a document"), ("approval", "Approve a document"), ("missing", "Missing document"),
             ("update", "Updated document"), ("evidence", "Supporting evidence")]
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    kind = models.CharField(max_length=10, choices=KINDS, default="upload")
    title = models.CharField(max_length=200)
    reason = models.TextField(blank=True)
    doc_type = models.ForeignKey(DocumentType, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    requester = _user()
    owner = _user()
    due_on = models.DateField(null=True, blank=True)
    priority = models.CharField(max_length=8, choices=PRIORITY, default="normal")
    status = models.CharField(max_length=12, default="open", choices=[("open", "Open"), ("in_progress", "In progress"), ("submitted", "Submitted"),
                                                                      ("accepted", "Accepted"), ("rejected", "Rejected"), ("cancelled", "Cancelled")])
    document = models.ForeignKey(LibraryDocument, on_delete=models.SET_NULL, null=True, blank=True, related_name="requests")
    related = models.JSONField(default=dict, blank=True, help_text='Business record this is for: {"type", "id", "label"}.')
    response = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]


class DocumentShare(BaseModel):
    KINDS = [("user", "Specific person"), ("department", "Department"), ("role", "Role"), ("organization", "Whole organization"),
             ("external", "External link")]
    organization = _org()
    document = models.ForeignKey(LibraryDocument, on_delete=models.CASCADE, related_name="shares")
    kind = models.CharField(max_length=12, choices=KINDS)
    user = models.ForeignKey(USER, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    department = models.ForeignKey("organization.Department", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    role_key = models.CharField(max_length=60, blank=True)
    recipient_label = models.CharField(max_length=120, blank=True, help_text="Who an external link is for (shown in the access log).")
    token_hash = models.CharField(max_length=64, blank=True, db_index=True)
    can_download = models.BooleanField(default=False)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = _user()
    shared_by = _user()
    access_count = models.PositiveIntegerField(default=0)
    last_access_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class LegalHold(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=160)
    matter = models.CharField(max_length=200, blank=True, help_text="Case, investigation or claim this hold preserves records for.")
    reason = models.TextField()
    documents = models.ManyToManyField(LibraryDocument, blank=True, related_name="holds")
    placed_by = _user()
    released_by = _user()
    released_at = models.DateTimeField(null=True, blank=True)
    release_reason = models.TextField(blank=True)
    status = models.CharField(max_length=10, default="active", choices=[("active", "Active"), ("released", "Released")])

    class Meta:
        ordering = ["-created_at"]


class Disposition(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    document = models.ForeignKey(LibraryDocument, on_delete=models.PROTECT, related_name="dispositions")
    action = models.CharField(max_length=10, default="archive", choices=[("archive", "Archive"), ("dispose", "Secure deletion")])
    reason = models.TextField()
    status = models.CharField(max_length=12, default="proposed", choices=[("proposed", "Proposed"), ("in_approval", "In approval"), ("approved", "Approved"),
                                                                          ("rejected", "Rejected"), ("completed", "Completed"), ("blocked", "Blocked by legal hold")])
    proposed_by = _user()
    decided_by = _user()
    completed_at = models.DateTimeField(null=True, blank=True)
    certificate = models.JSONField(default=dict, blank=True, help_text="What was disposed, file hashes, who approved and when.")
    approval = _approval()

    class Meta:
        ordering = ["-created_at"]


class TaxonomyNode(BaseModel):
    organization = _org()
    name = models.CharField(max_length=80)
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="children")
    description = models.CharField(max_length=300, blank=True)
    owner = _user()
    status = models.CharField(max_length=10, default="active", choices=[("active", "Active"), ("retired", "Retired")])

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.parent.name} › {self.name}" if self.parent_id else self.name


class KnowledgeArticle(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, db_index=True)
    kind = models.CharField(max_length=16, choices=ARTICLE_KINDS, default="article")
    title = models.CharField(max_length=200)
    summary = models.CharField(max_length=500, blank=True)
    body = models.TextField(blank=True)
    sop = models.JSONField(default=dict, blank=True, help_text="SOP structure: purpose, scope, preconditions, roles, systems, steps [{title, detail, "
                                                                "module, path}], decisions, exceptions, controls, kpis.")
    category = models.ForeignKey(TaxonomyNode, on_delete=models.SET_NULL, null=True, blank=True, related_name="articles")
    owner = _user()
    reviewer = _user()
    author = _user()
    department = _dept()
    status = models.CharField(max_length=20, default="draft", choices=[("draft", "Draft"), ("review", "In review"), ("changes_requested", "Changes requested"),
                                                                       ("approved", "Approved"), ("published", "Published"), ("review_due", "Review due"),
                                                                       ("superseded", "Superseded"), ("archived", "Archived")])
    published_version = models.ForeignKey("knowledge.ArticleVersion", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    effective_on = models.DateField(null=True, blank=True)
    review_on = models.DateField(null=True, blank=True)
    review_months = models.PositiveSmallIntegerField(default=12)
    classification = models.CharField(max_length=20, choices=CLASSIFICATION, default="internal")
    audience_roles = models.JSONField(default=list, blank=True, help_text="Role keys; empty = everyone who can read knowledge.")
    tags = models.JSONField(default=list, blank=True)
    modules = models.JSONField(default=list, blank=True)
    references = models.TextField(blank=True)
    language = models.CharField(max_length=10, default="en")
    translation_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="translations")
    related_documents = models.ManyToManyField(LibraryDocument, blank=True, related_name="articles")
    policy = models.ForeignKey("grc.Policy", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    controls = models.ManyToManyField("grc.Control", blank=True, related_name="+")
    superseded_by = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approval = _approval()
    change_summary = models.CharField(max_length=300, blank=True)
    views = models.PositiveIntegerField(default=0)
    helpful = models.PositiveIntegerField(default=0)
    not_helpful = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return f"{self.number} · {self.title}"


class ArticleVersion(BaseModel):
    article = models.ForeignKey(KnowledgeArticle, on_delete=models.CASCADE, related_name="versions")
    major = models.PositiveSmallIntegerField(default=0)
    minor = models.PositiveSmallIntegerField(default=1)
    title = models.CharField(max_length=200)
    summary = models.CharField(max_length=500, blank=True)
    body = models.TextField(blank=True)
    sop = models.JSONField(default=dict, blank=True)
    state = models.CharField(max_length=12, choices=VERSION_STATE, default="draft")
    notes = models.CharField(max_length=300, blank=True)
    author = _user()
    approved_by = _user()
    approved_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-major", "-minor"]
        constraints = [models.UniqueConstraint(fields=["article", "major", "minor"], name="kn_artversion_unique")]

    @property
    def label(self):
        return f"{self.major}.{self.minor}"


class GlossaryTerm(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    term = models.CharField(max_length=120)
    definition = models.TextField()
    owner = _user()
    department = _dept()
    related_kpi = models.CharField(max_length=80, blank=True, help_text="Analytics & BI metric key this term defines, if any.")
    modules = models.JSONField(default=list, blank=True)
    synonyms = models.JSONField(default=list, blank=True)
    examples = models.TextField(blank=True)
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "Draft"), ("review", "In review"), ("approved", "Approved"),
                                                                       ("retired", "Retired")])
    version = models.PositiveSmallIntegerField(default=1)
    history = models.JSONField(default=list, blank=True, help_text="Earlier approved definitions.")
    approval = _approval()
    approved_by = _user()

    class Meta:
        ordering = ["term"]
        constraints = [models.UniqueConstraint(fields=["organization", "term"], name="kn_term_unique")]

    def __str__(self):
        return self.term


class DocTemplate(BaseModel):
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=160)
    category = models.CharField(max_length=40, blank=True)
    doc_type = models.ForeignKey(DocumentType, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    body = models.TextField(help_text="Text with {{placeholders}}; every placeholder must be declared in fields.")
    fields = models.JSONField(default=list, blank=True, help_text='[{"key", "label", "required"}]')
    owner = _user()
    language = models.CharField(max_length=10, default="en")
    version = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=12, default="draft", choices=[("draft", "Draft"), ("review", "In review"), ("approved", "Approved"),
                                                                       ("retired", "Retired")])
    approval = _approval()
    usage_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class KnowledgeFeedback(BaseModel):
    KINDS = [("helpful", "Helpful"), ("not_helpful", "Not helpful"), ("missing", "Missing information"), ("outdated", "Outdated"),
             ("incorrect", "Incorrect"), ("request_update", "Request an update")]
    organization = _org()
    number = models.CharField(max_length=20, blank=True)
    article = models.ForeignKey(KnowledgeArticle, on_delete=models.CASCADE, null=True, blank=True, related_name="feedback")
    document = models.ForeignKey(LibraryDocument, on_delete=models.CASCADE, null=True, blank=True, related_name="feedback")
    kind = models.CharField(max_length=16, choices=KINDS)
    comment = models.TextField(blank=True)
    user = _user()
    status = models.CharField(max_length=10, default="open", choices=[("open", "Open"), ("reviewed", "Reviewed"), ("actioned", "Actioned")])
    handled_by = _user()
    response = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]


class SearchLog(BaseModel):
    organization = _org()
    user = _user()
    query = models.CharField(max_length=200)
    scope = models.CharField(max_length=12, default="all")
    results = models.PositiveIntegerField(default=0)
    answered = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "created_at"], name="kn_search_at")]


class SavedSearch(BaseModel):
    organization = _org()
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=80)
    query = models.CharField(max_length=200, blank=True)
    filters = models.JSONField(default=dict, blank=True)


class Favorite(BaseModel):
    organization = _org()
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    document = models.ForeignKey(LibraryDocument, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    article = models.ForeignKey(KnowledgeArticle, on_delete=models.CASCADE, null=True, blank=True, related_name="+")


class KnowledgeEvent(BaseModel):
    organization = _org()
    record_type = models.CharField(max_length=40)
    record_id = models.CharField(max_length=64, db_index=True)
    kind = models.CharField(max_length=20)
    from_status = models.CharField(max_length=24, blank=True)
    to_status = models.CharField(max_length=24, blank=True)
    reason = models.TextField(blank=True)
    actor = _user()

    class Meta:
        ordering = ["-created_at"]

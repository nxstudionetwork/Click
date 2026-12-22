"""Module 15 — Legal & Contracts: the legal source of truth for contracts and legal matters.

Owns: legal entities and authorized signatories, contract types (checklists, required sign-offs), templates and the clause
library, legal requests and triage, contracts with their versions, negotiation points, approvals, signatures, execution,
amendments / addenda / renewals and termination, contractual obligations with evidence, legal matters (advisory, disputes,
claims, litigation, regulatory, …) with deadlines and communications, external counsel and engagements, legal holds,
IP and registrations, and legal settings (renewal reminders, approval thresholds, retention).

References (never copies): counterparties (relationships.ExternalOrganization / Relationship), commercial terms
(procurement.ProcurementContract, finance.PartnerAgreement), customers (sales.Account), projects (projects.Project),
org units, people (users), documents and their hashes (documents.Document), approvals (workflows). Legal risks live in the
Risk module's register (category "legal"). Finance remains the accounting source of truth for values, claims and spend."""

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.organization.models import Organization, OrgUnit

USER = settings.AUTH_USER_MODEL
RISK = [("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]
CLASSIFICATION = [("public", "Public"), ("internal", "Internal"), ("confidential", "Confidential"), ("highly_confidential", "Highly confidential"),
                  ("privileged", "Restricted / legally privileged")]
PRIORITY = [("low", "Low"), ("normal", "Normal"), ("high", "High"), ("urgent", "Urgent"), ("critical", "Critical")]
MONEY = {"max_digits": 16, "decimal_places": 2}


def _num():
    return models.CharField(max_length=24, db_index=True)


class LegalPolicy(BaseModel):
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="legal_policy")
    renewal_reminder_days = models.JSONField(default=list, help_text="Days before the notice deadline / expiry, e.g. [180, 120, 90, 60, 30, 15, 7].")
    finance_signoff_from = models.DecimalField(default=1000000, **MONEY, help_text="Contract value at or above which Finance signs off.")
    executive_signoff_from = models.DecimalField(default=10000000, **MONEY, help_text="Contract value at or above which an executive signs off.")
    strict_sod_from_risk = models.CharField(max_length=10, choices=RISK, default="high",
                                            help_text="From this risk level, requester / drafter / approver / signatory must be different people.")
    obligation_escalation_days = models.JSONField(default=list, help_text="Days overdue → level: [1 owner's manager, 3 legal, 7 business owner].")
    risk_weights = models.JSONField(default=dict, blank=True)
    retention = models.JSONField(default=dict, blank=True, help_text="{contract_type_code | matter kind: years after end}.")


class LEvent(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    record_type = models.CharField(max_length=30, db_index=True)
    record_id = models.CharField(max_length=64, db_index=True)
    kind = models.CharField(max_length=20)
    from_status = models.CharField(max_length=24, blank=True)
    to_status = models.CharField(max_length=24, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    actor = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]


# --- entities & signatories ---------------------------------------------------------------------------------------------
class LegalEntity(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=20)
    legal_name = models.CharField(max_length=200)
    trading_name = models.CharField(max_length=200, blank=True)
    registration_number = models.CharField(max_length=60, blank=True)
    jurisdiction = models.CharField(max_length=80, default="India")
    registered_address = models.TextField(blank=True)
    tax_reference = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=10, choices=[("active", "Active"), ("dormant", "Dormant"), ("closed", "Closed")], default="active")
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="legal_entity_code_unique")]

    def __str__(self):
        return self.legal_name


class Signatory(BaseModel):
    """Who may sign for which legal entity, up to what value, for which contract types — and until when."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    legal_entity = models.ForeignKey(LegalEntity, on_delete=models.CASCADE, related_name="signatories")
    title = models.CharField(max_length=120, blank=True, help_text="Designation used on signature blocks.")
    authority_limit = models.DecimalField(null=True, blank=True, **MONEY, help_text="Blank = no value limit.")
    contract_types = models.JSONField(default=list, blank=True, help_text="Contract type codes; empty = all types.")
    effective_from = models.DateField()
    review_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=[("active", "Active"), ("suspended", "Suspended"), ("revoked", "Revoked")], default="active")
    basis = models.CharField(max_length=200, blank=True, help_text="Board resolution / power of attorney reference.")


# --- library ----------------------------------------------------------------------------------------------------------
class ContractType(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)
    signoffs = models.JSONField(default=list, help_text="Always-required sign-offs: legal, business, finance, privacy, executive.")
    checklist = models.JSONField(default=list, blank=True, help_text="Review checklist items (text).")
    termination_types = models.JSONField(default=list, blank=True)
    default_notice_days = models.PositiveSmallIntegerField(default=30)
    retention_years = models.PositiveSmallIntegerField(default=8)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="legal_ctype_code_unique")]
        ordering = ["name"]

    def __str__(self):
        return self.name


class Clause(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num()
    title = models.CharField(max_length=160)
    category = models.CharField(max_length=20, choices=[(c, c.replace("_", " ").capitalize()) for c in (
        "liability", "indemnity", "confidentiality", "data_protection", "payment", "termination", "ip", "warranty", "insurance", "sla", "governing_law",
        "dispute", "force_majeure", "non_compete", "assignment", "audit", "other")], default="other")
    text = models.TextField()
    fallback_text = models.TextField(blank=True, help_text="Pre-approved fallback position for negotiation.")
    guidance = models.TextField(blank=True)
    risk = models.CharField(max_length=10, choices=RISK, default="low")
    version = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=10, choices=[("draft", "Draft"), ("in_review", "In review"), ("approved", "Approved"), ("retired", "Retired")], default="draft")
    approved_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    author = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class Template(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num()
    name = models.CharField(max_length=160)
    contract_type = models.ForeignKey(ContractType, on_delete=models.PROTECT, related_name="templates")
    body = models.TextField(help_text="Template text; {{placeholders}} are filled when drafting.")
    clauses = models.ManyToManyField(Clause, blank=True, related_name="templates")
    version = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=10, choices=[("draft", "Draft"), ("in_review", "In review"), ("approved", "Approved"), ("retired", "Retired")], default="draft")
    approved_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    author = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


# --- requests ---------------------------------------------------------------------------------------------------------
class LegalRequest(BaseModel):
    KINDS = [(k, k.replace("_", " ").capitalize()) for k in ("contract", "contract_review", "nda", "legal_advice", "compliance_question", "dispute", "trademark",
                                                             "privacy", "employment", "regulatory", "corporate_document", "other")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num()
    kind = models.CharField(max_length=20, choices=KINDS, default="contract")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, help_text="Issue / purpose / business requirement.")
    requester = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    contract_type = models.ForeignKey(ContractType, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    counterparty = models.ForeignKey("relationships.ExternalOrganization", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    counterparty_name = models.CharField(max_length=200, blank=True)
    expected_value = models.DecimalField(null=True, blank=True, **MONEY)
    needed_by = models.DateField(null=True, blank=True)
    duration_months = models.PositiveSmallIntegerField(null=True, blank=True)
    key_terms = models.TextField(blank=True)
    business_impact = models.TextField(blank=True)
    requested_outcome = models.TextField(blank=True)
    priority = models.CharField(max_length=10, choices=PRIORITY, default="normal")
    classification = models.CharField(max_length=20, choices=CLASSIFICATION, default="internal")
    related_project = models.ForeignKey("projects.Project", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    related_reference = models.CharField(max_length=120, blank=True, help_text="Procurement / sales opportunity / partner reference.")
    triage = models.JSONField(default=dict, blank=True, help_text="{template_available, standard_terms, risk, privacy, financial, executive, external_counsel, note}")
    assignee = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=16, choices=[("new", "New"), ("triage", "In triage"), ("assigned", "Assigned"), ("waiting_info", "Waiting for information"),
                                                      ("in_review", "In review"), ("external_counsel", "With external counsel"), ("resolved", "Resolved"),
                                                      ("closed", "Closed"), ("rejected", "Rejected")], default="new")
    resolution = models.TextField(blank=True)
    contract = models.ForeignKey("Contract", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    matter = models.ForeignKey("Matter", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


# --- contracts --------------------------------------------------------------------------------------------------------
class Contract(BaseModel):
    STATUS = [("draft", "Draft"), ("review", "Legal review"), ("negotiation", "Negotiation"), ("pending_approval", "Pending approval"),
              ("pending_signature", "Pending signature"), ("executed", "Executed"), ("active", "Active"), ("expiring", "Expiring"), ("expired", "Expired"),
              ("terminated", "Terminated"), ("superseded", "Superseded"), ("cancelled", "Cancelled"), ("archived", "Archived")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num()
    title = models.CharField(max_length=200)
    contract_type = models.ForeignKey(ContractType, on_delete=models.PROTECT, related_name="contracts")
    relation = models.CharField(max_length=10, choices=[("original", "Original"), ("amendment", "Amendment"), ("addendum", "Addendum"), ("renewal", "Renewal")],
                                default="original")
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    legal_entity = models.ForeignKey(LegalEntity, on_delete=models.PROTECT, null=True, blank=True, related_name="contracts")
    counterparty = models.ForeignKey("relationships.ExternalOrganization", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    counterparty_name = models.CharField(max_length=200, blank=True, help_text="Only when the counterparty is not (yet) in the organization master.")
    relationship = models.ForeignKey("relationships.Relationship", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", help_text="Contract manager.")
    business_owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    legal_owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    requested_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    drafter = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    purpose = models.TextField(blank=True)
    signed_on = models.DateField(null=True, blank=True)
    effective_on = models.DateField(null=True, blank=True)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    renewal_type = models.CharField(max_length=12, choices=[("none", "No renewal"), ("manual", "Manual renewal"), ("automatic", "Automatic renewal"),
                                                            ("negotiation", "Renewal by negotiation")], default="manual")
    notice_days = models.PositiveSmallIntegerField(default=30)
    renewal_decision = models.CharField(max_length=12, blank=True, choices=[("renew", "Renew"), ("renegotiate", "Renegotiate"), ("not_renew", "Do not renew")])
    non_renewal_penalty = models.BooleanField(default=False)
    governing_law = models.CharField(max_length=80, default="India")
    jurisdiction = models.CharField(max_length=80, blank=True)
    currency = models.CharField(max_length=3, default="INR")
    value = models.DecimalField(null=True, blank=True, **MONEY, help_text="Reference only — Finance is the accounting source of truth.")
    payment_terms = models.CharField(max_length=120, blank=True)
    liability_cap = models.CharField(max_length=160, blank=True)
    non_standard = models.BooleanField(default=False, help_text="Contains non-standard / non-approved clauses.")
    data_processing = models.BooleanField(default=False, help_text="Personal data is processed or shared.")
    risk_factors = models.JSONField(default=dict, blank=True)
    risk_score = models.PositiveSmallIntegerField(default=0)
    risk_level = models.CharField(max_length=10, choices=RISK, default="low")
    risk_confirmed_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    classification = models.CharField(max_length=20, choices=CLASSIFICATION, default="internal")
    priority = models.CharField(max_length=10, choices=PRIORITY, default="normal")
    checklist = models.JSONField(default=dict, blank=True, help_text="{item: {done, note, by}} from the contract type's checklist.")
    approvals = models.JSONField(default=dict, blank=True, help_text="{signoff: approval request id}.")
    signatures = models.JSONField(default=list, blank=True, help_text="[{party, name, user_id, signatory_id, at, method, reference}].")
    signature_provider = models.CharField(max_length=40, blank=True, help_text="E-signature provider; blank = signed outside the system, evidence recorded.")
    executed_version = models.ForeignKey("ContractVersion", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    termination = models.JSONField(default=dict, blank=True, help_text="{type, reason, effective_on, notice_sent_on, settlement_ref, approval}")
    procurement_contract = models.ForeignKey("procurement.ProcurementContract", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    partner_agreement = models.ForeignKey("finance.PartnerAgreement", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    account = models.ForeignKey("sales.Account", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    project = models.ForeignKey("projects.Project", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    request = models.ForeignKey(LegalRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    template = models.ForeignKey(Template, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    is_historical = models.BooleanField(default=False, help_text="Migrated from before the system; signatures recorded as evidence, not collected here.")
    status = models.CharField(max_length=18, choices=STATUS, default="draft")

    class Meta:
        indexes = [models.Index(fields=["organization", "status"], name="legal_contract_status_idx"),
                   models.Index(fields=["organization", "ends_on"], name="legal_contract_end_idx")]

    def __str__(self):
        return f"{self.number} {self.title}"

    @property
    def party(self):
        return self.counterparty.legal_name if self.counterparty_id else self.counterparty_name


class ContractVersion(BaseModel):
    """Every draft, redline, counterparty paper and the final version. Nothing is overwritten; the executed version's hash is kept."""
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=14, choices=[("draft", "Internal draft"), ("redline", "Redline"), ("counterparty", "Counterparty paper"),
                                                    ("final", "Final for signature"), ("executed", "Executed copy")], default="draft")
    body = models.TextField(blank=True)
    document = models.ForeignKey("documents.Document", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sha256 = models.CharField(max_length=64)
    summary = models.CharField(max_length=300, blank=True, help_text="What changed.")
    author = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-version"]
        constraints = [models.UniqueConstraint(fields=["contract", "version"], name="legal_cversion_unique")]


class NegotiationPoint(BaseModel):
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE, related_name="negotiation")
    clause = models.ForeignKey(Clause, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    topic = models.CharField(max_length=200)
    our_position = models.TextField(blank=True)
    their_position = models.TextField(blank=True)
    agreed_text = models.TextField(blank=True)
    deviation = models.BooleanField(default=False, help_text="Agreed text departs from the approved clause / fallback.")
    status = models.CharField(max_length=10, choices=[("open", "Open"), ("agreed", "Agreed"), ("escalated", "Escalated"), ("conceded", "Conceded")], default="open")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class Obligation(BaseModel):
    KINDS = [(k, k.replace("_", " ").capitalize()) for k in ("payment", "reporting", "delivery", "sla", "insurance", "certification", "audit", "data_deletion",
                                                             "data_retention", "security_review", "compliance_submission", "renewal", "notice", "maintenance",
                                                             "service_commitment", "other")]
    STATUS = [("upcoming", "Upcoming"), ("due", "Due"), ("submitted", "Submitted"), ("under_review", "Under review"), ("completed", "Completed"),
              ("overdue", "Overdue"), ("breached", "Breached"), ("waived", "Waived"), ("cancelled", "Cancelled")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE, related_name="obligations")
    number = _num()
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=22, choices=KINDS, default="other")
    responsible_party = models.CharField(max_length=12, choices=[("click", "Click"), ("counterparty", "Counterparty"), ("both", "Both")], default="click")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reviewer = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    frequency = models.CharField(max_length=10, choices=[("once", "Once"), ("monthly", "Monthly"), ("quarterly", "Quarterly"), ("annual", "Annual")], default="once")
    due_on = models.DateField()
    notice_on = models.DateField(null=True, blank=True)
    evidence_required = models.BooleanField(default=True)
    evidence = models.JSONField(default=list, blank=True, help_text="[{kind, reference, note, by, at}] — documents live in the document store.")
    risk = models.CharField(max_length=10, choices=RISK, default="medium")
    survives_termination = models.BooleanField(default=False)
    escalation_level = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=14, choices=STATUS, default="upcoming")
    completed_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    completed_at = models.DateTimeField(null=True, blank=True)
    next_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+", help_text="Previous occurrence (recurring).")

    class Meta:
        ordering = ["due_on"]


# --- matters ----------------------------------------------------------------------------------------------------------
class CounselFirm(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    external = models.ForeignKey("relationships.ExternalOrganization", on_delete=models.PROTECT, related_name="+")
    specialization = models.JSONField(default=list, blank=True)
    jurisdictions = models.JSONField(default=list, blank=True)
    lawyers = models.JSONField(default=list, blank=True, help_text="[{name, role}] — contact details stay in the organization master.")
    rate_terms = models.CharField(max_length=200, blank=True)
    rating = models.PositiveSmallIntegerField(null=True, blank=True, help_text="1–5 after engagements.")
    status = models.CharField(max_length=10, choices=[("active", "Active"), ("on_hold", "On hold"), ("inactive", "Inactive")], default="active")

    def __str__(self):
        return self.external.legal_name


class Matter(BaseModel):
    KINDS = [(k, k.replace("_", " ").capitalize()) for k in ("advisory", "litigation", "dispute", "claim", "regulatory", "investigation", "employment", "contract",
                                                             "ip", "data_privacy", "compliance", "insurance", "corporate", "tax", "other")]
    STATUS = [("intake", "Intake"), ("triage", "Triage"), ("assigned", "Assigned"), ("investigation", "Investigation"), ("strategy", "Strategy"),
              ("action", "Action"), ("resolution", "Resolution"), ("closed", "Closed"), ("lessons", "Lessons captured")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num()
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=14, choices=KINDS, default="advisory")
    description = models.TextField(blank=True)
    priority = models.CharField(max_length=10, choices=PRIORITY, default="normal")
    risk = models.CharField(max_length=10, choices=RISK, default="medium")
    classification = models.CharField(max_length=20, choices=CLASSIFICATION, default="confidential")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", help_text="Legal owner.")
    business_owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    team = models.ManyToManyField(USER, blank=True, related_name="+", help_text="People explicitly given access (privileged matters).")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    counsel = models.ForeignKey(CounselFirm, on_delete=models.SET_NULL, null=True, blank=True, related_name="matters")
    contract = models.ForeignKey(Contract, on_delete=models.SET_NULL, null=True, blank=True, related_name="matters")
    project = models.ForeignKey("projects.Project", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    counterparty = models.ForeignKey("relationships.ExternalOrganization", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    counterparty_name = models.CharField(max_length=200, blank=True)
    our_role = models.CharField(max_length=12, blank=True, choices=[("claimant", "Claimant"), ("respondent", "Respondent"), ("advisor", "Advisory"), ("other", "Other")])
    forum = models.CharField(max_length=160, blank=True, help_text="Court / tribunal / authority / arbitration.")
    case_number = models.CharField(max_length=80, blank=True)
    jurisdiction = models.CharField(max_length=80, blank=True)
    filed_on = models.DateField(null=True, blank=True)
    stage = models.CharField(max_length=80, blank=True)
    amount_reference = models.DecimalField(null=True, blank=True, **MONEY, help_text="Claimed / exposure amount — reference; Finance accounts for it.")
    spend_reference = models.DecimalField(null=True, blank=True, **MONEY, help_text="External spend reference.")
    strategy = models.TextField(blank=True)
    outcome = models.TextField(blank=True)
    settlement_reference = models.CharField(max_length=120, blank=True)
    lessons = models.TextField(blank=True)
    status = models.CharField(max_length=14, choices=STATUS, default="intake")
    closed_on = models.DateField(null=True, blank=True)


class Deadline(BaseModel):
    KINDS = [(k, k.replace("_", " ").capitalize()) for k in ("court", "filing", "hearing", "response", "regulatory", "notice", "signature", "renewal", "expiry",
                                                             "obligation", "other")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    matter = models.ForeignKey(Matter, on_delete=models.CASCADE, null=True, blank=True, related_name="deadlines")
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE, null=True, blank=True, related_name="deadlines")
    kind = models.CharField(max_length=12, choices=KINDS, default="other")
    title = models.CharField(max_length=200)
    due_on = models.DateField()
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    authority = models.CharField(max_length=120, blank=True, help_text="Court / regulator, for regulatory and court dates.")
    status = models.CharField(max_length=10, choices=[("open", "Open"), ("met", "Met"), ("missed", "Missed"), ("vacated", "Vacated")], default="open")
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["due_on"]


class Communication(BaseModel):
    """Notices, letters and material communications with external parties (a register — content lives in documents)."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    matter = models.ForeignKey(Matter, on_delete=models.CASCADE, null=True, blank=True, related_name="communications")
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE, null=True, blank=True, related_name="communications")
    direction = models.CharField(max_length=8, choices=[("in", "Received"), ("out", "Sent")], default="out")
    kind = models.CharField(max_length=12, choices=[("notice", "Legal notice"), ("letter", "Letter"), ("email", "Email"), ("filing", "Filing"),
                                                    ("meeting", "Meeting note")], default="letter")
    party = models.CharField(max_length=200)
    subject = models.CharField(max_length=200)
    on = models.DateField()
    summary = models.TextField(blank=True)
    document_reference = models.CharField(max_length=120, blank=True)
    privileged = models.BooleanField(default=False)
    response_due = models.DateField(null=True, blank=True)
    author = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class Engagement(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num()
    firm = models.ForeignKey(CounselFirm, on_delete=models.PROTECT, related_name="engagements")
    matter = models.ForeignKey(Matter, on_delete=models.SET_NULL, null=True, blank=True, related_name="engagements")
    title = models.CharField(max_length=200)
    scope = models.TextField()
    fee_arrangement = models.CharField(max_length=14, choices=[("hourly", "Hourly"), ("fixed", "Fixed fee"), ("retainer", "Retainer"), ("capped", "Capped"),
                                                               ("success", "Success-based")], default="hourly")
    budget_reference = models.DecimalField(null=True, blank=True, **MONEY)
    spend_reference = models.DecimalField(null=True, blank=True, **MONEY)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    conflict_check = models.CharField(max_length=12, choices=[("required", "Required"), ("cleared", "Cleared by the firm"), ("conflict", "Conflict reported"),
                                                              ("not_required", "Not required")], default="required")
    conflict_note = models.CharField(max_length=300, blank=True, help_text="A system flag is not legal confirmation — record the firm's confirmation.")
    performance = models.PositiveSmallIntegerField(null=True, blank=True)
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    requested_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=16, choices=[("requested", "Requested"), ("pending_approval", "Pending approval"), ("active", "Active"),
                                                      ("rejected", "Rejected"), ("closed", "Closed")], default="requested")


class LegalHold(BaseModel):
    """Preservation: records in scope must not be deleted or archived until the hold is released."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num()
    matter = models.ForeignKey(Matter, on_delete=models.PROTECT, related_name="holds")
    title = models.CharField(max_length=200)
    scope = models.TextField()
    custodians = models.ManyToManyField(USER, blank=True, related_name="+")
    records = models.JSONField(default=list, blank=True, help_text='[{"type": "legal.contract", "id": "…"}] — resources under preservation.')
    instructions = models.TextField(blank=True)
    starts_on = models.DateField()
    released_on = models.DateField(null=True, blank=True)
    release_reason = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=[("draft", "Draft"), ("active", "Active"), ("released", "Released")], default="draft")


class LegalAsset(BaseModel):
    """IP and registrations: trademarks, copyrights, patents, domains, licences in and out, IP assignments and business licences."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = _num()
    kind = models.CharField(max_length=16, choices=[(k, k.replace("_", " ").capitalize()) for k in (
        "trademark", "copyright", "patent", "design", "domain", "license_in", "license_out", "ip_assignment", "business_license", "other")], default="trademark")
    title = models.CharField(max_length=200)
    owner_entity = models.ForeignKey(LegalEntity, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    responsible = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    jurisdiction = models.CharField(max_length=80, blank=True)
    authority = models.CharField(max_length=120, blank=True)
    registration_number = models.CharField(max_length=80, blank=True)
    classes = models.CharField(max_length=80, blank=True)
    filed_on = models.DateField(null=True, blank=True)
    registered_on = models.DateField(null=True, blank=True)
    renewal_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    contract = models.ForeignKey(Contract, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=12, choices=[("planned", "Planned"), ("filed", "Filed"), ("registered", "Registered / active"), ("opposed", "Opposed"),
                                                      ("lapsed", "Lapsed"), ("abandoned", "Abandoned")], default="filed")

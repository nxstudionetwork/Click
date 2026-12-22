"""Documents & Knowledge starting configuration (idempotent, editable afterwards): roles that separate authoring, approving,
records management and administration; approval policies; document types with identifier prefixes and review cycles;
retention policies installed as *drafts* (periods are starting values your legal team confirms — none apply until
activated); the knowledge taxonomy and draft templates."""

from decimal import Decimal

D = Decimal


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    res = lambda scope, *pairs: [(f"documents.{r}.{a}", scope) for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "docs-admin", "name": "Documents & Knowledge Administrator", "priority": 28, "audience": "employee",
         "description": "Runs the document platform: types, metadata, taxonomy, templates, sharing settings, storage and audit. Confidential content "
                        "still follows classification and department rules.",
         "grants": [(c, "organization") for c in _actions("documents")], "widgets": ["approvals", "alerts"]},
        {"key": "records-manager", "name": "Records Manager", "priority": 41, "audience": "employee",
         "description": "Retention policies, official records, legal holds and disposition. Approves dispositions; can't dispose of a record that a "
                        "legal hold covers.",
         "grants": res("organization", ("document", "view,archive"), ("confidential", "view"), ("record", "view,manage,dispose"), ("request", "view,manage"),
                       ("settings", "view")), "widgets": ["approvals", "alerts"]},
        {"key": "knowledge-manager", "name": "Knowledge Manager", "priority": 45, "audience": "employee",
         "description": "Approves and publishes documents, knowledge articles, SOPs, glossary terms and templates; reviews feedback, knowledge quality "
                        "and gaps. Can't approve their own submissions.",
         "grants": res("organization", ("document", "view,create,edit,approve,publish,share,archive"), ("knowledge", "view,create,edit,approve"),
                       ("template", "view,create,approve,use"), ("request", "view,manage"), ("settings", "view")), "widgets": ["approvals", "my_work"]},
        {"key": "document-contributor", "name": "Document Contributor", "priority": 70, "audience": "employee",
         "description": "Writes and uploads documents and knowledge, submits them for approval, uses approved templates and handles document "
                        "requests assigned to them.",
         "grants": res("organization", ("document", "view,create,edit"), ("knowledge", "view,create,edit"), ("template", "view,use")),
         "widgets": ["my_work"]},
    ]


POLICIES = [
    ("documents.publish", "Document publishing", "documents.document.create", [("Document approver", "documents.document.approve")], 72),
    ("documents.article", "Knowledge publishing", "documents.knowledge.create", [("Knowledge approver", "documents.knowledge.approve")], 72),
    ("documents.glossary", "Glossary definition", "documents.knowledge.create", [("Knowledge approver", "documents.knowledge.approve")], 72),
    ("documents.template", "Document template", "documents.template.create", [("Template approver", "documents.template.approve")], 72),
    ("documents.disposition", "Record disposition", "documents.record.manage", [("Records approver", "documents.record.dispose")], 120),
]

# key, name, description, category, months, trigger, end action — DRAFTS: confirm against applicable law before activating
RETENTION = [
    ("financial", "Financial records", "Invoices, receipts, payment support and financial reports.", "Financial records", 96, "transaction_completion", "review"),
    ("employment", "Employment records", "Agreements, offer letters and employee documents after exit.", "Employment records", 96, "employee_exit", "review"),
    ("contracts", "Contracts and agreements", "Signed contracts, amendments and NDAs after they end.", "Legal records", 96, "contract_end", "review"),
    ("operational", "Operational records", "Inspection and operational reports.", "Operational records", 36, "creation", "archive"),
    ("security", "Security evidence", "Incident evidence and security assessments after the case closes.", "Security records", 36, "case_closure", "review"),
    ("compliance", "Compliance evidence", "Evidence, certifications and assessments.", "Compliance records", 60, "creation", "review"),
]

# key, name, group, prefix, approval, review months, tracks expiry, default class, record, retention key
TYPES = [
    ("company-profile", "Company profile", "corporate", "DOC", True, 12, False, "public", False, None),
    ("strategy", "Strategy document", "corporate", "DOC", True, 12, False, "confidential", False, None),
    ("board-document", "Board document", "corporate", "DOC", True, None, False, "restricted", True, None),
    ("org-document", "Organizational document", "corporate", "DOC", True, 12, False, "internal", False, None),
    ("invoice", "Invoice", "finance", "REC", False, None, False, "confidential", True, "financial"),
    ("receipt", "Receipt", "finance", "REC", False, None, False, "confidential", True, "financial"),
    ("payment-support", "Payment support", "finance", "REC", False, None, False, "confidential", True, "financial"),
    ("financial-report", "Financial report", "finance", "DOC", True, None, False, "confidential", True, "financial"),
    ("tax-document", "Tax document", "finance", "REC", False, None, True, "restricted", True, "financial"),
    ("offer-letter", "Offer letter", "hr", "HRD", True, None, False, "restricted", True, "employment"),
    ("employment-agreement", "Employment agreement", "hr", "HRD", True, None, False, "restricted", True, "employment"),
    ("certificate", "Certificate", "hr", "CRT", False, None, True, "internal", False, None),
    ("training-document", "Training document", "hr", "DOC", True, 12, False, "internal", False, None),
    ("employee-policy", "Employee policy", "hr", "POL", True, 12, False, "internal", False, None),
    ("rfq", "RFQ", "procurement", "DOC", False, None, False, "internal", True, "financial"),
    ("quotation", "Quotation", "procurement", "DOC", False, None, True, "confidential", True, "financial"),
    ("purchase-order", "Purchase order", "procurement", "REC", False, None, False, "confidential", True, "financial"),
    ("supplier-document", "Supplier document", "procurement", "SUPD", False, None, True, "confidential", True, "contracts"),
    ("supplier-evaluation", "Supplier evaluation", "procurement", "DOC", True, None, False, "confidential", False, None),
    ("contract", "Contract", "legal", "CTD", True, 6, True, "confidential", True, "contracts"),
    ("nda", "NDA", "legal", "CTD", True, None, True, "confidential", True, "contracts"),
    ("legal-notice", "Legal notice", "legal", "LGL", True, None, False, "restricted", True, "contracts"),
    ("amendment", "Amendment", "legal", "CTD", True, None, False, "confidential", True, "contracts"),
    ("sop", "SOP", "operations", "SOP", True, 12, False, "internal", False, None),
    ("checklist", "Checklist", "operations", "DOC", True, 12, False, "internal", False, None),
    ("inspection-report", "Inspection report", "operations", "REC", False, None, False, "internal", True, "operational"),
    ("operational-report", "Operational report", "operations", "DOC", False, None, False, "internal", True, "operational"),
    ("project-charter", "Project charter", "projects", "PRJ", True, None, False, "internal", False, None),
    ("requirements", "Requirements", "projects", "PRJ", True, None, False, "internal", False, None),
    ("specification", "Specification", "projects", "PRJ", True, None, False, "internal", False, None),
    ("design", "Design", "projects", "PRJ", True, None, False, "internal", False, None),
    ("meeting-minutes", "Meeting minutes", "projects", "MIN", False, None, False, "internal", True, "operational"),
    ("status-report", "Status report", "projects", "PRJ", False, None, False, "internal", False, None),
    ("deliverable", "Deliverable", "projects", "PRJ", True, None, False, "internal", False, None),
    ("policy", "Policy", "compliance", "POL", True, 12, False, "internal", False, None),
    ("evidence", "Compliance evidence", "compliance", "EVD", False, None, False, "confidential", True, "compliance"),
    ("certification", "Certification", "compliance", "CRT", False, None, True, "internal", True, "compliance"),
    ("assessment", "Assessment", "compliance", "DOC", True, None, False, "confidential", True, "compliance"),
    ("control-document", "Control document", "compliance", "DOC", True, 12, False, "internal", False, None),
    ("security-policy", "Security policy", "security", "POL", True, 12, False, "internal", False, None),
    ("incident-evidence", "Incident evidence", "security", "EVD", False, None, False, "highly_restricted", True, "security"),
    ("security-assessment", "Security assessment", "security", "DOC", True, None, False, "restricted", True, "security"),
    ("security-procedure", "Security procedure", "security", "SOP", True, 12, False, "confidential", False, None),
]
SUPPLIER_META = [{"key": "gstin", "label": "GSTIN", "type": "text", "required": False}, {"key": "issuer", "label": "Issued by", "type": "text", "required": False}]

TAXONOMY = {
    "Corporate": ["Strategy", "Governance", "Policies"], "People": ["HR", "Training", "Employee Handbook"],
    "Finance": ["Accounting", "Expenses", "Procurement Finance"], "Operations": ["SOPs", "Procedures", "Checklists"],
    "Customer": ["Support", "Service Procedures", "FAQs"], "Technology": ["Architecture", "Systems", "Troubleshooting"],
    "Security": ["Security Procedures", "Incident Response", "Access Management"], "Compliance": ["Controls", "Policies", "Regulatory Guidance"],
}

# name, category, type key, body, fields
TEMPLATES = [
    ("Meeting minutes", "projects", "meeting-minutes",
     "MEETING MINUTES — {{meeting_title}}\nDate: {{meeting_date}}\nAttendees: {{attendees}}\n\nAgenda\n{{agenda}}\n\nDecisions\n{{decisions}}\n\n"
     "Action items (owner, due date)\n{{action_items}}\n",
     [("meeting_title", "Meeting", True), ("meeting_date", "Date", True), ("attendees", "Attendees", True), ("agenda", "Agenda", False),
      ("decisions", "Decisions", False), ("action_items", "Action items", False)]),
    ("Project status report", "projects", "status-report",
     "PROJECT STATUS — {{project}}\nPeriod: {{period}}\nOverall status: {{status}}\n\nProgress\n{{progress}}\n\nRisks and issues\n{{risks}}\n\n"
     "Next steps\n{{next_steps}}\n", [("project", "Project", True), ("period", "Period", True), ("status", "Overall status", True),
                                      ("progress", "Progress", True), ("risks", "Risks and issues", False), ("next_steps", "Next steps", False)]),
    ("Standard operating procedure", "operations", "sop",
     "SOP — {{title}}\nPurpose: {{purpose}}\nScope: {{scope}}\nOwner: {{owner}}\n\nSteps\n{{steps}}\n\nExceptions\n{{exceptions}}\n\nControls\n{{controls}}\n",
     [("title", "Title", True), ("purpose", "Purpose", True), ("scope", "Scope", True), ("owner", "Owner", True), ("steps", "Steps", True),
      ("exceptions", "Exceptions", False), ("controls", "Controls", False)]),
    ("Offer letter", "hr", "offer-letter",
     "Dear {{employee_name}},\n\nWe are pleased to offer you the position of {{position}} at {{organization}}, starting {{start_date}}, reporting to "
     "{{manager}}.\n\nThe terms of your employment are set out in the attached agreement.\n\nSincerely,\n{{signatory}}\n",
     [("employee_name", "Candidate name", True), ("position", "Position", True), ("organization", "Organization", True), ("start_date", "Start date", True),
      ("manager", "Reporting to", True), ("signatory", "Signed by", True)]),
    ("Customer communication", "customer", "org-document",
     "Dear {{customer_name}},\n\n{{message}}\n\nIf you have questions, reply to this message or contact {{contact}}.\n\nRegards,\n{{sender}}\n",
     [("customer_name", "Customer name", True), ("message", "Message", True), ("contact", "Contact", True), ("sender", "Sender", True)]),
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RolePermission
    from apps.finance import ledger
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import core
    from . import models as m

    core.settings_for(organization)
    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "requires_mfa": False, "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
    for key, pname, submit, levels, hours in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=key, defaults={
            "name": pname, "module": "documents", "approval_type": "general", "description": pname, "submit_permission": submit, "requires_amount": False,
            "currency": organization.base_currency, "amount_unit": "currency"})
        if created:
            for i, (lname, perm) in enumerate(levels, start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=lname, approver_permission=perm, min_amount=D(0), escalate_after_hours=hours,
                                             enforce_limit=False)
    ret = {}
    for key, name, purpose, cat, months, trig, end in RETENTION:
        p = m.RetentionPolicy.objects.filter(organization=organization, name=name).first()
        if p is None:
            p = m.RetentionPolicy.objects.create(organization=organization, number=ledger.next_number(organization, "kn_retention"), name=name, category=cat,
                                                 business_purpose=purpose, period_months=months, trigger=trig, end_action=end, status="draft",
                                                 legal_reference="Starting value only — confirm the period for your jurisdiction before activating.")
        ret[key] = p
    for key, name, group, prefix, appr, review, expiry, cls, is_rec, rkey in TYPES:
        if not m.DocumentType.objects.filter(organization=organization, key=key).exists():
            m.DocumentType.objects.create(organization=organization, key=key, name=name, group=group, prefix=prefix, requires_approval=appr, review_months=review,
                                          tracks_expiry=expiry, default_classification=cls, is_record=is_rec, retention=ret.get(rkey) if rkey else None,
                                          metadata_fields=SUPPLIER_META if key == "supplier-document" else [])
    for parent, children in TAXONOMY.items():
        p, _ = m.TaxonomyNode.objects.get_or_create(organization=organization, name=parent, parent=None)
        for c in children:
            m.TaxonomyNode.objects.get_or_create(organization=organization, name=c, parent=p)
    for name, cat, tkey, body, fields in TEMPLATES:
        if not m.DocTemplate.objects.filter(organization=organization, name=name).exists():
            m.DocTemplate.objects.create(organization=organization, number=ledger.next_number(organization, "kn_tpl"), name=name, category=cat,
                                         doc_type=m.DocumentType.objects.filter(organization=organization, key=tkey).first(), body=body,
                                         fields=[{"key": k, "label": lbl, "required": req} for k, lbl, req in fields], status="draft")

"""Legal starting configuration (idempotent, editable afterwards): roles, sign-off policies, contract types, a legal entity."""

from decimal import Decimal

D = Decimal


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    allp = [(c, "organization") for c in _actions("legal")]
    res = lambda scope, *pairs: [(f"legal.{r}.{a}", scope) for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "general-counsel", "name": "General Counsel / Head of Legal", "priority": 30, "audience": "employee",
         "description": "Owns Legal: contracts, matters, privilege, holds, library approval, signatories and settings. Legal sign-off on every contract.",
         "grants": [g for g in allp if not g[0].startswith(("legal.finance_signoff", "legal.executive_signoff", "legal.business_signoff"))],
         "widgets": ["approvals", "alerts"]},
        {"key": "legal-counsel", "name": "Legal Counsel", "priority": 44, "audience": "employee",
         "description": "Reviews, drafts and negotiates contracts; runs matters and requests; legal sign-off; confidential (not privileged unless on the matter team).",
         "grants": res("organization", ("contract", "view,create,edit,export"), ("request", "create,manage"), ("obligation", "view,manage"),
                       ("matter", "view,create,manage"), ("confidential", "view"), ("template", "view,manage"), ("entity", "view"), ("counsel", "view,manage"),
                       ("hold", "view"), ("ip", "view,manage"), ("legal_signoff", "approve"), ("analytics", "view"), ("settings", "view")),
         "widgets": ["approvals", "my_work"]},
        {"key": "contract-manager", "name": "Contract Manager", "priority": 50, "audience": "employee",
         "description": "Runs the contract lifecycle in their area: requests, versions, obligations, renewals and documents. No sign-off.",
         "grants": res("department", ("contract", "view,create,edit,export"), ("obligation", "view,manage"), ("request", "create")) + res(
             "organization", ("template", "view"), ("entity", "view"), ("analytics", "view")), "widgets": ["my_work"]},
        {"key": "legal-business-approver", "name": "Contract Business Approver", "priority": 48, "audience": "employee",
         "description": "Gives the business sign-off on contracts in their area.", "grants": res("department", ("contract", "view"), ("business_signoff", "approve"),
                                                                                            ("request", "create")), "widgets": ["approvals"]},
        {"key": "legal-finance-approver", "name": "Contract Finance Approver", "priority": 46, "audience": "employee",
         "description": "Finance sign-off on contracts at or above the value threshold; sees legal spend references.",
         "grants": res("organization", ("contract", "view"), ("finance_signoff", "approve"), ("spend", "view"), ("analytics", "view")), "widgets": ["approvals"]},
        {"key": "legal-privacy-approver", "name": "Privacy Sign-off", "priority": 47, "audience": "employee",
         "description": "Privacy / data-protection sign-off on contracts that process personal data.",
         "grants": res("organization", ("contract", "view"), ("privacy_signoff", "approve"), ("confidential", "view")), "widgets": ["approvals"]},
        {"key": "legal-requester", "name": "Legal Requester", "priority": 80, "audience": "employee",
         "description": "Raises legal requests and follows their own; sees contracts they own or are involved in.",
         "grants": res("own", ("request", "create"), ("obligation", "view")), "widgets": []},
        {"key": "legal-analyst", "name": "Legal Operations Analyst", "priority": 62, "audience": "employee", "description": "Legal analytics and registers (read-only).",
         "grants": res("organization", ("contract", "view,export"), ("obligation", "view"), ("analytics", "view,export"), ("template", "view")), "widgets": []},
    ]


POLICIES = [(f"legal.contract.{k}", f"Contract sign-off: {label}", perm, 48) for k, (label, perm) in {
    "legal": ("Legal", "legal.legal_signoff.approve"), "business": ("Business", "legal.business_signoff.approve"),
    "finance": ("Finance", "legal.finance_signoff.approve"), "privacy": ("Privacy / data protection", "legal.privacy_signoff.approve"),
    "executive": ("Executive", "legal.executive_signoff.approve")}.items()] + [
    ("legal.termination", "Contract termination", "legal.business_signoff.approve", 48),
    ("legal.engagement", "External counsel engagement", "legal.legal_signoff.approve", 48),
]

TYPES = [  # code, name, sign-offs, checklist, notice
    ("MSA", "Master Services Agreement", ["legal", "business"], ["Scope & SOW structure", "Liability cap", "Indemnities", "IP ownership", "Termination rights"], 60),
    ("SERVICE", "Service Agreement", ["legal", "business"], ["Scope & SLAs", "Liability cap", "Payment terms", "Termination rights"], 30),
    ("SUPPLIER", "Supplier Agreement", ["legal", "business"], ["Commercial terms match procurement", "Liability cap", "Insurance", "Quality & audit rights"], 30),
    ("PARTNER", "Partner Agreement", ["legal", "business"], ["Commission & fees match the partner agreement", "Data protection", "Brand use", "Termination & offboarding"], 30),
    ("CUSTOMER", "Customer Agreement", ["legal", "business"], ["Pricing approved in Sales", "Liability cap", "SLA credits", "Data protection"], 30),
    ("NDA", "Non-Disclosure Agreement", ["legal"], ["Mutual / one-way", "Term", "Permitted purpose"], 0),
    ("DPA", "Data Processing Agreement", ["legal", "privacy"], ["Processing purposes", "Sub-processors", "Security measures", "Breach notification", "Deletion / return"], 30),
    ("SAAS", "SaaS / Software Licence", ["legal", "business"], ["Data location & security", "Uptime SLA", "Exit & data export", "Auto-renewal terms"], 30),
    ("LEASE", "Lease Agreement", ["legal", "business", "finance"], ["Lock-in & escalation", "Maintenance responsibilities", "Exit terms"], 90),
    ("EMPLOY", "Employment / Contractor Agreement", ["legal"], ["Role & compensation per HR", "Confidentiality & IP", "Notice period"], 30),
    ("SOW", "Statement of Work", ["business"], ["References the MSA", "Deliverables & acceptance", "Fees"], 15),
    ("SETTLE", "Settlement Agreement", ["legal", "executive"], ["Release scope", "Payment & timing", "Confidentiality"], 0),
    ("OTHER", "Other", ["legal"], [], 30),
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import core
    from . import models as m

    core.policy(organization)
    for code, name, signoffs, checklist, notice in TYPES:
        m.ContractType.objects.get_or_create(organization=organization, code=code, defaults={
            "name": name, "signoffs": signoffs, "checklist": checklist, "default_notice_days": notice,
            "termination_types": ["expiry", "mutual", "convenience", "cause", "non_renewal", "regulatory", "breach"]})
    m.LegalEntity.objects.get_or_create(organization=organization, code="CLICK-IN", defaults={
        "legal_name": organization.legal_name or organization.name, "trading_name": organization.name, "jurisdiction": "India"})
    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "requires_mfa": spec.get("requires_mfa", False), "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
    for key, name, perm, hours in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=key, defaults={
            "name": name, "module": "legal", "approval_type": "commercial" if key.startswith("legal.contract") else "general",
            "description": "One sign-off among those a contract needs; all must approve before signature." if key.startswith("legal.contract") else name,
            "submit_permission": "legal.contract.edit" if key != "legal.engagement" else "legal.counsel.manage", "requires_amount": False,
            "currency": organization.base_currency, "amount_unit": "currency"})
        if created:
            ApprovalLevel.objects.create(policy=pol, sequence=1, name=name.split(": ")[-1], approver_permission=perm, min_amount=D(0), escalate_after_hours=hours,
                                         enforce_limit=False)

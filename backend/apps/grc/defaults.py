"""Risk, Compliance & Security starting configuration (idempotent, editable afterwards): roles that keep the three lines
apart (owners run controls, testers test them, reviewers and approvers are someone else), approval policies, risk
categories and the frameworks Click tracks. Adding a framework is never a claim of compliance or certification."""

from decimal import Decimal

D = Decimal


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    allp = [(c, "organization") for c in _actions("risk") if not c.startswith(("risk.fraud.", "risk.quality."))]
    res = lambda scope, *pairs: [(f"risk.{r}.{a}", scope) for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "risk-head", "name": "Chief Risk & Compliance Officer", "priority": 28, "audience": "employee",
         "description": "Owns the risk framework, appetite, policies and reporting to the risk committee; sees restricted records.",
         "grants": allp, "widgets": ["approvals", "alerts", "risk_watch"]},
        {"key": "risk-manager", "name": "Risk Manager", "priority": 42, "audience": "employee",
         "description": "Runs the risk register, assessments, treatments and KRIs; prepares acceptances. Doesn't approve them.",
         "grants": res("organization", ("risk", "view,create,edit,export"), ("acceptance", "view,create"), ("appetite", "view,manage"), ("kri", "view,manage"),
                       ("compliance", "view"), ("control", "view"), ("finding", "view,create"), ("action", "view,manage"), ("exception", "view,create"),
                       ("third_party", "view"), ("continuity", "view"), ("governance", "view"), ("analytics", "view,export"), ("settings", "view")),
         "widgets": ["approvals", "my_work", "risk_watch"]},
        {"key": "risk-owner", "name": "Risk Owner", "priority": 70, "audience": "employee",
         "description": "Owns risks and treatments in their area; can ask for acceptance, never approve it.",
         "grants": res("own", ("risk", "view,edit"), ("acceptance", "view,create"), ("action", "view,manage"), ("exception", "view,create")) + res(
             "department", ("risk", "view"), ("kri", "view")), "widgets": ["my_work"]},
        {"key": "compliance-manager", "name": "Compliance Manager", "priority": 40, "audience": "employee",
         "description": "Frameworks, requirements, obligations, policies, controls, evidence review, assessments and findings.",
         "grants": res("organization", ("compliance", "view,create,edit"), ("policy", "view,create,edit"), ("control", "view,create,edit"),
                       ("control_test", "view,create,manage,approve"), ("evidence", "view,create,approve"), ("assessment", "view,create,manage"),
                       ("finding", "view,create,edit,approve"), ("action", "view,manage,approve"), ("exception", "view,create,approve"), ("risk", "view"),
                       ("governance", "view"), ("analytics", "view,export"), ("settings", "view")), "widgets": ["approvals", "my_work"]},
        {"key": "control-owner", "name": "Control Owner", "priority": 72, "audience": "employee",
         "description": "Operates their controls, uploads evidence and fixes findings. Can't test or verify their own control.",
         "grants": res("own", ("control", "view,edit"), ("action", "view,manage"), ("finding", "view")) + res("organization", ("evidence", "create"),
                                                                                                             ("policy", "view")), "widgets": ["my_work"]},
        {"key": "control-tester", "name": "Control Tester", "priority": 60, "audience": "employee",
         "description": "Independent testing of controls they don't own; raises findings. A reviewer concludes the test.",
         "grants": res("organization", ("control", "view"), ("control_test", "view,create,manage"), ("evidence", "view,create"), ("finding", "view,create"),
                       ("compliance", "view")), "widgets": ["my_work"]},
        {"key": "policy-owner", "name": "Policy Owner", "priority": 66, "audience": "employee",
         "description": "Drafts and maintains policies and standards; publishing needs someone else's approval.",
         "grants": res("own", ("policy", "view,edit")) + res("organization", ("policy", "view,create")), "widgets": ["my_work"]},
        {"key": "security-lead", "name": "Head of Information Security (CISO)", "priority": 30, "audience": "employee",
         "description": "Security assets, threats, vulnerabilities, alerts and incidents including investigation detail; approves security "
                        "exceptions and security risk acceptances.",
         "grants": res("organization", ("security", "view,manage"), ("vulnerability", "view,create,manage,approve"), ("alert", "view,manage"),
                       ("incident", "view,create,manage,approve"), ("investigation", "view"), ("restricted", "view"), ("risk", "view,create,edit"),
                       ("acceptance", "view"), ("exception", "view,create"), ("finding", "view,create,edit"), ("action", "view,manage,approve"),
                       ("assessment", "view,create,manage"), ("evidence", "view,approve"), ("control", "view"), ("third_party", "view"), ("kri", "view"),
                       ("analytics", "view,export"), ("settings", "view")), "widgets": ["approvals", "alerts"]},
        {"key": "security-analyst", "name": "Security Analyst", "priority": 56, "audience": "employee",
         "description": "Triage alerts, work vulnerabilities and incidents. Can't approve exceptions or close their own fixes.",
         "grants": res("organization", ("security", "view"), ("vulnerability", "view,create,manage"), ("alert", "view,manage"), ("incident", "view,create,manage"),
                       ("investigation", "view"), ("evidence", "view,create"), ("finding", "view,create")), "widgets": ["my_work", "alerts"]},
        {"key": "bcm-manager", "name": "Business Continuity Manager", "priority": 52, "audience": "employee",
         "description": "Business impact analysis, continuity and DR plans, recovery tests and crisis management.",
         "grants": res("organization", ("continuity", "view,manage"), ("crisis", "view,manage"), ("risk", "view"), ("exception", "view,create"),
                       ("third_party", "view"), ("finding", "view,create"), ("action", "view,manage"), ("analytics", "view")), "widgets": ["my_work"]},
        {"key": "third-party-risk-manager", "name": "Third-Party Risk Manager", "priority": 54, "audience": "employee",
         "description": "Due diligence and ratings for partners, suppliers and carriers; assessments, findings and remediation.",
         "grants": res("organization", ("third_party", "view,manage"), ("assessment", "view,create,manage"), ("finding", "view,create,edit"),
                       ("action", "view,manage"), ("evidence", "view,create,approve"), ("exception", "view,create"), ("risk", "view")), "widgets": ["my_work"]},
        {"key": "governance-secretary", "name": "Governance Secretary", "priority": 64, "audience": "employee",
         "description": "Committees, meetings, minutes, decisions and the policy calendar.",
         "grants": res("organization", ("governance", "view,manage"), ("policy", "view"), ("risk", "view"), ("analytics", "view")), "widgets": []},
        {"key": "grc-analyst", "name": "GRC Analyst", "priority": 68, "audience": "employee", "description": "Read-only across risk, compliance and security registers.",
         "grants": res("organization", ("risk", "view,export"), ("kri", "view"), ("compliance", "view"), ("policy", "view"), ("control", "view"),
                       ("control_test", "view"), ("evidence", "view"), ("assessment", "view"), ("finding", "view"), ("action", "view"), ("exception", "view"),
                       ("security", "view"), ("vulnerability", "view"), ("third_party", "view"), ("continuity", "view"), ("governance", "view"),
                       ("analytics", "view,export")), "widgets": []},
    ]


# key, name, submit permission, [(level name, approver permission)], escalate after (hours)
POLICIES = [
    ("grc.acceptance_business", "Risk acceptance", "risk.acceptance.create", [("Risk & Compliance", "risk.acceptance.approve")], 48),
    ("grc.acceptance_business_exec", "Risk acceptance (high / critical)", "risk.acceptance.create",
     [("Risk & Compliance", "risk.acceptance.approve"), ("Executive", "risk.appetite.approve")], 48),
    ("grc.acceptance_security", "Security risk acceptance", "risk.acceptance.create", [("Information Security", "risk.vulnerability.approve")], 48),
    ("grc.acceptance_security_exec", "Security risk acceptance (high / critical)", "risk.acceptance.create",
     [("Information Security", "risk.vulnerability.approve"), ("Executive", "risk.appetite.approve")], 48),
    ("grc.exception", "Compliance / policy exception", "risk.exception.create", [("Compliance", "risk.exception.approve")], 48),
    ("grc.exception_security", "Security exception", "risk.exception.create", [("Information Security", "risk.vulnerability.approve")], 24),
    ("grc.exception_bcp", "Continuity exception", "risk.exception.create", [("Business continuity", "risk.continuity.approve")], 48),
    ("grc.policy", "Policy approval", "risk.policy.edit", [("Policy approver", "risk.policy.approve")], 72),
]

CATEGORIES = [  # code, name, security route
    ("STRAT", "Strategic", False), ("FIN", "Financial", False), ("OPS", "Operational", False), ("TECH", "Technology", True),
    ("CYBER", "Cybersecurity", True), ("PRIV", "Data privacy", True), ("COMP", "Compliance & regulatory", False), ("LEGAL", "Legal", False),
    ("FRAUD", "Fraud", False), ("PARTNER", "Partner & marketplace", False), ("SUPPLY", "Supplier & supply chain", False),
    ("SAFETY", "Health & safety", False), ("REP", "Reputational", False), ("PEOPLE", "People", False), ("ESG", "Environmental & social", False),
    ("BCP", "Business continuity", False),
]

FRAMEWORKS = [  # code, name, kind, jurisdiction, authority
    ("DPDP", "Digital Personal Data Protection Act, 2023", "regulation", "India", "Government of India"),
    ("ITACT", "Information Technology Act, 2000 & CERT-In directions", "regulation", "India", "MeitY / CERT-In"),
    ("PCI", "PCI DSS (payment data handled by the gateway)", "standard", "", "PCI SSC"),
    ("ISO27001", "ISO/IEC 27001 — reference controls (not certified)", "standard", "", "ISO"),
    ("ICF", "Click internal control framework", "internal", "", "Click"),
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import core
    from . import models as m

    core.policy(organization)
    for code, name, sec in CATEGORIES:
        m.RiskCategory.objects.get_or_create(organization=organization, code=code, defaults={"name": name, "security": sec})
    for code, name, kind, jur, auth in FRAMEWORKS:
        m.Framework.objects.get_or_create(organization=organization, code=code, defaults={
            "name": name, "kind": kind, "jurisdiction": jur, "authority": auth, "status": "active",
            "note": "Tracked for applicability and gaps. Not a claim of compliance or certification."})
    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "requires_mfa": spec.get("requires_mfa", False), "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
    for key, name, submit, levels, hours in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=key, defaults={
            "name": name, "module": "risk", "approval_type": "general", "description": name, "submit_permission": submit, "requires_amount": False,
            "currency": organization.base_currency, "amount_unit": "currency"})
        if created:
            for i, (lname, perm) in enumerate(levels, start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=lname, approver_permission=perm, min_amount=D(0), escalate_after_hours=hours,
                                             enforce_limit=False)

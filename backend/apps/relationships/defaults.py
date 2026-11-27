"""Partners & Suppliers starting configuration (idempotent, editable afterwards): onboarding templates, compliance
rules (business configuration — review with legal / compliance), scorecard weights, roles and approval policies."""

from decimal import Decimal

D = Decimal
SERIES = {"ext_org": "ORG-", "relationship": "REL-", "onboarding": "ONB-", "capa": "CAPA-", "rel_dispute": "RDS-"}

P = ["marketplace_partner", "service_partner", "merchant_partner", "restaurant_partner", "hotel_partner", "pharmacy_partner", "travel_partner",
     "show_partner", "parcel_partner", "driver_partner", "logistics_partner", "strategic_partner"]
S = ["supplier", "manufacturer", "distributor", "contractor", "technology_provider", "professional_service", "facility_provider"]


def _items(*sections):
    out = []
    for section, rows in sections:
        for key, label, required in rows:
            out.append({"key": key, "label": label, "section": section, "required": required})
    return out


TEMPLATES = [
    ("restaurant", "Restaurant partner", ["restaurant_partner"], _items(
        ("Business", [("business_verified", "Business verification", True), ("category", "Business category", True), ("location", "Location & operating hours", True)]),
        ("Compliance", [("fssai", "Food licence (FSSAI)", True), ("tax", "Tax details", True)]),
        ("Commercial", [("agreement", "Agreement signed", True), ("commission", "Commission & settlement terms (Finance)", True), ("bank", "Payout account approved", True)]),
        ("Operational", [("menu", "Menu / catalog", True), ("pricing", "Pricing", True), ("service_area", "Service area", True)]),
        ("Technology", [("integration_test", "Order integration tested", True), ("dashboard", "Partner app access", True)]),
        ("Training", [("training", "Order handling, cancellations & returns training", True)]))),
    ("partner", "Marketplace / service partner", [k for k in P if k != "restaurant_partner"], _items(
        ("Business", [("business_verified", "Organization verified", True), ("category", "Business category", True), ("location", "Location & hours", True)]),
        ("Compliance", [("licences", "Required licences", True), ("tax", "Tax information", True), ("insurance", "Insurance where applicable", False)]),
        ("Commercial", [("agreement", "Agreement", True), ("commission", "Commission / fees & settlement (Finance)", True), ("sla", "Service level", False)]),
        ("Operational", [("catalog", "Catalog / services", True), ("availability", "Availability & capacity", True), ("service_area", "Service areas", True)]),
        ("Technology", [("app", "Partner app & payment configuration", True)]),
        ("Training", [("training", "Portal, support, cancellations, safety", True)]))),
    ("supplier", "Supplier", S, _items(
        ("Business", [("business_verified", "Business verification", True), ("category", "Supply category", True)]),
        ("Compliance", [("tax", "Tax registration", True), ("bank", "Bank account verified (Procurement)", True), ("quality", "Quality requirements accepted", False)]),
        ("Commercial", [("catalog", "Products / services & pricing", True), ("terms", "Payment terms approved", True), ("contract", "Contract / framework", False)]),
        ("Operational", [("delivery", "Delivery capability & lead times", True)]))),
    ("carrier", "Carrier / 3PL", ["carrier", "3pl"], _items(
        ("Business", [("business_verified", "Business verification", True)]),
        ("Compliance", [("insurance", "Goods-in-transit insurance", True), ("permits", "Vehicle permits / registrations", True)]),
        ("Commercial", [("rates", "Rate card agreed", True), ("sla", "Pickup / delivery SLA", True)]),
        ("Technology", [("tracking", "Tracking updates (scan / integration)", True)]))),
]

RULES = [
    ("Food businesses (India)", ["restaurant_partner"], "IN", "", ["business_identity", "tax_registration", "bank_account"], ["fssai_licence"]),
    ("Pharmacies (India)", ["pharmacy_partner"], "IN", "", ["business_identity", "licence", "tax_registration", "bank_account"], ["drug_licence"]),
    ("Suppliers", S, "", "", ["legal_entity", "tax_registration", "bank_account"], []),
    ("Carriers", ["carrier", "3pl"], "", "", ["business_identity", "insurance"], ["insurance_certificate"]),
    ("High-risk relationships", [], "", "", ["beneficial_ownership", "authorized_representative"], []),
]

SCORECARDS = {"supplier": {"quality": 30, "delivery": 25, "cost": 20, "reliability": 15, "compliance": 10},
              "partner": {"customer_experience": 30, "fulfillment": 25, "reliability": 20, "compliance": 15, "commercial": 10},
              "carrier": {"on_time": 40, "delivery_success": 30, "compliance": 15, "cost": 15}}


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    allp = [(c, "organization") for c in _actions("partners") if not c.startswith("partners.portal.")]
    view = [(c, "organization") for c in _actions("partners", {"view"})]
    res = lambda *pairs: [(f"partners.{r}.{a}", "organization") for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "relationship-director", "name": "Partners & Suppliers Director", "priority": 39, "audience": "employee",
         "description": "Owns external relationships: activations, suspensions, terminations and commercial terms.", "grants": allp,
         "limits": {"commercial": None}, "widgets": ["approvals", "alerts", "risk_watch"]},
        {"key": "onboarding-officer", "name": "Partner Onboarding Officer", "priority": 55, "audience": "employee",
         "description": "Runs applications, onboarding checklists, documents and verification. Cannot activate (someone else approves).",
         "grants": view + res(("organization", "create,edit"), ("onboarding", "manage"), ("compliance", "manage"), ("verification", "view"), ("lifecycle", "request")),
         "widgets": ["my_work"]},
        {"key": "supplier-relationship-manager", "name": "Supplier Relationship Manager", "priority": 50, "audience": "employee",
         "description": "Supplier onboarding, performance, terms, corrective actions and disputes.",
         "grants": view + res(("organization", "create,edit"), ("onboarding", "manage"), ("compliance", "manage"), ("performance", "manage"), ("case", "manage"),
                              ("terms", "manage"), ("lifecycle", "request"), ("risk", "manage")), "widgets": ["my_work", "alerts"]},
        {"key": "relationship-compliance", "name": "Relationship Compliance Officer", "priority": 51, "audience": "employee",
         "description": "Verification, documents, risk assessments and anomaly investigations.",
         "grants": view + res(("compliance", "manage"), ("verification", "approve"), ("risk", "manage"), ("ownership", "view"), ("lifecycle", "request")),
         "widgets": ["alerts"]},
        {"key": "supplier-portal-user", "name": "Supplier portal user", "priority": 90, "audience": "any",
         "description": "External: sees only their own organization's orders, deliveries, documents and performance.",
         "grants": [("partners.portal.use", "own")], "widgets": []},
    ]


POLICIES = [
    {"key": "partners.activation", "name": "Relationship activation", "approval_type": "general", "submit_permission": "partners.onboarding.manage",
     "description": "Activate a partner / supplier / carrier once onboarding is complete. The onboarding officer can't approve their own case.",
     "levels": [("Relationship approval", "partners.lifecycle.approve", 0, 48)]},
    {"key": "partners.lifecycle", "name": "Suspension / restriction / reinstatement / termination", "approval_type": "general",
     "submit_permission": "partners.lifecycle.request", "description": "Changes a live relationship. Reason, effective date and approver are recorded.",
     "levels": [("Relationship approval", "partners.lifecycle.approve", 0, 24)]},
    {"key": "partners.commercial", "name": "Supplier terms / SLA", "approval_type": "general", "submit_permission": "partners.terms.manage",
     "description": "Commercial terms and service levels used by Procurement and Finance.",
     "levels": [("Commercial approval", "partners.terms.approve", 0, 48), ("Finance review", "finance.bill.approve", 0, 48)]},
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RoleApprovalLimit, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import models as m

    for code, name, kinds, items in TEMPLATES:
        m.OnboardingTemplate.objects.get_or_create(organization=organization, code=code, defaults={"name": name, "applies_to": kinds, "items": items})
    if not m.ComplianceRule.objects.filter(organization=organization).exists():
        for name, kinds, country, category, checks, docs in RULES:
            m.ComplianceRule.objects.create(organization=organization, name=name, kinds=kinds, country=country, category=category, required_checks=checks,
                                            required_documents=docs, min_risk="high" if name.startswith("High") else "",
                                            note="Starting configuration — confirm against current legal requirements.")
    for side, weights in SCORECARDS.items():
        m.ScorecardTemplate.objects.get_or_create(organization=organization, side=side, defaults={"weights": weights})
    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
        role.approval_limits.all().delete()
        RoleApprovalLimit.objects.bulk_create([RoleApprovalLimit(role=role, approval_type=t, max_amount=v, currency=organization.base_currency)
                                               for t, v in spec.get("limits", {}).items()])
    for spec in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "module": "partners", "approval_type": spec["approval_type"], "description": spec["description"],
            "submit_permission": spec["submit_permission"], "requires_amount": False, "currency": organization.base_currency, "amount_unit": "count"})
        if created:
            for i, (name, perm, min_amount, hours) in enumerate(spec["levels"], start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=name, approver_permission=perm, min_amount=D(min_amount), escalate_after_hours=hours,
                                             enforce_limit=False)

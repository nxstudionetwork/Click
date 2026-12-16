"""Locations & Branches starting configuration (idempotent, editable afterwards)."""

from decimal import Decimal

D = Decimal
SERIES = {"location_request": "LCR-"}

TYPES = [  # key, name, category, default capabilities
    ("headquarters", "Headquarters", "corporate", ["administration", "training"]), ("corporate_office", "Corporate office", "corporate", ["administration"]),
    ("regional_office", "Regional office", "corporate", ["administration", "partner_onboarding"]), ("area_office", "Area office", "corporate", ["administration"]),
    ("retail_store", "Retail store", "commerce", ["retail", "pickup", "returns"]), ("click_store", "Click store", "commerce", ["retail", "pickup", "customer_service"]),
    ("pickup_point", "Pickup point", "commerce", ["pickup", "returns"]), ("dropoff_point", "Drop-off point", "commerce", ["drop_off"]),
    ("dark_store", "Dark store", "commerce", ["storage", "fulfillment", "delivery_dispatch"]), ("warehouse", "Warehouse", "logistics", ["storage", "fulfillment"]),
    ("distribution_center", "Distribution center", "logistics", ["storage", "fulfillment", "delivery_dispatch"]),
    ("fulfillment_center", "Fulfillment center", "logistics", ["storage", "fulfillment", "returns"]), ("hub", "Hub", "logistics", ["delivery_dispatch"]),
    ("cross_dock", "Cross-dock", "logistics", ["delivery_dispatch"]), ("delivery_station", "Delivery station", "logistics", ["delivery_dispatch"]),
    ("service_center", "Service center", "services", ["service_delivery", "repairs", "customer_service"]),
    ("experience_center", "Experience center", "services", ["customer_service", "events"]), ("operations_center", "Operations center", "operations", ["administration"]),
    ("field_office", "Field office", "operations", []), ("facility", "Facility", "operations", []),
    ("partner_location", "Partner location", "partner", []), ("partner_restaurant", "Partner restaurant", "partner", ["food_preparation", "pickup"]),
    ("partner_store", "Partner store", "partner", ["retail", "pickup"]), ("partner_service", "Partner service location", "partner", ["service_delivery"]),
    ("temporary_site", "Temporary site", "other", []), ("event_site", "Event site", "other", ["events"]), ("project_site", "Project site", "other", []),
]

EVALUATION = {"coverage": 15, "accessibility": 10, "demand": 15, "competition": 5, "transport": 10, "partner_availability": 5, "infrastructure": 10,
              "connectivity": 5, "safety": 10, "regulatory": 5, "parking_loading": 5, "expansion": 5}


def _items(*sections):
    return [{"key": f"{cat[:4].lower()}_{k}", "category": cat, "label": label, "owner_module": mod, "required": req}
            for cat, mod, rows in sections for k, label, req in rows]


READINESS = _items(
    ("Corporate", "organization", [("org", "Organization & business unit assigned", True), ("manager", "Branch manager assigned", True)]),
    ("Physical", "locations", [("premises", "Premises ready", True), ("utilities", "Utilities", True), ("security", "Security", True), ("signage", "Signage", False),
                               ("safety", "Fire & safety check", True)]),
    ("Technology", "technology", [("internet", "Internet / network", True), ("devices", "Devices & POS", True), ("access", "System access set up", True)]),
    ("Operations", "operations", [("sop", "SOPs available", True), ("staff", "Staff / resources ready (HR)", True), ("capacity", "Capacity configured", True),
                                  ("hours", "Operating hours set", True)]),
    ("Commercial", "sales", [("services", "Services configured", True), ("catalog", "Catalog readiness", False), ("payments", "Payment capability", True)]),
    ("Inventory", "inventory", [("stock", "Opening stock ready (where stocked)", False)]),
    ("Compliance", "locations", [("licences", "Required licences recorded and reviewed", True), ("inspection", "Inspection passed", True)]),
    ("Customer", "cx", [("support", "Customer support ready", True), ("contact", "Contact information published", True), ("accessibility", "Accessibility recorded", False)]),
)

CLOSING = _items(
    ("Closing", "marketing", [("customer_comm", "Customer communication", True)]), ("Closing", "operations", [("service_shutdown", "Service shutdown", True),
                                                                                                         ("order_handling", "Open orders handled", True)]),
    ("Closing", "inventory", [("inventory", "Inventory handled / transferred", True)]), ("Closing", "finance", [("assets", "Asset handling", True),
                                                                                                              ("financial", "Financial review", True)]),
    ("Closing", "partners", [("partners", "Partner communication", True)]), ("Closing", "people", [("employees", "Employee transition", True)]),
    ("Closing", "legal", [("contracts", "Contract / lease review", True)]), ("Closing", "locations", [("compliance", "Compliance closure", True),
                                                                                                       ("security", "Security & keys", True),
                                                                                                       ("final_inspection", "Final inspection", True)]),
    ("Closing", "technology", [("tech", "Data / technology shutdown", True)]),
)


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    allp = [(c, "organization") for c in _actions("locations")]
    view = lambda scope: [(c, scope) for c in _actions("locations", {"view"}) if c != "locations.security.view"]  # noqa: E731
    res = lambda scope, *pairs: [(f"locations.{r}.{a}", scope) for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "network-director", "name": "Locations & Network Director", "priority": 40, "audience": "employee",
         "description": "Owns the place master and branch network; approves new locations, launches, closures and relocations (not their own).",
         "grants": allp, "widgets": ["approvals", "alerts"]},
        {"key": "location-manager", "name": "Location Master Manager", "priority": 52, "audience": "employee",
         "description": "Creates and maintains locations, services, hours and coverage; requests changes (someone else approves).",
         "grants": view("organization") + res("organization", ("location", "create,edit,export"), ("branch", "create,manage"), ("service", "manage"), ("hours", "manage"),
                                              ("coverage", "manage"), ("compliance", "manage")), "widgets": ["my_work"]},
        {"key": "branch-operator", "name": "Branch Manager (location)", "priority": 60, "audience": "employee",
         "description": "Runs their branch: readiness and closing checklists, hours, services, temporary-closure requests.",
         "grants": view("branch") + res("branch", ("branch", "manage"), ("hours", "manage"), ("service", "manage"), ("compliance", "manage")), "widgets": ["my_work"]},
        {"key": "location-compliance", "name": "Location Compliance Reviewer", "priority": 55, "audience": "employee",
         "description": "Reviews licences, permits, inspections and leases recorded by others; sees restricted property documents.",
         "grants": view("organization") + res("organization", ("compliance", "review"), ("security", "view")), "widgets": ["alerts"]},
    ]


POLICIES = [
    {"key": "locations.location", "name": "New location", "description": "A new place becomes active only after someone other than its creator approves it.",
     "submit_permission": "locations.location.create", "levels": [("Location approval", "locations.location.approve", 48)]},
    {"key": "locations.branch", "name": "Branch proposal", "description": "Business, location, financial, operational and compliance review of a new branch.",
     "submit_permission": "locations.branch.create", "levels": [("Network approval", "locations.branch.approve", 72), ("Finance review", "finance.budget.approve", 72)]},
    {"key": "locations.launch", "name": "Branch launch", "description": "Readiness evidence reviewed before a branch opens.",
     "submit_permission": "locations.branch.manage", "levels": [("Operations confirmation", "locations.branch.approve", 24)]},
    {"key": "locations.closure", "name": "Branch closure / reopening", "description": "Temporary and permanent closures and reopenings. The requester can't approve.",
     "submit_permission": "locations.branch.manage", "levels": [("Network approval", "locations.branch.approve", 24)]},
    {"key": "locations.change", "name": "Location change", "description": "Address, ownership, coverage, status, relocation and consolidation changes.",
     "submit_permission": "locations.location.edit", "levels": [("Location approval", "locations.location.approve", 48)]},
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import models as m

    for key, name, cat, caps in TYPES:
        m.LocationType.objects.get_or_create(organization=organization, key=key, defaults={"name": name, "category": cat, "default_capabilities": caps})
    m.LocationPolicy.objects.get_or_create(organization=organization, defaults={"evaluation_weights": EVALUATION, "readiness_template": READINESS,
                                                                               "closing_template": CLOSING, "expiry_alert_days": [90, 60, 30, 7]})
    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
    for spec in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "module": "locations", "approval_type": "general", "description": spec["description"],
            "submit_permission": spec["submit_permission"], "requires_amount": False, "currency": organization.base_currency, "amount_unit": "count"})
        if created:
            for i, (name, perm, hours) in enumerate(spec["levels"], start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=name, approver_permission=perm, min_amount=D(0), escalate_after_hours=hours, enforce_limit=False)

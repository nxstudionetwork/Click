"""Inventory starting configuration (idempotent, editable afterwards): units of measure, warehouse types, reason codes,
role templates, approval policies, the Finance shrinkage account and policy values."""

from decimal import Decimal

D = Decimal

UOMS = [("EA", "Each", "count", 0), ("PCS", "Piece", "count", 0), ("PKT", "Packet", "count", 0), ("BOX", "Box", "count", 0), ("CTN", "Carton", "count", 0),
        ("PLT", "Pallet", "count", 0), ("BDL", "Bundle", "count", 0), ("KG", "Kilogram", "weight", 3), ("G", "Gram", "weight", 0),
        ("L", "Litre", "volume", 3), ("ML", "Millilitre", "volume", 0), ("M", "Metre", "length", 2)]

WAREHOUSE_TYPES = [("central", "Central warehouse"), ("regional", "Regional warehouse"), ("fulfillment", "Fulfillment center"),
                   ("distribution", "Distribution center"), ("dark_store", "Dark store"), ("retail", "Retail store"), ("organic", "Organic center"),
                   ("agri", "Agri center"), ("cold", "Cold storage"), ("temporary", "Temporary storage"), ("returns", "Returns center"),
                   ("quarantine", "Quarantine facility"), ("partner", "Partner warehouse"), ("3pl", "Third-party logistics warehouse")]

# code, label, applies to, evidence required
REASONS = [
    ("count_error", "Counting error", ["adjustment", "count"], False), ("damage", "Damage", ["adjustment", "damage", "return"], True),
    ("expiry", "Expiry", ["adjustment", "disposal", "quarantine"], False), ("suspected_loss", "Theft / suspected loss", ["adjustment"], True),
    ("system_correction", "System correction", ["adjustment"], False), ("receiving_error", "Receiving error", ["adjustment"], False),
    ("picking_error", "Picking error", ["adjustment"], False), ("transfer_discrepancy", "Transfer discrepancy", ["adjustment"], False),
    ("opening_balance", "Opening balance", ["adjustment"], False), ("quality_hold", "Quality hold", ["quarantine"], False),
    ("contamination", "Contamination / safety risk", ["quarantine", "disposal"], True), ("recall", "Supplier / regulatory recall", ["quarantine"], True),
    ("customer_return", "Customer return", ["return"], False), ("obsolete", "Obsolete / dead stock", ["disposal"], False),
    ("other_approved", "Other approved reason", ["adjustment", "damage", "quarantine", "disposal", "return"], True),
]

LOCATION_AREAS = [("receiving", "RECV", "Receiving dock"), ("staging", "STAGE", "Packing / staging"), ("dispatch", "DISP", "Dispatch area"),
                  ("quarantine", "QUAR", "Quarantine area"), ("returns", "RET", "Returns area"), ("transit", "TRANSIT", "In transit (virtual)")]


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def _res(*pairs):
    """('receipt', 'view,receive') → codes."""
    out = []
    for res, acts in pairs:
        out += [f"inventory.{res}.{a}" for a in acts.split(",")]
    return out


def roles():
    allp = [(c, "organization") for c in _actions("inventory")]
    view_all = [(c, "organization") for c in _actions("inventory", {"view"})]
    branch = lambda codes: [(c, "branch") for c in codes]  # noqa: E731  warehouse scope = the warehouse's branch / site
    ops_view = _res(("stock", "view"), ("item", "view"), ("warehouse", "view"))
    return [
        {"key": "inventory-director", "name": "Inventory Director", "priority": 44, "audience": "employee",
         "description": "Owns inventory company-wide: policy, warehouses, approvals for large adjustments and write-offs.",
         "grants": allp + [("procurement.order.view", "organization")], "limits": {"inventory": None}, "widgets": ["approvals", "alerts", "insights"]},
        {"key": "inventory-controller", "name": "Inventory Controller", "priority": 46, "audience": "employee",
         "description": "Stock accuracy and control: approves count variances, adjustments and write-offs within limit; reconciles to Finance.",
         "grants": view_all + [(c, "organization") for c in _res(("count", "create,approve"), ("adjustment", "approve"), ("quality", "approve,manage"),
                                                                ("valuation", "view,export"), ("exception", "manage"), ("analytics", "export"),
                                                                ("stock", "export"), ("return", "approve"), ("transfer", "approve"))],
         "limits": {"inventory": D("200000")}, "widgets": ["approvals", "alerts"]},
        {"key": "warehouse-manager", "name": "Warehouse Manager", "priority": 47, "audience": "employee",
         "description": "Runs a warehouse: all operations at their site, approves transfers and small adjustments.",
         "grants": branch([c for c in _actions("inventory") if not c.startswith(("inventory.settings.configure", "inventory.valuation.",
                                                                                 "inventory.partner_stock"))]),
         "limits": {"inventory": D("50000")}, "widgets": ["approvals", "my_work", "alerts"]},
        {"key": "warehouse-supervisor", "name": "Warehouse Supervisor", "priority": 52, "audience": "employee",
         "description": "Supervises shifts: tasks, counts, transfers, quality holds and adjustment requests (no approvals).",
         "grants": branch(ops_view + _res(("receipt", "view,receive,putaway"), ("fulfillment", "view,pick,pack,dispatch"), ("transfer", "view,create,receive"),
                                          ("count", "view,create,count"), ("adjustment", "view,create"), ("quality", "view,manage"), ("return", "view,receive"),
                                          ("stock", "move"), ("exception", "view"))), "widgets": ["my_work", "alerts"]},
        {"key": "receiving-operator", "name": "Receiving Operator", "priority": 60, "audience": "employee",
         "description": "Receives goods, records batches / serials and completes put-away at their site.",
         "grants": branch(ops_view + _res(("receipt", "view,receive,putaway"), ("return", "view,receive"))), "widgets": ["my_work"]},
        {"key": "picker-packer", "name": "Picker / Packer", "priority": 61, "audience": "employee",
         "description": "Picks and packs orders at their site.", "grants": branch(ops_view + _res(("fulfillment", "view,pick,pack"))), "widgets": ["my_work"]},
        {"key": "dispatch-operator", "name": "Dispatch Operator", "priority": 62, "audience": "employee",
         "description": "Verifies packages and confirms dispatch with carrier and tracking.",
         "grants": branch(ops_view + _res(("fulfillment", "view,dispatch"), ("transfer", "view"))), "widgets": ["my_work"]},
        {"key": "stock-auditor", "name": "Stock Auditor", "priority": 63, "audience": "employee",
         "description": "Counts stock (blind counts). Cannot approve variances or adjust stock.",
         "grants": [(c, "organization") for c in ops_view + _res(("count", "view,create,count"))], "widgets": ["my_work"]},
        {"key": "inventory-planner", "name": "Inventory Planner", "priority": 54, "audience": "employee",
         "description": "Reorder levels, safety stock, forecasts and replenishment suggestions; raises purchase requests (approval applies).",
         "grants": view_all + [(c, "organization") for c in _res(("planning", "manage"), ("analytics", "export"))] + [("procurement.request.create", "own")],
         "widgets": ["insights"]},
    ]


POLICIES = [
    {"key": "inventory.adjustment", "name": "Stock adjustment", "approval_type": "inventory", "submit_permission": "inventory.adjustment.create",
     "description": "High-value or high-quantity manual adjustments. Finance joins for large values.",
     "levels": [("Inventory approval", "inventory.adjustment.approve", 0, 24), ("Finance approval", "finance.ledger.approve", 100000, 48)]},
    {"key": "inventory.count", "name": "Count variance", "approval_type": "inventory", "submit_permission": "inventory.count.count",
     "description": "Variances from a stock count are posted only after someone other than the counter approves.",
     "levels": [("Variance approval", "inventory.count.approve", 0, 24), ("Finance approval", "finance.ledger.approve", 100000, 48)]},
    {"key": "inventory.writeoff", "name": "Write-off / disposal", "approval_type": "inventory", "submit_permission": "inventory.quality.manage",
     "description": "Disposal and write-off of damaged, expired or obsolete stock.",
     "levels": [("Inventory approval", "inventory.quality.approve", 0, 24), ("Finance approval", "finance.ledger.approve", 50000, 48)]},
    {"key": "inventory.transfer", "name": "Stock transfer", "approval_type": "inventory", "submit_permission": "inventory.transfer.create",
     "description": "Transfers at or above the policy value.", "levels": [("Transfer approval", "inventory.transfer.approve", 0, 24)]},
    {"key": "inventory.supplier_return", "name": "Return to supplier", "approval_type": "inventory", "submit_permission": "inventory.return.create",
     "description": "Goods going back to a supplier; Finance raises the debit note.", "levels": [("Return approval", "inventory.return.approve", 0, 48)]},
    {"key": "inventory.opening", "name": "Opening inventory", "approval_type": "inventory", "submit_permission": "inventory.adjustment.create",
     "description": "Opening balances are loaded only after inventory and finance review.",
     "levels": [("Inventory approval", "inventory.adjustment.approve", 0, 48), ("Finance review", "finance.ledger.approve", 0, 72)]},
    {"key": "inventory.ownership", "name": "Inventory ownership change", "approval_type": "general", "amount_unit": "count",
     "submit_permission": "inventory.adjustment.create", "requires_amount": False,
     "description": "Consignment / third-party stock changing owner. Never automatic.",
     "levels": [("Inventory approval", "inventory.adjustment.approve", 0, 48), ("Finance approval", "finance.ledger.approve", 0, 72)]},
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RoleApprovalLimit, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import models as m
    from .stock import click_owner, policy

    policy(organization)
    click_owner(organization)
    for code, name, kind, dec in UOMS:
        m.UnitOfMeasure.objects.get_or_create(organization=organization, code=code, defaults={"name": name, "kind": kind, "decimals": dec})
    for code, name in WAREHOUSE_TYPES:
        m.WarehouseType.objects.get_or_create(organization=organization, code=code, defaults={"name": name})
    for code, label, applies, ev in REASONS:
        m.ReasonCode.objects.get_or_create(organization=organization, code=code, defaults={"label": label, "applies_to": applies, "requires_evidence": ev})
    _finance_accounts(organization)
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
            "name": spec["name"], "module": "inventory", "approval_type": spec["approval_type"], "description": spec["description"],
            "submit_permission": spec["submit_permission"], "requires_amount": spec.get("requires_amount", True), "currency": organization.base_currency,
            "amount_unit": spec.get("amount_unit", "currency")})
        if created:
            for i, (name, perm, min_amount, hours) in enumerate(spec["levels"], start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=name, approver_permission=perm, min_amount=D(min_amount), escalate_after_hours=hours,
                                             enforce_limit=spec["approval_type"] != "general" and perm.startswith("inventory."))


def _finance_accounts(organization):
    """Shrinkage / damage / expiry losses need their own account so they are visible in the P&L (not buried in COGS)."""
    from apps.finance import ledger
    from apps.finance.models import Account

    try:
        entity = ledger.default_entity(organization)
    except Exception:  # Finance not set up for this organization yet
        return
    if Account.objects.filter(entity=entity, system_key="inventory_loss").exists():
        return
    parent = Account.objects.filter(entity=entity, code="5000").first()
    Account.objects.get_or_create(entity=entity, code="5450", defaults={
        "name": "Inventory shrinkage, damage, expiry & write-offs", "type": "cost_of_revenue", "parent": parent, "system_key": "inventory_loss",
        "description": "Click-owned stock only. Partner and consignment stock never posts here."})

"""Supply Chain starting configuration (idempotent, editable afterwards): transport modes, service levels, roles,
approval policies, the Finance freight account and policy values."""

from decimal import Decimal

D = Decimal

MODES = [("bike", "Bike / two-wheeler", 20), ("three_wheeler", "Three-wheeler", 300), ("van", "Van", 1000), ("truck", "Truck", 9000),
         ("rail", "Rail", None), ("air", "Air", None), ("sea", "Sea", None), ("partner", "Partner logistics", None)]

SERVICE_LEVELS = [("SAME_DAY", "Same day", "outbound", 2, 8, ["otp"]), ("STANDARD", "Standard (48 h)", "outbound", 6, 48, []),
                  ("INBOUND_STD", "Supplier inbound", "inbound", 24, 120, []), ("TRANSFER_STD", "Inter-warehouse transfer", "transfer", 12, 72, []),
                  ("RETURN_STD", "Return pickup", "return", 24, 96, [])]

SERIES = {"node": "NODE-", "carrier": "CAR-", "shipment": "SHP-", "route": "RTE-", "asn": "ASN-", "scx": "SCX-", "risk": "RISK-", "plan": "PLN-",
          "scenario": "SCN-"}


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def _res(*pairs):
    out = []
    for res, acts in pairs:
        out += [f"supply_chain.{res}.{a}" for a in acts.split(",")]
    return out


def roles():
    allp = [(c, "organization") for c in _actions("supply_chain")]
    view = [(c, "organization") for c in _actions("supply_chain", {"view"})]
    branch = lambda codes: [(c, "branch") for c in codes]  # noqa: E731
    ops_view = _res(("overview", "view"), ("shipment", "view"), ("delivery", "view"), ("carrier", "view"), ("route", "view"), ("exception", "view"))
    return [
        {"key": "supply-chain-director", "name": "Supply Chain Director", "priority": 43, "audience": "employee",
         "description": "Owns the supply network: policy, carriers, service levels, risk and logistics cost approvals.",
         "grants": allp + [("inventory.stock.view", "organization"), ("procurement.order.view", "organization")], "limits": {"logistics": None},
         "widgets": ["approvals", "alerts", "insights"]},
        {"key": "supply-chain-manager", "name": "Supply Chain Manager", "priority": 45, "audience": "employee",
         "description": "Runs planning, inbound, outbound and the control tower; approves reattempt costs within limit.",
         "grants": [c for c in allp if not c[0].startswith("supply_chain.settings.configure")] + [("inventory.stock.view", "organization"),
                                                                                                ("procurement.order.view", "organization")],
         "limits": {"logistics": D("50000")}, "widgets": ["approvals", "alerts"]},
        {"key": "supply-planner", "name": "Supply Planner", "priority": 53, "audience": "employee",
         "description": "Demand and supply plans, replenishment and scenarios. Raises purchase requests / transfers (approvals apply).",
         "grants": view + [(c, "organization") for c in _res(("plan", "manage"), ("risk", "manage"), ("analytics", "export"))]
         + [("inventory.stock.view", "organization"), ("inventory.planning.manage", "organization"), ("procurement.request.create", "own")],
         "widgets": ["insights"]},
        {"key": "logistics-manager", "name": "Logistics Manager", "priority": 48, "audience": "employee",
         "description": "Carriers, rate cards, routes, shipments and logistics cost for their region.",
         "grants": branch(ops_view + _res(("shipment", "create,edit,dispatch,cancel,export"), ("tracking", "view,update"), ("delivery", "assign,confirm"),
                                          ("carrier", "manage"), ("route", "plan,assign"), ("cost", "view,manage"), ("exception", "manage"), ("inbound", "view,manage"),
                                          ("returns", "view,manage"), ("analytics", "view"))),
         "limits": {"logistics": D("20000")}, "widgets": ["alerts", "my_work"]},
        {"key": "dispatcher", "name": "Dispatcher", "priority": 58, "audience": "employee",
         "description": "Assigns pickups and deliveries, plans the day's routes and follows up exceptions at their site.",
         "grants": branch(ops_view + _res(("shipment", "create,dispatch"), ("tracking", "view,update"), ("delivery", "assign"), ("route", "plan,assign"),
                                          ("exception", "manage"), ("inbound", "view"))), "widgets": ["my_work", "alerts"]},
        {"key": "delivery-operator", "name": "Delivery Operator", "priority": 64, "audience": "employee",
         "description": "Mobile delivery work: pickup, status, proof of delivery, failed delivery and damage reports.",
         "grants": branch(_res(("shipment", "view"), ("tracking", "view,update"), ("delivery", "view,confirm"))), "widgets": ["my_work"]},
        {"key": "returns-manager", "name": "Returns Manager", "priority": 59, "audience": "employee",
         "description": "Reverse logistics: return pickups, returns in transit and their receipt.",
         "grants": branch(ops_view + _res(("returns", "view,manage"), ("shipment", "create"), ("tracking", "update"))), "widgets": ["my_work"]},
        {"key": "supply-chain-analyst", "name": "Supply Chain Analyst", "priority": 66, "audience": "employee",
         "description": "Read-only analytics, KPIs and reports.", "grants": view + [("supply_chain.analytics.export", "organization")], "widgets": ["insights"]},
    ]


POLICIES = [
    {"key": "supply_chain.carrier", "name": "Carrier activation", "approval_type": "general", "amount_unit": "count", "requires_amount": False,
     "submit_permission": "supply_chain.carrier.manage", "description": "A new carrier is checked (documents, insurance, rates) before shipments can use it.",
     "levels": [("Logistics approval", "supply_chain.carrier.configure", 0, 72)]},
    {"key": "supply_chain.reattempt", "name": "Reattempt / extra delivery cost", "approval_type": "logistics", "submit_permission": "supply_chain.delivery.assign",
     "description": "Extra cost for a reattempt or expedited delivery above the policy value.",
     "levels": [("Logistics approval", "supply_chain.cost.approve", 0, 12)]},
    {"key": "supply_chain.freight", "name": "Freight invoice to Finance", "approval_type": "logistics", "submit_permission": "supply_chain.cost.manage",
     "description": "A carrier invoice checked against shipments before it becomes a vendor bill in Finance.",
     "levels": [("Logistics review", "supply_chain.cost.approve", 0, 48)]},
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RoleApprovalLimit, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import models as m

    m.ScPolicy.objects.get_or_create(organization=organization)
    for code, name, cap in MODES:
        m.TransportMode.objects.get_or_create(organization=organization, code=code, defaults={"name": name, "max_weight_kg": cap})
    for code, name, direction, pickup, hours, proof in SERVICE_LEVELS:
        m.ServiceLevel.objects.get_or_create(organization=organization, code=code, defaults={"name": name, "direction": direction, "pickup_hours": pickup,
                                                                                             "delivery_hours": hours, "proof_required": proof})
    _freight_account(organization)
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
            "name": spec["name"], "module": "supply_chain", "approval_type": spec["approval_type"], "description": spec["description"],
            "submit_permission": spec["submit_permission"], "requires_amount": spec.get("requires_amount", True), "currency": organization.base_currency,
            "amount_unit": spec.get("amount_unit", "currency")})
        if created:
            for i, (name, perm, min_amount, hours) in enumerate(spec["levels"], start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=name, approver_permission=perm, min_amount=D(min_amount), escalate_after_hours=hours,
                                             enforce_limit=spec["approval_type"] != "general")


def _freight_account(organization):
    from apps.finance import ledger
    from apps.finance.models import Account

    try:
        entity = ledger.default_entity(organization)
    except Exception:
        return
    if Account.objects.filter(entity=entity, system_key="freight").exists():
        return
    parent = Account.objects.filter(entity=entity, code="6000").first()
    Account.objects.get_or_create(entity=entity, code="6450", defaults={"name": "Freight, delivery & logistics", "type": "expense", "parent": parent,
                                                                        "system_key": "freight", "description": "Carrier, freight and delivery charges Click pays."})

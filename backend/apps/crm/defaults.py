"""Customer / CRM starting configuration: policy thresholds, roles (unmasked contact details and merge approval are
separate duties) and the merge approval policy."""

from decimal import Decimal

D = Decimal
SERIES = {"privacy_request": "PRV-"}


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    allp = [(c, "organization") for c in _actions("crm")]
    view = [(c, "organization") for c in _actions("crm", {"view"}) if c not in ("crm.contact_info.view", "crm.note_confidential.view")]  # sensitive: granted explicitly
    res = lambda *pairs: [(f"crm.{r}.{a}", "organization") for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "crm-director", "name": "Customer / CRM Director", "priority": 40, "audience": "employee",
         "description": "Owns customer relationships, lifecycle rules, segments, retention and data quality; approves merges.", "grants": allp, "widgets": ["alerts"]},
        {"key": "crm-manager", "name": "CRM Manager", "priority": 50, "audience": "employee",
         "description": "Customer 360, segments, retention, feedback and duplicates (requests merges, does not approve them). Contact details masked.",
         "grants": view + res(("customer", "edit"), ("account", "edit"), ("activity", "create"), ("segment", "manage"), ("retention", "manage"), ("feedback", "manage"),
                              ("quality", "manage"), ("success", "manage"), ("consent", "manage")), "widgets": ["my_work"]},
        {"key": "customer-success-manager", "name": "Customer Success Manager", "priority": 55, "audience": "employee",
         "description": "Business accounts, account plans, interactions, feedback and renewals.",
         "grants": res(("customer", "view"), ("account", "view,edit"), ("activity", "view,create"), ("success", "view,manage"), ("feedback", "view,manage"),
                       ("retention", "view,manage")), "widgets": ["my_work"]},
        {"key": "privacy-officer", "name": "Privacy Officer", "priority": 45, "audience": "employee",
         "description": "Consent records and data-subject requests; may see unmasked contact details (every reveal is recorded).",
         "grants": res(("customer", "view"), ("contact_info", "view"), ("note_confidential", "view"), ("activity", "view,create"), ("consent", "view,manage"),
                       ("quality", "view")), "widgets": ["alerts"]},
        {"key": "crm-analyst", "name": "CRM Analyst", "priority": 58, "audience": "employee",
         "description": "Analytics and segments (read) and exports with masked contacts.", "grants": view + res(("analytics", "export"), ("customer", "export")),
         "widgets": []},
    ]


POLICIES = [
    {"key": "crm.merge", "name": "Customer merge", "approval_type": "general", "submit_permission": "crm.quality.manage",
     "description": "Links two customer profiles that are the same person. Identities, orders and payments are not changed; the requester does not approve.",
     "levels": [("Data quality approval", "crm.quality.approve", 0, 48)]},
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import models as m

    m.CrmPolicy.objects.get_or_create(organization=organization)
    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
    for spec in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "module": "crm", "approval_type": spec["approval_type"], "description": spec["description"],
            "submit_permission": spec["submit_permission"], "requires_amount": False, "currency": organization.base_currency, "amount_unit": "count"})
        if created:
            for i, (name, perm, min_amount, hours) in enumerate(spec["levels"], start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=name, approver_permission=perm, min_amount=D(min_amount), escalate_after_hours=hours,
                                             enforce_limit=False)

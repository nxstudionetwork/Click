"""Administration starting configuration (idempotent, editable afterwards): administrator roles that separate making
configuration changes from approving them, and approval policies for configuration changes and customization. The System
Administrator role (access.defaults) already holds every `system.*` permission."""

from decimal import Decimal


def roles():
    res = lambda *pairs: [(f"system.{r}.{a}", "organization") for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "config-admin", "name": "Configuration Administrator", "priority": 9, "audience": "employee", "requires_mfa": True,
         "description": "Requests configuration changes and imports, manages feature flags, customization, maintenance and jobs. Can't approve changes — "
                        "that's the Change Approver.",
         "grants": res(("settings", "view,configure"), ("flag", "view,manage"), ("module", "view"), ("customization", "view,manage"),
                       ("maintenance", "view,manage"), ("job", "view,run"), ("health", "view"), ("diagnostics", "view"), ("credential", "view"),
                       ("configuration", "export,import")),
         "widgets": ["system_status", "alerts", "my_work"]},
        {"key": "change-approver", "name": "Change Approver", "priority": 11, "audience": "employee", "requires_mfa": True,
         "description": "Reviews and approves medium and high-risk configuration changes, module changes, imports and custom fields — never "
                        "their own.",
         "grants": res(("settings", "view,approve"), ("customization", "view,approve"), ("flag", "view"), ("module", "view"), ("health", "view"),
                       ("configuration", "export")),
         "widgets": ["approvals", "system_status"]},
        {"key": "data-admin", "name": "Data Administrator", "priority": 12, "audience": "employee", "requires_mfa": True,
         "description": "Master data structure: custom fields, picklists and form layouts; configuration export and drift.",
         "grants": res(("customization", "view,manage"), ("settings", "view"), ("configuration", "export")),
         "widgets": ["my_work"]},
        {"key": "platform-operator", "name": "Platform Operator", "priority": 13, "audience": "employee", "requires_mfa": True,
         "description": "Keeps the platform running: health, diagnostics, jobs and queues, maintenance windows and certificate expiry.",
         "grants": res(("health", "view"), ("diagnostics", "view"), ("job", "view,run"), ("maintenance", "view,manage"), ("credential", "view,manage"),
                       ("settings", "view")),
         "widgets": ["system_status", "alerts"]},
    ]


POLICIES = [
    ("sysadmin.change", "Configuration change", "system.settings.configure", [("Change approver", "system.settings.approve")], 24),
    ("sysadmin.customization", "Custom field", "system.customization.manage", [("Customization approver", "system.customization.approve")], 48),
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "requires_mfa": spec.get("requires_mfa", False), "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
    for key, pname, submit, levels, hours in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=key, defaults={
            "name": pname, "module": "system", "approval_type": "general", "description": pname, "submit_permission": submit,
            "requires_amount": False, "currency": organization.base_currency, "amount_unit": "currency"})
        if created:
            for i, (lname, perm) in enumerate(levels, start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=lname, approver_permission=perm, min_amount=Decimal(0), escalate_after_hours=hours,
                                             enforce_limit=False)

"""Integrations starting configuration (idempotent, editable afterwards): roles that separate configuring integrations from
approving them and from operating them day to day, approval policies for activation / access / destinations and for
replaying financial events, and the event and API catalogs. The System Administrator holds every `integrations.*`
permission (access.defaults)."""

from decimal import Decimal


def roles():
    res = lambda *pairs: [(f"integrations.{r}.{a}", "organization") for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "integration-admin", "name": "Integration Administrator", "priority": 14, "audience": "employee", "requires_mfa": True,
         "description": "Sets up connections, integrations, API clients, event types, webhooks and mappings, and runs syncs. Can't approve "
                        "activations — that's the Integration Approver.",
         "grants": res(("integration", "view,configure"), ("connection", "view,manage"), ("api", "view,manage"), ("event", "view,manage,replay"),
                       ("webhook", "view,manage"), ("sync", "view,run,manage"), ("monitor", "view")),
         "widgets": ["alerts", "my_work"]},
        {"key": "integration-approver", "name": "Integration Approver", "priority": 15, "audience": "employee", "requires_mfa": True,
         "description": "Approves production activations, partner and external API access, new webhook destinations and replays of financial "
                        "events — never their own requests.",
         "grants": res(("integration", "view,approve"), ("connection", "view"), ("api", "view"), ("event", "view"), ("webhook", "view"), ("sync", "view"),
                       ("monitor", "view")),
         "widgets": ["approvals", "alerts"]},
        {"key": "integration-operator", "name": "Integration Operator", "priority": 16, "audience": "employee", "requires_mfa": True,
         "description": "Keeps integrations running: monitoring and logs, connection tests, retries and replays, the dead-letter queue, sync runs "
                        "and conflicts.",
         "grants": res(("integration", "view"), ("connection", "view,manage"), ("event", "view,replay"), ("webhook", "view"), ("sync", "view,run,manage"),
                       ("monitor", "view"), ("api", "view")),
         "widgets": ["alerts", "my_work"]},
    ]


POLICIES = [
    ("integrations.change", "Integration activation & access", "integrations.integration.configure",
     [("Integration approver", "integrations.integration.approve")], 24),
    ("integrations.replay", "Financial event replay", "integrations.event.replay", [("Integration approver", "integrations.integration.approve")], 8),
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RolePermission
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from .core import install_catalog

    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "requires_mfa": spec.get("requires_mfa", False), "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
    for key, pname, submit, levels, hours in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=key, defaults={
            "name": pname, "module": "integrations", "approval_type": "general", "description": pname, "submit_permission": submit,
            "requires_amount": False, "currency": organization.base_currency, "amount_unit": "currency"})
        if created:
            for i, (lname, perm) in enumerate(levels, start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=lname, approver_permission=perm, min_amount=Decimal(0), escalate_after_hours=hours,
                                             enforce_limit=False)
    install_catalog(organization)

"""Communications starting configuration (idempotent, editable afterwards): roles that separate everyday messaging,
communications management, approval and delivery administration; everyday permissions for every employee; approval
policies for announcements, broadcasts, templates and correspondence; channel providers (only in-app is active until an
administrator connects the others) and starter templates as drafts."""

from decimal import Decimal

D = Decimal

# Everyone who works here can message, use team channels and organize meetings.
EVERYDAY = [("communications.message.create", "organization"), ("communications.channel.view", "organization"),
            ("communications.meeting.view", "own"), ("communications.meeting.create", "own")]


def _actions(module, actions=None):
    from apps.access import registry

    return [c for c, (m, r, a) in registry.PERMISSIONS.items() if m.key == module and (actions is None or a in actions)]


def roles():
    res = lambda scope, *pairs: [(f"communications.{r}.{a}", scope) for r, acts in pairs for a in acts.split(",")]  # noqa: E731
    return [
        {"key": "comms-admin", "name": "Communications Administrator", "priority": 29, "audience": "employee",
         "description": "Channels and providers, delivery health, settings, moderation and conversation administration. Sees delivery data, not "
                        "message content — content review is a separate, audited permission.",
         "grants": res("organization", ("channel", "view,configure"), ("delivery", "view"), ("message", "create,moderate"), ("settings", "view,configure"),
                       ("template", "view"), ("broadcast", "view"), ("announcement", "view"), ("meeting", "view")), "widgets": ["alerts", "system_status"]},
        {"key": "comms-manager", "name": "Internal Communications Manager", "priority": 44, "audience": "employee",
         "description": "Drafts announcements, broadcasts, templates and correspondence and approves other people's. Can't approve their own.",
         "grants": res("organization", ("announcement", "view,create,edit,approve"), ("broadcast", "view,create,approve,send"),
                       ("template", "view,create,approve"), ("correspondence", "view,create,approve"), ("channel", "view"), ("message", "create"),
                       ("meeting", "view,create"), ("delivery", "view"), ("settings", "view")), "widgets": ["approvals", "announcements", "my_work"]},
        {"key": "emergency-communicator", "name": "Emergency Communicator", "priority": 8, "audience": "employee", "requires_mfa": True,
         "description": "Sends emergency communication immediately, with a recorded reason, overriding ordinary preferences. Every use is audited.",
         "grants": res("organization", ("emergency", "send"), ("announcement", "view,create")), "widgets": ["alerts"]},
        {"key": "correspondence-officer", "name": "Correspondence Officer", "priority": 72, "audience": "employee",
         "description": "Prepares formal letters and notices and tracks responses; sending needs approval.",
         "grants": res("organization", ("correspondence", "view,create"), ("template", "view")), "widgets": ["my_work"]},
    ]


POLICIES = [
    ("comms.announcement", "Announcement publishing", "communications.announcement.create", [("Communications approver", "communications.announcement.approve")], 24),
    ("comms.broadcast", "Bulk communication", "communications.broadcast.create", [("Broadcast approver", "communications.broadcast.approve")], 24),
    ("comms.template", "Communication template", "communications.template.create", [("Template approver", "communications.template.approve")], 72),
    ("comms.correspondence", "Formal correspondence", "communications.correspondence.create",
     [("Correspondence approver", "communications.correspondence.approve")], 48),
]

TEMPLATES = [
    ("Welcome to Click", "welcome", "in_app", "Welcome, {{employee_name}}", "Welcome to {{organization}}, {{employee_name}}! Your manager will reach out "
                                                                          "about your first week. Questions? Reply here."),
    ("Meeting invitation", "meeting_invitation", "email", "Invitation: {{meeting_title}}", "Hi {{employee_name}}, you're invited to {{meeting_title}} on "
                                                                                           "{{meeting_time}} at {{location}}. {{link}}"),
    ("Policy update", "policy_announcement", "in_app", "Updated policy: {{policy}}", "{{policy}} has been updated. Please read it and acknowledge by "
                                                                                     "{{due_date}}: {{link}}"),
    ("Emergency notice", "emergency", "sms", "", "{{organization}} EMERGENCY: {{message}} Follow instructions from your manager. {{link}}"),
    ("Supplier communication", "supplier", "email", "{{organization}}: {{message}}", "Dear {{partner_name}},\n\n{{message}}\n\nRegards,\n{{sender}}"),
]


def install(organization) -> None:
    from apps.access.defaults import expand
    from apps.access.models import Permission, Role, RolePermission
    from apps.finance import ledger
    from apps.workflows.models import ApprovalLevel, ApprovalPolicy

    from . import core
    from . import models as m

    core.settings_for(organization)
    core.seed_providers(organization)
    perms = {p.code: p for p in Permission.objects.all()}
    for spec in roles():
        role, _ = Role.objects.update_or_create(organization=organization, key=spec["key"], defaults={
            "name": spec["name"], "description": spec["description"], "priority": spec["priority"], "audience": spec["audience"],
            "requires_mfa": spec.get("requires_mfa", False), "home_widgets": spec.get("widgets", []), "is_system": True, "is_active": True})
        role.grants.all().delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=perms[c], scope=s) for c, s in expand(spec["grants"]) if c in perms])
    employee = Role.objects.filter(organization=organization, key="employee").first()
    if employee is not None:
        for c, s in EVERYDAY:
            if c in perms:
                RolePermission.objects.get_or_create(role=employee, permission=perms[c], defaults={"scope": s})
    for key, pname, submit, levels, hours in POLICIES:
        pol, created = ApprovalPolicy.objects.get_or_create(organization=organization, key=key, defaults={
            "name": pname, "module": "communications", "approval_type": "general", "description": pname, "submit_permission": submit,
            "requires_amount": False, "currency": organization.base_currency, "amount_unit": "currency"})
        if created:
            for i, (lname, perm) in enumerate(levels, start=1):
                ApprovalLevel.objects.create(policy=pol, sequence=i, name=lname, approver_permission=perm, min_amount=D(0), escalate_after_hours=hours,
                                             enforce_limit=False)
    for name, purpose, channel, subject, body in TEMPLATES:
        if not m.CommTemplate.objects.filter(organization=organization, name=name).exists():
            t = m.CommTemplate(organization=organization, number=ledger.next_number(organization, "comms_tpl"), name=name, purpose=purpose, channel=channel,
                               subject=subject, body=body, status="draft")
            core.tpl_validate(t)
            t.save()

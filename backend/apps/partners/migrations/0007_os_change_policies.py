from django.db import migrations


def install_policies(apps, schema_editor):
    from apps.partners.os_link import install

    for org in apps.get_model("organization", "Organization").objects.all():
        install(org, apps.get_model("workflows", "ApprovalPolicy"), apps.get_model("workflows", "ApprovalLevel"))


class Migration(migrations.Migration):
    dependencies = [
        ("partners", "0006_account_changes_payouts_settings"),
        ("organization", "0001_initial"),
        ("workflows", "0003_alter_approvalcomment_kind"),
    ]

    operations = [migrations.RunPython(install_policies, migrations.RunPython.noop)]

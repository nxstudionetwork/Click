"""Store every phone in E.164 so phone sign-in finds the existing account (see apps.users.phone_cleanup)."""

from django.db import migrations


def forwards(apps, schema_editor):
    from apps.users.phone_cleanup import normalize_existing_phones

    normalize_existing_phones(apps.get_model("users", "User"), apps.get_model("identity", "ExternalIdentity"),
                              apps.get_model("partners", "PartnerMembership"))


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0003_user_email_optional"),
        ("identity", "0004_otpchallenge_channel"),
        ("partners", "0007_os_change_policies"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]

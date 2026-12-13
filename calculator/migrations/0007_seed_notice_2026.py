"""Krijon rreshtin e afateve të njoftimit dhe vjetërsisë për 2026 (Kodi i Punës)."""
from django.db import migrations


def seed(apps, schema_editor):
    # Vlerat default të modelit janë rregullat e Kodit të Punës në fuqi në 2026.
    apps.get_model("calculator", "NoticeYear").objects.get_or_create(year=2026)


def unseed(apps, schema_editor):
    apps.get_model("calculator", "NoticeYear").objects.filter(year=2026).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("calculator", "0006_noticeyear"),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]

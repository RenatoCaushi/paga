"""Krijon rreshtin e normave të punës për 2026 (Kodi i Punës, VKM 776/2025)."""
from django.db import migrations


def seed(apps, schema_editor):
    # Vlerat default të modelit janë normat e 2026.
    apps.get_model("calculator", "LaborYear").objects.get_or_create(year=2026)


def unseed(apps, schema_editor):
    apps.get_model("calculator", "LaborYear").objects.filter(year=2026).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("calculator", "0004_laboryear"),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]

"""Krijon rreshtin e normave për 2026 (Ligji 29/2023, nenet 22 dhe 24)."""
from django.db import migrations


def seed(apps, schema_editor):
    TaxYear = apps.get_model("calculator", "TaxYear")
    # Vlerat default të modelit janë normat e 2026.
    TaxYear.objects.get_or_create(year=2026)


def unseed(apps, schema_editor):
    apps.get_model("calculator", "TaxYear").objects.filter(year=2026).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("calculator", "0001_taxyear"),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]

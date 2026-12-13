"""Krijon rreshtin e lejes së lindjes për 2026 (Ligji 7703/1993, nenet 27 dhe 29)."""
from django.db import migrations


def seed(apps, schema_editor):
    # Vlerat default të modelit janë rregullat në fuqi në 2026.
    apps.get_model("calculator", "MaternityYear").objects.get_or_create(year=2026)


def unseed(apps, schema_editor):
    apps.get_model("calculator", "MaternityYear").objects.filter(year=2026).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("calculator", "0008_maternityyear"),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]

"""Rregullat e të vetëpunësuarit për 2026 (vlerat default) dhe 2027.

2027: pragu i regjistrimit në TVSH 5 000 000 lekë (VKM nr. 822, datë 28.10.2026) dhe norma standarde
21% (paketa fiskale 2027, miratuar nga Kuvendi; kontrollo botimin në Fletoren Zyrtare).
"""
from decimal import Decimal

from django.db import migrations


def seed(apps, schema_editor):
    SelfEmployedYear = apps.get_model("calculator", "SelfEmployedYear")
    SelfEmployedYear.objects.get_or_create(year=2026)
    SelfEmployedYear.objects.get_or_create(
        year=2027, defaults={"vat_threshold": 5_000_000, "vat_rate": Decimal("0.21")})


def unseed(apps, schema_editor):
    apps.get_model("calculator", "SelfEmployedYear").objects.filter(year__in=[2026, 2027]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("calculator", "0012_selfemployedyear"),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]

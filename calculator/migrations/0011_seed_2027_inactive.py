"""Shton normat 2027 si JOAKTIVE (paketa fiskale e miratuar nga Kuvendi më 26–27.11.2026,
ende e pabotuar në Fletoren Zyrtare). Aktivizohet në admin pas botimit.

Fashat mbi bazën mujore të tatueshme (bruto − 30 000):
    13% deri në 270 000  (= 300 000 bruto)
    23% deri në 670 000  (= 700 000 bruto; baza vjetore 8 040 000)
    30% mbi 670 000
Kontroll: 700 000 bruto -> 127 100 lekë tatim, si në relacionin e ligjit.
Vlerat e tjera (paga minimale, sigurimet, zbritjet) kopjohen nga 2026; përditësoji nëse ndryshojnë.
"""
from decimal import Decimal

from django.db import migrations

BANDS_2027 = [(0, 270_000, Decimal("0.13")), (270_000, 670_000, Decimal("0.23")), (670_000, None, Decimal("0.30"))]
COPIED = ["min_wage", "social_cap", "social_employee", "social_employer", "health_employee",
          "health_employer", "tax_free_up_to", "mid_band_up_to", "deduction_mid", "deduction_high"]


def seed(apps, schema_editor):
    TaxYear = apps.get_model("calculator", "TaxYear")
    TaxBand = apps.get_model("calculator", "TaxBand")
    base = TaxYear.objects.filter(year=2026).first()
    ty, created = TaxYear.objects.get_or_create(year=2027, defaults={
        "is_active": False,
        "announcement": "13% deri në 300 000 lekë bruto në muaj, 23% nga 300 000 deri në 700 000 dhe 30% mbi 700 000. "
                        "Pagat deri në 50 000 lekë mbeten pa tatim. Ndryshimi është miratuar nga Kuvendi; "
                        "llogaritësi kalon te normat e reja pasi ligji të botohet në Fletoren Zyrtare.",
        "source_url": "https://alprofitconsult.al/projektligjet-e-paketes-fiskale-2027/",
        **({f: getattr(base, f) for f in COPIED} if base else {}),
    })
    if created:
        for lo, hi, rate in BANDS_2027:
            TaxBand.objects.create(tax_year=ty, from_base=lo, to_base=hi, rate=rate)


def unseed(apps, schema_editor):
    apps.get_model("calculator", "TaxYear").objects.filter(year=2027, is_active=False).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("calculator", "0010_taxbands"),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]

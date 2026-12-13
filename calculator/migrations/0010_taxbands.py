"""Fashat tatimore bëhen listë (TaxBand) në vend të dy normave fikse; TaxYear merr is_active.

Rendi: shtohen fushat e reja -> kopjohen 13%/23% e çdo viti në fasha -> hiqen fushat e vjetra.
"""
import django.db.models.deletion
from django.db import migrations, models


def copy_brackets_to_bands(apps, schema_editor):
    TaxYear = apps.get_model("calculator", "TaxYear")
    TaxBand = apps.get_model("calculator", "TaxBand")
    for ty in TaxYear.objects.all():
        TaxBand.objects.create(tax_year=ty, from_base=0, to_base=ty.bracket_limit, rate=ty.tax_rate_1)
        TaxBand.objects.create(tax_year=ty, from_base=ty.bracket_limit, to_base=None, rate=ty.tax_rate_2)
        ty.is_active = True
        ty.active_since = ty.created_at
        ty.save(update_fields=["is_active", "active_since"])


def copy_bands_to_brackets(apps, schema_editor):
    """Kthim prapa: merren dy fashat e para (modeli i vjetër njihte vetëm dy norma)."""
    TaxYear = apps.get_model("calculator", "TaxYear")
    for ty in TaxYear.objects.all():
        bands = list(ty.bands.order_by("from_base"))
        if len(bands) >= 2:
            ty.bracket_limit, ty.tax_rate_1, ty.tax_rate_2 = bands[0].to_base, bands[0].rate, bands[1].rate
            ty.save(update_fields=["bracket_limit", "tax_rate_1", "tax_rate_2"])


class Migration(migrations.Migration):

    dependencies = [
        ('calculator', '0009_seed_maternity_2026'),
    ]

    operations = [
        migrations.AddField(
            model_name='taxyear',
            name='active_since',
            field=models.DateTimeField(blank=True, editable=False, null=True, verbose_name='Aktiv që nga'),
        ),
        migrations.AddField(
            model_name='taxyear',
            name='announcement',
            field=models.TextField(blank=True, help_text='Shfaqet në dhjetor të vitit paraardhës, p.sh. si ndryshojnë fashat.', verbose_name='Njoftimi në faqe (dhjetor)'),
        ),
        migrations.AddField(
            model_name='taxyear',
            name='is_active',
            field=models.BooleanField(default=True, help_text='Aktivizoje vetëm kur ligji është botuar në Fletoren Zyrtare. Viti joaktiv nuk përdoret në llogaritje.', verbose_name='Aktiv'),
        ),
        migrations.AddField(
            model_name='taxyear',
            name='source_url',
            field=models.URLField(blank=True, verbose_name='Burimi i njoftimit'),
        ),
        migrations.CreateModel(
            name='TaxBand',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('from_base', models.PositiveIntegerField(verbose_name='Nga baza mujore (lekë)')),
                ('to_base', models.PositiveIntegerField(blank=True, help_text='Bosh për fashën e fundit (pa kufi).', null=True, verbose_name='Deri në bazën mujore (lekë)')),
                ('rate', models.DecimalField(decimal_places=4, help_text='Si thyesë: 0.13 = 13%.', max_digits=5, verbose_name='Norma')),
                ('tax_year', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='bands', to='calculator.taxyear')),
            ],
            options={
                'verbose_name': 'Fashë tatimore',
                'verbose_name_plural': 'Fashat tatimore (mbi bazën mujore të tatueshme)',
                'ordering': ['from_base'],
            },
        ),
        migrations.RunPython(copy_brackets_to_bands, copy_bands_to_brackets),
        migrations.RemoveField(
            model_name='taxyear',
            name='bracket_limit',
        ),
        migrations.RemoveField(
            model_name='taxyear',
            name='tax_rate_1',
        ),
        migrations.RemoveField(
            model_name='taxyear',
            name='tax_rate_2',
        ),
    ]

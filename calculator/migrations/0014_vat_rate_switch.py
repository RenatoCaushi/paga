"""Çelës aktivizimi për normën e TVSH; norma 21% e 2027 mbetet joaktive deri në botimin në Fletoren Zyrtare.
Pragu 5 000 000 i 2027 mbetet automatik (VKM 822/2026, i botuar)."""
from django.db import migrations, models


def deactivate_2027_rate(apps, schema_editor):
    apps.get_model("calculator", "SelfEmployedYear").objects.filter(year=2027).update(vat_rate_is_active=False)


def reactivate(apps, schema_editor):
    apps.get_model("calculator", "SelfEmployedYear").objects.filter(year=2027).update(vat_rate_is_active=True)


class Migration(migrations.Migration):

    dependencies = [
        ('calculator', '0013_seed_self_employed'),
    ]

    operations = [
        migrations.AddField(
            model_name='selfemployedyear',
            name='vat_rate_is_active',
            field=models.BooleanField(default=True, help_text="Aktivizoje vetëm kur ligji është botuar në Fletoren Zyrtare. Deri atëherë përdoret norma e vitit të fundit aktiv dhe kjo shfaqet si 'pritet'.", verbose_name='Norma e TVSH aktive'),
        ),
        migrations.RunPython(deactivate_2027_rate, reactivate),
    ]

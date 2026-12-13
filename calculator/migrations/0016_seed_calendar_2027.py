"""Festat zyrtare 2027 (Banka e Shqipërisë, "Kalendari i festave zyrtare për vitin 2027"; Ligji 7651/1992,
i ndryshuar) dhe afatet tatimore 2027 (Ligji 29/2023). Bajramet janë data paraprake (kalendari hënor)."""
from datetime import date

from django.db import migrations

BOA_2027 = "https://www.bankofalbania.org/Shtypi/Kalendari_i_festave_zyrtare_per_vitin_2027/"

HOLIDAYS_2027 = [
    (date(2027, 1, 1), "Viti i Ri", False),
    (date(2027, 1, 2), "Viti i Ri", False),
    (date(2027, 3, 9), "Dita e Bajramit të Madh", True),
    (date(2027, 3, 14), "Dita e Verës", False),
    (date(2027, 3, 22), "Dita e Nevruzit", False),
    (date(2027, 3, 28), "Pashkët Katolike", False),
    (date(2027, 5, 1), "Dita Ndërkombëtare e Punonjësve", False),
    (date(2027, 5, 2), "Pashkët Ortodokse", False),
    (date(2027, 5, 16), "Dita e Kurban Bajramit", True),
    (date(2027, 9, 5), "Dita e Shenjtërimit të Shenjt Terezës", False),
    (date(2027, 11, 22), "Dita e Alfabetit", False),
    (date(2027, 11, 28), "Dita e Flamurit dhe e Pavarësisë", False),
    (date(2027, 11, 29), "Dita e Çlirimit", False),
    (date(2027, 12, 8), "Dita Kombëtare e Rinisë", False),
    (date(2027, 12, 25), "Krishtlindjet", False),
]

DEADLINES_2027 = [
    ("Çdo muaj, deri më 20",
     "Listëpagesa: deklarimi dhe pagesa e tatimit mbi pagat dhe e sigurimeve për muajin e kaluar "
     "(punëdhënësit dhe të vetëpunësuarit e regjistruar në TVSH)", "Ligji 29/2023, neni 65"),
    ("20 prill, 20 korrik, 20 tetor 2027 dhe 20 janar 2028",
     "Listëpagesa dhe tatimi i mbajtur për tremujorin e kaluar, për të vetëpunësuarit dhe individët tregtarë "
     "që nuk janë në TVSH", "Ligji 29/2023, neni 65"),
    ("31 mars 2027",
     "Deklarata vjetore e të ardhurave personale për vitin 2026: e detyrueshme mbi 1 200 000 lekë në vit, "
     "me më shumë se një punëdhënës, ose me të ardhura nga biznesi", "Ligji 29/2023, nenet 61 dhe 67"),
    ("Mars 2027",
     "Deklarata e statusit të të vetëpunësuarit (bashkë me deklaratën vjetore të biznesit)",
     "Ligji 29/2023, neni 12"),
    ("31 mars, 30 qershor, 30 shtator, 31 dhjetor 2027",
     "Këstet tremujore të parapagimit të tatimit (ose çdo muaj deri më 15), për bizneset që e paguajnë",
     "Ligji 29/2023, neni 63"),
]


def seed(apps, schema_editor):
    Holiday = apps.get_model("calculator", "Holiday")
    Deadline = apps.get_model("calculator", "Deadline")
    for d, name, provisional in HOLIDAYS_2027:
        Holiday.objects.get_or_create(date=d, defaults={"name": name, "is_provisional": provisional,
                                                        "source_url": BOA_2027})
    for i, (when, title, basis) in enumerate(DEADLINES_2027, start=1):
        Deadline.objects.get_or_create(year=2027, sort_order=i, defaults={"when": when, "title": title, "basis": basis})


def unseed(apps, schema_editor):
    apps.get_model("calculator", "Holiday").objects.filter(date__year=2027).delete()
    apps.get_model("calculator", "Deadline").objects.filter(year=2027).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("calculator", "0015_holiday_deadline"),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]

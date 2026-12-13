from django.db import migrations

SOURCES = [
    # (emri, RSS, zyrtar)
    ("DPT – Tatimet", "https://www.tatime.gov.al/feed/", True),
    ("ISSH", "https://www.issh.gov.al/feed/", True),
    ("Inspektorati i Punës", "https://inspektoriatipunes.gov.al/feed/", True),
    ("Monitor", "https://monitor.al/feed/", False),
    ("Ekofin", "https://ekofin.al/feed/", False),
    ("Euronews Albania", "https://euronews.al/feed/", False),
    ("BalkanWeb", "https://www.balkanweb.com/feed/", False),
    ("Reporter.al", "https://www.reporter.al/feed/", False),
    ("Panorama", "https://www.panorama.com.al/feed/", False),
]

# Fjalë të plota; '*' = fjala nis kështu; shkronja të mëdha = vetëm me shkronja të mëdha.
KEYWORDS = [
    "paga", "pagë", "pagës", "pagën", "pagat", "pagave", "rroga", "rrogat",
    "paga minimale", "Kodi i Punës", "leje lindjeje", "papunësi",
    "TAP", "TVSH", "ISSH", "DPT",
    "tatim*", "sigurim*", "kontribut*", "pension*", "punësim*", "punëdhënës*",
    "listëpages*", "fiskal*", "barrëlindj*", "sindikat*",
]


def seed(apps, schema_editor):
    NewsSource = apps.get_model("calculator", "NewsSource")
    NewsKeyword = apps.get_model("calculator", "NewsKeyword")
    for name, url, official in SOURCES:
        NewsSource.objects.get_or_create(feed_url=url, defaults={"name": name, "is_official": official})
    for word in KEYWORDS:
        NewsKeyword.objects.get_or_create(word=word)


def unseed(apps, schema_editor):
    apps.get_model("calculator", "NewsSource").objects.filter(feed_url__in=[s[1] for s in SOURCES]).delete()
    apps.get_model("calculator", "NewsKeyword").objects.filter(word__in=KEYWORDS).delete()


class Migration(migrations.Migration):
    dependencies = [("calculator", "0017_news")]
    operations = [migrations.RunPython(seed, unseed)]

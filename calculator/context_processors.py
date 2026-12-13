from django.conf import settings
from django.templatetags.static import static
from django.utils import timezone

from .payroll import get_rates

# Emri i faqes, pa vit: viti shfaqet vetëm aty ku flitet për normat në fuqi.
SITE_NAME = "Llogaritësi i Pagës · Shqipëri"


def page_title(page):
    return f"{page} · {SITE_NAME}"


def upcoming_tax_change(today=None):
    """Në dhjetor: njoftimi i vitit të ardhshëm (aktiv ose jo), nëse është shkruar në admin."""
    from .models import TaxYear

    today = today or timezone.localdate()
    if today.month != 12:
        return None
    return TaxYear.objects.filter(year=today.year + 1).exclude(announcement="").first()


def seo(request):
    """Vlera të përbashkëta për <head>; pamjet mund të mbishkruajnë page_title/page_description."""
    site = settings.SITE_URL.rstrip("/")
    year = get_rates()["year"]
    return {
        "upcoming_tax": upcoming_tax_change(),
        "site_url": site,
        "emails_enabled": settings.EMAIL_ENABLED,
        "canonical_url": site + request.path,
        "og_image_url": site + static("calculator/og-image.png"),
        "site_name": SITE_NAME,
        "page_title": SITE_NAME,
        "page_description": (
            "Llogarit pagën neto nga bruto (dhe bruto nga neto) në Shqipëri: sigurimet shoqërore, "
            f"shëndetësore dhe tatimi mbi të ardhurat sipas normave të {year}. Falas, pa regjistrim."
        ),
    }

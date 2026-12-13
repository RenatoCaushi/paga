from django.conf import settings
from django.templatetags.static import static

from .payroll import get_rates


def seo(request):
    """Vlera të përbashkëta për <head>; pamjet mund të mbishkruajnë page_title/page_description."""
    site = settings.SITE_URL.rstrip("/")
    year = get_rates()["year"]
    return {
        "site_url": site,
        "emails_enabled": settings.EMAIL_ENABLED,
        "canonical_url": site + request.path,
        "og_image_url": site + static("calculator/og-image.png"),
        "page_title": f"Llogaritësi i Pagës në Shqipëri {year} · Bruto në Neto",
        "page_description": (
            "Llogarit pagën neto nga bruto (dhe bruto nga neto) në Shqipëri: sigurimet shoqërore, "
            f"shëndetësore dhe tatimi mbi të ardhurat sipas normave të {year}. Falas, pa regjistrim."
        ),
    }

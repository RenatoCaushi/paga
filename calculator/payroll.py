"""Llogaritja e pagës në Shqipëri (bruto <-> neto).

Funksionet këtu janë të pastra: marrin një dict me normat (`rates`), që vjen nga
modeli TaxYear (`get_rates`). DEFAULT_RATES përdoret vetëm nëse databaza është bosh.

Tatimi mujor nga punësimi (Ligji 29/2023, nenet 22 dhe 24):
    bruto <= 50 000            -> 0
    50 001 – 60 000            -> baza = bruto − 35 000
    mbi 60 000                 -> baza = bruto − 30 000
    tatimi = shuma e (pjesa e bazës brenda çdo fashe × norma e fashës)
    2026: 13% e bazës deri në 170 000 + 23% mbi 170 000
"""
from datetime import date

DEFAULT_RATES = {
    "year": 2026,
    "min_wage": 50_000,
    "social_cap": 186_416,
    "social_employee": 0.095,
    "social_employer": 0.15,
    "health_employee": 0.017,
    "health_employer": 0.017,
    "tax_free_up_to": 50_000,
    "mid_band_up_to": 60_000,
    "deduction_mid": 35_000,
    "deduction_high": 30_000,
    # (nga, deri ose None, norma) mbi bazën mujore të tatueshme
    "bands": [(0, 170_000, 0.13), (170_000, None, 0.23)],
}

MAX_GROSS = 10_000_000


def get_rates(year=None):
    """Normat aktive për vitin e dhënë (ose vitin aktual); merr vitin aktiv më të afërt të kaluar.
    Vitet joaktive (ligj ende i pabotuar) nuk përdoren."""
    from .models import TaxYear

    year = year or date.today().year
    active = TaxYear.objects.filter(is_active=True).prefetch_related("bands")
    row = active.filter(year__lte=year).first() or active.order_by("year").first()
    return row.as_rates() if row else dict(DEFAULT_RATES)


def tax_base(gross, r):
    """Baza e tatueshme mujore pas zbritjes së nenit 22."""
    if gross <= r["tax_free_up_to"]:
        return 0.0
    deduction = r["deduction_mid"] if gross <= r["mid_band_up_to"] else r["deduction_high"]
    return max(gross - deduction, 0.0)


def income_tax(gross, r):
    """Tatimi mbi të ardhurat nga punësimi (TAP), mujor."""
    base = tax_base(gross, r)
    tax = 0.0
    for lo, hi, rate in r["bands"]:
        top = base if hi is None else min(base, hi)
        if top > lo:
            tax += (top - lo) * rate
    return tax


def gross_to_net(gross, rates=None):
    r = rates or DEFAULT_RATES
    social_base = min(gross, r["social_cap"])

    social_emp = social_base * r["social_employee"]
    health_emp = gross * r["health_employee"]
    tax = income_tax(gross, r)
    net = gross - social_emp - health_emp - tax

    social_er = social_base * r["social_employer"]
    health_er = gross * r["health_employer"]
    employer_cost = gross + social_er + health_er

    return {
        "gross": round(gross),
        "social_employee": round(social_emp),
        "health_employee": round(health_emp),
        "tax": round(tax),
        "net": round(net),
        "social_employer": round(social_er),
        "health_employer": round(health_er),
        "employer_cost": round(employer_cost),
    }


def _segments(r):
    """Intervalet e bruto ku neto rritet vazhdimisht.

    Në 50 000 -> 50 001 dhe 60 000 -> 60 001 neto bie (ndryshon zbritja), ndaj
    kërkimi binar bëhet veçmas në çdo interval.
    """
    lo = r["min_wage"]
    cuts = [c for c in (r["tax_free_up_to"], r["mid_band_up_to"]) if c >= lo]
    segs = []
    for c in cuts:
        segs.append((lo, c))
        lo = c + 1
    segs.append((lo, MAX_GROSS))
    return segs


def min_net(rates=None):
    r = rates or DEFAULT_RATES
    return min(gross_to_net(lo, r)["net"] for lo, _ in _segments(r))


def net_to_gross(net, rates=None):
    """Bruto më e ulët (lekë të plota) që jep pagën neto të kërkuar.

    Kthen None nëse neto është nën minimumin e mundshëm ose mbi MAX_GROSS.
    """
    r = rates or DEFAULT_RATES
    target = round(net)

    def n(g):
        return gross_to_net(g, r)["net"]

    for lo, hi in _segments(r):
        if lo > hi or not (n(lo) <= target <= n(hi)):
            continue
        while lo < hi:
            mid = (lo + hi) // 2
            if n(mid) < target:
                lo = mid + 1
            else:
                hi = mid
        return lo
    return None

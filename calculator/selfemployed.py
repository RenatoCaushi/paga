"""I vetëpunësuar / freelancer: kontributet, tatimi dhe paralajmërimet.

- Ligji 29/2023, neni 69/1/dh: 0% tatim deri më 31.12.2029 për të vetëpunësuarit me të ardhura
  bruto deri në 14 000 000 lekë në vit (edhe profesionet e lira, pas Vendimit 52/2024 të Gjykatës Kushtetuese)
- neni 24/2: mbi pragun, fitimi tatohet 15% deri në 14 000 000 dhe 23% mbi të
- neni 22: zbritja personale vjetore (600 000 / 420 000 / 360 000), merret nga TaxYear × 12
- neni 12/1/ç: 80% nga një klient, ose 90% nga më pak se 3 klientë -> mund të trajtohet si punësim
- VKM 77/2015, kreu III: 23% sigurime shoqërore mbi pagën e deklaruar (min. paga minimale, maks. paga maksimale);
  3.4% sigurime shëndetësore mbi dyfishin e pagës minimale
- TVSH: pragu i regjistrimit dhe norma për vit (Ligji 92/2014; VKM 822/2026 për pragun 5 milionë nga 2027)
"""
from datetime import date

from .notice import lek
from .payroll import gross_to_net

DEFAULT_SELF_EMPLOYED = {
    "year": 2026,
    "zero_tax_turnover": 14_000_000,
    "zero_tax_until": date(2029, 12, 31),
    "business_band_limit": 14_000_000,
    "business_rate_1": 0.15,
    "business_rate_2": 0.23,
    "social_rate": 0.23,
    "health_rate": 0.034,
    "health_base_multiplier": 2,
    "vat_threshold": 10_000_000,
    "vat_rate": 0.20,
    "pending_vat_rate": None,  # norma e miratuar, por ende joaktive (pret Fletoren Zyrtare)
    "one_client_pct": 80,
    "few_clients_pct": 90,
    "few_clients_count": 3,
    "deemed_expense_turnover": 10_000_000,
    "deemed_expense_pct": 0.30,
}


def get_self_employed_rules(year=None):
    from .models import SelfEmployedYear

    year = year or date.today().year
    row = (SelfEmployedYear.objects.filter(year__lte=year).first()
           or SelfEmployedYear.objects.order_by("year").first())
    return row.as_rules() if row else dict(DEFAULT_SELF_EMPLOYED)


def next_year_rules(year=None):
    """Rregullat e vitit të ardhshëm, nëse janë shtuar në admin (për njoftimin e ndryshimeve)."""
    from .models import SelfEmployedYear

    year = year or date.today().year
    row = SelfEmployedYear.objects.filter(year=year + 1).first()
    return row.as_rules() if row else None


def contributions(declared_wage, r, rates):
    """Kontributet mujore të të vetëpunësuarit për vete."""
    wage = lek(min(max(declared_wage, rates["min_wage"]), rates["social_cap"]))  # lekë të plota, pa ".0"
    social = lek(wage * r["social_rate"])
    health = lek(rates["min_wage"] * r["health_base_multiplier"] * r["health_rate"])
    return {"wage": wage, "social": social, "health": health, "monthly": social + health,
            "social_annual": social * 12, "health_annual": health * 12, "annual": (social + health) * 12}


def personal_deduction(annual_income, rates):
    """Zbritja vjetore e nenit 22 (12 × vlerat mujore të TaxYear)."""
    if annual_income <= rates["tax_free_up_to"] * 12:
        return annual_income
    if annual_income <= rates["mid_band_up_to"] * 12:
        return rates["deduction_mid"] * 12
    return rates["deduction_high"] * 12


def business_tax(taxable, r):
    limit = r["business_band_limit"]
    return min(taxable, limit) * r["business_rate_1"] + max(taxable - limit, 0) * r["business_rate_2"]


def employer_cost_to_gross(cost, rates):
    """Paga bruto që i kushton klientit `cost` në muaj si punëdhënës (sigurimet e punëdhënësit përfshirë)."""
    cap = rates["social_cap"]
    gross = cost / (1 + rates["social_employer"] + rates["health_employer"])
    if gross > cap:
        gross = (cost - cap * rates["social_employer"]) / (1 + rates["health_employer"])
    return gross


def calculate(*, income, r, rates, expenses=0, declared_wage=None, biggest_client_pct=None,
              two_biggest_pct=None, foreign_only=False, today=None):
    today = today or date.today()
    contrib = contributions(declared_wage or rates["min_wage"], r, rates)

    zero = income <= r["zero_tax_turnover"] and today <= r["zero_tax_until"]
    if zero:
        tax = {"regime": "zero", "profit": None, "deduction": 0, "taxable": 0, "amount": 0}
    else:
        profit = max(income - expenses - contrib["annual"], 0)
        deduction = personal_deduction(profit, rates)
        taxable = max(profit - deduction, 0)
        tax = {"regime": "progressive", "profit": lek(profit), "deduction": lek(deduction),
               "taxable": lek(taxable), "amount": lek(business_tax(taxable, r))}

    left = income - expenses - contrib["annual"] - tax["amount"]

    # Krahasimi: i njëjti kosto për klientin, si pagë punonjësi.
    comparison = None
    gross = employer_cost_to_gross(income / 12, rates)
    if gross >= rates["min_wage"]:
        g = gross_to_net(round(gross), rates)
        diff = lek(left / 12) - g["net"]
        comparison = {"gross": g["gross"], "net": g["net"], "annual_net": g["net"] * 12,
                      "diff": diff, "diff_abs": abs(diff)}

    one_client = (biggest_client_pct or 0) >= r["one_client_pct"]
    few_clients = (two_biggest_pct or 0) >= r["few_clients_pct"]
    return {
        "income": lek(income),
        "expenses": lek(expenses),
        "contrib": contrib,
        "tax": tax,
        "zero_until": r["zero_tax_until"],
        "left": lek(left),
        "left_monthly": lek(left / 12),
        "comparison": comparison,
        "vat_required": income > r["vat_threshold"],
        "employment_risk": (one_client or few_clients) and not foreign_only,
        "one_client": one_client,
        "few_clients": few_clients,
        "foreign_only": foreign_only,
    }

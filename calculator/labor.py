"""Pagesa për orët shtesë, punën e mbrëmjes/natës, pushimin javor dhe festat.

Kodi i Punës (ligji 7961/1995, i ndryshuar):
- neni 91/1: orë shtesë në ditë pune -> paga normale + të paktën 25%
- neni 91/3: orë shtesë në pushim javor / festë -> të paktën 50% (përfshin 25%-in)
- neni 87/1: punë në ditën e pushimit javor -> +25% (ose pushim i pagueshëm +25%)
- neni 87/2: punë në festë zyrtare që bie ditë pune -> +25% DHE pushim i pagueshëm
- neni 81: 19:00–22:00 -> +20%; 22:00–06:00 -> +50%
Paga orare = paga mujore / 174 orë (VKM 776/2025).

Ligji nuk thotë shprehimisht nëse shtesa e natës mblidhet me shtesën e orëve shtesë.
Me `combine=True` paguhen të dyja; përndryshe për orët shtesë natën/mbrëmjen
merret shtesa më e madhe nga të dyja.
"""
import math
from datetime import date

from .payroll import gross_to_net

DEFAULT_LABOR = {
    "year": 2026,
    "monthly_hours": 174,
    "min_hourly_wage": 287.3,
    "normal_week_hours": 40,
    "max_week_hours": 48,
    "max_overtime_year": 200,
    "overtime_pct": 0.25,
    "overtime_rest_holiday_pct": 0.50,
    "rest_day_pct": 0.25,
    "holiday_pct": 0.25,
    "evening_pct": 0.20,
    "night_pct": 0.50,
}
WEEKS_PER_MONTH = 52 / 12


def get_labor_rules(year=None):
    from .models import LaborYear

    year = year or date.today().year
    row = (LaborYear.objects.filter(year__lte=year).first()
           or LaborYear.objects.order_by("year").first())
    return row.as_rules() if row else dict(DEFAULT_LABOR)


def overtime_pay(hourly, rules, *, ot_normal=0, ot_rest=0, ot_holiday=0, rest_day=0, holiday=0,
                 evening=0, evening_ot=0, night=0, night_ot=0, combine=True):
    """Kthen rreshtat e llogaritjes dhe totalin bruto shtesë për muajin (lekë)."""
    r = rules
    rows = []

    def add(label, hours, pct, base_included, article):
        if not hours:
            return
        factor = pct if base_included else 1 + pct
        rows.append({
            "label": label, "hours": hours, "pct": round(pct * 100),
            "base_included": base_included, "article": article,
            "amount": math.floor(hours * hourly * factor + 0.5),  # gjysma rrumbullakohet lart
        })

    add("Orë shtesë në ditë pune", ot_normal, r["overtime_pct"], False, "neni 91/1")
    add("Orë shtesë në ditën e pushimit javor", ot_rest, r["overtime_rest_holiday_pct"], False, "neni 91/3")
    add("Orë shtesë në festë zyrtare", ot_holiday, r["overtime_rest_holiday_pct"], False, "neni 91/3")
    add("Punë në ditën e pushimit javor (brenda orarit)", rest_day, r["rest_day_pct"], True, "neni 87/1")
    add("Punë në festë zyrtare (brenda orarit)", holiday, r["holiday_pct"], True, "neni 87/2")

    # Mbrëmja dhe nata: shtesë mbi çdo orë; për orët shtesë varet nga `combine`.
    for label, hours, ot_hours, pct in (
        ("Shtesë për punë 19:00–22:00", evening, evening_ot, r["evening_pct"]),
        ("Shtesë për punë 22:00–06:00", night, night_ot, r["night_pct"]),
    ):
        if not hours:
            continue
        plain = hours - ot_hours
        if combine:
            add(label, hours, pct, True, "neni 81")
        else:
            add(label, plain, pct, True, "neni 81")
            # Për orët shtesë: vetëm pjesa që e kalon shtesën e orëve shtesë (merret më e madhja).
            extra = max(pct - r["overtime_pct"], 0)
            if ot_hours and extra:
                add(f"{label} – orë shtesë (vetëm diferenca deri te shtesa më e madhe)",
                    ot_hours, extra, True, "neni 81")

    total = sum(row["amount"] for row in rows)
    paid_rest_hours = holiday  # neni 87/2: pushim i pagueshëm i barabartë me orët në festë
    return {"rows": rows, "total": total, "paid_rest_hours": paid_rest_hours}


def _num(x):
    """500.0 -> '500'; 287.36 -> '287.4'; me presje mijëshe."""
    x = round(x, 1)
    return f"{x:,.0f}" if x == int(x) else f"{x:,.1f}"


def warnings_for(hourly, rules, total_ot_hours):
    out = []
    if hourly < rules["min_hourly_wage"]:
        out.append(f"Paga orare ({_num(hourly)} lekë) është nën pagën minimale orare "
                   f"({_num(rules['min_hourly_wage'])} lekë).")
    weekly_extra = rules["max_week_hours"] - rules["normal_week_hours"]
    if total_ot_hours > weekly_extra * WEEKS_PER_MONTH:
        out.append(f"{total_ot_hours:g} orë shtesë në muaj janë mbi {rules['max_week_hours']} orë pune "
                   "në javë mesatarisht. Ligji e lejon këtë vetëm në raste të veçanta (neni 90).")
    if total_ot_hours > rules["max_overtime_year"] / 12:
        out.append(f"Me këtë ritëm kalohet kufiri prej {rules['max_overtime_year']} orë shtesë në vit (neni 90).")
    return out


def net_effect(monthly_gross, extra_gross, rates):
    """Sa shton shtesa në pagën neto të muajit (përafërsisht)."""
    if extra_gross <= 0 or monthly_gross < rates["min_wage"]:
        return None
    return gross_to_net(monthly_gross + extra_gross, rates)["net"] - gross_to_net(monthly_gross, rates)["net"]

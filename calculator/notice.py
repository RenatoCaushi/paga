"""Afati i njoftimit dhe shpërblimi për vjetërsi (Kodi i Punës).

- neni 142/3: gjatë kohës së provës (3 muajt e parë) njoftim 5 ditë
- neni 143/1: deri 6 muaj -> 2 javë; mbi 6 muaj deri 2 vjet -> 1 muaj;
  mbi 2 deri 5 vjet -> 2 muaj; mbi 5 vjet -> 3 muaj
- neni 143/3: afati zgjatet deri në fund të javës ose të muajit
- neni 143/5: kur zgjidh punëdhënësi, të paktën 20 orë leje të pagueshme në javë
- neni 145: vjetërsi kur zgjidh punëdhënësi dhe puna ka zgjatur >= 3 vjet:
  të paktën 15 ditë pagë për çdo vit të plotë (15/30 e pagës mujore)
- neni 144/5: procedura e pa respektuar -> 2 muaj pagë
- nenet 143/4, 155/1: pa njoftim -> paga e afatit të njoftimit
- nenet 146/3, 155/3: pa shkak / i pajustifikuar -> deri në 1 vit pagë (gjykata)
- neni 156: largim pa njoftim nga punëmarrësi -> deri në 1 javë pagë
Të gjitha shumat janë bruto.
"""
import calendar
import math
from datetime import date, timedelta

DEFAULT_NOTICE = {
    "year": 2026,
    "probation_months": 3,
    "probation_notice_days": 5,
    "band1_months": 6,
    "band1_notice_weeks": 2,
    "band2_months": 24,
    "band2_notice_months": 1,
    "band3_months": 60,
    "band3_notice_months": 2,
    "band4_notice_months": 3,
    "job_search_hours_week": 20,
    "severance_min_years": 3,
    "severance_days_per_year": 15,
    "days_per_month": 30,
    "procedure_penalty_months": 2,
    "unjust_max_months": 12,
    "walkout_liability_weeks": 1,
    "lawsuit_days": 180,
}
WEEKS_PER_MONTH = 52 / 12


def get_notice_rules(year=None):
    from .models import NoticeYear

    year = year or date.today().year
    row = (NoticeYear.objects.filter(year__lte=year).first()
           or NoticeYear.objects.order_by("year").first())
    return row.as_rules() if row else dict(DEFAULT_NOTICE)


def lek(x):
    """Lekë të plota, gjysma rrumbullakohet lart."""
    return math.floor(x + 0.5)


def add_months(d, months):
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def full_months(start, end):
    """Muaj të plotë nga `start` deri më `end`."""
    months = (end.year - start.year) * 12 + end.month - start.month
    return months - 1 if add_months(start, months) > end else months


def end_of_week(d):
    return d + timedelta(days=6 - d.weekday())  # e diela


def end_of_month(d):
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def notice_period(start, notice_date, r, probation=False):
    """Kthen (njësia, sasia, data e përfundimit, neni)."""
    if probation and add_months(start, r["probation_months"]) > notice_date:
        return "day", r["probation_notice_days"], notice_date + timedelta(days=r["probation_notice_days"]), "neni 142/3"
    if add_months(start, r["band1_months"]) >= notice_date:
        weeks = r["band1_notice_weeks"]
        return "week", weeks, end_of_week(notice_date + timedelta(weeks=weeks)), "neni 143/1"
    if add_months(start, r["band2_months"]) >= notice_date:
        months = r["band2_notice_months"]
    elif add_months(start, r["band3_months"]) >= notice_date:
        months = r["band3_notice_months"]
    else:
        months = r["band4_notice_months"]
    return "month", months, end_of_month(add_months(notice_date, months)), "neni 143/1"


def pay_for(unit, amount, monthly, r):
    """Paga bruto për një periudhë njoftimi."""
    if unit == "day":
        return lek(monthly * amount / r["days_per_month"])
    if unit == "week":
        return lek(monthly * amount / WEEKS_PER_MONTH)
    return lek(monthly * amount)


def calculate(*, start, notice_date, monthly, by_employer, r, fixed_term=False, contract_end=None,
              probation=False, misconduct=False, notice_not_respected=False,
              procedure_not_followed=False, worker_left_without_notice=False):
    service_months = full_months(start, notice_date)
    out = {
        "service_years": service_months // 12,
        "service_rest_months": service_months % 12,
        "by_employer": by_employer,
        "fixed_term": fixed_term,
        "misconduct": misconduct,
        "claims": [],
        "owed_by_worker": None,
        "notice": None,
        "severance": None,
    }
    in_probation = probation and add_months(start, r["probation_months"]) > notice_date

    # Afati i njoftimit (vetëm kontratë me afat të pacaktuar; jo kur pushohet menjëherë me shkak)
    if not fixed_term and not misconduct:
        unit, amount, end, article = notice_period(start, notice_date, r, probation=in_probation)
        out["notice"] = {"unit": unit, "amount": amount, "end": end, "article": article,
                         "pay": pay_for(unit, amount, monthly, r),
                         "job_search_hours": r["job_search_hours_week"] if by_employer and unit != "day" else None}
    # Pa respektuar njoftimin, zgjidhja ka efekt të menjëhershëm (neni 143/4): puna mbaron në datën e njoftimit,
    # ndërsa paga e afatit kërkohet si dëmshpërblim (neni 155/1).
    immediate = by_employer and notice_not_respected
    if out["notice"]:
        out["notice"]["respected"] = not immediate
    end_of_work = out["notice"]["end"] if out["notice"] and not immediate else notice_date
    out["end_of_work"] = end_of_work

    # Shpërblimi për vjetërsi (neni 145)
    years_at_end = full_months(start, end_of_work) // 12
    if by_employer and not misconduct and years_at_end >= r["severance_min_years"]:
        per_year = lek(monthly * r["severance_days_per_year"] / r["days_per_month"])
        out["severance"] = {"years": years_at_end, "per_year": per_year, "total": per_year * years_at_end}
    out["years_at_end"] = years_at_end

    # Çfarë mund të kërkojë punëmarrësi kur punëdhënësi nuk respekton rregullat
    if by_employer:
        if notice_not_respected and out["notice"]:
            out["claims"].append({"label": "Paga për afatin e njoftimit që nuk u respektua",
                                  "amount": out["notice"]["pay"], "upto": False, "article": "nenet 143/4, 155/1"})
        if fixed_term and contract_end and contract_end > notice_date and not misconduct:
            days = (contract_end - notice_date).days
            out["claims"].append({"label": f"Paga deri në përfundim të kontratës ({contract_end:%d.%m.%Y})",
                                  "amount": lek(monthly * days / r["days_per_month"]), "upto": False,
                                  "article": "nenet 149, 155/1"})
        if procedure_not_followed and not in_probation:
            out["claims"].append({"label": "Procedura e pushimit nuk u respektua",
                                  "amount": lek(monthly * r["procedure_penalty_months"]), "upto": False,
                                  "article": "neni 144/5"})
        out["unjust_max"] = lek(monthly * r["unjust_max_months"])
    elif worker_left_without_notice:
        out["owed_by_worker"] = lek(monthly * r["walkout_liability_weeks"] / WEEKS_PER_MONTH)

    out["claims_total"] = sum(c["amount"] for c in out["claims"])
    out["total"] = out["claims_total"] + (out["severance"]["total"] if out["severance"] else 0)
    return out

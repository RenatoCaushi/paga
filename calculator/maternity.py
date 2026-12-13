"""Leja e lindjes dhe pagesa e barrëlindjes (Ligji 7703/1993, nenet 27 dhe 29; VKM 77/2015, kreu VII).

- kusht: 12 muaj sigurim (ose fëmija lind brenda 24 muajve nga fëmija i mëparshëm)
- 365 ditë kalendarike (390 për lindje të shumëfishtë): të paktën 35 (60) para lindjes, 63 pas saj
- 80% e mesatares ditore të bazës neto të 12 muajve të fundit për periudhën para lindjes
  dhe 150 ditët e para pas lindjes; 50% për pjesën tjetër
- baza neto = bruto (deri në pagën maksimale për sigurime) − tatimi − sigurimet e punëmarrësit;
  muajt pa kontribute plotësohen me pagën minimale
- mesatarja ditore = baza neto e 12 muajve / 365 (ISSH nuk e publikon pjesëtuesin; i ndryshueshëm në admin)
- shpërblim për lindje: 50% e pagës minimale për çdo fëmijë (neni 29)
"""
from datetime import date, timedelta

from .notice import lek
from .payroll import gross_to_net

DEFAULT_MATERNITY = {
    "year": 2026,
    "total_days_single": 365,
    "total_days_multiple": 390,
    "before_days_single": 35,
    "before_days_multiple": 60,
    "after_min_days": 63,
    "high_after_days": 150,
    "high_pct": 0.80,
    "low_pct": 0.50,
    "insured_months_required": 12,
    "previous_child_months": 24,
    "grant_pct": 0.50,
    "days_divisor": 365,
}


def get_maternity_rules(year=None):
    from .models import MaternityYear

    year = year or date.today().year
    row = (MaternityYear.objects.filter(year__lte=year).first()
           or MaternityYear.objects.order_by("year").first())
    return row.as_rules() if row else dict(DEFAULT_MATERNITY)


def net_base(avg_gross, paid_months, rates):
    """Baza neto mujore (e kufizuar) dhe baza neto e 12 muajve."""
    capped = min(avg_gross, rates["social_cap"])
    net_month = gross_to_net(capped, rates)["net"]
    min_net_month = gross_to_net(rates["min_wage"], rates)["net"]
    filled = 12 - paid_months
    return {
        "capped_gross": round(capped),
        "is_capped": avg_gross > rates["social_cap"],
        "net_month": net_month,
        "min_net_month": min_net_month,
        "paid_months": paid_months,
        "filled_months": filled,
        "annual": net_month * paid_months + min_net_month * filled,
    }


def calculate(*, birth_date, children, avg_gross, paid_months, r, rates,
              leave_start=None, insured_12=True, recent_child=False):
    multiple = children > 1
    total_days = r["total_days_multiple"] if multiple else r["total_days_single"]
    min_before = r["before_days_multiple"] if multiple else r["before_days_single"]
    before_days = max(min_before, (birth_date - leave_start).days) if leave_start else min_before
    start = birth_date - timedelta(days=before_days)

    base = net_base(avg_gross, paid_months, rates)
    daily = base["annual"] / r["days_divisor"]
    high_days = min(before_days + r["high_after_days"], total_days)
    low_days = total_days - high_days
    high_daily, low_daily = daily * r["high_pct"], daily * r["low_pct"]
    high_total, low_total = lek(high_daily * high_days), lek(low_daily * low_days)
    avg_month = base["annual"] / 12

    return {
        "eligible": insured_12 or recent_child,
        "recent_child": recent_child and not insured_12,
        "children": children,
        "multiple": multiple,
        "base": base,
        "daily": round(daily, 2),
        "high": {"days": high_days, "daily": round(high_daily, 2), "total": high_total,
                 "monthly": lek(avg_month * r["high_pct"]), "pct": round(r["high_pct"] * 100)},
        "low": {"days": low_days, "daily": round(low_daily, 2), "total": low_total,
                "monthly": lek(avg_month * r["low_pct"]), "pct": round(r["low_pct"] * 100)},
        "total": high_total + low_total,
        "total_days": total_days,
        "before_days": before_days,
        "min_before": min_before,
        "grant_each": lek(rates["min_wage"] * r["grant_pct"]),
        "grant": lek(rates["min_wage"] * r["grant_pct"]) * children,
        "timeline": {
            "start": start,
            "birth": birth_date,
            "mandatory_end": birth_date + timedelta(days=r["after_min_days"] - 1),
            "high_end": start + timedelta(days=high_days - 1),
            "end": start + timedelta(days=total_days - 1),
        },
    }

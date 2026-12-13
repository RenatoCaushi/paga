"""Kalendari: festat zyrtare, ditët e pushimit të shtyra dhe ditët e punës sipas muajve.

Kodi i Punës, neni 86/2: kur festa zyrtare bie në ditën e pushimit javor, pushimi shtyhet ditën e hënë.
Si Banka e Shqipërisë (kalendari 2027), edhe festa që bie të shtunë shtyhet në ditën pasardhëse të punës;
kur e hëna është zënë (nga një festë tjetër ose nga festa e së dielës), pushimi kalon të martën.
Brenda një fundjave, festa e së dielës merr të hënën e para (neni 86), ajo e së shtunës ditën tjetër të lirë.
"""
import calendar
from datetime import timedelta

MONTHS = ["Janar", "Shkurt", "Mars", "Prill", "Maj", "Qershor", "Korrik", "Gusht", "Shtator", "Tetor",
          "Nëntor", "Dhjetor"]
WEEKDAYS = ["e hënë", "e martë", "e mërkurë", "e enjte", "e premte", "e shtunë", "e diel"]


def is_weekend(d):
    return d.weekday() >= 5


def moved_days(dates):
    """{data e festës në fundjavë: dita e pushimit e shtyrë}."""
    taken = {d for d in dates if not is_weekend(d)}
    # Renditja: sipas fundjavës; brenda fundjavës, e diela para të shtunës.
    weekend = sorted((d for d in dates if is_weekend(d)),
                     key=lambda d: (d - timedelta(days=d.weekday() - 5), -d.weekday()))
    out = {}
    for d in weekend:
        day = d + timedelta(days=1)
        while is_weekend(day) or day in taken:
            day += timedelta(days=1)
        taken.add(day)
        out[d] = day
    return out


def days_off(dates):
    """Të gjitha ditët e punës (e hënë–e premte) pa punë për shkak të festave."""
    return {d for d in dates if not is_weekend(d)} | set(moved_days(dates).values())


def working_months(year, holiday_dates, hours_per_day=8):
    off = days_off(holiday_dates)
    rows = []
    for m in range(1, 13):
        n = calendar.monthrange(year, m)[1]
        weekdays = sum(1 for day in range(1, n + 1) if calendar.weekday(year, m, day) < 5)
        holidays = sum(1 for d in off if d.year == year and d.month == m)
        days = weekdays - holidays
        rows.append({"month": MONTHS[m - 1], "weekdays": weekdays, "holidays": holidays,
                     "days": days, "hours": days * hours_per_day})
    return rows


def holiday_rows(holidays):
    """Rreshtat për tabelën: festa, dita e javës, dita e shtyrë e pushimit."""
    moved = moved_days([h.date for h in holidays])
    return [{"holiday": h, "weekday": WEEKDAYS[h.date.weekday()], "moved_to": moved.get(h.date),
             "moved_weekday": WEEKDAYS[moved[h.date].weekday()] if h.date in moved else None}
            for h in holidays]

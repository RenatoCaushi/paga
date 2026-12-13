"""Kontrolli i listëpagesës: a përputhen kontributet dhe tatimi me ligjin dhe
çfarë humbet punonjësi nëse një pjesë e pagës nuk deklarohet.

Asnjë vlerë nuk ruhet: funksionet vetëm llogarisin.

Pensioni (Ligji 7703/1993, neni 32): pensioni = shuma bazë + 1% × vite sigurimi ×
baza mesatare e vlerësuar. Shuma bazë nuk varet nga paga, prandaj diferenca
mujore nga paga e padeklaruar është 1% × vite × (bazë reale − bazë e deklaruar),
ku të dyja kufizohen te paga maksimale e kontributeve. Kjo është VLERËSIM i
thjeshtuar (në lekët e sotme, pa indeksim, pa kufijtë minimalë të pensionit).
"""
from .payroll import MAX_GROSS, gross_to_net, net_to_gross

TOLERANCE = 2  # lekë, për rrumbullakimet në listëpagesë
PENSION_RATE_PER_YEAR = 0.01
PENSION_YEARS = (10, 20, 30)
MATERNITY_RATES = (0.80, 0.50)  # 80% (para lindjes + 150 ditët e para), pastaj 50%
SICK_RATES = (0.70, 0.80)  # deri në 10 vite sigurim / mbi 10 vite


def _compare(label, expected, on_payslip):
    row = {"label": label, "expected": expected, "on_payslip": on_payslip,
           "diff": None, "status": "missing"}
    if on_payslip is not None:
        diff = round(on_payslip) - expected
        row["diff"] = diff
        row["status"] = "ok" if abs(diff) <= TOLERANCE else ("over" if diff > 0 else "under")
    return row


def check_payslip(declared_gross, rates, received=None, social=None, health=None, tax=None):
    # Listëpagesat janë në lekë të plota; forma kthen float (50000.0), që do të dilte "50,000.0".
    declared_gross, received, social, health, tax = (
        None if v is None else round(v) for v in (declared_gross, received, social, health, tax))
    law = gross_to_net(declared_gross, rates)
    rows = [
        _compare("Sigurime shoqërore (punëmarrësi)", law["social_employee"], social),
        _compare("Sigurime shëndetësore (punëmarrësi)", law["health_employee"], health),
        _compare("Tatimi mbi të ardhurat", law["tax"], tax),
    ]
    result = {
        "law": law,
        "rows": rows,
        "rows_entered": any(r["status"] != "missing" for r in rows),
        "rows_ok": all(r["status"] in ("ok", "missing") for r in rows),
        "received": None,
    }
    if received is not None:
        result["received"] = _received_analysis(declared_gross, round(received), law, rates)
    return result


def _net_base(gross, rates):
    """Neto e pagës, me bazë të kufizuar te tavani i kontributeve."""
    return gross_to_net(min(gross, rates["social_cap"]), rates)["net"]


def _received_analysis(declared_gross, received, law, rates):
    gap_net = received - law["net"]
    a = {"amount": received, "expected_net": law["net"], "gap_net": gap_net}
    if gap_net < -TOLERANCE:
        a["status"] = "less"
        return a
    if gap_net <= TOLERANCE:
        a["status"] = "match"
        return a

    a["status"] = "more"
    real_gross = net_to_gross(received, rates) or MAX_GROSS
    cap = rates["social_cap"]
    insured_gap = max(min(real_gross, cap) - min(declared_gross, cap), 0)
    gap_net_base = max(_net_base(real_gross, rates) - _net_base(declared_gross, rates), 0)

    a.update({
        "real_gross": real_gross,
        "undeclared_gross": real_gross - declared_gross,
        "insured_gap": insured_gap,
        "capped": real_gross > cap,
        "lost_social_monthly": round(insured_gap * (rates["social_employee"] + rates["social_employer"])),
        "pension": [(y, round(PENSION_RATE_PER_YEAR * y * insured_gap)) for y in PENSION_YEARS],
        "maternity": [(int(p * 100), round(p * gap_net_base)) for p in MATERNITY_RATES],
        "sick": [(int(p * 100), round(p * gap_net_base)) for p in SICK_RATES],
    })
    return a

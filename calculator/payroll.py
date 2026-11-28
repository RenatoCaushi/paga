"""Llogaritja e pagës në Shqipëri (bruto -> neto) sipas normave të një viti."""

RATES = {
    2026: {
        "min_wage": 50_000,
        "social_cap": 186_416,
        "social_employee": 0.095,
        "social_employer": 0.15,
        "health_employee": 0.017,
        "health_employer": 0.017,
        "tax_free_up_to": 50_000,
        "tax_deduction": 30_000,
        "tax_bracket_1_limit": 200_000,
        "tax_rate_1": 0.13,
        "tax_rate_2": 0.23,
    },
}


def income_tax(gross, r):
    """Tatimi mbi të ardhurat nga punësimi (TAP), mujor."""
    if gross <= r["tax_free_up_to"]:
        return 0.0
    limit = r["tax_bracket_1_limit"]
    part1 = (min(gross, limit) - r["tax_deduction"]) * r["tax_rate_1"]
    part2 = max(gross - limit, 0) * r["tax_rate_2"]
    return part1 + part2


def gross_to_net(gross, year=2026):
    r = RATES[year]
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

def net_to_gross(net, year=2026):
    """Gjen pagën bruto që jep një pagë neto të caktuar (kërkim binar).

    Kthen None nëse neto është më e ulët se ajo që jep paga minimale e tatuar.
    """
    r = RATES[year]
    low = r["tax_free_up_to"] + 1
    high = 10_000_000
    if gross_to_net(low)["net"] > net:
        return None
    for _ in range(100):
        mid = (low + high) / 2
        if gross_to_net(mid)["net"] < net:
            low = mid
        else:
            high = mid
    guess = round(high)
    for candidate in (guess, guess + 1, guess - 1):
        if gross_to_net(candidate)["net"] == round(net):
            return candidate
    return guess
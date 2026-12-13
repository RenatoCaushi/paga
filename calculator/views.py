from django.shortcuts import render

from .payroll import MAX_GROSS, get_rates, gross_to_net, min_net, net_to_gross


def parse_amount(raw):
    """'100,000' / '100 000' -> 100000.0; hedh ValueError nëse s'është numër."""
    return float(raw.replace(",", "").replace(" ", ""))


def index(request):
    rates = get_rates()
    min_wage = rates["min_wage"]
    result = None
    error = None
    mode = request.GET.get("mode", "gross")
    if mode not in ("gross", "net"):
        mode = "gross"
    raw = request.GET.get("amount", "").replace(",", "").replace(" ", "")

    if raw:
        try:
            amount = parse_amount(raw)
            if amount > MAX_GROSS:
                error = "Shkruaj një vlerë më të arsyeshme."
            elif mode == "gross":
                if amount < min_wage:
                    error = f"Paga bruto nuk mund të jetë nën pagën minimale ({min_wage:,} lekë)."
                else:
                    result = gross_to_net(amount, rates)
            else:
                gross = net_to_gross(amount, rates)
                if gross is None:
                    error = (f"Paga neto është shumë e ulët. Me pagën minimale, "
                             f"neto është të paktën {min_net(rates):,} lekë.")
                else:
                    result = gross_to_net(gross, rates)
        except ValueError:
            error = "Shkruaj një numër të vlefshëm."

    return render(request, "calculator/index.html", {
        "result": result,
        "error": error,
        "mode": mode,
        "amount_value": raw,
        "min_wage": min_wage,
        "rates": rates,
    })

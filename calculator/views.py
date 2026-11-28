from django.shortcuts import render

from .payroll import RATES, gross_to_net, net_to_gross

MIN_WAGE = RATES[2026]["min_wage"]
MIN_NET = gross_to_net(MIN_WAGE + 1)["net"]


def index(request):
    result = None
    error = None
    mode = request.GET.get("mode", "gross")
    if mode not in ("gross", "net"):
        mode = "gross"
    raw = request.GET.get("amount", "").replace(",", "").replace(" ", "")

    if raw:
        try:
            amount = float(raw)
            if amount > 10_000_000:
                error = "Shkruaj një vlerë më të arsyeshme."
            elif mode == "gross":
                if amount < MIN_WAGE:
                    error = f"Paga bruto nuk mund të jetë nën pagën minimale ({MIN_WAGE:,} lekë)."
                else:
                    result = gross_to_net(amount)
            else:
                gross = net_to_gross(amount)
                if gross is None:
                    error = f"Paga neto është shumë e ulët. Me pagën minimale, neto është mbi {MIN_NET:,} lekë."
                else:
                    result = gross_to_net(gross)
        except ValueError:
            error = "Shkruaj një numër të vlefshëm."

    return render(request, "calculator/index.html", {
        "result": result,
        "error": error,
        "mode": mode,
        "amount_value": raw,
        "min_wage": MIN_WAGE,
    })
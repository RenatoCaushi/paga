from django import forms

from .payroll import MAX_GROSS


class AmountField(forms.CharField):
    """Shumë në lekë; pranon '100,000' ose '100 000'."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}))
        super().__init__(*args, **kwargs)

    def clean(self, value):
        value = super().clean(value)
        if value in (None, ""):
            return None
        try:
            amount = float(value.replace(",", "").replace(" ", ""))
        except ValueError:
            raise forms.ValidationError("Shkruaj një numër të vlefshëm.")
        if amount < 0 or amount > MAX_GROSS:
            raise forms.ValidationError("Shkruaj një vlerë më të arsyeshme.")
        return amount


class PayslipForm(forms.Form):
    declared_gross = AmountField(label="Paga bruto në listëpagesë")
    received = AmountField(label="Sa merr realisht në total në muaj (përfshirë cash)", required=False)
    social = AmountField(label="Sigurime shoqërore në listëpagesë", required=False)
    health = AmountField(label="Sigurime shëndetësore në listëpagesë", required=False)
    tax = AmountField(label="Tatimi (TAP) në listëpagesë", required=False)

    def __init__(self, *args, min_wage, **kwargs):
        super().__init__(*args, **kwargs)
        self.min_wage = min_wage

    def clean_declared_gross(self):
        value = self.cleaned_data["declared_gross"]
        if value is not None and value < self.min_wage:
            raise forms.ValidationError(
                f"Paga bruto nuk mund të jetë nën pagën minimale ({self.min_wage:,} lekë). "
                "Kontrolli supozon punë me kohë të plotë."
            )
        return value


class SubscribeForm(forms.Form):
    email = forms.EmailField(label="Email-i yt", widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    gross_salary = AmountField(label="Paga bruto mujore", required=False)
    # Fushë e fshehur kundër robotëve: njerëzit nuk e plotësojnë.
    website = forms.CharField(required=False, widget=forms.TextInput(
        attrs={"tabindex": "-1", "autocomplete": "off"}))

    def clean_gross_salary(self):
        value = self.cleaned_data["gross_salary"]
        return round(value) if value else None

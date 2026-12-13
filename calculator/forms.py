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


class HoursField(forms.CharField):
    """Orë (lejon edhe gjysmë ore: 2.5 ose 2,5)."""

    def __init__(self, label, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("widget", forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "0"}))
        super().__init__(label=label, **kwargs)

    def clean(self, value):
        value = super().clean(value)
        if value in (None, ""):
            return 0
        try:
            hours = float(value.replace(",", ".").replace(" ", ""))
        except ValueError:
            raise forms.ValidationError("Shkruaj numrin e orëve.")
        if hours < 0 or hours > 400:
            raise forms.ValidationError("Shkruaj një numër orësh të arsyeshëm (0–400 në muaj).")
        return hours


class OvertimeForm(forms.Form):
    pay_mode = forms.ChoiceField(choices=[("monthly", "Pagë mujore bruto"), ("hourly", "Pagë orare bruto")],
                                 widget=forms.RadioSelect, initial="monthly", label="Kam")
    pay = AmountField(label="Paga (lekë)")
    ot_normal = HoursField("Orë shtesë në ditë pune")
    ot_rest = HoursField("Orë shtesë në ditën e pushimit javor (p.sh. e diel)")
    ot_holiday = HoursField("Orë shtesë në festë zyrtare")
    rest_day = HoursField("Orë pune në ditën e pushimit javor, brenda orarit normal")
    holiday = HoursField("Orë pune në festë zyrtare që bie ditë pune, brenda orarit normal")
    evening = HoursField("Orë pune gjithsej nga 19:00 deri 22:00")
    evening_ot = HoursField("…prej tyre, orë shtesë", help_text="Këto orë janë të përfshira te orët shtesë më lart, mos i numëro dy herë.")
    night = HoursField("Orë pune gjithsej nga 22:00 deri 06:00")
    night_ot = HoursField("…prej tyre, orë shtesë", help_text="Këto orë janë të përfshira te orët shtesë më lart, mos i numëro dy herë.")
    combine = forms.BooleanField(required=False, initial=True,
                                 label="Kombino shtesën e natës me orët shtesë")

    def clean(self):
        data = super().clean()
        # Çdo kontroll bëhet kur fushat e tij janë të vlefshme, që gabimet të shfaqen të gjitha njëherësh.
        if data.get("pay") is not None and data["pay"] <= 0:
            self.add_error("pay", "Shkruaj pagën.")
        for total, part in (("evening", "evening_ot"), ("night", "night_ot")):
            if total in data and part in data and data[part] > data[total]:
                self.add_error(part, "Nuk mund të jenë më shumë se orët gjithsej në këtë interval.")
        ot_fields = ("ot_normal", "ot_rest", "ot_holiday", "evening_ot", "night_ot")
        if all(f in data for f in ot_fields) and not self.has_error("evening_ot") and not self.has_error("night_ot"):
            if data["evening_ot"] + data["night_ot"] > data["ot_normal"] + data["ot_rest"] + data["ot_holiday"]:
                self.add_error("night_ot", "Orët shtesë në mbrëmje/natë nuk mund të jenë më shumë se orët shtesë gjithsej.")
        return data

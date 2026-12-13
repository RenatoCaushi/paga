from datetime import date, timedelta

from django import forms

from .payroll import MAX_GROSS


class AmountField(forms.CharField):
    """Shumë në lekë; pranon '100,000' ose '100 000'."""

    def __init__(self, *args, max_amount=MAX_GROSS, **kwargs):
        kwargs.setdefault("widget", forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}))
        super().__init__(*args, **kwargs)
        self.max_amount = max_amount

    def clean(self, value):
        value = super().clean(value)
        if value in (None, ""):
            return None
        try:
            amount = float(value.replace(",", "").replace(" ", ""))
        except ValueError:
            raise forms.ValidationError("Shkruaj një numër të vlefshëm.")
        if amount < 0 or amount > self.max_amount:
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


class DateInput(forms.DateInput):
    input_type = "date"


class NoticeForm(forms.Form):
    start = forms.DateField(label="Data e fillimit të punës", widget=DateInput)
    notice_date = forms.DateField(label="Data e njoftimit për largimin", widget=DateInput,
                                  help_text="Dita kur u dha (ose do të jepet) njoftimi me shkrim.")
    monthly = AmountField(label="Paga mujore bruto (lekë)")
    by = forms.ChoiceField(label="Kush e zgjidh kontratën?", widget=forms.RadioSelect, initial="employer",
                           choices=[("employer", "Punëdhënësi"), ("employee", "Punëmarrësi")])
    fixed_term = forms.BooleanField(required=False, label="Kontratë me afat të caktuar")
    contract_end = forms.DateField(required=False, widget=DateInput,
                                   label="Data e përfundimit të kontratës (për kontratë me afat të caktuar)")
    probation = forms.BooleanField(required=False, label="Jam ende në kohën e provës (3 muajt e parë)")
    misconduct = forms.BooleanField(required=False, label="U pushova menjëherë për shkelje të rëndë")
    notice_not_respected = forms.BooleanField(required=False, label="Punëdhënësi nuk respektoi afatin e njoftimit")
    procedure_not_followed = forms.BooleanField(
        required=False, label="Punëdhënësi nuk ndoqi procedurën (takim me njoftim 72 orë më parë, arsye me shkrim)")
    worker_left = forms.BooleanField(required=False, label="Punëmarrësi u largua pa njoftim")

    def clean(self):
        data = super().clean()
        start, notice_date = data.get("start"), data.get("notice_date")
        if start and notice_date and notice_date < start:
            self.add_error("notice_date", "Data e njoftimit nuk mund të jetë para fillimit të punës.")
        if start and start.year < 1950:
            self.add_error("start", "Kontrollo datën e fillimit.")
        if data.get("contract_end") and start and data["contract_end"] <= start:
            self.add_error("contract_end", "Data e përfundimit duhet të jetë pas fillimit.")
        if data.get("monthly") is not None and data["monthly"] <= 0:
            self.add_error("monthly", "Shkruaj pagën.")
        return data


class PercentField(forms.CharField):
    """Përqindje 0–100 (opsionale)."""

    def __init__(self, label, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("widget", forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "p.sh. 60"}))
        super().__init__(label=label, **kwargs)

    def clean(self, value):
        value = super().clean(value)
        if value in (None, ""):
            return None
        try:
            pct = float(value.replace(",", ".").replace("%", "").strip())
        except ValueError:
            raise forms.ValidationError("Shkruaj një përqindje nga 0 deri në 100.")
        if not 0 <= pct <= 100:
            raise forms.ValidationError("Shkruaj një përqindje nga 0 deri në 100.")
        return pct


ANNUAL_MAX = 1_000_000_000


class SelfEmployedForm(forms.Form):
    income = AmountField(label="Të ardhurat bruto në vit (lekë, pa TVSH)", max_amount=ANNUAL_MAX,
                         help_text="Gjithë sa faturon në një vit.")
    expenses = AmountField(label="Shpenzimet e dokumentuara me fatura në vit (opsionale)", required=False,
                           max_amount=ANNUAL_MAX,
                           help_text="Përdoren vetëm kur të ardhurat kalojnë pragun e tatimit 0%.")
    declared_wage = AmountField(label="Paga mujore që deklaron për sigurimet (opsionale)", required=False,
                                help_text="Lëre bosh për pagën minimale. Mund të deklarosh më shumë, deri në pagën maksimale.")
    biggest_client_pct = PercentField("Sa % e të ardhurave vjen nga klienti më i madh?")
    two_biggest_pct = PercentField("Sa % vjen nga dy klientët më të mëdhenj bashkë?")
    foreign_only = forms.BooleanField(required=False, label="Punoj vetëm për klientë të huaj (pa seli në Shqipëri)")

    def __init__(self, *args, min_wage, social_cap, **kwargs):
        super().__init__(*args, **kwargs)
        self.min_wage, self.social_cap = min_wage, social_cap

    def clean(self):
        data = super().clean()
        if data.get("income") is not None and data["income"] <= 0:
            self.add_error("income", "Shkruaj të ardhurat.")
        wage = data.get("declared_wage")
        if wage is not None and not self.min_wage <= wage <= self.social_cap:
            self.add_error("declared_wage", f"Paga e deklaruar duhet të jetë nga {self.min_wage:,} deri në "
                                            f"{self.social_cap:,} lekë.")
        big, two = data.get("biggest_client_pct"), data.get("two_biggest_pct")
        if big is not None and two is not None and two < big:
            self.add_error("two_biggest_pct", "Dy klientët bashkë nuk mund të kenë më pak se klienti më i madh.")
        data["expenses"] = data.get("expenses") or 0
        return data


class MaternityForm(forms.Form):
    birth_date = forms.DateField(label="Data e lindjes (e pritshme ose e ndodhur)", widget=DateInput)
    children = forms.TypedChoiceField(label="Numri i fëmijëve", coerce=int, initial=1,
                                      choices=[(1, "1"), (2, "2 (binjakë)"), (3, "3"), (4, "4")])
    avg_gross = AmountField(label="Paga mesatare mujore bruto në 12 muajt e fundit (lekë)")
    paid_months = forms.TypedChoiceField(
        label="Sa muaj me pagë dhe sigurime ke në 12 muajt e fundit?", coerce=int, initial=12,
        choices=[(m, str(m)) for m in range(12, -1, -1)],
        help_text="Muajt pa kontribute plotësohen me pagën minimale, nëse ke të paktën 1 muaj sigurim gjatë shtatzënisë.")
    leave_start = forms.DateField(
        required=False, widget=DateInput, label="Data e fillimit të lejes (opsionale)",
        help_text="Lëre bosh: leja fillon me minimumin ligjor para lindjes.")
    insured_12 = forms.BooleanField(required=False, initial=True, label="Kam të paktën 12 muaj të siguruar")
    recent_child = forms.BooleanField(required=False,
                                      label="Fëmija lind brenda 24 muajve nga lindja e fëmijës së mëparshëm")

    def clean(self):
        data = super().clean()
        birth = data.get("birth_date")
        today = date.today()
        if birth and not (today - timedelta(days=730) <= birth <= today + timedelta(days=366)):
            self.add_error("birth_date", "Kontrollo datën e lindjes.")
        if data.get("avg_gross") is not None and data["avg_gross"] <= 0:
            self.add_error("avg_gross", "Shkruaj pagën.")
        start = data.get("leave_start")
        if birth and start:
            if start >= birth:
                self.add_error("leave_start", "Leja fillon para lindjes.")
            elif (birth - start).days > 200:
                self.add_error("leave_start", "Kontrollo datën e fillimit të lejes.")
        return data

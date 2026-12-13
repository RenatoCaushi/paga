from datetime import date
from decimal import Decimal

from django.db import models


class TaxYear(models.Model):
    """Normat e pagës për një vit (një rresht për vit, të ndryshueshme në admin).

    Burimi ligjor: Ligji 29/2023 "Për tatimin mbi të ardhurat", neni 22 (zbritjet
    mujore) dhe neni 24 (fashat tatimore, si rreshta TaxBand).
    Një vit joaktiv (p.sh. ligj i miratuar, por ende i pabotuar) nuk përdoret në llogaritje.
    """

    year = models.PositiveIntegerField("Viti", unique=True)
    is_active = models.BooleanField(
        "Aktiv", default=True,
        help_text="Aktivizoje vetëm kur ligji është botuar në Fletoren Zyrtare. Viti joaktiv nuk përdoret në llogaritje.")
    active_since = models.DateTimeField("Aktiv që nga", null=True, blank=True, editable=False)
    announcement = models.TextField(
        "Njoftimi në faqe (dhjetor)", blank=True,
        help_text="Shfaqet në dhjetor të vitit paraardhës, p.sh. si ndryshojnë fashat.")
    source_url = models.URLField("Burimi i njoftimit", blank=True)

    # Sigurimet
    min_wage = models.PositiveIntegerField("Paga minimale (lekë/muaj)", default=50_000)
    social_cap = models.PositiveIntegerField("Paga maksimale për sigurime shoqërore", default=186_416)
    social_employee = models.DecimalField("Sig. shoqërore – punëmarrësi", max_digits=5, decimal_places=4, default=Decimal("0.095"))
    social_employer = models.DecimalField("Sig. shoqërore – punëdhënësi", max_digits=5, decimal_places=4, default=Decimal("0.15"))
    health_employee = models.DecimalField("Sig. shëndetësore – punëmarrësi", max_digits=5, decimal_places=4, default=Decimal("0.017"))
    health_employer = models.DecimalField("Sig. shëndetësore – punëdhënësi", max_digits=5, decimal_places=4, default=Decimal("0.017"))

    # Tatimi mbi të ardhurat nga punësimi (mujor)
    tax_free_up_to = models.PositiveIntegerField("Pa tatim deri në (bruto)", default=50_000)
    mid_band_up_to = models.PositiveIntegerField("Brezi i mesëm deri në (bruto)", default=60_000)
    deduction_mid = models.PositiveIntegerField("Zbritja në brezin e mesëm", default=35_000)
    deduction_high = models.PositiveIntegerField("Zbritja mbi brezin e mesëm", default=30_000)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year"]
        verbose_name = "Normat e vitit"
        verbose_name_plural = "Normat e viteve"

    def __str__(self):
        return f"Normat {self.year}" + ("" if self.is_active else " (joaktiv)")

    def save(self, *args, **kwargs):
        # Koha e aktivizimit (për email-in "normat u përditësuan"), jo koha e krijimit.
        if self.is_active and self.active_since is None:
            from django.utils import timezone
            self.active_since = timezone.now()
        elif not self.is_active:
            self.active_since = None
        super().save(*args, **kwargs)

    def as_rates(self):
        """Kthen normat si dict me numra të thjeshtë, për payroll.py.
        `bands` = [(nga, deri ose None, norma), ...] mbi bazën mujore të tatueshme."""
        names = [
            "year", "min_wage", "social_cap", "social_employee", "social_employer",
            "health_employee", "health_employer", "tax_free_up_to", "mid_band_up_to",
            "deduction_mid", "deduction_high",
        ]
        rates = {n: (float(v) if not isinstance(v, int) else v)
                 for n in names for v in [getattr(self, n)]}
        rates["bands"] = [(b.from_base, b.to_base, float(b.rate)) for b in self.bands.all()]
        return rates


class TaxBand(models.Model):
    """Një fashë e tatimit mbi pagën (Ligji 29/2023, neni 24), mbi bazën MUJORE të tatueshme
    (paga bruto − zbritja e nenit 22). Fasha e fundit nuk ka kufi të sipërm."""

    tax_year = models.ForeignKey(TaxYear, on_delete=models.CASCADE, related_name="bands")
    from_base = models.PositiveIntegerField("Nga baza mujore (lekë)")
    to_base = models.PositiveIntegerField("Deri në bazën mujore (lekë)", null=True, blank=True,
                                          help_text="Bosh për fashën e fundit (pa kufi).")
    rate = models.DecimalField("Norma", max_digits=5, decimal_places=4, help_text="Si thyesë: 0.13 = 13%.")

    class Meta:
        ordering = ["from_base"]
        verbose_name = "Fashë tatimore"
        verbose_name_plural = "Fashat tatimore (mbi bazën mujore të tatueshme)"

    def __str__(self):
        upper = f"{self.to_base:,}" if self.to_base is not None else "e sipër"
        return f"{self.from_base:,} – {upper}: {self.rate * 100:g}%"


class Subscriber(models.Model):
    """Abonent për kujtesat me email. Ruhet VETËM email-i, paga (opsionale),
    statusi i konfirmimit dhe datat. Lidhjet e konfirmimit/çregjistrimit janë
    të nënshkruara (django.core.signing), prandaj nuk ruhet asnjë token."""

    email = models.EmailField(unique=True)
    gross_salary = models.PositiveIntegerField("Paga bruto (opsionale)", null=True, blank=True)
    confirmed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    confirmation_sent_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    deadline_reminder_sent_at = models.DateTimeField(null=True, blank=True)
    rates_email_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Abonent"
        verbose_name_plural = "Abonentët"

    def __str__(self):
        return self.email


class LaborYear(models.Model):
    """Normat e Kodit të Punës për orët shtesë, natën, pushimin javor dhe festat
    (një rresht për vit, të ndryshueshme në admin).

    Burimi: Kodi i Punës (ligji 7961/1995, i ndryshuar), nenet 78, 81, 83, 87, 90, 91;
    VKM nr. 776, datë 19.12.2025 (paga minimale, 174 orë në muaj).
    """

    year = models.PositiveIntegerField("Viti", unique=True)
    monthly_hours = models.PositiveIntegerField("Orë pune në muaj (për pagën orare)", default=174)
    min_hourly_wage = models.DecimalField("Paga minimale orare (lekë)", max_digits=8, decimal_places=2,
                                          default=Decimal("287.30"))
    normal_week_hours = models.PositiveIntegerField("Orë normale në javë", default=40)
    max_week_hours = models.PositiveIntegerField("Maksimumi i orëve në javë me orë shtesë", default=48)
    max_overtime_year = models.PositiveIntegerField("Maksimumi i orëve shtesë në vit", default=200)
    overtime_pct = models.DecimalField("Shtesa për orë shtesë (ditë pune)", max_digits=5, decimal_places=4,
                                       default=Decimal("0.25"))
    overtime_rest_holiday_pct = models.DecimalField("Shtesa për orë shtesë në pushim javor / festë",
                                                    max_digits=5, decimal_places=4, default=Decimal("0.50"))
    rest_day_pct = models.DecimalField("Shtesa për punë në ditën e pushimit javor", max_digits=5,
                                       decimal_places=4, default=Decimal("0.25"))
    holiday_pct = models.DecimalField("Shtesa për punë në festë zyrtare", max_digits=5, decimal_places=4,
                                      default=Decimal("0.25"))
    evening_pct = models.DecimalField("Shtesa 19:00–22:00", max_digits=5, decimal_places=4,
                                      default=Decimal("0.20"))
    night_pct = models.DecimalField("Shtesa 22:00–06:00", max_digits=5, decimal_places=4,
                                    default=Decimal("0.50"))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year"]
        verbose_name = "Normat e punës"
        verbose_name_plural = "Normat e punës (orë shtesë, natë, festa)"

    def __str__(self):
        return f"Normat e punës {self.year}"

    def as_rules(self):
        names = ["year", "monthly_hours", "min_hourly_wage", "normal_week_hours", "max_week_hours",
                 "max_overtime_year", "overtime_pct", "overtime_rest_holiday_pct", "rest_day_pct",
                 "holiday_pct", "evening_pct", "night_pct"]
        return {n: (v if isinstance(v, int) else float(v)) for n in names for v in [getattr(self, n)]}


class NoticeYear(models.Model):
    """Afatet e njoftimit dhe shpërblimi për vjetërsi (një rresht për vit, në admin).

    Burimi: Kodi i Punës, nenet 142, 143, 144, 145, 146, 149, 155, 156.
    """

    year = models.PositiveIntegerField("Viti", unique=True)
    probation_months = models.PositiveIntegerField("Koha e provës (muaj)", default=3)
    probation_notice_days = models.PositiveIntegerField("Njoftimi gjatë provës (ditë)", default=5)
    band1_months = models.PositiveIntegerField("Brezi 1: punë deri në (muaj)", default=6)
    band1_notice_weeks = models.PositiveIntegerField("Brezi 1: njoftim (javë)", default=2)
    band2_months = models.PositiveIntegerField("Brezi 2: punë deri në (muaj)", default=24)
    band2_notice_months = models.PositiveIntegerField("Brezi 2: njoftim (muaj)", default=1)
    band3_months = models.PositiveIntegerField("Brezi 3: punë deri në (muaj)", default=60)
    band3_notice_months = models.PositiveIntegerField("Brezi 3: njoftim (muaj)", default=2)
    band4_notice_months = models.PositiveIntegerField("Mbi brezin 3: njoftim (muaj)", default=3)
    job_search_hours_week = models.PositiveIntegerField("Leje për kërkim pune (orë në javë)", default=20)
    severance_min_years = models.PositiveIntegerField("Vjetërsia: vite minimale", default=3)
    severance_days_per_year = models.PositiveIntegerField("Vjetërsia: ditë pagë për çdo vit", default=15)
    days_per_month = models.PositiveIntegerField(
        "Ditë në muaj për llogaritjen", default=30,
        help_text="15 ditë pagë = paga mujore × 15 / kjo vlerë.")
    procedure_penalty_months = models.PositiveIntegerField("Procedura e pa respektuar (muaj pagë)", default=2)
    unjust_max_months = models.PositiveIntegerField("Pushim pa shkak: deri në (muaj pagë)", default=12)
    walkout_liability_weeks = models.PositiveIntegerField("Largim pa njoftim nga punëmarrësi (javë pagë)", default=1)
    lawsuit_days = models.PositiveIntegerField("Afati për padi (ditë)", default=180)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year"]
        verbose_name = "Njoftimi dhe vjetërsia"
        verbose_name_plural = "Njoftimi dhe vjetërsia"

    def __str__(self):
        return f"Njoftimi dhe vjetërsia {self.year}"

    def as_rules(self):
        return {f.name: getattr(self, f.name) for f in self._meta.fields
                if f.name not in ("id", "created_at")}


class SelfEmployedYear(models.Model):
    """I vetëpunësuar / freelancer: tatimi, kontributet dhe TVSH (një rresht për vit, në admin).

    Burimi: Ligji 29/2023, nenet 12, 14, 22, 24, 69; VKM 77/2015, kreu III; Ligji 92/2014 (TVSH);
    VKM 822/2026 (pragu i TVSH 5 milionë nga 2027). Paga minimale, paga maksimale dhe zbritjet
    personale merren nga TaxYear.
    """

    year = models.PositiveIntegerField("Viti", unique=True)
    zero_tax_turnover = models.PositiveBigIntegerField("0% tatim për të ardhura bruto deri në (lekë/vit)", default=14_000_000)
    zero_tax_until = models.DateField("0% tatim deri më", default=date(2029, 12, 31))
    business_band_limit = models.PositiveBigIntegerField("Kufiri i fashës së parë të fitimit (lekë/vit)", default=14_000_000)
    business_rate_1 = models.DecimalField("Norma e parë e fitimit", max_digits=5, decimal_places=4, default=Decimal("0.15"))
    business_rate_2 = models.DecimalField("Norma e dytë e fitimit", max_digits=5, decimal_places=4, default=Decimal("0.23"))
    social_rate = models.DecimalField("Sigurime shoqërore (mbi pagën e deklaruar)", max_digits=5, decimal_places=4,
                                      default=Decimal("0.23"))
    health_rate = models.DecimalField("Sigurime shëndetësore", max_digits=5, decimal_places=4, default=Decimal("0.034"))
    health_base_multiplier = models.PositiveIntegerField("Baza shëndetësore = paga minimale ×", default=2)
    vat_threshold = models.PositiveBigIntegerField("Pragu i regjistrimit në TVSH (lekë/vit)", default=10_000_000)
    vat_rate = models.DecimalField("Norma e TVSH", max_digits=5, decimal_places=4, default=Decimal("0.20"))
    vat_rate_is_active = models.BooleanField(
        "Norma e TVSH aktive", default=True,
        help_text="Aktivizoje vetëm kur ligji është botuar në Fletoren Zyrtare. Deri atëherë përdoret norma "
                  "e vitit të fundit aktiv dhe kjo shfaqet si 'pritet'.")
    one_client_pct = models.PositiveIntegerField("Neni 12: % nga një klient", default=80)
    few_clients_pct = models.PositiveIntegerField("Neni 12: % nga pak klientë", default=90)
    few_clients_count = models.PositiveIntegerField("Neni 12: më pak se (klientë)", default=3)
    deemed_expense_turnover = models.PositiveBigIntegerField("Shpenzime të supozuara: qarkullim deri në (lekë/vit)",
                                                             default=10_000_000)
    deemed_expense_pct = models.DecimalField("Shpenzime të supozuara për të vetëpunësuarit", max_digits=5,
                                             decimal_places=4, default=Decimal("0.30"))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year"]
        verbose_name = "I vetëpunësuar"
        verbose_name_plural = "I vetëpunësuar (tatimi, kontributet, TVSH)"

    def __str__(self):
        return f"I vetëpunësuar {self.year}"

    def as_rules(self):
        """`vat_rate` = norma në fuqi; kur norma e këtij viti s'është aktive, merret ajo e vitit të fundit
        aktiv dhe norma e re jepet te `pending_vat_rate`."""
        out = {}
        for f in self._meta.fields:
            if f.name in ("id", "created_at", "vat_rate_is_active"):
                continue
            v = getattr(self, f.name)
            out[f.name] = float(v) if isinstance(v, Decimal) else v
        out["pending_vat_rate"] = None
        if not self.vat_rate_is_active:
            prev = (SelfEmployedYear.objects.filter(year__lt=self.year, vat_rate_is_active=True)
                    .order_by("-year").values_list("vat_rate", flat=True).first())
            out["pending_vat_rate"] = out["vat_rate"]
            out["vat_rate"] = float(prev) if prev is not None else 0.20
        return out


class Holiday(models.Model):
    """Një festë zyrtare (Ligji 7651/1992 "Për festat zyrtare dhe ditët përkujtimore", i ndryshuar).
    Dita e pushimit kur festa bie të shtunë/të diel llogaritet automatikisht (Kodi i Punës, neni 86)."""

    date = models.DateField("Data", unique=True)
    name = models.CharField("Festa", max_length=120)
    is_provisional = models.BooleanField(
        "Data paraprake", default=False,
        help_text="P.sh. Bajramet sipas kalendarit hënor: shfaqen si 'data paraprake; caktohet zyrtarisht më vonë'.")
    source_url = models.URLField("Burimi", blank=True)

    class Meta:
        ordering = ["date"]
        verbose_name = "Festë zyrtare"
        verbose_name_plural = "Festat zyrtare"

    def __str__(self):
        return f"{self.date:%d.%m.%Y} {self.name}"


class Deadline(models.Model):
    """Afat tatimor/kontributesh për kalendarin e një viti (tekst i lirë, i ndryshueshëm në admin)."""

    year = models.PositiveIntegerField("Viti")
    sort_order = models.PositiveIntegerField("Renditja", default=0)
    when = models.CharField("Kur", max_length=120, help_text="P.sh. 'Çdo muaj, deri më 20' ose '31 mars 2027'.")
    title = models.CharField("Çfarë", max_length=200)
    basis = models.CharField("Baza ligjore", max_length=120, blank=True)

    class Meta:
        ordering = ["year", "sort_order"]
        verbose_name = "Afat"
        verbose_name_plural = "Afatet (kalendari)"

    def __str__(self):
        return f"{self.year}: {self.when} – {self.title}"


class NewsSource(models.Model):
    """Një burim RSS për faqen 'Lajme për pagat'."""

    name = models.CharField("Emri", max_length=80)
    feed_url = models.URLField("Adresa RSS", unique=True)
    is_official = models.BooleanField(
        "Burim zyrtar", default=False,
        help_text="Institucion shtetëror: lajmet marrin shenjën 'Burim zyrtar' dhe dalin te filtri 'Burime zyrtare'.")
    skip_keyword_filter = models.BooleanField(
        "Pa filtër fjalësh", default=False,
        help_text="Shfaq të gjitha lajmet e këtij burimi, pa kontrolluar fjalët kyçe.")
    is_active = models.BooleanField("Aktiv", default=True)
    last_checked_at = models.DateTimeField("Kontrolluar së fundi", null=True, blank=True, editable=False)
    last_error = models.CharField("Gabimi i fundit", max_length=300, blank=True, editable=False)

    class Meta:
        ordering = ["-is_official", "name"]
        verbose_name = "Burim lajmesh"
        verbose_name_plural = "Lajme: burimet"

    def __str__(self):
        return self.name


class NewsKeyword(models.Model):
    """Fjalë kyçe për lajmet (vetëm fjalë të plota; 'ë/e' dhe 'ç/c' trajtohen njësoj)."""

    word = models.CharField(
        "Fjala ose shprehja", max_length=60, unique=True,
        help_text="Përputhet vetëm si fjalë e plotë (p.sh. 'paga' nuk kap 'pagatore'). "
                  "Shto * në fund për fjalët që nisin kështu (p.sh. 'tatim*' kap 'tatimi', 'tatimeve'). "
                  "Fjala me shkronja të mëdha (p.sh. 'TAP') kapet vetëm me shkronja të mëdha.")
    is_active = models.BooleanField("Aktive", default=True)

    class Meta:
        ordering = ["word"]
        verbose_name = "Fjalë kyçe"
        verbose_name_plural = "Lajme: fjalët kyçe"

    def __str__(self):
        return self.word


class NewsItem(models.Model):
    """Një lajm i marrë nga RSS: vetëm titulli, lidhja, data dhe një përmbledhje e shkurtër.
    Fshihet automatikisht pas 60 ditësh."""

    source = models.ForeignKey(NewsSource, on_delete=models.CASCADE, related_name="items", verbose_name="Burimi")
    title = models.CharField("Titulli", max_length=300)
    link = models.URLField("Lidhja", max_length=500, unique=True)
    published = models.DateTimeField("Publikuar", db_index=True)
    summary = models.CharField("Përmbledhja", max_length=220, blank=True)
    added_at = models.DateTimeField("Shtuar", auto_now_add=True)

    class Meta:
        ordering = ["-published"]
        verbose_name = "Lajm"
        verbose_name_plural = "Lajme: artikujt"

    def __str__(self):
        return self.title


class MaternityYear(models.Model):
    """Leja e lindjes dhe pagesa e barrëlindjes (një rresht për vit, në admin).

    Burimi: Ligji 7703/1993 "Për sigurimet shoqërore", nenet 27 dhe 29; VKM 77/2015, kreu VII;
    Kodi i Punës, nenet 104 dhe 105. Paga minimale dhe paga maksimale merren nga TaxYear.
    """

    year = models.PositiveIntegerField("Viti", unique=True)
    total_days_single = models.PositiveIntegerField("Kohëzgjatja: një fëmijë (ditë)", default=365)
    total_days_multiple = models.PositiveIntegerField("Kohëzgjatja: binjakë ose më shumë (ditë)", default=390)
    before_days_single = models.PositiveIntegerField("Të paktën para lindjes: një fëmijë (ditë)", default=35)
    before_days_multiple = models.PositiveIntegerField("Të paktën para lindjes: binjakë ose më shumë (ditë)", default=60)
    after_min_days = models.PositiveIntegerField("Ndalim pune pas lindjes (ditë)", default=63)
    high_after_days = models.PositiveIntegerField("Ditë pas lindjes me normën e lartë", default=150)
    high_pct = models.DecimalField("Norma e lartë", max_digits=5, decimal_places=4, default=Decimal("0.80"))
    low_pct = models.DecimalField("Norma pas saj", max_digits=5, decimal_places=4, default=Decimal("0.50"))
    insured_months_required = models.PositiveIntegerField("Muaj sigurimi të nevojshëm", default=12)
    previous_child_months = models.PositiveIntegerField(
        "Përjashtim: fëmija lind brenda (muaj) nga i mëparshmi", default=24)
    grant_pct = models.DecimalField("Shpërblimi për lindje (pjesë e pagës minimale)", max_digits=5,
                                    decimal_places=4, default=Decimal("0.50"))
    days_divisor = models.PositiveIntegerField(
        "Pjesëtuesi për mesataren ditore", default=365,
        help_text="Mesatarja ditore = baza neto e 12 muajve / kjo vlerë. ISSH nuk e publikon metodën.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year"]
        verbose_name = "Leja e lindjes"
        verbose_name_plural = "Leja e lindjes"

    def __str__(self):
        return f"Leja e lindjes {self.year}"

    def as_rules(self):
        return {f.name: (v if isinstance(v, int) else float(v))
                for f in self._meta.fields if f.name not in ("id", "created_at")
                for v in [getattr(self, f.name)]}

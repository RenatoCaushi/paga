from django import forms
from django.contrib import admin

from .calendar_rules import moved_days
from .models import (Deadline, Holiday, LaborYear, MaternityYear, NewsItem, NewsKeyword, NewsSource, NoticeYear,
                     SelfEmployedYear, Subscriber, TaxBand, TaxYear)


class TaxBandFormSet(forms.BaseInlineFormSet):
    """Fashat duhet të nisin nga 0, të jenë të njëpasnjëshme dhe vetëm e fundit pa kufi."""

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        bands = sorted(
            (f.cleaned_data for f in self.forms
             if f.cleaned_data and not f.cleaned_data.get("DELETE")),
            key=lambda b: b["from_base"])
        if not bands:
            raise forms.ValidationError("Shto të paktën një fashë tatimore.")
        if bands[0]["from_base"] != 0:
            raise forms.ValidationError("Fasha e parë duhet të nisë nga 0.")
        for prev, nxt in zip(bands, bands[1:]):
            if prev["to_base"] is None:
                raise forms.ValidationError("Vetëm fasha e fundit mund të jetë pa kufi të sipërm.")
            if prev["to_base"] != nxt["from_base"]:
                raise forms.ValidationError(
                    f"Fashat duhet të jenë të njëpasnjëshme: {prev['to_base']:,} ≠ {nxt['from_base']:,}.")
        if bands[-1]["to_base"] is not None:
            raise forms.ValidationError("Fasha e fundit duhet të jetë pa kufi të sipërm (lëre bosh 'deri').")
        for b in bands:
            if b["to_base"] is not None and b["to_base"] <= b["from_base"]:
                raise forms.ValidationError("Çdo fashë duhet të ketë 'deri' më të madh se 'nga'.")
            if not 0 <= b["rate"] < 1:
                raise forms.ValidationError("Norma shkruhet si thyesë, p.sh. 0.13 për 13%.")


class TaxBandInline(admin.TabularInline):
    model = TaxBand
    formset = TaxBandFormSet
    extra = 0
    min_num = 1


@admin.register(TaxYear)
class TaxYearAdmin(admin.ModelAdmin):
    list_display = ("year", "is_active", "active_since", "min_wage", "social_cap", "tax_free_up_to", "bands_summary")
    list_filter = ("is_active",)
    readonly_fields = ("active_since",)
    inlines = [TaxBandInline]
    fieldsets = (
        (None, {"fields": ("year", "is_active", "active_since")}),
        ("Sigurimet", {"fields": ("min_wage", "social_cap", "social_employee",
                                  "social_employer", "health_employee", "health_employer")}),
        ("Tatimi mbi të ardhurat (mujor, neni 22)", {"fields": (
            "tax_free_up_to", "mid_band_up_to", "deduction_mid", "deduction_high")}),
        ("Njoftimi në faqe për vitin e ri", {"fields": ("announcement", "source_url")}),
    )

    @admin.display(description="Fashat")
    def bands_summary(self, obj):
        return "; ".join(str(b) for b in obj.bands.all())


@admin.register(Subscriber)
class SubscriberAdmin(admin.ModelAdmin):
    list_display = ("email", "confirmed", "created_at", "confirmed_at",
                    "deadline_reminder_sent_at", "rates_email_sent_at")
    list_filter = ("confirmed",)
    search_fields = ("email",)
    readonly_fields = [f.name for f in Subscriber._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(LaborYear)
class LaborYearAdmin(admin.ModelAdmin):
    list_display = ("year", "monthly_hours", "min_hourly_wage", "overtime_pct",
                    "overtime_rest_holiday_pct", "evening_pct", "night_pct")
    fieldsets = (
        (None, {"fields": ("year", "monthly_hours", "min_hourly_wage")}),
        ("Koha e punës", {"fields": ("normal_week_hours", "max_week_hours", "max_overtime_year")}),
        ("Shtesat mbi pagë (si thyesë: 0.25 = 25%)", {"fields": (
            "overtime_pct", "overtime_rest_holiday_pct", "rest_day_pct", "holiday_pct",
            "evening_pct", "night_pct")}),
    )


@admin.register(NoticeYear)
class NoticeYearAdmin(admin.ModelAdmin):
    list_display = ("year", "band1_notice_weeks", "band2_notice_months", "band3_notice_months",
                    "band4_notice_months", "severance_days_per_year", "days_per_month")
    fieldsets = (
        (None, {"fields": ("year",)}),
        ("Koha e provës", {"fields": ("probation_months", "probation_notice_days")}),
        ("Afati i njoftimit (neni 143)", {"fields": (
            "band1_months", "band1_notice_weeks", "band2_months", "band2_notice_months",
            "band3_months", "band3_notice_months", "band4_notice_months", "job_search_hours_week")}),
        ("Shpërblimi për vjetërsi (neni 145)", {"fields": (
            "severance_min_years", "severance_days_per_year", "days_per_month")}),
        ("Dëmshpërblime", {"fields": (
            "procedure_penalty_months", "unjust_max_months", "walkout_liability_weeks", "lawsuit_days")}),
    )


@admin.register(Holiday)
class HolidayAdmin(admin.ModelAdmin):
    list_display = ("date", "name", "is_provisional", "day_off")
    list_filter = ("is_provisional",)
    date_hierarchy = "date"
    search_fields = ("name",)

    @admin.display(description="Dita e pushimit (llogaritur)")
    def day_off(self, obj):
        dates = Holiday.objects.filter(date__year=obj.date.year).values_list("date", flat=True)
        moved = moved_days(list(dates)).get(obj.date)
        return f"{moved:%d.%m.%Y}" if moved else "e njëjta ditë"


@admin.register(Deadline)
class DeadlineAdmin(admin.ModelAdmin):
    list_display = ("year", "sort_order", "when", "title", "basis")
    list_filter = ("year",)
    list_editable = ("sort_order",)


@admin.register(SelfEmployedYear)
class SelfEmployedYearAdmin(admin.ModelAdmin):
    list_display = ("year", "zero_tax_turnover", "zero_tax_until", "social_rate", "health_rate",
                    "vat_threshold", "vat_rate", "vat_rate_is_active")
    fieldsets = (
        (None, {"fields": ("year",)}),
        ("Tatimi mbi të ardhurat (Ligji 29/2023, nenet 24 dhe 69)", {"fields": (
            "zero_tax_turnover", "zero_tax_until", "business_band_limit", "business_rate_1", "business_rate_2")}),
        ("Kontributet (VKM 77/2015; si thyesë: 0.23 = 23%)", {"fields": (
            "social_rate", "health_rate", "health_base_multiplier")}),
        ("TVSH", {"fields": ("vat_threshold", "vat_rate", "vat_rate_is_active")}),
        ("Punësim i fshehur (neni 12/1/ç)", {"fields": ("one_client_pct", "few_clients_pct", "few_clients_count")}),
        ("Shpenzime të supozuara (neni 14)", {"fields": ("deemed_expense_turnover", "deemed_expense_pct")}),
    )


@admin.register(NewsSource)
class NewsSourceAdmin(admin.ModelAdmin):
    list_display = ("name", "feed_url", "is_official", "skip_keyword_filter", "is_active", "last_checked_at",
                    "last_error")
    list_editable = ("skip_keyword_filter", "is_active")
    list_filter = ("is_official", "skip_keyword_filter", "is_active")
    readonly_fields = ("last_checked_at", "last_error")


@admin.register(NewsKeyword)
class NewsKeywordAdmin(admin.ModelAdmin):
    list_display = ("word", "is_active")
    list_editable = ("is_active",)
    search_fields = ("word",)


@admin.register(NewsItem)
class NewsItemAdmin(admin.ModelAdmin):
    """Lajmet vijnë nga RSS; në admin mund vetëm t'i shohësh ose t'i fshish."""
    list_display = ("title", "source", "published")
    list_filter = ("source",)
    search_fields = ("title",)
    date_hierarchy = "published"
    readonly_fields = ("source", "title", "link", "published", "summary", "added_at")

    def has_add_permission(self, request):
        return False


@admin.register(MaternityYear)
class MaternityYearAdmin(admin.ModelAdmin):
    list_display = ("year", "total_days_single", "high_after_days", "high_pct", "low_pct",
                    "grant_pct", "days_divisor")
    fieldsets = (
        (None, {"fields": ("year",)}),
        ("Kohëzgjatja (Ligji 7703, neni 27; Kodi i Punës, neni 104)", {"fields": (
            "total_days_single", "total_days_multiple", "before_days_single", "before_days_multiple",
            "after_min_days")}),
        ("Pagesa (si thyesë: 0.80 = 80%)", {"fields": ("high_after_days", "high_pct", "low_pct", "days_divisor")}),
        ("Kushtet dhe shpërblimi për lindje (nenet 27 dhe 29)", {"fields": (
            "insured_months_required", "previous_child_months", "grant_pct")}),
    )

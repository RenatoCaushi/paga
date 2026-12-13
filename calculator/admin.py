from django.contrib import admin

from .models import LaborYear, MaternityYear, NoticeYear, Subscriber, TaxYear


@admin.register(TaxYear)
class TaxYearAdmin(admin.ModelAdmin):
    list_display = ("year", "min_wage", "social_cap", "tax_free_up_to",
                    "bracket_limit", "tax_rate_1", "tax_rate_2")
    fieldsets = (
        (None, {"fields": ("year",)}),
        ("Sigurimet", {"fields": ("min_wage", "social_cap", "social_employee",
                                  "social_employer", "health_employee", "health_employer")}),
        ("Tatimi mbi të ardhurat (mujor)", {"fields": (
            "tax_free_up_to", "mid_band_up_to", "deduction_mid", "deduction_high",
            "bracket_limit", "tax_rate_1", "tax_rate_2")}),
    )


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

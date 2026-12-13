from django.contrib import admin

from .models import LaborYear, Subscriber, TaxYear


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

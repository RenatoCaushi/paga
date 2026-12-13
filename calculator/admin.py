from django.contrib import admin

from .models import TaxYear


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

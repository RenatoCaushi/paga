from decimal import Decimal

from django.db import models


class TaxYear(models.Model):
    """Normat e pagës për një vit (një rresht për vit, të ndryshueshme në admin).

    Burimi ligjor: Ligji 29/2023 "Për tatimin mbi të ardhurat", neni 22 (zbritjet
    mujore) dhe neni 24 (13% deri në bazë vjetore 2 040 000, 23% mbi të).
    """

    year = models.PositiveIntegerField("Viti", unique=True)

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
    bracket_limit = models.PositiveIntegerField(
        "Kufiri mujor i bazës për 13%", default=170_000,
        help_text="Baza vjetore 2 040 000 / 12. Mbi këtë bazë zbatohet norma e dytë.",
    )
    tax_rate_1 = models.DecimalField("Norma 1", max_digits=5, decimal_places=4, default=Decimal("0.13"))
    tax_rate_2 = models.DecimalField("Norma 2", max_digits=5, decimal_places=4, default=Decimal("0.23"))

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year"]
        verbose_name = "Normat e vitit"
        verbose_name_plural = "Normat e viteve"

    def __str__(self):
        return f"Normat {self.year}"

    def as_rates(self):
        """Kthen normat si dict me numra të thjeshtë, për payroll.py."""
        names = [
            "year", "min_wage", "social_cap", "social_employee", "social_employer",
            "health_employee", "health_employer", "tax_free_up_to", "mid_band_up_to",
            "deduction_mid", "deduction_high", "bracket_limit", "tax_rate_1", "tax_rate_2",
        ]
        return {n: (float(v) if not isinstance(v, int) else v)
                for n in names for v in [getattr(self, n)]}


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

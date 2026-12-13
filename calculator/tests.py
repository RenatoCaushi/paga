from django.test import TestCase
from django.urls import reverse

from .models import TaxYear
from .payroll import DEFAULT_RATES, get_rates, gross_to_net, income_tax, min_net, net_to_gross

R = DEFAULT_RATES


class GrossToNetTests(TestCase):
    """Vlerat e pritura janë llogaritur me dorë sipas Ligjit 29/2023, nenet 22 dhe 24."""

    def check(self, gross, social, health, tax, net):
        r = gross_to_net(gross, R)
        self.assertEqual(
            (r["social_employee"], r["health_employee"], r["tax"], r["net"]),
            (social, health, tax, net),
        )

    def test_50k_min_wage_no_tax(self):
        self.check(50_000, 4_750, 850, 0, 44_400)

    def test_55k_mid_band_deducts_35k(self):
        # (55 000 − 35 000) × 13% = 2 600
        self.check(55_000, 5_225, 935, 2_600, 46_240)

    def test_60k_mid_band_upper_edge(self):
        # (60 000 − 35 000) × 13% = 3 250
        self.check(60_000, 5_700, 1_020, 3_250, 50_030)

    def test_60001_switches_to_30k_deduction(self):
        self.assertAlmostEqual(income_tax(60_001, R), 30_001 * 0.13)

    def test_100k(self):
        self.check(100_000, 9_500, 1_700, 9_100, 79_700)

    def test_170k(self):
        self.check(170_000, 16_150, 2_890, 18_200, 132_760)

    def test_200k_top_of_13_percent(self):
        # baza 170 000 × 13% = 22 100; sigurimet shoqërore me tavan 186 416
        self.check(200_000, 17_710, 3_400, 22_100, 156_790)

    def test_300k_23_percent_above_200k(self):
        # 22 100 + (300 000 − 200 000) × 23% = 45 100
        self.check(300_000, 17_710, 5_100, 45_100, 232_090)

    def test_employer_cost(self):
        r = gross_to_net(100_000, R)
        self.assertEqual(r["social_employer"], 15_000)
        self.assertEqual(r["health_employer"], 1_700)
        self.assertEqual(r["employer_cost"], 116_700)


class NetToGrossTests(TestCase):
    def test_round_trip_listed_salaries(self):
        for gross in (50_000, 55_000, 60_000, 100_000, 170_000, 200_000, 300_000):
            net = gross_to_net(gross, R)["net"]
            found = net_to_gross(net, R)
            # Dy bruto fqinje mund të japin të njëjtën neto të rrumbullakosur.
            self.assertLessEqual(abs(found - gross), 1, gross)
            self.assertEqual(gross_to_net(found, R)["net"], net, gross)

    def test_every_net_reachable_across_band_jumps(self):
        # Neto bie në 50 001 dhe 60 001; çdo neto e plotë duhet të gjejë bruto.
        for net in range(min_net(R), 52_000):
            gross = net_to_gross(net, R)
            self.assertIsNotNone(gross, net)
            self.assertEqual(gross_to_net(gross, R)["net"], net, net)

    def test_picks_lowest_gross_when_two_exist(self):
        # neto 49 500 arrihet edhe nën 60 000 edhe mbi 60 000
        gross = net_to_gross(49_500, R)
        self.assertLessEqual(gross, 60_000)

    def test_large_salaries(self):
        for net in (100_000, 156_790, 232_090, 1_000_000):
            self.assertEqual(gross_to_net(net_to_gross(net, R), R)["net"], net)

    def test_too_low_returns_none(self):
        self.assertIsNone(net_to_gross(min_net(R) - 1, R))


class TaxYearModelTests(TestCase):
    def test_migration_seeds_2026_with_default_rates(self):
        self.assertEqual(TaxYear.objects.get(year=2026).as_rates(), DEFAULT_RATES)

    def test_get_rates_uses_latest_year_not_in_future(self):
        TaxYear.objects.create(year=2027, min_wage=55_000)
        self.assertEqual(get_rates(2026)["min_wage"], 50_000)
        self.assertEqual(get_rates(2027)["min_wage"], 55_000)
        self.assertEqual(get_rates(2030)["year"], 2027)

    def test_admin_change_is_used_by_view(self):
        TaxYear.objects.filter(year=2026).update(tax_free_up_to=70_000, mid_band_up_to=70_000)
        resp = self.client.get(reverse("index"), {"amount": "65000"}, )
        self.assertEqual(resp.context["result"]["tax"], 0)


class IndexViewTests(TestCase):
    def test_gross_mode(self):
        resp = self.client.get(reverse("index"), {"mode": "gross", "amount": "100,000"})
        self.assertEqual(resp.context["result"]["net"], 79_700)

    def test_net_mode(self):
        resp = self.client.get(reverse("index"), {"mode": "net", "amount": "79700"})
        self.assertEqual(resp.context["result"]["gross"], 100_000)

    def test_below_min_wage(self):
        resp = self.client.get(reverse("index"), {"amount": "30000"})
        self.assertIsNone(resp.context["result"])
        self.assertIn("pagën minimale", resp.context["error"])

    def test_invalid_number(self):
        resp = self.client.get(reverse("index"), {"amount": "abc"})
        self.assertEqual(resp.context["error"], "Shkruaj një numër të vlefshëm.")

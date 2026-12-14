import os
from decimal import Decimal
from datetime import date, timedelta
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse, reverse_lazy
from django.utils import timezone

from .checker import check_payslip
from .emails import make_token, send_due_emails
from .labor import DEFAULT_LABOR, net_effect, overtime_pay, warnings_for
from .maternity import DEFAULT_MATERNITY, calculate as calculate_maternity
from .models import LaborYear, MaternityYear, NoticeYear, SelfEmployedYear, Subscriber, TaxYear
from .selfemployed import DEFAULT_SELF_EMPLOYED, calculate as calculate_self_employed, next_year_rules
from .notice import DEFAULT_NOTICE, calculate as calculate_notice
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


def _active_2027(**fields):
    """Zëvendëson rreshtin joaktiv 2027 të migrimit me një vit aktiv (për testet e vjetra)."""
    TaxYear.objects.filter(year=2027).delete()
    return TaxYear.objects.create(year=2027, **fields)


class TaxYearModelTests(TestCase):
    def test_migration_seeds_2026_with_default_rates(self):
        self.assertEqual(TaxYear.objects.get(year=2026).as_rates(), DEFAULT_RATES)

    def test_get_rates_uses_latest_year_not_in_future(self):
        _active_2027(min_wage=55_000)
        self.assertEqual(get_rates(2026)["min_wage"], 50_000)
        self.assertEqual(get_rates(2027)["min_wage"], 55_000)
        self.assertEqual(get_rates(2030)["year"], 2027)

    def test_admin_change_is_used_by_view(self):
        TaxYear.objects.filter(year=2026).update(tax_free_up_to=70_000, mid_band_up_to=70_000)
        resp = self.client.get(reverse("index"), {"amount": "65000"}, )
        self.assertEqual(resp.context["result"]["tax"], 0)


class TaxBands2027Tests(TestCase):
    """Fashat 2027 (paketa fiskale, ende joaktive): 13% / 23% / 30% mbi bazën mujore."""

    def setUp(self):
        TaxYear.objects.filter(year=2026).update(active_since=timezone.now() - timedelta(days=365))
        self.y2027 = TaxYear.objects.get(year=2027)
        self.r27 = self.y2027.as_rates()

    def test_2027_seeded_inactive_with_three_bands(self):
        self.assertFalse(self.y2027.is_active)
        self.assertIsNone(self.y2027.active_since)
        self.assertEqual(self.r27["bands"], [(0, 270_000, 0.13), (270_000, 670_000, 0.23), (670_000, None, 0.30)])
        self.assertEqual(self.r27["min_wage"], 50_000)  # kopjuar nga 2026

    def test_inactive_year_is_not_used(self):
        self.assertEqual(get_rates(2027)["year"], 2026)
        self.assertEqual(get_rates(2027)["bands"], DEFAULT_RATES["bands"])

    def test_2027_tax_by_gross(self):
        for gross, tax_2027, tax_2026 in (
            (250_000, 28_600, 33_600),    # baza 220 000: 13% e gjitha
            (300_000, 35_100, 45_100),    # baza 270 000: kufiri i 13%
            (700_000, 127_100, 137_100),  # 35 100 + 400 000 × 23% (si në relacion)
            (800_000, 157_100, 160_100),  # 127 100 + 100 000 × 30%
        ):
            with self.subTest(gross=gross):
                self.assertAlmostEqual(income_tax(gross, self.r27), tax_2027, places=6)
                self.assertAlmostEqual(income_tax(gross, DEFAULT_RATES), tax_2026, places=6)

    def test_2027_net_and_net_to_gross(self):
        r = gross_to_net(800_000, self.r27)
        self.assertEqual(r["tax"], 157_100)
        self.assertEqual(r["net"], 800_000 - 17_710 - 13_600 - 157_100)
        self.assertIn(net_to_gross(r["net"], self.r27), (799_999, 800_000))

    def test_activation_switches_rates_and_sends_rates_email(self):
        _confirmed(salary=800_000, days_ago=30)
        self.assertEqual(send_due_emails(date(2026, 12, 20))["rates_emails"], 0)
        self.y2027.is_active = True
        self.y2027.save()
        self.assertIsNotNone(self.y2027.active_since)
        self.assertEqual(get_rates(2027)["bands"][-1], (670_000, None, 0.30))
        self.assertEqual(get_rates(2026)["year"], 2026)
        self.assertEqual(send_due_emails(date(2026, 12, 20))["rates_emails"], 1)
        self.assertIn("2027", mail.outbox[0].body)
        self.y2027.is_active = False
        self.y2027.save()
        self.assertIsNone(self.y2027.active_since)

    def test_admin_band_validation(self):
        from django.forms import inlineformset_factory
        from .admin import TaxBandFormSet
        from .models import TaxBand
        FormSet = inlineformset_factory(TaxYear, TaxBand, formset=TaxBandFormSet,
                                        fields=("from_base", "to_base", "rate"), extra=0)

        def check(rows):
            data = {"bands-TOTAL_FORMS": len(rows), "bands-INITIAL_FORMS": 0}
            for i, (lo, hi, rate) in enumerate(rows):
                data.update({f"bands-{i}-from_base": lo, f"bands-{i}-to_base": "" if hi is None else hi,
                             f"bands-{i}-rate": rate})
            return FormSet(data, instance=TaxYear(year=2030), prefix="bands").is_valid()

        self.assertTrue(check([(0, 270_000, "0.13"), (270_000, 670_000, "0.23"), (670_000, None, "0.30")]))
        self.assertFalse(check([]))                                          # pa fasha
        self.assertFalse(check([(1, None, "0.13")]))                          # nuk nis nga 0
        self.assertFalse(check([(0, 100, "0.13"), (200, None, "0.23")]))      # boshllëk
        self.assertFalse(check([(0, 100, "0.13"), (100, 200, "0.23")]))       # e fundit me kufi
        self.assertFalse(check([(0, None, "13")]))                            # norma si përqindje

    def test_december_note(self):
        from .context_processors import upcoming_tax_change
        self.assertEqual(upcoming_tax_change(date(2026, 12, 13)), self.y2027)
        self.assertIsNone(upcoming_tax_change(date(2026, 11, 30)))
        self.assertIsNone(upcoming_tax_change(date(2027, 1, 5)))
        with mock.patch("calculator.context_processors.timezone.localdate", return_value=date(2026, 12, 13)):
            resp = self.client.get(reverse("index"))
        self.assertContains(resp, "Nga 1 janari 2027 ndryshon tatimi mbi pagat.")
        self.assertContains(resp, "30% mbi 700 000")
        self.assertContains(resp, 'href="https://alprofitconsult.al/projektligjet-e-paketes-fiskale-2027/"')
        with mock.patch("calculator.context_processors.timezone.localdate", return_value=date(2027, 1, 5)):
            self.assertNotContains(self.client.get(reverse("index")), "ndryshon tatimi mbi pagat")

    def test_admin_pages_render(self):
        from django.contrib.auth.models import User
        self.client.force_login(User.objects.create_superuser("admin", "a@example.com", "x"))
        for url in (reverse("admin:calculator_taxyear_changelist"),
                    reverse("admin:calculator_taxyear_change", args=[self.y2027.pk]),
                    reverse("admin:calculator_taxyear_add")):
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
        self.assertContains(self.client.get(reverse("admin:calculator_taxyear_change", args=[self.y2027.pk])),
                            'value="670000"')

    def test_index_lists_active_bands(self):
        self.assertContains(self.client.get(reverse("index")), "13% deri në 170,000 lekë; 23% mbi 170,000 lekë.")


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


class PayslipCheckerTests(TestCase):
    def test_payslip_rows_match_and_highlight_difference(self):
        c = check_payslip(100_000, R, social=9_500, health=1_701, tax=9_750)
        statuses = [(row["status"], row["diff"]) for row in c["rows"]]
        self.assertEqual(statuses, [("ok", 0), ("ok", 1), ("over", 650)])
        self.assertFalse(c["rows_ok"])

    def test_no_payslip_values_means_nothing_to_compare(self):
        c = check_payslip(100_000, R)
        self.assertFalse(c["rows_entered"])
        self.assertIsNone(c["received"])

    def test_undeclared_cash_losses(self):
        # deklaruar 50 000 bruto, merr 79 700 = neto e 100 000 bruto
        r = check_payslip(50_000, R, received=79_700)["received"]
        self.assertEqual(r["status"], "more")
        self.assertEqual(r["real_gross"], 100_000)
        self.assertEqual(r["undeclared_gross"], 50_000)
        self.assertEqual(r["lost_social_monthly"], 12_250)  # 50 000 × (9.5% + 15%)
        self.assertEqual(r["pension"], [(10, 5_000), (20, 10_000), (30, 15_000)])
        # baza neto: 79 700 − 44 400 = 35 300
        self.assertEqual(r["maternity"], [(80, 28_240), (50, 17_650)])
        self.assertEqual(r["sick"], [(70, 24_710), (80, 28_240)])

    def test_pension_gap_capped_at_contribution_ceiling(self):
        r = check_payslip(50_000, R, received=1_000_000)["received"]
        self.assertTrue(r["capped"])
        self.assertEqual(r["insured_gap"], 186_416 - 50_000)

    def test_received_matches_or_less(self):
        self.assertEqual(check_payslip(100_000, R, received=79_701)["received"]["status"], "match")
        self.assertEqual(check_payslip(100_000, R, received=70_000)["received"]["status"], "less")


class PayslipViewTests(TestCase):
    url = reverse_lazy("payslip")

    def test_get_shows_form_and_official_links(self):
        resp = self.client.get(self.url)
        self.assertContains(resp, "A është e saktë paga ime?")
        self.assertContains(resp, "inspektoriatipunes.gov.al")
        self.assertContains(resp, "e-albania.al")

    def test_post_calculates_without_storing_anything(self):
        before = TaxYear.objects.count()
        resp = self.client.post(self.url, {"declared_gross": "50,000", "received": "79 700"})
        self.assertEqual(resp.context["check"]["received"]["undeclared_gross"], 50_000)
        self.assertContains(resp, "15,000 lekë")
        self.assertContains(resp, "VLERËSIM")
        self.assertEqual(TaxYear.objects.count(), before)
        self.assertIn("no-store", resp["Cache-Control"])

    def test_amounts_are_whole_lek_without_dot_zero(self):
        resp = self.client.post(self.url, {"declared_gross": "50000", "received": "79700",
                                           "social": "4750", "tax": "0"})
        self.assertContains(resp, "50,000 lekë bruto në muaj")
        self.assertNotRegex(resp.content.decode(), r"\d\.0\b")

    def test_validation_errors(self):
        resp = self.client.post(self.url, {"declared_gross": "20000", "tax": "abc"})
        self.assertIsNone(resp.context["check"])
        self.assertIn("declared_gross", resp.context["form"].errors)
        self.assertIn("tax", resp.context["form"].errors)


def _confirmed(email="ana@example.com", salary=150_000, days_ago=1):
    sub = Subscriber.objects.create(email=email, gross_salary=salary, confirmed=True)
    Subscriber.objects.filter(pk=sub.pk).update(confirmed_at=timezone.now() - timedelta(days=days_ago))
    sub.refresh_from_db()
    return sub


@override_settings(EMAIL_ENABLED=True)
class SubscribeFlowTests(TestCase):
    def test_subscribe_sends_confirmation_with_unsubscribe_link(self):
        resp = self.client.post(reverse("subscribe"), {"email": "Ana@Example.com", "gross_salary": "120,000"})
        self.assertContains(resp, "Kontrollo email-in")
        sub = Subscriber.objects.get()
        self.assertEqual((sub.email, sub.gross_salary, sub.confirmed), ("ana@example.com", 120_000, False))
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertIn("/abonohu/konfirmo/", msg.body)
        self.assertIn("/abonohu/cregjistrohu/", msg.body)
        self.assertIn("List-Unsubscribe", msg.extra_headers)

    def test_no_resend_within_ten_minutes(self):
        for _ in range(3):
            self.client.post(reverse("subscribe"), {"email": "ana@example.com"})
        self.assertEqual(len(mail.outbox), 1)

    def test_honeypot_stores_nothing(self):
        resp = self.client.post(reverse("subscribe"), {"email": "bot@example.com", "website": "spam"})
        self.assertContains(resp, "Kontrollo email-in")
        self.assertFalse(Subscriber.objects.exists())
        self.assertEqual(mail.outbox, [])

    def test_already_confirmed_gets_same_answer_and_no_email(self):
        _confirmed()
        resp = self.client.post(reverse("subscribe"), {"email": "ana@example.com", "gross_salary": "1"})
        self.assertContains(resp, "Kontrollo email-in")
        self.assertEqual(mail.outbox, [])
        self.assertEqual(Subscriber.objects.get().gross_salary, 150_000)

    def test_confirm_needs_post(self):
        sub = Subscriber.objects.create(email="ana@example.com")
        url = reverse("confirm", args=[make_token(sub.email, "confirm")])
        self.client.get(url)
        sub.refresh_from_db()
        self.assertFalse(sub.confirmed)
        self.client.post(url)
        sub.refresh_from_db()
        self.assertTrue(sub.confirmed)
        self.assertIsNotNone(sub.confirmed_at)

    def test_bad_tokens_rejected(self):
        Subscriber.objects.create(email="ana@example.com")
        resp = self.client.post(reverse("confirm", args=["fake"]))
        self.assertContains(resp, "nuk është e vlefshme")
        # tokeni i çregjistrimit nuk vlen për konfirmim
        resp = self.client.post(reverse("confirm", args=[make_token("ana@example.com", "unsubscribe")]))
        self.assertFalse(Subscriber.objects.get().confirmed)

    def test_unsubscribe_deletes_and_works_without_csrf(self):
        _confirmed()
        url = reverse("unsubscribe", args=[make_token("ana@example.com", "unsubscribe")])
        self.client.get(url)
        self.assertTrue(Subscriber.objects.exists())
        csrf_client = Client(enforce_csrf_checks=True)
        self.assertEqual(csrf_client.post(url).status_code, 200)
        self.assertFalse(Subscriber.objects.exists())

    def test_privacy_page(self):
        self.assertContains(self.client.get(reverse("privacy")), "fshihen plotësisht")


@override_settings(EMAIL_ENABLED=True)
class CronEndpointTests(TestCase):
    url = reverse_lazy("cron_send_emails")

    def test_disabled_without_token(self):
        with mock.patch.dict(os.environ, {"SYNC_TOKEN": ""}):
            self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_wrong_token(self):
        with mock.patch.dict(os.environ, {"SYNC_TOKEN": "secret"}):
            self.assertEqual(self.client.get(self.url, {"token": "nope"}).status_code, 403)
            self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_correct_token_header_or_query_env_is_stripped(self):
        with mock.patch.dict(os.environ, {"SYNC_TOKEN": "  secret\n"}):
            resp = self.client.get(self.url, headers={"X-Sync-Token": "secret"})
            self.assertEqual(resp.status_code, 200)
            self.assertIn("deadline_reminders", resp.json())
            self.assertEqual(self.client.post(self.url + "?token=secret").status_code, 200)


class DueEmailTests(TestCase):
    def setUp(self):
        # Në prodhim rreshti 2026 ekziston para çdo abonenti.
        TaxYear.objects.filter(year=2026).update(created_at=timezone.now() - timedelta(days=365),
                                                 active_since=timezone.now() - timedelta(days=365))
    def test_deadline_reminder_once_inside_window(self):
        _confirmed(salary=150_000)
        self.assertEqual(send_due_emails(date(2027, 3, 1))["deadline_reminders"], 0)
        self.assertEqual(send_due_emails(date(2027, 3, 20))["deadline_reminders"], 1)
        body = mail.outbox[0].body
        self.assertIn("31.03.2027", body)
        self.assertIn("vitin 2026", body)
        self.assertIn("TË DETYROHESH", body)  # 150 000 × 12 > 1 200 000
        self.assertIn("/abonohu/cregjistrohu/", body)
        self.assertEqual(send_due_emails(date(2027, 3, 25))["deadline_reminders"], 0)

    def test_deadline_reminder_ignores_unconfirmed(self):
        Subscriber.objects.create(email="x@example.com")
        self.assertEqual(send_due_emails(date(2027, 3, 20))["deadline_reminders"], 0)

    def test_rates_email_after_new_tax_year(self):
        _confirmed(salary=100_000)
        self.assertEqual(send_due_emails(date(2026, 12, 13))["rates_emails"], 0)
        _active_2027(tax_free_up_to=60_000, mid_band_up_to=60_000)
        self.assertEqual(send_due_emails(date(2026, 12, 13))["rates_emails"], 1)
        body = mail.outbox[0].body
        self.assertIn("79,700", body)  # neto me normat 2026
        self.assertIn("2027", body)
        self.assertEqual(send_due_emails(date(2026, 12, 14))["rates_emails"], 0)

    def test_no_rates_email_for_backfilled_old_year(self):
        _confirmed()
        TaxYear.objects.create(year=2020)
        self.assertEqual(send_due_emails(date(2026, 12, 13))["rates_emails"], 0)

    def test_purges_old_unconfirmed(self):
        old = Subscriber.objects.create(email="old@example.com")
        noon = timezone.make_aware(timezone.datetime(2026, 12, 13, 12))  # "tani" i send_due_emails më 13.12
        Subscriber.objects.filter(pk=old.pk).update(created_at=noon - timedelta(days=8))
        new = Subscriber.objects.create(email="new@example.com")
        Subscriber.objects.filter(pk=new.pk).update(created_at=noon - timedelta(days=1))
        self.assertEqual(send_due_emails(date(2026, 12, 13))["purged_unconfirmed"], 1)
        self.assertEqual(list(Subscriber.objects.values_list("email", flat=True)), ["new@example.com"])

    def test_management_command(self):
        out = StringIO()
        call_command("send_due_emails", stdout=out)
        self.assertIn("rates_emails", out.getvalue())


class SeoTests(TestCase):
    def test_head_tags_on_home(self):
        resp = self.client.get(reverse("index"), {"amount": "100000"})
        for snippet in (
            '<link rel="canonical" href="https://llogaritpagen.onrender.com/">',  # pa query string
            'property="og:image" content="https://llogaritpagen.onrender.com/static/calculator/og-image.png"',
            'name="twitter:card" content="summary_large_image"',
            'property="og:title" content="Llogaritësi i Pagës · Shqipëri"',
            'calculator/favicon.svg',
        ):
            self.assertContains(resp, snippet)

    def test_payslip_has_own_title_and_canonical(self):
        resp = self.client.get(reverse("payslip"))
        self.assertContains(resp, "<title>A është e saktë paga ime?")
        self.assertContains(resp, 'href="https://llogaritpagen.onrender.com/a-eshte-e-sakte-paga-ime/"')

    def test_message_pages_are_noindex(self):
        resp = self.client.post(reverse("confirm", args=["bad"]))
        self.assertContains(resp, 'name="robots" content="noindex"')
        self.assertContains(resp, "<title>Lidhja nuk është e vlefshme · Llogaritësi i Pagës · Shqipëri</title>")

    def test_site_name_has_no_year_but_rates_text_does(self):
        resp = self.client.get(reverse("index"))
        html = resp.content.decode()
        for tag in ("<title>Llogaritësi i Pagës · Shqipëri</title>",
                    "<h1>Llogaritësi i Pagës · Shqipëri</h1>",
                    'property="og:title" content="Llogaritësi i Pagës · Shqipëri"',
                    'name="twitter:title" content="Llogaritësi i Pagës · Shqipëri"',
                    'property="og:site_name" content="Llogaritësi i Pagës · Shqipëri"'):
            self.assertIn(tag, html)
        self.assertNotRegex(html, r"(<title>|<h1>|og:title\" content=\"|twitter:title\" content=\")[^<\"]*2026")
        self.assertIn("bazohet në normat e 2026", html)
        self.assertIn("sipas normave të 2026", html)  # meta description
        payslip = self.client.get(reverse("payslip"))
        self.assertContains(payslip, "<title>A është e saktë paga ime? · Llogaritësi i Pagës · Shqipëri</title>")
        self.assertContains(self.client.get(reverse("privacy")),
                            "<title>Privatësia · Llogaritësi i Pagës · Shqipëri</title>")

    def test_robots_txt(self):
        resp = self.client.get("/robots.txt")
        self.assertEqual(resp["Content-Type"], "text/plain")
        self.assertContains(resp, "Disallow: /admin/")
        self.assertContains(resp, "Sitemap: https://llogaritpagen.onrender.com/sitemap.xml")

    def test_sitemap(self):
        resp = self.client.get("/sitemap.xml")
        self.assertEqual(resp.status_code, 200)
        for path in ("/", "/a-eshte-e-sakte-paga-ime/", "/privatesia/"):
            self.assertContains(resp, f"https://testserver{path}</loc>")
        self.assertNotContains(resp, "/cron/")

    def test_favicon_redirect(self):
        resp = self.client.get("/favicon.ico")
        self.assertEqual(resp.status_code, 301)
        self.assertTrue(resp["Location"].endswith("calculator/favicon.ico"))


class EmailToggleTests(TestCase):
    """Forma e abonimit shfaqet vetëm kur EMAIL_HOST është vendosur."""

    @override_settings(EMAIL_ENABLED=False)
    def test_hidden_and_disabled_without_email_host(self):
        resp = self.client.get(reverse("index"))
        self.assertNotContains(resp, "Më kujto me email")
        self.assertNotContains(resp, reverse("subscribe"))
        resp = self.client.post(reverse("subscribe"), {"email": "ana@example.com"})
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(Subscriber.objects.exists())

    @override_settings(EMAIL_ENABLED=True)
    def test_shown_with_email_host(self):
        resp = self.client.get(reverse("index"))
        self.assertContains(resp, "Më kujto me email")
        self.assertContains(resp, f'action="{reverse("subscribe")}"')

    @override_settings(EMAIL_ENABLED=False)
    def test_cron_skips_sending_without_email_host(self):
        _confirmed(days_ago=400)
        _active_2027()
        with mock.patch.dict(os.environ, {"SYNC_TOKEN": "secret"}):
            resp = self.client.get(reverse("cron_send_emails"), headers={"X-Sync-Token": "secret"})
        self.assertEqual(resp.json(), {"ok": True, "skipped": "EMAIL_HOST not set"})
        self.assertEqual(mail.outbox, [])
        self.assertIsNone(Subscriber.objects.get().rates_email_sent_at)

    def test_setting_follows_email_host_env(self):
        import importlib
        import config.settings as cfg
        for env, expected in (({"EMAIL_HOST": "smtp-relay.brevo.com"}, True), ({"EMAIL_HOST": "  "}, False)):
            with mock.patch.dict(os.environ, env):
                self.assertIs(importlib.reload(cfg).EMAIL_ENABLED, expected)
        importlib.reload(cfg)


class OvertimeCalcTests(TestCase):
    L = DEFAULT_LABOR
    H = 500  # 87 000 / 174

    def amounts(self, **hours):
        return {r["article"] + "|" + r["label"]: r["amount"] for r in overtime_pay(self.H, self.L, **hours)["rows"]}

    def test_overtime_normal_day_is_hour_plus_25(self):
        self.assertEqual(overtime_pay(self.H, self.L, ot_normal=10)["total"], 6_250)

    def test_overtime_rest_and_holiday_is_hour_plus_50_not_75(self):
        self.assertEqual(overtime_pay(self.H, self.L, ot_rest=2)["total"], 1_500)
        self.assertEqual(overtime_pay(self.H, self.L, ot_holiday=2)["total"], 1_500)

    def test_sunday_and_holiday_within_schedule_only_premium(self):
        self.assertEqual(overtime_pay(self.H, self.L, rest_day=8)["total"], 1_000)
        calc = overtime_pay(self.H, self.L, holiday=8)
        self.assertEqual(calc["total"], 1_000)
        self.assertEqual(calc["paid_rest_hours"], 8)  # neni 87/2

    def test_evening_and_night_premiums(self):
        self.assertEqual(overtime_pay(self.H, self.L, evening=3)["total"], 300)   # 20%
        self.assertEqual(overtime_pay(self.H, self.L, night=8)["total"], 2_000)   # 50%

    def test_combine_on_stacks_night_with_overtime(self):
        calc = overtime_pay(self.H, self.L, ot_normal=4, night=4, night_ot=4, combine=True)
        self.assertEqual(calc["total"], 2_500 + 1_000)  # 4×500×1.25 + 4×500×0.5

    def test_combine_off_pays_only_the_higher_premium(self):
        calc = overtime_pay(self.H, self.L, ot_normal=4, night=4, night_ot=4, combine=False)
        # 4×500×1.25 + diferenca (50% − 25%) = 2 500 + 500 → gjithsej shtesa 50%, jo 75%
        self.assertEqual(calc["total"], 3_000)
        # mbrëmja 20% < 25%: asgjë shtesë për orët shtesë
        calc = overtime_pay(self.H, self.L, ot_normal=3, evening=3, evening_ot=3, combine=False)
        self.assertEqual(calc["total"], 1_875)

    def test_full_month_example(self):
        calc = overtime_pay(self.H, self.L, ot_normal=10, night=8, night_ot=4, holiday=8)
        self.assertEqual(calc["total"], 9_250)
        self.assertEqual(net_effect(87_000, 9_250, DEFAULT_RATES), 7_012)

    def test_warnings(self):
        self.assertTrue(any("minimale orare" in w for w in warnings_for(250, self.L, 0)))
        self.assertEqual(warnings_for(500, self.L, 10), [])
        self.assertTrue(any("48 orë" in w for w in warnings_for(500, self.L, 40)))


class OvertimeViewTests(TestCase):
    url = reverse_lazy("overtime")

    def test_get_has_seo_menu_and_based_on(self):
        resp = self.client.get(self.url)
        self.assertContains(resp, "<title>Orë shtesë dhe festa · Llogaritësi i Pagës · Shqipëri</title>")
        self.assertContains(resp, 'class="active">Orë shtesë dhe festa</a>')
        self.assertContains(resp, "Bazuar në:")
        self.assertContains(resp, "gjykata.gov.al")
        self.assertContains(resp, "Kombino shtesën e natës me orët shtesë")
        self.assertTrue(resp.context["form"]["combine"].value())  # aktiv si parazgjedhje
        self.assertContains(self.client.get("/sitemap.xml"), "/ore-shtese-dhe-festa/</loc>")

    def test_post_monthly(self):
        before = (TaxYear.objects.count(), LaborYear.objects.count(), Subscriber.objects.count())
        resp = self.client.post(self.url, {"pay_mode": "monthly", "pay": "87,000", "ot_normal": "10",
                                           "night": "8", "night_ot": "4", "holiday": "8", "combine": "on"})
        r = resp.context["result"]
        self.assertEqual((r["total"], r["net"], r["paid_rest_hours"]), (9_250, 7_012, 8))
        self.assertContains(resp, "9,250 lekë bruto")
        self.assertIn("no-store", resp["Cache-Control"])
        self.assertEqual(before, (TaxYear.objects.count(), LaborYear.objects.count(), Subscriber.objects.count()))

    def test_post_hourly_and_unchecked_combine(self):
        resp = self.client.post(self.url, {"pay_mode": "hourly", "pay": "500", "ot_normal": "4",
                                           "night": "4", "night_ot": "4"})
        r = resp.context["result"]
        self.assertFalse(r["combine"])
        self.assertEqual(r["total"], 3_000)
        self.assertEqual(r["monthly"], 87_000)

    def test_half_hours_with_comma(self):
        resp = self.client.post(self.url, {"pay_mode": "hourly", "pay": "500", "ot_normal": "2,5"})
        self.assertEqual(resp.context["result"]["total"], 1_563)  # 2.5×500×1.25 = 1 562.5

    def test_validation(self):
        resp = self.client.post(self.url, {"pay_mode": "monthly", "pay": "87000",
                                           "night": "2", "night_ot": "3", "ot_normal": "x"})
        errors = resp.context["form"].errors
        self.assertIn("night_ot", errors)
        self.assertIn("ot_normal", errors)
        self.assertIsNone(resp.context["result"])

    def test_admin_rates_are_used(self):
        LaborYear.objects.filter(year=2026).update(overtime_pct=Decimal("0.40"))
        resp = self.client.post(self.url, {"pay_mode": "hourly", "pay": "500", "ot_normal": "10"})
        self.assertEqual(resp.context["result"]["total"], 7_000)

    def test_existing_tools_have_based_on(self):
        self.assertContains(self.client.get(reverse("index")), "Bazuar në:")
        self.assertContains(self.client.get(reverse("payslip")), "Bazuar në:")


class OvertimeDisplayFixTests(TestCase):
    url = reverse_lazy("overtime")

    def test_hourly_rate_without_dot_zero(self):
        resp = self.client.post(self.url, {"pay_mode": "monthly", "pay": "87000", "ot_normal": "1"})
        self.assertContains(resp, "Paga orare: 500 lekë/orë")
        self.assertNotContains(resp, "500.0")

    def test_hourly_rate_keeps_needed_decimal(self):
        resp = self.client.post(self.url, {"pay_mode": "monthly", "pay": "50000", "ot_normal": "1"})
        self.assertContains(resp, "Paga orare: 287.4 lekë/orë")

    def test_warning_numbers_without_dot_zero(self):
        self.assertIn("(250 lekë)", warnings_for(250, DEFAULT_LABOR, 0)[0])

    def test_double_count_hint_under_both_fields(self):
        resp = self.client.get(self.url)
        self.assertContains(resp, "Këto orë janë të përfshira te orët shtesë më lart, mos i numëro dy herë.", count=2)


class NoticeCalcTests(TestCase):
    R = DEFAULT_NOTICE

    def calc(self, start, notice_date, monthly=100_000, by_employer=True, **kw):
        return calculate_notice(start=start, notice_date=notice_date, monthly=monthly,
                                by_employer=by_employer, r=self.R, **kw)

    def period(self, start, notice_date, **kw):
        n = self.calc(start, notice_date, **kw)["notice"]
        return n["unit"], n["amount"], n["end"]

    def test_bands_and_edges(self):
        s = date(2020, 1, 1)
        self.assertEqual(self.period(s, date(2020, 7, 1))[:2], ("week", 2))     # saktë 6 muaj
        self.assertEqual(self.period(s, date(2020, 7, 2))[:2], ("month", 1))    # mbi 6 muaj
        self.assertEqual(self.period(s, date(2022, 1, 1))[:2], ("month", 1))    # saktë 2 vjet
        self.assertEqual(self.period(s, date(2022, 1, 2))[:2], ("month", 2))
        self.assertEqual(self.period(s, date(2025, 1, 1))[:2], ("month", 2))    # saktë 5 vjet
        self.assertEqual(self.period(s, date(2025, 1, 2))[:2], ("month", 3))

    def test_end_extends_to_end_of_week_or_month(self):
        # 01.05.2026 (e premte) + 2 javë = 15.05 -> e diela 17.05
        self.assertEqual(self.period(date(2026, 1, 1), date(2026, 5, 1))[2], date(2026, 5, 17))
        # 13.12.2026 + 1 muaj = 13.01.2027 -> 31.01.2027
        self.assertEqual(self.period(date(2025, 1, 1), date(2026, 12, 13))[2], date(2027, 1, 31))

    def test_probation_five_days_only_when_checked_and_within_3_months(self):
        s, n = date(2026, 11, 1), date(2026, 12, 13)
        self.assertEqual(self.period(s, n, probation=True), ("day", 5, date(2026, 12, 18)))
        self.assertEqual(self.period(s, n)[:2], ("week", 2))
        self.assertEqual(self.period(date(2026, 1, 1), n, probation=True)[:2], ("month", 1))

    def test_severance_counts_full_years_to_end_of_notice(self):
        r = self.calc(date(2019, 3, 10), date(2026, 12, 13))
        self.assertEqual(r["notice"]["end"], date(2027, 3, 31))
        self.assertEqual(r["severance"], {"years": 8, "per_year": 50_000, "total": 400_000})

    def test_notice_not_respected_ends_immediately(self):
        r = self.calc(date(2019, 3, 10), date(2026, 12, 13), notice_not_respected=True, procedure_not_followed=True)
        self.assertFalse(r["notice"]["respected"])
        self.assertEqual(r["severance"]["years"], 7)
        self.assertEqual([c["amount"] for c in r["claims"]], [300_000, 200_000])
        self.assertEqual(r["total"], 300_000 + 200_000 + 350_000)

    def test_no_severance_cases(self):
        # 01.01.2024: me 2 muaj njoftim arrin 3 vjet deri më 28.02.2027 -> përfiton
        self.assertEqual(self.calc(date(2024, 1, 1), date(2026, 12, 13))["severance"]["years"], 3)
        self.assertIsNone(self.calc(date(2024, 6, 1), date(2026, 12, 13))["severance"])        # < 3 vjet
        self.assertIsNone(self.calc(date(2010, 1, 1), date(2026, 12, 13), by_employer=False)["severance"])
        r = self.calc(date(2010, 1, 1), date(2026, 12, 13), misconduct=True)
        self.assertIsNone(r["severance"])
        self.assertIsNone(r["notice"])

    def test_week_pay_and_unjust_max(self):
        r = self.calc(date(2026, 1, 1), date(2026, 5, 1), notice_not_respected=True)
        self.assertEqual(r["notice"]["pay"], 46_154)   # 100 000 × 2 / (52/12)
        self.assertEqual(r["unjust_max"], 1_200_000)

    def test_fixed_term_early_end_pay(self):
        r = self.calc(date(2026, 1, 1), date(2026, 12, 13), monthly=60_000, fixed_term=True,
                      contract_end=date(2027, 3, 13))
        self.assertIsNone(r["notice"])
        self.assertEqual(r["claims"][0]["amount"], 180_000)  # 90 ditë × 60 000 / 30

    def test_worker_left_without_notice(self):
        r = self.calc(date(2020, 1, 1), date(2026, 12, 13), by_employer=False, worker_left_without_notice=True)
        self.assertEqual(r["owed_by_worker"], 23_077)
        self.assertEqual(r["claims"], [])


class NoticeViewTests(TestCase):
    url = reverse_lazy("notice")
    base = {"start": "2019-03-10", "notice_date": "2026-12-13", "monthly": "100,000", "by": "employer"}

    def test_get(self):
        resp = self.client.get(self.url)
        self.assertContains(resp, "<title>Njoftimi dhe dëmshpërblimi · Llogaritësi i Pagës · Shqipëri</title>")
        self.assertContains(resp, 'class="active">Njoftimi dhe dëmshpërblimi</a>')
        self.assertContains(resp, "Kontratë me afat të caktuar")
        self.assertContains(resp, "Punëmarrësi u largua pa njoftim")
        self.assertContains(resp, "Bazuar në:")
        self.assertContains(resp, 'type="date"')
        self.assertContains(self.client.get("/sitemap.xml"), "/njoftimi-dhe-demshperblimi/</loc>")

    def test_post_employer_shows_notes_and_stores_nothing(self):
        counts = lambda: (TaxYear.objects.count(), NoticeYear.objects.count(), Subscriber.objects.count())
        before = counts()
        resp = self.client.post(self.url, self.base)
        self.assertEqual(resp.context["result"]["severance"]["total"], 400_000)
        self.assertContains(resp, "400,000 lekë bruto")
        self.assertContains(resp, "15/30 e pagës mujore")
        self.assertContains(resp, "Kujdes (neni 155)")
        self.assertContains(resp, "tatohet si e ardhur nga punësimi")
        self.assertIn("no-store", resp["Cache-Control"])
        self.assertEqual(counts(), before)

    def test_post_worker_left_shows_article_156_note(self):
        resp = self.client.post(self.url, {**self.base, "by": "employee", "worker_left": "on"})
        self.assertContains(resp, "Kujdes (neni 156)")
        self.assertContains(resp, "Gjykata mund ta zvogëlojë")
        self.assertIsNone(resp.context["result"]["severance"])

    def test_admin_divisor_is_used(self):
        NoticeYear.objects.filter(year=2026).update(days_per_month=22)
        resp = self.client.post(self.url, self.base)
        self.assertEqual(resp.context["result"]["severance"]["per_year"], 68_182)

    def test_validation(self):
        resp = self.client.post(self.url, {**self.base, "notice_date": "2018-01-01", "monthly": ""})
        errors = resp.context["form"].errors
        self.assertIn("notice_date", errors)
        self.assertIn("monthly", errors)
        self.assertIsNone(resp.context["result"])


class FormAccessibilityTests(TestCase):
    """Çdo fushë ka <label for=id> dhe çdo aria-describedby/aria-labelledby tregon një element që ekziston."""

    pages = {"payslip": 5, "overtime": 13, "notice": 12, "maternity": 7, "self_employed": 6}

    def test_labels_on_every_tool_page(self):
        import re
        for name, count in self.pages.items():
            with self.subTest(page=name):
                html = self.client.get(reverse(name)).content.decode()
                form = html[html.index("<form"):html.index("</form>")]
                ids = re.findall(r'<(?:input|select|textarea)(?![^>]*type="(?:hidden|submit)")[^>]*\bid="([^"]+)"', form)
                labels = set(re.findall(r'<label[^>]*\bfor="([^"]+)"', form))
                self.assertEqual(len(ids), count)
                self.assertEqual([i for i in ids if i not in labels], [])
                for ref in re.findall(r'aria-(?:describedby|labelledby)="([^"]+)"', form):
                    self.assertIn(f'id="{ref}"', form)


class MaternityCalcTests(TestCase):
    birth = date(2027, 3, 1)

    def calc(self, **kw):
        args = {"birth_date": self.birth, "children": 1, "avg_gross": 80_000, "paid_months": 12,
                "r": DEFAULT_MATERNITY, "rates": DEFAULT_RATES, **kw}
        return calculate_maternity(**args)

    def test_single_child_80k(self):
        r = self.calc()
        self.assertEqual(r["base"]["net_month"], 64_540)
        self.assertEqual(r["base"]["annual"], 774_480)
        self.assertEqual(r["daily"], 2121.86)
        self.assertEqual((r["high"]["days"], r["low"]["days"]), (185, 180))
        self.assertEqual(r["high"]["total"], 314_036)
        self.assertEqual(r["low"]["total"], 190_968)
        self.assertEqual(r["total"], 505_004)
        self.assertEqual((r["high"]["monthly"], r["low"]["monthly"]), (51_632, 32_270))
        self.assertEqual(r["grant"], 25_000)

    def test_timeline(self):
        t = self.calc()["timeline"]
        self.assertEqual(t["start"], date(2027, 1, 25))           # 35 ditë para lindjes
        self.assertEqual(t["mandatory_end"], date(2027, 5, 2))    # dita e 63-të pas lindjes
        self.assertEqual(t["high_end"], date(2027, 7, 28))        # dita e 150-të pas lindjes
        self.assertEqual(t["end"], date(2028, 1, 24))             # dita e 365-të e lejes
        self.assertEqual((t["end"] - t["start"]).days + 1, 365)

    def test_twins(self):
        r = self.calc(children=2)
        self.assertEqual((r["total_days"], r["before_days"]), (390, 60))
        self.assertEqual((r["high"]["days"], r["low"]["days"]), (210, 180))
        self.assertEqual(r["grant"], 50_000)
        self.assertEqual(r["timeline"]["start"], self.birth - timedelta(days=60))

    def test_earlier_leave_start_extends_80_percent_part(self):
        r = self.calc(leave_start=self.birth - timedelta(days=45))
        self.assertEqual((r["before_days"], r["high"]["days"], r["low"]["days"]), (45, 195, 170))
        # Më pak se minimumi nuk pranohet: mbetet 35.
        self.assertEqual(self.calc(leave_start=self.birth - timedelta(days=20))["before_days"], 35)

    def test_cap_at_max_insurable_wage(self):
        r = self.calc(avg_gross=300_000)
        self.assertTrue(r["base"]["is_capped"])
        self.assertEqual(r["base"]["capped_gross"], 186_416)
        self.assertEqual(r["base"]["net_month"], gross_to_net(186_416, DEFAULT_RATES)["net"])

    def test_missing_months_filled_with_minimum_wage(self):
        r = self.calc(paid_months=6)
        self.assertEqual(r["base"]["min_net_month"], 44_400)
        self.assertEqual(r["base"]["annual"], 64_540 * 6 + 44_400 * 6)

    def test_eligibility(self):
        self.assertFalse(self.calc(insured_12=False)["eligible"])
        r = self.calc(insured_12=False, recent_child=True)
        self.assertTrue(r["eligible"])
        self.assertTrue(r["recent_child"])


class MaternityViewTests(TestCase):
    url = reverse_lazy("maternity")

    def data(self, **kw):
        birth = timezone.localdate() + timedelta(days=60)
        return {"birth_date": birth.isoformat(), "children": "1", "avg_gross": "80,000",
                "paid_months": "12", "insured_12": "on", **kw}

    def test_get(self):
        resp = self.client.get(self.url)
        self.assertContains(resp, "<title>Leja e lindjes · Llogaritësi i Pagës · Shqipëri</title>")
        self.assertContains(resp, 'class="active">Leja e lindjes</a>')
        self.assertContains(resp, "Bazuar në:")
        self.assertContains(resp, 'type="date"')
        self.assertContains(self.client.get("/sitemap.xml"), "/leja-e-lindjes/</loc>")

    def test_post_shows_result_notes_and_stores_nothing(self):
        counts = lambda: (TaxYear.objects.count(), MaternityYear.objects.count(), Subscriber.objects.count())
        before = counts()
        resp = self.client.post(self.url, self.data())
        self.assertEqual(resp.context["result"]["total"], 505_004)
        self.assertContains(resp, "505,004 lekë")
        self.assertContains(resp, "25,000 lekë")
        self.assertContains(resp, "Nëse kthehesh në punë, pyet ISSH-në si ndikon kjo te pagesa")
        self.assertContains(resp, "2 orë pushim të paguar në ditë")
        self.assertContains(resp, "shumë fikse të caktuar me VKM 77/2015")
        self.assertNotContains(resp, "8,652")
        self.assertContains(resp, "ISSH nuk e publikon")
        self.assertIn("no-store", resp["Cache-Control"])
        self.assertEqual(counts(), before)

    def test_not_eligible_warning(self):
        resp = self.client.post(self.url, self.data(insured_12=""))
        self.assertContains(resp, "duhen të paktën 12 muaj sigurim")

    def test_admin_values_are_used(self):
        MaternityYear.objects.filter(year=2026).update(days_divisor=360, high_pct=Decimal("0.90"))
        resp = self.client.post(self.url, self.data())
        self.assertEqual(resp.context["result"]["daily"], round(774_480 / 360, 2))
        self.assertEqual(resp.context["result"]["high"]["pct"], 90)

    def test_validation(self):
        birth = timezone.localdate() + timedelta(days=60)
        resp = self.client.post(self.url, self.data(avg_gross="", leave_start=(birth + timedelta(days=1)).isoformat()))
        errors = resp.context["form"].errors
        self.assertIn("avg_gross", errors)
        self.assertIn("leave_start", errors)
        self.assertIsNone(resp.context["result"])
        resp = self.client.post(self.url, self.data(birth_date="2010-01-01"))
        self.assertIn("birth_date", resp.context["form"].errors)


class CalendarRulesTests(TestCase):
    """Festat 2027 nga migrimi; ditët e shtyra krahasohen me kalendarin e Bankës së Shqipërisë."""

    def setUp(self):
        from .models import Holiday
        self.dates = list(Holiday.objects.filter(date__year=2027).values_list("date", flat=True))

    def test_seeded_2027_holidays(self):
        from .models import Holiday
        self.assertEqual(len(self.dates), 15)
        self.assertEqual(sorted(Holiday.objects.filter(is_provisional=True).values_list("name", flat=True)),
                         ["Dita e Bajramit të Madh", "Dita e Kurban Bajramit"])
        self.assertTrue(Holiday.objects.filter(date=date(2027, 11, 29), name="Dita e Çlirimit").exists())

    def test_moved_days_match_bank_of_albania_closures(self):
        from .calendar_rules import moved_days
        boa_closures = {date(2027, 1, 4), date(2027, 3, 15), date(2027, 3, 29), date(2027, 5, 3), date(2027, 5, 4),
                        date(2027, 5, 17), date(2027, 9, 6), date(2027, 11, 30), date(2027, 12, 27)}
        moved = moved_days(self.dates)
        self.assertEqual(set(moved.values()), boa_closures)
        self.assertEqual(moved[date(2027, 5, 1)], date(2027, 5, 4))    # e shtunë -> e marta (e hëna e zënë)
        self.assertEqual(moved[date(2027, 5, 2)], date(2027, 5, 3))    # e diel -> e hëna (neni 86)
        self.assertEqual(moved[date(2027, 11, 28)], date(2027, 11, 30))  # e hëna 29.11 është festë
        self.assertEqual(moved[date(2027, 1, 2)], date(2027, 1, 4))

    def test_working_days_per_month(self):
        from .calendar_rules import working_months
        months = {m["month"]: m for m in working_months(2027, self.dates)}
        for month, days in (("Janar", 19), ("Mars", 19), ("Maj", 18), ("Nëntor", 19), ("Dhjetor", 21), ("Shkurt", 20)):
            with self.subTest(month=month):
                self.assertEqual(months[month]["days"], days)
                self.assertEqual(months[month]["hours"], days * 8)

    def test_page(self):
        with mock.patch("calculator.views.timezone.localdate", return_value=date(2026, 12, 13)):
            resp = self.client.get(reverse("calendar"))
        self.assertEqual(resp.context["year"], 2027)
        self.assertContains(resp, "<title>Kalendari 2027 · Llogaritësi i Pagës · Shqipëri</title>")
        self.assertContains(resp, 'class="active">Kalendari</a>')
        self.assertContains(resp, "data paraprake; caktohet zyrtarisht më vonë", count=2)
        self.assertContains(resp, "Dita e Çlirimit")
        self.assertContains(resp, "e martë, 04.05")
        self.assertContains(resp, "50,000 lekë bruto në muaj</b>, çdo muaj")
        self.assertContains(resp, "<b>287.30 lekë</b>")
        self.assertContains(resp, "vlen deri në një VKM të re")
        self.assertContains(resp, "31 mars 2027")
        self.assertContains(resp, "Bazuar në:")
        self.assertNotContains(resp, ".0<")
        self.assertContains(self.client.get("/sitemap.xml"), "/kalendari/</loc>")

    def test_explicit_year_and_new_year_from_admin(self):
        from .models import Holiday
        Holiday.objects.create(date=date(2028, 1, 1), name="Viti i Ri")   # e shtunë
        resp = self.client.get(reverse("calendar"), {"viti": "2028"})
        self.assertEqual(resp.context["year"], 2028)
        self.assertContains(resp, "e hënë, 03.01")
        self.assertNotContains(resp, "Afatet 2028")  # pa afate të shtuara për 2028
        self.assertEqual(self.client.get(reverse("calendar"), {"viti": "2027"}).context["year"], 2027)
        self.assertIn(self.client.get(reverse("calendar"), {"viti": "abc"}).context["year"], (2027, 2028))

    def test_admin_pages_render(self):
        from django.contrib.auth.models import User
        from .models import Holiday
        self.client.force_login(User.objects.create_superuser("admin", "a@example.com", "x"))
        resp = self.client.get(reverse("admin:calculator_holiday_changelist"))
        self.assertContains(resp, "30.11.2027")  # dita e pushimit e llogaritur për 28 nëntorin
        h = Holiday.objects.get(date=date(2027, 3, 9))
        self.assertEqual(self.client.get(reverse("admin:calculator_holiday_change", args=[h.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:calculator_deadline_changelist")).status_code, 200)


class _Dec2026(date):
    """Data e fiksuar për rregullat e të vetëpunësuarit (2026, me 2027 të shtuar)."""

    @classmethod
    def today(cls):
        return date(2026, 12, 13)


class _Jan2027(date):
    @classmethod
    def today(cls):
        return date(2027, 1, 15)


@mock.patch("calculator.selfemployed.date", _Jan2027)
class SelfEmployed2027ViewTests(TestCase):
    """Në 2027: pragu 5M automatik; TVSH 20% derisa të aktivizohet 21% në admin."""
    url = reverse_lazy("self_employed")

    def test_inactive_rate_keeps_20_percent(self):
        resp = self.client.post(self.url, {"income": "6,000,000"})
        self.assertContains(resp, "pragun prej 5,000,000 lekë")
        self.assertContains(resp, "të faturosh me 20% TVSH")
        self.assertContains(resp, "Norma 21% është miratuar nga Kuvendi dhe zbatohet pas botimit")

    def test_activated_rate_is_used(self):
        SelfEmployedYear.objects.filter(year=2027).update(vat_rate_is_active=True)
        resp = self.client.post(self.url, {"income": "6,000,000"})
        self.assertContains(resp, "të faturosh me 21% TVSH")
        self.assertNotContains(resp, "zbatohet pas botimit")


class SelfEmployedCalcTests(TestCase):
    def calc(self, **kw):
        args = {"income": 2_400_000, "r": DEFAULT_SELF_EMPLOYED, "rates": DEFAULT_RATES,
                "today": date(2026, 12, 13), **kw}
        return calculate_self_employed(**args)

    def test_zero_tax_minimum_contributions(self):
        r = self.calc()
        self.assertEqual((r["contrib"]["social"], r["contrib"]["health"], r["contrib"]["monthly"]), (11_500, 3_400, 14_900))
        self.assertEqual(r["contrib"]["annual"], 178_800)
        self.assertEqual(r["tax"]["regime"], "zero")
        self.assertEqual(r["tax"]["amount"], 0)
        self.assertEqual((r["left"], r["left_monthly"]), (2_221_200, 185_100))
        self.assertFalse(r["vat_required"])
        self.assertFalse(r["employment_risk"])

    def test_employee_comparison_same_cost(self):
        c = self.calc()["comparison"]
        self.assertEqual(c["gross"], 171_380)            # 200 000 / 1.167
        self.assertEqual(c["net"], gross_to_net(171_380, DEFAULT_RATES)["net"])
        self.assertEqual(c["diff"], 185_100 - c["net"])
        self.assertIsNone(self.calc(income=500_000)["comparison"])  # nën pagën minimale

    def test_above_14m_progressive_with_expenses(self):
        r = self.calc(income=20_000_000, expenses=2_000_000, declared_wage=100_000)
        self.assertEqual(r["contrib"]["monthly"], 26_400)
        t = r["tax"]
        self.assertEqual(t["regime"], "progressive")
        self.assertEqual((t["profit"], t["deduction"], t["taxable"]), (17_683_200, 360_000, 17_323_200))
        self.assertEqual(t["amount"], 2_864_336)          # 15% × 14M + 23% × 3 323 200
        self.assertEqual(r["left"], 20_000_000 - 2_000_000 - 316_800 - 2_864_336)
        self.assertTrue(r["vat_required"])

    def test_zero_regime_ends_after_2029(self):
        t = self.calc(today=date(2030, 1, 1))["tax"]
        self.assertEqual(t["regime"], "progressive")
        self.assertEqual((t["profit"], t["taxable"], t["amount"]), (2_221_200, 1_861_200, 279_180))

    def test_declared_wage_capped_at_max(self):
        self.assertEqual(self.calc(declared_wage=300_000)["contrib"]["social"], 42_876)  # 23% × 186 416

    def test_vat_threshold(self):
        self.assertTrue(self.calc(income=12_000_000)["vat_required"])
        self.assertFalse(self.calc(income=10_000_000)["vat_required"])

    def test_one_client_rule(self):
        self.assertTrue(self.calc(biggest_client_pct=85)["employment_risk"])
        self.assertTrue(self.calc(biggest_client_pct=50, two_biggest_pct=92)["employment_risk"])
        self.assertFalse(self.calc(biggest_client_pct=60, two_biggest_pct=85)["employment_risk"])
        self.assertFalse(self.calc(biggest_client_pct=100, foreign_only=True)["employment_risk"])

    def test_seeded_years(self):
        r26 = SelfEmployedYear.objects.get(year=2026).as_rules()
        self.assertEqual(r26, DEFAULT_SELF_EMPLOYED)
        r27 = next_year_rules(2026)
        # Pragu 5M është automatik; norma 21% pret aktivizimin, deri atëherë vlen 20%.
        self.assertEqual((r27["vat_threshold"], r27["vat_rate"], r27["pending_vat_rate"]), (5_000_000, 0.20, 0.21))
        self.assertEqual(r27["zero_tax_turnover"], 14_000_000)

    def test_vat_rate_switch(self):
        y = SelfEmployedYear.objects.get(year=2027)
        self.assertFalse(y.vat_rate_is_active)
        y.vat_rate_is_active = True
        y.save()
        r27 = next_year_rules(2026)
        self.assertEqual((r27["vat_rate"], r27["pending_vat_rate"]), (0.21, None))


@mock.patch("calculator.selfemployed.date", _Dec2026)
class SelfEmployedViewTests(TestCase):
    url = reverse_lazy("self_employed")

    def test_get(self):
        resp = self.client.get(self.url)
        self.assertContains(resp, "<title>I vetëpunësuar / freelancer · Llogaritësi i Pagës · Shqipëri</title>")
        self.assertContains(resp, 'class="active">I vetëpunësuar</a>')
        self.assertContains(resp, "Bazuar në:")
        self.assertContains(resp, "pragu i TVSH bëhet 5,000,000 lekë (VKM 822/2026)")
        self.assertContains(resp, "Norma e TVSH pritet të bëhet 21%, pas botimit")
        self.assertContains(resp, "3.4%")
        self.assertContains(self.client.get("/sitemap.xml"), "/i-vetepunesuar/</loc>")

    def test_post_zero_tax_and_stores_nothing(self):
        counts = lambda: (TaxYear.objects.count(), SelfEmployedYear.objects.count(), Subscriber.objects.count())
        before = counts()
        resp = self.client.post(self.url, {"income": "2,400,000"})
        self.assertEqual(resp.context["result"]["left"], 2_221_200)
        self.assertContains(resp, "2,221,200 lekë")
        self.assertContains(resp, "14,900 lekë në muaj")
        self.assertContains(resp, "tatohen me 0% deri më 31.12.2029")
        self.assertContains(resp, "Po të ishe punonjës?")
        self.assertNotContains(resp, "neni 12 i Ligjit 29/2023")
        self.assertNotContains(resp, "−0<")
        self.assertIn("no-store", resp["Cache-Control"])
        self.assertEqual(counts(), before)

    def test_post_large_income_warnings(self):
        resp = self.client.post(self.url, {"income": "20 000 000", "expenses": "2,000,000",
                                           "declared_wage": "100000", "biggest_client_pct": "85"})
        self.assertEqual(resp.context["result"]["tax"]["amount"], 2_864_336)
        self.assertContains(resp, "23% × 100,000 × 12 muaj")
        self.assertNotContains(resp, "100,000.0")
        self.assertContains(resp, "Duhet të regjistrohesh për TVSH")
        self.assertContains(resp, "neni 12 i Ligjit 29/2023")
        self.assertContains(resp, "deklaratën e statusit të vetëpunësuarit")

    def test_foreign_only_note(self):
        resp = self.client.post(self.url, {"income": "2400000", "biggest_client_pct": "100", "foreign_only": "on"})
        self.assertNotContains(resp, "neni 12 i Ligjit 29/2023")
        self.assertContains(resp, "Punon vetëm për klientë të huaj")

    def test_admin_values_are_used(self):
        SelfEmployedYear.objects.filter(year=2026).update(zero_tax_turnover=1_000_000)
        resp = self.client.post(self.url, {"income": "2400000"})
        self.assertEqual(resp.context["result"]["tax"]["amount"], 279_180)

    def test_validation(self):
        resp = self.client.post(self.url, {"income": "", "declared_wage": "40000",
                                           "biggest_client_pct": "70", "two_biggest_pct": "60"})
        errors = resp.context["form"].errors
        self.assertIn("income", errors)
        self.assertIn("declared_wage", errors)
        self.assertIn("two_biggest_pct", errors)
        self.assertIsNone(resp.context["result"])
        resp = self.client.post(self.url, {"income": "2400000", "biggest_client_pct": "120"})
        self.assertIn("biggest_client_pct", resp.context["form"].errors)


# --- Lajme për pagat ---

WP_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel><title>Test</title>
<item>
  <title>Rritet paga minimale &#8211; ja sa merr</title>
  <link>https://news.example/rritet-paga</link>
  <pubDate>Sun, 13 Dec 2026 10:00:00 +0100</pubDate>
  <description><![CDATA[<figure><img src="https://news.example/x.jpg" /></figure><p>Qeveria vendosi t&#8217;i rrisë pagat [&#8230;]</p>
  <p>The post <a href="https://news.example/rritet-paga">Rritet paga</a> appeared first on <a href="https://news.example">News</a>.</p>]]></description>
  <content:encoded><![CDATA[<p>TEKSTI I PLOTE QE NUK DUHET TE SHFAQET</p>]]></content:encoded>
</item>
<item>
  <title>Ndeshja e futbollit mbaroi barazim</title>
  <link>https://news.example/futboll</link>
  <pubDate>Sun, 13 Dec 2026 09:00:00 +0100</pubDate>
  <description>Golat e ndeshjes. Continue reading</description>
</item>
<item>
  <title>Lidhje e rrezikshme paga</title>
  <link>javascript:alert(1)</link>
  <pubDate>Sun, 13 Dec 2026 09:00:00 +0100</pubDate>
  <description>x</description>
</item>
<item>
  <title>Lajm i vjetër për pagat</title>
  <link>https://news.example/vjeter</link>
  <pubDate>Mon, 01 Jun 2026 09:00:00 +0200</pubDate>
  <description>Shumë kohë më parë.</description>
</item>
</channel></rss>""".encode()

OFFICIAL_RSS = """<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Njoftim p&#xEB;r q&#xEB;ndrat e sh&#xEB;rbimit</title><link>https://gov.example/njoftim</link>
<pubDate>Fri, 11 Dec 2026 12:00:00 +0100</pubDate><description>Orari i ri i sportelit.</description></item>
</channel></rss>""".encode()

ATOM_FEED = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>A</title>
<entry><title>Kontributet e sigurimeve n&#xEB; 2027</title>
<link rel="alternate" href="https://atom.example/kontributet"/>
<published>2026-12-12T08:00:00Z</published><summary>Sa paguhet.</summary></entry>
</feed>""".encode()

NEWS_NOW = timezone.make_aware(timezone.datetime(2026, 12, 13, 12, 0))


class NewsParsingTests(TestCase):
    def test_wordpress_rss_is_cleaned(self):
        from .news import clean_summary, parse_feed
        items = parse_feed(WP_RSS)
        links = [it["link"] for it in items]
        self.assertNotIn("javascript:alert(1)", links)          # vetëm lidhje http(s)
        self.assertEqual(len(items), 3)
        first = items[0]
        self.assertEqual(first["title"], "Rritet paga minimale – ja sa merr")
        summary = clean_summary(first["text"])
        self.assertEqual(summary, "Qeveria vendosi t’i rrisë pagat")  # pa figurë, […] dhe "The post…"
        self.assertNotIn("TEKSTI I PLOTE", str(items))          # content:encoded nuk përdoret
        self.assertEqual(clean_summary(items[1]["text"]), "Golat e ndeshjes.")

    def test_atom_and_entities(self):
        from .news import parse_feed
        it = parse_feed(ATOM_FEED)[0]
        self.assertEqual(it["title"], "Kontributet e sigurimeve në 2027")
        self.assertEqual(it["link"], "https://atom.example/kontributet")
        self.assertEqual(it["published"].year, 2026)

    def test_summary_trimmed_at_word(self):
        from .news import clean_summary
        s = clean_summary("fjalë " * 100)
        self.assertLessEqual(len(s), 200)
        self.assertTrue(s.endswith("fjalë…"))
        self.assertEqual(clean_summary("&amp;#8230; teksti"), "… teksti")  # entitete të koduara dy herë

    def test_hostile_xml_rejected(self):
        from defusedxml import EntitiesForbidden
        from .news import parse_feed
        bomb = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss><channel><item><title>&a;</title></item></channel></rss>'
        with self.assertRaises(EntitiesForbidden):
            parse_feed(bomb)


class NewsKeywordTests(TestCase):
    def m(self, text, *words):
        from .news import compile_keywords, matches
        return matches(text, compile_keywords(words))

    def test_whole_words_only(self):
        self.assertTrue(self.m("Rritet paga në janar", "paga"))
        self.assertTrue(self.m("Paga, tatimi.", "paga"))
        self.assertFalse(self.m("Pagani prezantoi makinën", "paga"))
        self.assertFalse(self.m("Shpagimi i kredisë", "pagim"))
        self.assertFalse(self.m("Rrogozhina", "rroga"))

    def test_tap_only_uppercase_separate_word(self):
        self.assertTrue(self.m("Ndryshon TAP nga janari", "TAP"))
        self.assertFalse(self.m("ndryshon tap-i", "TAP"))
        self.assertFalse(self.m("Tapeti i ri", "TAP"))
        self.assertFalse(self.m("TAPI", "TAP"))

    def test_e_and_c_without_diacritics(self):
        self.assertTrue(self.m("Ndryshime ne Kodin e Punes? Jo, ne Kodi i Punes", "Kodi i Punës"))
        self.assertTrue(self.m("Rritet page minimale", "pagë"))
        self.assertTrue(self.m("leje   lindjeje", "leje lindjeje"))

    def test_star_means_starts_with(self):
        self.assertTrue(self.m("Pagesa e barrëlindjes", "barrëlindj*"))
        self.assertTrue(self.m("Sindikatat protestojnë", "sindikat*"))
        self.assertFalse(self.m("Barrëlindj", "barrëlindjes"))
        self.assertFalse(self.m("Kundërsindikatat", "sindikat*"))  # vetëm në fillim të fjalës

    def test_seeded_keywords(self):
        from .models import NewsKeyword
        words = set(NewsKeyword.objects.values_list("word", flat=True))
        for w in ("pagës", "pagat", "rroga", "Kodi i Punës", "leje lindjeje", "barrëlindj*", "papunësi",
                  "sindikat*", "TAP"):
            self.assertIn(w, words)
        self.assertNotIn("e-Albania", words)

    def test_seeded_filter_checkbox(self):
        from .models import NewsSource
        unfiltered = set(NewsSource.objects.filter(skip_keyword_filter=True).values_list("name", flat=True))
        self.assertEqual(unfiltered, {"ISSH", "Inspektorati i Punës"})
        dpt = NewsSource.objects.get(name="DPT – Tatimet")
        self.assertTrue(dpt.is_official)
        self.assertFalse(dpt.skip_keyword_filter)


class NewsRefreshTests(TestCase):
    def setUp(self):
        from .models import NewsSource
        NewsSource.objects.all().delete()
        self.news = NewsSource.objects.create(name="Lajme", feed_url="https://news.example/feed/")
        self.gov = NewsSource.objects.create(name="Zyra", feed_url="https://gov.example/feed/", is_official=True,
                                             skip_keyword_filter=True)
        self.feeds = {self.news.feed_url: WP_RSS, self.gov.feed_url: OFFICIAL_RSS}

    def fetcher(self, url):
        if url not in self.feeds:
            raise TimeoutError("timed out")
        return self.feeds[url]

    def refresh(self, now=NEWS_NOW):
        from .news import refresh_news
        return refresh_news(now=now, fetcher=self.fetcher)

    def test_filter_official_and_dedupe(self):
        from .models import NewsItem
        result = self.refresh()
        self.assertEqual(result["added"], 2)
        titles = set(NewsItem.objects.values_list("title", flat=True))
        self.assertIn("Rritet paga minimale – ja sa merr", titles)
        self.assertIn("Njoftim për qëndrat e shërbimit", titles)        # "Pa filtër fjalësh"
        self.assertNotIn("Ndeshja e futbollit mbaroi barazim", titles)  # pa fjalë kyçe
        self.assertNotIn("Lajm i vjetër për pagat", titles)             # më i vjetër se 60 ditë
        self.assertEqual(self.refresh()["added"], 0)                     # pa dublikata
        item = NewsItem.objects.get(link="https://news.example/rritet-paga")
        self.assertEqual(item.summary, "Qeveria vendosi t’i rrisë pagat")
        self.assertEqual(item.source, self.news)

    def test_official_source_is_filtered_unless_checkbox_set(self):
        from .models import NewsItem
        self.gov.skip_keyword_filter = False   # si DPT: zyrtar, por me filtër
        self.gov.save()
        self.refresh()
        self.assertFalse(NewsItem.objects.filter(source=self.gov).exists())
        self.feeds[self.gov.feed_url] = OFFICIAL_RSS.replace(b"Orari i ri i sportelit.", b"Afati i TAP.")
        self.refresh()
        self.assertTrue(NewsItem.objects.filter(source=self.gov).exists())

    def test_migration_removes_stored_items_without_keywords(self):
        import importlib
        from django.apps import apps
        from .models import NewsItem
        self.gov.skip_keyword_filter = False
        self.gov.save()
        for i, title in enumerate(["Orari i sportelit", "Afati i TAP"]):
            NewsItem.objects.create(source=self.gov, title=title, link=f"https://gov.example/{i}", published=NEWS_NOW)
        NewsItem.objects.create(source=self.news, title="Ndeshja", link="https://news.example/x", published=NEWS_NOW)
        importlib.import_module("calculator.migrations.0019_news_skip_keyword_filter").forwards(apps, None)
        self.assertEqual(list(NewsItem.objects.values_list("title", flat=True)), ["Afati i TAP"])

    def test_broken_feed_does_not_stop_others(self):
        from .models import NewsItem, NewsSource
        NewsSource.objects.create(name="Prishur", feed_url="https://broken.example/feed/")
        self.feeds["https://bad-xml.example/feed/"] = b"<html>not a feed"
        NewsSource.objects.create(name="HTML", feed_url="https://bad-xml.example/feed/")
        result = self.refresh()
        self.assertEqual(result["errors"], 2)   # vetëm numri; emrat dhe gabimet janë në admin
        self.assertEqual(NewsItem.objects.count(), 2)
        self.assertIn("TimeoutError", NewsSource.objects.get(name="Prishur").last_error)
        self.assertEqual(NewsSource.objects.get(name="Lajme").last_error, "")

    def test_database_error_on_one_source_does_not_stop_others(self):
        from django.db import OperationalError
        from . import news
        from .models import NewsItem, NewsSource
        real_store = news._store

        def store(source, *args):
            if source.name == "Zyra":
                raise OperationalError("SSL connection has been closed unexpectedly")
            return real_store(source, *args)

        with mock.patch("calculator.news._store", side_effect=store), \
                self.assertLogs("calculator.news", "ERROR"):
            result = self.refresh()
        self.assertEqual((result["added"], result["errors"]), (1, 1))
        self.assertEqual(NewsItem.objects.get().source.name, "Lajme")
        self.assertIn("OperationalError", NewsSource.objects.get(name="Zyra").last_error)

    def test_control_characters_removed(self):
        from .news import _safe_link, strip_html
        self.assertEqual(strip_html("Paga\x00 e\x0b re"), "Paga e re")
        self.assertEqual(_safe_link("https://x.example/a\x00b"), "")

    def test_old_items_deleted_after_60_days(self):
        from .models import NewsItem
        self.refresh()
        result = self.refresh(now=NEWS_NOW + timedelta(days=61))
        self.assertEqual(result["deleted"], 2)
        self.assertEqual(NewsItem.objects.count(), 0)

    def test_future_date_is_clamped_and_inactive_source_skipped(self):
        from .models import NewsItem
        self.gov.is_active = False
        self.gov.save()
        self.refresh(now=NEWS_NOW - timedelta(days=1))  # lajmi "13 dhjetor" është në të ardhmen
        self.assertEqual(list(NewsItem.objects.values_list("published", flat=True)), [NEWS_NOW - timedelta(days=1)])


class NewsCronTests(TestCase):
    url = reverse_lazy("cron_refresh_news")

    def test_token_required_and_stripped(self):
        with mock.patch.dict(os.environ, {"SYNC_TOKEN": ""}):
            self.assertEqual(self.client.get(self.url).status_code, 404)
        with mock.patch.dict(os.environ, {"SYNC_TOKEN": "  secret\n"}), \
                mock.patch("calculator.news.fetch", side_effect=TimeoutError("x")) as fetch, \
                mock.patch("calculator.views.send_due_emails") as send:
            self.assertEqual(self.client.get(self.url, {"token": "nope"}).status_code, 403)
            self.assertFalse(fetch.called)
            resp = self.client.get(self.url, headers={"X-Sync-Token": "secret"})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["sources"], 9)
            self.assertEqual(resp.json()["errors"], 9)
            self.assertEqual(self.client.post(self.url + "?token=secret").status_code, 200)
            self.assertFalse(send.called)  # vetëm lajmet, pa email-e


@override_settings(EMAIL_ENABLED=True)
class CronResponseSizeTests(TestCase):
    """cron-job.org dështon me 'output too large': çdo përgjigje duhet të jetë JSON i vogël."""

    URLS = (reverse_lazy("cron_refresh_news"), reverse_lazy("cron_send_emails"))

    def assertTiny(self, resp, status):
        self.assertEqual(resp.status_code, status)
        self.assertEqual(resp["Content-Type"], "application/json")
        self.assertLess(len(resp.content), 500)
        return resp.json()

    def test_every_path_is_small_json(self):
        for url in self.URLS:
            with self.subTest(url=url):
                with mock.patch.dict(os.environ, {"SYNC_TOKEN": ""}):
                    self.assertTiny(self.client.get(url), 404)
                with mock.patch.dict(os.environ, {"SYNC_TOKEN": "secret"}), \
                        mock.patch("calculator.news.fetch", side_effect=TimeoutError("x" * 5000)):
                    self.assertTiny(self.client.get(url, {"token": "nope"}), 403)
                    body = self.assertTiny(self.client.get(url, {"token": "secret"}), 200)
                    self.assertTrue(body["ok"])
                    self.assertTrue(all(isinstance(v, (int, bool, str)) for v in body.values()))

    def test_unexpected_error_is_logged_and_small(self):
        from django.db import OperationalError
        cases = (("cron_refresh_news", "calculator.news.refresh_news"),
                 ("cron_send_emails", "calculator.views.send_due_emails"))
        for name, target in cases:
            with self.subTest(name=name), mock.patch.dict(os.environ, {"SYNC_TOKEN": "secret"}), \
                    mock.patch(target, side_effect=OperationalError("server closed the connection")), \
                    self.assertLogs("calculator.views", "ERROR") as logs:
                body = self.assertTiny(self.client.get(reverse(name), {"token": "secret"}), 500)
            self.assertEqual(body, {"ok": False, "error": "OperationalError"})
            self.assertIn("Traceback", "\n".join(logs.output))

    def test_db_connection_checked_and_500s_logged(self):
        from django.conf import settings
        self.assertTrue(settings.DATABASES["default"]["CONN_HEALTH_CHECKS"])
        self.assertEqual(settings.LOGGING["loggers"]["django.request"]["handlers"], ["console"])


class NewsPageTests(TestCase):
    def setUp(self):
        from .models import NewsItem, NewsSource
        NewsSource.objects.all().delete()
        self.media = NewsSource.objects.create(name="Monitor", feed_url="https://m.example/feed/",
                                               last_checked_at=NEWS_NOW)
        self.gov = NewsSource.objects.create(name="DPT – Tatimet", feed_url="https://g.example/feed/",
                                             is_official=True)
        NewsItem.objects.create(source=self.media, title="Paga mesatare u rrit", link="https://m.example/a",
                                published=NEWS_NOW, summary="Sipas INSTAT, paga mesatare…")
        NewsItem.objects.create(source=self.gov, title="Pragu i TVSH ndryshon", link="https://g.example/b",
                                published=NEWS_NOW - timedelta(days=1), summary="Nga 1 janari 2027.")

    def test_page_lists_items_with_source_and_link(self):
        resp = self.client.get(reverse("news"))
        self.assertContains(resp, "<title>Lajme për pagat")
        self.assertContains(resp, 'href="https://m.example/a" target="_blank" rel="noopener nofollow"')
        self.assertContains(resp, "Monitor")
        self.assertContains(resp, "Burim zyrtar")
        self.assertContains(resp, "Pragu i TVSH ndryshon")
        self.assertContains(resp, "Përditësuar më 13.12.2026")
        self.assertContains(resp, "Ligji 35/2016")
        self.assertContains(resp, 'aria-current="page">Të gjitha')
        self.assertNotContains(resp, "<img")
        self.assertLess(resp.content.decode().index("Paga mesatare"), resp.content.decode().index("Pragu i TVSH"))

    def test_official_filter(self):
        resp = self.client.get(reverse("news"), {"burimi": "zyrtare"})
        self.assertContains(resp, "Pragu i TVSH ndryshon")
        self.assertNotContains(resp, "Paga mesatare u rrit")
        self.assertContains(resp, 'aria-current="page">Burime zyrtare')

    def test_inactive_source_hidden_and_limit(self):
        from .models import NewsItem
        self.media.is_active = False
        self.media.save()
        self.assertNotContains(self.client.get(reverse("news")), "Paga mesatare u rrit")
        for i in range(40):  # 2 në ditë, që kufiri ditor të mos ndikojë
            NewsItem.objects.create(source=self.gov, title=f"N{i}", link=f"https://g.example/{i}",
                                    published=NEWS_NOW - timedelta(days=2 + i // 2))
        self.assertEqual(len(self.client.get(reverse("news")).context["items"]), 30)

    def test_at_most_two_per_source_per_day_newest_kept(self):
        from .models import NewsItem
        for h in range(1, 5):  # 4 lajme të tjera nga Monitor të njëjtën ditë
            NewsItem.objects.create(source=self.media, title=f"Monitor {h}", link=f"https://m.example/{h}",
                                    published=NEWS_NOW - timedelta(hours=h))
        NewsItem.objects.create(source=self.media, title="Monitor dje", link="https://m.example/dje",
                                published=NEWS_NOW - timedelta(days=1, hours=1))
        resp = self.client.get(reverse("news"))
        titles = [i.title for i in resp.context["items"]]
        self.assertEqual(titles, ["Paga mesatare u rrit", "Monitor 1", "Pragu i TVSH ndryshon", "Monitor dje"])
        self.assertContains(resp, "deri në 2 lajme për burim në ditë")

    def test_day_is_counted_in_tirana_time(self):
        from .models import NewsItem
        from .news import limit_per_source_day
        tz = timezone.get_current_timezone()
        late = timezone.make_aware(timezone.datetime(2026, 12, 10, 23, 30), tz)
        for i, when in enumerate([late, late - timedelta(hours=1), late + timedelta(hours=1)]):
            NewsItem.objects.create(source=self.media, title=f"T{i}", link=f"https://m.example/t{i}", published=when)
        items = NewsItem.objects.filter(title__startswith="T").order_by("-published")
        # 00:30 i 11 dhjetorit është ditë tjetër, ndaj shfaqen të treja
        self.assertEqual([i.title for i in limit_per_source_day(items)], ["T2", "T0", "T1"])
        self.assertEqual(len(limit_per_source_day(items, per_day=1)), 2)

    def test_note_lists_unfiltered_sources(self):
        self.gov.skip_keyword_filter = True
        self.gov.save()
        self.assertContains(self.client.get(reverse("news")), "nga DPT – Tatimet shfaqen të gjitha")

    def test_empty_menu_sitemap_and_admin(self):
        from django.contrib.auth.models import User
        from .models import NewsItem
        NewsItem.objects.all().delete()
        self.assertContains(self.client.get(reverse("news"), {"burimi": "zyrtare"}),
                            "Nuk ka ende lajme nga burimet zyrtare")
        self.assertContains(self.client.get(reverse("index")), f'href="{reverse("news")}"')
        self.assertContains(self.client.get("/sitemap.xml"), "/lajme-per-pagat/</loc>")
        self.client.force_login(User.objects.create_superuser("admin", "a@example.com", "x"))
        for name in ("newssource", "newskeyword", "newsitem"):
            self.assertEqual(self.client.get(reverse(f"admin:calculator_{name}_changelist")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:calculator_newssource_change",
                                                 args=[self.gov.pk])).status_code, 200)

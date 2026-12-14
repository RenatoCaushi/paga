import hmac
import logging
import os

from django.conf import settings
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from django.views.decorators.csrf import csrf_exempt

from .checker import check_payslip
from .context_processors import page_title
from .emails import RESEND_AFTER, read_token, send_confirmation, send_due_emails
from .forms import MaternityForm, NoticeForm, OvertimeForm, PayslipForm, SelfEmployedForm, SubscribeForm
from .selfemployed import calculate as calculate_self_employed, get_self_employed_rules, next_year_rules
from .labor import get_labor_rules, net_effect, overtime_pay, warnings_for
from .maternity import calculate as calculate_maternity, get_maternity_rules
from .notice import calculate as calculate_notice, get_notice_rules
from .models import Subscriber
from .payroll import MAX_GROSS, get_rates, gross_to_net, min_net, net_to_gross

logger = logging.getLogger(__name__)


def parse_amount(raw):
    """'100,000' / '100 000' -> 100000.0; hedh ValueError nëse s'është numër."""
    return float(raw.replace(",", "").replace(" ", ""))


def index(request):
    rates = get_rates()
    min_wage = rates["min_wage"]
    result = None
    error = None
    mode = request.GET.get("mode", "gross")
    if mode not in ("gross", "net"):
        mode = "gross"
    raw = request.GET.get("amount", "").replace(",", "").replace(" ", "")

    if raw:
        try:
            amount = parse_amount(raw)
            if amount > MAX_GROSS:
                error = "Shkruaj një vlerë më të arsyeshme."
            elif mode == "gross":
                if amount < min_wage:
                    error = f"Paga bruto nuk mund të jetë nën pagën minimale ({min_wage:,} lekë)."
                else:
                    result = gross_to_net(amount, rates)
            else:
                gross = net_to_gross(amount, rates)
                if gross is None:
                    error = (f"Paga neto është shumë e ulët. Me pagën minimale, "
                             f"neto është të paktën {min_net(rates):,} lekë.")
                else:
                    result = gross_to_net(gross, rates)
        except ValueError:
            error = "Shkruaj një numër të vlefshëm."

    return render(request, "calculator/index.html", {
        "result": result,
        "error": error,
        "mode": mode,
        "amount_value": raw,
        "min_wage": min_wage,
        "rates": rates,
        "subscribe_form": SubscribeForm(),
    })


def payslip(request):
    """'A është e saktë paga ime?' – POST që shifrat të mos dalin në URL/log;
    asgjë nuk ruhet në databazë."""
    rates = get_rates()
    check = None
    if request.method == "POST":
        form = PayslipForm(request.POST, min_wage=rates["min_wage"])
        if form.is_valid():
            check = check_payslip(rates=rates, **form.cleaned_data)
    else:
        form = PayslipForm(min_wage=rates["min_wage"])

    response = render(request, "calculator/payslip.html", {
        "form": form,
        "check": check,
        "rates": rates,
        "page_title": page_title("A është e saktë paga ime?"),
        "page_description": "Kontrollo nëse sigurimet dhe tatimi në listëpagesën tënde janë sipas ligjit "
                            "dhe sa humbet në pension nëse një pjesë e pagës paguhet cash pa u deklaruar.",
    })
    add_never_cache_headers(response)
    return response


# --- Kujtesat me email ---

def _message(request, status=200, **ctx):
    ctx.update(rates=get_rates(), page_title=page_title(ctx["title"]))
    return render(request, "calculator/message.html", ctx, status=status)


def subscribe(request):
    if not settings.EMAIL_ENABLED:
        raise Http404
    if request.method != "POST":
        return redirect("index")
    form = SubscribeForm(request.POST)
    if not form.is_valid():
        return _message(request, status=400, title="Abonimi nuk u krye",
                        text="Kontrollo adresën e email-it dhe pagën, pastaj provo përsëri.",
                        form_errors=form.errors)

    if not form.cleaned_data["website"]:  # honeypot bosh = njeri
        email = form.cleaned_data["email"].lower()
        sub, created = Subscriber.objects.get_or_create(email=email)
        if not sub.confirmed:
            sub.gross_salary = form.cleaned_data["gross_salary"]
            sub.save(update_fields=["gross_salary"])
            recently = sub.confirmation_sent_at and timezone.now() - sub.confirmation_sent_at < RESEND_AFTER
            if not recently:
                send_confirmation(sub)

    # E njëjta përgjigje për çdo rast, që të mos zbulohet kush është i abonuar.
    return _message(request, title="Kontrollo email-in",
                    text="Të dërguam një email me lidhjen e konfirmimit. Abonimi aktivizohet vetëm pasi ta konfirmosh. "
                         "Nëse nuk e gjen, shiko edhe te Spam.")


def confirm(request, token):
    email = read_token(token, "confirm")
    sub = Subscriber.objects.filter(email=email).first() if email else None
    ctx = {}
    if sub is None:
        ctx.update(title="Lidhja nuk është e vlefshme",
                   text="Lidhja ka skaduar ose abonimi është fshirë. Abonohu përsëri nga faqja kryesore.")
    elif request.method == "POST" or sub.confirmed:
        if not sub.confirmed:
            sub.confirmed = True
            sub.confirmed_at = timezone.now()
            sub.save(update_fields=["confirmed", "confirmed_at"])
        ctx.update(title="Abonimi u konfirmua",
                   text="Faleminderit! Do të marrësh kujtesë para afatit të deklaratës vjetore dhe kur ndryshojnë normat e pagës.")
    else:
        ctx.update(title="Konfirmo abonimin", text=f"Konfirmo që do të marrësh kujtesa në {sub.email}.",
                   button="Po, konfirmo")
    return _message(request, **ctx)


@csrf_exempt  # tokeni i nënshkruar është mbrojtja; lejon edhe "one-click unsubscribe" nga klientët e email-it
def unsubscribe(request, token):
    email = read_token(token, "unsubscribe")
    ctx = {}
    if email is None:
        ctx.update(title="Lidhja nuk është e vlefshme", text="Kjo lidhje çregjistrimi nuk është e vlefshme.")
    elif request.method == "POST":
        Subscriber.objects.filter(email=email).delete()
        ctx.update(title="U çregjistrove", text="Adresa jote u fshi plotësisht. Nuk do të marrësh më email-e nga ne.")
    else:
        ctx.update(title="Çregjistrohu", text=f"Do të fshijmë {email} dhe nuk do të marrësh më email-e.",
                   button="Po, më çregjistro", csrf=False)
    return _message(request, **ctx)


def _cron(job):
    """Pikë cron-i me SYNC_TOKEN (header 'X-Sync-Token' ose ?token=). Përgjigjet janë gjithmonë
    JSON të vogla (vetëm numra), të lehta për t'u lexuar nga GitHub Actions (.github/workflows/);
    gabimet shkruhen me traceback te log-et."""

    @csrf_exempt
    def view(request):
        expected = os.environ.get("SYNC_TOKEN", "").strip()
        given = (request.headers.get("X-Sync-Token") or request.GET.get("token") or "").strip()
        if not expected:
            return JsonResponse({"error": "not found"}, status=404)
        if not hmac.compare_digest(given.encode(), expected.encode()):
            return JsonResponse({"error": "forbidden"}, status=403)
        try:
            return JsonResponse({"ok": True, **job()})
        except Exception as exc:
            logger.exception("Cron %s dështoi", job.__name__)
            return JsonResponse({"ok": False, "error": type(exc).__name__}, status=500)

    view.__name__ = view.__qualname__ = f"cron_{job.__name__}"
    return view


def _send_emails():
    if not settings.EMAIL_ENABLED:
        # Mos i shëno email-et si të dërguara kur s'ka server email-i.
        return {"skipped": "EMAIL_HOST not set"}
    return send_due_emails()


def _refresh_news():
    from .news import refresh_news
    return refresh_news()


# Email-et një herë në ditë; lajmet p.sh. çdo 2 orë (pa dërguar email-e).
cron_send_emails = _cron(_send_emails)
cron_refresh_news = _cron(_refresh_news)


def news(request):
    """Lajme për pagat: titulli, burimi, data, përmbledhje e shkurtër dhe lidhja te origjinali."""
    from .models import NewsItem, NewsSource
    from .news import KEEP_DAYS, PER_SOURCE_PER_DAY, limit_per_source_day

    official = request.GET.get("burimi") == "zyrtare"
    items = NewsItem.objects.select_related("source").filter(source__is_active=True)
    if official:
        items = items.filter(source__is_official=True)
    checked = NewsSource.objects.filter(is_active=True).exclude(last_checked_at=None)
    return render(request, "calculator/news.html", {
        "items": limit_per_source_day(items.iterator()),
        "per_day": PER_SOURCE_PER_DAY,
        "unfiltered": NewsSource.objects.filter(is_active=True, skip_keyword_filter=True),
        "official": official,
        "updated_at": checked.order_by("-last_checked_at").values_list("last_checked_at", flat=True).first(),
        "sources": NewsSource.objects.filter(is_active=True),
        "keep_days": KEEP_DAYS,
        "rates": get_rates(),
        "page_title": page_title("Lajme për pagat"),
        "page_description": "Lajmet e fundit për pagat, tatimet, sigurimet dhe pensionet në Shqipëri, "
                            "nga burime zyrtare dhe media ekonomike, me lidhje te artikulli origjinal.",
    })


def privacy(request):
    return render(request, "calculator/privacy.html", {
        "rates": get_rates(),
        "page_title": page_title("Privatësia"),
        "page_description": "Si i trajton Llogaritësi i Pagës të dhënat e tua: çfarë ruhet për kujtesat me email dhe si fshihen.",
    })


ROBOTS_TXT = """User-agent: *
Disallow: /admin/
Disallow: /cron/
Disallow: /abonohu/

Sitemap: {site}/sitemap.xml
"""


def robots_txt(request):
    return HttpResponse(ROBOTS_TXT.format(site=settings.SITE_URL.rstrip("/")), content_type="text/plain")


def overtime(request):
    """Orë shtesë dhe festa. POST, asgjë nuk ruhet."""
    rates = get_rates()
    rules = get_labor_rules()
    result = None
    form = OvertimeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        if d["pay_mode"] == "monthly":
            monthly, hourly = d["pay"], d["pay"] / rules["monthly_hours"]
        else:
            hourly, monthly = d["pay"], d["pay"] * rules["monthly_hours"]
        hours = {k: d[k] for k in ("ot_normal", "ot_rest", "ot_holiday", "rest_day", "holiday",
                                   "evening", "evening_ot", "night", "night_ot")}
        calc = overtime_pay(hourly, rules, combine=d["combine"], **hours)
        result = {
            **calc,
            "mode": d["pay_mode"],
            "hourly": hourly,
            "monthly": round(monthly),
            "net": net_effect(monthly, calc["total"], rates),
            "warnings": warnings_for(hourly, rules, d["ot_normal"] + d["ot_rest"] + d["ot_holiday"]),
            "combine": d["combine"],
        }
    response = render(request, "calculator/overtime.html", {
        "form": form,
        "result": result,
        "rules": rules,
        "rates": rates,
        "page_title": page_title("Orë shtesë dhe festa"),
        "page_description": "Llogarit pagesën për orët shtesë, punën e natës, ditën e diel dhe festat zyrtare "
                            "sipas Kodit të Punës, nga paga mujore ose orare.",
    })
    add_never_cache_headers(response)
    return response


def notice(request):
    """Njoftimi dhe dëmshpërblimi. POST, asgjë nuk ruhet."""
    rules = get_notice_rules()
    result = None
    if request.method == "POST":
        form = NoticeForm(request.POST)
        if form.is_valid():
            d = form.cleaned_data
            by_employer = d["by"] == "employer"
            result = calculate_notice(
                start=d["start"], notice_date=d["notice_date"], monthly=d["monthly"],
                by_employer=by_employer, r=rules, fixed_term=d["fixed_term"],
                contract_end=d["contract_end"], probation=d["probation"],
                misconduct=d["misconduct"] and by_employer,
                notice_not_respected=d["notice_not_respected"],
                procedure_not_followed=d["procedure_not_followed"],
                worker_left_without_notice=d["worker_left"] and not by_employer,
            )
            result["monthly"] = round(d["monthly"])
    else:
        form = NoticeForm(initial={"notice_date": timezone.localdate()})
    response = render(request, "calculator/notice.html", {
        "form": form,
        "result": result,
        "rules": rules,
        "rates": get_rates(),
        "page_title": page_title("Njoftimi dhe dëmshpërblimi"),
        "page_description": "Sa është afati i njoftimit dhe shpërblimi për vjetërsi kur largohesh nga puna "
                            "në Shqipëri, sipas Kodit të Punës. Llogaritje falas, pa regjistrim.",
    })
    add_never_cache_headers(response)
    return response


def calendar_view(request):
    """Kalendari: festat zyrtare, ditët e punës sipas muajve, paga minimale dhe afatet."""
    from .calendar_rules import holiday_rows, working_months
    from .models import Deadline, Holiday

    years = sorted({d.year for d in Holiday.objects.values_list("date", flat=True)})
    today = timezone.localdate()
    try:
        year = int(request.GET.get("viti", ""))
    except ValueError:
        year = None
    if year not in years:
        preferred = [today.year + 1] if today.month == 12 else []
        year = next((y for y in preferred + [today.year] if y in years), years[-1] if years else today.year)

    holidays = list(Holiday.objects.filter(date__year=year))
    rates, labor = get_rates(year), get_labor_rules(year)
    hours_per_day = labor["normal_week_hours"] / 5
    if hours_per_day == int(hours_per_day):
        hours_per_day = int(hours_per_day)  # 8, jo 8.0
    months = working_months(year, [h.date for h in holidays], hours_per_day)
    return render(request, "calculator/calendar.html", {
        "year": year,
        "years": years,
        "rows": holiday_rows(holidays),
        "months": months,
        "total_days": sum(m["days"] for m in months),
        "total_hours": sum(m["hours"] for m in months),
        "hours_per_day": hours_per_day,
        "has_provisional": any(h.is_provisional for h in holidays),
        "deadlines": Deadline.objects.filter(year=year),
        "rates": rates,
        "labor": labor,
        "page_title": page_title(f"Kalendari {year}"),
        "page_description": f"Festat zyrtare {year} në Shqipëri me ditët e pushimit, ditët dhe orët e punës për çdo muaj, "
                            "paga minimale dhe afatet e tatimeve.",
    })


def self_employed(request):
    """I vetëpunësuar / freelancer. POST, asgjë nuk ruhet."""
    rates = get_rates()
    rules = get_self_employed_rules()
    result = None
    form = SelfEmployedForm(request.POST or None, min_wage=rates["min_wage"], social_cap=rates["social_cap"])
    if request.method == "POST" and form.is_valid():
        result = calculate_self_employed(r=rules, rates=rates, **form.cleaned_data)
    nxt = next_year_rules(rules["year"])
    pct = lambda x: format(x * 100, ".4g")  # 0.034 -> "3.4", 0.23 -> "23"
    response = render(request, "calculator/self_employed.html", {
        "form": form,
        "result": result,
        "rules": rules,
        "pct": {k: pct(rules[k]) for k in ("business_rate_1", "business_rate_2", "social_rate", "health_rate",
                                           "vat_rate", "deemed_expense_pct")},
        "next_vat_pct": pct(nxt["vat_rate"]) if nxt else None,
        "next_rules": nxt if nxt and (nxt["vat_threshold"] != rules["vat_threshold"]
                                      or nxt["vat_rate"] != rules["vat_rate"] or nxt["pending_vat_rate"]) else None,
        "pending_vat_pct": pct(rules["pending_vat_rate"]) if rules["pending_vat_rate"] else None,
        "next_pending_vat_pct": pct(nxt["pending_vat_rate"]) if nxt and nxt["pending_vat_rate"] else None,
        "rates": rates,
        "page_title": page_title("I vetëpunësuar / freelancer"),
        "page_description": "Sa paguan një i vetëpunësuar ose freelancer në Shqipëri: sigurimet, tatimi 0% deri në "
                            "14 milionë lekë, TVSH dhe rregulli i klientit të vetëm. Llogaritje falas, pa regjistrim.",
    })
    add_never_cache_headers(response)
    return response


def maternity(request):
    """Leja e lindjes. POST, asgjë nuk ruhet."""
    rates = get_rates()
    rules = get_maternity_rules()
    result = None
    form = MaternityForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        result = calculate_maternity(
            birth_date=d["birth_date"], children=d["children"], avg_gross=d["avg_gross"],
            paid_months=d["paid_months"], leave_start=d["leave_start"], insured_12=d["insured_12"],
            recent_child=d["recent_child"], r=rules, rates=rates,
        )
    response = render(request, "calculator/maternity.html", {
        "form": form,
        "result": result,
        "rules": rules,
        "rates": rates,
        "page_title": page_title("Leja e lindjes"),
        "page_description": "Sa merr gjatë lejes së lindjes në Shqipëri: 80% dhe 50% e pagës neto mesatare, "
                            "datat e lejes dhe shpërblimi për lindje. Llogaritje falas, pa regjistrim.",
    })
    add_never_cache_headers(response)
    return response

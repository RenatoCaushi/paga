"""Email-et me kujtesa: konfirmimi (double opt-in), afati i deklaratës vjetore
dhe ndryshimi i normave. Çdo email ka lidhje çregjistrimi.

Afati i deklaratës vjetore: 31 mars i vitit pasardhës
(Ligji 29/2023 "Për tatimin mbi të ardhurat", neni 61).
"""
import logging
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.core import mail, signing
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .models import Subscriber, TaxYear
from .payroll import gross_to_net

log = logging.getLogger(__name__)

DEADLINE_MONTH, DEADLINE_DAY = 3, 31
REMINDER_DAYS_BEFORE = 14
UNCONFIRMED_TTL = timedelta(days=7)
RESEND_AFTER = timedelta(minutes=10)
FILING_THRESHOLD = 1_200_000  # neni 67: deklarim i detyrueshëm mbi këtë të ardhur vjetore

SALT = {"confirm": "paga.subscribe.confirm", "unsubscribe": "paga.subscribe.unsubscribe"}


# --- Tokenët e nënshkruar (asgjë nuk ruhet në databazë) ---

def make_token(email, purpose):
    return signing.dumps(email.lower(), salt=SALT[purpose])


def read_token(token, purpose):
    """Kthen email-in ose None nëse tokeni është i pavlefshëm ose i skaduar."""
    max_age = UNCONFIRMED_TTL if purpose == "confirm" else None
    try:
        return signing.loads(token, salt=SALT[purpose], max_age=max_age)
    except signing.BadSignature:
        return None


def absolute(path):
    return settings.SITE_URL.rstrip("/") + path


def unsubscribe_url(email):
    return absolute(reverse("unsubscribe", args=[make_token(email, "unsubscribe")]))


# --- Dërgimi ---

def _message(sub, subject, template, context, connection=None):
    unsub = unsubscribe_url(sub.email)
    body = render_to_string(f"calculator/emails/{template}.txt", {
        **context, "sub": sub, "unsubscribe_url": unsub, "site_url": settings.SITE_URL,
    })
    return mail.EmailMessage(
        subject=subject, body=body, to=[sub.email], connection=connection,
        headers={"List-Unsubscribe": f"<{unsub}>",
                 "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"},
    )


def _send(msg):
    """Dërgon një email; një adresë e gabuar nuk ndalon të tjerat."""
    try:
        msg.send()
        return True
    except Exception:
        log.exception("Dërgimi i email-it dështoi")
        return False


def send_confirmation(sub):
    confirm = absolute(reverse("confirm", args=[make_token(sub.email, "confirm")]))
    if _send(_message(sub, "Konfirmo abonimin · Llogaritësi i Pagës", "confirm",
                      {"confirm_url": confirm})):
        sub.confirmation_sent_at = timezone.now()
        sub.save(update_fields=["confirmation_sent_at"])


def deadline_for(today):
    """Afati i ardhshëm i deklaratës (31 mars) dhe viti tatimor që deklarohet."""
    deadline = date(today.year, DEADLINE_MONTH, DEADLINE_DAY)
    if today > deadline:
        deadline = date(today.year + 1, DEADLINE_MONTH, DEADLINE_DAY)
    return deadline, deadline.year - 1


def _send_deadline_reminders(today, now, connection):
    deadline, tax_year = deadline_for(today)
    window_start = deadline - timedelta(days=REMINDER_DAYS_BEFORE)
    if not (window_start <= today <= deadline):
        return 0
    start_dt = timezone.make_aware(datetime.combine(window_start, time.min))
    due = Subscriber.objects.filter(confirmed=True).exclude(deadline_reminder_sent_at__gte=start_dt)
    sent = 0
    for sub in due:
        annual = sub.gross_salary * 12 if sub.gross_salary else None
        msg = _message(
            sub, f"Kujtesë: deklarata vjetore e të ardhurave deri më {deadline:%d.%m.%Y}", "deadline",
            {"deadline": deadline, "tax_year": tax_year, "annual": annual,
             "threshold": FILING_THRESHOLD,
             "must_file": annual is not None and annual > FILING_THRESHOLD},
            connection)
        if not _send(msg):
            continue
        sub.deadline_reminder_sent_at = now
        sub.save(update_fields=["deadline_reminder_sent_at"])
        sent += 1
    return sent


def _send_rates_emails(today, connection):
    # Vetëm vitet aktive; "e reja" = aktivizuar së fundi (një vit i shtuar si joaktiv njoftohet kur aktivizohet).
    active = TaxYear.objects.filter(is_active=True, active_since__isnull=False)
    latest = active.order_by("-active_since").first()
    # Vetëm për normat e vitit aktual ose të ardhshëm (jo kur plotësohet një vit i vjetër).
    if latest is None or latest.year < today.year:
        return 0
    previous = active.filter(year__lt=latest.year).order_by("-year").first()
    new_rates = latest.as_rates()
    old_rates = previous.as_rates() if previous else None
    sent = 0
    for sub in Subscriber.objects.filter(confirmed=True, confirmed_at__lt=latest.active_since):
        if sub.rates_email_sent_at and sub.rates_email_sent_at >= latest.active_since:
            continue
        new = old = None
        if sub.gross_salary and sub.gross_salary >= new_rates["min_wage"]:
            new = gross_to_net(sub.gross_salary, new_rates)
            old = gross_to_net(sub.gross_salary, old_rates) if old_rates else None
        msg = _message(sub, f"Normat e pagës për {latest.year} janë përditësuar", "rates",
                       {"rates": new_rates, "new": new, "old": old,
                        "diff": new["net"] - old["net"] if new and old else None,
                        "old_year": previous.year if previous else None}, connection)
        if not _send(msg):
            continue
        sub.rates_email_sent_at = timezone.now()  # krahasohet me created_at real
        sub.save(update_fields=["rates_email_sent_at"])
        sent += 1
    return sent


def send_due_emails(today=None):
    """Punë ditore (thirret nga cron): pastron abonimet e pakonfirmuara dhe dërgon kujtesat."""
    if today is None:
        now, today = timezone.now(), timezone.localdate()
    else:  # data e dhënë (teste / ekzekutim manual): "tani" = mesdita e asaj dite
        now = timezone.make_aware(datetime.combine(today, time(12)))
    purged, _ = Subscriber.objects.filter(
        confirmed=False, created_at__lt=now - UNCONFIRMED_TTL).delete()
    with mail.get_connection() as connection:
        deadline = _send_deadline_reminders(today, now, connection)
        rates = _send_rates_emails(today, connection)
    return {"deadline_reminders": deadline, "rates_emails": rates, "purged_unconfirmed": purged}

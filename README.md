# Llogaritësi i Pagës · Albanian Salary Calculator

**Live:** https://llogaritpagen.onrender.com

A Django web application that helps employees in Albania understand their salary: what they take home, whether their payslip is correct, and what they lose when part of their salary is paid in cash without being declared.

## The problem

Many workers in Albania do not know how their net salary is calculated, cannot tell whether the contributions and tax on their payslip are correct, and are often paid partly "in hand" (undeclared). Most do not realise that undeclared salary means lower pension, maternity and sick-leave benefits later. The official rules are spread across laws and instructions that are hard to read. This project turns them into a free, simple tool in Albanian.

## Features

- **Gross → net and net → gross calculator** with a full breakdown (social and health insurance, income tax), total employer cost and a chart.
- **"A është e saktë paga ime?" (payslip checker)**
  - Compares the contributions and tax on a payslip with the law and highlights every difference in lekë.
  - If the salary actually received (including cash) is higher than the declared one, explains in plain Albanian what the worker loses: pension, maternity and sick-leave benefits, and eligibility for unemployment benefit.
  - Gives a clearly labelled, simplified **estimate** of the monthly pension difference after 10, 20 and 30 years.
  - Links to official next steps: e-Albania contribution record, the State Labour Inspectorate and the Social Insurance Institute (ISSH).
  - Nothing entered on this page is stored. Data is sent by POST and responses are `no-store`.
- **"Orë shtesë dhe festa" (overtime and holidays)**: pay for overtime (+25%, or +50% on the weekly rest day and public holidays), Sunday and holiday work (+25%, plus paid rest for holidays), and evening (+20%) and night (+50%) work. It works from monthly or hourly pay and shows the gross amount and the approximate net. A checkbox decides whether the night premium stacks with overtime. Based on Labour Code art. 81, 87, 90, 91 and VKM 776/2025 (174 hours/month). Rates are editable per year in the admin (`LaborYear`).
- **"Njoftimi dhe dëmshpërblimi" (notice and severance)**: the notice period by length of employment (5 days in probation; 2 weeks, 1, 2 or 3 months), with the end date pushed to the end of the week or month. It also covers 20 h/week of job-search leave and severance of 15/30 of monthly gross per full year after 3 years. It shows what can be claimed when notice or the dismissal procedure is not respected, early termination of fixed-term contracts, and what a worker who walks out may owe. Based on Labour Code art. 142–149 and 153–156. All numbers are editable per year in the admin (`NoticeYear`).
- **"Leja e lindjes" (maternity leave)**: the maternity benefit for 365 days (390 for twins or more). It pays 80% of the average daily net base for the days before birth plus 150 days after, then 50%. The net base comes from the average gross, capped at the maximum insurable wage, and months without contributions are filled with the minimum wage. The daily average is the 12-month net base divided by 365; ISSH does not publish its exact method. The tool shows the leave dates (start, end of the 63-day work ban, end of the 80% part, end of leave) and the one-off birth grant (50% of the minimum wage per child). Based on Law 7703/1993 art. 27 and 29, VKM 77/2015 and Labour Code art. 104–105. Numbers are editable per year in the admin (`MaternityYear`).
- **"I vetëpunësuar / freelancer" (self-employed)**: contributions (23% social on a declared wage between the minimum and maximum wage, 3.4% health on twice the minimum wage), income tax (0% for gross income up to 14,000,000 ALL/year until 31.12.2029, otherwise 15%/23% on profit after the personal deduction) and what is left per year and month. It warns about VAT registration above the threshold and about the 80%/90% single-client rule (income may count as employment income), and compares the result with an employee at the same cost to the client. Based on Law 29/2023 art. 12, 14, 22, 24, 63, 69, Constitutional Court decision 52/2024, VKM 77/2015, Law 7703/1993 and Law 92/2014. Numbers per year in the admin (`SelfEmployedYear`); 2027 is seeded with the 5,000,000 ALL VAT threshold (VKM 822/2026, applies automatically) and a 21% VAT rate that stays inactive (`vat_rate_is_active`) until it is switched on in the admin; until then the previous active rate (20%) is used and 21% is shown as expected.
- **"Kalendari" (calendar, 2027)**: official public holidays with the weekday and the day off when a holiday falls on a weekend. The moved days are calculated: the Sunday holiday gets Monday first, and otherwise the next free working day (Labour Code art. 86); the result matches the Bank of Albania's 2027 closure days. Bajram dates are marked "data paraprake; caktohet zyrtarisht më vonë". It also shows working days and hours per month, the minimum wage (50,000 ALL every month) and minimum hourly wage (287.30 ALL), and the 2027 tax deadlines (Law 29/2023 art. 12, 61, 63, 65, 67). Holidays (`Holiday`) and deadlines (`Deadline`) are edited in the admin, so a new year needs no code.
- **"Lajme për pagat" (wage news)**: recent news about wages, tax, contributions, pensions and employment from RSS feeds. Official sources are DPT, ISSH and the Labour Inspectorate; the media sources are Monitor, Ekofin, Euronews Albania, BalkanWeb, Reporter.al and Panorama.
  - Each item shows only the title, source, date, a summary of at most 200 characters and a link to the original article. No images and no full text.
  - A filter switches between "Të gjitha" and "Burime zyrtare".
  - Items are kept only when the title or summary matches a keyword. The exception is sources with the admin checkbox "Pa filtër fjalësh" (`skip_keyword_filter`, set for ISSH and the Labour Inspectorate), which are shown in full.
  - The page shows at most 2 items per source per day, the newest ones, counted in Tirana time.
  - Keywords match whole words only, and "ë/e" and "ç/c" count as the same letter.
  - A trailing `*` in a keyword matches words that start with it (`tatim*`). A keyword in capitals (`TAP`) matches only in capitals.
  - Items older than 60 days are deleted.
  - Sources (`NewsSource`) and keywords (`NewsKeyword`) are edited in the admin.
  - Feeds are parsed with `defusedxml`.
  - Legal basis: Law 35/2016 on copyright, art. 12/1/d and 80.
- **Email reminders with double opt-in**
  - A reminder before the **31 March** deadline for the annual personal income declaration.
  - An email with the subscriber's recalculated net salary when a new year's rates are added.
  - Every email has an unsubscribe link, plus a one-click `List-Unsubscribe` header. Unsubscribing deletes the record.
  - Only the email address, optional salary, confirmed flag and dates are stored.
- **Rates editable in the Django admin:** one `TaxYear` row per year with its tax bands, no code change needed when the law changes. A new year can be prepared as inactive and switched on when the law is published.
- **SEO:** favicon, Open Graph and Twitter cards with a share image, canonical URLs, `robots.txt` and `sitemap.xml`.

## How the calculation works (2026)

Legal basis: Law 29/2023 "Për tatimin mbi të ardhurat" (art. 22 and 24) and Law 7703/1993 "Për sigurimet shoqërore".

| Item | Employee | Employer | Base |
|---|---|---|---|
| Social insurance | 9.5% | 15% | gross, capped at 186,416 ALL/month |
| Health insurance | 1.7% | 1.7% | full gross, no cap |

The minimum wage is 50,000 ALL/month.

**Monthly income tax (TAP).** A deduction depending on gross salary is subtracted first. The remaining base is taxed at 13% up to 170,000 ALL/month (2,040,000 ALL/year) and 23% above.

| Gross salary / month | Deduction | Tax |
|---|---|---|
| up to 50,000 | the whole amount | 0 |
| 50,001 – 60,000 | 35,000 | 13% × (gross − 35,000) |
| 60,001 – 200,000 | 30,000 | 13% × (gross − 30,000) |
| above 200,000 | 30,000 | 22,100 + 23% × (gross − 200,000) |

The tax bands are rows in a `TaxBand` table linked to each `TaxYear` (from / to monthly taxable base + rate), so any number of bands works. A `TaxYear` can be saved as **inactive** (`is_active = False`): it is ignored by every calculation until it is activated in the admin, and the "rates updated" email goes out when it is activated. Its `announcement` and `source_url` are shown as a note on every page during December of the previous year.

**2027 (seeded inactive).** The 2027 fiscal package, passed by Parliament in November 2026, widens the 13% band to 300,000 ALL gross/month, applies 23% from 300,000 to 700,000 and adds 30% above 700,000. The bands are 13% up to a base of 270,000, 23% up to 670,000 and 30% above. The row is activated once the law is published in the Official Gazette.

`net = gross − social − health − tax`.

**Net → gross.** Net salary drops slightly at 50,001 and 60,001, where the deduction changes. The inverse calculation therefore does a binary search inside each band where net grows steadily, and returns the lowest gross that gives the requested net.

**Pension estimate.** The old-age pension is a base amount plus **1% × years of insurance × average insured wage** (Law 7703/1993, art. 32). The base amount does not depend on salary. The monthly difference caused by undeclared pay is therefore estimated as `1% × years × (real gross − declared gross)`, both capped at the contribution ceiling. This is a simplified estimate in today's money. It ignores indexation, retirement-age rules and minimum pension. Official figures come only from [ISSH](https://www.issh.gov.al/).

**Annual declaration.** It is due by 31 March of the following year (Law 29/2023, art. 61). Employees must file if their annual income exceeds 1,200,000 ALL, if they work for more than one employer, or if they have more than 50,000 ALL of other income not taxed at source.

> Results are for information only. For official decisions consult an accountant, the General Directorate of Taxation or ISSH.

## Tech stack

- Python 3, Django 6
- SQLite locally, PostgreSQL in production (via `DATABASE_URL`)
- WhiteNoise for static files, Gunicorn
- Chart.js
- SMTP email (any provider)
- Deployed on Render, with scheduled jobs run by GitHub Actions

## Project structure

```
calculator/
  payroll.py        # pure salary formulas (gross→net, net→gross)
  checker.py        # payslip checker and benefit/pension estimates
  emails.py         # double opt-in, reminders, rate-change emails
  news.py           # RSS reading, cleaning, keyword filter, news refresh
  models.py         # TaxYear + TaxBand (rates and tax bands per year), Subscriber, tool settings per year
  management/commands/send_due_emails.py
  templates/calculator/ ...
config/             # Django settings and URLs
```

## Setup

```bash
git clone https://github.com/RenatoCaushi/paga.git
cd paga
python -m venv MyEnv
MyEnv\Scripts\activate          # Windows  (source MyEnv/bin/activate on Linux/macOS)
pip install -r requirements.txt
python manage.py migrate        # creates the tables and the 2026 rates row
python manage.py createsuperuser
python manage.py runserver
```

Open http://127.0.0.1:8000/. Rates are at http://127.0.0.1:8000/admin/. Without `EMAIL_HOST`, emails are printed to the console.

Run the tests:

```bash
python manage.py test
```

Send due emails manually:

```bash
python manage.py send_due_emails
```

### Production (Render)

- **Build command:** `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate`
- **Start command:** `gunicorn config.wsgi`
- **Scheduled jobs (GitHub Actions):** both workflows first wake the sleeping free Render service: they request `/robots.txt` every 10 seconds, for up to 3 minutes, until the real file (containing "Sitemap") comes back. They then call the endpoint with the header `X-Sync-Token` from the repository secret `SYNC_TOKEN`. The job fails unless the endpoint answers HTTP 200 with `"ok": true`. Both can also be started by hand from the Actions tab ("Run workflow"). The shared script is `.github/scripts/cron.sh`.
  - `.github/workflows/refresh-news.yml` calls `GET /cron/refresh-news/` every 2 hours.
  - `.github/workflows/send-emails.yml` calls `GET /cron/send-emails/` daily at 07:00 UTC (08:00 in Tirana in winter, 09:00 in summer).
- **News refresh:** `/cron/refresh-news/` only refreshes the news and never sends emails. The feeds are read in parallel with an 8-second timeout each, so the request stays within Gunicorn's 30-second limit.
- **Cron responses:** both endpoints always return small JSON with counts only (under 500 bytes), for example `{"ok": true, "sources": 9, "added": 3, "deleted": 0, "errors": 1}`.
  - Details of a failing feed are shown in the admin (`NewsSource.last_error`) and written to the logs.
  - An unexpected error returns `{"ok": false, "error": "<ExceptionName>"}` with status 500, and the full traceback goes to the Render logs (`django.request` and `calculator` loggers).
  - Database connections are checked before reuse (`conn_health_checks`), because Neon closes idle connections.

## Environment variables

| Name | Purpose |
|---|---|
| `SECRET_KEY` | Django secret key |
| `DEBUG` | `False` in production |
| `DATABASE_URL` | PostgreSQL connection URL; SQLite is used when unset |
| `SITE_URL` | Public base URL, used in emails, canonical and Open Graph tags |
| `SYNC_TOKEN` | Secret for the `/cron/send-emails/` and `/cron/refresh-news/` endpoints. Set the same value on Render and as a GitHub Actions repository secret |
| `EMAIL_HOST` | SMTP server. When unset, the subscribe form is hidden, `/abonohu/` returns 404 and the cron endpoint sends nothing |
| `EMAIL_PORT` | SMTP port (default 587) |
| `EMAIL_HOST_USER` | SMTP username |
| `EMAIL_HOST_PASSWORD` | SMTP password or API key |
| `EMAIL_USE_TLS` | `True` / `False` (default `True`) |
| `DEFAULT_FROM_EMAIL` | Sender, e.g. `Llogaritësi i Pagës <noreply@your-domain>` |

## Author

**Renato Çaushi**: DTI Full Stack Python Software Developer program, 2026.

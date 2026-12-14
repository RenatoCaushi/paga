"""Lajme për pagat: lexon RSS, filtron me fjalë kyçe dhe ruan vetëm titullin,
lidhjen, datën dhe një përmbledhje të shkurtër (≤200 shenja), me burimin.

Baza: Ligji 35/2016 "Për të drejtat e autorit", neni 12/1/d (lajmet me karakter
të thjeshtë informimi nuk mbrohen) dhe neni 80 (informimi i publikut, me burimin).
"""
import html
import logging
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone as dt_timezone
from email.utils import parsedate_to_datetime

from defusedxml import ElementTree
from django.conf import settings
from django.utils import timezone

KEEP_DAYS = 60
SHOW_ITEMS = 30
PER_SOURCE_PER_DAY = 2  # që një burim i vetëm të mos e mbushë faqen
SUMMARY_MAX = 200
TIMEOUT = 8            # sekonda për burim; burimet lexohen paralelisht
MAX_BYTES = 3_000_000  # mos lexo feed-e gjigante

ATOM = "{http://www.w3.org/2005/Atom}"

logger = logging.getLogger(__name__)

# --- Pastrimi i tekstit ---

_BLOCKS = re.compile(r"<(script|style|figure)\b.*?</\1\s*>", re.S | re.I)
_TAGS = re.compile(r"<[^>]+>")
_NOISE = [
    re.compile(r"The post\b.*?\bappeared first on\b.*$", re.S | re.I),  # fundi i WordPress
    re.compile(r"\bContinue reading\b.*$", re.S | re.I),
    re.compile(r"\[\s*(?:…|\.\.\.)\s*\]"),
]


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")  # Postgres refuzon \x00 në tekst


def strip_html(text):
    text = _CONTROL.sub("", text or "")
    text = _BLOCKS.sub(" ", text)
    text = _TAGS.sub(" ", text)
    text = html.unescape(html.unescape(text))  # disa feed-e i kodojnë dy herë (&amp;#8230;)
    return re.sub(r"\s+", " ", text).strip()


def clean_summary(raw, limit=SUMMARY_MAX):
    text = strip_html(raw)
    for rx in _NOISE:
        text = rx.sub("", text)
    text = re.sub(r"\s+", " ", text).strip(" -–—")
    if len(text) <= limit:
        return text
    cut = text[:limit - 1]
    if " " in cut:
        cut = cut[:cut.rfind(" ")]
    return cut.rstrip(" ,;:.-–—") + "…"


# --- Fjalët kyçe ---

_FOLD = str.maketrans("ëËçÇ", "eEcC")


def fold(text):
    """'ë' = 'e' dhe 'ç' = 'c', se shumë faqe shkruajnë pa to."""
    return text.translate(_FOLD)


def keyword_regex(word):
    """Fjalë e plotë; '*' në fund = fjala nis kështu; vetëm shkronja të mëdha = dallon shkronjat."""
    word = fold(word.strip())
    prefix = word.endswith("*")
    word = word.rstrip("*").strip()
    if not word:
        return None
    body = r"\s+".join(re.escape(w) for w in word.split())
    end = r"" if prefix else r"(?!\w)"
    flags = 0 if word.isupper() else re.IGNORECASE
    return re.compile(r"(?<!\w)" + body + end, flags)


def compile_keywords(words):
    return [rx for rx in map(keyword_regex, words) if rx]


def matches(text, patterns):
    text = fold(text)
    return any(rx.search(text) for rx in patterns)


# --- Leximi i RSS / Atom ---

def _text(el, tag):
    child = el.find(tag)
    return (child.text or "") if child is not None else ""


def _date(raw):
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        d = parsedate_to_datetime(raw)  # RSS: "Sun, 13 Dec 2026 10:00:00 +0100"
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(raw.replace("Z", "+00:00"))  # Atom
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=dt_timezone.utc)


def _safe_link(link):
    link = (link or "").strip()
    ok = link.startswith(("https://", "http://")) and len(link) <= 500 and not _CONTROL.search(link)
    return link if ok else ""


def parse_feed(data):
    """Kthen [{title, link, published, text}] nga RSS 2.0 ose Atom. XML-ja lexohet me defusedxml."""
    root = ElementTree.fromstring(data)
    out = []
    for item in root.iter("item"):
        out.append({
            "title": _text(item, "title"),
            "link": _text(item, "link"),
            "published": _date(_text(item, "pubDate")),
            "text": _text(item, "description"),
        })
    for entry in root.iter(f"{ATOM}entry"):
        link = next((l.get("href") for l in entry.findall(f"{ATOM}link")
                     if l.get("rel", "alternate") == "alternate"), "")
        out.append({
            "title": _text(entry, f"{ATOM}title"),
            "link": link,
            "published": _date(_text(entry, f"{ATOM}published") or _text(entry, f"{ATOM}updated")),
            "text": _text(entry, f"{ATOM}summary"),
        })
    for it in out:
        it["title"] = strip_html(it["title"])[:300]
        it["link"] = _safe_link(it["link"])
        it["text"] = it["text"] or ""
    return [it for it in out if it["title"] and it["link"]]


def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": f"LlogaritesiPages/1.0 (+{settings.SITE_URL})",
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read(MAX_BYTES)


# --- Shfaqja ---

def limit_per_source_day(items, per_day=PER_SOURCE_PER_DAY, total=SHOW_ITEMS):
    """Nga lajmet e renditura më të rejat në fillim, mban deri në `per_day` për
    burim në ditë (ora e Tiranës) dhe gjithsej deri në `total`."""
    seen, out = {}, []
    for item in items:
        key = (item.source_id, timezone.localdate(item.published))
        if seen.get(key, 0) >= per_day:
            continue
        seen[key] = seen.get(key, 0) + 1
        out.append(item)
        if len(out) >= total:
            break
    return out


# --- Rifreskimi (thirret nga /cron/refresh-news/) ---

def refresh_news(now=None, fetcher=None):
    from .models import NewsItem, NewsKeyword, NewsSource

    fetcher = fetcher or fetch
    now = now or timezone.now()
    oldest = now - timedelta(days=KEEP_DAYS)
    patterns = compile_keywords(NewsKeyword.objects.filter(is_active=True).values_list("word", flat=True))
    sources = list(NewsSource.objects.filter(is_active=True))

    def load(source):
        try:
            return source, parse_feed(fetcher(source.feed_url)), ""
        except Exception as exc:  # një burim i prishur nuk ndal të tjerët
            return source, [], f"{type(exc).__name__}: {exc}"[:300]

    with ThreadPoolExecutor(max_workers=max(1, min(8, len(sources)))) as pool:
        results = list(pool.map(load, sources))

    added, errors = 0, 0
    for source, items, error in results:
        try:
            added += _store(source, items, patterns, now, oldest)
        except Exception as exc:  # p.sh. gabim databaze për një lajm: vazhdo me burimet e tjera
            logger.exception("Lajmet: ruajtja dështoi për %s", source.name)
            error = error or f"{type(exc).__name__}: {exc}"[:300]
        if error:
            errors += 1
            logger.warning("Lajmet: %s – %s", source.name, error)
        source.last_checked_at = now
        source.last_error = error
        source.save(update_fields=["last_checked_at", "last_error"])

    deleted, _ = NewsItem.objects.filter(published__lt=oldest).delete()
    # Përgjigje e vogël (vetëm numra) për punët e planifikuara (GitHub Actions); detajet janë te log-et dhe në admin.
    return {"sources": len(sources), "added": added, "deleted": deleted, "errors": errors}


def _store(source, items, patterns, now, oldest):
    from django.db import transaction
    from .models import NewsItem

    added = 0
    for it in items:
        published = min(it["published"] or now, now)
        if published < oldest:
            continue
        summary_full = clean_summary(it["text"], limit=10_000)
        if not source.skip_keyword_filter and not matches(f"{it['title']} {summary_full}", patterns):
            continue
        with transaction.atomic():
            _, created = NewsItem.objects.get_or_create(link=it["link"], defaults={
                "source": source, "title": it["title"], "published": published,
                "summary": clean_summary(it["text"]),
            })
        added += created
    return added

"""미국 경기·소비 설문의 최신 발표와 S&P Global 원문 위치를 찾는다."""

import datetime as dt
import http.client
import json
import math
import re
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

from .fred import _ssl_context

CALENDAR_URL = 'https://alternativemarkets.ai/api/v1/calendar'
SP_INDEX = 'https://pmi.spglobal.com/Public/Release/PressReleases'
SP_INDEX_WWW = 'https://www.pmi.spglobal.com/Public/Release/PressReleases'
SP_PDF = re.compile(r'https://(?:www\.)?pmi\.spglobal\.com/Public/Home/PressRelease/[0-9a-f]{32}')
ISM_INDEX = 'https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports'
CB_INDEX = 'https://www.conference-board.org/topics/consumer-confidence/'
NY = ZoneInfo('America/New_York')
MONTHS = ('January', 'February', 'March', 'April', 'May', 'June',
          'July', 'August', 'September', 'October', 'November', 'December')
EVENTS = {
    'ISM Manufacturing PMI': 'ism_manufacturing',
    'ISM Services PMI': 'ism_services',
    'S&P Global Manufacturing PMI': 'sp_manufacturing',
    'S&P Global Services PMI': 'sp_services',
    'S&P Global Composite PMI': 'sp_composite',
    'CB Consumer Confidence': 'cb_confidence',
}
SP_TITLES = {
    'S&P Global Flash US PMI': 'sp_flash',
    'S&P Global US Manufacturing PMI': 'sp_manufacturing',
    'S&P Global US Services PMI': 'sp_services',
}
CATEGORIES = {
    'Business Confidence': tuple(k for k in EVENTS.values() if k != 'cb_confidence'),
    'Consumer Sentiment': ('cb_confidence',),
}


def _number(value):
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def latest(events, report_date):
    """Select published actuals through the report's US market close."""
    cutoff = dt.datetime.combine(dt.date.fromisoformat(report_date), dt.time(16), NY)
    by_key = {}
    for event in events:
        if not isinstance(event, dict) or event.get('ccode') != 'US':
            continue
        name, _, month = str(event.get('event', '')).rpartition(' (')
        key = EVENTS.get(name)
        value = _number(event.get('actual'))
        if key is None or value is None:
            continue
        try:
            scheduled = dt.datetime.fromisoformat(event['ts'])
        except (KeyError, TypeError, ValueError):
            continue
        if scheduled.tzinfo is None or scheduled > cutoff:
            continue
        released = scheduled.astimezone(NY).date()
        release_month = released.replace(day=1)
        prior_month = (release_month - dt.timedelta(days=1)).replace(day=1)
        ref = next((d for d in (release_month, prior_month) if MONTHS[d.month - 1][:3] + ')' == month), None)
        if ref is None:
            continue
        row = {'value': value, 'previous': _number(event.get('previous')), 'ref_month': ref.isoformat()[:7],
               'released_at': released.isoformat(), 'release_doc': key}
        if key.startswith('sp_'):
            row['stage'] = 'flash' if ref == release_month else 'final'
            row['release_doc'] = ('sp_flash' if row['stage'] == 'flash'
                                  else 'sp_services' if key == 'sp_composite' else key)
            row['publisher_url'] = SP_INDEX
        elif key == 'cb_confidence':
            row['publisher_url'] = CB_INDEX
        else:
            sector = 'pmi' if key == 'ism_manufacturing' else 'services'
            row['publisher_url'] = f'{ISM_INDEX}/{sector}/{MONTHS[ref.month - 1].lower()}/'
        by_key.setdefault(key, []).append((ref, scheduled, row))
    return {key: max(candidates, key=lambda item: item[:2])[2] for key, candidates in by_key.items()}


def sp_pdf_links(page):
    """The dated Services PDF includes the composite; the US Sector PDF is separate."""
    from lxml import html

    links = {}
    for item in html.fromstring(page).xpath('//div[@class="listItem"]'):
        title = item.xpath('string(./span[@class="releaseTitle"])').strip()
        key = SP_TITLES.get(title)
        url = item.xpath('string(.//a/@href)')
        if not key or not SP_PDF.fullmatch(url):
            continue
        stamp = item.xpath('string(./span[@class="releaseDate"])')
        try:
            day = dt.datetime.strptime(' '.join(stamp.split()), '%B %d %Y %H:%M UTC').date().isoformat()
        except ValueError:
            continue
        links[key, day] = url
    return links


def _read_calendar(url):
    with urllib.request.urlopen(url, timeout=12, context=_ssl_context()) as response:
        return response.read()


def _sp_links():
    from curl_cffi import requests

    # The www host has returned an HTTP 202 interstitial while the publisher's
    # other hostname served the same public index.
    for url in (SP_INDEX, SP_INDEX_WWW):
        try:
            response = requests.get(url, impersonate='safari', timeout=12)
        except requests.RequestsError:
            continue
        if response.status_code == 200:
            links = sp_pdf_links(response.content)
            if links:
                return links
    return {}


def collect(report_date):
    """A calendar outage leaves only its category unavailable. PDF lookup is optional."""
    first = dt.date.fromisoformat(report_date) - dt.timedelta(days=62)
    rows, errors = {}, {}
    # The API caps results at 500 and sorts oldest first. Restrict both queries by category.
    for category, keys in CATEGORIES.items():
        query = urllib.parse.urlencode({'country': 'US', 'from': first.isoformat(),
                                       'to': report_date, 'category': category})
        url = f'{CALENDAR_URL}?{query}'
        try:
            payload = json.loads(_read_calendar(url))
            events = payload['data']
            if not isinstance(events, list) or len(events) >= 500:
                raise ValueError('calendar response unavailable or truncated')
            confirmed = latest(events, report_date)
        except (OSError, http.client.HTTPException, TypeError, KeyError, ValueError) as exc:
            for key in keys:
                errors[key] = f'미국 설문 발표 일정 수집 실패 ({type(exc).__name__})'
            continue
        for key, row in confirmed.items():
            if key in keys:
                row['source_url'] = url
                rows[key] = row
    if any(key.startswith('sp_') for key in rows):
        try:
            links = _sp_links()
        except Exception as exc:
            print(f'S&P Global 발표 목록 수집 실패 ({type(exc).__name__})')
        else:
            for row in rows.values():
                pdf = links.get((row['release_doc'], row['released_at']))
                if pdf:
                    row['pdf_url'] = pdf
    return rows, errors

"""Collect Japanese original evidence without storing article text in Git."""

from datetime import date
import json
import math
import re
import unicodedata
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
import requests

from scripts.japan.native_daily import Invalid, source_packet, validate_closing
from common.cb_collect import pdf_text
from japan.daily_prices import NIKKEI_CSV
from japan.news import extract_body

NEWS_HOSTS = {"finance.yahoo.co.jp", "s.kabutan.jp"}
OFFICIAL_HOSTS = {"www2.jpx.co.jp", "www.esri.cao.go.jp", "www.boj.or.jp", "www.tel.co.jp", "indexes.nikkei.co.jp"}
TDNET = "https://www.release.tdnet.info/inbs"
GDP_MENU = "https://www.esri.cao.go.jp/jp/sna/menu.html"
FILING_TOPICS = (
    (r"自己株式|自社株買い", r"自己株式の取得枠設定|自己株式の取得に係る事項|自己株式取得に係る事項"),
    (r"(?:利益|業績)予想.{0,8}(?:上方|下方)修正|(?:上方|下方)修正", r"業績予想の修正"),
)


def download(url, hosts):
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.netloc not in hosts
            or parts.username is not None or parts.fragment):
        raise Invalid(f"未対応の資料URL: {url}")
    # Only reopen known publisher hosts. A publisher redirect is not evidence.
    try:
        with requests.get(url, timeout=15, allow_redirects=False, stream=True) as response:
            if response.status_code != 200:
                raise Invalid(f"資料取得 HTTP {response.status_code}: {url}")
            data = bytearray()
            for chunk in response.iter_content(chunk_size=65536):
                data.extend(chunk)
                if len(data) > 12_000_000:
                    raise Invalid(f"資料サイズ上限: {url}")
    except requests.RequestException as exc:
        raise Invalid(f"資料取得失敗: {url}: {exc}") from exc
    return bytes(data)


def article(url, page):
    soup = BeautifulSoup(page, "html.parser")
    metadata = []
    for node in soup.select('script[type="application/ld+json"]'):
        try:
            structured = json.loads(node.get_text())
        except ValueError:
            continue
        for row in structured if isinstance(structured, list) else [structured]:
            if not isinstance(row, dict) or row.get("@type") != "NewsArticle":
                continue
            main = row.get("mainEntityOfPage")
            if isinstance(main, dict):
                main = main.get("@id")
            if main == url:
                metadata.append(row)
    if len(metadata) != 1:
        raise Invalid(f"発行時刻を記事に結び付けられない: {url}")
    title, published = (metadata[0].get(key) for key in ("headline", "datePublished"))
    if urlsplit(url).hostname == "s.kabutan.jp":
        body_node = soup.select_one("article .news-body")
        body = body_node.get_text(" ", strip=True) if body_node else ""
    else:
        body = extract_body(page)
    if not title or not published or len(body) < 100:
        raise Invalid(f"記事の正文・発行時刻を確認できない: {url}")
    return title, published, body


def document_has_date(text, day):
    d = date.fromisoformat(day)
    normalized = unicodedata.normalize("NFKC", text[:3200])
    return bool(re.search(rf"(?<!\d){d.year}\)?\s*年\s*0?{d.month}\s*月\s*0?{d.day}\s*日", normalized))


def _day_items(news, session):
    if news.get("report_date") != session:
        raise Invalid("当日の日本語ニュース一覧が必要")
    return news.get("items", ())


def cabinet_candidate(news, session):
    for row in _day_items(news, session):
        title = unicodedata.normalize("NFKC", row.get("title") or "")
        match = (re.search(r"景気動向(?:一致)?指数.{0,16}?(\d{1,2})月", title)
                 or re.search(r"(?<!\d)(\d{1,2})月(?:分|の)?景気動向(?:一致)?指数", title))
        if not match or not row.get("url"):
            continue
        day = date.fromisoformat(session)
        month = int(match[1])
        if not 1 <= month <= 12:
            continue
        year = day.year - (month > day.month)
        return {"news_url": row["url"],
                "official_url": f"https://www.esri.cao.go.jp/jp/stat/di/{year}{month:02}psummary.pdf",
                "official_title": f"内閣府 景気動向指数 {month}月分速報",
                "official_published": f"{session}T14:00:00+09:00"}
    return None


def gdp_candidate(news, session, releases):
    items = _day_items(news, session)
    day = date.fromisoformat(session)
    for event in releases:
        if (event.get("date"), event.get("kind"), event.get("cov")) != (session, "release", "gdp"):
            continue
        period = re.fullmatch(r"GDP ([12])차 속보\((\d{1,2})-(\d{1,2})월기\)", event.get("name_ko", ""))
        if not period or not event.get("time_jst"):
            continue
        revision, first, last = period.groups()
        year = day.year - (int(first) > day.month)
        for row in items:
            title = unicodedata.normalize("NFKC", row.get("title") or "")
            if not row.get("url") or not re.match(rf"^GDP\s*{revision}次速報[、,\s]*{first}[-─–~～−ー]{last}月期", title):
                continue
            japanese_period = f"{year}年{first}-{last}月期"
            return {"news_url": row["url"], "official_url": GDP_MENU,
                    "official_title": f"内閣府 {japanese_period}四半期別GDP{revision}次速報",
                    "official_published": f"{session}T{event['time_jst']}:00+09:00",
                    "gdp_period": japanese_period, "gdp_revision": revision}
    return None


def tdnet_rows(page, day):
    soup = BeautifulSoup(page, "html.parser")
    for cell in soup.select("td.kjTitle"):
        row = cell.parent
        time, code, name = [row.select_one(f"td.kj{k}") for k in ("Time", "Code", "Name")]
        link = cell.find("a", href=True)
        if not all((time, code, name, link)):
            continue
        stamp = time.get_text(strip=True)
        ticker = code.get_text(strip=True)
        pdf = link["href"]
        if (not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", stamp) or not re.fullmatch(r"[A-Z0-9]{5}", ticker)
                or not re.fullmatch(r"\d{18}\.pdf", pdf)):
            continue
        yield {"time": f"{day}T{stamp}:00+09:00", "name": name.get_text(strip=True),
               "title": link.get_text(" ", strip=True), "url": f"https://www2.jpx.co.jp/disc/{ticker}/{pdf}"}


def _filings(day, fetch):
    key = day.replace("-", "")
    hosts = {"www.release.tdnet.info"}
    first = fetch(f"{TDNET}/I_list_001_{key}.html", hosts)
    text = BeautifulSoup(first, "html.parser").get_text(" ", strip=True)
    total = re.search(r"全\s*([\d,]+)件", text)
    if not total:
        raise Invalid(f"TDnet の件数を確認できない: {day}")
    pages = (int(total[1].replace(",", "")) + 99) // 100
    yield from tdnet_rows(first, day)
    for p in range(2, pages + 1):
        yield from tdnet_rows(fetch(f"{TDNET}/I_list_{p:03d}_{key}.html", hosts), day)


def _compact_title(text):
    return re.sub(r"[\s・･]", "", unicodedata.normalize("NFKC", text))


def company_candidate(news, session, previous, fetch=download):
    items = _day_items(news, session)
    articles = [(row["url"], _compact_title(row["title"]), topic)
                for row in items if row.get("category") == "industry" and row.get("url") and row.get("title")
                for signal, topic in FILING_TOPICS if re.search(signal, _compact_title(row["title"]))]
    if not articles:
        return None
    for day in (session, previous):
        if not day:
            continue
        filings = list(_filings(day, fetch))
        for url, headline, topic in articles:
            found = []
            for doc in filings:
                name = re.sub(r"^[GRP]-", "", _compact_title(doc["name"]))
                title = _compact_title(doc["title"])
                after_cutoff = day == session and doc["time"][11:16] > "16:30"
                if (not after_cutoff and len(name) >= 2 and headline.startswith(name)
                        and re.search(topic, title) and "訂正" not in title):
                    found.append(doc)
            if len(found) == 1:
                doc = found[0]
                return {"news_url": url, "official_url": doc["url"], "official_title": doc["title"],
                        "official_published": doc["time"]}
    return None


def _closing_candidates(news, session, snapshot):
    items = _day_items(news, session)
    status = snapshot.get("fetch_status", {})
    nikkei = snapshot.get("indices", {}).get("nikkei", {})
    close = nikkei.get("value")
    if (snapshot.get("session") != session or snapshot.get("complete") is not True
            or status.get("nikkei_csv") != "ok" or status.get("nikkei") != "ok"
            or nikkei.get("ok") is not True or nikkei.get("source") != "Nikkei Inc. official close"
            or type(close) not in (int, float) or not math.isfinite(close) or close <= 0):
        raise Invalid("当日の日経平均株価を公式CSVで確認できない")
    day = date.fromisoformat(session)
    for row in items:
        title = _compact_title(row.get("title") or "")
        if (row.get("category") == "market" and row.get("url") and
                re.search(r"(?:日経平均|東京株式).*(?:続伸|続落|反発|反落|大引け)", title)):
            # The pinned snapshot already contains the collector's verified CSV close.
            yield {"news_url": row["url"], "official_url": NIKKEI_CSV,
                    "official_title": "日本経済新聞社 日経平均株価 日次データ（CSV）",
                    "official_published": session,
                    "official_text": ("収集時に照合した公式CSVの当日行（終値）: "
                                      f"{day.year}年{day.month}月{day.day}日 {close:,.2f}円")}


def closing_candidate(news, session, snapshot):
    candidate = next(_closing_candidates(news, session, snapshot), None)
    if candidate:
        return candidate
    raise Invalid("公表原文と照合できる当日のニュースがない")


def _gdp_text(spec, payload):
    soup = BeautifulSoup(payload, "html.parser")
    day = date.fromisoformat(spec["official_published"][:10])
    period = spec["gdp_period"]
    label = f"{period}・{spec['gdp_revision']}次速報"
    heading = rf"{re.escape(label)}\({day.year}(?:\([^()]*\))?年{day.month}月{day.day}日公表\)"
    latest = soup.find_all("h2", string="最新の四半期別GDP速報")
    if len(latest) != 1:
        return None
    notice = latest[0].find_next_sibling(["h2", "h3"])
    if not notice or notice.name != "h3" or not re.fullmatch(
        heading, unicodedata.normalize("NFKC", notice.get_text(" ", strip=True))
    ):
        return None
    stats = notice.find_next_sibling(["h2", "h3"])
    if not stats or stats.name != "h2" or not stats.get_text(strip=True).startswith("主要統計データ"):
        return None
    growth = stats.find_next_sibling(["h2", "h3"])
    if not growth or growth.name != "h3" or growth.get_text(strip=True) != "四半期GDP成長率":
        return None
    period_node = growth.find_next_sibling()
    if not period_node or period_node.name != "p" or unicodedata.normalize(
        "NFKC", period_node.get_text(strip=True)
    ) != f"{period}(前期比)":
        return None
    figures = period_node.find_next_sibling()
    if not figures:
        return None
    real = next((p.get_text(" ", strip=True) for p in figures.select(".sna_main_data_number")
                 if p.get_text(strip=True).startswith("実質")), "")
    if not re.fullmatch(r"実質\s+[+-]?\d+(?:\.\d+)?%", unicodedata.normalize("NFKC", real)):
        return None
    return f"{label}（{day.year}年{day.month}月{day.day}日公表）\n{period}(前期比) {real}"


def _official_text(spec, payload):
    if spec["official_url"] == GDP_MENU and spec.get("gdp_period"):
        return _gdp_text(spec, payload)
    if urlsplit(spec["official_url"]).hostname != "indexes.nikkei.co.jp":
        return pdf_text(payload)
    soup = BeautifulSoup(payload, "html.parser")
    heading, report = soup.select_one("h1"), soup.select_one("main .idx-section")
    if not heading or not report:
        return None
    heading_text, report_text = heading.get_text(" ", strip=True), report.get_text(" ", strip=True)
    official_close = re.match(r"^日経平均株価\s+([\d,]+\.\d{2})\s", report_text)
    if not official_close or float(official_close[1].replace(",", "")) != spec.get("nikkei_close"):
        return None
    return heading_text + "\n" + report_text


def collect(spec, session, fetch=download):
    url = spec["news_url"]
    title, published, text = article(url, fetch(url, NEWS_HOSTS).decode("utf-8", errors="replace"))
    official = spec["official_url"]
    official_text = spec.get("official_text")
    if official_text is None:
        official_text = _official_text(spec, fetch(official, OFFICIAL_HOSTS))
    official_day = spec["official_published"][:10]
    if not official_text or not document_has_date(official_text, official_day):
        raise Invalid(f"公表文の発行日またはPDF本文を確認できない: {official}")
    packet = {"day": session, "news_url": url, "news_title": title, "news_published": published,
              "news_text": text, "official_url": official, "official_title": spec["official_title"],
              "official_published": spec["official_published"], "official_text": official_text}
    source_packet(packet, session)
    return packet


def _primary(news, snapshot, session, fetch):
    cabinet = cabinet_candidate(news, session)
    if cabinet:
        return collect(cabinet, session, fetch)
    gdp = gdp_candidate(news, session, snapshot["calendar"].get("today", []))
    if gdp:
        try:
            return collect(gdp, session, fetch)
        except Invalid as exc:
            print(f"GDP source could not be verified: {exc}", flush=True)
    selected = company_candidate(news, session, snapshot["prev_session"], fetch)
    if selected:
        return collect(selected, session, fetch)
    if "desk" not in snapshot:
        return collect(closing_candidate(news, session, snapshot), session, fetch)
    return None


def collect_daily(news, snapshot, session, fetch=download):
    packet = _market_sources(news, snapshot, session, fetch)
    if news.get("brokers"):
        from scripts.japan.broker_collect import reopen
        reports = reopen(news, session, fetch)
        if reports:
            packet["brokers"] = reports
    return packet


def _market_sources(news, snapshot, session, fetch):
    primary = _primary(news, snapshot, session, fetch)
    if "desk" not in snapshot:
        return primary
    urls = [item.get("url") for item in news["items"]]
    for spec in _closing_candidates(news, session, snapshot):
        url = spec["news_url"]
        if urls.count(url) != 1 or (primary and primary["news_url"] == url):
            continue
        try:
            close = collect(spec, session, fetch)
            validate_closing(close, session)
        except ValueError as exc:
            print(f"JP_CLOSE_SOURCE skipped {type(exc).__name__}", flush=True)
            continue
        return primary | {"closing": close} if primary else close
    if not primary:
        raise Invalid("公表原文と照合できる大引け記事がない")
    print("JP_CLOSE_SOURCE absent: no verified supplementary closing article", flush=True)
    return primary

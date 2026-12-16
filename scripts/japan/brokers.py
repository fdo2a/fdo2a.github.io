"""Dated commentary, separate from prices, official releases and digest news."""
from datetime import date, datetime, time, timedelta, timezone
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

JST = timezone(timedelta(hours=9))
# The research landing pages of DIR and Monex link to these public article lists.
SITES = {
    "nomura": ("https://www.nomura.co.jp/market/research/", "野村證券", "노무라증권"),
    "daiwa": ("https://www.daiwa.jp/market/report/", "大和証券", "다이와증권"),
    "dir": ("https://www.dir.co.jp/report/research/economics/japan/index.html", "大和総研", "다이와종합연구소"),
    "rakuten": ("https://media.rakuten-sec.net/", "楽天証券", "라쿠텐증권"),
    "monex": ("https://media.monex.co.jp/", "マネックス証券", "마넥스증권"),
    "phillip": ("https://www.phillip.co.jp/research/", "フィリップ・キャピタル証券", "필립캐피털증권"),
}
META = ("firm", "url", "published", "modified", "sha256")
TOKEN = re.compile(r"\{\{(broker_\w+)\}\}")


def home(firm):
    return "https://" + urlsplit(SITES[firm][0]).netloc


def metadata(row):
    return {k: row[k] for k in META}


def eligible(row, session):
    end = date.fromisoformat(session)
    start = end - timedelta(days=6)
    if not start <= date.fromisoformat(row["published"][:10]) <= end:
        return False
    cutoff = datetime.combine(end, time(16, 30), JST)
    for field in ("published", "modified"):
        raw = row[field]
        if len(raw) == 10:
            if raw >= session:
                return False
        elif datetime.fromisoformat(raw) > cutoff:
            return False
    return True


def keyed(rows):
    return {f"broker_{row['firm']}_{i}": row for i, row in enumerate(rows)}


def week(key, directory=Path("japan/data/news/brokers")):
    start = date.fromisoformat(key + "-1")
    end = (start + timedelta(days=6)).isoformat()
    selected = {}
    for i in range(7):
        day = (start + timedelta(days=i)).isoformat()
        path = directory / f"{day}.json"
        if not path.exists():
            continue
        for row in json.loads(path.read_bytes()):
            if row["published"][:10] == day and row["modified"][:10] <= end and row.get("summary_ko"):
                selected[day, row["url"]] = row
    return keyed(selected.values())


def citation(row, lang):
    _, ja, ko = SITES[row["firm"]]
    day = date.fromisoformat(row["published"][:10])
    label = (f"{ja}（{day.month}月{day.day}日）" if lang == "ja"
             else f"{ko}({day.month}월 {day.day}일)")
    return f'<a href="{escape(row["url"], quote=True)}">{label}</a>'


def expand(text, rows):
    def replace(match):
        if match[1] not in rows:
            raise ValueError(f"확인할 수 없는 기관 자료 {match[1]}")
        return citation(rows[match[1]], "ko")
    return TOKEN.sub(replace, text)

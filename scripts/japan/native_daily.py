"""Japan daily Japanese source edition and its reviewed Korean translation."""

from collections import Counter
from datetime import date, datetime, time, timezone, timedelta
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from scripts import build_japan_daily as J
from scripts.common import analytics, cb_gate, cb_quote, research_ledger
from scripts.ja import assemble, extract, gate, glossary
from scripts.japan import brokers as BR, daily_gate, daily_news_gate, daily_prices as PR, desk
from scripts.japan.native_news import Invalid, digest, news_row as _news_row
from scripts.us import news_expand, readability, style

R = J.R
JST = timezone(timedelta(hours=9))
BASE_FIELDS = ("title", "summary", "headline", "lead", "comment", "today", "equity",
               "bonds", "yen", "macro", "next")
PARAGRAPHS = {
    "comment": ("comment_evidence", "comment_mechanism", "comment_check", "comment_alternative",
                "comment_review", "comment_other", "comment_strategy"),
    "today": ("today_turn", "today_breadth", "today_cross"),
}
OPTIONAL = {"comment_alternative", "comment_review", "comment_other", "today_turn"}
CLOSING_FIELDS = ("news_url", "news_title", "news_published")


def validate_closing(source, session):
    if not _http(source.get("news_url")) or not source.get("news_title"):
        raise Invalid("大引け記事の出所を確認できない")
    try:
        stamp = datetime.fromisoformat(source["news_published"])
    except (TypeError, KeyError, ValueError) as exc:
        raise Invalid("大引け記事の時刻を確認できない") from exc
    local = stamp.astimezone(JST) if stamp.tzinfo else None
    if not local or local.date().isoformat() != session or not time(15, 30) <= local.time() <= time(16, 30):
        raise Invalid("大引け記事は当日15:30–16:30 JSTに限る")


REF = re.compile(r"\{\{([a-z][a-z_0-9]*)\}\}")
DECIMAL = re.compile(r"[+−-]?\d[\d,]*(?:\.\d+)?")
HANGUL = re.compile(r"[가-힣]")
KANA = re.compile(r"[ぁ-ゖァ-ヺ]")
PATHS = {
    "nikkei": ("indices.nikkei.value", "円", "포인트"),
    "nikkei_change": ("indices.nikkei.chg_pct", "%", "%"),
    "usd": ("fx.usdjpy.value", "円", "엔"),
    "usd_change": ("fx.usdjpy.chg_pct", "%", "%"),
    "jgb": ("jgb.10Y.value", "%", "%"),
    "jgb_change": ("jgb.10Y.chg_bp", "bp", "bp"),
}


def approval_binding(prose, page, context):
    return {"prose_sha256": digest(prose), "html_sha256": digest(page),
            "units": sorted(prose), **context}


def approve(verdict, prose, page, context, review_input=None):
    if not isinstance(verdict, dict):
        raise Invalid("検証結果の形式が無効")
    reviewed = verdict.get("reviewed")
    if (not isinstance(reviewed, list) or any(not isinstance(key, str) for key in reviewed)
            or Counter(reviewed) != Counter(prose.keys())
            or verdict.get("findings") != []):
        raise Invalid("全文の独立検証が完了していない: " + json.dumps(verdict, ensure_ascii=False))
    return approval_binding(prose, page, context) | {
        "verdict_sha256": digest(verdict), "review_input_sha256": digest(review_input)}


def approval_context(record):
    core = {"prose_sha256", "html_sha256", "units", "verdict_sha256", "review_input_sha256",
            "original_approval_sha256"}
    return {k: v for k, v in record.items() if k not in core}


def check_approval(record, prose, page, context):
    details = {key: record.get(key) for key in ("verdict_sha256", "review_input_sha256")}
    if (any(not isinstance(x, str) or not re.fullmatch("[0-9a-f]{64}", x) for x in details.values())
            or record != approval_binding(prose, page, context) | details):
        raise Invalid("検証済みの原稿、HTMLまたは根拠と異なる")


def refs_for(snapshot):
    refs = {}
    for key, (path, ja, ko) in PATHS.items():
        val = daily_gate.resolve(snapshot, path)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and daily_gate._finite(val):
            refs[key] = (path, str(val), ja, ko)
    for key, item in snapshot.get("desk", {}).get("facts", {}).items():
        if item["status"] == "current" and item["observation_date"] == snapshot["session"]:
            refs[key] = (f"desk.facts.{key}.value", str(item["value"]), *desk.UNITS[item["unit"]])
    return refs


def check_prose(unit_text, expected, lang, refs, brokers=None):
    if set(unit_text) != set(expected):
        raise Invalid("本文の段落IDが異なる")
    for key, value in unit_text.items():
        if not isinstance(value, str) or not value.strip() or any(x in value for x in ("<", ">", "NATIVEUNIT_")):
            raise Invalid(f"{key}: 本文は空でない平文に限る")
        if "OMIT" in value and (key not in OPTIONAL or value != "OMIT"):
            raise Invalid(f"{key}: 省略できない段落")
        if lang == "ja" and HANGUL.search(value):
            raise Invalid(f"{key}: 日本語原稿にハングルが残っている")
        if lang == "ko" and KANA.search(value):
            raise Invalid(f"{key}: 韓国語原稿に仮名が残っている")
        keys = REF.findall(value)
        plain = REF.sub("", value)
        citations = BR.TOKEN.findall(value)
        if citations and not (key in ("comment", "today") or key.startswith(("comment_", "today_"))):
            raise Invalid(f"{key}: リサーチの引用は市場判断か本日の相場に限る")
        if not set(keys) <= refs.keys() | (brokers or {}).keys() or "{{" in plain or "}}" in plain:
            raise Invalid(f"{key}: 確認できない市場データ参照")
        if keys and (key in ("title", "summary", "headline") or key.startswith("news_")):
            raise Invalid(f"{key}: この項目では市場データ参照を使えない")
        if not key.startswith(("news_", "boj_")) and (
                re.search(r"\d[\d,.]*\s*(?:円|銭|엔|원|bp|％|%)", plain, re.I)
                or re.search(r"\d[\d,]*\.\d+", plain)):
            raise Invalid(f"{key}: 市場の数値は確認済みデータを参照する")


def check_translation(ja, ko):
    if set(ja) != set(ko):
        raise Invalid("翻訳の段落IDが異なる")
    for key, original in ja.items():
        if (original == "OMIT") != (ko[key] == "OMIT"):
            raise Invalid(f"{key}: 省略段落が一致しない")
        if BR.TOKEN.findall(original) != BR.TOKEN.findall(ko[key]):
            raise Invalid(f"{key}: 引用した機関や順序が変わった")
        if Counter(REF.findall(original)) != Counter(REF.findall(ko[key])):
            raise Invalid(f"{key}: 数値参照が変わった")
        # The shared checker understands Japanese word signs but only Korean
        # symbols. Normalize for the comparison, never modify the reviewed copy.
        translated = re.sub(r"(플러스|마이너스)\s*(?=\d)",
                            lambda m: " +" if m[1] == "플러스" else " -", REF.sub("", ko[key]))
        problems = gate.check_unit(translated, REF.sub("", original))
        kinds = [p.code for p in problems if p.code in {"number", "order", "scale", "currency", "sign"}]
        if kinds:
            raise Invalid(f"{key}: 数値・通貨・規模・符号が変わった ({', '.join(kinds)})")


def finalize_page(page):
    return analytics.inject(readability.enhance_html(page))


def render_text(text, lang, refs, observation_dates=None, brokers=None):
    def ref(match):
        key = match[1]
        if key in (brokers or {}):
            return BR.citation(brokers[key], lang)
        path, number, ja, ko = refs[key]
        value = f'<span data-ref="{path}">{escape(number)}</span>{ja if lang == "ja" else ko}'
        period = (observation_dates or {}).get(key)
        return value + (f"（{period}）" if period else "")
    return REF.sub(ref, escape(text))


def _http(value):
    if not isinstance(value, str):
        return False
    parts = urlsplit(value)
    return parts.scheme == "https" and bool(parts.hostname) and parts.username is None


def source_packet(value, session):
    """Adapt the original-language research packet, with no translated summaries."""
    required = ("news_url", "news_title", "news_published", "news_text", "official_url",
                "official_title", "official_published", "official_text")
    if value.get("day") != session or any(not isinstance(value.get(k), str) or not value[k].strip()
                                          for k in required):
        raise Invalid("当日の記事本文と公表原文が必要")
    if not all(_http(value[k]) for k in ("news_url", "official_url")):
        raise Invalid("記事・公表の出所にはHTTPS URLが必要")
    cutoff = datetime.combine(date.fromisoformat(session), time(16, 30), JST)
    posted = datetime.fromisoformat(value["news_published"])
    if posted.tzinfo is None or posted.astimezone(JST).date() != cutoff.date() or posted > cutoff:
        raise Invalid("記事の時刻は当日16:30 JST以前")
    official = datetime.fromisoformat(value["official_published"])
    if official.tzinfo is None:
        official = official.replace(tzinfo=JST)
    if official > cutoff:
        raise Invalid("16:30 JST以降の公表は当日の根拠にできない")
    packet = {k: value[k] for k in required}
    extras = value.get("additional_official") or []
    for extra in extras:
        if (not _http(extra.get("url")) or not extra.get("text") or not extra.get("title")
                or date.fromisoformat(extra["date"]) > cutoff.date()):
            raise Invalid("追加公表原文の出所・日付を確認できない")
    if "closing" in value:
        close = value["closing"]
        validate_closing(close, session)
        if close["news_url"] == packet["news_url"] or not close.get("news_text"):
            raise Invalid("独立した大引け記事の本文が必要")
        packet["closing"] = {k: close[k] for k in (*CLOSING_FIELDS, "news_text")}
    if value.get("brokers"):
        for key, row in value["brokers"].items():
            if (not key.startswith("broker_") or not BR.eligible(row, session)
                    or not row.get("text") or digest(row["text"]) != row["sha256"]):
                raise Invalid("リサーチの本文または公表日時が一致しない")
        packet["brokers"] = value["brokers"]
    packet["additional_official"] = extras
    return packet


def _marker(key):
    return f"NATIVEUNIT_{key}_END"


def _section(name, heading, body):
    return f'<section class="card" data-section="{name}"><h2>{heading}</h2>\n{body}\n</section>'


BOJ_TITLES = {
    "boj_statement": ("金融政策決定会合の公表文", "금융정책 결정 공표문"),
    "boj_outlook": ("経済・物価情勢の展望（基本的見解）", "경제·물가 전망 기본 견해"),
    "boj_presser": ("総裁定例記者会見", "총재 정례 기자회견"),
    "boj_opinions": ("金融政策決定会合における主な意見", "금융정책 결정회의 주요 의견"),
    "boj_minutes": ("金融政策決定会合議事要旨", "금융정책 결정회의 의사요지"),
}
BOJ_SLOT = "NATIVEBOJSECTION"


def _source_body(item):
    text = item["text"]
    headers = list(re.finditer(r"(?m)^# [^\n]+\n# 원문: (?P<url>https://[^\s]+)\n\n", text))
    for i, head in enumerate(headers):
        if head["url"] == item["url"]:
            end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
            return text[head.end():end]
    return "" if headers else text


def _quote_matches(quote, item, kind):
    if not item.get("ok") or not _http(item.get("url")) or not item.get("text"):
        return False
    text = _source_body(item)
    if kind == "boj_presser":
        passages = re.findall(r"(?ms)^\s*[（(]答[）)]\s*(.*?)(?=^\s*[（(]問[）)]|\Z)", text)
        return any(not cb_quote.verify_quote(quote, answer, "ja") for answer in passages)
    return not cb_quote.verify_quote(quote, text, "ja")


class Boj:
    def __init__(self, state):
        self.events = state["due"]
        self.diffs = (state.get("diff"), state.get("outlook_diff"))
        self.changes = cb_gate.change_candidates(*self.diffs)
        self.fields = {}
        for i, event in enumerate(self.events):
            self.fields[f"boj_intro_{i}"] = event["key"]
            if cb_gate.corpus(event):
                for name in (f"quote_{i}_a", f"quote_{i}_b", f"idea_{i}", f"invalidation_{i}"):
                    self.fields[f"boj_{name}"] = event["key"]
        if self.changes:
            self.fields["boj_change"] = "change"
        self.keys = tuple(self.fields)

    def render(self, prose, lang, original):
        blocks = []
        for i, event in enumerate(self.events):
            key = escape(event["key"])
            day = escape(event["date"])
            intro = escape(prose[f"boj_intro_{i}"])
            blocks.append(f'<p data-cb-event="{key}">{day} · {intro}</p>')
            corpus = cb_gate.corpus(event)
            if not corpus:
                if re.search(r"\d", intro):
                    raise Invalid(f"{key}: 公表原文のないイベントには数値を掲載できない")
                continue
            keys = (f"boj_quote_{i}_a", f"boj_quote_{i}_b")
            quoted = [original[k] for k in keys]
            normalized = [cb_quote.normalize_cjk(q).strip(cb_quote._EDGE) for q in quoted]
            if normalized[0] in normalized[1] or normalized[1] in normalized[0]:
                raise Invalid(f"{key}: 同じ箇所から重複して引用している")
            for field, quote in zip(keys, quoted):
                # Match a specific official document, so the caption always identifies the source.
                source = next((s for s in event["sources"] if _quote_matches(quote, s, event["kind"])), None)
                if source is None:
                    raise Invalid(f"{key}: {field} が公表原文に一致しない")
                label = BOJ_TITLES[event["kind"]][lang == "ko"]
                trans = f'<p class="cb-trans">{escape(prose[field])}</p>' if lang == "ko" else ""
                blocks.append(
                    f'<div class="cb-quote" data-cb-quote="{key}"><blockquote lang="ja">{escape(quote)}</blockquote>'
                    f'{trans}<p class="caption"><a href="{escape(source["url"])}">{label}</a></p></div>')
            blocks.append(
                f'<div class="cb-idea" data-cb-idea="{i + 1}" data-cb-quote-ref="{key}">'
                f'<p>{escape(prose[f"boj_idea_{i}"])}</p><p data-invalidation="{i + 1}">'
                f'{escape(prose[f"boj_invalidation_{i}"])}</p></div>')
        if self.changes:
            blocks.append(f'<div data-cb-change="1"><p>{escape(prose["boj_change"])}</p>'
                          f'<p lang="ja">{escape(self.changes[0])}</p></div>')
        return "\n".join(blocks)


def _movers(snapshot):
    contrib = R.CB.is_on(snapshot)
    for group in snapshot["movers"]["groups"]:
        labels = []
        for member in group["members"]:
            label = f'{escape(member["name"])}({member["change_pct"]:+g}%)'
            if contrib:
                label += f'은 지수 기여 {member["contrib"]:+g}엔'
            labels.append(label)
        words = "확인된 재료는 없다." if contrib else "확인된 재료 없음."
        yield f'<p data-mover="{group["id"]}">{", ".join(labels)}. {words}</p>'


_FIXED_UNITS = {"개월": "カ月", "거래일": "営業日", "년": "年", "월": "月", "일": "日",
                "주": "週", "엔": "円", "원": "ウォン", "배": "倍"}
_UNIT = re.compile(r"(?<=\d)(" + "|".join(_FIXED_UNITS) + r")")
_LABEL_REF = re.compile(r"JPFIG_[A-Z]+_END")


def protect_label(source):
    """Bind numbers in the Japanese localization of trusted table text."""
    parts = {}

    def mask(match):
        key = f"JPFIG_{extract.letter(len(parts)).upper()}_END"
        parts[key] = match[0]
        return key

    text = DECIMAL.sub(mask, _UNIT.sub(lambda m: _FIXED_UNITS[m[1]], source))

    def restore(result):
        if Counter(_LABEL_REF.findall(result)) != Counter(parts.keys()):
            raise Invalid(f"固定表示の数値が変わった: {source}")
        return _LABEL_REF.sub(lambda m: parts[m[0]], result)

    return text, restore


class Daily:
    def __init__(self, snapshot, packet, records=(), previous=None, boj=None, *, replay=False):
        self.snapshot = snapshot
        self.session = snapshot["session"]
        compatible = snapshot.get("schema") == 2 or (replay and snapshot.get("schema") is None)
        if (not compatible or snapshot.get("complete") is not True
                or snapshot.get("jgb_recollect", False)):
            raise Invalid("確定済みの市場スナップショットが必要")
        self.packet = source_packet(packet, self.session)
        self.records = records
        self.previous = previous
        self.boj = boj or {"due": []}
        self.central_bank = Boj(self.boj)
        cases = [r for r in records if r["type"] == "cycle" and r["market"] == "jp"
                 and r["report_date"] == self.session]
        self.cycle = cases[-1] if cases else None
        if R.J.required(self.session) and not self.cycle:
            raise Invalid("当日の市場判断記録が必要")
        self.hypotheses = list(dict.fromkeys(
            (self.cycle or {}).get("reviewed_ids", []) + (self.cycle or {}).get("candidate_ids", [])))
        self.replay = replay
        self.expanded = "desk" in snapshot
        self.research = []
        if self.expanded and self.cycle:
            by_id = {row["id"]: row for row in records}
            ids = self.hypotheses + [x["hypothesis_id"] for x in self.cycle.get("unresolved", [])]
            self.hypotheses = list(dict.fromkeys(by_id[k].get("hypothesis_id", k) for k in ids))
            self.research = [by_id[k] for k in dict.fromkeys(ids + self.hypotheses)]
        self.refs = refs_for(snapshot)
        self.observation_dates = {}
        for key, (path, *_value) in self.refs.items():
            period = daily_gate._period_of(snapshot, path)
            if period and period != self.session:
                self.observation_dates[key] = period
        extra = [k for group in PARAGRAPHS.values() for k in group] if self.expanded else []
        self.keys = (*BASE_FIELDS, *extra, "news_head", "news_body",
                     *(f"hypothesis_{i}" for i in range(len(self.hypotheses))), *self.central_bank.keys)
        self.row = _news_row(self.packet, _marker("news_body"))
        self.frame = finalize_page(self._frame())

    def evidence(self):
        generated = R.FX.generated(self.snapshot)
        out = {"session": self.session, "facts": self.snapshot.get("facts", {}), "indices": self.snapshot["indices"],
                "fx": self.snapshot["fx"], "jgb": self.snapshot["jgb"],
                "macro": self.snapshot["macro"], "calendar": self.snapshot["calendar"],
                "contribution": self.snapshot.get("contrib", {}).get("sectors", []),
                "generated_market_facts": {k: re.sub("<[^>]+>", "", v) for k, v in generated.items()},
                "packet": self.packet, "previous": self.previous, "cycle": self.cycle,
                "market_refs": self.refs, "reference_dates_shown_with_values": self.observation_dates,
                "hypothesis_fields": {f"hypothesis_{i}": h for i, h in enumerate(self.hypotheses)}}
        if self.expanded:
            out.update(desk=self.snapshot["desk"], research=self.research,
                       closing_article="closing" if "closing" in self.packet else
                       "news_text" if self.packet["official_url"] == PR.NIKKEI_CSV else "absent")
        if self.central_bank.events:
            out |= {"boj_events": self.central_bank.events, "boj_fields": self.central_bank.fields,
                    "boj_diffs": self.central_bank.diffs}
        return out

    def binding(self, prose):
        context = {"session": self.session, "snapshot_sha256": digest(self.snapshot),
                "sources_sha256": digest(self.packet), "research_sha256": digest(self.records),
                "previous_sha256": digest(self.previous), "hypotheses": self.hypotheses,
                "macro_sha256": digest(prose["macro"])}
        if "schedule" in self.boj:
            context["boj_sha256"] = digest(self.boj)
        return context

    def _frame(self):
        snapshot, p = self.snapshot, _marker
        h = R.titles(self.session)
        parts = [f'<section class="card headline-card"><h1>{p("headline")}</h1><p>{p("lead")}</p></section>']
        tables = R.table_placeholders(R.CB.is_on(snapshot), R.PF.has_perf(snapshot), R.RT.has_six(snapshot))
        gen = R.FX.generated(snapshot)
        locations = {"equity": ("topix", "sectors", "usual", "contrib"), "bonds": ("curve",)}
        order = R.order(snapshot["calendar"].get("event_day"), boj=bool(self.central_bank.events))
        for key in order:
            body = [f'<p{" data-macro-view" if key == "macro" else ""}>{p(key)}</p>']
            if self.expanded:
                body += [f'<p>{p(field)}</p>' for field in PARAGRAPHS.get(key, ())]
            body = [f'<!--G:{x}-->' for x in locations.get(key, ()) if x in gen] + body
            body += [f'<!--T:{x}-->' for x in tables.get(key, ())]
            if key == "comment":
                body += [f'<p data-hypothesis="{escape(hid)}">{p(f"hypothesis_{i}")}</p>'
                         for i, hid in enumerate(self.hypotheses)]
            elif key == "equity":
                body += list(_movers(snapshot))
            elif key == "news":
                body = [f'<h3>산업·기업</h3><!--NEWS:{self.row["guid"]}|{p("news_head")}-->']
            elif key == "boj":
                body = [BOJ_SLOT]
            parts.append(_section(key, h[key], "\n".join(body)))
        raw = "\n".join(parts)
        errs = R.validate_body(raw, order, schema=snapshot.get("schema"),
                               b=R.B.has_b(snapshot), c=R.CB.is_on(snapshot),
                               p=R.PF.has_perf(snapshot), j=R.RT.has_six(snapshot))
        if errs:
            raise Invalid("\n".join(errs))
        expanded, errs = news_expand.expand(raw, {"items": [self.row]})
        if errs:
            raise Invalid("\n".join(errs))
        return R.assemble(expanded, {key: p(key) for key in ("title", "summary")}, snapshot,
                          cycle=(self.cycle or {}).get("id"))

    def chrome(self, localize):
        units = extract.split(self.frame).units
        fixed = {}
        todo = {}
        for unit in units:
            value = glossary.fixed_attr(unit.attr, unit.ko) if unit.kind == "attr" else glossary.fixed(unit.ko)
            if value is None:
                todo.setdefault(unit.ko, str(unit.uid))
            else:
                fixed[unit.uid] = value
        if todo:
            protected = {k: protect_label(raw) for raw, k in todo.items()}
            translated = localize({k: entry[0] for k, entry in protected.items()})
            if set(translated) != set(todo.values()):
                raise Invalid("固定表示の翻訳範囲が異なる")
            for unit in units:
                if unit.uid not in fixed:
                    key = todo[unit.ko]
                    val = protected[key][1](translated[key])
                    issues = gate.check_unit(unit.ko, val)
                    if any(i.code == "sign" or (not i.soft and i.code in
                           ("number", "scale", "placeholder", "hangul", "empty")) for i in issues):
                        raise Invalid(f"固定表示 {unit.ko}: {issues}")
                    fixed[unit.uid] = val
        path = f"japan/daily/{self.session}.html"
        page = assemble.build(self.frame, path, fixed, ko_url=f"https://fdo2a.github.io/{path}")
        return page

    def render(self, prose, lang, frame=None, *, original=None):
        brokers = self.packet.get("brokers")
        check_prose(prose, self.keys, lang, self.refs, brokers)
        if (prose.get("comment_review") == "OMIT"
                and any((self.previous or {}).get(k) for k in ("comment", "next"))):
            raise Invalid("前回の見方と今回確認できた範囲を明記する")
        page = self.frame if frame is None else frame
        for key in self.keys:
            if key in self.central_bank.fields:
                continue
            word = _marker(key)
            if word not in page:
                raise Invalid(f"組み立て時に段落を失った: {key}")
            if prose[key] == "OMIT":
                paragraph = f"<p>{word}</p>"
                if page.count(paragraph) != 1:
                    raise Invalid(f"{key}: 省略段落が見つからない")
                page = page.replace(paragraph, "")
                continue
            if key in ("title", "summary"):
                text = escape(prose[key], quote=True)
            else:
                text = render_text(prose[key], lang, self.refs, self.observation_dates, brokers)
            page = page.replace(word, text)
        if self.central_bank.events:
            if page.count(BOJ_SLOT) != 1:
                raise Invalid("日銀欄の挿入箇所を失った")
            page = page.replace(BOJ_SLOT, self.central_bank.render(prose, lang, original or prose))
        if "NATIVEUNIT_" in page:
            raise Invalid("未組み立ての本文")
        page = finalize_page(page)
        if lang == "ja":
            issues = gate.check_doc(page, self.frame)
            base = daily_gate._numbers(daily_gate._data_only(self.snapshot))

            def invented(scope, extra):
                bad = daily_gate._figures_of(scope) - base - extra
                return [f"日銀欄に出所のない数値: {n}" for n in sorted(bad)
                        if not re.fullmatch(r"[0-9]|1[0-2]|20[2-3][0-9]", n)]

            issues += daily_gate._check_boj(page, self.boj, self.session, invented, japanese_original=True)
            if issues:
                raise Invalid(str(issues))
        return page

    def check_ko(self, page, prose):
        row = self.row | {"summary_ko": prose["news_body"]}
        news = {"report_date": self.session, "items": [row]}
        rec = {"records": self.records} if self.cycle else None
        errors = daily_gate.check(page, self.snapshot, self.session, news=news, research=rec,
                                  boj=self.boj, require_macro_view=True)
        errors += daily_news_gate.check(page, news, self.session)
        errors += [entry["message"] for entry in style.findings(page) if entry.get("level", "fail") == "fail"]
        if errors:
            raise Invalid("\n".join(errors))


def load_daily(root, session, source, previous=None, *, replay=False):
    root = Path(root)
    snapshot = json.loads(J.snapshot_path(root, session).read_bytes())
    if snapshot["session"] != session:
        raise Invalid("スナップショットの日付が異なる")
    records = research_ledger.read_records(J.research_root(root)) if R.J.required(session) else []
    return Daily(snapshot, source, records, previous, J.boj_state(root, session), replay=replay)

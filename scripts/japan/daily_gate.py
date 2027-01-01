"""일본 일간 발행 게이트. CLI: scripts/check_japan_daily.py (2026-10-27).

전역 숫자 집합만으로는 만기·단위·주체가 바뀐 문장(「JGB 2년 1.5%, 10년 0.75%」, 「1.5엔」)이 통과한다
(codex 설계 검토 #7 재현). 그래서 핵심 값(닛케이·JGB·콜·엔)은 산문에서 `<span data-ref="필드 경로">` 로
스냅샷 필드에 묶고, 값·단위·기준일을 그 필드와 대조한다. 묶지 않은 채 핵심 값을 쓰면 막는다.
나머지 숫자는 스냅샷 집합 검사(주간 게이트와 같은 정규화). 뉴스 절은 뉴스 게이트가 따로 본다.

막는 것: complete 아님·세션/파일명 불일치·코어 값 없음, da 표식 없음, 미완 표식, 절 순서(코드가 정한
`order()`), data-ref 불일치, 기준일이 다른 값의 날짜 누락, 「오늘 콜」·「오늘 JGB」(MOF 폴백일 때), 창작 수치, 예상·컨센서스 비교,
주간 신호 어휘, 「지수 기여」, BOJ 크레디트 누락, 움직인 종목 문단, buy-side.

「증권사 견해·시장 의견」 절(2026-11-15, 텔레그램 한 채널) — 내용은 `common.telegram_gate` (layout 'jp') 가
그 항목의 요약과 대조한다. 여기서는 그 절이 **하나의 유효한 절**일 때에만(`views_node`, 뉴스 절 바로 뒤,
`_SEC` 가 보는 범위와 글자 그대로 같음) 스냅샷 수치 검사·산문 검사에서 그 범위만 뺀다. 쓸 수 있는 파일이
없는데 표식이 있으면 막는다(`tg_news.py strip` 으로 뺀다). 설계: docs/superpowers/specs/2026-11-15-telegram-japan-daily.md
"""
import html as html_mod
import math
import re
import unicodedata

from common import cb_gate as CBG
from common import cb_quote as CBQ
from common import movers as CM
from common import telegram_gate as TG
from common.numbers import strip_comments
from common import research_gate as RG
from japan import daily_b as B
from japan import daily_board as MB
from japan import daily_contrib as CBN
from japan import daily_facts as FX
from japan import daily_index as IX
from japan import daily_movers as DM
from japan import daily_perf as PF
from japan import daily_render as R
from japan.gate import _jo_eok, _text_figures, title_source
from us.news_expand import caption as news_caption
from us.macro_gate import BANNED_LABELS
from us.period_gate import _canon, _numbers, _united_numbers
from us.post_check import body_text, mask_dates

_SEC = re.compile(r'<section\b[^>]*\bdata-section="([a-z]+)"[^>]*>(.*?)</section>', re.S)
_P = re.compile(r'<p\b(?![^>]*class="caption")([^>]*)>(.*?)</p>', re.S)
_TABLE = re.compile(r'<table\b.*?</table>', re.S)
_TAG = re.compile(r'<[^>]+>')
_H2 = re.compile(r'<h2\b[^>]*>(.*?)</h2>', re.S)
_MACRO_VIEW = re.compile(r'<p data-macro-view>(.*?)</p>', re.S)
_REF = re.compile(r'<span\b[^>]*\bdata-ref="([^"]+)"[^>]*>(.*?)</span>', re.S)
_NUM = re.compile(r'-?\d[\d,]*(?:\.\d+)?')
_TIME = re.compile(r'\b\d{1,2}:\d{2}\b|\b(?:[01]?\d|2[0-3]):[0-5]\d(?=[가-힣])')
_UNITS = ('%p', '%', 'bp', '엔', '원', '포인트')
_CONSENSUS = re.compile(r'컨센서스|예상치|시장\s*예상|전망치|예상(?:을|보다|과|에)\s*(?:크게\s*)?(?:상회|하회|웃|밑)')
_SIGNALS = re.compile(r'[AB]\s*경로|신호\s*집계|임계값|인상\s*지속\s*쪽|인상\s*중단\s*쪽')
# 「오늘」 은 **문장 단위**로 본다 — 거리·동사 목록 정규식은 두 차례 검토에서 미탐·오탐을 번갈아 냈다
# (구현 검토 #1·#4, 재검토 #1·#2). 콜은 늘 지난 관측일이라 콜이 든 문장에 「오늘」 금지, JGB·국채가 든 문장은
# 네이버 당일 행(period == session)일 때만 허용 — MOF 폴백 날에는 **문단 단위**(「…2.837%다. 오늘 올랐다.」 처럼
# 주어를 생략한 다음 문장, 재검토 2차 #1). 「JGB와 오늘 증시」 같은 오탐은 감수한다 — 작성자가 문단을 나누면 되지만
# 미탐은 틀린 기준일이 그대로 나간다. 소수점(2.837)은 문장 끝이 아니다. 이 검사는 태그를 공백 없이 지운다
# (`J<span>GB</span>`, 재검토 2차 #2). 남은 한계: 콜은 문장 단위라 주어를 생략한 다음 문장은 못 본다.
# 문장 끝·콜 판정은 origin/main 규칙과 같은 문자로 — 그보다 좁히면(「?」 분리, 「리콜」 제외) 붙여 쓴
# 「무담보콜금리」 처럼 옛 규칙이 막던 입력이 샌다(재검토 5차). 「리콜」 오탐은 옛 규칙과 같다.
_SENT_END = re.compile(r'。|\.(?!\d)')
_CALL = re.compile(r'콜')
_JGB_NAME = re.compile(r'JGB|국채')
# 태그를 공백으로 바꾼 판과 이어 붙인 판을 **둘 다** 검사한다 — 이어 붙이면 `오늘<br>콜금리`·`<wbr>`·`<img>` 가
# 콜 앞 경계를 지우고(재검토 3·4차), 공백으로 바꾸면 `J<span>GB</span>` 가 끊긴다(2차 #2). 태그 목록은 늘 샌다.


def _both_views(inner):
    # 셋째 판 `_plain` 은 origin/main 규칙이 보던 그대로다(엔티티를 풀지 않는다) — 새 검사가 옛 규칙의
    # 상위집합이 되도록: 옛 창 `오늘[^.。]{0,15}이름` 은 마침표가 없으니 한 문장 안에 있다.
    return {html_mod.unescape(re.sub(r'<[^>]+>', sep, inner)) for sep in (' ', '')} | {_plain(inner)}


def _sentences(text):
    return [x for x in _SENT_END.split(text) if x.strip()]
_UNVERIFIED = ('[확인필요]', '확인 필요]', 'TODO', 'TBD', '{{')
_EXTRA_OK = {'225', '17', '1617', '1633', '1306'}   # 지수 이름·업종 ETF 코드 범위(표 캡션)
# 2판 세션: ETF 코드 예외를 끈다(R12) — ETF 를 싣지 않으니 「1306」「1617」 은 창작 수치다
_EXTRA_OK_V2 = {'225', '17'}


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


_TITLE_SPAN = re.compile(r'<tl-s>([^<]*)</tl-s>')


def _plain(fragment):
    # 제목 문장 원소 `<tl-s>`(readability v6)는 글자 사이에 공백을 넣지 않는다 — 「받아…외국인」.
    return re.sub(r'\s+', ' ', _TAG.sub(' ', _TITLE_SPAN.sub(r'\1', fragment))).strip()


def resolve(snap, path):
    cur = snap
    for part in path.split('.'):
        if isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        elif isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _period_of(snap, path):
    head = path.split('.')
    if head[0] == 'jgb' and len(head) > 1:
        return (resolve(snap, f'jgb.{head[1]}') or {}).get('period')
    if head[0] == 'call_rate':
        return (snap.get('call_rate') or {}).get('period')
    if head[0] == 'macro' and len(head) > 1:
        return (resolve(snap, f'macro.{head[1]}') or {}).get('period')
    return snap.get('session')


def _allowed_units(path, snap=None):
    last, head = path.split('.')[-1], path.split('.')[0]
    if last == 'chg_bp':
        return {'bp'}
    if last in ('chg_pct', 'yoy'):
        return {'%'}
    if head in ('jgb', 'call_rate'):
        return {'%'}
    if head == 'fx':
        return {'원'} if 'krw' in path else {'엔'}
    if head == 'desk' and snap is not None:
        fact = resolve(snap, '.'.join(path.split('.')[:-1])) or {}
        return {'%': {'%'}, 'points': {'포인트'}}.get(fact.get('unit'), set())
    if head == 'indices':
        return {'포인트'}
    if head == 'macro' and snap is not None:
        unit = ((resolve(snap, '.'.join(path.split('.')[:2])) or {}).get('unit') or '').lower()
        if '%' in unit:
            return {'%'}
        if 'yen' in unit:
            return {'엔'}
        return set()          # 지수(CY2020=100 등) — 단위를 붙이지 않는다
    return set(_UNITS)


def _date_forms(period):
    out = {period, R.day_ko(period)}
    q = re.fullmatch(r'\d{4}Q([1-4])', period or '')
    if q:                                  # 단칸 같은 분기 — 「4분기」 또는 조사 달 「12월 조사」(2026-12-04)
        out |= {f'{q.group(1)}분기', f'{int(q.group(1)) * 3}월 조사'}
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', period or ''):
        y, m, d = period.split('-')
        out.add(f'{int(m)}/{int(d)}')
    return out


def _num(text):
    m = _NUM.search((text or '').replace('−', '-'))
    return float(m.group(0).replace(',', '')) if m else None


def _matches(shown, value):
    nd = len(shown.split('.')[1]) if '.' in shown else 0
    return round(abs(value), nd) == abs(float(shown.replace(',', '')))


_SIGNED = re.compile(r'([+\-−])?\s*(\d[\d,]*(?:\.\d+)?)')


def _unit_of(text):
    t = text.lstrip()
    return next((u for u in _UNITS if t.startswith(u)), None)


def _check_refs(paras, snap, session, exact=False):
    """`exact` = B 가 있는 날 — 단위가 %·bp 인 경로에 묶은 수는 원값과 반올림 없이 같아야 한다(B 설계 §5 가,
    5회 #6: 닛케이 5일 −1.23% 를 콜금리 1.227 에 묶으면 표시 반올림으로 통과했다)."""
    v = []
    for p in paras:
        for m in _REF.finditer(p):
            path, inner = m.group(1), m.group(2)
            value = resolve(snap, path)
            text = _plain(inner)
            if (path.startswith('macro.') and MB.has_board(snap)
                    and path.split('.')[2:] not in (['value'], ['prev_value'])):
                v.append(f'data-ref="{path}" — 표 판의 매크로는 값과 직전 값(value·prev_value)만 묶는다')
                continue
            if not _finite(value):
                v.append(f'data-ref="{path}" 는 스냅샷에 값이 없다 — 「{text}」')
                continue
            n = _SIGNED.search(text)
            if not n or not _matches(n.group(2), value):
                v.append(f'data-ref="{path}" 값이 다르다 — 본문 「{text}」, 스냅샷 {value}')
            elif exact and _b_path_unit(path, snap) in ('%', 'bp') and _canon_abs(n.group(2)) != _canon(abs(value)):
                v.append(f'data-ref="{path}" 값을 반올림해 썼다 — 본문 「{text}」, 스냅샷 {value}(이 경로는 원값 그대로)')
            elif n.group(1) and value != 0 and (n.group(1) == '+') != (value > 0):
                v.append(f'data-ref="{path}" 부호가 반대다 — 본문 「{text}」, 스냅샷 {value}')
            after = _plain(p[m.end():m.end() + 40])
            unit = next((u for u in _UNITS if u in text), None) or _unit_of(after)
            allowed = _allowed_units(path, snap)
            if unit and unit not in allowed:
                v.append(f'data-ref="{path}" 단위가 틀렸다 — 「{text}」 뒤 「{after[:6]}」'
                         f'(허용 {"·".join(sorted(allowed)) or "단위 없음"})')
            if path.startswith('macro.'):
                item = resolve(snap, '.'.join(path.split('.')[:2])) or {}
                if item.get('status') != 'released':
                    v.append(f'data-ref="{path}" 는 오늘 발표(released) 값이 아니다 — 「{text}」')
            period = _period_of(snap, path)
            if period and period != session and not any(f in _plain(p) for f in _date_forms(period)):
                v.append(f'data-ref="{path}" 는 {R.day_ko(period)} 기준 값이다 — 그 문단에 날짜를 밝힌다')
    return v


def _core_values(snap):
    out = []
    nk = (snap.get('indices') or {}).get('nikkei') or {}
    out.append(('indices.nikkei.value', nk.get('value')))
    for t, r in (snap.get('jgb') or {}).items():
        if isinstance(r, dict):
            out.append((f'jgb.{t}.value', r.get('value')))
    out.append(('call_rate.value', (snap.get('call_rate') or {}).get('value')))
    for k, r in (snap.get('fx') or {}).items():
        out.append((f'fx.{k}.value', (r or {}).get('value')))
    for i, m in enumerate(snap.get('macro') or []):
        if m.get('status') == 'released':
            out.append((f'macro.{i}.value', m.get('value')))
    return [(p, x) for p, x in out if _finite(x)]


def _forms(x):
    """(형태, 단위 문맥이 있어야만 잡는가). 1자리 반올림은 흔한 숫자라 단위가 붙을 때만 본다(codex 구현 #6)."""
    out = {(f'{x:,.2f}', False), (f'{x:.2f}', False), (f'{x:.3f}', False), (f'{x:.1f}', True)}
    if abs(x) >= 1000:
        out |= {(f'{x:,.0f}', False), (f'{x:,.1f}', False)}
    return {(f, u) for f, u in out if f.strip('0.,') != ''}


def _check_unbound(paras, snap):
    v = []
    core = _core_values(snap)
    for p in paras:
        rest = _plain(_REF.sub(' ', p))
        for path, x in core:
            units = _allowed_units(path, snap) or {''}
            for f, need_unit in _forms(x):
                tail = (r'\s*(?:' + '|'.join(re.escape(u) for u in units if u) + r')') if need_unit and units != {''} else ''
                if need_unit and not tail:
                    continue
                if re.search(r'(?<![\d.,])' + re.escape(f) + r'(?![\d])' + tail, rest):
                    v.append(f'핵심 값 {f}({path})을 data-ref 없이 썼다 — <span data-ref="{path}"> 로 묶는다')
                    break
    return v


# 허용 수치 집합에서 뺄 메타데이터 — 해시·시각·사유 문장·시리즈 코드의 숫자를 본문이 「인용」하지 못하게.
_META_KEYS = {'version', 'ran_at', 'scheduled_at', 'published', 'fetched_at', 'bar_start', 'bar_end',
              'why', 'fetch_status', 'source', 'news_file', 'code', 'basis', 'tz', 'cut', 'checked_at',
              'resolved_at', 'time_jst', 'period', 'prev_period', 'date', 'session', 'prev_session',
              'released', 'name', 'reasons', 'universe', 'jgb_recollect', 'board_id'}


def _data_only(obj):
    if isinstance(obj, dict):
        return {k: _data_only(v) for k, v in obj.items() if k not in _META_KEYS}
    if isinstance(obj, list):
        return [_data_only(v) for v in obj]
    return obj


def _figures_of(fragment):
    t = _TIME.sub(' ', _plain(_jo_eok(fragment)))
    return _text_figures(t)


def _views(html, tg, news, session, pairs, skip=()):
    """-> (위반, 검사에서 뺄 절의 원문 | None). `skip` = 바이트 대조를 통과한 생성 요소·코드 표(2판)."""
    doc = strip_comments(html)
    if tg is None:
        # 단어 규칙은 파일이 없는 날에도 돈다 — 발행본에 「텔레그램」·채널 이름이 없다는 약속은 파일과
        # 무관하고, US·KR 게이트도 파일 없이 같은 검사를 한다(구현 검토 1회 #6)
        v = TG.word_violations(doc, jp=True)
        node, got = TG.views_node(doc)
        if node or got or TG.elements(doc) or re.search(r'\bdata-tg(?:-section)?\b', doc, re.I):
            v.append(f'「{TG.NEWS_TITLE}」 절이나 data-tg 표식이 있는데 쓸 수 있는 텔레그램 파일이 없다 — '
                     f'`python3 scripts/tg_news.py strip --html <파일>` 로 절을 뺀다')
        return v, None
    got = []
    v = TG.check(html, tg, layout='jp', news=news, session=session, pairs=pairs, views=got, skip=skip)
    if not got:
        return v, None
    src = got[0]['source']
    secs = list(_SEC.finditer(html))
    i = next((k for k, m in enumerate(secs) if m.group(1) == TG.VIEWS), None)
    if (html.count(src) != 1 or i is None or i == 0 or secs[i].group(0) != src or secs[i - 1].group(1) != 'news'
            or html[secs[i - 1].end():secs[i].start()].strip()):
        return v + [f'「{TG.NEWS_TITLE}」 절이 제자리에 없다 — 일본 경제 뉴스 절 바로 뒤에, 주석 없이 한 번만 둔다'], None
    return v, src


# ── 2판(`schema: 2`) — 생성 요소 대조와 작성자가 쓸 수 없는 것 (2026-11-19) ─────────────────────
# 코드가 쓴 문장·표는 `render(facts)` 출력과 **바이트로** 같아야 하고, 그 요소만 작성자 산문 검사에서 빠진다.
# 작성자 산문에서는 TOPIX·업종지수·커브·업종 개수·일정 부재를 말하는 글자를 막는다 — 그 사실은 바로 옆
# 생성 문장이 말한다. 글자 목록이라 동의어로 샐 수 있지만 새는 것은 숫자 없는 정성 서술뿐이다(§5 끝).
_GEN_OPEN = re.compile(r'<([a-zA-Z][\w-]*)\b[^>]*\bdata-gen\b[^>]*>', re.I)
_IDX_WORDS = re.compile(r'TOPIX|토픽스|업종지수', re.I)
_IDX_SOURCE = re.compile(r'TOPIX|トピックス|東証株価指数|업종지수|業種別', re.I)
_CURVE_ANY = re.compile(r'곡선|커브|기울기|장단기|스티프|플래트|steepen|flatten', re.I)
# ⓑ 의 주어 글자에 채권 만기 꼴 「N년」 을 더했다 — 설계 §11-6 의 「10-30년 구간은 가팔라졌다」 는 §5-2 ⓑ 의
# 글자(금리·국채·JGB·수익률·년물)가 없어 그대로는 지나간다. 만기는 한두 자리 숫자다 — 네 자리 달력 연도(「2026년」)와
# 기간 말(「3년 만에」「5년 전」)은 만기가 아니다(codex 구현 1회 #9). 「플랫폼」 은 「플랫」 으로 치지 않는다.
_MATURITY = r'(?<![\d,.])\d{1,2}\s*년(?!\s*(?:만|전|째|간|동안|대|도|치|이상|이내|후|뒤|새|래|연속))'
_CURVE_SUBJ = re.compile(r'금리|국채|JGB|수익률|년물|' + _MATURITY)
_CURVE_WORD = re.compile(r'가팔라|가파르|가파른|평탄|플랫(?!폼)|스프레드')
_PRICE_STEEP = re.compile(r'(?P<subject>(?:물가|서비스\s+가격)\s*(?:상승세|오름세)가\s*(?:(?:예상보다\s*오래|(?:1[0-2]|[1-9])월까지만)\s*)?)가팔라')
_GAP = re.compile(r'금리차|격차')
_GAP_SPAN = re.compile(_MATURITY + r'|\d+s\d+s')
_SECTOR_COUNT = re.compile(r'\d+\s*개')
_ABSENT = re.compile(r'없다|없었|없는|없어|없고|없으|부재')
_SCHEDULE = re.compile(r'지표|발표|일정|통계')
_BLOCK_TAG = re.compile(r'</?(?:p|h[1-6]|li|ul|ol|div|section|article|header|footer|nav|table|tr|td|th|thead|tbody|'
                        r'caption|figcaption|details|summary|blockquote|dl|dt|dd|br)\b[^>]*>', re.I)
# 제목의 날짜 표기(`title_source` 가 가린다)와 글의 달·날 표기 — 「날짜」 와 「기간」 을 따로 본다(codex 구현 3회):
# 발표일 「3日」 이 「3일 연속」 을 허락하지 않는다. (수, 단위, 기간인가) 가 같을 때만 같은 표기다.
_JA_MD = re.compile(r'(?<![\d.,])0?(\d{1,2})\s*([月日])(連続|続伸|続落|続騰|連騰|連敗|連勝|ぶり|振り|間|目|連)?')
_KO_MD = re.compile(r'(?<![\d.,])0?(\d{1,2})(월|거래일|영업일|일(?!본))'
                    r'(\s*(?:연속|째|간|만에|만의|동안|새|차|치|내내|내리|잇달아|잇따라|연달아|계속|줄곧|거푸|연거푸))?')


def _ko_md(m):
    unit = m.group(2)
    return m.group(1), ('월' if unit == '월' else '일'), bool(m.group(3)) or unit in ('거래일', '영업일')


_BAD_REF = re.compile(r'data-ref\s*=\s*["\']([^"\']*)["\']', re.I)


def _without_v2(snap):
    """허용 수치 집합용 — `facts` 를 통째로 빼고, 어디에 있든 `denom` 을 뺀다. 맨 위 `contrib`(225 종목 전부)도 뺀다 —
    기여도 숫자는 표·생성 문장이 말하고, 작성자는 `movers` 묶음 멤버의 값만 쓴다(멤버의 `contrib` 은 남는다 — 다른
    절에서 `data-ref="movers.groups.N.members.M.contrib"` 로 묶어 쓸 수 있다, codex 구현 1회차 #7)."""
    def strip(o):
        if isinstance(o, dict):
            return {k: strip(v) for k, v in o.items() if k not in ('facts', 'denom')}
        if isinstance(o, list):
            return [strip(v) for v in o]
        return o
    out = strip({k: v for k, v in snap.items() if k not in ('contrib', 'macro_board', 'desk')})
    if MB.has_board(snap):
        # 표 판(2026-12-04): 표 값은 허용 숫자가 아니다 — 오늘 발표(released) 항목의 값·직전 값만 남는다
        out['macro'] = [m for m in out.get('macro') or [] if m.get('status') == 'released']
    return out


def verify_generated(html, snap):
    """-> (위반, 대조를 통과한 조각들). 생성 문장은 종류마다 정확히 하나·정해진 절의 바로 아래·바이트 동일,
    코드 표(`render_tables`)는 비지 않은 조각마다 정확히 한 번·그 절의 바로 아래·바이트 동일."""
    v, ok = [], []
    want = FX.generated(snap)
    real = R.open_tokens(html)          # 주석·script 안에 든 「요소」는 독자에게 안 보인다 — 실제 여는 태그여야 한다
    seen = {}
    for m in _GEN_OPEN.finditer(html):
        tag = m.group(0)
        kind = re.search(r'data-gen\s*=\s*"([^"]*)"', tag)
        kind = kind.group(1) if kind else None
        if tag != f'<p data-gen="{kind}">' or kind not in want:
            v.append(f'data-gen 요소의 꼴이 다르다 — 「{tag[:60]}」(조립이 넣은 <p data-gen="종류"> 만 허용)')
            continue
        seen.setdefault(kind, []).append(m.start())
    for kind, frag in want.items():
        at = seen.get(kind, [])
        if not frag:
            if at:
                v.append(f'생성 문장 data-gen="{kind}" 은 오늘 싣지 않는다(계산하지 못했다) — {len(at)}번 있다')
            continue
        if len(at) != 1:
            v.append(f'생성 문장 data-gen="{kind}" 가 {len(at)}번 있다 — 정확히 한 번(조립이 넣는다)')
            continue
        if not html.startswith(frag, at[0]):
            v.append(f'생성 문장 data-gen="{kind}" 이 코드 출력과 다르다 — 고치지 않는다(본문에는 <!--G:{kind}--> 자리만)')
            continue
        sec = FX.GEN_SECTION[kind]
        if at[0] not in real:
            v.append(f'생성 문장 data-gen="{kind}" 이 주석 안에 있다 — 독자에게 보이지 않는다')
            continue
        parent = real[at[0]]
        if not parent or not R.section_tag_re(sec).fullmatch(parent):
            v.append(f'생성 문장 data-gen="{kind}" 이 {sec} 절의 바로 아래에 있지 않다(부모 {parent or "없음"})')
            continue
        ok.append(frag)
    where = {t: sec for sec, names in R.table_placeholders(True, True, True).items() for t in names}
    for name, frag in R.render_tables(snap).items():
        if not frag:
            continue
        n = html.count(frag)
        if n != 1:
            v.append(f'코드 표 {name} 가 코드 출력과 같은 꼴로 {n}번 있다 — 정확히 한 번(표를 고치지 않는다)')
            continue
        at = html.index(frag)
        if at not in real:
            v.append(f'코드 표 {name} 가 주석 안에 있다 — 독자에게 보이지 않는다')
            continue
        parent = real[at]
        if not parent or not R.section_tag_re(where[name]).fullmatch(parent):
            v.append(f'코드 표 {name} 가 {where[name]} 절의 바로 아래에 있지 않다(부모 {parent or "없음"})')
            continue
        ok.append(frag)
    return v, ok


def _head_texts(html):
    out = [html_mod.unescape(t) for t in re.findall(r'<title>(.*?)</title>', html, re.S)]
    out += [html_mod.unescape(t) for t in re.findall(r'<meta name="description" content="([^"]*)"', html)]
    return out


def _units(fragment):
    """마크업 조각 → 블록 경계·문장 끝에서 자른 보이는 글 조각."""
    t = re.sub(r'<!--.*?-->', ' ', fragment, flags=re.S)
    t = _BLOCK_TAG.sub('\n', _TITLE_SPAN.sub(r'\1', t))
    t = html_mod.unescape(_TAG.sub('', t))
    out = []
    for line in t.split('\n'):
        for sent in _SENT_END.split(line):
            sent = re.sub(r'\s+', ' ', sent).strip()
            if sent:
                out.append(sent)
    return out


def _banned(sent, index_ok=False):
    """한 문장 → 위반 사유 또는 None."""
    if not index_ok and _IDX_WORDS.search(sent):
        return 'TOPIX·업종지수는 생성 문장이 말한다 — 작성자는 이름 없이 해석한다'
    def price_steep(match):
        before = sent[:match.start()]
        if (_CURVE_SUBJ.search(before) or _CURVE_ANY.search(before) or _CURVE_WORD.search(before)
                or _GAP.search(before) or '채권' in before):
            return match.group()
        return match['subject'] + '\u2060'
    filtered = _PRICE_STEEP.sub(price_steep, sent)
    if _CURVE_ANY.search(sent) or (_CURVE_SUBJ.search(sent) and _CURVE_WORD.search(filtered)) \
            or (_GAP.search(sent) and _GAP_SPAN.search(sent)):
        return '금리 곡선·스프레드는 생성 문장이 말한다 — 작성자가 쓰지 않는다'
    if '업종' in sent and _SECTOR_COUNT.search(sent):
        return '업종 개수는 생성 문장이 센다 — 작성자가 세지 않는다'
    if _ABSENT.search(sent) and _SCHEDULE.search(sent):
        return '일정 부재는 코드 캡션만 말한다 — 「발표가 없다」를 쓰지 않는다'
    return None


def _news_writer_pieces(sec_html, news):
    """뉴스 절 → ([(글, 그 기사 | None)], 기사 블록 밖 작성자 글). 코드가 찍은 수집 요약과 출처 줄만 뺀다(15회차)."""
    by = {str(it.get('guid')): it for it in (news or {}).get('items') or []}
    pieces = []
    block = re.compile(r'<div class="news-item" data-news="([^"]*)">(.*?)</div>', re.S)
    std = re.compile(r'<p class="news-head">(.*?)<span class="sub">(.*?)</span></p><p data-summary="([^"]*)">(.*?)</p>',
                     re.S)

    def one(m):
        guid, inner = html_mod.unescape(m.group(1)), m.group(2)
        it = by.get(guid)
        s = std.fullmatch(inner)
        summ = html_mod.escape((it or {}).get('summary_ko') or '', quote=False).strip()
        if (it is not None and s and html_mod.unescape(s.group(3)) == guid and summ
                and s.group(2) == html_mod.escape(news_caption(it), quote=False) and s.group(4).startswith(summ)):
            pieces.append((s.group(1), it))                         # 한국어 제목 — 작성자 글
            link = s.group(4)[len(summ):]
            if link.strip():
                pieces.append((link, it))                           # 연결 문장 — 작성자 글
        else:
            pieces.append((inner, it))                              # 손으로 쓴 블록 — 통째로 작성자 글
        return ' '
    outside = block.sub(one, sec_html)
    return pieces, outside


def _writer_texts(html, news, exempt, verified):
    """작성자 글 → (문장 목록, 뉴스 기사 블록 조각, 뉴스 절의 블록 밖 글). 범위: 본문(견해 절·코드 출력·읽기 지도·
    뉴스 절 제외) + 뉴스 절의 블록 밖 글 + `<title>`·meta description. `_check_v2_prose` 와 만기 순서 검사가 같이 쓴다."""
    start = html.find('<div class="container">')
    end = html.find('<footer class="disclaimer">')
    region = html[start:end] if start != -1 and end > start else html
    if exempt:
        region = region.replace(exempt, ' ', 1)
    for frag in verified:
        region = region.replace(frag, ' ', 1)
    region = re.sub(r'<nav class="reading-map".*?</nav>', ' ', region, flags=re.S)
    news_sec = re.search(r'<section\b[^>]*\bdata-section="news"[^>]*>.*?</section>', region, re.S)
    pieces, outside_news = [], ''
    if news_sec:
        pieces, outside_news = _news_writer_pieces(news_sec.group(0), news)
        region = region.replace(news_sec.group(0), ' ', 1)
    texts = _units(region) + _units(outside_news) + [u for t in _head_texts(html) for u in _units(t)]
    return texts, pieces, outside_news


def _check_v2_prose(html, snap, news, exempt, verified, invented):
    v = []
    for m in _BAD_REF.finditer(html):
        parts = m.group(1).split('.')
        if parts[0] in ('facts', 'curve') or 'denom' in parts:
            v.append(f'data-ref="{m.group(1)}" — TOPIX·업종·스프레드·분모 숫자는 작성자가 인용하지 않는다(생성 문장이 말한다)')
        elif parts[0] == 'macro_board':
            v.append(f'data-ref="{m.group(1)}" — 매크로 지표 표 전용 값이다(오늘 발표 값은 macro.<i> 로 묶는다)')
    texts, pieces, outside_news = _writer_texts(html, news, exempt, verified)
    for sent in texts:
        why = _banned(sent)
        if why:
            v.append(f'{why}: 「{sent[:50]}」')
    v += invented(outside_news)
    for frag, it in pieces:
        fields = ' '.join(str((it or {}).get(k) or '') for k in ('title', 'summary_ko'))
        index_ok = bool(it) and bool(_IDX_SOURCE.search(fields))
        for sent in _units(frag):
            why = _banned(sent, index_ok=index_ok)
            if why:
                v.append(f'뉴스 블록의 작성자 글 — {why}: 「{sent[:50]}」')
        # 그 기사(제목·요약)에 있는 수치만 — 크기·단위와 무관하다. 「12 이하 정수」 면제를 두면 「TOPIX 7 상승」 이
        # 지나간다(codex 구현 1회 #7 → 2회). 다른 기사에 있는 수도 안 된다(이 블록의 출처 줄은 한 기사다).
        # 제목의 「9月」「3日」 은 날짜로 가려져 원천 수치가 아니다 — 글의 「9월」「3일」 만 같은 달·날 표기로 보고
        # 뺀다(「9%」「TOPIX 3 상승」 은 아니다).
        own = _text_figures(((it or {}).get('summary_ko') or '') + ' ' + title_source((it or {}).get('title')))
        md = {(n, {'月': '월', '日': '일'}[u], bool(dur))
              for n, u, dur in _JA_MD.findall(unicodedata.normalize('NFKC', str((it or {}).get('title') or '')))}
        text = _KO_MD.sub(lambda m: ' ' if _ko_md(m) in md else m.group(0),
                          unicodedata.normalize('NFKC', frag))
        for n in sorted(_figures_of(text) - own):
            v.append(f'뉴스 블록의 제목·연결 문장에 그 기사 수집 필드에 없는 수치 {n} 이 있다')
    return v


# 만기 순서 문장(2026-12-04, number-sources spec §22) — 11/05 「만기가 길수록 더 내렸다」 는 5년 −5.7 이 10년 −5.0 보다
# 더 내린 날이었다. 키워드 뒤 **첫** 방향 말이 주장이다(「올랐고 길수록 더 올랐다」). 「덜·적게」 가 끼면 판정하지 않는다.
_ORDER_KEY = re.compile(r'(?:만기가\s*)?(길수록|짧을수록|장기물일수록|단기물일수록)')
_ORDER_UP = re.compile(r'올랐|올라|오른|오르|상승')
_ORDER_DN = re.compile(r'내렸|내려|내린|내리|하락|떨어')
_ORDER_LESS = re.compile(r'덜|적게')
_ORDER_SUBJ = re.compile(r'만기|금리|JGB|국채|수익률|년물')     # 「길수록·짧을수록」 은 금리 문장일 때만
_TENOR_KEY = re.compile(r'(\d+)Y')


def _jgb_changes(snap):
    """[(년, chg_bp)] — 있는 만기만, 숫자 순서. 여섯 만기 경로에서 20·40년이 빠진 날은 빠진 채로."""
    out = []
    for k, row in ((snap or {}).get('jgb') or {}).items():
        m = _TENOR_KEY.fullmatch(str(k))
        if m and isinstance(row, dict) and _finite(row.get('chg_bp')):
            out.append((int(m.group(1)), row['chg_bp']))
    return sorted(out)


def _order_claim(sent):
    """문장 → (긴 쪽인가, +1 오름 / −1 내림) 또는 None(순서 주장이 아니거나 판정하지 않는 꼴)."""
    k = _ORDER_KEY.search(sent)
    if not k or (k.group(1) in ('길수록', '짧을수록') and not _ORDER_SUBJ.search(sent)):
        return None
    rest = sent[k.end():]
    up, dn = _ORDER_UP.search(rest), _ORDER_DN.search(rest)
    if not up and not dn:
        return None
    verb = up if (up and (not dn or up.start() < dn.start())) else dn
    if _ORDER_LESS.search(rest[:verb.start()]):
        return None
    return k.group(1) in ('길수록', '장기물일수록'), (1 if verb is up else -1)


def _check_jgb_order(html, snap, news, exempt, verified):
    """「(만기가) 길수록/짧을수록/장기물일수록/단기물일수록 + 올랐·내렸」 — 그날 만기 chg_bp 가 그 방향으로 단조
    (소수 첫째 자리 동률 허용)이고 주장이 가리키는 끝 만기의 부호가 동사와 같을 때만 통과. 모든 스냅샷 판에 적용."""
    v = []
    texts = _writer_texts(html, news, exempt, verified)[0]
    rows = _jgb_changes(snap)
    shown = '·'.join(f'{y}년 {c:+.1f}' for y, c in rows) + 'bp'
    for sent in texts:
        claim = _order_claim(sent)
        if claim is None:
            continue
        longer, d = claim
        if len(rows) < 2:
            v.append(f'만기 순서 문장을 확인할 만기 값이 둘 미만이다(스냅샷 jgb): 「{sent[:50]}」')
            continue
        seq = [round(d * c, 1) for _, c in rows]          # 주장 방향으로 클수록 「더」
        if not longer:
            seq = seq[::-1]                               # 짧은 쪽이 「더」 — 긴 만기에서 짧은 만기로
        end = seq[-1]
        if any(b < a for a, b in zip(seq, seq[1:])) or not end > 0:
            v.append(f'만기 순서 문장이 그날 JGB 변화와 맞지 않는다({shown}): 「{sent[:50]}」')
    return v


# 「표본…가장」 + 종목(알림만, 2026-12-04) — 10/30 「도쿄전력이 6.97% 내려 표본에서 낙폭이 가장 컸다」(무라타제작소 −7.72%).
_RANK_MIN = re.compile(r'(?:낙폭|하락률|하락 폭|하락폭)이?\s*가장\s*(?:컸|큰|크)|가장\s*(?:크게|많이)\s*(?:내렸|내린|하락|떨어)')
_RANK_MAX = re.compile(r'(?:상승률|상승 폭|상승폭|오름폭)이?\s*가장\s*(?:컸|큰|크|높)|가장\s*(?:크게|많이)\s*(?:올랐|오른|상승|뛰)')
_RANK_ABS = re.compile(r'가장\s*(?:크게|많이)\s*움직')


def _pct(x):
    return f'{x:+.2f}'.rstrip('0').rstrip('.') + '%'


def _sample_rank_warnings(html, snap, news, exempt, verified):
    """「표본」 과 「가장」 이 든 문장의 종목(「표본」 앞 마지막 표본 종목 이름, 긴 이름 먼저)이 그날 표본(`stocks`)의
    최대(올랐)·최소(낙폭·내렸)·절댓값 최대(움직였다)가 아니면 경고 문구. 막지 않는다."""
    st = [(x['name'], x['chg_pct']) for x in (snap or {}).get('stocks') or []
          if isinstance(x, dict) and x.get('name') and _finite(x.get('chg_pct'))]
    if not st:
        return []
    by = dict(st)
    names = sorted(by, key=len, reverse=True)
    name_re = re.compile('|'.join(re.escape(n) for n in names))
    out = []
    for sent in _writer_texts(html, news, exempt, verified)[0]:
        at = sent.find('표본')
        if at == -1 or '가장' not in sent[at:]:
            continue
        tail = sent[at:]
        kind = ('abs' if _RANK_ABS.search(tail) else 'min' if _RANK_MIN.search(tail)
                else 'max' if _RANK_MAX.search(tail) else None)
        hits = [m.group(0) for m in name_re.finditer(sent[:at])]
        if kind is None or not hits:
            continue
        name = hits[-1]
        key = {'max': lambda x: x[1], 'min': lambda x: -x[1], 'abs': lambda x: abs(x[1])}[kind]
        top = max(st, key=key)
        if round(key((name, by[name])), 2) >= round(key(top), 2):
            continue
        word = {'max': '크게 오른', 'min': '크게 내린', 'abs': '크게 움직인'}[kind]
        out.append(f'{name}({_pct(by[name])})은 그날 표본에서 가장 {word} 종목이 아니다 — 가장 {word} 종목은 '
                   f'{top[0]}({_pct(top[1])}): 「{sent[:60]}」')
    return list(dict.fromkeys(out))


def _check_boj(html, boj, session, invented, *, japanese_original=False):
    """일본은행 절 — 공용 칸 검사 + 수치(무효화 블록 밖): 스냅샷 ∪ 그날 원문의 숫자 토큰. 원문이 없는 날은 숫자 금지."""
    due = boj['due']
    extra = _boj_figures(due)

    def numbers(scope, _due):
        if japanese_original:
            scope = CBQ.ja_source_text(scope)
        if not extra:
            out = []
            for n in sorted(_figures_of(scope)):
                try:
                    x = abs(float(n))
                except ValueError:
                    continue
                if (x <= 12 and x == int(x)) or (2020 <= x <= 2035 and x == int(x)):
                    continue
                out.append(f'일본은행: 원문을 받지 못한 날의 절에 수치 {n} 을 썼다 — 결정 사실만 기사 귀속으로 쓴다')
            return out
        return [x.replace('어느 원본에도 없는 수치가 본문에 있다', '일본은행 절: 스냅샷에도 원문에도 없는 수치가 있다')
                for x in invented(scope, extra)]
    return CBG.check(html, 'boj', due, session, diffs=(boj.get('diff'), boj.get('outlook_diff')), numbers=numbers,
                     japanese_original=japanese_original)


def _boj_figures(due):
    """그날 실을 일본은행 이벤트 원문의 숫자 토큰 전부 — 이 게이트와 같은 정규화(`_text_figures`)로. PDF 는 글자
    사이에 공백이 들어가(「１． ５％」) 공백을 둔 판과 지운 판을 둘 다 넣는다. 兆·億 은 조·억으로 바꿔 번역문
    (「8,600억 엔」·「2조 4,600억 엔」)과 같은 꼴이 되게 한다(설계 2절 v4 — 10/30 공표문의 1.25%·約8,600億円)."""
    out = set()
    for e in due:
        text = CBG.corpus(e)
        if not text:
            continue
        body = '\n'.join(line for line in text.split('\n') if not line.startswith('# '))   # 수집기 머리줄(주소) 제외
        ja = CBQ.ja_source_text(body)
        out |= _text_figures(ja) | _text_figures(re.sub(r'\s+', '', ja))
    return out


# ── B(평소와의 차이)가 있는 날의 작성자 수치 — 「집합에 있는 수인가」 가 아니라 「어느 값인가」 (2026-11-28) ──────
# 전역 허용 집합(스냅샷의 모든 수 + 반올림)은 작은 B 값을 못 막는다 — 11/27 일정 이름 「GDP 2차 속보(7-9월기)」 의
# 9 가 「5거래일 동안 9.0bp」 를 통과시켰다(codex B 설계 2회 재현). 단위(%·%p·bp·배)가 붙었거나 소수점이 있는 수는
# (가) data-ref 로 같은 단위 경로에 묶었거나 (나) 그날 하루 등락률 원값(%) 이거나 (다) 인용한 기사의 같은 단위 수일
# 때만 통과한다. 단위 없는 정수는 기존 대조 그대로다. 설계: design-drafts/jp-daily-v2/B_design_v6.md §5.
_B_UNIT = r'%p|%|bp|배'
_B_NUM = re.compile(r'(?<![\d.,])([+\-−]?\d[\d,]*(?:\.\d+)?)(\s*(?:' + _B_UNIT + r'))?')
_B_MARK = re.compile(r'⟦REF:([^⟧]+)⟧\s*(' + _B_UNIT + r')?')
_B_MOVER = re.compile(r'<p\b([^>]*\bdata-mover\b[^>]*)>(.*?)</p>', re.S)


def _b_norm(t):
    """단위 표기를 가장 긴 꼴부터 넷(%p·bp·%·배)으로 — 「%포인트」 를 「%」 까지만 읽으면 다른 단위다(4회 #6)."""
    t = unicodedata.normalize('NFKC', t or '').replace('倍', '배')
    t = re.sub(r'%\s*포인트|퍼센트\s*포인트|%\s*[pP](?![A-Za-z])', '%p', t)
    t = re.sub(r'베이시스\s*포인트|[bB][pP][sS]?(?![A-Za-z])', 'bp', t)
    t = t.replace('퍼센트', '%')
    return _TIME.sub(' ', mask_dates(_jo_eok(t)))


def _canon_abs(text):
    return _canon(abs(float(text.replace(',', '').replace('−', '-'))))


def _b_pairs(text):
    out = []
    for num, unit in _B_NUM.findall(_b_norm(text)):
        unit = unit.strip()
        if unit or '.' in num:
            out.append((_canon_abs(num), unit))
    return out


def _b_path_unit(path, snap):
    """경로마다 붙일 수 있는 단위 하나(%·bp) 또는 '' — 지수·환율·주가 수준에는 %·%p·bp·배 를 붙이지 않는다."""
    last, head = path.split('.')[-1], path.split('.')[0]
    if head == 'desk':
        return '%' if '%' in _allowed_units(path, snap) else ''
    if last == 'chg_bp':
        return 'bp'
    if last in ('chg_pct', 'change_pct', 'yoy'):
        return '%'
    if head in ('jgb', 'call_rate') and last == 'value':
        return '%'
    if head == 'macro' and (last == 'value' or (last == 'prev_value' and MB.has_board(snap))):
        unit = ((resolve(snap, '.'.join(path.split('.')[:2])) or {}).get('unit') or '')
        return '%' if '%' in unit else ''
    return ''


def _day_changes(snap):
    out = set()
    for x in ([((snap.get('indices') or {}).get('nikkei') or {}).get('chg_pct')]
              + [r.get('chg_pct') for r in snap.get('stocks') or []]
              + [m.get('change_pct') for g in (snap.get('movers') or {}).get('groups') or []
                 for m in g.get('members') or []]):
        if _finite(x):
            out.add(_canon(abs(x)))
    return out


def _check_b_numbers(html, snap, news, exempt, skip, contrib_day=False):
    v = []
    day = _day_changes(snap)
    by = {str(it.get('guid')): it for it in (news or {}).get('items') or []}

    def unbind(fragment):
        def one(m):
            path, inner = m.group(1), m.group(2)
            t = _b_norm(_plain(inner))
            f = _B_NUM.search(t)
            if not f:
                return ' ' + inner + ' '
            return ' ' + t[:f.start()] + ' ⟦REF:' + path.replace('.', '/') + '⟧' + (f.group(2) or '') + t[f.end():] + ' '
        return _REF.sub(one, fragment)

    def scan(fragment, own=None, where=''):
        for sent in _units(unbind(fragment)):
            s2 = _b_norm(sent)
            for m in _B_MARK.finditer(s2):
                unit = m.group(2) or ''
                path = m.group(1).replace('/', '.')
                if unit and unit != _b_path_unit(path, snap):
                    v.append(f'{where}data-ref="{path}" 에 단위 {unit} 를 붙였다 — 그 경로의 단위가 아니다: 「{sent[:60]}」')
            for c, unit in _b_pairs(_B_MARK.sub(' ', s2)):
                if own is not None and (c, unit) in own:
                    continue
                if unit == '%' and c in day:
                    continue
                v.append(f'{where}「{c}{unit or ""}」 는 어느 값인지 묶이지 않았다 — %·bp 수는 data-ref 로 묶거나 그날 '
                         f'등락률 그대로만, 기간 변화·배수·어림수는 표와 생성 문장이 말한다: 「{sent[:60]}」')

    rest = html.replace(exempt, ' ', 1) if exempt else html
    for frag in skip:
        rest = rest.replace(frag, ' ', 1)
    sec = re.search(r'<section\b[^>]*\bdata-section="news"[^>]*>.*?</section>', rest, re.S)
    if sec:
        pieces, outside = _news_writer_pieces(sec.group(0), news)
        for frag, it in pieces:
            own = set(_b_pairs(((it or {}).get('summary_ko') or '') + ' ' + title_source((it or {}).get('title'))))
            scan(frag, own, '뉴스 블록 — ')
        scan(outside, None, '뉴스 절 — ')
        rest = rest.replace(sec.group(0), ' ', 1)
    rest = re.sub(r'<(script|style|head)\b.*?</\1>', ' ', rest, flags=re.S)
    for m in _B_MOVER.finditer(rest):
        if contrib_day:                    # 기여도 날 — 기사 숫자 없이 그 묶음 종목 값만
            scan(m.group(2), _member_pairs(_group_of(snap, m.group(1))), '움직인 종목 — ')
            continue
        cite = re.search(r'data-cite="([^"]+)"', m.group(1))
        it = by.get(cite.group(1)) if cite else None
        scan(m.group(2), set(_b_pairs((it or {}).get('summary_ko') or '')) if it else None, '움직인 종목 — ')
    scan(_B_MOVER.sub(' ', rest))
    for t in _head_texts(html):
        scan(html_mod.escape(t), where='제목·요약 — ')
    return v


# 업종 기간 막대 날(`daily_perf.has_perf`) — 업종 이름과 **그 업종 자신의** 막대 값·그날 등락률이 한 문장에 함께 있으면 막는다
# (설계 ② v2 #4: 12/1 식품 0.82% 가 종목 등락률 0.82 와 우연히 같아 기존 허용 숫자로 통과했다). 문장을 나눠 옮기는 경우는
# 사용자가 받은 알던 한계다.
def _sector_aliases():
    out = {}
    for key, name in IX.SECTORS:
        names = {name, re.split(r'[·(]', name)[0]}
        out[key] = sorted(n for n in names if len(n) >= 2)
    return out


_SECTOR_ALIASES = _sector_aliases()


def _perf_own(snap):
    """{업종 키: {(정규화 절댓값, '%')}} — 그 업종의 막대 값 전부와 그날 등락률, 2자리·1자리 반올림."""
    own = {}
    vals = PF.values(snap)
    items = FX.items(snap)
    for key in IX.SECTOR_KEYS:
        xs = set(vals.get(key) or ())
        chg = (items.get(f'sector.{key}.chg_pct') or {}).get('value')
        if _finite(chg):
            xs.add(abs(chg))
        own[key] = {(_canon(round(x, nd)), '%') for x in xs for nd in (1, 2)}
    return own


def _check_perf_copy(html, snap, exempt, skip):
    v = []
    own = _perf_own(snap)
    rest = html.replace(exempt, ' ', 1) if exempt else html
    for frag in skip:
        rest = rest.replace(frag, ' ', 1)
    rest = re.sub(r'<section\b[^>]*\bdata-section="news"[^>]*>.*?</section>', ' ', rest, flags=re.S)
    rest = re.sub(r'<(script|style|head)\b.*?</\1>', ' ', rest, flags=re.S)
    sents = _units(rest) + [x for t in _head_texts(html) for x in _units(html_mod.escape(t))]
    for sent in sents:
        pairs = set(_b_pairs(sent))
        if not pairs:
            continue
        for key, aliases in _SECTOR_ALIASES.items():
            if any(a in sent for a in aliases) and pairs & own[key]:
                v.append(f'업종 기간 수익률·업종 등락률은 표와 막대가 말한다 — 본문에 옮기지 않는다'
                         f'({IX.SECTOR_NAMES[key]}): 「{sent[:60]}」')
                break
    return v


def _group_of(snap, attrs):
    gid = re.search(r'data-mover\s*=\s*["\'](g\d+)["\']', attrs)
    return next((g for g in (snap.get('movers') or {}).get('groups') or [] if gid and g['id'] == gid.group(1)), None)


def _member_figures(group):
    return _numbers([[m.get(k) for k in ('change_pct', 'contrib', 'close')] for m in (group or {}).get('members') or []])


def _member_pairs(group):
    out = set()
    for m in (group or {}).get('members') or []:
        for k, unit in (('change_pct', '%'), ('contrib', ''), ('close', '')):
            x = m.get(k)
            if _finite(x):
                for nd in (0, 1, 2):
                    out.add((_canon(abs(round(x, nd))), unit))
    return out


_HYP = re.compile(r'\bdata-hypothesis\b')
_CYCLE_ATTR = re.compile(r'\bdata-research-cycle="([^"]*)"')


def _check_judgment(html, session, research):
    """「시장 판단 및 전략」(2026-12-04) — `comment` 절의 제목, 원장 cycle 대조(`research_gate.check_daily`, 시장 jp),
    comment 절 밖의 `data-hypothesis`. 가설 문단의 숫자·문체는 다른 문단과 같은 검사를 받는다(예외 없음).
    `research` = {'records': [...]} 또는 {'error': 이유} 또는 None(읽지 않았다)."""
    layout = R.judgment_layout(html, session)
    if layout == 'old':
        return []
    if layout == 'missing':
        return [R.J.missing_message('comment 절: ')]
    v = []
    doc = strip_comments(html)
    secs = [m for m in _SEC.finditer(doc) if m.group(1) == 'comment']
    if len(secs) != 1:
        return ['comment 절이 하나가 아니다 — 「시장 판단 및 전략」 절을 찾을 수 없다']
    sec = secs[0]
    h2 = _H2.search(sec.group(2))
    if not h2 or _plain(h2.group(1)) != R.J.TITLE:
        v.append(f'comment 절의 제목(<h2>)이 「{R.J.TITLE}」 가 아니다: 「{_plain(h2.group(1)) if h2 else "없음"}」')
    outside = len(_HYP.findall(doc[:sec.start()])) + len(_HYP.findall(doc[sec.end():]))
    if outside:
        v.append(f'data-hypothesis 가 comment 절 밖에 {outside}번 있다 — 판단 문단은 「{R.J.TITLE}」 절 안에만 쓴다')
    cyc = _CYCLE_ATTR.search(doc[sec.start():sec.start() + sec.group(0).index('>') + 1])
    if research is None or 'error' in research:
        v.append('연구 원장을 읽지 못해 판단 문단을 대조할 수 없다'
                 + (f' — {research["error"]}' if research else ''))
    elif not cyc:
        v.append('comment 절 여는 태그에 원장 cycle 표식(data-research-cycle)이 없다 — 조립이 사본 원장에서 단다')
    else:
        v += [f'연구 원장 대조: {e}' for e in RG.check_daily(html, research['records'], cyc.group(1), 'jp', session)]
    return v


def check(html, snap, session, filename=None, news=None, tg=None, pairs=None, boj=None, stocks=None, research=None,
          warn=None, *, require_macro_view=False):
    """`tg` = 쓸 수 있는(`usable`) 텔레그램 파일 내용 또는 None, `pairs` 는 (id, 문단, 요약)을 받는다.
    `boj` = `build_japan_daily.boj_state` 결과(None 이면 실을 이벤트 없음 — 일본은행 절이 있으면 막힌다).
    `stocks` = 기여 묶음 종목 근거 파일(`build_japan_daily.stock_news_path`) 내용 또는 None.
    기여도 날(`daily_contrib.is_on`): 이동 문단은 일간 뉴스 또는 **그 묶음 종목의** 근거 기사를 인용할 수 있고, 숫자는 그 묶음
    종목 값만(기사 숫자 없음), 인용이 없으면 「확인된 재료」, 「지수 기여」 는 이동 문단 안에서만.
    `warn` = 막지 않는 알림 문구를 받을 목록(「표본…가장」 종목 순위, 2026-12-04) — 반환하는 위반 목록에는 넣지 않는다."""
    v = []
    boj = boj or {'due': [], 'diff': None, 'outlook_diff': None}
    boj_secs = [m.group(0) for m in _SEC.finditer(html) if m.group(1) == 'boj']
    if not snap.get('complete'):
        v.append('스냅샷 complete 가 거짓이다 — 닛케이 공식 종가를 확인하지 못한 세션은 발행하지 않는다')
    if snap.get('session') != session:
        v.append(f'스냅샷 세션 {snap.get("session")} ≠ 발행 세션 {session}')
    if filename and not filename.endswith(f'{session}.html'):
        v.append(f'파일 이름 {filename} 이 세션 {session} 과 다르다')
    if not _finite(((snap.get('indices') or {}).get('nikkei') or {}).get('value')):
        v.append('코어 값(닛케이 종가)이 없다')
    if 'data-register="da"' not in html:
        v.append('<body data-register="da"> 가 없다 — -다 로 쓰는 데스크 문서다')
    for mark in _UNVERIFIED:
        if mark in html:
            v.append(f'미완 표식 「{mark}」 이 남았다')
    if R.BOJ_CREDIT not in html:
        v.append('일본은행 API 크레디트 문구가 없다(이용 고지 필수)')

    found = _SEC.findall(html)
    names = [n for n, _ in found]
    want = list(R.order((snap.get('calendar') or {}).get('event_day'), boj=bool(boj['due'])))
    if [n for n in names if n in R.SECTIONS or n == 'boj'] != want:
        v.append(f'절 순서가 다르다: {" → ".join(names)} (기대 {" → ".join(want)})')
    for s in R.SECTIONS:
        if names.count(s) != 1:
            v.append(f'data-section="{s}" 절이 {names.count(s)}번 있다')

    macro_views = _MACRO_VIEW.findall(html)
    if require_macro_view or macro_views:
        macro = dict(found).get('macro', '').lstrip()
        heading = _H2.match(macro)
        lead = _MACRO_VIEW.match(macro[heading.end():].lstrip()) if heading else None
        if len(macro_views) != 1 or lead is None or not _plain(lead[1]):
            v.append('매크로 절 제목 바로 뒤에 <p data-macro-view> 판단 문단을 한 번 둔다')

    v2 = FX.is_v2(snap)
    verified = []
    if v2:
        gen_v, verified = verify_generated(html, snap)
        v += gen_v
    tg_v, exempt = _views(html, tg, news, session, pairs, skip=tuple(verified))
    v += tg_v
    # 일본은행 절은 작성자 산문 어휘 검사(컨센서스·신호·「오늘+콜」·「오늘+JGB」)와 data-ref 묶기에서 뺀다 — 번역은
    # 「전망치」「무담보 콜금리」를 그대로 옮겨야 한다(codex 설계 5회차 #6, 10/30 실제 요약 문장). 대신 아래에서
    # 일본은행 칸 검사(common/cb_gate)와 원문 숫자를 더한 수치 검사만 받는다.
    prose_secs = [(n, b) for n, b in found if n not in ('news', 'boj') and not (n == TG.VIEWS and exempt)]
    paras, movers, mover_src = [], [], []
    for _, b in prose_secs:
        for m in _P.finditer(_TABLE.sub(' ', b)):
            attrs, inner = m.group(1), m.group(2)
            if v2 and m.group(0) in verified:
                continue                    # 코드 출력 — 작성자 산문 검사 밖(대조를 통과한 그 요소만)
            if 'data-mover' in attrs:
                movers.append((attrs, inner))
                mover_src.append(m.group(0))
            else:
                paras.append((attrs, inner))
    head = re.search(r'<section class="card headline-card">(.*?)</section>', html, re.S)
    head_html = head.group(1) if head else ''
    for _, inner in _P.findall(head_html):
        paras.append(('', inner))
    for h in re.findall(r'<h1\b[^>]*>(.*?)</h1>', head_html, re.S):
        paras.append(('', h))
    allp = [inner for _, inner in paras + movers]
    has_b = v2 and B.has_b(snap)
    v += _check_refs(allp, snap, session, exact=has_b)
    # The native publisher emits fixed mover paragraphs from this snapshot.
    canonical_movers = set()
    if mover_src:
        try:
            canonical_movers = set(DM.native_paragraphs(snap))
        except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
            pass
    unbound = [inner for _, inner in paras]
    unbound += [inner for (_, inner), src in zip(movers, mover_src) if src not in canonical_movers]
    v += _check_unbound(unbound, snap)
    rows = [r for r in (snap.get('jgb') or {}).values() if isinstance(r, dict)]
    jgb_today = bool(rows) and all(r.get('period') == session for r in rows)
    contrib_day = v2 and CBN.is_on(snap)
    mover_inners = {inner for _, inner in movers}
    for p in allp:
        t = _plain(p)
        if _CONSENSUS.search(t):
            v.append(f'예상·컨센서스와 비교했다 — 원천이 없다: 「{t[:50]}」')
        if _SIGNALS.search(t):
            v.append(f'주간 보고서의 신호 어휘다 — 일간은 서술만 한다: 「{t[:50]}」')
        views = _both_views(p)
        hit = next((x for view in views for x in _sentences(view) if '오늘' in x and _CALL.search(x)), None)
        if hit:
            v.append(f'콜금리는 오늘 값이 아니다 — 콜이 든 문장에 「오늘」 을 쓰지 않는다: 「{hit.strip()[:50]}」')
        if not jgb_today and any('오늘' in view and _JGB_NAME.search(view) for view in views):
            v.append(f'JGB 는 오늘 값이 아니다(직전 세션) — JGB 가 든 문단에 「오늘」 을 쓰지 않는다: 「{t[:50]}」')
        if ('지수 기여' in t or '기여도' in t) and not (contrib_day and p in mover_inners):
            v.append(f'「지수 기여」 는 쓰지 않는다(표본 시총 계산은 지수 기여가 아니다): 「{t[:50]}」' if not contrib_day else
                     f'「지수 기여」 는 움직인 종목 문단에서만 쓴다(그 밖은 표와 생성 문장이 말한다): 「{t[:50]}」')

    if v2:
        # facts(TOPIX·업종·스프레드·근거)와 모든 분모는 작성자 허용 수치가 아니다(§5-3) — 숫자를 쓸 길이 없다
        allowed = _numbers(_data_only(_without_v2(snap))) | _EXTRA_OK_V2 | {str(y) for y in range(2020, 2036)}
    else:
        allowed = _numbers(_data_only(snap)) | _EXTRA_OK | {str(y) for y in range(2020, 2036)}
        # 업종 ETF 코드는 표 캡션·이름에 나올 수 있다 — 코드 값만 따로 허용한다(옛 스냅샷만, R12)
        allowed |= {str(r.get('code')) for r in snap.get('sectors') or [] if r.get('code')}
    by_guid = {str(it.get('guid')): it for it in (news or {}).get('items') or []}
    united = _united_numbers(_jo_eok(html))

    def _invented(fragment, extra=frozenset()):
        out = []
        for n in sorted(_figures_of(fragment) - allowed - set(extra)):
            try:
                x = abs(float(n))
            except ValueError:
                continue
            if x <= 12 and x == int(x) and n not in united:
                continue
            out.append(f'어느 원본에도 없는 수치가 본문에 있다: {n} — 스냅샷 값만 쓴다')
        return out

    # 뉴스 절과 움직인 종목 문단을 뺀 보이는 글 전부 — 머리 카드·소제목·표 포함(codex 구현 검토 #5)
    # 빼는 것은 **검사한 것만** — 견해·의견 절은 텔레그램 게이트가, 움직인 종목 문단은 아래에서 본 문단만.
    # 그 밖의 자리에 data-mover 를 단 문단은 수치 검사를 피하는 구멍이었다(2026-11-15 설계 검토).
    rest = html.replace(exempt, ' ', 1) if exempt else html
    for frag in verified + boj_secs:
        rest = rest.replace(frag, ' ', 1)
    rest = re.sub(r'<section\b[^>]*\bdata-section="news"[^>]*>.*?</section>', ' ', rest, flags=re.S)
    for src in mover_src:
        rest = rest.replace(src, ' ', 1)
    for inner in re.findall(r'<p\b[^>]*\bdata-mover\b[^>]*>(.*?)</p>', rest, flags=re.S):
        v.append(f'움직인 종목 문단(data-mover)이 본문 절 밖에 있다 — 주식 절 등 산문 절 안에만 쓴다: 「{_plain(inner)[:40]}」')
    rest = re.sub(r'<(script|style|head)\b.*?</\1>', ' ', rest, flags=re.S)
    # Desk numbers are valid only in bound prose. Keep dates, codes and other
    # metadata out of the set of figures allowed elsewhere in the report.
    if 'desk' in snap:
        for inner in allp:
            for ref in _REF.finditer(inner):
                if ref[1].startswith('desk.facts.'):
                    rest = rest.replace(ref[0], ' ', 1)
    v += _invented(rest)
    if v2:
        v += _invented(' '.join(_head_texts(html)))      # <title>·meta description 도 작성자 글이다
        v += _check_v2_prose(html, snap, news, exempt, verified + boj_secs, _invented)
    v += _check_jgb_order(html, snap, news, exempt, verified + boj_secs)
    if warn is not None:
        warn += _sample_rank_warnings(html, snap, news, exempt, verified + boj_secs)
    if has_b:
        v += _check_b_numbers(html, snap, news, exempt, verified + boj_secs, contrib_day=contrib_day)
    if v2 and PF.has_perf(snap):
        v += _check_perf_copy(html, snap, exempt, verified + boj_secs)
    # 움직인 종목 — 원인은 인용한 기사(data-cite) 요약에서만, 아니면 「확인된 재료 없음」(codex 구현 검토 #8)
    stock_by = {str(it.get('guid')): it for it in (stocks or {}).get('items') or []}
    for attrs, inner in movers:
        cite = re.search(r'data-cite="([^"]+)"', attrs)
        t = _plain(inner)
        if contrib_day:
            g = _group_of(snap, attrs)
            own = _member_figures(g)
            if cite:
                gid = cite.group(1)
                it = by_guid.get(gid) or stock_by.get(gid)
                if it is None:
                    v.append(f'data-cite="{gid}" 는 일간 뉴스·종목 근거 파일에 없다 — 「{t[:40]}」')
                elif gid in stock_by and gid not in by_guid and it.get('code') not in {
                        m.get('code') for m in (g or {}).get('members') or []}:
                    v.append(f'data-cite="{gid}" 는 이 묶음 종목의 근거가 아니다(근거 종목 {it.get("code")}) — 「{t[:40]}」')
            elif '확인된 재료' not in t:
                v.append(f'움직인 종목 문단에 원인 근거가 없다 — data-cite="guid" 를 달거나 「확인된 재료는 없다」: 「{t[:40]}」')
            v += _invented(inner, own)
            continue
        if cite:
            it = by_guid.get(cite.group(1))
            if it is None:
                v.append(f'data-cite="{cite.group(1)}" 는 일간 뉴스 파일에 없다 — 「{t[:40]}」')
                v += _invented(inner)
            else:
                v += _invented(inner, _text_figures(it.get('summary_ko') or ''))
        else:
            if '확인된 재료 없음' not in t:
                v.append(f'움직인 종목 문단에 원인 근거가 없다 — data-cite="guid" 를 달거나 「확인된 재료 없음」: 「{t[:40]}」')
            v += _invented(inner)
    v += _check_boj(html, boj, session, _invented)
    v += _check_judgment(html, session, research)
    v += CM.check(html, snap.get('movers'), session)
    low = body_text(html).lower()
    for word in BANNED_LABELS:
        if word in low:
            v.append(f'buy-side 표기("{word}")가 남았다')
    return list(dict.fromkeys(v))

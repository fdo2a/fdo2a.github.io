"""숫자는 코드가 채운다 — US 일간 1차(2026-11-27). `data-ref` 칸 안 글자를 칸 값으로 다시 쓴다.

작성자가 쓴 글자는 **모양**(자릿수·부호·단위·배율·쉼표·한글 수사)과 **대조**에만 쓴다. 칸 값을 그 모양으로 찍은
글자가 쓴 글자와 값이 다르면 덮지 않고 되돌린다(`problems`). 칸은 `us.facts.Book` 이 푼다(숫자 출처 검사와 같은 풀이기).

모양 규칙(설계 §1)
- 반올림은 십진 표기(repr)에서 한 번, half-up.
- 부호를 썼으면 칸 값의 부호를 찍는다. `|abs` 는 **음수 칸에서만** — 양수 칸에 달면 되돌린다. 부호 없이 쓴 음수 칸도 되돌린다.
- 0 이 아닌 값이 쓴 자리에서 0 으로 반올림되면 되돌린다.
- 어림선 `|lvl` 은 쓴 유효 자리로 내린다(7,323.63 → 「7,300선」).
- 단위는 칸의 허용 집합·환산표(`Fact.units`·`Fact.conv`) 안에서만. 배율(억·B)은 쓴 배율 그대로.
- 관측일이 글 날짜와 다른 칸(stale)은 채우고 바로 뒤에 기준일을 찍는다(`<span data-asof="D">(M월 D일 기준)</span>`).
  미국 일간에서는 같은 문장의 연속된 같은 날짜를 첫 칸에만 표시하고 나머지 수치 바로 뒤에도 글자 없는 data-asof를 단다.
  표 칸(td·th) 안은 찍지 않는다 — 표는 기준일 열과 표 대조(`check_numbers`)가 맡는다.
- invalid·풀 수 없는 칸·표식 하나에 수량이 정확히 하나가 아닌 것은 채우지 않고 되돌린다.
- 제목·og 설명: meta.json 의 `title_refs`·`summary_refs`(숫자 순서대로의 칸 이름) → og:title·og:description meta 의
  `data-refs` 로 옮겨 적고(`<title>` 태그는 맨 꼴 그대로) 본문 칸과 똑같이 채운다. meta 설명은 h1 에서 다시 만든다.

두 번 돌려도 결과가 같다. 설계: docs/superpowers/specs/2026-11-20-number-sources.md 「2026-11-27 숫자는 코드가 채운다」
"""
import html as _html
import json
import math
import re
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

from common import numsrc as S
from common import post_parts as P
from us import facts as F

_INERT = re.compile(r'<!--.*?-->|<(script|style|template|textarea)\b[^>]*>.*?</\1\s*>', re.S | re.I)
# 칸 표식 — 안에 태그가 없을 때만 채운다(태그가 있으면 표식 오류로 되돌린다)
_REF = re.compile(r'<span\b(?P<attrs>[^>]*\bdata-ref="(?P<ref>[^"]*)"[^>]*)>(?P<inner>.*?)</span>', re.S)
_ASOF = re.compile(r'\A<span data-asof="(\d{4}-\d{2}(?:-\d{2})?)">[^<]*</span>')
# 표지(KR 「당일 잠정」, 2026-11-27) — 코드가 찍은 span, 또는 작성자가 손으로 쓴 같은 글자(코드가 맡는다)
_NOTE = re.compile(r'\A(?:<span data-note="[^"]*">[^<]*</span>|\((?:당일 잠정)\))')
_PARA_OPEN = re.compile(r'<(?:p|li|h[1-6]|div|td|th|blockquote|figcaption|caption|summary)\b', re.I)
_CELL_OPEN = re.compile(r'<t[dh]\b', re.I)
_CELL_CLOSE = re.compile(r'</t[dh]\s*>', re.I)
MINUS = '-−–'
FORMAT = 'fill/1'


class Shape(Exception):
    """쓴 글자로는 칸 값을 찍을 수 없다(모양 규칙 위반) 또는 쓴 값 ≠ 채운 값."""

    def __init__(self, kind, msg, filled=None):
        super().__init__(msg)
        self.kind, self.msg, self.filled = kind, msg, filled


def asof_text(date):
    if len(date) == 7:                      # 월값(KR 기준금리 「2026-10」) → 「(10월 기준)」
        return f'({int(date[5:7])}월 기준)'
    return f'({int(date[5:7])}월 {int(date[8:10])}일 기준)'


def asof_span(date, *, repeat=False):
    label = '' if repeat else asof_text(date)
    return f'<span data-asof="{date}">{label}</span>'


ASOF_SHARE_FROM = '2026-12-15'
# 문장 끝과 다른 날짜를 건너지 않는다. 1주간·5거래일은 관측일이 아닌 비교 기간이다.
_DATE_BREAK = re.compile(r'[!?。！？…]|(?<!\d)\.|\.(?!\d)|\d\s*(?:년|월|일(?!간))|\d{1,4}[-/]\d')


def share_asof(market, date):
    return market == 'us' and date >= ASOF_SHARE_FROM


def same_asof_sentence(gap):
    # 두 칸 사이의 원문. 다른 태그가 끼면 보수적으로 날짜를 다시 표시한다.
    return '<' not in gap and not _DATE_BREAK.search(S.norm(_html.unescape(gap)))


def note_text(note):
    return f'({note})'


def note_span(note):
    return f'<span data-note="{note}">{note_text(note)}</span>'


def _para_at(masked, pos):
    """표지를 한 번만 찍을 문단 — 앞쪽 가장 가까운 블록 여는 태그 자리."""
    last = None
    for m in _PARA_OPEN.finditer(masked, 0, pos):
        last = m.start()
    return last


def value_quantities(text, terms, before=None):
    """표식 안 글의 값 수량(X-코드 제외) + 한글 개수. before = 표식 바로 앞 글(「날이 」 뒤 「12일」은 날수 — numsrc)."""
    qs = [q for q in S.quantities(text, terms, before=before) if not q.code]
    return sorted(qs + S.korean_quantities(text), key=lambda q: q.start)


def _fmt(d, decimals, commas):
    s = f'{d:,.{decimals}f}' if commas else f'{d:.{decimals}f}'
    return s


def render(q, text, f, flags):
    """쓴 수량 q(글 text 안) + 칸 f → 채운 글. 어기면 Shape."""
    unit = q.unit
    if unit in f.units:
        conv = 1.0
    elif unit in f.conv:
        conv = f.conv[unit]
    elif 'lvl' in flags and unit in ('선', '대') and ('' in f.units or 'p' in f.units):
        conv = 1.0
    else:
        raise Shape('모양', f'단위 「{unit}」 는 이 칸의 단위가 아니다({"·".join(sorted(x or "없음" for x in f.units))})')
    exp = f.value * f.scale * conv
    if 'abs' in flags:
        if not exp < 0:
            raise Shape('모양', '|abs 는 음수 칸에만 단다 — 이 칸은 음수가 아니다')
        if q.sign:
            raise Shape('모양', '|abs 칸에 부호를 썼다')
        exp = -exp
    elif exp < 0 and not q.sign:
        raise Shape('모양', '부호 없이 쓴 음수 칸 — 「내렸다」로 쓰면 |abs 를 단다')
    if q.korean:
        if exp != int(exp):
            raise Shape('모양', '한글 수사로 쓴 칸이 정수가 아니다')
        word = S.korean_print(int(exp), bool(q.unit))
        if word is None:
            raise Shape('모양', '한글 수사는 1-20 만 찍는다')
        written = int(q.value)
        new = word + text[q.start + _word_len(text, q):q.end]
        if written != int(exp):
            raise Shape('자료와 다름', f'쓴 값 {written} ≠ 칸 값 {int(exp)}', text[:q.start] + new + text[q.end:])
        return text[:q.start] + new + text[q.end:]
    chain = jo_eok(q, text)
    if chain is not None:
        if 'lvl' in flags:
            raise Shape('모양', '어림선(|lvl)은 조·억 사슬에 달지 않는다')
        a, b, new_run, written_abs, rounded, mag = _render_jo_eok(chain, exp)
        lead = False
    else:
        if len(q.runs) != 1:
            raise Shape('모양', '배율 사슬(「265억 3천만」)은 채우지 않는다 — 한 숫자열로 쓴다')
        a, b = q.runs[0]
        run = text[a:b]
        lead = run.startswith('.')
        written_abs = Decimal(('0' + run) if lead else run.replace(',', ''))
        decimals = len(run.split('.')[1]) if '.' in run else 0
        scale = q.scale if q.scale else 1.0
        mag = Decimal(repr(abs(exp) / scale)) if scale != 1.0 else Decimal(repr(abs(exp)))
        if 'lvl' in flags:
            if q.sig == 0 or q.sig > 2 or mag == 0:
                raise Shape('모양', '어림선은 유효숫자 1-2자리(「7,300선」)')
            step = Decimal(10) ** (math.floor(math.log10(float(mag))) - q.sig + 1)
            rounded = (mag / step).to_integral_value(rounding=ROUND_FLOOR) * step
            rounded = rounded.quantize(Decimal(1)) if decimals == 0 else rounded
        else:
            rounded = mag.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
        new_run = _fmt(rounded, decimals, ',' in run)
        if lead and new_run.startswith('0.'):
            new_run = new_run[1:]
    if 'lvl' not in flags and rounded == 0 and mag != 0:
        raise Shape('모양', f'0 이 아닌 값({abs(exp):g})이 쓴 자리에서 0 이 된다 — 자리를 늘린다')
    out = text[:a] + new_run + text[b:]
    neg = exp < 0
    if q.sign:
        si = next((i for i in range(a - 1, q.start - 1, -1) if text[i] in '+' + MINUS), None)
        if si is None:
            raise Shape('모양', '부호 자리를 찾지 못했다')
        written_neg = text[si] in MINUS
        ch = (text[si] if written_neg else '-') if neg else '+'
        if rounded == 0:
            ch = text[si]
        out = out[:si] + ch + out[si + 1:]
        if written_neg != neg and rounded != 0:
            raise Shape('자료와 다름', f'쓴 부호 {text[si]} ≠ 칸 값 부호', out)
    if written_abs != rounded:
        shown = text[a:b]
        raise Shape('자료와 다름', f'쓴 값 {shown} ≠ 칸 값을 그 자리로 찍은 {new_run}(칸 값 {exp:g})', out)
    return out


# 원화 조·억 사슬(KR 설계 §11.1) — 「1조645억원」「1조8,193억원」. 억 부분의 쉼표는 쓴 그대로 따른다. 대조는 억원 단위.
_JO_EOK = re.compile(r'(\d{1,3}(?:,\d{3})*)조(\d{1,3}(?:,\d{3})?|\d{1,4})억\s?원')


def jo_eok(q, text):
    """쓴 수량이 `<정수>조<정수>억원` 이면 (조 숫자열, 억 숫자열, 쉼표 씀) 자리, 아니면 None. 「N조원」은 지금 규칙(배율 하나)."""
    if len(q.runs) != 2 or q.unit != '원':
        return None
    (a1, b1), (a2, b2) = q.runs
    m = _JO_EOK.fullmatch(text, a1, q.end)
    if not m or m.end(1) != b1 or m.start(2) != a2 or m.end(2) != b2:
        return None
    return a1, b2 + 1, text[a1:b1], text[a2:b2]          # 끝 = 「억」 뒤


def jo_eok_parts(total):
    return divmod(int(total), 10000)


def _render_jo_eok(chain, exp):
    a1, b2, jo_s, eok_s = chain
    written = Decimal(int(jo_s.replace(',', '')) * 10000 + int(eok_s.replace(',', '')))
    mag = Decimal(repr(abs(exp) / 1e8))
    rounded = mag.quantize(Decimal(1), rounding=ROUND_HALF_UP)
    jo, rem = jo_eok_parts(rounded)
    eok = (f'{rem:,}' if ',' in eok_s else str(rem))
    joo = (f'{jo:,}' if ',' in jo_s else str(jo))
    new = (f'{joo}조' if jo else '') + (f'{eok}억' if rem or not jo else '')
    return a1, b2, new, written, rounded, mag


def _word_len(text, q):
    """한글 수사 낱말 길이(세는 말 앞까지)."""
    raw = text[q.start:q.end]
    for w in sorted(list(S.KO_STANDALONE) + list(S.KO_DETERMINER), key=len, reverse=True):
        if raw.startswith(w):
            return len(w)
    return len(raw)


def _masked(html):
    return _INERT.sub(lambda m: ' ' * len(m.group(0)), html)


def _in_cell(masked, pos):
    pre = masked[:pos]
    return len(_CELL_OPEN.findall(pre)) > len(_CELL_CLOSE.findall(pre))


def _section_at(sections, pos):
    for s, e, t in sections:
        if s <= pos < e:
            return t
    return ''


def _cycle(html):
    m = re.search(r'data-research-cycle="([^"]+)"', html)
    return m.group(1) if m else None


# 어느 구역에서든 되돌리는 문제(칸을 단 숫자가 칸과 맞지 않음) — `칸 없음` 은 block 구역에서만 되돌린다
ALWAYS = frozenset({'자료와 다름', '표식 오류', '칸 무효', '모양'})


def blocking(kind, mode):
    return kind in ALWAYS or (kind == '칸 없음' and mode == 'block')


def fill(html, datadir, date, repo, meta=None, ledger=None, terms=None, zones=None, market='us', key=None):
    """→ (새 html, 보고서 사전). 문제(되돌릴 것)는 보고서 `problems`. US 주간(`us-weekly`)은 `key` 로 칸을 푼다."""
    from us import number_sources as U
    from us import zones as Z
    terms = U.fixed_terms() if terms is None else terms
    zones = Z.load(market=market) if zones is None else zones
    if market == 'us-weekly':
        from us import weekly_facts as WF
        book = WF.Book(datadir, key)
    elif market == 'kr-weekly':
        from kr import weekly_facts as KW
        book = KW.Book(datadir, key)
    elif market == 'kr':
        from kr import facts as KF
        book = KF.Book(datadir, date, ledger if ledger is not None else KF.load_ledger(repo), _cycle(html))
    else:
        book = F.Book(datadir, date, ledger if ledger is not None else F.load_ledger(repo), _cycle(html))
        book.news_slots = market == 'us-news'      # 팩터 분해 칸(2026-11-29) — 채우기는 스위치 뒤 글에만 돈다
    noted = set()
    slots, problems = [], []
    masked = _masked(html)
    sections = P.top_sections(html)
    out, pos = [], 0
    sharing = share_asof(market, date)
    previous_asof = None
    for m in _REF.finditer(masked):
        s, e = m.start(), m.end()
        raw = html[s:e]
        mm = _REF.match(raw)
        ref, inner = _html.unescape(mm.group('ref')), mm.group('inner')
        moved = _trailing_unit(html, e, inner, terms)
        if moved:
            # 칸 밖에 붙여 쓴 단위(「<span…>3,674.60</span>달러」 — 11/27 글 4건)를 칸 안으로 — 검사기가 보는 수량과 칸을 맞춘다
            inner = inner + moved
            raw = raw[:mm.start('inner')] + inner + raw[mm.end('inner'):]
            mm = _REF.match(raw)
            e += len(moved)
        sec = _section_at(sections, s)
        zname, mode = Z.zone_of(zones, sec)
        slot = {'where': 'body', 'section': sec, 'zone': zname, 'mode': mode, 'ref': ref,
                'written': _html.unescape(inner)}
        gap = html[pos:s]
        out.append(gap)
        pos = e
        new_inner, asof, note = inner, None, ''
        try:
            new_inner, fact = _fill_one(ref, inner, book, terms, before=_html.unescape(masked[max(0, s - 8):s]))
            slot.update(_fact_row(fact))
            if fact.status == 'stale' and fact.date[:10] != date and not _in_cell(masked, s):
                asof = fact.date[:10]
            if fact.note and not _in_cell(masked, s):
                note = fact.note
            slot['filled'] = _html.unescape(new_inner)
        except Shape as x:
            slot.update(problem=x.kind, why=x.msg, blocking=blocking(x.kind, mode))
            if x.filled is not None:
                slot['filled'] = x.filled
            problems.append(slot)
        out.append(raw[:mm.start('inner')] + new_inner + raw[mm.end('inner'):])
        # 기준일 — 바로 뒤의 옛 표지를 지우고(멱등) 필요하면 새로 찍는다
        old = _ASOF.match(html[pos:])
        if old:
            pos += old.end()
        if asof:
            repeat = previous_asof == asof and same_asof_sentence(gap)
            out.append(asof_span(asof, repeat=repeat))
            slot['asof'] = asof
            if repeat:
                slot['asof_shared'] = True
        previous_asof = None
        if sharing and asof:
            start = _para_at(masked, s)
            if start is not None and re.match(r'<p\b', masked[start:start + 3], re.I):
                previous_asof = asof
        # 표지(「당일 잠정」) — 코드가 찍은 옛 표지는 늘 지우고(멱등), 손으로 쓴 같은 글자는 그 표지 칸 뒤에서만 맡는다.
        # 한 문단에 한 번(첫 칸 뒤) — 그 문단의 오늘 행은 모두 같은 상태다
        old = _NOTE.match(html[pos:])
        if old and (old.group(0).startswith('<span') or (note and old.group(0) == note_text(note))):
            pos += old.end()
        if note:
            key = (_para_at(masked, s), note)
            if key not in noted:
                noted.add(key)
                out.append(note_span(note))
                slot['note'] = note
        slots.append(slot)
    out.append(html[pos:])
    new = ''.join(out)
    # US·KR 주간은 칸을 본문에만 단다 — 제목·설명은 period_gate 몫(설계 v5 배선). 머리를 건드리지 않는다
    new, head = (new, []) if market in ('us-weekly', 'kr-weekly') else _fill_head(new, meta, book, terms, date)
    hz, hmode = Z.zone_of(zones, '')
    for h in head:
        h.update(zone=hz, mode=hmode)
        slots.append(h)
        if h.get('problem'):
            h['blocking'] = blocking(h['problem'], hmode)
            problems.append(h)
    rep = {'format': FORMAT, 'date': date,
           'counts': {'slots': len(slots), 'filled': sum(1 for x in slots if not x.get('problem')),
                      'changed': sum(1 for x in slots if not x.get('problem') and x.get('filled') != x.get('written')),
                      'stale_stamped': sum(1 for x in slots if x.get('asof')), 'problems': len(problems),
                      'blocking': sum(1 for x in problems if x.get('blocking')),
                      **({'asof_shared': sum(1 for x in slots if x.get('asof_shared'))} if sharing else {}),
                      **({'note_stamped': sum(1 for x in slots if x.get('note'))} if market in ('kr', 'kr-weekly') else {})},
           'problems': problems, 'slots': slots}
    return new, rep


def _trailing_unit(html, end, inner, terms):
    """`</span>` 바로 뒤(빈칸 없이)에 붙은 단위 글자 — 안쪽 값 수량이 정확히 하나이고 단위가 없을 때만. 아니면 ''."""
    if '<' in inner:
        return ''
    mu = S._UNIT_RE.match(html, end)
    if not mu or mu.group(1):
        return ''
    qs = value_quantities(_html.unescape(inner), terms)
    if len(qs) != 1 or qs[0].unit or qs[0].end != len(_html.unescape(inner).rstrip()):
        return ''
    return mu.group(0)


def _fact_row(f):
    return {'asset': f.asset, 'group': '.'.join(str(x) for x in f.group[1:2]) if f.group else '', 'field': f.fld,
            'date': f.date[:10] if isinstance(f.date, str) else None, 'status': f.status, 'value': f.value}


def _fill_one(ref, inner, book, terms, before=None):
    """표식 하나 → (새 안쪽 html, 칸). 안쪽에 태그가 있거나 수량이 하나가 아니면 Shape."""
    if '<' in inner:
        raise Shape('표식 오류', '칸 표식 안에 태그가 있다 — 숫자 하나만 감싼다')
    text = _html.unescape(inner)
    qs = value_quantities(text, terms, before)
    if len(qs) != 1:
        raise Shape('표식 오류', f'칸 표식 하나에 값 수량이 {len(qs)}개다')
    name, *flags = ref.split('|')
    try:
        f = book.resolve(name.strip())
    except F.Miss as e:
        raise Shape(e.kind, e.msg)
    if f.status == 'invalid':
        raise Shape('칸 무효', f.why or '칸이 무효다')
    new = render(qs[0], text, f, set(flags))
    return _html.escape(new, quote=False), f


# ── 제목·설명 ──

_TITLE = re.compile(r'<title(?P<attrs>[^>]*)>(?P<text>.*?)</title>', re.S)
_OGD = re.compile(r'<meta property="og:description" content="(?P<text>[^"]*)"(?P<attrs>[^>]*)>')
_OGT = re.compile(r'<meta property="og:title" content="(?P<text>[^"]*)"(?P<attrs>[^>]*)>')
_DESC = re.compile(r'<meta name="description" content="(?P<text>[^"]*)">')
_H1 = re.compile(r'<h1\b[^>]*>(.*?)</h1>', re.S)
_REFS_ATTR = re.compile(r'\sdata-refs="([^"]*)"')


def head_refs(attrs):
    m = _REFS_ATTR.search(attrs or '')
    if not m:
        return None
    try:
        v = json.loads(_html.unescape(m.group(1)))
    except ValueError:
        return None
    return v if isinstance(v, list) and all(isinstance(x, str) for x in v) else None


def fill_text(text, refs, book, terms):
    """제목·설명 글 하나 → (새 글, [칸 행]). 값 수량 수와 이름표 수가 다르면 전부 문제."""
    qs = value_quantities(text, terms)
    rows = []
    if len(qs) != len(refs):
        return text, [{'ref': '', 'written': text, 'problem': '표식 오류',
                       'why': f'숫자 {len(qs)}개에 이름표 {len(refs)}개'}]
    out, pos = [], 0
    for q, ref in zip(qs, refs):
        piece = text[q.start:q.end]
        row = {'ref': ref, 'written': piece}
        out.append(text[pos:q.start])
        pos = q.end
        name, *flags = ref.split('|')
        try:
            f = book.resolve(name.strip())
            if f.status == 'invalid':
                raise Shape('칸 무효', f.why or '칸이 무효다')
            sub = S.korean_quantities(piece) if q.korean else [x for x in S.quantities(piece, terms) if not x.code]
            new = render(sub[0], piece, f, set(flags))
            row.update(_fact_row(f), filled=new)
            if f.status == 'stale' and f.date[:10] != book.date:
                new += asof_text(f.date[:10])
                row['asof'] = f.date[:10]
            out.append(new)
        except F.Miss as e:
            row.update(problem=e.kind, why=e.msg)
            out.append(piece)
        except Shape as x:
            row.update(problem=x.kind, why=x.msg)
            out.append(piece)
        rows.append(row)
    out.append(text[pos:])
    return ''.join(out), rows


def _strip_asof(text):
    return re.sub(r'\(\d{1,2}월(?: \d{1,2}일)? 기준\)|\(당일 잠정\)', '', text)


def _fill_head(html, meta, book, terms, date):
    rows = []
    title_refs = (meta or {}).get('title_refs')
    summary_refs = (meta or {}).get('summary_refs')
    # 제목 이름표는 og:title meta 의 data-refs 에 둔다 — `<title>` 은 맨 꼴 그대로(다른 검사기가 `<title>(.*?)</title>` 로 읽는다)
    m, ogt = _TITLE.search(html), _OGT.search(html)
    if m:
        refs = title_refs if isinstance(title_refs, list) else head_refs(ogt.group('attrs') if ogt else '')
        text = _strip_asof(_html.unescape(m.group('text')))
        if refs is not None:      # 이름표를 적지 않은 제목은 채우지 않는다(제목은 warn 구역 — 검사가 목록만 낸다)
            new, got = fill_text(text, refs, book, terms)
            for g in got:
                g['where'] = 'title'
            if ogt is None:
                got = [{'ref': '', 'written': text, 'problem': '표식 오류', 'why': 'og:title meta 가 없어 이름표를 적을 곳이 없다'}]
            rows += got
            html = html[:m.start()] + f'<title{m.group("attrs")}>{_html.escape(new, quote=False)}</title>' + html[m.end():]
            ogt = _OGT.search(html)
            if ogt:
                attr = f' data-refs="{_html.escape(json.dumps(refs, ensure_ascii=False))}"'
                html = (html[:ogt.start()] + f'<meta property="og:title" content="{ogt.group("text")}"'
                        f'{attr}{_REFS_ATTR.sub("", ogt.group("attrs"))}>' + html[ogt.end():])
    m = _OGD.search(html)
    if m:
        refs = summary_refs if isinstance(summary_refs, list) else head_refs(m.group('attrs'))
        old_text = _html.unescape(m.group('text'))
        text = _strip_asof(old_text)
        if refs is not None:
            new, got = fill_text(text, refs, book, terms)
            for g in got:
                g['where'] = 'meta'
            rows += got
            attrs = _REFS_ATTR.sub('', m.group('attrs'))
            attr = f' data-refs="{_html.escape(json.dumps(refs, ensure_ascii=False))}"'
            html = (html[:m.start()] + f'<meta property="og:description" content="{_html.escape(new)}"{attr}{attrs}>'
                    + html[m.end():])
            # JSON-LD 설명도 같은 글이다(셸이 summary 로 만든다) — 글자 그대로 바꾼다
            html = html.replace(json.dumps(old_text, ensure_ascii=False).replace('</', '<\\/'),
                                json.dumps(new, ensure_ascii=False).replace('</', '<\\/'), 1)
    # meta 설명 = h1 의 보이는 글 + 날짜(셸 규칙) — 본문 h1 칸이 채워졌으니 다시 만든다
    h1 = _H1.search(html)
    d = _DESC.search(html)
    if h1 and d:
        # post_shell.plain 과 같은 규칙(그 모듈은 레포 뿌리 경로로만 불러진다)
        frag = re.sub(r'<span data-(?:asof|note)="[^"]*">[^<]*</span>', '', h1.group(1))
        plain = re.sub(r'\s+', ' ', _html.unescape(re.sub(r'<[^>]+>', '', frag))).strip()
        tail = _html.unescape(d.group('text'))
        k = tail.rfind(f'. {date} ')
        if k >= 0:
            html = (html[:d.start()] + f'<meta name="description" content="{_html.escape(plain + tail[k:], quote=True)}">'
                    + html[d.end():])
    return html, rows

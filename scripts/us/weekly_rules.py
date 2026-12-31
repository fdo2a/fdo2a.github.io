"""US 주간 인사이트 — 실제로 난 숫자 사고의 꼴만 막는 항목 규칙(2026-12-01, 숫자는 코드가 채운다 US 주간 설계 v5).

서술 구역은 모두 warn 이다(칸 없는 숫자 자체는 막지 않는다). 대신 사고가 난 꼴 다섯을 따로 본다:
- **A** 칸을 단 숫자가 칸 값과 다름 — `number_sources.violations` 의 「자료와 다름」·「표식 오류」·「칸 무효」 그대로(여기 없음).
- **B** 바스켓 값 칸(`wa:memory.basket_pct`·`wa:ai_infra.basket_pct`)을 단 문장이 구성 종목 일부만 부르고, 그중 제 종목 값
  칸이 없는 종목이 있다(W46 「마이크론·웨스턴디지털·시게이트 바스켓이 7.22%」 — 7.22 는 여섯 종목 바스켓 값).
- **C** 날짜·요일 짝이 달력과 다르다(W37 「월요일인 2026-09-08」 — 화요일). 스위치와 무관하게 주간 게이트(`period_gate`)가 본다.
- **D** 칸 없는 연속 거래일 수(W46 「지수는 … 3거래일 연속 내려」 — 원장으로 2). 주어가 원장 자산이면 `dv:streak` 칸.
- **E** 칸 없는 날짜 하루 등락(W41 「10월 5일 하루 1.33% 내린」 — 원장 +0.0037%). 문장 기준 날짜 D 의 `wl:…pct@D` 칸.
알림만(막지 않는다): 집합 주장(「뿐·홀로·유일·만」 — 같은 묶음·같은 방향의 다른 자산을 적는다), 주간 값 칸을 날짜 하나뿐인
문장에 쓴 것(값은 맞고 기간이 틀린 W40 1.48%p 꼴 — 코드는 역할을 모른다), 칸 없이 쓴 바스켓 값, D 꼴인데 주어가 원장 밖.
B·D·E 는 스위치(`numsrc.WEEKLY_FILL_EFFECTIVE`) 뒤에만 막는다. 그 전에는 `would_block` 으로 세기만 한다.
설계: docs/superpowers/specs/2026-11-20-number-sources.md §19 「US 주간」
"""
import datetime
import re
from decimal import ROUND_HALF_UP, Decimal

from common import numsrc as S

WEEKDAYS = '월화수목금토일'
# 날짜 — ISO 와 「(YYYY년) M월 D일」
_DATE = r'(?:(\d{4})-(\d{2})-(\d{2})|(?:(\d{4})년\s?)?(\d{1,2})월\s?(\d{1,2})일)'
DATE = re.compile(_DATE)
# C 의 세 꼴 — 「X요일인 날짜」·「날짜 X요일」·「날짜(X)」. 날짜 없는 요일 낱말은 범위 밖
_PAIRS = (re.compile(r'([월화수목금토일])요일인\s?' + _DATE), re.compile(_DATE + r'\s?\(?([월화수목금토일])요일'),
          re.compile(_DATE + r'\(([월화수목금토일])\)'))

# 방향 낱말(수량 바로 뒤)
DIRECTION = re.compile(r'\s?(?:올|내|오르|상승|하락|밀|빠|떨어|뛰|급등|급락|반등)')
# 날짜 뒤 범위 낱말 — 숫자 앞 **어느** 날짜든 뒤에 이것이 붙으면 여러 날 수익률이다(W45 「11월 3일 종가 대비 11월 6일」)
_RANGE_AFTER = re.compile(r'\s?(?:종가\s?)?(?:부터|까지|이후|사이|대비|에서|와\s|과\s|~|–)')
_STREAK = re.compile(r'\s?(?:연속|째|내리)')
_CLAUSE = re.compile(r'(?<!\d)[,，;]\s?|[,，;](?!\d)\s?|(?:고|며|지만|는데|면서)\s')   # 「7,619」의 쉼표는 절이 아니다
_PLAIN_INDEX = re.compile(r'\s*지수(?:는|가|도)\s')
_WEEKLY_WORDS = re.compile(r'주간|이번 주|한 주|닷새|주 동안')

# 바스켓 구성 종목의 한국어 이름(W40·W41·W46 발행본 표기 — 「코히어런트」「GE 버노바」 포함)
MEMBER_NAMES = {
    'memory': {'Micron': ('마이크론',), 'Western Digital': ('웨스턴디지털', '웨스턴 디지털'),
               'Seagate': ('시게이트', '씨게이트'), 'Nvidia': ('엔비디아',), 'Samsung Elec': ('삼성전자',),
               'SK hynix': ('SK하이닉스', 'SK 하이닉스', '하이닉스')},
    'ai_infra': {'Marvell': ('마벨',), 'Coherent': ('코히어런트', '코히런트'), 'Lumentum': ('루멘텀',),
                 'GE Vernova': ('GE 버노바', 'GE버노바', '버노바'), 'Vertiv': ('버티브',)},
}
BASKET_REFS = {'wa:memory.basket_pct': 'memory', 'wa:ai_infra.basket_pct': 'ai_infra'}
# 집합 주장의 묶음 — 주식은 지수와 업종을 함께 본다(W41 「소형주뿐」의 같은 방향 자산은 기술 업종이었다)
CLAIM_CLASS = {'indices': 'equities', 'sectors': 'equities', 'fx': 'fx', 'commodities': 'commodities',
               'yields': 'yields', 'memory': 'memory', 'ai_infra': 'ai_infra'}
# 통화 강세 방향 — USD/X 는 내리면 그 통화가 강하다. 달러지수는 통화 비교에서 뺀다
FX_STRENGTH = {'USD/JPY': -1, 'USD/KRW': -1, 'EUR/USD': 1}
EXTRA_ALIASES = {'Russell 2000': ('러셀 2000', '러셀2000', '소형주')}


def iso_of(m, end):
    """DATE 일치 → 'YYYY-MM-DD'. 해가 없는 「M월 D일」은 글 날짜(end)에 가장 가까운 해로(연말·연초 주)."""
    g = m.groups()
    try:
        if g[0]:
            return datetime.date(int(g[0]), int(g[1]), int(g[2])).isoformat()
        if g[3]:
            return datetime.date(int(g[3]), int(g[4]), int(g[5])).isoformat()
        e = datetime.date.fromisoformat(end)
        cands = []
        for y in (e.year - 1, e.year, e.year + 1):
            try:
                cands.append(datetime.date(y, int(g[4]), int(g[5])))
            except ValueError:
                pass
        return min(cands, key=lambda d: abs((d - e).days)).isoformat() if cands else None
    except ValueError:
        return None


# ── C 날짜·요일 짝 ─────────────────────────────────────────────────────────

def weekday_mismatches(text, end):
    """보이는 글 → [(쓴 글, 쓴 요일, 달력 요일)] — 짝이 틀린 것만. end = 글 날짜(해 없는 날짜의 해를 정한다)."""
    out = []
    for k, rx in enumerate(_PAIRS):
        for m in rx.finditer(text):
            g = m.groups()
            wd, dg = (g[0], g[1:]) if k == 0 else (g[6], g[:6])
            iso = iso_of(_Fake(dg), end)
            if iso is None:
                continue
            real = WEEKDAYS[datetime.date.fromisoformat(iso).weekday()]
            if real != wd:
                out.append((m.group(0), wd, real))
    return out


class _Fake:
    def __init__(self, groups):
        self._g = tuple(groups)

    def groups(self):
        return self._g


def weekday_violations(text, end):
    return [f'날짜·요일이 달력과 다르다: 「{w}」 — 그날은 {real}요일이다' for w, _, real in weekday_mismatches(text, end)]


# ── 문장 보기 ───────────────────────────────────────────────────────────

class Sent:
    def __init__(self, zone, text, a, e, qs):
        self.zone, self.text, self.a, self.e, self.qs = zone, text, a, e, qs      # qs = [(q, ref | None)]

    @property
    def body(self):
        return self.text[self.a:self.e]

    def line(self, kind, q):
        return f'{kind} [{self.zone}] {q.raw} — {S.clip(" ".join(self.body.split()), 80)}'


def _ref_of(b, q):
    names = {n.attrs.get('data-ref') for st in S.markers_over(b, q) for n in st if 'data-ref' in n.attrs}
    if len(names) != 1:
        return None
    return next(iter(names)).split('|')[0].strip()


def sentences(c):
    """분류기(`number_sources.Classifier`)의 블록 → 규칙이 보는 문장들. 「부록」(exempt)·연구 요약 블록·조립기 표·캡션은 뺀다."""
    from us import number_audit as N
    from us import zones as Z
    titles = {id(n): t or '' for n, t, _ in N._sections(c.doc)}
    for b, qs in c.per_block:
        st = b.segs[0].stack if b.segs else []
        if any(id(n) in c.generated for n in st) or any('data-research-summary' in n.attrs for n in st):
            continue
        sec = next((n for n in st if n.tag == 'section'), None)
        zone, mode = Z.zone_of(c.zones, titles.get(id(sec), '') if sec is not None else '')
        if mode == 'exempt':
            continue
        for a, e in S.sentences(b.text):
            yield Sent(zone, b.text, a, e, [(q, _ref_of(b, q)) for q in qs if a <= q.start < e and not q.code])


# ── 별칭 ────────────────────────────────────────────────────────────────

def aliases():
    """자산 → 한국어 이름들(원장 자산 — 지수·업종·환율·원자재·금리·바스켓 종목)."""
    import html as _html
    from us.weekly_insight import ALIASES
    # 「S&amp;P」는 HTML 원문 꼴이다 — 규칙은 푼 글을 보므로 「S&P」로(긴 이름 「S&P 500」이 먼저 맞는다)
    out = {k: tuple(dict.fromkeys(_html.unescape(a) for a in v)) for k, v in ALIASES.items()}
    for k, v in EXTRA_ALIASES.items():
        out[k] = v + out.get(k, ())
    for g in MEMBER_NAMES.values():
        out.update(g)
    return out


def _alias_rx(table):
    names = sorted({a for v in table.values() for a in v}, key=len, reverse=True)
    return re.compile('|'.join(re.escape(a) for a in names))


def _asset_of(table, word):
    return next((k for k, v in table.items() if word in v), None)


# ── 규칙 ────────────────────────────────────────────────────────────────

def check(c, agg):
    """→ {'block': [B·D·E 위반 줄], 'warn': [알림 줄]}. 막을지는 부르는 쪽(스위치)이 정한다."""
    table = aliases()
    arx = _alias_rx(table)
    end = c.inp.date
    block, warn = [], []
    for s in sentences(c):
        _d_rule(s, arx, block, warn)
        _e_rule(s, arx, end, block, warn)
        _b_rule(s, agg, block, warn)
        _claims(s, table, arx, agg, end, warn)
        _weekly_in_a_day(s, agg, end, warn)
    return {'block': block, 'warn': warn}


def _d_rule(s, arx, block, warn):
    t = s.text
    for q, ref in s.qs:
        if q.unit != '거래일' or not _STREAK.match(t, q.end):
            continue
        if q.korean:
            if not ref:
                warn.append(s.line('연속 거래일(한글 수사)', q))     # D 는 숫자로 쓴 꼴만 — 켠 판에만 세는 한글 개수는 알림
            continue
        after = t[_STREAK.match(t, q.end).end():q.end + 12]
        if not DIRECTION.match(after):
            continue
        pre = t[s.a:q.start]
        cut = [m.end() for m in _CLAUSE.finditer(pre)]
        span = pre[cut[-1]:] if cut else pre
        ledger = bool(arx.search(span)) or bool(_PLAIN_INDEX.match(span))
        if ref and ref.startswith('dv:streak('):
            continue
        if ledger:
            block.append(s.line('칸 없는 연속 거래일', q) + ' — 원장 자산의 연속은 dv:streak 칸으로')
        elif not ref:
            warn.append(s.line('연속 거래일(원장 밖 주어)', q))


def _e_rule(s, arx, end, block, warn):
    t = s.text
    for q, ref in s.qs:
        if q.unit != '%' or not DIRECTION.match(t, q.end):
            continue
        pre = t[s.a:q.start]
        dates = list(DATE.finditer(pre))
        if any(_RANGE_AFTER.match(pre, m.end()) for m in dates):
            continue                      # 여러 날 수익률(「11월 3일 종가 대비 11월 6일」)
        refs = [m for m in dates if pre.rfind('(', 0, m.start()) <= pre.rfind(')', 0, m.start())]
        if not refs:
            # 날짜가 없거나 괄호 안 날짜뿐(「판단(10월 29일)」은 기준 날짜가 아니다) — E 밖. 날짜 없는 「하루 X%」는 알림
            if not ref and re.search(r'하루\s?$', pre) and arx.search(s.body):
                warn.append(s.line('하루 등락(날짜 없음)', q))
            continue
        e1 = False
        for m in arx.finditer(pre):
            gap = pre[m.end():]
            if re.match(r'\s?\d{1,2}월물', gap):
                continue                  # 「브렌트 12월물」 — 만기월물은 원장의 근월물과 다른 상품(W40, 2026-12-01)
            if len(gap) <= 30 and '%' not in gap and re.match(r'(?:은|는|이|가|도|의)?\s', gap):
                e1 = True
        e2 = bool(re.search(r'하루\s?$', pre)) and bool(arx.search(s.body))
        if not (e1 or e2):
            continue
        d = iso_of(refs[-1], end)
        if ref and re.fullmatch(r'wl:.+\.pct@' + re.escape(d or ''), ref):
            continue
        block.append(s.line('칸 없는 날짜 하루 등락', q) + f' — {d} 의 wl:<묶음>.<자산>.pct@{d} 칸으로')


def _members_in(body, basket):
    out = set()
    names = MEMBER_NAMES[basket]
    rx = _alias_rx(names)
    for m in rx.finditer(body):
        out.add(_asset_of(names, m.group(0)))
    return out


def _b_rule(s, agg, block, warn):
    refs = [r for _, r in s.qs if r]
    for q, ref in s.qs:
        basket = BASKET_REFS.get(ref or '')
        if basket:
            named = _members_in(s.body, basket)
            if named and len(named) < len(MEMBER_NAMES[basket]):
                bare = sorted(a for a in named if not any(f'.{a}.' in r for r in refs))
                if bare:
                    block.append(s.line('바스켓 값을 일부 종목에', q)
                                 + f' — 바스켓은 {len(MEMBER_NAMES[basket])}종목, 문장은 {len(named)}종목'
                                 + f'(값 칸 없는 종목: {", ".join(bare)})')
        elif not ref and q.unit == '%' and q.value is not None and '바스켓' in s.body:
            for b in MEMBER_NAMES:
                v = ((agg or {}).get(b) or {}).get('basket_pct')
                if isinstance(v, (int, float)) and _printed_equal(q, v):
                    warn.append(s.line('바스켓 값 칸 없음', q) + f' — wa:{b}.basket_pct')


def _printed_equal(q, v):
    run = q.raw.lstrip('+-−–').rstrip('%').strip()
    if not re.fullmatch(r'\d+(?:\.\d+)?', run):
        return False
    dec = len(run.split('.')[1]) if '.' in run else 0
    return Decimal(repr(abs(v))).quantize(Decimal(1).scaleb(-dec), rounding=ROUND_HALF_UP) == Decimal(run)


_CLAIM_TAIL = r'(?:\s?2000)?(만|뿐)(?=[\s,.)이은을도]|$)'


def _claims(s, table, arx, agg, end, warn):
    body = s.body
    if DATE.search(body) or not agg:
        return                            # 날짜가 있는 문장은 그날의 주장이다 — 주간 방향으로 견주지 않는다
    names = sorted({a for v in table.values() for a in v}, key=len, reverse=True)
    rx = re.compile('(' + '|'.join(re.escape(a) for a in names) + ')' + _CLAIM_TAIL
                    + '|(' + '|'.join(re.escape(a) for a in names) + r')(?:은|는|이|가)?\s홀로'
                    + r'|유일하게\s(?:[가-힣]+\s)?(' + '|'.join(re.escape(a) for a in names) + ')')
    named = {_asset_of(table, m.group(0)) for m in arx.finditer(body)}
    for m in rx.finditer(body):
        word = m.group(1) or m.group(3) or m.group(4)
        asset = _asset_of(table, word)
        grp = _group_of(agg, asset)
        if grp is None:
            continue
        mine = _direction(agg, grp, asset)
        if not mine:
            continue
        cls = CLAIM_CLASS.get(grp)
        others = []
        for g2, c2 in CLAIM_CLASS.items():
            if c2 != cls:
                continue
            for a2 in (agg.get(g2) or {}):
                if a2 == asset or a2 in named or not isinstance(agg[g2].get(a2), dict):
                    continue
                d2 = _direction(agg, g2, a2)
                if d2 and (d2 > 0) == (mine > 0):
                    others.append(f'{_label(a2)} {_move_text(agg, g2, a2)}')
        if others:
            warn.append(f'집합 주장 [{s.zone}] 「{m.group(0).strip()}」 — 같은 묶음에서 같은 방향으로 움직인 자산: '
                        + ', '.join(others[:8]) + f' — {S.clip(" ".join(body.split()), 80)}')


def _group_of(agg, asset):
    if asset is None:
        return None
    return next((g for g in CLAIM_CLASS if isinstance((agg.get(g) or {}).get(asset), dict)), None)


def _direction(agg, g, asset):
    row = agg[g][asset]
    v = row.get('chg_bp') if g == 'yields' else row.get('pct')
    if not isinstance(v, (int, float)) or v == 0:
        return 0
    if g == 'fx':
        if asset not in FX_STRENGTH:
            return 0
        v = v * FX_STRENGTH[asset]
    return v


def _move_text(agg, g, asset):
    row = agg[g][asset]
    from us.period import precise_pct
    return f'{row["chg_bp"]:+.1f}bp' if g == 'yields' else f'{precise_pct(row, agg.get("key")):+.2f}%'


def _label(asset):
    from us.weekly_insight import LABEL
    return LABEL.get(asset, asset)


def _weekly_in_a_day(s, agg, end, warn):
    start = (agg or {}).get('start_date')
    if not start:
        return
    for q, ref in s.qs:
        if not ref or not re.fullmatch(r'wa:(?:[^.]+\.[^.]+\.(?:pct|chg_bp)|(?:memory|ai_infra)\.basket_pct)', ref):
            continue
        days = {iso_of(m, end) for m in DATE.finditer(s.body)}
        days = {d for d in days if d and start <= d <= end}
        if len(days) == 1 and not _WEEKLY_WORDS.search(s.body):
            warn.append(s.line('주간 값을 하루 문장에', q) + f' — {ref} 는 주간 값인데 문장의 날짜는 {next(iter(days))} 하나다')

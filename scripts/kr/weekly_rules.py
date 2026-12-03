"""KR 주간 정리 — 실제로 난 숫자 사고의 꼴만 막는 항목 규칙(2026-12-03, 숫자는 코드가 채운다 KR 주간 설계 v1.1).

서술 구역은 모두 warn 이다(칸 없는 숫자 자체는 막지 않는다). 막는 것은 둘:
- **A** 칸을 단 숫자가 칸 값과 다름 — `number_sources.violations` 의 「자료와 다름」·「표식 오류」·「칸 무효」 그대로(여기 없음).
- **K** 칸 없는 수급 연속 거래일 수(W44 「외국인 매수는 2거래일로 끝났다」 — 세션 원장으로 3, h1·본문·설명까지). 문장에 주체
  (외국인·기관·개인)와 매매 낱말이 있고 숫자가 아래 꼴 가운데 하나면 그 숫자에 `dv:streak(ks:flows.…)` 칸이 있어야 한다:
  K1 「N거래일 연속·째·내리」, K2 「(순)매수·매도(조사) … N거래일 이어·멈췄·멈춘·로 끝」(20자 안), K3 「N거래일 ((두–네 글자)을·를)
  순매수·순매도·팔았·샀·사들였」, K4 「N거래일 이어진 … 순매수·순매도」, K5 「N거래일 외국인·기관·개인 (의) (순)매수·매도」.
  빼는 것: 숫자 뒤 「만에·동안·합계·가운데·모두·사이·합산」 등, 지수 주어 절(「코스피는 … 7거래일 연속 하락을 멈췄고」 — 지수 연속은
  알림), 「다음 주에 볼 것」 구역(앞으로 볼 일). **h1·제목·설명(description·og:description)의 K 꼴**은 칸을 달 자리가 아니라서
  본문에 같은 값의 `dv:streak` 칸이 있어야 한다(W44 설명 「2거래일 외국인 매수」).
알림만(막지 않는다): 세션 업종 이상값(|x|>30), 거래대금 상위·업종 자료가 있는 날 수 < 세션 수(W37), 「받았다」 받은 몫 < 50%
(W47 「나눠 받았다」 46%), 집합 주장 문장(주체·섹터·업종 + 만·뿐·혼자·홀로·유일), 한글 수사 수급 연속, 지수 연속 거래일.
K 는 스위치(`numsrc.KR_WEEKLY_FILL_EFFECTIVE`) 뒤에만 막는다. 그 전에는 `would_block` 으로 세기만 한다.
설계: docs/superpowers/specs/2026-11-20-number-sources.md §20 「KR 주간」
"""
import re

from common import numsrc as S

INV = {'외국인': 'foreign', '기관': 'institution', '개인': 'individual'}
_INV = r'(?:외국인|기관|개인)'
TRADE = re.compile(r'(?:순매수|순매도|매수|매도|팔|샀|사들|사서|사는|산\s)')
_N = r'(?<![\d.,])(\d+)\s?거래일'
SHAPES = (
    ('K1', re.compile(_N + r'\s?(?:연속|째|내리)')),
    ('K2', re.compile(r'(?:순매수|순매도|매수|매도)(?:는|은|가|이|도)?\s[^,.]{0,20}?' + _N
                      + r'(?:\s?(?:이어|멈췄|멈춘)|로\s끝)')),
    ('K3', re.compile(_N + r'\s(?:[가-힣]{2,4}[을를]\s)?(?:순매수|순매도|팔았|샀|사들였)')),
    ('K4', re.compile(_N + r'\s?이어진\s[^,.]{0,14}?(?:순매수|순매도)')),
    ('K5', re.compile(_N + r'\s' + _INV + r'\s?(?:의\s)?(?:순매수|순매도|매수|매도)')),
)
# 숫자 뒤가 이것이면 연속이 아니다(「33거래일 만에」「2거래일 동안 1조원」「4거래일 합계」)
EXCLUDE_AFTER = re.compile(r'\s?(?:만에|동안|합계|만\s|만으로|가운데|모두|사이|합산)')
# 숫자 사이 쉼표는 절이 아니다(「7,619」)
_CLAUSE = re.compile(r'(?<!\d)[,，;]\s?|[,，;](?!\d)\s?|(?:고|며|지만|는데|면서)\s')
_INDEX_SUBJ = re.compile(r'(?:코스피|코스닥|지수)(?:는|은|가|이|도)\s')
_INDEX_MOVE = re.compile(r'(?:하락|상승)을?\s?(?:멈|이어|끝)')
_KO_STREAK = re.compile(r'(?:(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s?거래일|이틀|사흘|나흘|닷새|엿새)\s?(?:연속|째|내리)')
NEXT_WEEK = '다음 주에 볼 것'
# 집합 주장의 이름 — 주체와 WICS 섹터(kr_sector.json 열두 개 + 「금융」 — W44 「금융만」), 그 주 집계의 업종 이름
SECTORS = ('반도체', '2차전지', '자동차', '은행', '증권', '철강소재', '건설', '헬스케어', '소프트웨어', '조선', '방산', '로봇',
           '금융')
DATE = re.compile(r'(?:(\d{4})-(\d{2})-(\d{2})|(?:(\d{4})년\s?)?(\d{1,2})월\s?(\d{1,2})일)')


class Sent:
    def __init__(self, zone, text, a, e, qs, head):
        self.zone, self.text, self.a, self.e, self.qs, self.head = zone, text, a, e, qs, head

    @property
    def body(self):
        return self.text[self.a:self.e]

    def line(self, kind, raw):
        return f'{kind} [{self.zone}] {raw} — {S.clip(" ".join(self.body.split()), 80)}'


def _ref_of(b, q):
    names = {n.attrs.get('data-ref') for st in S.markers_over(b, q) for n in st if 'data-ref' in n.attrs}
    if len(names) != 1:
        return None
    return S.unescape(next(iter(names))).split('|')[0].strip()


def sentences(c):
    """분류기의 블록 → 문장. 연구 요약 블록(`data-research-summary`)·exempt 구역은 뺀다. h1 은 머리(`head='h1'`)."""
    from us import number_audit as N
    from us import zones as Z
    titles = {id(n): t or '' for n, t, _ in N._sections(c.doc)}
    for b, qs in c.per_block:
        st = b.segs[0].stack if b.segs else []
        if any('data-research-summary' in n.attrs for n in st):
            continue
        sec = next((n for n in st if n.tag == 'section'), None)
        zone, mode = Z.zone_of(c.zones, titles.get(id(sec), '') if sec is not None else '')
        if mode == 'exempt':
            continue
        head = 'h1' if any(n.tag == 'h1' for n in st) else ''
        for a, e in S.sentences(b.text):
            yield Sent(zone, b.text, a, e, [(q, _ref_of(b, q)) for q in qs if a <= q.start < e and not q.code], head)


def _clause(s, pos):
    cuts = [0] + [m.end() for m in _CLAUSE.finditer(s) if m.end() <= pos]
    nxt = [m.start() for m in _CLAUSE.finditer(s) if m.start() > pos]
    return s[cuts[-1]:(nxt[0] if nxt else len(s))]


def k_hits(body):
    """문장 → [(꼴, 숫자 위치(문장 안), N, 맞은 글)] — 숫자 자리마다 하나. 지수 주어 절은 뺀다(지수 연속은 `index_streaks`)."""
    if not re.search(_INV, body) or not TRADE.search(body):
        return []
    out, seen = [], set()
    for name, rx in SHAPES:
        for m in rx.finditer(body):
            pos = m.start(1)
            if pos in seen:
                continue
            after = body[body.find('거래일', pos) + 3:]
            if EXCLUDE_AFTER.match(after):
                continue
            if _index_clause(body, pos):
                continue
            seen.add(pos)
            out.append((name, pos, int(m.group(1)), m.group(0)))
    return sorted(out, key=lambda h: h[1])


def _index_clause(body, pos):
    cl = _clause(body, pos)
    return not re.search(_INV, cl) and bool(_INDEX_SUBJ.search(cl) or _INDEX_MOVE.search(cl))


def index_streaks(body):
    """지수 주어 절의 「N거래일 연속·째·내리」 → [(숫자 위치, N, 글)] — 알림만(지수 연속은 사고가 없었다)."""
    out = []
    for m in re.finditer(_N + r'\s?(?:연속|째|내리)', body):
        if _index_clause(body, m.start(1)):
            out.append((m.start(1), int(m.group(1)), m.group(0)))
    return out


# ── 규칙 ────────────────────────────────────────────────────────────────

def check(c, book):
    """→ {'block': [K 위반 줄], 'warn': [알림 줄], 'k': [K 꼴 전부(측정용)]}. 막을지는 부르는 쪽(스위치)이 정한다."""
    block, warn, hits = [], [], []
    streak_vals = _body_streak_values(c, book)
    for s in sentences(c):
        if s.zone == NEXT_WEEK:
            continue
        _k_rule(s, streak_vals, block, hits)
        _ko_and_index(s, warn)
        _claims(s, book, warn)
        _received(s, book, warn)
    for where, text in c.doc.extra:
        if where not in ('title', 'meta'):
            continue
        text = S.norm(text)
        for a, e in S.sentences(text):
            s = Sent('(제목·설명)', text, a, e, [], where)
            _k_rule(s, streak_vals, block, hits)
    warn += _agg_alerts(book)
    return {'block': block, 'warn': warn, 'k': hits}


def _body_streak_values(c, book):
    """본문(머리 밖이든 h1 이든)의 `dv:streak(ks:flows…)` 칸이 푼 값들 — 제목·설명·h1 의 K 가 견줄 것."""
    from us.facts import Miss
    vals = set()
    for n in c.doc.nodes:
        ref = S.unescape(n.attrs.get('data-ref') or '').split('|')[0].strip()
        if ref.startswith('dv:streak(ks:flows.'):
            try:
                vals.add(int(book.resolve(ref).value))
            except Miss:
                pass
    return vals


def _k_rule(s, streak_vals, block, hits):
    body = s.body
    for name, pos, n, raw in k_hits(body):
        hits.append({'where': s.head or 'body', 'zone': s.zone, 'shape': name, 'n': n, 'text': raw,
                     'sentence': ' '.join(body.split())})
        if s.head:
            if n not in streak_vals:
                kind = '제목·설명' if s.head in ('title', 'meta') else 'h1'
                block.append(s.line(f'칸 없는 수급 연속 거래일({kind})', f'{n}거래일')
                             + f' — 본문에 값이 {n} 인 dv:streak(ks:flows.…) 칸이 있어야 한다')
            continue
        q, ref = next(((q, r) for q, r in s.qs if q.start == s.a + pos), (None, None))
        if ref and ref.startswith('dv:streak(ks:flows.'):
            continue                      # 값은 A(칸 대조)가 본다
        block.append(s.line('칸 없는 수급 연속 거래일', q.raw if q is not None else f'{n}거래일')
                     + ' — 수급 연속은 dv:streak(ks:flows.<시장>.<주체>,buy|sell,D) 칸으로')


def _ko_and_index(s, warn):
    body = s.body
    if re.search(_INV, body) and TRADE.search(body):
        for m in _KO_STREAK.finditer(body):
            warn.append(s.line('수급 연속 거래일(한글 수사)', m.group(0)))
    for pos, n, raw in index_streaks(body):
        ref = next((r for q, r in s.qs if q.start == s.a + pos), None)
        if not (ref and ref.startswith('dv:streak(kl:')):
            warn.append(s.line('지수 연속 거래일', raw) + ' — 칸은 dv:streak(kl:<지수>,up|down,D)')


def _claims(s, book, warn):
    names = set(INV) | set(SECTORS) | set(((book.agg() or {}).get('industry') or {}))
    alt = '|'.join(re.escape(x) for x in sorted(names, key=len, reverse=True))
    rx = re.compile(r'(' + alt + r')(?:\([^)]*\))?(?:만|뿐)(?=[\s,.)이은을도]|$)(?!이\s?아니)'
                    + r'|(' + alt + r')(?:은|는|이|가)?\s(?:혼자|홀로)(?!가\s?아니)'
                    + r'|유일하게\s(?:[가-힣]+\s)?(' + alt + ')')
    for m in rx.finditer(s.body):
        warn.append(s.line('집합 주장', m.group(0).strip()) + ' — 같은 묶음의 다른 이름도 그랬는지 자료로 확인')


# 받았다고 말하는 동사(「받은 몫은 절반에 못 미쳤다」·「다음 날 다시 받은 값」은 아니다)
_RECV = re.compile(r'받았|받아|받고|받으며')
# 날짜 없는 문장을 주간 합으로 잴 때 — 그 문장이 기간 합을 말하는 표지(「표의 4거래일 동안」). 없으면 그날 문장이라 건너뛴다
_PERIOD = re.compile(r'표의|한 주|이번 주|주간|\d+거래일\s?(?:동안|합계|만으로)')
_SELL = re.compile(r'(' + _INV + r')(?:은|는|이|가)?\s(?:[^,.]{0,20}?)(?:판|팔|순매도)')


def _received(s, book, warn):
    """「(나눠) 받았다」 — 판 주체의 순매도 가운데 받은 주체들의 순매수 몫이 절반 미만이면 알림(W47 46%). 날짜 없는 문장은
    주간 집계(확정치 합), 주 안 날짜 하나뿐인 문장은 그날 세션 값으로 잰다. 판 주체를 못 찾거나 값을 모르면 건너뛴다."""
    body = s.body
    if not _RECV.search(body):
        return
    sm = _SELL.search(body)
    if not sm:
        return
    seller = INV[sm.group(1)]
    takers = [INV[m.group(0)] for m in re.finditer(_INV, body[sm.end():]) if INV[m.group(0)] != seller]
    takers = list(dict.fromkeys(takers))
    if not takers:
        return
    mk = 'KOSDAQ' if '코스닥' in body else 'KOSPI'
    days = {d for d in (_iso(m, book.date) for m in DATE.finditer(body)) if d}
    agg = book.agg() or {}
    if not days:
        if not _PERIOD.search(body):
            return
        vals = (agg.get('flows') or {}).get(mk) or {}
        get = vals.get
        where = '확정치 합'
    elif len(days) == 1:
        d = next(iter(days))
        if not (agg.get('start_date') or '') <= d <= (book.date or ''):
            return

        def get(side):
            return book.flow(mk, side, d)[0]
        where = d
    else:
        return
    sold = get(seller)
    if not isinstance(sold, (int, float)) or sold >= 0:
        return
    got = [get(t) for t in takers]
    if any(not isinstance(v, (int, float)) for v in got):
        return
    share = sum(max(0.0, v) for v in got) / abs(sold)
    if share < 0.5:
        warn.append(s.line('받은 몫 절반 미만', '받') + f' — {mk} {where}: {sm.group(1)} 순매도 {sold:,.0f}억원 중 '
                    f'받은 몫 {share * 100:.0f}%')


def _iso(m, end):
    from us.weekly_rules import iso_of
    return iso_of(m, end) if end else None


def _agg_alerts(book):
    out = []
    for d, n, v in book.industry_outliers():
        out.append(f'세션 업종 이상값 {d} {n} {v:+.2f}% — 그 업종의 ka:industry 칸은 무효다(평균에 이상값이 들었다)')
    ss = book.sessions()
    n = len(ss)
    for fld, label in (('top_value', '거래대금 상위'), ('industry', '업종')):
        have = sum(1 for v in ss.values() if isinstance(v, dict) and v.get(fld))
        if n and have < n:
            out.append(f'{label} 자료가 있는 날 {have}/{n} — 「주간」 합계·평균은 {have}일치다')
    return out

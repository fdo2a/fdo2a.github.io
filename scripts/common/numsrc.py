"""모든 숫자 발행 전 확인 — 숫자열·수량 문법, 칸 분류, 수정 이력 (2026-11-20, US 루틴 1차).

글에 보이는 숫자 하나하나가 어디서 왔는지 **배타 칸 하나**에 넣는다:
  T 표 대조(기존 check_numbers 가 실제로 맞춰 본 노드) · R 자료 칸(`data-ref`) · A 기사 숫자 목록(`data-src=news`)
  · G 텔레그램 원글 숫자 목록(`data-tg`) · W 검색 발췌(`data-src=web:<id>`) · X 세지 않은 숫자(날짜·이름·`data-nx=enum`·구역)
  · U 확인 불가(나머지 전부 — 모르면 U 다).
세는 단위는 **숫자열**(보이는 글의 `\\d[\\d,]*(\\.\\d+)?` 최대 일치, 앞 0 생략 소수 `.5` 포함), 값·판정 단위는 **수량**
(부호·숫자열·배율 사슬·단위). 숫자열은 정확히 한 수량에 속한다 — 두 층 모두 칸 합 == 총수(어긋나면 InvariantError).

보고서별 부분(칸 풀이기 `us.facts`, 표 대조 노드 = `us.number_audit` 의 trace)은 밖에서 넣는다.
설계: docs/superpowers/specs/2026-11-20-number-sources.md
"""
import hashlib
import html as _html
import json
import os
import re
from dataclasses import dataclass, field

EFFECTIVE = '2026-11-23'          # 첫 검사 발행일(US 11/23 거래일 글). 그 전 글은 not_run(설계 §7.1)
# 「숫자는 코드가 채운다」 1차(2026-11-27, US 일간만)를 켜는 날 — 이날 글부터 채우기(fill_numbers)가 칸을 다시 쓰고
# 숫자 출처 검사가 위반을 내며(막는다), 한글 개수를 수량으로 센다. 2026-11-28 사용자 「그 셋을 켜」 — US 11/30 거래일
# 글부터, block 구역은 config/number_fill.json(섹터 기간별 수익률·FX·원자재). 그 전 글은 지금 판정 그대로(정정기 재검사 포함).
FILL_EFFECTIVE = '2026-11-30'
# KR 마감브리프의 같은 스위치(2026-11-27 KR 1차) — US 와 따로 켠다. 끈 채 main 에 올리고, 작성자가 block 구역에 칸을 다는
# 비율을 실제 기록으로 잰 뒤 켠다(켜기 전 사용자에게 알린다). 그 전 KR 글은 숫자 출처 검사가 세기만 한다(막지 않는다).
KR_FILL_EFFECTIVE = '2099-12-31'
# US 뉴스·산업 글의 같은 스위치(2026-11-29 「숫자는 코드가 채운다」 3번째 보고서) — 산업 세 섹션(메모리/DRAM·AI 인프라·MLCC)
# 시세의 채우기·막기, 팩터 분해 칸(`price_context.factor_decomposition`)·시세 표 대조는 이날 글부터. 끈 채 올린다.
# 켜는 일은 한 커밋에 셋 — 이 날짜, config/prepub_gates.json us-news 의 check_number_sources `required: true`,
# US 뉴스 루틴의 채우기 단계(`fill_numbers.py --market us-news`). 켜기 전에 사용자에게 알린다.
NEWS_FILL_EFFECTIVE = '2099-12-31'
# US 주간 인사이트의 같은 스위치(2026-12-01 「숫자는 코드가 채운다」 US 주간 — 날짜는 집계 end_date). 끈 채 올린다.
# 켜는 커밋에 함께: 이 날짜, 작성자 지시문(period-report-writer 의 칸 쓰는 법), WEEKLY_ORCHESTRATOR STEP 4 의 「막지 않는다」 풀기.
WEEKLY_FILL_EFFECTIVE = '2099-12-31'
# KR 주간 정리의 같은 스위치(2026-12-03 「숫자는 코드가 채운다」 KR 주간 — 날짜는 집계 end_date). 끈 채 올린다.
# 켜는 커밋에 함께: 이 날짜, 작성자 지시문(period-report-writer KR 절의 칸 쓰는 법), WEEKLY_ORCHESTRATOR STEP 5 의 「막지 않는다」 풀기.
# 집계↔지수 원장 주간 등락 검산(check_period --market kr)은 이 스위치와 무관하게 지금부터 막는다.
KR_WEEKLY_FILL_EFFECTIVE = '2099-12-31'
FILL_SWITCH = {'us': 'FILL_EFFECTIVE', 'kr': 'KR_FILL_EFFECTIVE', 'us-news': 'NEWS_FILL_EFFECTIVE',
               'us-weekly': 'WEEKLY_FILL_EFFECTIVE', 'kr-weekly': 'KR_WEEKLY_FILL_EFFECTIVE'}


def fill_effective(market):
    """그 시장의 막는 판 적용일 — 스위치가 없는 시장은 None(막는 판 없음)."""
    name = FILL_SWITCH.get(market)
    return globals()[name] if name else None


FORMAT = 'numsrc/1'

CLASSES = ('table', 'data', 'level', 'article', 'telegram', 'web', 'excluded', 'unknown')
CLASS_KO = {'table': '자료로 확인', 'data': '자료로 확인', 'level': '어림선', 'article': '기사와 일치', 'telegram': '텔레그램 글과 일치',
            'web': '검색 발췌와 일치', 'excluded': '세지 않은 숫자', 'unknown': '확인 불가'}
# U 의 이유(닫힌 분류 — 설계 §7.1). 기록·알림은 이 이름만 싣는다
U_REASONS = ('표식 없음', '표식 오류', '자료와 다름', '칸 없음', '칸 무효', '기사 목록에 없음', '목록 없음', '발췌에 없음',
             '코드 블록(표식 없음)', '선언 무효')
UNKNOWN_LIST, UNKNOWN_LEN = 60, 80
UNKNOWN_ALL_LEN = 300                # `unknown_all` 문장 글자 상한(개수 상한은 없다 — 2026-11-27 설계 v3 §H)
COMMON_MAX = 31                   # 단위 없는 31 이하 정수 — 「흔한 수」로 따로 센다


class InvariantError(Exception):
    """칸 합이 총수와 다르다 — 검사기 결함이다(exit 2, 통과로 치지 않는다)."""


class InputError(Exception):
    """입력으로 판정할 수 없다(exit 2)."""


# ── 보는 글 ─────────────────────────────────────────────────────────────

# 전각 → 반각(글자 수 같음, us.number_audit._WIDE 와 같은 표)
_WIDE = str.maketrans({**{chr(0xFF10 + i): str(i) for i in range(10)},
                       '．': '.', '，': ',', '％': '%', '＋': '+', '－': '-', '＄': '$'})


def norm(text):
    return (text or '').translate(_WIDE)


# ── 숫자열 ──────────────────────────────────────────────────────────────

# 앞 0 생략 소수는 공백·괄호·부호·$·문두 뒤에서만(us/number_audit.py:40-43 의 규칙 그대로 — 「했다.5%」의 5% 는 5%)
_LEAD = r'(?:(?<=[\s(\[~+\-−－–$])|^)'
RUN = re.compile(r'\d(?:[\d,]*\d)?(?:\.\d+)?|' + _LEAD + r'\.\d+')


def runs(text):
    """[(start, end)] — 보이는 글의 숫자열 전부."""
    return [(m.start(), m.end()) for m in RUN.finditer(norm(text))]


def run_value(s):
    """「1,234.5」→ 1234.5. 천 단위 구분이 아닌 쉼표(「3,4」)는 None(값을 정할 수 없다)."""
    if ',' in s and not re.fullmatch(r'\d{1,3}(?:,\d{3})+(?:\.\d+)?', s):
        return None
    try:
        return float(s.replace(',', ''))
    except ValueError:
        return None


# ── 수량 ────────────────────────────────────────────────────────────────

_SCALE_KO = {'조': 1e12, '억': 1e8, '만': 1e4, '천': 1e3}
_SCALE_EN = {'K': 1e3, 'M': 1e6, 'B': 1e9}
# 배율 한 조각: 천만·백만·천억 같은 합성까지. 뒤 조각은 앞보다 작아야 이어진다
_KO_SCALE = r'(?:[천백](?:조|억|만)|조|억|만|천)'
# 단위 — 닫힌 목록(긴 것부터). 세는 말은 선언(enum)·기사 대조의 「개수」 갈래
UNITS = ('%포인트', '%p', '%', 'bp', '포인트', '거래일', '개월', '배럴', '달러', '유로', '파운드', '위안', '온스',
         '엔', '원', '배', '건', '개', '종', '가지', '곳', '명', '차례', '회', '번', '석', '위', '년', '주', '일', '분기',
         '시간', '분', '초', '월', '시', '세', '선', '대', '층', '호', 'p')
COUNT_WORDS = frozenset({'종', '개', '가지', '곳', '명', '건', '차례'})     # enum 선언이 받는 세는 말(설계 §6)
_UNIT_ALIAS = {'%포인트': '%p', '포인트': 'p'}
_UNIT_RE = re.compile(r'(\s?)(' + '|'.join(re.escape(u) for u in UNITS) + r')(?![A-Za-z])')
_SIGN = '+-−－–'
_RANGE = re.compile(r'\s?(?:[~\-–]|에서)\s?')


@dataclass
class Q:
    """수량 하나 — 위치는 그 블록의 보는 글 기준."""
    start: int
    end: int
    runs: list
    raw: str
    value: object          # float | None(값을 정할 수 없음)
    quantum: float         # 인쇄된 마지막 자리 1단위의 절대 크기(배율 포함)
    sign: str              # '' | '+' | '-'
    unit: str              # 정규화한 단위('' = 없음), '$' 앞붙임은 '달러'
    scale: float = 1.0
    unit_inherited: bool = False
    lead_dot: bool = False
    code: str = ''         # X-코드 갈래(date·time·term·id) — 비면 값 수량
    sig: int = 0           # 유효숫자 수(어림선 |lvl 판정)
    korean: bool = False   # 한글로 쓴 개수(「여덟이」「세 업종」) — 숫자열이 없다(runs == [])

    def printed(self):
        return self.raw


def _decimals(s):
    return len(s.split('.')[1]) if '.' in s else 0


def _sig_digits(s):
    d = s.replace(',', '').replace('.', '').lstrip('0')
    return len(d.rstrip('0')) if d else 0


def quantities(text, terms=(), periods=False, before=None):
    """보이는 글 → [Q]. 숫자열마다 정확히 한 수량. terms = 고정 이름(「10년물」「S&P 500」) — 그 안 숫자열은 X-코드.
    before = 이 글 바로 앞의 보이는 글(채우기가 칸 안 글자만 읽을 때 넘긴다 — 「날이 」 뒤 「12일」은 날수)."""
    t = norm(text)
    rs = runs(t)
    taken = [False] * len(rs)
    out = []
    # X-코드 먼저 — 고정 이름·날짜·시각·식별자. 숫자열 단위로 덮는다
    spans = _code_spans(t, terms, periods, before)
    for kind, s, e in spans:
        idx = [i for i, (a, b) in enumerate(rs) if not taken[i] and a >= s and b <= e]
        if not idx:
            continue
        for i in idx:
            taken[i] = True
        out.append(Q(s, e, [rs[i] for i in idx], t[s:e], None, 0.0, '', '', code=kind))
    i = 0
    while i < len(rs):
        if taken[i]:
            i += 1
            continue
        a, b = rs[i]
        comps = [(a, b)]
        num = t[a:b]
        val = run_value(num) if not num.startswith('.') else float('0' + num)
        lead = num.startswith('.')
        pos = b
        scale_last = 1.0
        total = None if val is None else 0.0
        # 배율 사슬: 숫자열 + 한국어 배율, 다음 숫자열이 더 작은 배율로 이어지면 같은 수량
        m = re.match(_KO_SCALE, t[pos:])
        if m:
            sc = _ko_scale(m.group(0))
            scale_last = sc
            if total is not None:
                total += val * sc
            pos += m.end()
            j = i + 1
            while j < len(rs) and not taken[j]:
                gap = t[pos:rs[j][0]]
                if gap not in ('', ' '):
                    break
                m2 = re.match(_KO_SCALE, t[rs[j][1]:])
                nxt = run_value(t[rs[j][0]:rs[j][1]])
                if not m2 or _ko_scale(m2.group(0)) >= scale_last:
                    # 「2억8200」처럼 배율 없는 꼬리 — 같은 수량(마지막 조각 배율 1)
                    # 「80만 3000원」 — 꼬리는 앞 배율보다 작은 정수일 때만
                    if (not m2 and nxt is not None and '.' not in t[rs[j][0]:rs[j][1]]
                            and nxt < scale_last and (gap == '' or nxt >= 100)):
                        comps.append(rs[j])
                        if total is not None:
                            total += nxt
                        scale_last = 1.0
                        pos = rs[j][1]
                        j += 1
                    break
                sc2 = _ko_scale(m2.group(0))
                comps.append(rs[j])
                if total is not None and nxt is not None:
                    total += nxt * sc2
                else:
                    total = None
                scale_last = sc2
                num = t[rs[j][0]:rs[j][1]]
                pos = rs[j][1] + m2.end()
                j += 1
            i = j - 1
        else:
            m = re.match(r'([KMB])(?![A-Za-z])', t[pos:])
            if m:
                scale_last = _SCALE_EN[m.group(1)]
                total = None if val is None else val * scale_last
                pos += m.end()
            else:
                total = val
        quantum = 10 ** -_decimals(num) * scale_last
        # 부호 — 바로 앞 글자, 그 앞이 숫자·글자가 아닐 때만(「3-6개월」은 범위)
        st, sign = a, ''
        if a > 0 and t[a - 1] in _SIGN and _sign_ok(t, a - 1):
            sign = '+' if t[a - 1] == '+' else '-'
            st = a - 1
        dollar = False
        if st > 0 and t[st - 1] == '$':
            dollar, st = True, st - 1
            if st > 0 and t[st - 1] in _SIGN and _sign_ok(t, st - 1) and not sign:
                sign = '+' if t[st - 1] == '+' else '-'
                st -= 1
        unit = ''
        mu = _UNIT_RE.match(t, pos)
        if mu and not (mu.group(2) == 'p' and dollar):
            unit = _UNIT_ALIAS.get(mu.group(2), mu.group(2))
            pos = mu.end()
        if dollar and not unit:
            unit = '달러'
        if total is not None and sign == '-':
            total = -total
        q = Q(st, pos, comps, t[st:pos], total, quantum, sign, unit, scale_last, lead_dot=lead,
              sig=_sig_digits(''.join(t[x:y] for x, y in comps)))
        out.append(q)
        i += 1
    out.sort(key=lambda q: q.start)
    # 범위 「3~6개월」: 앞 수량은 뒤 수량의 단위를 함께 쓴다
    for k in range(len(out) - 1):
        p, n = out[k], out[k + 1]
        if p.code or n.code or p.unit or not n.unit:
            continue
        if _RANGE.fullmatch(t[p.end:n.start] or 'x'):
            p.unit, p.unit_inherited = n.unit, True
    return out


# ── 한글로 쓴 개수(2026-11-27 설계 「숫자는 코드가 채운다」 §4) ─────────────────────────────
# 숫자열(RUN)은 바꾸지 않는다 — 이 수량은 숫자열이 없어 숫자열 칸 합·재집계 불변식에 들지 않는다.
# 둘…아홉은 낱말만으로 수량이다: 앞이 한글이 아니고, 뒤가 끝·한글 아닌 글자·닫힌 조사·세는 말일 때(넷플릭스·둘러싼은 아님).
# 한·두·세·네·열은 뒤에 세는 말이 올 때만(빈칸 하나 허용). 「둘째」 같은 차례는 수량이 아니다.
KO_STANDALONE = {'둘': 2, '셋': 3, '넷': 4, '다섯': 5, '여섯': 6, '일곱': 7, '여덟': 8, '아홉': 9}
KO_DETERMINER = {'한': 1, '두': 2, '세': 3, '네': 4, '열': 10}
KO_COUNTERS = ('거래일', '종목', '업종', '섹터', '가지', '개', '곳', '건')
_KO_PARTICLE = r'(?:이었다|이지만|이며|이고|이다|였다|다|에서|으로|이나|이|가|은|는|을|를|도|만|에|의|과|와|로|뿐|씩)'
# 세는 말 뒤에는 조사가 붙을 수 있다(「세 업종이」「다섯 곳에서」) — 그 뒤가 한글이 아니어야 한다(「개월」「거래일째」는 아님)
_KO_COUNTER_RX = r'(\s?)(' + '|'.join(KO_COUNTERS) + r')(?=' + _KO_PARTICLE + r'?(?![가-힣]))'
_KO_WORD = re.compile(r'(?<![가-힣])(' + '|'.join(sorted(KO_STANDALONE, key=len, reverse=True)) + r'|'
                      + '|'.join(KO_DETERMINER) + r')(?=' + _KO_COUNTER_RX + r'|' + _KO_PARTICLE + r'?(?![가-힣]))')
_KO_COUNTER = re.compile(_KO_COUNTER_RX)
# 칸 글자를 한글로 찍을 때(1-20): 홀로 쓰는 꼴(「여덟이」)과 세는 말 앞 꼴(「세 업종」)
KO_PRINT_STANDALONE = ('', '하나', '둘', '셋', '넷', '다섯', '여섯', '일곱', '여덟', '아홉', '열', '열하나', '열둘', '열셋',
                       '열넷', '열다섯', '열여섯', '열일곱', '열여덟', '열아홉', '스물')
KO_PRINT_DETERMINER = ('', '한', '두', '세', '네', '다섯', '여섯', '일곱', '여덟', '아홉', '열', '열한', '열두', '열세',
                       '열네', '열다섯', '열여섯', '열일곱', '열여덟', '열아홉', '스무')


def korean_quantities(text):
    """보이는 글 → 한글 개수 수량 [Q](runs == []). 값 수량으로 다른 수량과 같은 다섯 갈래를 탄다."""
    t = norm(text)
    out = []
    for m in _KO_WORD.finditer(t):
        word = m.group(1)
        mc = _KO_COUNTER.match(t, m.end())
        if word in KO_DETERMINER and not mc:
            continue
        value = KO_STANDALONE.get(word) or KO_DETERMINER.get(word)
        end, unit = m.end(), ''
        if mc:
            end, unit = mc.end(), mc.group(2)
        out.append(Q(m.start(), end, [], t[m.start():end], float(value), 1.0, '', unit, korean=True, sig=1))
    return out


def korean_print(value, determiner):
    """1-20 정수 → 한글 수사(세는 말 앞이면 「한·두·세」 꼴). 범위 밖이면 None."""
    if not isinstance(value, (int, float)) or value != int(value) or not 1 <= value <= 20:
        return None
    return (KO_PRINT_DETERMINER if determiner else KO_PRINT_STANDALONE)[int(value)]


def _sign_ok(t, i):
    """t[i] 의 부호 글자가 부호인가 — `us/number_audit._TOK` 와 같은 경계: 앞이 ASCII 글자·숫자·밑줄이거나 「숫자.」「숫자,」
    이면 부호가 아니다(「3-6개월」은 범위). **한글 뒤는 부호다**(「나스닥-0.42%」 — 화면은 음수다)."""
    if i == 0:
        return True
    p = t[i - 1]
    if p.isascii() and (p.isalnum() or p == '_'):
        return False
    return not (p in '.,' and i >= 2 and t[i - 2].isdigit())


def _ko_scale(word):
    if len(word) == 2:
        return {'천': 1e3, '백': 1e2}[word[0]] * _SCALE_KO[word[1]]
    return _SCALE_KO[word]


# 날짜·시각·분기·회계연도 — 코드가 아는 문법(X-코드, 설계 §6)
_CODE = (
    ('date', re.compile(r'\d{4}-\d{2}-\d{2}')),
    ('date', re.compile(r'\d{4}년\s?\d{1,2}월\s?\d{1,2}일')),
    ('date', re.compile(r'\d{4}년\s?\d{1,2}월')),
    ('date', re.compile(r'\d{1,2}월\s?\d{1,2}일')),
    ('date', re.compile(r'\d{1,2}/\d{1,2}(?=[\s~·,)(]|$)')),
    ('date', re.compile(r'(?:19|20)\d{2}년(?:\s?\d분기|\s?[상하]반기)?')),
    ('date', re.compile(r'(?<!\d)\d{2}년\s?\d분기')),
    ('date', re.compile(r'(?<![\d.])\d분기')),
    ('date', re.compile(r'(?<![\d.])(?:[1-4]Q|Q[1-4])(?:\s?(?:19|20)?\d{2})?(?![A-Za-z\d])')),
    ('date', re.compile(r'FY\s?(?:19|20)?\d{2}')),
    ('date', re.compile(r'(?<![\d.,])\d{1,2}월(?!\s?\d{1,2}일)')),
    ('date', re.compile(r'(?<![\d.,])(?:[12]?\d|3[01])일(?!\s?(?:연속|째|간|동안|만에|이상|이내|거래일))')),
    ('time', re.compile(r'(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)')),
    ('time', re.compile(r'(?:오전|오후|새벽|밤|저녁|아침)\s?\d{1,2}시(?:\s?\d{1,2}분)?(?:\s?\d{1,2}초)?')),
    ('time', re.compile(r'(?<![\d.])\d{1,2}시\s?\d{1,2}분')),
    ('time', re.compile(r'(?<![\d.])\d{1,2}시(?=\s?(?:\d|[(]|ET|KST|GMT|기준|현재|무렵|께|쯤|에|부터|까지))')),
)
# 식별자 — 영문자에 붙은 숫자열(「CLF27」「912810UZ9」「H100」「Q3」). 배율 K·M·B 와 단위 p·x·bp 는 값이다
_ID = re.compile(r'(?<![A-Za-z\d])(?:[A-Za-z]+[\d][\dA-Za-z\-]*|[\d]+[A-Za-z][\dA-Za-z\-]*)(?![A-Za-z\d])')
_VALUE_SUFFIX = re.compile(r'^[\d.,]+(?:[KMBx]|bp|p|bps)$')


# 기간 이름(「1주 전」「3개월 상대수익률」「최근 2년」「20거래일 전」) — 세지 않는 숫자 ④(2026-11-27 「숫자는 코드가 채운다」
# §4). 막는 판에서만 켠다(끈 판의 집계는 그대로). 「8거래일째」「504거래일」처럼 센 값은 기간 이름이 아니다
# 「3주째」「3주 연속」「5개월 만에」는 센 값이라 기간 이름이 아니다
# 11/28 기간·방법 설명 넓힘(11/27 글 실제 17건): 「(504거래일)」 창 길이를 괄호로 푼 것 · 「최근/직전/지난 60거래일」 ·
# 「5거래일로는」 · 「첫 30분」 · 「4분의 1」(분수 설명, 두 숫자열 모두). 「9거래일째」「3거래일 연속」은 여전히 센 값
_PERIOD = re.compile(r'(?<![\d.,])(?:\d{1,2}\s?(?:주|개월|년)(?![가-힣]*물)(?!\s?(?:째|연속|만에|만의|만이))'
                     r'|\d{1,3}\s?거래일(?=\s?(?:전|동안|사이|간|로는|로(?![가-힣])))'
                     r'|(?<=\()\d{1,3}\s?거래일(?=\))'
                     r'|(?<=최근 |직전 |지난 )\d{1,3}\s?거래일(?!\s?(?:째|연속))'
                     r'|(?<=첫 )\d{1,3}\s?분(?!기|의)'
                     r'|\d{1,2}분의\s?\d{1,2}(?![\d.,]))')


# 「이보다 낮았던 날이 12일뿐」(11/27 글, 칸 `…plain.days` = 12) — 「날이 N일」은 날수(값 수량, 단위 일)이지 날짜가 아니다.
# 막는 판(검사 periods=True, 채우기 before=…)에서만 — 끈 판 집계는 그대로 날짜로 센다
# 「날은」은 작성자 지시문의 예시 꼴(「이보다 높았던 날은 20일뿐」) — 같은 날수다(설계 3회차 범위 밖 제안, 받음)
_DAY_COUNT_LEAD = re.compile(r'날[이은]\s?$')
_BARE_DAY = re.compile(r'\d{1,2}일')


def _code_spans(t, terms, periods=False, before=None):
    out = []
    days = periods or before is not None
    lead = norm(before) if before else ''
    for term in sorted({x for x in terms if x}, key=len, reverse=True):
        for m in re.finditer(re.escape(norm(term)), t):
            out.append(('term', m.start(), m.end()))
    for kind, rx in _CODE:
        for m in rx.finditer(t):
            if days and kind == 'date' and _BARE_DAY.fullmatch(m.group(0)) and \
                    _DAY_COUNT_LEAD.search(lead + t[:m.start()]):
                continue
            out.append((kind, m.start(), m.end()))
    if periods:
        for m in _PERIOD.finditer(t):
            out.append(('period', m.start(), m.end()))
    for m in _ID.finditer(t):
        w = m.group(0)
        if _VALUE_SUFFIX.match(w) or not re.search(r'\d', w):
            continue
        out.append(('id', m.start(), m.end()))
    # 겹치면 앞선(긴 고정 이름 → 날짜 → 식별자 순으로 넣은) 것이 이긴다
    chosen = []
    for kind, s, e in out:
        if any(s < b and a < e for _, a, b in chosen):
            continue
        chosen.append((kind, s, e))
    return sorted(chosen, key=lambda x: x[1])


# ── 블록 ────────────────────────────────────────────────────────────────

@dataclass
class Seg:
    start: int
    end: int
    stack: list
    kind: object


@dataclass
class Block:
    text: str
    segs: list
    where: str = ''                  # 'body' | 'title' | 'meta'

    def stack_at(self, i):
        for s in self.segs:
            if s.start <= i < s.end:
                return s.stack
        return []

    def segs_in(self, a, b):
        return [s for s in self.segs if s.start < b and a < s.end]


def blocks_of(stream):
    """us.number_audit._Stream.stream → [Block]. None 은 블록 경계, 그 밖은 (글, 조상, 갈래)."""
    out, cur, segs = [], [], []
    pos = 0

    def flush():
        nonlocal cur, segs, pos
        if cur:
            out.append(Block(''.join(cur), segs, 'body'))
        cur, segs, pos = [], [], 0

    for idx, item in enumerate(stream):
        if item is None:
            flush()
            continue
        data, stack, kind = item
        data = norm(data)
        segs.append(Seg(pos, pos + len(data), stack, (idx, kind)))
        cur.append(data)
        pos += len(data)
    flush()
    return out


# ── 표식 ────────────────────────────────────────────────────────────────

MARK_ATTRS = ('data-ref', 'data-src', 'data-nx')


def is_marker(n):
    return n.tag == 'span' and any(a in n.attrs for a in MARK_ATTRS)


def markers_over(block, q):
    """수량이 놓인 글자들의 표식 집합들 — 글자마다 (표식 노드들). 경계 판정용."""
    sets = []
    for s in block.segs_in(q.start, q.end):
        sets.append(tuple(n for n in s.stack if is_marker(n)))
    return sets


# ── 분류 결과 ───────────────────────────────────────────────────────────

@dataclass
class Item:
    q: Q
    cls: str
    why: str = ''                    # U 이유 · X 갈래 · R 의 칸 이름
    where: str = 'body'
    sentence: str = ''               # 이력 대조용(가린 문장) — 기록에 싣지 않는다
    sent_index: int = 0
    detail: dict = field(default_factory=dict)
    full_sentence: str = ''          # 가리지 않은 문장 원문(공백 정리) — 기록 `unknown_all` 의 `s` 만. 이력 대조에 쓰지 않는다
    in_code: int = 0                 # 1 = 표·코드 블록 안 숫자(`unknown_all` 의 `t`)


def tally(items):
    """수량 칸·숫자열 칸 집계 + 불변식. 표 칸(T)과 자료 칸(R)은 기록에서 따로 센다."""
    q = {c: 0 for c in CLASSES}
    r = {c: 0 for c in CLASSES}
    for it in items:
        q[it.cls] += 1
        r[it.cls] += len(it.q.runs)
    total_q, total_r = len(items), sum(len(it.q.runs) for it in items)
    if sum(q.values()) != total_q or sum(r.values()) != total_r:
        raise InvariantError('칸 합이 총수와 다르다')
    return dict(q, total=total_q), dict(r, total=total_r)


def check_sums(counts):
    """기록·알림이 받은 칸 사전이 약속한 꼴인가 — 칸이 모두 0 이상 정수이고 합 == total."""
    if not isinstance(counts, dict):
        return False
    vals = [counts.get(c) for c in CLASSES] + [counts.get('total')]
    if any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in vals):
        return False
    return sum(vals[:-1]) == vals[-1]


def clip(text, n=UNKNOWN_LEN):
    text = ' '.join((text or '').split())
    return text if len(text) <= n else text[:n - 1] + '…'


# ── 수정 이력(문장 단위, 11/20 사용자 승인 판) ─────────────────────────────
#
# 첫 판에서 U 였던 수량마다 최종본에서 셋 중 하나: 고쳐서 확인(이제 U 가 아닌 칸) / 문장째 사라짐 / 그대로 확인 불가.
# 대응은 문장 단위 — (수량을 가린 문장 글, 문장 안 몇째 수량). 가린 문장이 한쪽에 둘 이상이면 그 수량들은 「이력 확인 불가」다.
# 「변경 없음」으로 적지 않는다. 문장 글은 기록에 싣지 않는다(지운 초안 문장은 공개된 적이 없다) — 건수와 인쇄 꼴만.

HISTORY_KEYS = ('first_unknown', 'fixed', 'gone', 'still', 'ambiguous')
_SENT_END = re.compile(r'(?<=[다요음함됨임])\.(?=\s|$)|[。!?](?=\s|$)')


def sentences(text):
    out, i = [], 0
    for m in _SENT_END.finditer(text):
        out.append((i, m.end()))
        i = m.end()
    if text[i:].strip():
        out.append((i, len(text)))
    return out


def mask_sentence(text, a, b, qs):
    """문장 글에서 **값 수량** 자리를 #로 — 값만 고친 문장을 같은 문장으로 알아본다. 날짜·이름 같은 X-코드 글자는
    그대로 둔다 — 가리면 「S&P 500은 5%」와 「러셀 2000은 5%」가 같은 문장이 된다(codex 리뷰 전 자체 점검)."""
    parts, pos = [], a
    for q in qs:
        if q.code:
            continue
        parts.append(text[pos:q.start])
        parts.append('#')
        pos = q.end
    parts.append(text[pos:b])
    return ' '.join(''.join(parts).split())


def history(first_items, final_items):
    """→ {first_unknown, fixed, gone, still, ambiguous, gone_printed}. 합 == first_unknown 을 확인한다."""
    def index(items):
        by = {}
        for it in items:
            by.setdefault((it.where, it.sentence), []).append(it)
        return by
    f_by, n_by = index(first_items), index(final_items)
    # 한 문장 묶음 = 그 문장의 수량들(자리 순). 같은 가린 문장이 문서에 둘 이상 있으면 묶음이 섞인다
    f_count = _sentence_counts(first_items)
    n_count = _sentence_counts(final_items)
    out = {k: 0 for k in HISTORY_KEYS}
    gone = []
    for it in first_items:
        if it.cls != 'unknown':
            continue
        out['first_unknown'] += 1
        key = (it.where, it.sentence)
        if f_count.get(key, 0) != 1 or n_count.get(key, 0) > 1 or not it.sentence:
            out['ambiguous'] += 1
            continue
        if n_count.get(key, 0) == 0:
            out['gone'] += 1
            gone.append(clip(it.q.raw, 20))
            continue
        cand = [x for x in n_by.get(key, []) if x.sent_index == it.sent_index]
        if len(cand) != 1:
            out['ambiguous'] += 1
        elif cand[0].cls == 'unknown':
            out['still'] += 1
        else:
            out['fixed'] += 1
    if out['fixed'] + out['gone'] + out['still'] + out['ambiguous'] != out['first_unknown']:
        raise InvariantError('수정 이력 합이 첫 판 확인 불가 수와 다르다')
    out['gone_printed'] = gone[:12]
    return out


def fates(first_items, final_items, follow):
    """첫 판 수량 가운데 `follow` 가 참인 것마다 최종본에서의 운명 — [(첫 판 항목, fixed|still|gone|ambiguous)].
    `history` 와 같은 문장 단위 대응이다(확인 불가 말고 칸 숫자도 따라가려고 따로 둔다 — 2026-11-27 「숫자는 코드가
    채운다」 §5). 칸 숫자가 최종본 같은 자리에 남으면 그 칸 판정대로 fixed(확인 아님)·still(확인 불가)."""
    n_by = {}
    for it in final_items:
        n_by.setdefault((it.where, it.sentence), []).append(it)
    f_count, n_count = _sentence_counts(first_items), _sentence_counts(final_items)
    out = []
    for it in first_items:
        if not follow(it):
            continue
        key = (it.where, it.sentence)
        if f_count.get(key, 0) != 1 or n_count.get(key, 0) > 1 or not it.sentence:
            fate = 'ambiguous'
        elif n_count.get(key, 0) == 0:
            fate = 'gone'
        else:
            cand = [x for x in n_by.get(key, []) if x.sent_index == it.sent_index]
            fate = 'ambiguous' if len(cand) != 1 else ('still' if cand[0].cls == 'unknown' else 'fixed')
        out.append((it, fate))
    return out


REMOVED_REASONS = ('출처 없음', '칸 없음', '문장 고쳐 씀')
REMOVED_KEY = 40


def removed_key(number, sentence):
    """`removed` 항목과 첫 판 숫자를 짝짓는 열쇠 — 숫자 글자 + 원래 문장 앞 40자(공백 정리)."""
    return (norm(number or '').strip(), ' '.join(norm(sentence or '').split())[:REMOVED_KEY])


def load_removed(path):
    """작성자 수리 루프의 `removed.json` — [{number, sentence, reason}]. 없으면 []. 꼴이 다르면 InputError(멈춘다)."""
    if not path or not os.path.isfile(path):
        return []
    try:
        data = load_json(path)
    except (OSError, ValueError) as e:
        raise InputError(f'removed 목록을 읽지 못했다: {e}')
    if not isinstance(data, list) or any(
            not isinstance(x, dict) or not isinstance(x.get('number'), str) or not isinstance(x.get('sentence'), str)
            or x.get('reason') not in REMOVED_REASONS for x in data):
        raise InputError('removed 목록 꼴이 약속과 다르다 — [{number, sentence, reason(출처 없음·칸 없음·문장 고쳐 씀)}]')
    return data


def _sentence_counts(items):
    """(구역, 가린 문장) → 그 문장이 문서에 나온 횟수. 수량 묶음의 첫 수량(sent_index 0)으로 센다."""
    seen = {}
    for it in items:
        if it.sent_index == 0:
            k = (it.where, it.sentence)
            seen[k] = seen.get(k, 0) + 1
    return seen


def valid_history(h):
    if h == 'unverifiable':
        return True
    if not isinstance(h, dict):
        return False
    vals = [h.get(k) for k in HISTORY_KEYS]
    if any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in vals):
        return False
    return vals[1] + vals[2] + vals[3] + vals[4] == vals[0]


def sha256_text(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def canonical_of(html):
    """(시장 경로 'posts'|'news', 날짜) — 글의 canonical 주소. 첫 판이 같은 글인지 가르는 데 쓴다."""
    m = re.search(r'<link\s+rel="canonical"\s+href="[^"]*/(posts|news)/(\d{4}-\d{2}-\d{2})\.html"', html or '')
    return (m.group(1), m.group(2)) if m else (None, None)


def load_json(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def unescape(s):
    return _html.unescape(s or '')


def exists(path):
    return bool(path) and os.path.isfile(path)

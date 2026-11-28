"""KR 칸 풀이기 — `data-ref="별칭:경로"` 를 kr/data 파일의 값·단위·관측일·상태로 (2026-11-27, 숫자는 코드가 채운다 KR 1차).

틀은 `us/facts.py` 그대로다 — `Fact`·`Miss`·키 맞춤(`_key`)·이름 없는 목록 항목 고르기를 같이 쓴다. **스키마 표에 없는
경로는 칸이 아니다**(「칸 없음」). 상태는 값 대조 **전에** 정한다 — 어기면 invalid(「칸 무효」), 못 읽은 값(None)은 칸 없음.

KR 에서 다른 것(설계 kr_design_final §2·§11)
- 수급(`kf`)은 행 날짜가 관측일이다. 그 시장이 잠정이고 행이 글 날짜면 `note=당일 잠정` — 채우기가 「(당일 잠정)」을 찍고
  최종 검사가 표지가 있는지 다시 본다.
- 기준금리처럼 `YYYY-MM` 월값은 stale 이고 관측일이 그 달이다 — 채우기가 「(M월 기준)」을 찍는다. 그 계열을 쓴 기대
  스프레드(`expectations`)도 같다.
- `kr_session` 은 `collect.missing` 에 이름이 오른 행만 무효다(11/26 ES·NQ 창 미완결). 모르는 꼴의 항목은 파일째 무효.
- 목록형·도장 없는 파일(`kt`·`kx`·`kn`·`kq`·`kte`)은 `_collect_status.json` 의 그 파일 도장(상태 ok·그날·해시가 지금
  파일과 같음)이 있을 때만 칸이다 — 도장이 생기기 전 날의 자료는 칸 무효.
계산값(`dv:`)은 count·sum(최근 N 행)·diff·pctchg 만, 피연산자는 기본 칸만.
설계: docs/superpowers/specs/2026-11-20-number-sources.md §16 「KR 마감브리프」
"""
import hashlib
import json
import os
import re

from us import facts as F
from us.facts import Fact, Miss, _key, _num

ALIASES = {'km': 'kr_market_data.json', 'ki': 'kr_intraday.json', 'kf': 'kr_flows.json', 'kt': 'kr_top_value.json',
           'kx': 'kr_index_etf.json', 'ks': 'kr_session.json', 'ke': 'kr_econ.json', 'kv': 'kr_stance_eval.json',
           'kb': 'kr_fund_view.json', 'kmv': 'kr_movers.json', 'kn': 'kr_industry.json', 'kq': 'kr_stock_moves.json',
           'kte': 'kr_technical.json', 'ksec': 'kr_sector.json'}
SIDECAR = frozenset({'kt', 'kx', 'kn', 'kq', 'kte'})       # 도장이 `_collect_status.json` 에 있는 파일
SEL_FIELDS = ('date', 't', 'label', 'name', 'id')
# `dv:count(별칭:필드,조건)` 짧은 꼴의 행 묶음 — 「12개 섹터 가운데 8개가 올랐고」 = dv:count(ksec:1D,>0)
COUNT_ROWS = {'ksec': 'sectors', 'kn': '', 'kq': '', 'kt': ''}
PROVISIONAL = '당일 잠정'

PCT, PP, BP = F.PCT, F.PP, F.BP
IDX = F.IDX
KRW = frozenset({'', '원'})
COUNT = F.COUNT_ANY
_SEG = re.compile(r'([^.\[\]]+)|\[([^\]]+)\]')
_DAY = re.compile(r'\d{4}-\d{2}-\d{2}')
_MONTH = re.compile(r'\d{4}-\d{2}')


def _walk(obj, path):
    """경로 → (열쇠들, 잎, 부모들). `[sel]` 은 사전이면 열쇠, 목록이면 이름 칸(SEL_FIELDS) 맞춤."""
    keys, parents, cur = [], [], obj
    for m in _SEG.finditer(path):
        name = m.group(1) if m.group(1) is not None else m.group(2)
        if isinstance(cur, dict):
            hit = [k for k in cur if _key(k) == _key(name)]
            if len(hit) != 1:
                raise Miss('칸 없음', f'열쇠 「{name}」 이 {len(hit)}개 맞는다')
            parents.append(cur)
            keys.append(hit[0])
            cur = cur[hit[0]]
        elif isinstance(cur, list) and m.group(2) is not None:
            hit = [it for it in cur if isinstance(it, dict) and any(
                isinstance(it.get(f), str) and _key(it.get(f)) == _key(name) for f in SEL_FIELDS)]
            if len(hit) != 1:
                raise Miss('칸 없음', f'목록 항목 [{name}] 이 {len(hit)}개 맞는다')
            parents.append(hit[0])
            keys.append('[]')
            cur = hit[0]
        else:
            raise Miss('칸 없음', f'「{name}」 앞이 사전·목록이 아니다')
    return keys, cur, parents


def _sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


class Book:
    """한 KR 글의 자료 — kr/data 파일들 + 글 날짜. `rl:` 은 US 풀이기(연구 원장)를 그대로 쓴다."""

    def __init__(self, datadir, date, ledger=None, cycle=None):
        self.datadir, self.date = datadir, date
        self._files = {}
        self.dv_used = []
        self._rl = F.Book(datadir, date, ledger, cycle)

    @property
    def cycle(self):
        return self._rl.cycle

    @cycle.setter
    def cycle(self, v):
        self._rl.cycle = v

    def file(self, alias):
        if alias not in self._files:
            try:
                with open(os.path.join(self.datadir, ALIASES[alias]), encoding='utf-8') as fh:
                    self._files[alias] = json.load(fh)
            except (OSError, ValueError):
                self._files[alias] = None
        return self._files[alias]

    def stamp(self, alias):
        """목록형 파일의 도장 — 어긴 이유 | ''."""
        try:
            with open(os.path.join(self.datadir, '_collect_status.json'), encoding='utf-8') as fh:
                book = json.load(fh)
        except (OSError, ValueError):
            return '수집 상태 기록(_collect_status.json)을 읽지 못했다'
        e = (book.get('files') or {}).get(ALIASES[alias]) if isinstance(book, dict) else None
        if not isinstance(e, dict) or e.get('collect_in') not in ('sidecar', 'file'):
            return f'{ALIASES[alias]} 에 수집 도장이 없다'
        if e.get('status') != 'ok' or e.get('as_of') != self.date:
            return f'{ALIASES[alias]} 도장이 그날 ok 가 아니다'
        try:
            if e.get('sha256') != _sha(os.path.join(self.datadir, ALIASES[alias])):
                return f'{ALIASES[alias]} 도장의 해시가 지금 파일과 다르다'
        except OSError:
            return f'{ALIASES[alias]} 를 읽지 못했다'
        return ''

    def resolve(self, name):
        alias, _, path = name.partition(':')
        if alias == 'dv':
            return self._dv(path)
        if alias == 'rl':
            return self._rl.resolve(name)
        if alias not in ALIASES:
            raise Miss('칸 없음', f'모르는 별칭 「{alias}」')
        data = self.file(alias)
        if data is None:
            raise Miss('칸 무효', f'{ALIASES[alias]} 를 읽지 못했다')
        if alias == 'kf':
            path = re.sub(r'^(KOSPI|KOSDAQ)\[', r'\1.rows[', path.strip())
        keys, leaf, parents = _walk(data, path)
        if leaf is None:
            raise Miss('칸 없음', '못 읽은 값(None)이다')
        if not _num(leaf):
            raise Miss('칸 없음', '값이 숫자가 아니다')
        spec = SCHEMA[alias](self, keys, parents, data)
        if spec is None:
            raise Miss('칸 없음', '스키마 표에 없는 경로')
        units, signed, group, asset, fld, scale, conv, date_of, note = spec
        bad = STATUS[alias](self, keys, parents, data)
        if alias in SIDECAR and not bad:
            bad = self.stamp(alias)
        d = date_of
        if bad:
            st = 'invalid'
        elif not isinstance(d, str) or not (_DAY.fullmatch(d[:10]) or _MONTH.fullmatch(d)):
            st, bad = 'invalid', '관측일을 읽지 못했다'
        else:
            st = 'current' if d[:10] == self.date else 'stale'
        return Fact(float(leaf), units, signed, d, st, bad or '', alias, group, asset, fld, scale, conv,
                    note if st == 'current' else '')

    # ── 계산값 ──
    def _dv(self, expr):
        m = re.fullmatch(r'([a-z]+)\((.*)\)', expr.strip())
        if not m:
            raise Miss('칸 없음', '계산값 꼴이 아니다 — dv:연산(인자,…)')
        op, args = m.group(1), [a.strip() for a in m.group(2).split(',')]
        if any(a.startswith('dv:') for a in args):
            raise Miss('칸 없음', '계산값의 피연산자는 기본 칸만(깊이 1)')
        if op == 'count':
            return self._count(args)
        if op == 'sum':
            return self._sum(args)
        if op in ('diff', 'pctchg'):
            if len(args) != 2:
                raise Miss('칸 없음', f'{op} 은 칸 둘')
            a, b = self.resolve(args[0]), self.resolve(args[1])
            same_field = a.group == b.group and a.asset != b.asset
            same_asset = (a.alias, a.asset) == (b.alias, b.asset) and a.fld != b.fld and a.units == b.units
            if not (same_field or same_asset):
                raise Miss('칸 없음', '두 칸이 같은 묶음 같은 필드도, 한 자산의 두 칸도 아니다')
            st = F._worse(a, b)
            d = min((x.date for x in (a, b) if isinstance(x.date, str)), default=a.date) if st == 'stale' else a.date
            note = a.note or b.note
            self.dv_used.append(f'{op}({args[0]},{args[1]})')
            if op == 'diff':
                units, conv = (PP, {'bp': 100.0}) if a.units == PCT else (a.units, a.conv)
                return Fact(a.value - b.value, units, True, d, st, '', 'dv', ('dv', op), '', op, a.scale, conv, note)
            if b.value == 0:
                raise Miss('칸 없음', '0 으로 나눈다')
            return Fact((a.value / b.value - 1) * 100, PCT, True, d, st, '', 'dv', ('dv', op), '', op, 1.0, {}, note)
        raise Miss('칸 없음', f'모르는 연산 「{op}」')

    def _rows(self, grp):
        """`별칭:경로` 묶음 → (별칭, 경로, [(행 열쇠 경로, 행)])."""
        alias, _, g = grp.partition(':')
        if alias not in ALIASES:
            raise Miss('칸 없음', f'모르는 별칭 「{alias}」')
        data = self.file(alias)
        if data is None:
            raise Miss('칸 무효', f'{ALIASES[alias]} 를 읽지 못했다')
        cont = data if not g else _walk(data, g)[1]
        if isinstance(cont, dict):
            rows = [(f'{g}.{k}' if g else k, v) for k, v in cont.items() if isinstance(v, dict) and k != 'collect']
        elif isinstance(cont, list):
            rows = []
            for v in cont:
                if not isinstance(v, dict):
                    rows = None
                    break
                nm = next((v.get(f) for f in SEL_FIELDS if isinstance(v.get(f), str)), None)
                if nm is None:
                    raise Miss('칸 없음', '이름 없는 목록 항목')
                rows.append((f'{g}[{nm}]' if g else f'[{nm}]', v))
        else:
            raise Miss('칸 없음', '묶음이 사전·목록이 아니다')
        return alias, g, cont, rows

    def _count(self, args):
        """`count(별칭:묶음)` = 행 수(목록형 이름 칸이면 그 목록 길이 — 「29종 합산」), `count(별칭:묶음,필드,비교문턱)` =
        조건을 지키는 행 수(반올림 전 값). 짧은 꼴 `count(ksec:1D,>0)` 는 `count(ksec:sectors,1D,>0)` 와 같다.
        22d906e2: 11/18 「12개 섹터 가운데 9개가 올랐고」 — count(ksec:1D,>0) = 8."""
        if len(args) == 2:
            # 짧은 꼴 (별칭:필드, 비교문턱) — 그 파일의 정해진 행 묶음(COUNT_ROWS)
            alias, _, fld = args[0].partition(':')
            if alias not in COUNT_ROWS or not fld:
                raise Miss('칸 없음', f'count 짧은 꼴은 {"·".join(sorted(COUNT_ROWS))} 별칭만 — (별칭:필드, 비교문턱)')
            args = [f'{alias}:{COUNT_ROWS[alias]}', fld, args[1]]
        if len(args) not in (1, 3):
            raise Miss('칸 없음', 'count 는 (묶음)·(별칭:필드, 비교문턱)·(묶음, 필드, 비교문턱)')
        alias, g, cont, rows = self._rows(args[0])
        statuses, dates = [], []
        if len(args) == 1:
            n = len(cont) if rows is None else len(rows)
            # 묶음 자체의 상태 — 첫 숫자 잎으로 판정한다(같은 파일·같은 도장)
            probe = self._probe(alias, rows) if rows else None
            if rows is None or probe is None:
                bad = (self.stamp(alias) if alias in SIDECAR else '') or self._file_bad(alias)
                if bad:
                    raise Miss('칸 무효', bad)
                statuses.append('current')
                dates.append(self.date)
            else:
                statuses.append(probe.status)
                dates.append(probe.date)
        else:
            fld, cond = args[1], args[2]
            m = re.fullmatch(r'(>=|<=|>|<)\s*(-?\d+(?:\.\d+)?)', cond)
            if not m:
                raise Miss('칸 없음', 'count 의 조건은 >·>=·<·<= 와 숫자')
            if not rows:
                raise Miss('칸 없음', '묶음이 비었다')
            cmp, thr = m.group(1), float(m.group(2))
            n = 0
            for path, _ in rows:
                f = self.resolve(f'{alias}:{path}.{fld}')
                if f.status == 'invalid':
                    raise Miss('칸 무효', f'{path} 칸이 무효다 — {f.why}')
                statuses.append(f.status)
                dates.append(f.date)
                v = f.value
                n += {'>': v > thr, '>=': v >= thr, '<': v < thr, '<=': v <= thr}[cmp]
        st = 'stale' if 'stale' in statuses else 'current'
        d = min(dates) if st == 'stale' else self.date
        self.dv_used.append(f'count({",".join(args)})')
        return Fact(float(n), COUNT, False, d, st, '', 'dv', ('dv', 'count'), '', 'count')

    def _probe(self, alias, rows):
        for path, row in rows:
            for k, v in row.items():
                if _num(v):
                    try:
                        f = self.resolve(f'{alias}:{path}.{k}')
                    except Miss:
                        continue
                    if f.status == 'invalid':
                        raise Miss('칸 무효', f.why)
                    return f
        return None

    def _file_bad(self, alias):
        data = self.file(alias)
        if alias in ('kt', 'kx', 'kn', 'kq'):
            return ''
        return STATUS[alias](self, (), [], data) if isinstance(data, dict) else '파일 꼴이 다르다'

    def _sum(self, args):
        """`sum(kf:KOSPI.foreign,N)` = 그 시장 최근 N 행(날짜 내림차순)의 합(억원). 22d906e2 계열의 「최근 5거래일 누적」."""
        if len(args) != 2 or not args[1].isdigit() or int(args[1]) < 1:
            raise Miss('칸 없음', 'sum 은 (kf:시장.주체, 행 수)')
        m = re.fullmatch(r'kf:(KOSPI|KOSDAQ)\.(individual|foreign|institution)', args[0])
        if not m:
            raise Miss('칸 없음', 'sum 은 수급(kf:KOSPI.foreign 꼴)만')
        mk, who = m.groups()
        rows = ((self.file('kf') or {}).get(mk) or {}).get('rows')
        if not isinstance(rows, list):
            raise Miss('칸 무효', '수급 행을 읽지 못했다')
        dated = sorted((r for r in rows if isinstance(r, dict) and isinstance(r.get('date'), str)),
                       key=lambda r: r['date'], reverse=True)[:int(args[1])]
        if len(dated) != int(args[1]):
            raise Miss('칸 없음', f'수급 행이 {len(dated)}개뿐이다')
        facts = [self.resolve(f'kf:{mk}[{r["date"]}].{who}') for r in dated]
        bad = next((f for f in facts if f.status == 'invalid'), None)
        if bad:
            raise Miss('칸 무효', bad.why)
        st = 'stale' if any(f.status == 'stale' for f in facts) and facts[0].status == 'stale' else 'current'
        self.dv_used.append(f'sum({args[0]},{args[1]})')
        return Fact(sum(f.value for f in facts), KRW, True, facts[0].date, st, '', 'dv', ('dv', 'sum'), mk, who,
                    1e8, {}, facts[0].note)


# ── 스키마 표 ─────────────────────────────────────────────────────────────
# (책, 열쇠들, 부모들, 파일) → (인쇄 단위, 부호 있음, 묶음, 자산, 필드, 배율, 변환, 관측일, 표지) | None

def _km(b, keys, parents, data):
    k = tuple(keys)
    if len(k) == 3 and k[0] == 'indices' and k[2] in ('close', 'change_pct'):
        if k[2] == 'close':
            return IDX, False, ('km', 'indices', 'close'), k[1], 'close', 1.0, {}, data.get('report_date'), ''
        return PCT, True, ('km', 'indices', 'change_pct'), k[1], 'change_pct', 1.0, {}, data.get('report_date'), ''
    return None


def _ki(b, keys, parents, data):
    k = tuple(keys)
    d = ((data.get('collect') or {}).get('as_of'))
    if len(k) == 2 and k[0] in ('KOSPI_ohlc', 'KOSDAQ_ohlc') and k[1] in ('open', 'high', 'low', 'prevClose'):
        return IDX, False, ('ki', 'ohlc', k[1]), k[0][:-5], k[1], 1.0, {}, d, ''
    if len(k) == 3 and k[0] in ('KOSPI', 'KOSDAQ') and k[1] == '[]' and k[2] == 'close':
        t = parents[-1].get('t')
        return IDX, False, ('ki', 'bars', 'close'), k[0], f'close@{t}', 1.0, {}, d, ''
    return None


def _kf(b, keys, parents, data):
    k = tuple(keys)
    if len(k) == 4 and k[0] in ('KOSPI', 'KOSDAQ') and k[1] == 'rows' and k[2] == '[]' and \
            k[3] in ('individual', 'foreign', 'institution'):
        row = parents[-1]
        d = row.get('date')
        note = PROVISIONAL if (d == b.date and data[k[0]].get('flows_provisional') is True) else ''
        return KRW, True, ('kf', k[0], k[3]), str(d), k[3], 1e8, {}, d, note
    return None


def _kt(b, keys, parents, data):
    k = tuple(keys)
    if len(k) == 2 and k[0] == '[]' and k[1] == 'value':
        row = parents[-1]
        return KRW, False, ('kt', 'top', 'value'), row.get('label', ''), 'value', 1e6, {}, b.date, ''
    return None


def _kx(b, keys, parents, data):
    k = tuple(keys)
    if len(k) == 2 and k[0] == '[]' and k[1] == 'value':
        return KRW, False, ('kx', 'etf', 'value'), parents[-1].get('name', ''), 'value', 1e6, {}, b.date, ''
    return None


def _ks(b, keys, parents, data):
    k = tuple(keys)
    if len(k) == 3 and k[:2] == ('us_prev', 'rows'):
        return PCT, True, ('ks', 'us_prev', 'pct'), k[2], 'pct', 1.0, {}, data['us_prev'].get('as_of'), ''
    if len(k) == 3 and k[:2] == ('asia_peers', 'rows'):
        d = (data['asia_peers'].get('dates') or {}).get(k[2])
        return PCT, True, ('ks', 'asia', 'pct'), k[2], 'pct', 1.0, {}, d, ''
    if len(k) == 2 and k[0] == 'asia_peers' and k[1] in ('avg_pct', 'relative_pp'):
        dates = [v for v in (data['asia_peers'].get('dates') or {}).values() if isinstance(v, str)]
        rows = data['asia_peers'].get('rows') or {}
        d = min(dates) if dates and len(dates) == len(rows) else None
        return (PCT if k[1] == 'avg_pct' else PP), True, ('ks', 'asia', k[1]), '', k[1], 1.0, {}, d, ''
    if len(k) == 3 and k[0] == 'us_futures_during_kr' and k[2] == 'pct':
        return PCT, True, ('ks', 'futures', 'pct'), k[1], 'pct', 1.0, {}, data.get('report_date'), ''
    if len(k) == 2 and k[0] == 'usdkrw_intraday' and k[1] in ('high', 'low', 'close'):
        return KRW, False, ('ks', 'usdkrw', k[1]), 'USD/KRW', k[1], 1.0, {}, data.get('report_date'), ''
    return None


def _monthly(series, name):
    d = ((series or {}).get(name) or {}).get('date')
    return d if isinstance(d, str) and _MONTH.fullmatch(d) else None


def _ke(b, keys, parents, data):
    k = tuple(keys)
    series = data.get('series') or {}
    if len(k) == 3 and k[0] == 'series':
        row = parents[-1]
        if k[2] == 'value':
            return PCT, False, ('ke', 'series', 'value'), k[1], 'value', 1.0, {'bp': 100.0}, row.get('date'), ''
        if k[2] == 'prev':
            return PCT, False, ('ke', 'series', 'prev'), k[1], 'prev', 1.0, {'bp': 100.0}, row.get('prev_date'), ''
        if k[2] == 'bp':
            return BP, True, ('ke', 'series', 'bp'), k[1], 'bp', 1.0, {}, row.get('date'), ''
        return None
    if len(k) == 3 and k[0] == 'expectations' and k[2] in ('bp', 'change_bp'):
        row = parents[-1]
        month = _monthly(series, row.get('numerator')) or _monthly(series, row.get('denominator'))
        return BP, True, ('ke', 'expect', k[2]), k[1], k[2], 1.0, {}, month or row.get('date'), ''
    return None


def _kv(b, keys, parents, data):
    k = tuple(keys)
    if k == ('level',):
        return IDX, False, ('kv', 'stance', 'level'), data.get('metric', ''), 'level', 1.0, {}, data.get('prior_date'), ''
    if k == ('observed',):
        return IDX, False, ('kv', 'stance', 'observed'), data.get('metric', ''), 'observed', 1.0, {}, \
            (data.get('collect') or {}).get('as_of'), ''
    return None


def _kmv(b, keys, parents, data):
    k = tuple(keys)
    if len(k) == 4 and k[0] == 'groups' and k[1] == '[]' and k[2] == 'members' and k[3] == '[]':
        return None
    if len(k) == 5 and k[:4] == ('groups', '[]', 'members', '[]'):
        row = parents[-1]
        f = k[4]
        if f == 'change_pct':
            return PCT, True, ('kmv', 'member', f), row.get('name', ''), f, 1.0, {}, data.get('report_date'), ''
        if f == 'close':
            return KRW, False, ('kmv', 'member', f), row.get('name', ''), f, 1.0, {}, data.get('report_date'), ''
        if f == 'value':
            return KRW, False, ('kmv', 'member', f), row.get('name', ''), f, 1e6, {}, data.get('report_date'), ''
    return None


def _kn(b, keys, parents, data):
    k = tuple(keys)
    if len(k) == 2 and k[0] == '[]':
        row = parents[-1]
        if k[1] == 'change_pct':
            return PCT, True, ('kn', 'industry', 'change_pct'), row.get('name', ''), 'change_pct', 1.0, {}, b.date, ''
        if k[1] in ('rise', 'total'):
            return COUNT, False, ('kn', 'industry', k[1]), row.get('name', ''), k[1], 1.0, {}, b.date, ''
    return None


def _kq(b, keys, parents, data):
    k = tuple(keys)
    if len(k) == 2 and k[0] == '[]':
        row = parents[-1]
        if k[1] == 'change_pct':
            return PCT, True, ('kq', 'stock', 'change_pct'), row.get('name', ''), 'change_pct', 1.0, {}, b.date, ''
        if k[1] == 'close':
            return KRW, False, ('kq', 'stock', 'close'), row.get('name', ''), 'close', 1.0, {}, b.date, ''
        if k[1] == 'value':
            return KRW, False, ('kq', 'stock', 'value'), row.get('name', ''), 'value', 1e6, {}, b.date, ''
    return None


_TECH_LEVEL = {('close',), ('ma', 'ma20'), ('ma', 'ma60'), ('ma', 'ma120'), ('bollinger', 'upper'),
               ('bollinger', 'mid'), ('bollinger', 'lower'), ('ichimoku', 'tenkan'), ('ichimoku', 'kijun'),
               ('ichimoku', 'senkou_a'), ('ichimoku', 'senkou_b'), ('ichimoku', 'cloud_top'),
               ('ichimoku', 'cloud_bottom'), ('swing', 'high_20'), ('swing', 'low_20'), ('swing', 'high_60'),
               ('swing', 'low_60')}


def _kte(b, keys, parents, data):
    k = tuple(keys)
    if len(k) < 2:
        return None
    asset, rest = k[0], k[1:]
    row = data.get(asset) or {}
    d = row.get('as_of')
    units = IDX if asset in ('코스피', '코스닥') else KRW
    if rest in _TECH_LEVEL:
        return units, False, ('kte', asset), asset, '.'.join(rest), 1.0, {}, d, ''
    if len(rest) == 2 and rest[0] == 'disparity':
        return PCT, True, ('kte', 'disparity', rest[1]), asset, '.'.join(rest), 1.0, {}, d, ''
    return None


def _ksec(b, keys, parents, data):
    k = tuple(keys)
    if len(k) == 3 and k[0] == 'sectors' and k[2] in ('1D', '1W', '1M', '6M', '1Y'):
        return PCT, True, ('ksec', 'sectors', k[2]), k[1], k[2], 1.0, {}, data.get('report_date'), ''
    return None


def _kb(b, keys, parents, data):
    return None          # 아시아 세션 유닛 블록은 check_fund 가 같은 자료로 다시 그려 바이트로 비교한다


SCHEMA = {'km': _km, 'ki': _ki, 'kf': _kf, 'kt': _kt, 'kx': _kx, 'ks': _ks, 'ke': _ke, 'kv': _kv, 'kb': _kb,
          'kmv': _kmv, 'kn': _kn, 'kq': _kq, 'kte': _kte, 'ksec': _ksec}


# ── 상태 ─────────────────────────────────────────────────────────────────
# (책, 열쇠들, 부모들, 파일) → 어긴 이유 | ''

def _collect_ok(data, date, allow_partial=False):
    c = data.get('collect') if isinstance(data, dict) else None
    if not isinstance(c, dict):
        return '수집 상태(collect)가 없다'
    if c.get('status') not in (('ok', 'partial') if allow_partial else ('ok',)):
        return f'수집 상태가 {c.get("status")} 다'
    if c.get('as_of') != date:
        return '수집 상태가 글 날짜 판이 아니다'
    return ''


def _st_km(b, keys, parents, data):
    if data.get('report_date') != b.date:
        return 'kr_market_data 가 글 날짜 판이 아니다'
    if data.get('complete') is not True:
        return 'kr_market_data complete 가 true 가 아니다'
    miss = data.get('missing')
    if not isinstance(miss, list):
        return 'kr_market_data missing 을 읽지 못했다'
    # 수집기 꼴: 「indices」(지수를 못 읽음)·「econ」·「flows_intraday」(대체재 없음 — 매일) — 칸 묶음 이름과 같을 때만
    if keys and any(not isinstance(m, str) or m.split('.')[0] == keys[0] for m in miss):
        return f'missing 에 {keys[0]} 항목이 있다'
    return _collect_ok(data, b.date)


def _st_ki(b, keys, parents, data):
    return _collect_ok(data, b.date)


def _st_kf(b, keys, parents, data):
    bad = _collect_ok(data, b.date)
    if bad:
        return bad
    if keys:
        mk = data.get(keys[0]) or {}
        if mk.get('diagnostics'):
            return f'{keys[0]} 수급 진단 항목이 있다'
    return ''


def _st_plain(b, keys, parents, data):
    return ''            # 도장은 resolve 가 `_collect_status.json` 에서 본다


_SESSION_GROUP = (('futures:', 'us_futures_during_kr'), ('incomplete_window:', None), ('usdkrw', 'usdkrw_intraday'),
                  ('us_market_data', 'us_prev'), ('us_prev:', 'us_prev'), ('peers:none_on_', ''),
                  ('peer:', 'asia_peers'), ('calendar:', 'us_prev|asia_peers'))


def _session_hits(miss):
    """collect.missing → [(묶음, 이름|None)] — 모르는 꼴은 ('*', None)."""
    out = []
    for m in miss:
        if not isinstance(m, str):
            out.append(('*', None))
            continue
        for pre, grp in _SESSION_GROUP:
            if m.startswith(pre):
                rest = m[len(pre):]
                if pre == 'incomplete_window:':
                    lab = rest.split(':')[0]
                    out.append(('usdkrw_intraday', None) if lab == 'usdkrw' else ('us_futures_during_kr', lab))
                elif pre == 'futures:':
                    out.append((grp, rest))
                elif pre == 'peer:':
                    out.append((grp, rest.split(':')[0]))
                elif grp == '':
                    pass        # 「넷 다 그날 값 없음」 — 행마다 기준일이 찍힌다(이름이 오른 행만 무효)
                else:
                    for g in grp.split('|'):
                        out.append((g, None))
                break
        else:
            out.append(('*', None))
    return out


def _st_ks(b, keys, parents, data):
    if data.get('report_date') != b.date:
        return 'kr_session 이 글 날짜 판이 아니다'
    bad = _collect_ok(data, b.date, allow_partial=True)
    if bad:
        return bad
    if not keys:
        return ''
    for grp, name in _session_hits(data['collect'].get('missing') or []):
        if grp == '*':
            return 'collect.missing 에 모르는 꼴의 항목이 있다 — 파일째 받지 않는다'
        if grp != keys[0]:
            continue
        if name is None:
            return f'collect.missing 에 {grp} 가 있다'
        if grp == 'asia_peers' and keys[1] in ('avg_pct', 'relative_pp'):
            return f'collect.missing 에 {name} 가 있다 — 평균에 든 행이다'
        if len(keys) > 2 and _key(keys[2]) == _key(name) or (len(keys) > 1 and grp == 'us_futures_during_kr'
                                                             and _key(keys[1]) == _key(name)):
            return f'collect.missing 에 {name} 가 있다'
    return ''


def _st_ke(b, keys, parents, data):
    bad = _collect_ok(data, b.date, allow_partial=True)
    if bad:
        return bad
    miss = list(data.get('missing') or []) + list(data['collect'].get('missing') or [])
    names = set()
    for m in miss:
        if not isinstance(m, str):
            return 'missing 꼴이 다르다'
        names.add(_key(m.split(':')[1] if m.startswith('stale:') else m))
    if len(keys) >= 2 and keys[0] == 'series' and _key(keys[1]) in names:
        return f'{keys[1]} 가 missing 에 있다'
    if len(keys) >= 2 and keys[0] == 'expectations':
        row = parents[-1] if parents else {}
        for side in ('numerator', 'denominator'):
            if _key(row.get(side) or '') in names:
                return f'{row.get(side)} 가 missing 에 있다'
    return ''


def _st_kv(b, keys, parents, data):
    bad = _collect_ok(data, b.date)
    if bad:
        return bad
    return '' if data.get('verdict') in ('유효', '무효화') else '판정이 유효·무효화가 아니다'


def _st_kmv(b, keys, parents, data):
    if data.get('report_date') != b.date:
        return 'kr_movers 가 글 날짜 판이 아니다'
    return _collect_ok(data, b.date)


def _st_ksec(b, keys, parents, data):
    if data.get('report_date') != b.date:
        return 'kr_sector 가 글 날짜 판이 아니다'
    return _collect_ok(data, b.date)


def _st_none(b, keys, parents, data):
    return '상태 칸이 없다'


STATUS = {'km': _st_km, 'ki': _st_ki, 'kf': _st_kf, 'kt': _st_plain, 'kx': _st_plain, 'ks': _st_ks, 'ke': _st_ke,
          'kv': _st_kv, 'kb': _st_none, 'kmv': _st_kmv, 'kn': _st_plain, 'kq': _st_plain, 'kte': _st_plain,
          'ksec': _st_ksec}


def load_ledger(repo):
    """KR 연구 원장 기록들 — 못 읽으면 None(rl: 칸은 「칸 무효」)."""
    try:
        import sys
        sys.path.insert(0, os.path.join(repo, 'scripts'))
        from common import research_ledger as RL
        return RL.read_records(os.path.join(repo, 'research', 'kr'))
    except Exception:  # noqa: BLE001
        return None

"""KR 주간 정리 칸 풀이기 — `data-ref="별칭:경로"` 를 주간 집계·세션 원장·지수 원장 값으로 (2026-12-03, 숫자는 코드가 채운다
KR 주간).

틀은 `us/weekly_facts.py` 그대로다(`Fact`·`Miss`·키 맞춤). **스키마 표에 없는 경로는 칸이 아니다**(「칸 없음」). 칸은 셋:
- `ka:` 주간 집계 `kr/data/weekly/<KEY>.json` — `indices.<KOSPI|KOSDAQ>.pct|end`, `flows.<시장>.<주체>`(억원),
  `flows_sessions_by_market.<시장>`, `sessions`, `industry.<업종>.pct|sessions|rank`. 집계 `key == KEY`·`complete`·`end_date`
  형식을 어기면 「칸 무효」. **`ka:indices.*.pct` 는 같은 폴더 지수 원장으로 다시 잰 값(`kr.period._pct`, 4자리)과 다르면 무효**
  (W42 발행본 — 집계가 덮인 원장으로 만들어져 -11.22%, 원장 -14.46%). 업종은 그 업종의 세션값 하나라도 |x| > 30 이면 무효
  (W39 가정용품 9/23 +162.28 — 일간이 이상값이라 뺀 값이 평균에 들었다).
- `ks:` 세션 원장 — `ks:flows.<시장>.<foreign|institution|individual>@D`(억원)와 `ks:industry.<업종>@D`(%). 수급은
  `_sessions[D].flows` → 그 주 가장 늦은 세션의 `extra_flows[D]`(다음 날 다시 받은 확정치) → D 가 주 끝이면 같은 폴더
  `kr_flows.json` 의 그 날 행(시장 `latest_date == D` 이고 `flows_provisional` 일 때 — 표지 「당일 잠정」) 순서로 찾는다.
- `kl:` 지수 원장 `kr/data/history/kr_market.jsonl` — `kl:<KOSPI|KOSDAQ>.close@D`, `kl:<지수>.pct@D`(= 그날 종가 / 바로 앞
  원장 행 − 1). 주 끝 뒤 날짜는 칸 무효, 원장 첫 행은 칸 없음.
센 값 `dv:streak` — `dv:streak(ks:flows.<시장>.<주체>, buy|sell, D)` = D 에서 거꾸로 같은 방향(순매수 > 0 / 순매도 < 0)이
이어진 거래일 수(달력은 지수 원장의 날짜), `dv:streak(kl:<지수>, up|down, D)` = 원장 종가가 같은 방향으로 움직인 날 수.
값을 모르는 날·원장 첫 행에 닿으면 칸 없음(그 앞을 알 수 없다 — 세지 않는다). 연속 칸에는 「당일 잠정」 표지를 달지 않는다.
**모든 칸의 관측일 = 집계 end_date(current)** — 주간 글의 날짜는 문장이 쓴다(「(M월 D일 기준)」을 찍지 않는다, US 주간과 같다).
**집계 파일은 바꾸지 않는다** — 고칠 때는 `python3 scripts/kr/period.py --refinalize <KEY>`.
설계: docs/superpowers/specs/2026-11-20-number-sources.md §20 「KR 주간」
"""
import json
import os
import re

from us import facts as F
from us.facts import Fact, Miss, _key, _num

MARKETS = ('KOSPI', 'KOSDAQ')
SIDES = ('foreign', 'institution', 'individual')
KRW = frozenset({'', '원'})
SESSIONS = frozenset({'', '거래일', '일'})
RANK = frozenset({'위', ''})
OUTLIER = 30.0                      # 세션 업종 등락률 |x| 문턱(W39 가정용품 +162.28)
PROVISIONAL = '당일 잠정'
_DAY = re.compile(r'\d{4}-\d{2}-\d{2}')


def _load(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return False


def read_ledger(path):
    """지수 원장 → report_date 순 행 목록 | None."""
    try:
        with open(path, encoding='utf-8') as fh:
            rows = [json.loads(line) for line in fh if line.strip()]
    except (OSError, ValueError):
        return None
    return sorted((r for r in rows if isinstance(r, dict) and isinstance(r.get('report_date'), str)),
                  key=lambda r: r['report_date'])


def index_mismatches(agg, rows):
    """집계 `indices.<지수>.pct` 와 원장 재계산(`kr.period._pct`, 4자리)이 다른 지수 → [(지수, 집계값, 원장값 | None)].
    check_period(스위치와 무관하게 늘)와 칸 풀이기(`ka:indices.*.pct` 무효)가 같이 쓴다."""
    from kr.history import index_series
    from kr.period import _pct
    series = index_series(rows or [])
    out = []
    for name, row in sorted(((agg or {}).get('indices') or {}).items()):
        if not isinstance(row, dict):
            continue
        p = _pct(series.get(name) or [], agg.get('start_date'), agg.get('end_date'))
        want = round(p, 4) if p is not None else None
        if want is None or not _num(row.get('pct')) or round(float(row['pct']), 4) != want:
            out.append((name, row.get('pct'), want))
    return out


class Book:
    """한 KR 주간 글의 자료 — `datadir`(레포 `kr/data`)의 집계·지수 원장·kr_flows.json + 기간 키. `agg` 를 주면 파일 대신
    그것을 쓴다(check_period 가 게이트에 넘긴 그 판으로 칸을 다시 풀 때)."""

    def __init__(self, datadir, key, agg=None, ledger_rows=None, flows=None):
        self.datadir, self.key = datadir, key
        self._agg, self._rows, self._flows = agg, ledger_rows, flows
        self._series = None
        self.dv_used = []
        self.cycle = None
        self.news_slots = False

    # ── 파일 ──
    def agg(self):
        if self._agg is None:
            self._agg = _load(os.path.join(self.datadir, 'weekly', f'{self.key}.json'))
        return self._agg if isinstance(self._agg, dict) else None

    def rows(self):
        if self._rows is None:
            self._rows = read_ledger(os.path.join(self.datadir, 'history', 'kr_market.jsonl')) or False
        return self._rows or None

    def flows_file(self):
        if self._flows is None:
            self._flows = _load(os.path.join(self.datadir, 'kr_flows.json'))
        return self._flows if isinstance(self._flows, dict) else None

    @property
    def date(self):
        a = self.agg()
        return a.get('end_date') if a else None

    def sessions(self):
        s = (self.agg() or {}).get('_sessions')
        return s if isinstance(s, dict) else {}

    def _agg_bad(self):
        a = self.agg()
        if a is None:
            return f'집계 weekly/{self.key}.json 을 읽지 못했다'
        if a.get('key') != self.key:
            return f'집계 key {a.get("key")} 가 {self.key} 가 아니다'
        if a.get('complete') is not True:
            return '집계 complete 가 true 가 아니다'
        if not isinstance(a.get('end_date'), str) or not _DAY.fullmatch(a['end_date']):
            return '집계 end_date 를 읽지 못했다'
        return ''

    def _fact(self, value, units, signed, alias, group, asset, fld, scale=1.0, note=''):
        return Fact(float(value), units, signed, self.date, 'current', '', alias, group, asset, fld, scale, {}, note)

    # ── 칸 ──
    def resolve(self, name):
        alias, _, path = name.partition(':')
        if alias not in ('ka', 'ks', 'kl', 'dv'):
            raise Miss('칸 없음', f'KR 주간 글의 별칭은 ka·ks·kl·dv 뿐이다 — 「{alias}」')
        bad = self._agg_bad()
        if bad:
            raise Miss('칸 무효', bad)
        if alias == 'dv':
            return self._dv(path)
        if alias == 'ka':
            return self._ka(path)
        if alias == 'ks':
            return self._ks(path)
        return self._kl(path)

    def _ka(self, path):
        keys, leaf, parents = F._walk(self.agg(), path, fields=())
        if not _num(leaf):
            raise Miss('칸 없음', '값이 숫자가 아니다')
        k = tuple(keys)
        if len(k) == 3 and k[0] == 'indices' and k[1] in MARKETS:
            if k[2] == 'pct':
                if any(n == k[1] for n, _, _ in index_mismatches(self.agg(), self.rows())):
                    raise Miss('칸 무효', f'집계 indices.{k[1]}.pct 가 지수 원장 재계산과 다르다 — '
                                         f'python3 scripts/kr/period.py --refinalize {self.key}')
                return self._fact(leaf, F.PCT, True, 'ka', ('ka', 'indices', 'pct'), k[1], 'pct')
            if k[2] == 'end':
                return self._fact(leaf, F.IDX, False, 'ka', ('ka', 'indices', 'end'), k[1], 'end')
        if len(k) == 3 and k[0] == 'flows' and k[1] in MARKETS and k[2] in SIDES:
            return self._fact(leaf, KRW, True, 'ka', ('ka', 'flows', k[2]), k[1], k[2], scale=1e8)
        if len(k) == 2 and k[0] == 'flows_sessions_by_market' and k[1] in MARKETS:
            return self._fact(leaf, SESSIONS, False, 'ka', ('ka', 'flows_sessions', 'n'), k[1], 'flows_sessions')
        if k == ('sessions',):
            return self._fact(leaf, SESSIONS, False, 'ka', ('ka', 'sessions', 'n'), '', 'sessions')
        if len(k) == 3 and k[0] == 'industry' and k[2] in ('pct', 'sessions', 'rank'):
            out = self.industry_outliers(k[1])
            if out:
                d, v = out[0]
                raise Miss('칸 무효', f'업종 {k[1]} 의 {d} 세션값 {v:+.2f}% 가 이상값(|x|>{OUTLIER:g})이다')
            if k[2] == 'pct':
                return self._fact(leaf, F.PCT, True, 'ka', ('ka', 'industry', 'pct'), k[1], 'pct')
            if k[2] == 'sessions':
                return self._fact(leaf, SESSIONS | F.COUNT_ANY, False, 'ka', ('ka', 'industry', 'sessions'), k[1],
                                  'sessions')
            return self._fact(leaf, RANK, False, 'ka', ('ka', 'industry', 'rank'), k[1], 'rank')
        raise Miss('칸 없음', '주간 집계 스키마 표에 없는 경로')

    def industry_outliers(self, name=None):
        """[(날짜, 값)] — 세션 업종값 |x| > OUTLIER. name 이 없으면 [(날짜, 업종, 값)] 전부."""
        out = []
        for d in sorted(self.sessions()):
            ind = self.sessions()[d].get('industry') or {}
            for n, v in ind.items():
                if (name is None or _key(n) == _key(name)) and _num(v) and abs(v) > OUTLIER:
                    out.append((d, v) if name is not None else (d, n, v))
        return out

    @staticmethod
    def _at(path):
        body, at, d = path.strip().rpartition('@')
        if not at or not _DAY.fullmatch(d):
            raise Miss('칸 없음', '원장 칸은 「경로@YYYY-MM-DD」')
        return body, d

    def flow(self, mk, side, d):
        """(억원 값, 표지) | (None, '') — 세션 원장 → 다시 받은 확정치 → 주 끝 당일 잠정."""
        ss = self.sessions()
        v = ((ss.get(d) or {}).get('flows') or {}).get(mk, {}).get(side) if isinstance(ss.get(d), dict) else None
        if _num(v):
            return v, ''
        for sd in sorted(ss, reverse=True):
            ex = ((ss[sd].get('extra_flows') or {}).get(d) or {}).get(mk) or {}
            if _num(ex.get(side)):
                return ex[side], ''
        if d == self.date:
            blk = (self.flows_file() or {}).get(mk) or {}
            if blk.get('latest_date') == d and blk.get('flows_provisional') is True:
                row = next((r for r in blk.get('rows') or [] if isinstance(r, dict) and r.get('date') == d), None)
                if row and _num(row.get(side)):
                    return row[side], PROVISIONAL
        return None, ''

    def _ks(self, path):
        body, d = self._at(path)
        if d > self.date:
            raise Miss('칸 무효', f'세션 날짜 {d} 가 주 끝({self.date}) 뒤다')
        parts = body.split('.')
        if len(parts) == 3 and parts[0] == 'flows' and parts[1] in MARKETS and parts[2] in SIDES:
            v, note = self.flow(parts[1], parts[2], d)
            if v is None:
                raise Miss('칸 없음', f'{d} {parts[1]} {parts[2]} 수급 값이 세션 원장·kr_flows.json 에 없다')
            return self._fact(v, KRW, True, 'ks', ('ks', 'flows', parts[2]), parts[1], f'{parts[2]}@{d}',
                              scale=1e8, note=note)
        if len(parts) >= 2 and parts[0] == 'industry':
            name = '.'.join(parts[1:])
            ind = (self.sessions().get(d) or {}).get('industry') or {}
            hit = [k for k in ind if _key(k) == _key(name)]
            if len(hit) != 1 or not _num(ind[hit[0]]):
                raise Miss('칸 없음', f'{d} 세션에 업종 {name} 값이 없다')
            v = ind[hit[0]]
            if abs(v) > OUTLIER:
                raise Miss('칸 무효', f'{d} 업종 {hit[0]} 세션값 {v:+.2f}% 가 이상값(|x|>{OUTLIER:g})이다')
            return self._fact(v, F.PCT, True, 'ks', ('ks', 'industry', 'pct'), hit[0], f'pct@{d}')
        raise Miss('칸 없음', '세션 칸은 ks:flows.<시장>.<주체>@D 또는 ks:industry.<업종>@D')

    def _ledger_idx(self, d):
        if d > self.date:
            raise Miss('칸 무효', f'원장 날짜 {d} 가 주 끝({self.date}) 뒤다')
        rows = self.rows()
        if rows is None:
            raise Miss('칸 무효', '원장 history/kr_market.jsonl 을 읽지 못했다')
        idx = next((i for i, r in enumerate(rows) if r['report_date'] == d), None)
        if idx is None:
            raise Miss('칸 없음', f'원장에 {d} 행이 없다')
        return idx, rows

    @staticmethod
    def _close(row, name):
        v = (row.get('indices') or {}).get(name)
        return v if _num(v) and v > 0 else None

    def _kl(self, path):
        body, d = self._at(path)
        name, _, fld = body.rpartition('.')
        if name not in MARKETS or fld not in ('close', 'pct'):
            raise Miss('칸 없음', '지수 원장 칸은 kl:<KOSPI|KOSDAQ>.close|pct@D')
        idx, rows = self._ledger_idx(d)
        v = self._close(rows[idx], name)
        if v is None:
            raise Miss('칸 없음', f'원장 {d} 행에 {name} 종가가 없다')
        if fld == 'close':
            return self._fact(v, F.IDX, False, 'kl', ('kl', 'close', 'close'), name, f'close@{d}')
        if idx == 0:
            raise Miss('칸 없음', '원장 첫 행 — 앞 행이 없어 하루 등락을 잴 수 없다')
        p = self._close(rows[idx - 1], name)
        if p is None:
            raise Miss('칸 없음', f'원장 앞 행에 {name} 종가가 없다')
        return self._fact((v / p - 1) * 100, F.PCT, True, 'kl', ('kl', 'pct', 'pct'), name, f'pct@{d}')

    # ── 센 값 ──
    def _dv(self, expr):
        m = re.fullmatch(r'([a-z]+)\((.*)\)', expr.strip())
        if not m:
            raise Miss('칸 없음', '계산값 꼴이 아니다 — dv:연산(인자,…)')
        op, args = m.group(1), [a.strip() for a in m.group(2).split(',')]
        if op != 'streak':
            raise Miss('칸 없음', f'KR 주간 글의 계산값은 streak 뿐이다 — 「{op}」')
        if len(args) != 3 or not _DAY.fullmatch(args[2]):
            raise Miss('칸 없음', 'streak 은 (ks:flows.시장.주체, buy|sell, D) 또는 (kl:지수, up|down, D)')
        src, way, d = args
        idx, rows = self._ledger_idx(d)
        mf = re.fullmatch(r'ks:flows\.(KOSPI|KOSDAQ)\.(foreign|institution|individual)', src)
        mi = re.fullmatch(r'kl:(KOSPI|KOSDAQ)', src)
        if mf and way in ('buy', 'sell'):
            mk, side = mf.groups()
            n, i = 0, idx
            while True:
                day = rows[i]['report_date']
                v, _ = self.flow(mk, side, day)
                if v is None:
                    raise Miss('칸 없음', f'{day} {mk} {side} 수급 값이 없다 — 연속을 셀 수 없다')
                if not ((v > 0) if way == 'buy' else (v < 0)):
                    break
                n += 1
                if i == 0:
                    raise Miss('칸 없음', '연속이 원장 첫 행에 닿았다 — 그 앞을 알 수 없다')
                i -= 1
            asset = f'{mk}.{side}'
        elif mi and way in ('up', 'down'):
            name = mi.group(1)
            n, i = 0, idx
            while True:
                if i == 0:
                    raise Miss('칸 없음', '연속이 원장 첫 행에 닿았다 — 그 앞을 알 수 없다')
                v, p = self._close(rows[i], name), self._close(rows[i - 1], name)
                if v is None or p is None:
                    raise Miss('칸 없음', f'원장 {rows[i]["report_date"]} 무렵 {name} 종가가 없다')
                if not ((v > p) if way == 'up' else (v < p)):
                    break
                n += 1
                i -= 1
            asset = name
        else:
            raise Miss('칸 없음', 'streak 은 (ks:flows.시장.주체, buy|sell, D) 또는 (kl:지수, up|down, D)')
        self.dv_used.append(f'streak({",".join(args)})')
        return self._fact(n, SESSIONS | F.COUNT_ANY, False, 'dv', ('dv', 'streak'), asset, 'streak')


def end_date(datadir, key):
    """집계의 end_date — 주간 글의 날짜(CLI 가 `--key` 만 받을 때). 못 읽으면 None."""
    a = _load(os.path.join(datadir, 'weekly', f'{key}.json'))
    return a.get('end_date') if isinstance(a, dict) else None

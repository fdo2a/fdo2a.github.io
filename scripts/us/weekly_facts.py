"""US 주간 인사이트 칸 풀이기 — `data-ref="별칭:경로"` 를 주간 집계·진단·원장 값으로 (2026-12-01, 숫자는 코드가 채운다 US 주간).

틀은 `us/facts.py` 그대로다(`Fact`·`Miss`·키 맞춤). **스키마 표에 없는 경로는 칸이 아니다**(「칸 없음」). 칸은 셋:
- `wa:` 주간 집계 `data/weekly/<KEY>.json` — 지수·업종·환율·원자재·메모리·AI 인프라의 `pct·start·end`, 두 바스켓의
  `basket_pct`, 금리 `start·end·chg_bp`, `sessions`. 집계 `key == KEY` 이고 `complete` 가 참일 때만(아니면 「칸 무효」).
- `wi:` 진단 `data/weekly_ext/<KEY>.insight.json` — 이례 움직임·관계표·포지션·연준 선물의 숫자 칸. 진단의 `key`·`end_date`
  가 집계와 같을 때만.
- `wl:` 원장 `data/history/market.jsonl` — 그날 종가 `wl:<묶음>.<자산>.close@YYYY-MM-DD` 와 하루 등락
  `wl:<묶음>.<자산>.pct@YYYY-MM-DD`(= 그날 종가 / 바로 앞 원장 행 종가 − 1). 원장 첫 행·주 끝 뒤 날짜는 칸이 아니다.
**집계 파일은 바꾸지 않는다**(period_gate 허용 집합·일본 주간·스코어카드가 그대로 읽는다) — 하루 값은 원장을 직접 읽는다.
글 날짜는 집계 `end_date` 다. 모든 칸의 관측일을 그 날로 둔다 — 주간 글의 날짜는 문장이 쓰고(E 규칙이 대조한다),
채우기가 「(M월 D일 기준)」을 찍지 않게.

센 값(`dv:`): `streak(wl:<묶음>.<자산>, up|down, D)` = D 에서 거꾸로 같은 방향으로 움직인 원장 행 수(원장 첫 행에 닿으면
칸 없음), `count(wa:<묶음>[,필드,비교문턱])`·`count(wi:anomalies[,필드,비교문턱])`, `rank(wa:<묶음>,필드,자산)`(큰 값 1위).
설계: docs/superpowers/specs/2026-11-20-number-sources.md §19 「US 주간」
"""
import json
import os
import re

from us import facts as F
from us.facts import Fact, Miss, _key, _num

PRICE = ('indices', 'sectors', 'fx', 'commodities', 'memory', 'ai_infra')
BASKETS = ('memory', 'ai_infra')
SESSIONS = frozenset({'', '거래일', '일'})
# 진단 목록 항목을 고르는 이름 칸 — 이례(name)·포지션(label)·선물(month)
SEL = ('name', 'label', 'month', 'code')
_DAY = re.compile(r'\d{4}-\d{2}-\d{2}')


def level_units(group, asset):
    if group == 'indices':
        return F.IDX
    if group == 'fx':
        return F.FX_UNITS.get(asset, F.NUM)
    if group in ('sectors', 'commodities'):
        return F.USD
    return F.CUR.get(asset, F.NUM)


class Book:
    """한 주간 글의 자료 — `datadir`(레포 `data`)의 집계·진단·원장 + 기간 키. `agg`·`insight` 를 주면 파일 대신 그것을 쓴다
    (check_period 가 게이트에 넘긴 그 판으로 칸을 다시 풀 때)."""

    def __init__(self, datadir, key, agg=None, insight=None, ledger_rows=None):
        self.datadir, self.key = datadir, key
        self._agg, self._insight, self._rows = agg, insight, ledger_rows
        self.dv_used = []
        self.cycle = None
        self.news_slots = False

    # ── 파일 ──
    def agg(self):
        if self._agg is None:
            self._agg = _load(os.path.join(self.datadir, 'weekly', f'{self.key}.json'))
        return self._agg if isinstance(self._agg, dict) else None

    def insight(self):
        if self._insight is None:
            self._insight = _load(os.path.join(self.datadir, 'weekly_ext', f'{self.key}.insight.json'))
        return self._insight if isinstance(self._insight, dict) else None

    def rows(self):
        if self._rows is None:
            try:
                with open(os.path.join(self.datadir, 'history', 'market.jsonl'), encoding='utf-8') as fh:
                    self._rows = [json.loads(line) for line in fh if line.strip()]
            except (OSError, ValueError):
                self._rows = False
            if self._rows:
                self._rows = sorted((r for r in self._rows if isinstance(r, dict)
                                     and isinstance(r.get('report_date'), str)), key=lambda r: r['report_date'])
        return self._rows or None

    @property
    def date(self):
        a = self.agg()
        return a.get('end_date') if a else None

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

    def _fact(self, value, units, signed, alias, group, asset, fld, conv=None):
        return Fact(float(value), units, signed, self.date, 'current', '', alias, group, asset, fld, 1.0, conv or {})

    # ── 칸 ──
    def resolve(self, name):
        alias, _, path = name.partition(':')
        if alias == 'dv':
            return self._dv(path)
        if alias not in ('wa', 'wi', 'wl'):
            raise Miss('칸 없음', f'주간 글의 별칭은 wa·wi·wl·dv 뿐이다 — 「{alias}」')
        bad = self._agg_bad()
        if bad:
            raise Miss('칸 무효', bad)
        if alias == 'wa':
            return self._wa(path)
        if alias == 'wi':
            return self._wi(path)
        return self._wl(path)

    def _wa(self, path):
        keys, leaf, parents = F._walk(self.agg(), path, fields=())
        if not _num(leaf):
            raise Miss('칸 없음', '값이 숫자가 아니다')
        k = tuple(keys)
        if len(k) == 3 and k[0] in PRICE:
            g, asset, f = k
            if f == 'pct':
                from us.period import precise_pct
                leaf = precise_pct(parents[-1], self.key)
                return self._fact(leaf, F.PCT, True, 'wa', ('wa', g, f), asset, f)
            if f in ('start', 'end'):
                return self._fact(leaf, level_units(g, asset), False, 'wa', ('wa', g, f), asset, f)
        if len(k) == 2 and k[0] in BASKETS and k[1] == 'basket_pct':
            return self._fact(leaf, F.PCT, True, 'wa', ('wa', k[0], 'basket_pct'), k[0], 'basket_pct')
        if len(k) == 3 and k[0] == 'yields':
            if k[2] in ('start', 'end'):
                return self._fact(leaf, F.PCT, False, 'wa', ('wa', 'yields', k[2]), k[1], k[2])
            if k[2] == 'chg_bp':
                return self._fact(leaf, F.BP, True, 'wa', ('wa', 'yields', 'chg_bp'), k[1], 'chg_bp')
        if k == ('sessions',):
            return self._fact(leaf, SESSIONS, False, 'wa', ('wa', 'sessions', 'sessions'), '', 'sessions')
        raise Miss('칸 없음', '주간 집계 스키마 표에 없는 경로')

    def _wi(self, path):
        ins = self.insight()
        if ins is None:
            raise Miss('칸 무효', f'진단 weekly_ext/{self.key}.insight.json 을 읽지 못했다')
        if ins.get('key') != self.key or ins.get('end_date') != self.date:
            raise Miss('칸 무효', '진단의 key·end_date 가 집계와 다르다')
        keys, leaf, parents = F._walk(ins, path, fields=SEL)
        if not _num(leaf):
            raise Miss('칸 없음', '값이 숫자가 아니다')
        k = tuple(keys)
        row = parents[-1] if parents and isinstance(parents[-1], dict) else {}
        if len(k) == 3 and k[:2] == ('anomalies', '[]'):
            u = {'bp': F.BP, '%': F.PCT}.get(row.get('unit'))
            if k[2] in ('move', 'vol') and u is not None:
                return self._fact(leaf, u, k[2] == 'move', 'wi', ('wi', 'anomalies', k[2]), row.get('name', ''), k[2])
            if k[2] == 'z':
                return self._fact(leaf, F.RATIO, True, 'wi', ('wi', 'anomalies', 'z'), row.get('name', ''), 'z')
        if len(k) == 2 and k[0] == 'regime':
            f = k[1]
            if f in ('d2y_bp', 'd10y_bp', 'd2s10s_bp', 'jgb2y_bp', 'usjp_2y_spread_chg_bp'):
                return self._fact(leaf, F.BP, True, 'wi', ('wi', 'regime', f), '', f)
            if f in ('growth_minus_value', 'nasdaq_minus_russell', 'sector_spread'):
                return self._fact(leaf, F.PP, True, 'wi', ('wi', 'regime', f), '', f)
            if f in ('dxy_pct', 'usdjpy_pct'):
                return self._fact(leaf, F.PCT, True, 'wi', ('wi', 'regime', f), '', f)
        if len(k) == 3 and k[0] == 'regime' and k[1] == 'corr' and k[2] in ('now', 'prev'):
            return self._fact(leaf, F.NUM, True, 'wi', ('wi', 'corr', k[2]), '', k[2])
        if len(k) == 3 and k[0] == 'regime' and k[1] in ('sector_best', 'sector_worst') and k[2] == 'pct':
            return self._fact(leaf, F.PCT, True, 'wi', ('wi', k[1], 'pct'), row.get('name', ''), 'pct')
        if len(k) == 3 and k[:2] == ('positioning', '[]'):
            if k[2] in ('lev_net', 'lev_net_chg', 'nc_net'):
                return self._fact(leaf, F.NUM, True, 'wi', ('wi', 'positioning', k[2]), row.get('label', ''), k[2])
            if k[2] == 'pct_3y':
                return self._fact(leaf, F.NUM, False, 'wi', ('wi', 'positioning', 'pct_3y'), row.get('label', ''), 'pct_3y')
        if k == ('fed', 'effr'):
            return self._fact(leaf, F.PCT, False, 'wi', ('wi', 'fed', 'effr'), '', 'effr')
        if len(k) == 4 and k[:3] == ('fed', 'contracts', '[]'):
            if k[3] == 'implied':
                return self._fact(leaf, F.PCT, False, 'wi', ('wi', 'fed', 'implied'), row.get('month', ''), 'implied')
            if k[3] in ('bp_vs_effr', 'chg_1w_bp'):
                return self._fact(leaf, F.BP, True, 'wi', ('wi', 'fed', k[3]), row.get('month', ''), k[3])
        raise Miss('칸 없음', '진단 스키마 표에 없는 경로')

    def _ledger_at(self, path):
        """`<묶음>.<자산>.<필드>@D` → (묶음, 자산, 필드, D, 행 번호, 행들)."""
        body, at, d = path.strip().rpartition('@')
        if not at or not _DAY.fullmatch(d):
            raise Miss('칸 없음', '원장 칸은 「묶음.자산.필드@YYYY-MM-DD」')
        parts = body.split('.')
        if len(parts) < 3:
            raise Miss('칸 없음', '원장 칸은 「묶음.자산.필드@YYYY-MM-DD」')
        g, fld, asset = parts[0], parts[-1], '.'.join(parts[1:-1])
        if d > self.date:
            raise Miss('칸 무효', f'원장 날짜 {d} 가 주 끝({self.date}) 뒤다')
        rows = self.rows()
        if rows is None:
            raise Miss('칸 무효', '원장 history/market.jsonl 을 읽지 못했다')
        idx = next((i for i, r in enumerate(rows) if r['report_date'] == d), None)
        if idx is None:
            raise Miss('칸 없음', f'원장에 {d} 행이 없다')
        return g, asset, fld, d, idx, rows

    @staticmethod
    def _close(row, g, asset):
        grp = row.get(g)
        if not isinstance(grp, dict):
            return None, None
        hit = [k for k in grp if _key(k) == _key(asset)]
        if len(hit) != 1 or not _num(grp[hit[0]]):
            return None, None
        return hit[0], grp[hit[0]]

    def _wl(self, path):
        g, asset, fld, d, idx, rows = self._ledger_at(path)
        if g not in PRICE + ('yields',):
            raise Miss('칸 없음', f'원장 묶음 「{g}」 은 칸이 아니다')
        name, v = self._close(rows[idx], g, asset)
        if v is None:
            raise Miss('칸 없음', f'원장 {d} 행에 {g}.{asset} 값이 없다')
        if fld == 'close':
            units = F.PCT if g == 'yields' else level_units(g, name)
            return self._fact(v, units, False, 'wl', ('wl', g, 'close'), name, f'close@{d}')
        if fld == 'pct' and g != 'yields':
            if idx == 0:
                raise Miss('칸 없음', '원장 첫 행 — 앞 행이 없어 하루 등락을 잴 수 없다')
            _, p = self._close(rows[idx - 1], g, name)
            if not p:
                raise Miss('칸 없음', f'원장 앞 행에 {g}.{name} 값이 없다')
            return self._fact((v / p - 1) * 100, F.PCT, True, 'wl', ('wl', g, 'pct'), name, f'pct@{d}')
        raise Miss('칸 없음', '원장 칸 필드는 close·pct(금리는 close)')

    # ── 센 값 ──
    def _dv(self, expr):
        m = re.fullmatch(r'([a-z]+)\((.*)\)', expr.strip())
        if not m:
            raise Miss('칸 없음', '계산값 꼴이 아니다 — dv:연산(인자,…)')
        op, args = m.group(1), [a.strip() for a in m.group(2).split(',')]
        if any(a.startswith('dv:') for a in args):
            raise Miss('칸 없음', '계산값의 피연산자는 기본 칸만(깊이 1)')
        bad = self._agg_bad()
        if bad:
            raise Miss('칸 무효', bad)
        if op == 'streak':
            return self._streak(args)
        if op == 'count':
            return self._count(args)
        if op == 'rank':
            return self._rank(args)
        raise Miss('칸 없음', f'주간 글의 계산값은 streak·count·rank 뿐이다 — 「{op}」')

    def _streak(self, args):
        if len(args) != 3 or args[1] not in ('up', 'down') or not args[0].startswith('wl:'):
            raise Miss('칸 없음', 'streak 은 (wl:묶음.자산, up|down, YYYY-MM-DD)')
        g, asset, _, d, idx, rows = self._ledger_at(f'{args[0][3:]}.close@{args[2]}')
        if g not in PRICE + ('yields',):
            raise Miss('칸 없음', f'원장 묶음 「{g}」 은 칸이 아니다')
        n, i = 0, idx
        while True:
            if i == 0:
                raise Miss('칸 없음', '연속이 원장 첫 행에 닿았다 — 그 앞을 알 수 없다')
            _, v = self._close(rows[i], g, asset)
            _, p = self._close(rows[i - 1], g, asset)
            if v is None or p is None:
                raise Miss('칸 없음', f'원장 {rows[i]["report_date"]} 무렵 {g}.{asset} 값이 없다')
            if not ((v > p) if args[1] == 'up' else (v < p)):
                break
            n += 1
            i -= 1
        self.dv_used.append(f'streak({",".join(args)})')
        return self._fact(n, SESSIONS | F.COUNT_ANY, False, 'dv', ('dv', 'streak'), asset, 'streak')

    def _members(self, grp):
        alias, _, g = grp.partition(':')
        if alias == 'wa' and g in PRICE + ('yields',):
            rows = self.agg().get(g)
            if not isinstance(rows, dict):
                raise Miss('칸 없음', f'집계에 {g} 묶음이 없다')
            return [(k, v) for k, v in rows.items() if isinstance(v, dict)]
        if alias == 'wi' and g == 'anomalies':
            ins = self.insight()
            if ins is None or ins.get('key') != self.key or ins.get('end_date') != self.date:
                raise Miss('칸 무효', '진단을 읽지 못했거나 집계와 다른 주다')
            return [(r.get('name', ''), r) for r in ins.get('anomalies') or [] if isinstance(r, dict)]
        raise Miss('칸 없음', 'count·rank 는 wa:<묶음> 또는 wi:anomalies')

    def _count(self, args):
        if len(args) not in (1, 3):
            raise Miss('칸 없음', 'count 는 (묶음) 또는 (묶음, 필드, 비교문턱)')
        rows = self._members(args[0])
        if not rows:
            raise Miss('칸 없음', '묶음이 비었다')
        if len(args) == 1:
            n = len(rows)
        else:
            m = re.fullmatch(r'(>=|<=|>|<)\s*(-?\d+(?:\.\d+)?)', args[2])
            if not m:
                raise Miss('칸 없음', 'count 의 조건은 >·>=·<·<= 와 숫자')
            cmp, thr = m.group(1), float(m.group(2))
            n = 0
            for name, row in rows:
                v = row.get(args[1])
                if not _num(v):
                    raise Miss('칸 없음', f'{name} 의 {args[1]} 가 숫자가 아니다')
                n += {'>': v > thr, '>=': v >= thr, '<': v < thr, '<=': v <= thr}[cmp]
        self.dv_used.append(f'count({",".join(args)})')
        return self._fact(n, F.COUNT_ANY, False, 'dv', ('dv', 'count'), '', 'count')

    def _rank(self, args):
        if len(args) != 3:
            raise Miss('칸 없음', 'rank 는 (묶음, 필드, 자산)')
        rows = self._members(args[0])
        vals = []
        for name, row in rows:
            v = row.get(args[1])
            if not _num(v):
                raise Miss('칸 없음', f'{name} 의 {args[1]} 가 숫자가 아니다')
            vals.append((name, v))
        target = [k for k, _ in vals if _key(k) == _key(args[2])]
        if len(target) != 1:
            raise Miss('칸 없음', '순위 자산이 묶음에 없다')
        order = sorted(vals, key=lambda kv: -kv[1])
        rank = 1 + next(i for i, (k, _) in enumerate(order) if k == target[0])
        self.dv_used.append(f'rank({",".join(args)})')
        return self._fact(rank, frozenset({'위', ''}), False, 'dv', ('dv', 'rank'), target[0], 'rank')


def _load(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return False


def end_date(datadir, key):
    """집계의 end_date — 주간 글의 날짜(CLI 가 `--key` 만 받을 때). 못 읽으면 None."""
    a = _load(os.path.join(datadir, 'weekly', f'{key}.json'))
    return a.get('end_date') if isinstance(a, dict) else None

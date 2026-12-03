"""일본 일간 ② — TOPIX-17 업종 기간별 수익률 막대(1일·1주·1개월·6개월·1년) (2026-12-02).

수집기가 후보를 만들 때 한 번 계산해 `facts.items` 에 `p.sector.<key>.<h>` 항목으로 넣는다(B 와 같은 길 —
끝점이 `--pin`·발행 스냅샷으로 얼어붙고 조립·게이트는 다시 계산하지 않는다).

끝점 값의 차례(날짜·업종마다):
1. 오늘(세션 S) — 후보 자신의 JPX 공식 종가. kabutore 는 쓰지 않는다.
2. 우리 기록 — `daily_b.History`(발행본 → schema 2 완결 후보 → 다음 날 JPX 분모). 있으면 언제나 이것.
3. 우리 원천끼리 어긋나 History 가 비운 칸 — kabutore 로 채우지 않는다(그 기간 막대를 싣지 않는다).
4. 우리 기록이 아예 없는 칸 — kabutore(kabutore.biz 업종지수 시계열) 의 그 날짜 값. 단, 그날 대조를 통과했을 때만.

대조(매 수집): 겹치는 날 17업종 값이 2자리에서 전부 같고(최소 MIN_OVERLAP 거래일), 달력 시작일 이후 kabutore 거래일
목록이 우리 휴장일 달력과 같고, 키가 정확히 17개일 것. 하나라도 어긋나면 그날 kabutore 는 쓰지 않는다 — 우리 기록만으로
되는 기간만 싣고 `p_diag` 에 이유 한 줄(발행은 막지 않는다).

Pure — 네트워크 없음(받기는 `collect_japan_daily.Live.kabutore_t17`).
"""
import json
import os
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from japan import daily_b as B
from japan import daily_index as IX

KT_URL = 'https://www.kabutore.biz/shisu/gyosyusisu.html'
# kabutore 의 TOPIX-17 이름 → 우리 업종 키(JPX 순서 그대로)
KT_NAMES = dict(zip(
    ('T17 食品', 'T17 エネルギー', 'T17 建設・資材', 'T17 素材・化学', 'T17 医薬品', 'T17 自動車・輸送機',
     'T17 鉄鋼・非鉄', 'T17 機械', 'T17 電機・精密', 'T17 情報通信・サービス', 'T17 電力・ガス', 'T17 運輸・物流',
     'T17 商社・卸売', 'T17 小売', 'T17 銀行', 'T17 金融(除銀行)', 'T17 不動産'),
    IX.SECTOR_KEYS))
# (키, 달력 일수 | None = 직전 세션, 표시 이름) — 미국 `collect_market_data.PERF_HORIZONS` 와 같은 기간
HORIZONS = (('1d', None, '1일'), ('1w', 7, '1주'), ('1m', 30, '1개월'), ('6m', 182, '6개월'), ('1y', 365, '1년'))
LABELS = {h: label for h, _, label in HORIZONS}
MIN_OVERLAP = 5
_CENT = Decimal('0.01')


class KabutoreShape(ValueError):
    """kabutore 쪽 모양이 기대와 다르다 — 그날 kabutore 를 쓰지 않는다."""


def _cent(v):
    return Decimal(repr(v)).quantize(_CENT, rounding=ROUND_HALF_UP)


def parse_kabutore(page):
    """업종지수 페이지(bytes|str) → {업종 키: {날짜: Decimal(2자리)}}. 모양이 다르면 KabutoreShape."""
    text = page.decode('utf-8', errors='replace') if isinstance(page, bytes) else page
    marks = [i for i in range(len(text)) if text.startswith('"topix17":', i)]
    if len(marks) != 1:
        raise KabutoreShape(f'"topix17" 표식이 {len(marks)}번 있다')
    try:
        raw, _ = json.JSONDecoder().raw_decode(text, marks[0] + len('"topix17":'))
    except ValueError as e:
        raise KabutoreShape(f'topix17 JSON 을 읽지 못했다 — {e}') from None
    if not isinstance(raw, dict) or set(raw) != set(KT_NAMES):
        got = sorted(raw) if isinstance(raw, dict) else type(raw).__name__
        raise KabutoreShape(f'업종 이름이 기대한 17개가 아니다: {got}')
    out = {}
    for name, key in KT_NAMES.items():
        series = raw[name]
        if not isinstance(series, dict) or not series:
            raise KabutoreShape(f'{name} 시계열이 비었다')
        col = {}
        for d, v in series.items():
            date.fromisoformat(d)
            if not B._finite(v) or v <= 0:
                raise KabutoreShape(f'{name} {d} 값이 숫자가 아니다: {v!r}')
            col[d] = _cent(v)
        out[key] = col
    return out


# ── 끝점 ────────────────────────────────────────────────────────────────

class Ends:
    """(날짜, 업종) 끝점을 한 번씩만 묻는다 — History 의 불일치 줄은 처음 물을 때만 생기므로 그때 기억한다."""

    def __init__(self, h):
        self.h = h
        self._memo = {}

    def own(self, s, key):
        """-> (값 | None, 출처 | None, 원천 불일치였나)."""
        k = (s, key)
        if k not in self._memo:
            before = len(self.h.mismatch)
            v, src = self.h.value(s, f'sector.{key}')
            self._memo[k] = (v, src, v is None and len(self.h.mismatch) > before)
        return self._memo[k]


def cal_from(hol):
    """휴장일 파일이 다루기 시작하는 날 — 목록의 가장 이른 해의 1월 1일."""
    years = sorted({d[:4] for d in hol})
    return f'{years[0]}-01-01' if years else None


def _trading_days(start, end, hol):
    """[start, end) 의 우리 거래일."""
    out, d, stop = [], date.fromisoformat(start), date.fromisoformat(end)
    while d < stop:
        if B.is_trading(d, hol):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def cross_check(kt, ends, session, hol):
    """-> (쓸 수 있나, diag 한 줄). 겹치는 날 값 전부 같음 + 달력 시작 뒤 거래일 목록 같음."""
    start = cal_from(hol)
    if not start:
        return False, 'kabutore 안 씀 — 휴장일 파일에 일본 휴장일이 없다'
    ours = _trading_days(start, session, hol)
    dates = {d for d in next(iter(kt.values())) if start <= d < session}
    for key, col in kt.items():
        mine = {d for d in col if start <= d < session}
        if mine != dates:
            return False, f'kabutore 안 씀 — 업종마다 날짜 목록이 다르다({IX.SECTOR_NAMES[key]})'
    if dates != set(ours):
        extra, missing = sorted(dates - set(ours)), sorted(set(ours) - dates)
        return False, (f'kabutore 안 씀 — {start} 이후 거래일 목록이 우리 휴장일 달력과 다르다'
                       f'(kabutore 에만 {extra[:3]}, 우리에만 {missing[:3]})')
    compared = 0
    for d in ours:
        row = []
        for key in IX.SECTOR_KEYS:
            v, _, _ = ends.own(d, key)
            if v is not None:
                row.append((key, v))
        for key, v in row:
            if _cent(v) != kt[key][d]:
                return False, (f'kabutore 안 씀 — 대조 불일치 {d} {IX.SECTOR_NAMES[key]} '
                               f'kabutore {kt[key][d]} / 공식 {v}')
        if len(row) == len(IX.SECTOR_KEYS):
            compared += 1
    if compared < MIN_OVERLAP:
        return False, f'kabutore 안 씀 — 공식 종가와 겹쳐 대조한 거래일이 {compared}일뿐이다(최소 {MIN_OVERLAP})'
    return True, f'kabutore 대조 통과 — 공식 종가와 겹치는 {compared}거래일 × 17업종 같음'


def anchor(session, prev, days, hol, kt_dates=None):
    """기간 h 의 기준일. 1일 = 직전 세션. 그 밖 = S − days 이하의 마지막 거래일 — 휴장일 파일이 다루는 날은 우리
    달력, 그보다 앞은 kabutore 날짜 목록(그날 대조를 통과했을 때만 넘긴다). 정할 수 없으면 None."""
    if days is None:
        return prev
    target = date.fromisoformat(session) - timedelta(days=days)
    start = cal_from(hol)
    if start and target.isoformat() >= start:
        while not B.is_trading(target, hol):
            target -= timedelta(days=1)
        return target.isoformat()
    if not kt_dates:
        return None
    earlier = [d for d in kt_dates if d <= target.isoformat()]
    return max(earlier) if earlier else None


# ── 계산 ────────────────────────────────────────────────────────────────

def _item(fid, session, value=None, direction=None, ends=None, why=None):
    out = {'field_id': fid, 'observation_date': session, 'value': value, 'unit': '%', 'source_id': 'p',
           'status': 'current' if value is not None else 'invalid'}
    if value is not None:
        out['direction'] = direction
        out['ends'] = ends
    else:
        out['why'] = why
    return out


def field_ids():
    return [f'p.sector.{key}.{h}' for h, _, _ in HORIZONS for key in IX.SECTOR_KEYS]


def all_invalid(session, why):
    return [_item(fid, session, why=why) for fid in field_ids()]


def compute(session, today, root, holidays_doc, kt=None, kt_err=None, seed=None):
    """-> (p. 항목 목록, diag 줄 목록). `kt` = parse_kabutore 결과 또는 None, `kt_err` = 받기·읽기 실패 사유."""
    hol, through = B.calendar(holidays_doc)
    if not through or session > through:
        why = f'휴장일 파일 범위 밖({through})'
        return all_invalid(session, why), [f'업종 기간 막대 계산 안 함 — {why}']
    ends = Ends(B.History(root, session, today, hol, seed))
    diag = []
    if kt is None:
        diag.append(f'kabutore 안 씀 — {kt_err or "받지 않았다"}')
        kt_ok = False
    else:
        kt_ok, line = cross_check(kt, ends, session, hol)
        diag.append(line)
    kt_dates = sorted(next(iter(kt.values()))) if kt_ok else None
    out = []
    for h, days, label in HORIZONS:
        a = anchor(session, today.get('prev_session'), days, hol, kt_dates)
        for key in IX.SECTOR_KEYS:
            fid = f'p.sector.{key}.{h}'
            now, src_now, _ = ends.own(session, key)
            if now is None:
                out.append(_item(fid, session, why=f'오늘 종가 없음({session})'))
                continue
            if a is None:
                out.append(_item(fid, session, why='기준일을 정할 수 없다(휴장일 파일 범위 앞)'))
                continue
            then, src, bad = ends.own(a, key)
            if then is None and bad:
                out.append(_item(fid, session, why=f'우리 원천끼리 어긋남({a})'))
                continue
            if then is None and kt_ok and a in kt[key]:
                then, src = float(kt[key][a]), 'kabutore'
            if then is None or then == 0:
                out.append(_item(fid, session, why=f'기준 값 없음({a})'))
                continue
            r = (B._dec(now) / B._dec(then) - 1) * 100
            out.append(_item(fid, session, B._q(r, '%'), IX.sign(r),
                             [B._end(a, then, src), B._end(session, now, src_now)]))
    for h, _, label in HORIZONS:
        missing = [it for it in out if it['field_id'].endswith(f'.{h}') and it['status'] != 'current']
        if missing:
            diag.append(f'{label} 막대 싣지 않음 — {len(missing)}개 업종 끝점 없음(예: {missing[0]["why"]})')
    return out, diag + [x for x in ends.h.mismatch if x not in diag]


# ── 읽기(조립·게이트) ───────────────────────────────────────────────────

def has_perf(d):
    """막대가 있는 스냅샷 = `facts.items` 에 `p.` 항목이 하나라도 있는 것. 옛 글은 전부 거짓 — 바이트 그대로."""
    return any(str(it.get('field_id', '')).startswith('p.')
               for it in ((d or {}).get('facts') or {}).get('items') or [])


def blocks(d):
    """-> [(h, 표시 이름, [(키, 값, 방향)])] — 17업종이 모두 current 인 기간만, HORIZONS 순서."""
    items = {it['field_id']: it for it in ((d or {}).get('facts') or {}).get('items') or []}
    out = []
    for h, _, label in HORIZONS:
        rows = [items.get(f'p.sector.{key}.{h}') for key in IX.SECTOR_KEYS]
        if all(r and r.get('status') == 'current' and r.get('value') is not None for r in rows):
            out.append((h, label, [(key, r['value'], r.get('direction')) for key, r in zip(IX.SECTOR_KEYS, rows)]))
    return out


def sources(d):
    """실린 기간의 기준 끝점 출처 집합 — 캡션의 kabutore 문장을 정한다."""
    items = {it['field_id']: it for it in ((d or {}).get('facts') or {}).get('items') or []}
    out = set()
    for h, _, _ in blocks(d):
        for key in IX.SECTOR_KEYS:
            e = items[f'p.sector.{key}.{h}'].get('ends') or []
            if e:
                out.add(e[0].get('from'))
    return out


def values(d):
    """{업종 키: {값(2자리 절댓값 문자열)}} — 게이트의 같은 문장 규칙이 쓴다."""
    out = {}
    for it in ((d or {}).get('facts') or {}).get('items') or []:
        fid = str(it.get('field_id', ''))
        if fid.startswith('p.sector.') and it.get('status') == 'current' and B._finite(it.get('value')):
            out.setdefault(fid.split('.')[2], set()).add(abs(it['value']))
    return out


def status_line(d):
    got = [label for _, label, _ in blocks(d)]
    return '업종 기간 막대 — ' + ('·'.join(got) if got else '실을 기간 없음')

"""일본 일간 ② 업종 기간 막대 — kabutore 읽기·대조·기준일·끝점 차례 (2026-12-02, 설계 v3).

실제 레포 자료(11/19-12/2 발행본·후보, 휴장일 파일)를 쓴다. kabutore 페이지는 커밋하지 않는다 — 시험의 kabutore 는
겹치는 날은 우리 공식 종가 그대로, 그 앞은 지어낸 값으로 만든다(12/02 실측: 실제 kabutore 102개 종가 = 공식).
"""
import copy
import json
import os
from datetime import date, timedelta
from decimal import Decimal

import pytest

from japan import daily_b as B
from japan import daily_index as IX
from japan import daily_perf as P

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
with open(os.path.join(ROOT, 'data', 'market_holidays.json'), encoding='utf-8') as _fh:
    HD = json.load(_fh)
HOL, _ = B.calendar(HD)
S = '2026-12-02'


def _snap(s=S):
    with open(os.path.join(ROOT, 'japan', 'data', 'daily', f'{s}.json'), encoding='utf-8') as fh:
        return json.load(fh)


def _kt(session=S, fake=Decimal('100.00')):
    """2025-11-01..session 의 kabutore 모양 — 우리 기록이 있는 날은 공식 값, 없는 날은 `fake`."""
    ends = P.Ends(B.History(ROOT, session, _snap(session), HOL))
    out = {k: {} for k in IX.SECTOR_KEYS}
    d = date(2025, 11, 1)
    while d.isoformat() <= session:
        if d.weekday() < 5 and (d.year < 2026 or B.is_trading(d, HOL)):
            for k in IX.SECTOR_KEYS:
                v, _, _ = ends.own(d.isoformat(), k)
                out[k][d.isoformat()] = P._cent(v) if v is not None else fake
        d += timedelta(days=1)
    return out


def _page(kt, extra=''):
    raw = {name: {d: float(v) for d, v in kt[key].items()} for name, key in P.KT_NAMES.items()}
    return ('<html><script>var x={"groups":{"a":{"2026-12-01":1.5}},"topix17":'
            + json.dumps(raw, ensure_ascii=False) + extra + ',"sector33":{}};</script></html>').encode('utf-8')


def _items(items):
    return {it['field_id']: it for it in items}


# ── 읽기 ─────────────────────────────────────────────────────────────────

def test_parse_rounds_floats_to_cents_and_maps_17_keys():
    kt = {k: {'2026-11-30': Decimal('482.14')} for k in IX.SECTOR_KEYS}
    page = _page(kt).replace(b'482.14', b'482.13999999999999')
    got = P.parse_kabutore(page)
    assert set(got) == set(IX.SECTOR_KEYS) and got['Topix17Food']['2026-11-30'] == Decimal('482.14')


def test_parse_refuses_other_shape():
    kt = {k: {'2026-11-30': Decimal('1.00')} for k in IX.SECTOR_KEYS}
    with pytest.raises(P.KabutoreShape):
        P.parse_kabutore(_page(kt).replace('T17 銀行'.encode(), 'T17 銀行業'.encode()))
    with pytest.raises(P.KabutoreShape):
        P.parse_kabutore(b'<html>no data</html>')


# ── 기준일 ───────────────────────────────────────────────────────────────

def test_anchor_dates_real_calendar():
    prev = _snap()['prev_session']
    assert P.anchor(S, prev, None, HOL) == '2026-12-01'
    assert P.anchor(S, prev, 7, HOL) == '2026-11-25'
    assert P.anchor(S, prev, 30, HOL) == '2026-11-02'
    assert P.anchor(S, prev, 182, HOL) == '2026-06-03'
    assert P.anchor('2026-11-30', '2026-11-27', 7, HOL) == '2026-11-20'
    # 1년 = 2025-12-02 — 휴장일 파일(2026-01-01 부터) 앞이라 kabutore 날짜 목록으로만
    assert P.anchor(S, prev, 365, HOL) is None
    assert P.anchor(S, prev, 365, HOL, ['2025-11-28', '2025-12-01', '2025-12-03']) == '2025-12-01'


# ── 대조 ─────────────────────────────────────────────────────────────────

def test_cross_check_passes_on_official_overlap():
    ends = P.Ends(B.History(ROOT, S, _snap(), HOL))
    ok, line = P.cross_check(_kt(), ends, S, HOL)
    assert ok and '대조 통과' in line


def test_cross_check_one_cent_off_rejects_whole_day():
    kt = _kt()
    kt['Topix17Bank']['2026-11-27'] += Decimal('0.01')
    ok, line = P.cross_check(kt, P.Ends(B.History(ROOT, S, _snap(), HOL)), S, HOL)
    assert not ok and '2026-11-27 은행' in line


def test_cross_check_missing_trading_day_rejects():
    kt = _kt()
    for col in kt.values():
        del col['2026-06-03']
    ok, line = P.cross_check(kt, P.Ends(B.History(ROOT, S, _snap(), HOL)), S, HOL)
    assert not ok and '거래일 목록' in line


# ── 계산 ─────────────────────────────────────────────────────────────────

def test_all_five_horizons_with_kabutore():
    items, diag = P.compute(S, _snap(), ROOT, HD, kt=_kt())
    it = _items(items)
    assert all(x['status'] == 'current' for x in items) and len(items) == 85
    food = _snap()['facts']['items']
    close = next(x['value'] for x in food if x['field_id'] == 'sector.Topix17Food.close')
    chg = next(x['value'] for x in food if x['field_id'] == 'sector.Topix17Food.chg_pct')
    assert it['p.sector.Topix17Food.1d']['value'] == chg                    # 1일 = 업종 표의 그날 등락률
    m = it['p.sector.Topix17Food.1m']
    assert m['ends'][0] == {'date': '2026-11-02', 'value': 100.0, 'from': 'kabutore'}
    assert m['value'] == B._q((B._dec(close) / Decimal('100') - 1) * 100, '%')
    w = it['p.sector.Topix17Food.1w']
    assert w['ends'][0]['date'] == '2026-11-25' and w['ends'][0]['from'] != 'kabutore'
    assert it['p.sector.Topix17Food.1y']['ends'][0]['date'] == '2025-12-02'
    assert any('대조 통과' in x for x in diag)


def test_kabutore_unavailable_keeps_own_horizons():
    items, diag = P.compute(S, _snap(), ROOT, HD, kt=None, kt_err='HTTP 403')
    d = {'facts': {'items': items}}
    assert [h for h, _, _ in P.blocks(d)] == ['1d', '1w']
    assert any('HTTP 403' in x for x in diag) and any('1개월 막대 싣지 않음' in x for x in diag)


def test_kabutore_mismatch_keeps_own_horizons_only():
    kt = _kt()
    kt['Topix17Food']['2026-12-01'] += Decimal('0.01')
    items, diag = P.compute(S, _snap(), ROOT, HD, kt=kt)
    assert [h for h, _, _ in P.blocks({'facts': {'items': items}})] == ['1d', '1w']
    assert any('대조 불일치' in x for x in diag)


def test_source_disagreement_not_filled_by_kabutore(tmp_path):
    """우리 원천끼리 어긋난 날(발행본 종가 ≠ 다음 날 분모)은 kabutore 가 있어도 비운다."""
    root = tmp_path
    for sub in ('data', os.path.join('japan', 'data', 'daily'), os.path.join('japan', 'data', 'daily', 'candidate'),
                os.path.join('japan', 'data', 'history')):
        os.makedirs(root / sub, exist_ok=True)
    (root / 'data' / 'market_holidays.json').write_text(json.dumps(HD), encoding='utf-8')
    src = os.path.join(ROOT, 'japan', 'data', 'daily')
    for f in os.listdir(src):
        if f.startswith('2026-1') and f.endswith('.json'):
            (root / 'japan' / 'data' / 'daily' / f).write_bytes(open(os.path.join(src, f), 'rb').read())
    p = root / 'japan' / 'data' / 'daily' / '2026-11-25.json'
    d = json.loads(p.read_text(encoding='utf-8'))
    for x in d['facts']['items']:
        if x['field_id'] == 'sector.Topix17Food.close':
            x['value'] = round(x['value'] + 1, 2)
    p.write_text(json.dumps(d, ensure_ascii=False), encoding='utf-8')
    kt = _kt()
    items, diag = P.compute(S, _snap(), str(root), HD, kt=kt)
    it = _items(items)
    assert it['p.sector.Topix17Food.1w']['status'] == 'invalid' and '어긋남' in it['p.sector.Topix17Food.1w']['why']
    assert any('B 원천 불일치' in x for x in diag)
    # 비운 칸은 대조에서도 건너뛴다(값이 없다) — 다른 날·업종은 kabutore 로 그대로 간다
    assert it['p.sector.Topix17Food.1m']['ends'][0]['from'] == 'kabutore'


def test_out_of_calendar_all_invalid():
    hd = copy.deepcopy(HD)
    hd['jp']['valid_through'] = '2026-11-30'
    items, diag = P.compute(S, _snap(), ROOT, hd, kt=_kt())
    assert all(x['status'] == 'invalid' for x in items) and '범위 밖' in diag[0]


def test_has_perf_and_old_snapshot():
    assert not P.has_perf(_snap())
    items, _ = P.compute(S, _snap(), ROOT, HD, kt=None, kt_err='x')
    assert P.has_perf({'facts': {'items': items}})


def test_collector_fetch_failure_keeps_own_horizons():
    import collect_japan_daily as C

    class NoKabutore:
        def kabutore_t17(self):
            raise OSError('HTTP Error 403: Forbidden')

    d = _snap()
    d['facts']['items'] = [x for x in d['facts']['items'] if not x['field_id'].startswith('p.')]
    C._add_perf(d, ROOT, S, NoKabutore())
    assert [h for h, _, _ in P.blocks(d)] == ['1d', '1w']
    assert any('403' in x for x in d['facts']['p_diag'])


def test_collector_uses_parsed_page():
    import collect_japan_daily as C

    class Fake:
        def kabutore_t17(self):
            return _page(_kt())

    d = _snap()
    C._add_perf(d, ROOT, S, Fake())
    assert len(P.blocks(d)) == 5 and any('대조 통과' in x for x in d['facts']['p_diag'])

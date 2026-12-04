"""매크로 지표 표(보강 ④ 1차) — 합성 자료."""
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

from common import xlsx_lite as X  # noqa: E402
from japan import daily_board as B  # noqa: E402

S = '2026-12-04'


def _cal(events, cov_from='2026-11-13', through='2027-01-29'):
    ids = sorted({r[3] for r in B.ROWS})
    return {'coverage': [{'id': i, 'from': cov_from, 'through': through} for i in ids],
            'events': [dict(date=d, cov=c, series=c, period=p, kind='release', name_ko=f'{c}({p})')
                       for d, c, p in events]}


def _months(start_y, start_m, vals):
    out, y, m = [], start_y, start_m
    for v in vals:
        out.append([f'{y}-{m:02d}', v])
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


# ── 파서 ─────────────────────────────────────────────────────────────

def _cpi_csv(rows, head=('類・品目', '総合', '生鮮食品を除く総合', '生鮮食品及びエネルギーを除く総合')):
    lines = [','.join(head), 'Group/Item,All,Less fresh,Less fresh energy', 'ウエイト(Weight),1,2,3']
    lines += [','.join(r) for r in rows]
    return '\n'.join(lines).encode('cp932')


def test_cpi_yoy_csv_reads_official_columns_by_name():
    raw = _cpi_csv([('202609', '2.9', '2.1', '2.4'), ('202610', '3.0', '2.2', '2.2'), ('197001', '7.8', '', '')])
    got = B.cpi_yoy_csv(raw)
    assert got['core'] == [['2026-09', 2.1], ['2026-10', 2.2]]
    assert got['corecore'] == [['2026-09', 2.4], ['2026-10', 2.2]]


def test_cpi_yoy_csv_missing_column_fails_loudly():
    raw = _cpi_csv([('202610', '3.0', '2.2')], head=('類・品目', '総合', '生鮮食品を除く総合'))
    with pytest.raises(ValueError, match='生鮮食品及びエネルギー'):
        B.cpi_yoy_csv(raw)


def _lf(rows):
    head = [['年　月', '', '', '', '労働力人口'] + [''] * 14 + ['完全失業率（％）']]
    return X.build({'季節調整値': head + rows, '原数値': [['x']]})


def _lf_row(first, mon, v):
    return [first, f'{mon}月', 'x', '', '6900'] + [''] * 14 + [v]


def test_unemp_year_from_feb_row_and_era_on_jan():
    raw = _lf([_lf_row('令和 7年', 1, 2.5), _lf_row('2025', 2, 2.4), _lf_row('', 12, 2.6),
               _lf_row('令和 8年', 1, 2.7), _lf_row('2026', 2, 2.6), _lf_row('', 10, 2.4), _lf_row('', 11, '')])
    got = B.unemp_xlsx(raw)
    assert got == [['2025-01', 2.5], ['2025-02', 2.4], ['2025-12', 2.6], ['2026-01', 2.7], ['2026-02', 2.6],
                   ['2026-10', 2.4]]


def test_unemp_needs_sheet_and_column():
    with pytest.raises(ValueError, match='季節調整値'):
        B.unemp_xlsx(X.build({'原数値': [['x']]}))
    with pytest.raises(ValueError, match='完全失業率'):
        B.unemp_xlsx(X.build({'季節調整値': [['年月', '', '労働力人口']]}))


def test_iip_mom_from_level_with_preliminary_prefix():
    raw = X.build({'生産': [['項目'], ['', '', '時系列コード', '1', '2', '3'],
                            ['品目番号', '品目名称', 'ウエイト', '202608', '202609', 'p 202610'],
                            ['1000000000', '鉱工業', '10000', 101.9, 103.9, 102.2]]})
    assert B.iip_xlsx(raw) == [['2026-09', 2.0], ['2026-10', -1.6]]


def test_iip_requires_mining_row():
    raw = X.build({'生産': [['品目番号', '品目名称', 'w', '202610'], ['1100000000', '製造工業', '1', 1]]})
    with pytest.raises(ValueError, match='鉱工業'):
        B.iip_xlsx(raw)


def test_xlsx_lite_skips_furigana():
    import io
    import zipfile
    raw = X.build({'s': [['実数']]})
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as zin, zipfile.ZipFile(buf, 'w') as zout:
        for n in zin.namelist():
            data = zin.read(n)
            if n == 'xl/sharedStrings.xml':
                data = data.replace(b'<t>\xe5\xae\x9f\xe6\x95\xb0</t>',
                                    '<t>実数</t><rPh sb="0" eb="2"><t>ジッスウ</t></rPh>'.encode())
            zout.writestr(n, data)
    assert X.read(buf.getvalue())['s'] == [['実数']]


def test_yoy_and_rounding_half_up():
    lvl = [['2025-10', 127.7], ['2026-10', 136.8], ['2025-11', 100.0], ['2026-11', 99.0]]
    assert B.yoy(lvl) == [['2026-10', 7.1], ['2026-11', -1.0]]
    assert (B.r1(0.25), B.r1(-1.55), B.r1(2.04)) == (0.3, -1.6, 2.0)


# ── 표 줄 ─────────────────────────────────────────────────────────────

def test_release_day_value_is_today_and_trend_old_to_recent():
    cal = _cal([('2026-12-01', 'labour_force', '2026-10')])
    pts = _months(2026, 5, [2.5, 2.5, 2.4, 2.5, 2.4, 2.4])
    r = B.board_row('unemp', pts, cal, '2026-12-01')
    assert (r['status'], r['period'], r['value'], r['prev_period'], r['prev_value']) == \
        ('ok', '2026-10', 2.4, '2026-09', 2.4)
    assert (r['avg_prior'], r['avg_recent']) == (2.5, 2.4)
    assert r['released_on'] == '2026-12-01' and r['today'] is True


def test_release_day_source_not_updated_is_pending_with_old_value():
    cal = _cal([('2026-12-01', 'labour_force', '2026-10')])
    r = B.board_row('unemp', _months(2026, 8, [2.5, 2.4]), cal, '2026-12-01')
    assert r['status'] == 'pending' and r['period'] == '2026-09' and r['value'] == 2.4
    assert r['today'] is False


def test_source_stalled_after_release_day_fails():
    cal = _cal([('2026-12-01', 'labour_force', '2026-10')])
    r = B.board_row('unemp', _months(2026, 8, [2.5, 2.4]), cal, '2026-12-04')
    assert r['status'] == 'failed' and r['value'] is None and '멈췄다' in r['why']


def test_source_newer_than_calendar_fails():
    cal = _cal([('2026-11-30', 'industrial_production', '2026-10')])
    r = B.board_row('iip', _months(2026, 10, [1.0, -0.5]), cal, S)
    assert r['status'] == 'failed' and '새롭다' in r['why']


def test_no_past_row_in_window_means_no_check():
    cal = _cal([('2026-12-14', 'tankan', '2026Q4')])
    r = B.board_row('tankan', [['2026Q2', 22.0], ['2026Q3', 24.0]], cal, S)
    assert (r['status'], r['period'], r['value'], r['prev_value']) == ('ok', '2026Q3', 24, 22)
    assert r['released_on'] is None and r['avg_recent'] is None and r['unit'] == ''


def test_outside_window_no_check():
    cal = _cal([('2026-12-01', 'labour_force', '2026-10')], cov_from='2026-12-10')
    r = B.board_row('unemp', _months(2026, 8, [2.5, 2.4]), cal, S)
    assert r['status'] == 'ok' and r['period'] == '2026-09'


def test_error_row_fails_with_reason():
    r = B.board_row('cpi_core', None, _cal([]), S, err='파일 이름이 다르다')
    assert r['status'] == 'failed' and r['why'] == '파일 이름이 다르다' and r['value'] is None


def test_trend_needs_six_consecutive_months():
    pts = _months(2026, 5, [1, 2, 3, 4, 5]) + [['2026-11', 6]]
    r = B.board_row('m2', pts, _cal([]), S)
    assert r['avg_prior'] is None and r['avg_recent'] is None


def test_build_board_has_ten_rows_in_order():
    rows = B.build_board({}, {}, _cal([]), S)
    assert [r['id'] for r in rows] == list(B.IDS) and len(rows) == 10
    assert all(r['status'] == 'failed' for r in rows)


# ── 매크로 항목 펼치기 ─────────────────────────────────────────────────

def _board(**rows):
    out = []
    for rid in B.IDS:
        r = dict(id=rid, status='failed', period=None, value=None, prev_period=None, prev_value=None,
                 unit=B.SPEC[rid]['unit'])
        r.update(rows.get(rid) or {})
        out.append(r)
    return out


def test_national_cpi_event_expands_to_two_items():
    ev = [{'kind': 'release', 'series': 'cpi_national', 'period': '2026-10', 'name_ko': '전국 CPI(10월)'}]
    board = _board(cpi_core=dict(status='ok', period='2026-10', value=2.2, prev_period='2026-09',
                                 prev_value=2.1),
                   cpi_corecore=dict(status='pending', period='2026-09', value=2.4))
    items = B.board_items(ev, board, '2026-11-20')
    assert [i['board_id'] for i in items] == ['cpi_core', 'cpi_corecore']
    a, b = items
    assert (a['status'], a['value'], a['prev_value'], a['yoy'], a['unit']) == ('released', 2.2, 2.1, None, '%')
    assert b['status'] == 'pending'
    assert all(b[k] is None for k in ('value', 'prev_value', 'yoy', 'period', 'prev_period', 'unit'))


def test_failed_row_item_is_fetch_failed_and_tankan_unit_empty():
    ev = [{'kind': 'release', 'series': 'tankan', 'period': '2026Q4', 'name_ko': '단칸(12월 조사)'},
          {'kind': 'release', 'series': 'labour_force', 'period': '2026-11'}]
    board = _board(tankan=dict(status='ok', period='2026Q4', value=20, prev_period='2026Q3', prev_value=24))
    t, u = B.board_items(ev, board, '2026-12-14')
    assert t['status'] == 'released' and t['unit'] == '' and t['value'] == 20
    assert u['status'] == 'fetch_failed' and u['value'] is None


def test_event_without_series_stays_event_and_meetings_skipped():
    ev = [{'kind': 'release', 'series': None, 'name_ko': '무역통계(10월)'},
          {'kind': 'meeting', 'series': None, 'name_ko': 'BOJ 회의'}]
    items = B.board_items(ev, _board(), S)
    assert len(items) == 1 and items[0]['status'] == 'event' and 'board_id' not in items[0]


def test_has_board():
    assert B.has_board({'macro_board': [{}]}) and not B.has_board({}) and not B.has_board({'macro_board': []})

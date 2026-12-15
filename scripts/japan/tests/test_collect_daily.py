"""일본 일간 수집기 — 네트워크는 주입한다 (codex 설계 검토 #1·#3·#10)."""
import json
import os
from datetime import datetime, timezone

import pytest

import collect_japan_daily as C

S, P = '2026-10-26', '2026-10-23'
NK = ('Date of Data,Close,Open,High,Low\r\n"2026/10/23","62693.16","1","1","1"\r\n'
      '"2026/10/26","62189.65","1","1","1"\r\n')
JGB = ('Date,1Y,2Y,5Y,10Y,30Y\r\n2026/10/22,1.3,1.63,1.86,2.31,3.92\r\n'
       '2026/10/23,1.3,1.642,1.872,2.325,3.904\r\n')


def _fx_bars(v_prev, v_today):
    out = []
    for day, v in ((P, v_prev), (S, v_today)):
        out.append((f'{day}T16:20:00+09:00', v - 0.1))
        out.append((f'{day}T16:25:00+09:00', v))
    return out


class Fake:
    def __init__(self, **over):
        self.over = over
        self.calls = []

    def nikkei_csv(self):
        if 'nikkei_csv' in self.over:
            v = self.over['nikkei_csv']
            if isinstance(v, Exception):
                raise v
            return v
        return NK

    def quote(self, ticker):
        q = self.over.get('quote', {})
        if ticker in q:
            return q[ticker]
        if ticker == '^N225':
            return {'last': 62189.65, 'bar_date': S}
        return {'last': 100.0, 'bar_date': S}

    def daily_closes(self, ticker):
        return self.over.get('closes', {}).get(ticker) or [[P, 99.0], [S, float('nan')]]

    def splits(self, ticker):
        return self.over.get('splits', {}).get(ticker, [])

    def fx_bars(self, ticker):
        if self.over.get('fx_fail'):
            raise TimeoutError('fx')
        return _fx_bars(157.0, 157.55)

    def jgb_rows(self):
        from common import weekly_sources as WS
        return self.over.get('jgb_rows') or WS.parse_jgb_csv(JGB)

    def naver_bonds(self):
        if 'naver' not in self.over:
            raise RuntimeError('naver 미주입')
        return self.over['naver']

    def boj(self, db, code):
        if code == 'STRDCLUCON':
            d = self.over.get('call_date', 20261022)
            return {'RESULTSET': [{'SERIES_CODE': code, 'FREQUENCY': 'DAILY', 'UNIT': '%',
                                   'VALUES': {'SURVEY_DATES': [d], 'VALUES': [1.227]}}]}
        return {'RESULTSET': [{'SERIES_CODE': code, 'FREQUENCY': 'MONTHLY', 'UNIT': 'CY2020 average=100',
                               'VALUES': {'SURVEY_DATES': [202608, 202609], 'VALUES': [100.0, 101.0]}}]}

    def boj_codes(self):
        return {'cgpi': ('PR01', 'A'), 'sppi': ('PR02', 'B'), 'money_stock': ('MD02', 'C'),
                'monetary_base': ('MD01', 'D')}


CAL = {'checked_at': S, 'events': []}
NOW = datetime(2026, 10, 26, 8, 0, tzinfo=timezone.utc)


def _run(tmp_path, fake=None, **kw):
    return C.collect(S, P, fake or Fake(), NOW, root=str(tmp_path), calendar=CAL, **kw)


def test_complete_with_official_match(tmp_path):
    snap = _run(tmp_path)
    assert snap['complete'] and snap['indices']['nikkei']['value'] == 62189.65
    assert snap['indices']['nikkei']['chg_pct'] == -0.8
    assert snap['indices']['nikkei']['denom'] == {'date': P, 'value': 62693.16, 'source': 'nikkei_official'}
    assert os.path.exists(tmp_path / 'japan' / 'data' / 'daily' / 'candidate' / f'{S}.json')


def test_complete_false_when_official_missing(tmp_path):
    snap = _run(tmp_path, Fake(nikkei_csv=NK.split('"2026/10/26"')[0]))
    assert not snap['complete'] and snap['fetch_status']['nikkei'] != 'ok'


def test_fetch_failure_recorded_and_blocks_core(tmp_path):
    snap = _run(tmp_path, Fake(nikkei_csv=TimeoutError('nikkei')))
    assert not snap['complete'] and 'TimeoutError' in snap['fetch_status']['nikkei_csv']


def test_noncore_failure_drops_block_only(tmp_path):
    snap = _run(tmp_path, Fake(fx_fail=True))
    assert snap['complete'] and snap['fx'] == {} and 'fx' in snap['fetch_status']
    assert snap['fetch_status']['fx'] != 'ok'
    assert 'TimeoutError' in snap['fetch_status']['nikkei_intraday']
    assert 'am_first' not in snap['desk']['facts']


def test_stale_quote_excluded(tmp_path):
    # v2: 업종 ETF 수집은 없앴다 — 같은 규칙(세션 봉 없음 → 값 없음)을 개별주로 본다
    snap = _run(tmp_path, Fake(quote={'7203.T': {'last': 50000.0, 'bar_date': P}}))
    assert '7203' not in {r['code'] for r in snap['stocks']}


def test_snapshot_records_basis_and_times(tmp_path):
    snap = _run(tmp_path)
    fx = snap['fx']['usdjpy']
    assert fx['value'] == 157.55 and fx['basis'] == 'bar_end_1630_jst' and fx['chg_pct'] == 0.35
    assert snap['jgb']['10Y']['period'] == P and snap['jgb']['10Y']['chg_bp'] == 1.5
    assert snap['call_rate']['period'] == '2026-10-22'
    assert snap['ran_at'] and snap['session'] == S and snap['prev_session'] == P
    assert snap['calendar']['version'] and snap['cut'] == '16:30'
    assert snap['fx']['krw_per_100jpy']['multiplier'] == 100


def test_refuses_to_overwrite_published(tmp_path):
    pub = tmp_path / 'japan' / 'data' / 'daily'
    pub.mkdir(parents=True)
    (pub / f'{S}.json').write_text('{}', encoding='utf-8')
    with pytest.raises(C.AlreadyPublished):
        _run(tmp_path)


def test_macro_periods_carried(tmp_path):
    snap = _run(tmp_path)
    assert snap['macro_periods']['cgpi'] == '2026-09'


def test_reconcile_never_touches_published(tmp_path):
    pub = {'session': P, 'indices': {'nikkei': {'value': 62693.16}}}
    rows = C.reconcile(pub, {'^N225': [[P, 62693.16]]})
    assert rows == []
    rows = C.reconcile(pub, {'^N225': [[P, 62000.0]]})
    assert rows[0]['kind'] == 'mismatch' and rows[0]['field'] == 'indices.nikkei'
    assert json.dumps(pub) == json.dumps({'session': P, 'indices': {'nikkei': {'value': 62693.16}}})


def test_split_not_reapplied_to_adjusted_daily_bars(tmp_path):
    # codex 구현 검토 #10 — yfinance 일봉 분모는 이미 분할조정이다
    fake = Fake(quote={'7203.T': {'last': 82.0, 'bar_date': S}}, closes={'7203.T': [[P, 100.0]]},
                splits={'7203.T': [[S, 2.0]]})
    row = next(r for r in _run(tmp_path, fake)['stocks'] if r['code'] == '7203')
    assert row['chg_pct'] == -18.0


def test_jgb_month_boundary(tmp_path):
    rows = [{'date': '2026-09-30', '10Y': 2.8}, {'date': '2026-10-01', '10Y': 2.85}]
    snap = C.collect('2026-10-02', '2026-10-01', Fake(jgb_rows=rows, nikkei_csv=NK), NOW,
                     root=str(tmp_path), calendar=CAL)
    assert snap['jgb']['10Y']['chg_bp'] == 5.0


def test_call_rate_freshness_counts_jp_holidays(tmp_path):
    snap = C.collect('2026-09-25', '2026-09-24', Fake(call_date=20260918), NOW, root=str(tmp_path),
                     calendar=CAL, holidays=('2026-09-21', '2026-09-22', '2026-09-23'))
    assert snap['call_rate'] and snap['call_rate']['period'] == '2026-09-18'


def test_stocks_recorded_for_history(tmp_path):
    snap = _run(tmp_path)
    codes = {r['code'] for r in snap['stocks']}
    assert '7203' in codes and all(r['value'] == 100.0 for r in snap['stocks'])


def test_v2_snapshot_has_no_etf_fields(tmp_path):
    fake = Fake()
    snap = _run(tmp_path, fake)
    assert snap['schema'] == 2 and set(snap['indices']) == {'nikkei'}
    assert 'sectors' not in snap and 'sector_breadth' not in snap and 'topix_etf' not in json.dumps(snap)
    # JPX 를 주입하지 않은 Fake — 지수 수집 실패는 TOPIX·업종 invalid 로만 끝난다
    assert snap['facts']['blocks']['topix'] == 'invalid' and snap['complete']


# --- 네이버 당일 JGB (2026-10-29) ---------------------------------------------------------
NAVER_LV = {'2Y': (1.642, 1.660), '5Y': (1.872, 1.880), '10Y': (2.325, 2.350), '30Y': (3.904, 3.950)}
LATE = datetime(2026, 10, 26, 9, 30, tzinfo=timezone.utc)      # 18:30 JST


def _naver():
    return {t: {'result': [{'localTradedAt': f'{S}T15:25:00+09:00', 'closePrice': str(now),
                            'fluctuations': f'{now - prev:.4f}'},
                           {'localTradedAt': f'{P}T15:27:00+09:00', 'closePrice': str(prev)}]}
            for t, (prev, now) in NAVER_LV.items()}


def test_naver_jgb_is_same_session(tmp_path):
    snap = C.collect(S, P, Fake(naver=_naver()), LATE, root=str(tmp_path), calendar=CAL)
    assert snap['jgb']['10Y'] == {'value': 2.35, 'period': S, 'prev_period': P, 'chg_bp': 2.5,
                                  'unit': '%', 'source': 'naver'}
    assert snap['fetch_status']['jgb'] == 'ok' and snap['fetch_status']['jgb_naver'] == 'ok'
    assert snap['fetch_status']['jgb_mof_check'] == 'ok' and snap['jgb_recollect'] is False


def test_early_run_falls_back_to_mof_and_asks_recollect(tmp_path):
    snap = _run(tmp_path, Fake(naver=_naver()))                  # 17:00 JST
    assert snap['jgb']['10Y']['source'] == 'mof' and snap['jgb']['10Y']['period'] == P
    assert '확정' in snap['fetch_status']['jgb_naver'] and snap['jgb_recollect'] is True


def test_naver_failure_falls_back_to_mof_whole_block(tmp_path):
    snap = C.collect(S, P, Fake(), LATE, root=str(tmp_path), calendar=CAL)
    assert {r['source'] for r in snap['jgb'].values() if r} == {'mof'}
    assert 'naver' in snap['fetch_status']['jgb_naver'] and snap['jgb_recollect'] is False


def test_incomplete_mof_block_is_not_ok(tmp_path):
    from common import weekly_sources as WS
    rows = WS.parse_jgb_csv(JGB)
    rows[-1]['30Y'] = None
    snap = C.collect(S, P, Fake(jgb_rows=rows), LATE, root=str(tmp_path), calendar=CAL)
    assert snap['fetch_status']['jgb'].startswith('결측') and '30Y' in snap['fetch_status']['jgb']


def test_macro_rows_survive_boj_code_failure():
    # BOJ 코드 조회가 실패해도 오늘 일정 행은 남긴다 — 빈 표가 「오늘 일정에 발표 없음」으로 읽히지 않게
    # (2026-11-10 codex 구현 검토). 시계열 지표는 발표 여부를 모르므로 fetch_failed, 시계열 없는 발표는 event 행이다.
    class Boom:
        def boj_codes(self):
            raise TimeoutError('boj')
    today = [{'date': S, 'name_ko': '기업물가지수(10월)', 'kind': 'release', 'series': 'cgpi', 'period': '2026-10'},
             {'date': S, 'name_ko': 'BOJ 10월 회의 의견 요약', 'kind': 'release', 'series': None},
             {'date': S, 'name_ko': 'BOJ 금융정책결정회의', 'kind': 'meeting', 'series': None}]
    status = {}
    items, periods, board = C._macro(Boom(), CAL, today, S, {'macro_periods': {'cgpi': '2026-09'}}, status)
    assert status['macro'] != 'ok'
    assert [(i['name_ko'], i['status']) for i in items] == [('기업물가', 'fetch_failed'),
                                                            ('BOJ 10월 회의 의견 요약', 'event')]
    assert periods == {'cgpi': '2026-09'}
    assert status['macro_board']['cgpi'] == status['macro'] and len(board) == 10


def test_macro_single_series_failure_is_fetch_failed():
    # 코드 목록은 받았지만 개별 시계열 조회가 실패한 경우(2026-11-10 codex 4회차)
    class Partial:
        def boj_codes(self):
            return {'cgpi': ('PR01', 'X'), 'sppi': ('PR02', 'Y')}

        def boj(self, db, code):
            raise TimeoutError('boj')
    today = [{'date': S, 'name_ko': '기업물가지수(10월)', 'kind': 'release', 'series': 'cgpi', 'period': '2026-10'},
             {'date': S, 'name_ko': '통화량 M2(10월)', 'kind': 'release', 'series': 'money_stock', 'period': '2026-10'}]
    status = {}
    items, _, _ = C._macro(Partial(), CAL, today, S, None, status)
    assert [i['status'] for i in items] == ['fetch_failed', 'fetch_failed']
    assert status['macro'] == 'ok' and 'macro_cgpi' in status
    assert status['macro_board']['cgpi'] == status['macro_cgpi']
    assert status['macro_board']['m2'] == '일본은행 시계열을 받지 못했다'


def test_six_tenors_collected_and_extra_failure_recorded(tmp_path):
    """여섯 만기(2026-12-03): 20·40년 하나가 실패해도 CORE 는 네이버 그대로, 사유는 jgb_naver_extra 에."""
    nav = _naver()
    for t, (prev, now) in {'20Y': (3.640, 3.692), '40Y': (4.150, 4.203)}.items():
        nav[t] = {'result': [{'localTradedAt': f'{S}T15:28:00+09:00', 'closePrice': str(now),
                              'fluctuations': f'{now - prev:.4f}'},
                             {'localTradedAt': f'{P}T15:27:00+09:00', 'closePrice': str(prev)}]}
    snap = C.collect(S, P, Fake(naver=nav), LATE, root=str(tmp_path), calendar=CAL)
    assert snap['jgb_tenors'] == list(C.RT.TENORS) and list(snap['jgb']) == list(C.RT.TENORS)
    assert 'jgb_naver_extra' not in snap['fetch_status'] and snap['fetch_status']['jgb'] == 'ok'
    nav['40Y'] = {'error': 'HTTP Error 500'}
    snap2 = C.collect(S, P, Fake(naver=nav), LATE, root=str(tmp_path / 'b'), calendar=CAL)
    assert '40Y' not in snap2['jgb'] and 'HTTP Error 500' in snap2['fetch_status']['jgb_naver_extra']['40Y']
    assert {t: snap2['jgb'][t] for t in C.RT.CORE} == {t: snap['jgb'][t] for t in C.RT.CORE}
    assert snap2['fetch_status']['jgb'] == 'ok' and snap2['fetch_status']['jgb_naver'] == 'ok'


def _board_fake():
    """매크로 표(2026-12-04) — e-Stat 네 파일과 BOJ 다섯 계열을 합성 자료로."""
    from common import xlsx_lite as X
    head = '類・品目,総合,生鮮食品を除く総合,生鮮食品及びエネルギーを除く総合'
    cpi = (head + '\n202609,2.9,2.1,2.4\n202610,3.0,2.2,2.2\n').encode('cp932')
    lf = X.build({'季節調整値': [['年月', '', '', '', 'x'] + [''] * 14 + ['完全失業率（％）'],
                                 ['2026', '2月', '', '', '1'] + [''] * 14 + [2.6],
                                 ['', '9月', '', '', '1'] + [''] * 14 + [2.4],
                                 ['', '10月', '', '', '1'] + [''] * 14 + [2.4]]})
    iip = X.build({'生産': [['品目番号', '品目名称', 'w', '202609', 'p 202610'],
                            ['1000000000', '鉱工業', '1', 103.9, 102.2]]})
    files = {'000040482953': ('zmy2025s.csv', cpi), '000040482975': ('tmy2025s.csv', cpi),
             '000031831358': ('lt01-a10.xlsx', lf), '000040172363': ('wrong.xlsx', iip)}

    class F(Fake):
        def estat(self, sid, kind):
            self.calls.append(('estat', sid))
            return files[sid]

        def boj(self, db, code):
            if db == 'CO':
                return {'RESULTSET': [{'SERIES_CODE': code, 'FREQUENCY': 'QUARTERLY', 'UNIT': '% points',
                                       'VALUES': {'SURVEY_DATES': [202602, 202603], 'VALUES': [22, 24]}}]}
            if code == 'STRDCLUCON':
                return super().boj(db, code)
            return {'RESULTSET': [{'SERIES_CODE': code, 'FREQUENCY': 'MONTHLY', 'UNIT': 'CY2020 average=100',
                                   'VALUES': {'SURVEY_DATES': [202509, 202609], 'VALUES': [100.0, 102.04]}}]}
    return F()


def test_board_rows_in_snapshot_and_file_name_mismatch_fails_only_that_row(tmp_path):
    snap = C.collect(S, P, _board_fake(), LATE, root=str(tmp_path), calendar=CAL)
    rows = {r['id']: r for r in snap['macro_board']}
    assert [r['id'] for r in snap['macro_board']][:3] == ['cpi_core', 'cpi_corecore', 'tokyo_core']
    assert (rows['cpi_core']['value'], rows['cpi_corecore']['prev_value']) == (2.2, 2.4)
    assert rows['unemp']['period'] == '2026-10' and rows['unemp']['value'] == 2.4
    assert (rows['tankan']['period'], rows['tankan']['value'], rows['tankan']['unit']) == ('2026Q3', 24, '')
    assert rows['cgpi']['value'] == 2.0
    assert rows['iip']['status'] == 'failed' and 'wrong.xlsx' in rows['iip']['why']
    assert snap['fetch_status']['macro_board'] == {'iip': rows['iip']['why']}


def test_live_boj_start_is_quarterly_for_tankan_db():
    """단칸(`CO`)은 분기 DB — 시작일이 월 꼴이면 BOJ 가 400 을 준다(2026-12-04 실측)."""
    import re as _re
    live = C.Live.__new__(C.Live)
    seen = []
    live._boj_get = seen.append
    live.boj('CO', 'TK99F1000601GCQ01000')
    live.boj('PR01', 'X')
    assert _re.search(r'startDate=\d{4}0[1-4]$', seen[0]) and _re.search(r'startDate=\d{4}(0[1-9]|1[0-2])$', seen[1])

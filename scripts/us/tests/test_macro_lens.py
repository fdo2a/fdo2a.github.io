"""매크로 렌즈 수집기의 계산·표 조각(2026-12-03, §9 매크로 자산방향 묶음 ①). 네트워크 없음."""
import re

import pytest

from us import macro_lens as L

RD = '2026-12-02'


def monthly(start, values):
    """'YYYY-MM' 부터 매달 1일 행."""
    y, m = map(int, start.split('-'))
    out = []
    for v in values:
        out.append((f'{y:04d}-{m:02d}-01', v))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


# ── 달력 열쇠 ────────────────────────────────────────────────────────────

def test_calendar_keys():
    assert L.month_key('2026-10-01') == '2026-10'
    assert L.shift_month('2026-01', -1) == '2025-12'
    assert L.shift_month('2026-10', -12) == '2025-10'
    assert L.quarter_key('2026-10-01') == '2026-Q4'
    assert L.shift_quarter('2026-Q1', -4) == '2025-Q1'
    assert L.shift_quarter('2026-Q1', -1) == '2025-Q4'


def test_annualized_formula():
    m = {'2026-07': 100.0, '2026-10': 101.0}
    assert L.annualized(m, '2026-10', 3) == pytest.approx(((101 / 100) ** 4 - 1) * 100)
    assert L.annualized(m, '2026-10', 6) is None        # 2026-04 없음


def test_yoy_by_calendar_key_not_by_position():
    # 2025-10 이 빠진 열 — 자리로 12칸 거슬러 세면 2025-09 와 견주게 된다
    rows = monthly('2025-08', [100, 101, None, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114])
    m = L.by_month([(d, v) for d, v in rows if v is not None])
    assert '2025-10' not in m
    assert L.yoy(m, '2026-10', 12) is None
    assert L.yoy(m, '2026-09', 12) == pytest.approx((113 / 101 - 1) * 100)


def test_real_ahe_level_present_yoy_null_when_cpi_t12_missing():
    ahe = monthly('2025-09', [36.0 + 0.1 * i for i in range(14)])
    cpi = [(d, v) for d, v in monthly('2025-09', [320.0 + i for i in range(14)]) if d != '2025-10-01']
    inputs = {'fred': {'CES0500000003': ahe, 'CPIAUCSL': cpi}}
    lens = L.build(inputs, RD, as_of_kst='2026-12-03', collected_at='2026-12-02T22:00:00Z')
    idx = lens['rows']['real_ahe_index']
    assert idx['value'] == pytest.approx(round(37.3 / 333.0 * 100, 4))
    assert idx['ref_period'] == '2026년 10월'
    yoy = lens['rows']['real_ahe_yoy']
    assert yoy['value'] is None
    miss = {m['key']: m for m in lens['missing']}
    assert '2025-10' in miss['real_ahe_yoy']['why'] and 'CPI' in miss['real_ahe_yoy']['why']
    assert 'real_ahe_index' not in miss


def test_sector_share_and_nonpositive_denominator():
    sec = {'2026-07': 10.0, '2026-08': 11.0, '2026-09': 12.0, '2026-10': 13.0}
    tot = {'2026-07': 100.0, '2026-08': 110.0, '2026-09': 120.0, '2026-10': 130.0}
    assert L.sector_share(sec, tot, '2026-10') == pytest.approx(3 / 30 * 100)
    flat = {'2026-07': 100.0, '2026-08': 99.0, '2026-09': 100.0, '2026-10': 100.0}
    assert L.sector_share(sec, flat, '2026-10') is None          # 분모 0
    down = {'2026-07': 100.0, '2026-08': 99.0, '2026-09': 98.0, '2026-10': 97.0}
    assert L.sector_share(sec, down, '2026-10') is None          # 분모 < 0
    gap = dict(tot)
    del gap['2026-08']
    assert L.sector_share(sec, gap, '2026-10') is None           # 사이 달 없음


def test_future_rows_are_cut():
    nrou = [('2026-07-01', 4.2), ('2026-10-01', 4.21), ('2027-01-01', 4.22), ('2036-10-01', 4.1)]
    assert L.cut_future(nrou, RD) == nrou[:2]
    lens = L.build({'fred': {'NROU': nrou}}, RD, as_of_kst='2026-12-03', collected_at='x')
    r = lens['rows']['u_star_cbo']
    assert r['value'] == 4.21 and r['observed_at'] == '2026-10-01' and r['ref_period'] == '2026년 4분기'
    assert r['prev'] == 4.2


def test_ratio_same_month_only():
    a = {'2026-09': 7500.0, '2026-10': 7739.0}
    b = {'2026-10': 7800.0, '2026-11': 7900.0}
    assert L.ratio_same(a, b, '2026-10') == pytest.approx(7739 / 7800)
    assert L.ratio_same(a, b, '2026-09') is None


# ── 금융 여건 ─────────────────────────────────────────────────────────────

def test_real_policy_rate_and_rstar():
    fred = {'EFFR': [('2026-11-30', 3.88), ('2026-12-01', 3.89), ('2026-12-03', 9.99)],
            'EXPINF1YR': [('2026-10-01', 3.1), ('2026-11-01', 3.04)],
            'FEDTARMDLR': [('2026-06-17', 3.1), ('2026-09-16', 3.2), ('2027-01-01', 3.5)]}
    lens = L.build({'fred': fred}, RD, as_of_kst='2026-12-03', collected_at='x')
    rows = lens['rows']
    assert rows['real_policy_rate']['value'] == 0.85
    assert rows['r_star_sep']['value'] == 1.2
    assert rows['policy_vs_rstar']['value'] == pytest.approx(-0.35)
    assert rows['effr']['value'] == 3.89 and rows['effr']['observed_at'] == '2026-12-01'
    assert '2026-12-01' in rows['real_policy_rate']['note_ko'] and '2026-11-01' in rows['real_policy_rate']['note_ko']


# ── 연방기금 선물 ─────────────────────────────────────────────────────────

def test_ff_ticker():
    assert L.ff_ticker(2026, 12) == 'ZQZ26.CBT'
    assert L.ff_ticker(2027, 2) == 'ZQG27.CBT'


def test_ff_dec9_meeting_split():
    post, n_pre, n_post, used = L.ff_meeting_post('2026-12-09', pre=3.89, avg_m=4.0725, avg_next=None)
    assert (n_pre, n_post, used) == (9, 22, 'formula')
    assert post == pytest.approx((31 * 4.0725 - 9 * 3.89) / 22)


def test_ff_jan27_meeting_uses_next_month():
    post, n_pre, n_post, used = L.ff_meeting_post('2027-01-27', pre=4.1, avg_m=4.17, avg_next=4.33)
    assert (n_pre, n_post, used) == (27, 4, 'next_month')
    assert post == 4.33


def bars(*pairs):
    return list(pairs)


def test_ff_path_and_gap():
    yf = {'ZQZ26.CBT': bars((RD, 95.9275, 1)), 'ZQF27.CBT': bars((RD, 95.83, 1)),
          'ZQG27.CBT': bars((RD, 95.67, 1))}
    fred = {'EFFR': [('2026-12-01', 3.89)], 'DFEDTARL': [(RD, 3.75)], 'DFEDTARU': [(RD, 4.0)]}
    lens = L.build({'fred': fred, 'yf': yf, 'meetings': ['2026-11-04', '2026-12-09', '2027-01-27', '2027-03-17']},
                   RD, as_of_kst='2026-12-03', collected_at='x')
    r = lens['rows']
    m1 = (31 * (100 - 95.9275) - 9 * 3.89) / 22
    assert r['ff_post_m1']['value'] == pytest.approx(round(m1, 4))
    assert r['ff_post_m2']['value'] == pytest.approx(100 - 95.67)          # 1/27 → 2월물
    assert r['ff_gap_m1']['value'] == pytest.approx(round((round(m1, 4) - 3.875) * 100, 2))
    assert [m['date'] for m in lens['fomc']['meetings']] == ['2026-12-09', '2027-01-27']
    assert r['ff_post_m1']['ref_period'] == '12월 9일 회의'


def test_ff_stale_contract_bar_is_null_and_missing():
    yf = {'ZQZ26.CBT': bars(('2026-12-01', 95.92, 1)), 'ZQF27.CBT': bars((RD, 95.83, 1)),
          'ZQG27.CBT': bars((RD, 95.67, 1))}
    fred = {'EFFR': [('2026-12-01', 3.89)], 'DFEDTARL': [(RD, 3.75)], 'DFEDTARU': [(RD, 4.0)]}
    lens = L.build({'fred': fred, 'yf': yf, 'meetings': ['2026-12-09', '2027-01-27']},
                   RD, as_of_kst='2026-12-03', collected_at='x')
    r = lens['rows']
    assert r['ff_post_m1']['value'] is None and r['ff_post_m2']['value'] is None
    keys = {m['key'] for m in lens['missing']}
    assert {'ff_post_m1', 'ff_post_m2', 'ff_gap_m1', 'ff_gap_m2'} <= keys
    why = next(m['why'] for m in lens['missing'] if m['key'] == 'ff_post_m1')
    assert 'ZQZ26' in why


def test_ff_bar_after_report_date_is_cut_then_used():
    # 수집이 다음 날 아침이라 12/03 봉이 이미 있다 — 잘라 내고 12/02 봉을 쓴다
    yf = {'ZQZ26.CBT': bars((RD, 95.9275, 5), ('2026-12-03', 95.0, 1)), 'ZQF27.CBT': bars((RD, 95.83, 1)),
          'ZQG27.CBT': bars((RD, 95.67, 1))}
    fred = {'EFFR': [('2026-12-01', 3.89)], 'DFEDTARL': [(RD, 3.75)], 'DFEDTARU': [(RD, 4.0)]}
    lens = L.build({'fred': fred, 'yf': yf, 'meetings': ['2026-12-09', '2027-01-27']},
                   RD, as_of_kst='2026-12-03', collected_at='x')
    assert lens['rows']['ff_post_m1']['value'] == pytest.approx(round((31 * 4.0725 - 9 * 3.89) / 22, 4))


def test_copied_futures_rows_dropped():
    rows = [('2026-11-30', 95.9, 100), ('2026-12-01', 95.9, 100), (RD, 95.92, 120)]
    kept = L.clean_futures(rows, RD)
    assert [d for d, _ in kept] == ['2026-11-30', RD]


# ── 백분위·금리차 ─────────────────────────────────────────────────────────

def test_percentile_trailing_window():
    series = [(f'2026-{m:02d}-01', float(m)) for m in range(1, 13)]
    assert L.percentile(series, 6.0, '2026-12-02', days=730, min_obs=1) == pytest.approx(50.0)
    old = [('2023-01-01', 100.0)] + series
    assert L.percentile(old, 6.0, '2026-12-02', days=730, min_obs=1) == pytest.approx(50.0)


def test_spread_uses_local_close_on_or_before_us_date():
    md = {'2Y': {'level': 4.868, 'date': RD, 'week_ago': 4.689, 'week_ago_date': '2026-11-24'},
          '10Y': {'level': 5.08, 'date': RD, 'week_ago': 4.926, 'week_ago_date': '2026-11-24'}}
    naver = {'DE2YT=RR': [('2026-11-24', 3.0), (RD, 3.141), ('2026-12-03', 9.0)]}
    lens = L.build({'us_yields': md, 'naver': naver, 'yield_hist': {}}, RD, as_of_kst='2026-12-03',
                   collected_at='x')
    r = lens['rows']['spread_de_2y']
    assert r['value'] == pytest.approx(172.7)
    assert r['chg_1w'] == pytest.approx(172.7 - 168.9)
    assert r['chg_1m'] is None and r['asset'] == 'fx'
    assert 'spread_de_2y' not in {m['key'] for m in lens['missing']}
    assert lens['rows']['spread_jp_2y']['value'] is None
    assert 'spread_jp_2y' in {m['key'] for m in lens['missing']}


# ── 파일 모양 ─────────────────────────────────────────────────────────────

def test_every_row_has_contract_fields_even_when_null():
    lens = L.build({}, RD, as_of_kst='2026-12-03', collected_at='x')
    assert lens['report_date'] == RD
    assert lens['collect']['status'] == 'partial' and lens['collect']['as_of'] == RD
    assert all(isinstance(m, dict) and set(m) == {'key', 'series', 'why'} for m in lens['missing'])
    miss = {m['key'] for m in lens['missing']}
    for k, r in lens['rows'].items():
        assert re.fullmatch(r'[a-z0-9_]+', k)
        assert r['freq'] in ('daily', 'weekly', 'monthly', 'quarterly', 'irregular')
        assert isinstance(r['observed_at'], str) and r['observed_at'] <= RD
        assert r['value'] is None and k in miss
        if r['ring'] == 'priced':
            assert r['asset']
    assert set(L.RINGS) == {r['ring'] for r in lens['rows'].values()}


def test_missing_only_for_null_values():
    lens = L.build({'fred': {'UNRATE': monthly('2026-09', [4.3, 4.4])}}, RD, as_of_kst='2026-12-03',
                   collected_at='x')
    r = lens['rows']['unrate']
    assert r['value'] == 4.4 and r['prev'] == 4.3 and r['benchmark'] is None
    assert 'unrate' not in {m['key'] for m in lens['missing']}


# ── 표 ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('v,kind,signed,text', [
    (4.4, 'pct', False, '4.40%'),
    (0.2, 'pp', True, '+0.20%p'),
    (-0.2, 'pct', False, '-0.20%'),
    (812.0, 'bp', False, '812bp'),
    (-14.0, 'bp', True, '-14bp'),
    (187.0, 'persons_k', True, '+187K'),
    (1297.0, 'k_units', False, '1,297K'),
    (-0.52, 'index', False, '-0.52'),
    (0.98, 'ratio', False, '0.98배'),
    (2854.3, 'usd_b', False, '2.85조 달러'),
    (31.2, 'usd_b', False, '312억 달러'),
    (-1.35, 'usd', True, '-1.35달러'),
    (38.0, 'pctile', False, '38%'),
    # 0 으로 찍히면 자리를 늘린다
    (0.004, 'pct', False, '0.004%'),
    (0.3, 'bp', True, '+0.3bp'),
    (0.04, 'pp', True, '+0.04%p'),
    (0.0004, 'pct', False, None),       # 셋째 자리에서도 0 → 「—」
    (None, 'pct', False, None),
    # 정확히 0 인 값은 0 으로 찍는다(12/02 대출 태도 직전 0.0% 가 「—」로 빠졌다) — 부호는 붙이지 않는다
    (0.0, 'pct', False, '0.00%'),
    (0.0, 'pp', True, '0.00%p'),
    (0.0, 'bp', True, '0bp'),
])
def test_number_format(v, kind, signed, text):
    assert L.fmt(v, kind, signed) == text


def test_real_ahe_index_three_decimals():
    assert L.fmt(11.26, 'index', False, decimals=3) == '11.260'


def _lens_for_table():
    fred = {'UNRATE': monthly('2026-09', [4.3, 4.4]), 'UNRATEMDLR': [('2026-09-16', 4.2)],
            'EFFR': [('2026-12-01', 3.89)], 'ICSA': []}
    return L.build({'fred': fred}, RD, as_of_kst='2026-12-03', collected_at='2026-12-02T22:00:00Z')


def test_table_wraps_every_number_with_its_ref():
    html = L.render_tables(_lens_for_table())
    for ring in L.RINGS:
        assert f'<!--T:lens-{ring}-->' in html and f'<!--/T:lens-{ring}-->' in html
    assert '<span data-ref="ml:rows.unrate.value">4.40%</span>' in html
    assert '<span data-ref="ml:rows.unrate.prev">4.30%</span>' in html
    assert '<span data-ref="ml:rows.unrate.benchmark">4.20%</span>' in html
    assert '<span data-ref="ml:rows.unrate.gap">+0.20%p</span>' in html
    assert 'ml:rows.effr' not in html                    # 표 밖 행(2026-12-04) — 값은 json 에 남는다
    assert '수집 12월 3일' in html                        # 비일간 행, 발표일 모름
    # null 행은 「—」 이고 표식이 없다
    assert 'data-ref="ml:rows.core_pce_3m' not in html
    assert 'data-label="값">—</td>' in html


def test_table_numbers_outside_spans_are_only_dates_and_labels():
    html = L.render_tables(_lens_for_table())
    body = re.sub(r'<span data-ref="[^"]+">[^<]*</span>', '', html)
    # 값·직전·기준선 칸에 표식 없는 숫자가 남지 않는다
    for cell in re.findall(r'data-label="(?:값|직전)">(.*?)</td>', body):
        assert not re.search(r'\d', cell), cell


def test_table_has_mobile_labels_and_scroll_wrapper():
    html = L.render_tables(_lens_for_table())
    assert '<div class="tbl-scroll"><table class="lens-tbl" data-lens="labor">' in html
    for h in L.HEAD:
        assert f'data-label="{h}"' in html


# ── 3·6개월 뒤 월물(회의 역산 없이 100 − 가격) ──────────────────────────────

def _horizon_lens(h27_date=RD):
    yf = {'ZQH27.CBT': bars(('2026-11-24', 95.70, 9), (h27_date, 95.60, 10), ('2026-12-03', 90.0, 1)),
          'ZQM27.CBT': bars((RD, 95.40, 10))}
    fred = {'DFEDTARL': [(RD, 3.75)], 'DFEDTARU': [(RD, 4.0)]}
    return L.build({'fred': fred, 'yf': yf}, RD, as_of_kst='2026-12-03', collected_at='x')


def test_ff_horizon_months_and_gap():
    assert L.ff_horizon_month(RD, 3) == (2027, 3) and L.ff_horizon_month(RD, 6) == (2027, 6)
    r = _horizon_lens()['rows']
    assert r['ff_implied_3m']['value'] == pytest.approx(4.4)
    assert r['ff_implied_6m']['value'] == pytest.approx(4.6)
    assert r['ff_gap_3m']['value'] == pytest.approx(52.5)
    assert r['ff_gap_6m']['value'] == pytest.approx(72.5)
    assert r['ff_implied_3m']['ref_period'] == '2027년 3월물'
    assert r['ff_implied_3m']['observed_at'] == RD and r['ff_implied_3m']['freq'] == 'daily'
    assert r['ff_implied_3m']['chg_1w'] == pytest.approx(0.1)        # 11/24 봉 4.30 → 4.40


def test_ff_horizon_stale_bar_is_null_and_missing():
    lens = _horizon_lens(h27_date='2026-12-01')
    r = lens['rows']
    assert r['ff_implied_3m']['value'] is None and r['ff_gap_3m']['value'] is None
    keys = {m['key'] for m in lens['missing']}
    assert {'ff_implied_3m', 'ff_gap_3m'} <= keys and 'ff_implied_6m' not in keys


def test_fedpath_table_has_horizon_rows():
    html = L.render_tables(_horizon_lens())
    frag = html.split('<!--T:lens-fedpath-->')[1].split('<!--/T:lens-fedpath-->')[0]
    assert '<span data-ref="ml:rows.ff_implied_6m.value">4.60%</span>' in frag
    assert '<span data-ref="ml:rows.ff_gap_6m.value">+73bp</span>' in frag  # 72.5 → 반올림 위로
    assert 'ml:rows.ff_implied_3m' not in frag                              # 3개월물은 표 밖(json 에는 있다)


def test_released_at_only_from_calendar_release_rows():
    cal = {'events': [{'key': 'release-employment-20261204', 'kind': 'release', 'date': '2026-12-04'},
                      {'key': 'release-employment-20261107', 'kind': 'release', 'date': '2026-11-07'}]}
    lens = L.build({'fred': {'UNRATE': monthly('2026-09', [4.3, 4.4]), 'U6RATE': monthly('2026-09', [8.0, 8.1])},
                    'calendar': cal}, RD, as_of_kst='2026-12-03', collected_at='x')
    assert lens['rows']['unrate']['released_at'] == '2026-11-07'      # 12/04 는 글 날짜 뒤
    html = L.render_tables(lens)
    assert '발표 11월 7일' in html
    assert lens['rows']['median_cpi']['released_at'] is None


def test_null_value_row_carries_no_other_numbers():
    ahe = monthly('2025-09', [36.0 + 0.1 * i for i in range(14)])
    cpi = [(d, v) for d, v in monthly('2025-09', [320.0 + i for i in range(14)]) if d != '2025-10-01']
    lens = L.build({'fred': {'CES0500000003': ahe, 'CPIAUCSL': cpi}}, RD, as_of_kst='2026-12-03', collected_at='x')
    r = lens['rows']['real_ahe_yoy']
    assert all(r[f] is None for f in L.FIELDS)
    assert 'ml:rows.real_ahe_yoy' not in L.render_tables(lens)


# ── 표에 싣는 행만(2026-12-04 사용자 「꼭 다 볼 필요는 없는 것들은 글에서 빼. 대신 수집은 해서」) ──

def test_hidden_rows_are_collected_but_not_in_the_table():
    lens = _lens_for_table()
    r = lens['rows']
    assert r['effr']['value'] == 3.89 and r['effr']['in_table'] is False      # 모은다
    assert r['unrate']['in_table'] is True
    html = L.render_tables(lens)
    shown = set(re.findall(r'data-lens-row="([a-z0-9_]+)"', html))
    assert shown == L.TABLE_KEYS                                               # 표는 이 행들만, 빈 행도 자리는 지킨다
    assert all(k in r for k in L.META)                                         # json 은 65행 전부


def test_every_ring_keeps_at_least_one_table_row():
    for ring in L.RINGS:
        assert any(L.META[k][1] == ring for k in L.TABLE_KEYS), ring

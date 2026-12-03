"""일본 주간 — 미국 다리를 US 주간 집계(16:00 ET 컷)에서, 판정 보류, 경고 줄 (2026-12-03).

설계: docs/superpowers/specs/2026-11-20-number-sources.md §21. 발행 커밋을 읽는 시험은 이력이 없는 얕은
체크아웃(Actions)에서 건너뛴다.
"""
import json
import os
import subprocess
import sys
import types
from datetime import date, timedelta

import pytest

from japan import core as C
from japan import gate as G
from japan import render as R

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
# 일본 주간 발행 커밋(`git log --diff-filter=A -- japan/posts/<KEY>.html`). W40·W41 은 같은 커밋에 들어왔다
PUB = {40: '32197776', 41: '32197776', 42: 'a791f940', 43: '39eecf33', 44: '176a4c19',
       45: '7a834954', 46: '76fa7a76', 47: '4b24950a', 48: 'bff2a567'}
CORRECTED = '4c681755'     # W40-W42·W48 「코어 6/여섯」 → 「7/일곱」 정정
BASE = '510e83ec'          # 이 변경 전 main — 옛 render.py 와 주 중간 W49 집계(end_date 12/02)


def show(rev, path):
    r = subprocess.run(['git', '-C', REPO, 'show', f'{rev}:{path}'], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def show_json(rev, path):
    t = show(rev, path)
    return None if t is None else json.loads(t)


HAVE_HISTORY = all(show(h, 'japan/posts/2026-W40.html') is not None for h in (PUB[40], CORRECTED, BASE))
history = pytest.mark.skipif(not HAVE_HISTORY, reason='git history not available (shallow checkout)')


def key_of(w):
    return f'2026-W{w}'


def rebuild(w):
    """발행 커밋의 스냅샷·일정표·US 집계(이번 주 + 앞선 세 주)·휴장 달력으로 새 코드의 진단을 다시 낸다."""
    h, key = PUB[w], key_of(w)
    prev = {C.shift_key(key, -i): show_json(h, f'data/weekly/{C.shift_key(key, -i)}.json') for i in (1, 2, 3)}
    d = C.build(show_json(h, f'data/weekly_ext/{key}.json'), show_json(h, 'japan/data/calendar.json'), key,
                show_json(h, f'data/weekly/{key}.json'), us_prev=prev,
                us_calendar=C.us_calendar(show_json(h, 'data/market_holidays.json')))
    return json.loads(json.dumps(d))


US_CAL = (('2026-11-26', '2026-12-25'), '2027-12-31')


# ── 달력·키 ────────────────────────────────────────────────────────────────────────────────────

def test_week_end_steps_back_over_us_holidays_like_the_us_weekly_routine():
    assert C.us_week_end('2026-W48', US_CAL) == '2026-11-27'      # 목 휴장, 금요일은 거래일
    assert C.us_week_end('2026-W52', US_CAL) == '2026-12-24'      # 금요일 휴장 → 목요일
    assert C.us_week_end('2028-W01', US_CAL) is None              # 달력이 그 금요일을 덮지 못하면 추측하지 않는다
    assert C.us_week_end('2026-W48', None) is None


def test_week_keys_shift_by_dates_not_week_numbers():
    assert C.shift_key('2027-W01', -1) == '2026-W53'              # 2026 은 53주가 있다
    assert C.shift_key('2026-W48', -3) == '2026-W45'


def test_us_calendar_reads_the_us_list_of_market_holidays():
    cal = {'us': {'dates': ['2026-11-26'], 'valid_through': '2027-12-31'}, 'us_bond': {'dates': ['2026-11-11']}}
    assert C.us_calendar(cal) == (('2026-11-26',), '2027-12-31')
    assert C.us_calendar(None) is None and C.us_calendar({'us': {'dates': []}}) is None


# ── 채택 조건 ──────────────────────────────────────────────────────────────────────────────────

def _agg(key, end_date, y2=(4.0, 4.1), y10=(4.5, 4.6), basis='cut_1600_et', complete=True):
    return {'key': key, 'end_date': end_date, 'complete': complete, 'yields_basis': basis,
            'yields': {'2Y': {'start': y2[0], 'end': y2[1]}, '10Y': {'start': y10[0], 'end': y10[1]}}}


def test_only_a_full_week_cut_aggregate_is_adopted():
    assert C.us_leg_ok(_agg('2026-W48', '2026-11-27'), '2026-W48', US_CAL)[0]
    ok, why = C.us_leg_ok(_agg('2026-W48', '2026-11-27', basis=None), '2026-W48', US_CAL)
    assert not ok and '기준' in why
    assert not C.us_leg_ok(_agg('2026-W48', '2026-11-27', complete=False), '2026-W48', US_CAL)[0]
    assert not C.us_leg_ok(None, '2026-W48', US_CAL)[0]
    assert not C.us_leg_ok(_agg('2026-W48', '2026-11-27'), '2026-W48', None)[0]
    bad = _agg('2026-W48', '2026-11-27')
    del bad['yields']['10Y']['start']
    assert not C.us_leg_ok(bad, '2026-W48', US_CAL)[0]


@history
def test_mid_week_aggregate_falls_back_to_fred_and_alert_a_fires():
    # 지금 레포의 W49 집계(이 변경 전 main 고정본): complete true 인데 수요일(12/02)에서 끝난다
    agg = show_json(BASE, 'data/weekly/2026-W49.json')
    assert agg['end_date'] == '2026-12-02' and agg['complete'] is True and agg['yields_basis'] == 'cut_1600_et'
    cal = C.us_calendar(show_json(BASE, 'data/market_holidays.json'))
    ok, why = C.us_leg_ok(agg, '2026-W49', cal)
    assert not ok and '2026-12-02' in why and '2026-12-04' in why
    snap = _snap_until('2026-12-03')                         # FRED 는 목요일까지(하루 늦음)
    new = C.build(snap, {'events': []}, '2026-W49', agg, us_prev={}, us_calendar=cal)
    old = C.build(snap, {'events': []}, '2026-W49', agg)
    assert new == old                                        # 예전 경로 그대로
    assert 'source' not in new['core']['ust10y'] and new['core']['ust10y']['asof'] == '2026-12-03'
    w = G.warnings('', new, C.us_week_end('2026-W49', cal))
    assert any('미 국채 10년 기준일 2026-12-03' in x and '2026-12-04' in x for x in w)
    assert any('미·일 2년 금리차 미국 다리' in x for x in w)


def _snap_until(last):
    out, d = [], date(2025, 10, 1)
    while d.isoformat() <= last:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return {'jgb': [{'date': x, '1Y': 1.0, '2Y': 1.2 + i * 0.001, '10Y': 2.5, '30Y': 3.5} for i, x in enumerate(out)],
            'fred': {'DGS2': [[x, 4.0 + i * 0.001] for i, x in enumerate(out)],
                     'DGS10': [[x, 4.5 + i * 0.001] for i, x in enumerate(out)],
                     'DTB3': [[x, 4.0] for x in out]},
            'prices': {'USD/JPY': {'daily': [[x, 150 - i * 0.01] for i, x in enumerate(out)]}},
            'mof_flows': [], 'cftc': {}, 'fetch_status': {}}


# ── 4주는 같은 기준 4주 연속일 때만 ──────────────────────────────────────────────────────────────

def test_four_week_change_needs_four_consecutive_cut_weeks():
    key = '2026-W51'
    ends = {'2026-W48': '2026-11-27', '2026-W49': '2026-12-04', '2026-W50': '2026-12-11', '2026-W51': '2026-12-18'}
    aggs = {'2026-W48': _agg('2026-W48', ends['2026-W48'], y2=(4.50, 4.60), y10=(4.90, 4.95)),
            '2026-W49': _agg('2026-W49', ends['2026-W49'], y2=(4.60, 4.62), y10=(4.95, 4.97)),
            '2026-W50': _agg('2026-W50', ends['2026-W50'], y2=(4.62, 4.70), y10=(4.97, 5.00)),
            '2026-W51': _agg('2026-W51', ends['2026-W51'], y2=(4.70, 4.66), y10=(5.00, 5.02))}
    snap = _snap_until('2026-12-17')
    prev = {k: v for k, v in aggs.items() if k != key}
    d = C.build(snap, {'events': []}, key, aggs[key], us_prev=prev, us_calendar=US_CAL)
    u = d['core']['ust10y']
    assert u['value'] == 5.02 and u['asof'] == '2026-12-18' and u['source'] == 'us_weekly'
    assert u['chg_1w_bp'] == 2.0 and u['chg_4w_bp'] == 12.0             # 5.02 − W48 시작 4.90
    s = d['core']['usjp2y']
    jp = C.level_changes(C._jgb_rows(snap, '2Y'), *C.week_bounds(key))
    assert s['value'] == round(4.66 - jp['value'], 3) and s['asof_us'] == '2026-12-18'
    assert s['chg_4w_bp'] == C._bp((4.66 - 4.50) - jp['chg_4w'])
    # 한 주라도 기준이 다르면 4주는 비우고, 금리차 4주 신호는 판정 보류
    prev['2026-W48'] = _agg('2026-W48', ends['2026-W48'], basis=None)
    d = C.build(snap, {'events': []}, key, aggs[key], us_prev=prev, us_calendar=US_CAL)
    assert d['core']['ust10y']['chg_4w_bp'] is None and d['core']['usjp2y']['chg_4w_bp'] is None
    assert d['core']['ust10y']['chg_1w_bp'] == 2.0
    sig = next(i for i in d['signals']['items'] if i['key'] == 'usjp2y_4w')
    assert sig['value'] is None and sig['side'] == '보류'
    assert d['signals']['tally']['보류'] == sum(i['value'] is None for i in d['signals']['items'])


# ── 발행본 재현(W40-W47 은 그대로, W48 은 미국 다리만 바뀐다) ──────────────────────────────────────

@history
@pytest.mark.parametrize('w', range(40, 48))
def test_new_code_reproduces_published_diagnosis_w40_w47(w):
    assert rebuild(w) == show_json(PUB[w], f'japan/data/{key_of(w)}.json')


@history
def test_w48_us_leg_comes_from_the_cut_aggregate():
    d, pub = rebuild(48), show_json(PUB[48], 'japan/data/2026-W48.json')
    u, s = d['core']['ust10y'], d['core']['usjp2y']
    assert (u['value'], u['chg_1w_bp'], u['chg_4w_bp'], u['asof']) == (4.936, 0.4, None, '2026-11-27')
    assert (s['value'], s['chg_1w_bp'], s['chg_4w_bp'], s['asof_us'], s['asof_jp'], s['asof_gap_days']) == \
        (2.947, 13.9, None, '2026-11-27', '2026-11-27', 0)
    sig = {i['key']: i for i in d['signals']['items']}
    assert sig['usjp2y_4w']['side'] == '보류' and sig['usjp2y_4w']['value'] is None
    assert d['signals']['tally'] == {'A': 0, 'B': 3, '중립': 1, '보류': 1}
    # 미국 다리·신호 말고는 그대로다(JGB·엔·자금흐름·헤지·포지션·주식·일정)
    for k in ('curve', 'curve_10s30s', 'flows', 'hedged', 'positioning', 'equities', 'next_events', 'fetch_status'):
        assert d[k] == pub[k], k
    for k in ('jgb10y', 'jgb2y', 'usdjpy'):
        assert d['core'][k] == pub['core'][k], k


@history
@pytest.mark.parametrize('w', range(40, 49))
def test_check_japan_verdicts_on_published_posts_are_unchanged(w, tmp_path):
    key = key_of(w)
    data = tmp_path / 'japan' / 'data'
    data.mkdir(parents=True)
    for f in (f'{key}.json', f'{key}.news.json'):
        (data / f).write_text(show(PUB[w], f'japan/data/{f}'), encoding='utf-8')
    page = tmp_path / 'post.html'
    page.write_text(show(PUB[w], f'japan/posts/{key}.html'), encoding='utf-8')
    p = subprocess.run([sys.executable, os.path.join(REPO, 'scripts/check_japan.py'), '--html', str(page),
                        '--key', key, '--datadir', str(data)], capture_output=True, text=True, cwd=REPO)
    assert p.returncode == 0, p.stdout                                 # 변경 전에도 9편 모두 통과
    assert p.stdout.startswith('일본 주간 게이트 통과')
    assert all(line.startswith('  ! 경고(발행은 막지 않는다): ') for line in p.stdout.splitlines()[1:])


# ── 판정 보류: 계산·집계·표 ─────────────────────────────────────────────────────────────────────

def test_none_input_is_held_not_neutral_and_tallied_apart():
    s = C.signals({'jgb2y': {'chg_4w_bp': 6.0}, 'usjp2y': {'chg_4w_bp': None}, 'usdjpy': {'pct_4w': 0.1}},
                  [], {'lev_net_chg_4w': -5})
    side = {i['key']: i['side'] for i in s['items']}
    assert side == {'jgb2y_4w': 'A', 'usjp2y_4w': '보류', 'usdjpy_4w': '중립', 'banks_rel_4w': '보류',
                    'yen_lev_4w': 'B'}
    assert s['tally'] == {'A': 1, 'B': 1, '중립': 1, '보류': 2}


def test_no_hold_means_no_hold_key():
    s = C.signals({'jgb2y': {'chg_4w_bp': 6.0}, 'usjp2y': {'chg_4w_bp': 1.0}, 'usdjpy': {'pct_4w': 0.1}},
                  [{'name': 'TOPIX Banks ETF', 'rel_topix_4w': 0.5}], {'lev_net_chg_4w': -5})
    assert s['tally'] == {'A': 1, 'B': 1, '중립': 3}


def _old_render():
    mod = types.ModuleType('japan_render_base')
    exec(compile(show(BASE, 'scripts/japan/render.py'), 'render_base.py', 'exec'), mod.__dict__)
    return mod


@history
@pytest.mark.parametrize('w', range(40, 49))
def test_published_diagnoses_render_byte_identical(w):
    d = show_json(PUB[w], f'japan/data/{key_of(w)}.json')
    assert R.render_tables(d) == _old_render().render_tables(d)


@history
def test_w48_hold_renders_dash_and_hold_label():
    t = R.render_tables(rebuild(48))
    assert '<td>미·일 2년 금리차 4주 변화</td><td>—</td><td>±10bp</td><td>판정 보류</td>' in t['signals']
    assert '인상 지속 0개 · 인상 중단 3개 · 중립 1개 · 판정 보류 1개.' in t['signals']
    assert '<td>미 국채 10년</td><td>4.936%</td><td><span class="neg">+0.4bp</span></td><td>—</td>' in t['core']
    assert '네 주 쌓이기 전까지 비워 둔다' in t['core']
    assert '<td>미·일 2년 금리차</td><td><span class="neg">+13.9bp</span></td><td>—</td>' in t['yen']


@history
def test_writer_cannot_cite_the_dropped_fred_values():
    # 새 진단에는 FRED 4주(16.4)·옛 수준(2.849)이 없다 → 본문에 쓰면 게이트가 막는다
    d = rebuild(48)
    allowed = G._numbers(d)
    assert '16.4' not in allowed and '2.849' not in allowed and '13.9' in allowed and '2.947' in allowed


# ── 경고 줄 ────────────────────────────────────────────────────────────────────────────────────

def _warn(rev, w):
    return G.warnings(show(rev, f'japan/posts/{key_of(w)}.html'), show_json(PUB[w], f'japan/data/{key_of(w)}.json'),
                      C.us_week_end(key_of(w), US_CAL))


@history
@pytest.mark.parametrize('w', (40, 41, 42, 48))
def test_alert_b_core_count_fires_before_the_correction_and_not_after(w):
    assert any(x.startswith('코어 절의 「') and '7행' in x for x in _warn(PUB[w], w))
    assert not any(x.startswith('코어 절의 「') for x in _warn(CORRECTED, w))


@history
def test_alert_c_streak_fires_on_w48_curve_but_not_on_flows():
    w = _warn(PUB[48], 48)
    assert sum('curve 절의 「4주째」' in x for x in w) == 2
    assert not any('3주 연속' in x for x in w)                          # 자금흐름의 연속은 코드가 센다 — 범위 밖


@history
def test_alert_a_fires_on_w48_published_fred_leg_only():
    assert sum('기준일 2026-11-25' in x for x in _warn(PUB[48], 48)) == 2
    for w in range(40, 48):                                         # 금요일 값이 있던 주는 조용하다
        assert not any('기준일' in x for x in _warn(PUB[w], w)), w
    assert not any('기준일' in x for x in G.warnings('', rebuild(48), '2026-11-27'))


def test_alerts_without_a_calendar_say_so():
    assert any('달력' in x for x in G.warnings('', {'core': {}}, None))


def test_alert_b_reads_digits_and_korean_numerals_and_ignores_other_words():
    d = {'core': {'jgb10y': {'label': 'a', 'value': 1.0, 'chg_1w_bp': 0, 'chg_4w_bp': 0, 'asof': '2026-11-27'}}}
    html = ('<section data-section="core"><h2>코어 6 지표</h2><p>여섯 지표가 갈렸다. 경제지표와 '
            '한 지표는 맞다.</p></section>')
    got = [x for x in G.warnings(html, d, '2026-11-27') if x.startswith('코어 절')]
    assert got == ['코어 절의 「6 지표」 — 코어 표는 1행이다(같은 방향인 지표 수를 말한 것이면 그대로 둔다)',
                   '코어 절의 「여섯 지표」 — 코어 표는 1행이다(같은 방향인 지표 수를 말한 것이면 그대로 둔다)']


# ── diag 명령이 집계·앞선 세 주·휴장 달력을 실제로 넘기는가 ────────────────────────────────────────

@history
def test_diag_cli_wires_aggregates_and_calendar(tmp_path):
    h, key = PUB[48], '2026-W48'
    files = [f'data/weekly_ext/{key}.json', 'data/market_holidays.json', 'japan/data/calendar.json'] + \
        [f'data/weekly/{C.shift_key(key, -i)}.json' for i in (0, 1, 2, 3)]
    for f in files:
        p = tmp_path / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(show(h, f), encoding='utf-8')
    run = subprocess.run([sys.executable, os.path.join(REPO, 'scripts/build_japan_weekly.py'), 'diag', '--key', key],
                         capture_output=True, text=True, cwd=tmp_path)
    assert run.returncode == 0, run.stderr
    assert '미국 다리: US 주간 집계(cut_1600_et, 2026-11-27)' in run.stdout and '판정 보류 신호 1개' in run.stdout
    d = json.loads((tmp_path / 'japan' / 'data' / f'{key}.json').read_text(encoding='utf-8'))
    assert d == rebuild(48)
    assert d['core']['ust10y']['source'] == 'us_weekly' and d['core']['ust10y']['value'] == 4.936
    # 달력이 없으면 집계를 쓰지 않고 FRED 로 내려간 이유를 말한다
    (tmp_path / 'data' / 'market_holidays.json').unlink()
    run = subprocess.run([sys.executable, os.path.join(REPO, 'scripts/build_japan_weekly.py'), 'diag', '--key', key],
                         capture_output=True, text=True, cwd=tmp_path)
    assert run.returncode == 0 and '! 미국 다리 FRED 로' in run.stdout and '달력' in run.stdout
    d = json.loads((tmp_path / 'japan' / 'data' / f'{key}.json').read_text(encoding='utf-8'))
    assert d == show_json(h, f'japan/data/{key}.json')                # 예전 경로 = 발행 진단 그대로


# ── 헤지 표 날짜: 코어 표와 다른 날 값일 때만 ──────────────────────────────────────────────────────

@history
def test_hedge_caption_dates_the_fred_ten_year_only_when_it_differs_from_the_core_table():
    t = R.render_tables(rebuild(48))['flows']
    assert '<td>미 국채 10년</td><td>4.850%</td>' in t
    assert '수십 bp 벌어질 수 있다. (미 국채는 11월 25일 기준)</p>' in t
    for w in range(40, 48):                                      # 같은 계열 — 날짜를 달지 않는다
        d = rebuild(w)
        assert d['hedged']['asof']['ust'] == d['core']['ust10y']['asof']
        assert '미 국채는' not in R.render_tables(d)['flows']
    pub = show_json(PUB[48], 'japan/data/2026-W48.json')         # W48 발행 진단도 두 표가 11/25 로 같았다
    assert '미 국채는' not in R.render_tables(pub)['flows']

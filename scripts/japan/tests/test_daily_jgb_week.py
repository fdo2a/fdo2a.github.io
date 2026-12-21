"""금리 곡선은 전주 중 하루, 표는 정확히 5거래일 전과 비교한다."""
import json

from japan import daily_b as B
from japan import daily_rates as RT
from japan import daily_render as R
from japan.tests.test_collect_daily import Fake, _run


def _quotes(day, level=2.0, source='naver'):
    return {t: dict(period=day, value=level, source=source) for t in RT.TENORS}


def _save(root, day, quotes):
    path = root / B.DAILY_DIR / f'{day}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(session=day, jgb=quotes)))


def test_friday_skip_different_source_and_incomplete_days(tmp_path):
    session = '2026-12-18'
    today = _quotes(session)
    _save(tmp_path, '2026-12-11', _quotes('2026-12-10', source='mof'))
    _save(tmp_path, '2026-12-10', _quotes('2026-12-10', 2.015))
    _save(tmp_path, '2026-12-09', dict(_quotes('2026-12-09'), **{'40Y': None}))
    _save(tmp_path, '2026-12-04', _quotes('2026-12-04'))
    week = B.jgb_week(tmp_path, session, today, set(), [])
    assert week['date'] == '2026-12-10' and week['source'] == 'naver'
    d = dict(jgb=today, jgb_week=week)
    svg = R._t_jgbcurve(d)
    assert svg.count('<polyline') == 2 and svg.count('>-1.5bp<') == 6
    assert svg.count('>2.000%<') == svg.count('>2.015%<') == 6
    assert '12월 10일' in svg and '12월 18일' in svg and '전주' in svg and '5거래일' not in svg
    assert B.jgb_week(tmp_path, session, today, {'2026-12-10'}, []) is None
    week['source'] = 'mof'
    assert R._t_jgbcurve(d).count('<polyline') == 1


def test_monday_prefer_same_day_then_next_complete_close(tmp_path):
    s = '2026-12-21'
    today = _quotes(s, 2.0005)
    for day in ('2026-12-14', '2026-12-15'):
        _save(tmp_path, day, _quotes(day))
    week = B.jgb_week(tmp_path, s, today, set(), [])
    assert week['date'] == '2026-12-14'
    assert R._t_jgbcurve(dict(jgb=today, jgb_week=week)).count('>+0.1bp<') == 6
    assert B.jgb_week(tmp_path, s, today, {'2026-12-14'}, [])['date'] == '2026-12-15'
    path = tmp_path / B.SEED
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'jgb': {'2Y': {'2026-12-14': 4.2}}}))
    assert B.jgb_week(tmp_path, s, today, set(), [])['date'] == '2026-12-15'
    today['2Y']['source'] = 'mof'
    assert B.jgb_week(tmp_path, s, today, set(), []) is None


def test_mof_collector_uses_plotted_friday_not_monday(tmp_path):
    rows = [dict.fromkeys(RT.TENORS, v) | {'date': day} for day, v in
            [('2026-10-16', 1.998), ('2026-10-19', 2.5), ('2026-10-23', 2.0)]]
    snap = _run(tmp_path, Fake(jgb_rows=rows))
    week = snap['jgb_week']
    assert week['source'] == 'mof' and week['date'] == '2026-10-16'
    assert R._t_jgbcurve(snap).count('>+0.2bp<') == 6
    assert json.loads((tmp_path / B.DAILY_DIR / 'candidate/2026-10-26.json').read_text())['jgb_week'] == week


def test_published_friday_replay_keeps_the_five_session_table():
    from japan.tests.test_daily_perf import HOL, ROOT, _snap

    d = _snap('2026-12-18')
    original = R.render_tables(d)
    assert original['jgbcurve'].count('<polyline') == 1
    d['jgb_week'] = B.jgb_week(ROOT, d['session'], d['jgb'], HOL, [])
    assert d['jgb_week']['date'] == '2026-12-10'
    updated = R.render_tables(d)
    assert updated['jgb'] == original['jgb']
    assert updated['jgbcurve'].count('<polyline') == 2
    assert '>2.638%<' in updated['jgbcurve'] and '>+5.5bp<' in updated['jgbcurve']


def test_new_curve_in_assembled_report_passes_gate():
    from japan.tests.test_daily_jgb6_render import _gate, _page, _six

    d = _six()
    d['calendar']['event_day'] = []
    d['jgb_week'] = dict(source='naver', date='2026-11-24', points=dict.fromkeys(RT.TENORS, 2.010))
    html, errors = _page(d)
    assert errors == [] and R._t_jgbcurve(d) in html
    assert _gate(html, d) == []
    d['jgb_week']['date'] = d['session']
    assert R._t_jgbcurve(d).count('<polyline') == 1


def test_cross_check_five_session_input_and_explain_fetch_error():
    from japan.tests.test_daily_jgb6_render import _six

    d = _six()
    old = R.jgbcurve_points(d)[1]
    d['jgb_week'] = dict(source='naver', date='2026-11-25', points={t: v for t, v, _ in old})
    assert R.jgbcurve_points(d)[1] == old
    d['jgb_week']['points']['20Y'] += 1
    assert R.jgbcurve_points(d)[1] is None
    d['jgb_week'] = None
    d['fetch_status']['jgb_week'] = 'private error details'
    text = R._t_jgbcurve(d)
    assert '조회 오류' in text and 'private error details' not in text

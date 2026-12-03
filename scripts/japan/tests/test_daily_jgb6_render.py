"""국채 여섯 만기 표·금리 곡선 그림 (설계 ③, 2026-12-03) — 실제 12/2 스냅샷에 20·40년을 붙여 본다.

20·40년 값은 12/3 네이버 실측 꼴(3.692·4.203)을 본떴고, 그 1주 전 끝점은 지어낸 값이다(과거 기록에 20·40년이 없다).
"""
import copy
import re

from japan import daily_gate as G
from japan import daily_rates as RT
from japan import daily_render as R
from japan.tests.test_daily_perf import _snap
from japan.tests.test_daily_v2_gate import NEWS, PROSE
from us import readability as RD
from us.news_expand import expand

S = '2026-12-02'
EXTRA_LV = {'20Y': (3.640, 3.692, 3.601), '40Y': (4.150, 4.203, 4.111)}   # (직전, 오늘, 5거래일 전)


def _six(week=True, drop=()):
    d = copy.deepcopy(_snap(S))
    d['jgb_tenors'] = list(RT.TENORS)
    jgb = {}
    for t in RT.TENORS:
        if t in drop:
            continue
        if t in EXTRA_LV:
            prev, now, then = EXTRA_LV[t]
            jgb[t] = {'value': now, 'period': S, 'prev_period': d['prev_session'],
                      'chg_bp': round((now - prev) * 100, 1), 'unit': '%', 'source': 'naver'}
            if week:
                d['facts']['items'].append({
                    'field_id': f'b.jgb.{t}.chg5', 'observation_date': S, 'value': round((now - then) * 100, 1),
                    'unit': 'bp', 'source_id': 'b', 'status': 'current', 'direction': 1,
                    'ends': [{'date': '2026-11-25', 'value': then, 'from': 'snapshot'},
                             {'date': S, 'value': now, 'from': 'today'}]})
        else:
            jgb[t] = d['jgb'][t]
    d['jgb'] = jgb
    if drop:
        d['fetch_status']['jgb_naver_extra'] = {t: f'네이버 {t} 등락 사슬 불일치' for t in drop}
    return d


def _cells(table, label):
    row = re.search(rf'<tr><td>{label}</td>(.*?)</tr>', table).group(1)
    return [re.sub(r'<[^>]+>', '', c) for c in re.findall(r'<td>(.*?)</td>', row)]


def test_old_snapshot_four_rows_no_curve():
    d = _snap(S)
    t = R.render_tables(d)
    assert 'jgbcurve' not in t and 'JGB 20년' not in t['jgb'] and not RT.has_six(d)
    assert R.table_placeholders() == R.PLACEHOLDERS


def test_six_rows_in_display_order():
    t = R.render_tables(_six())['jgb']
    order = [m for m in re.findall(r'<td>JGB (\d+)년</td>', t)]
    assert order == ['2', '5', '10', '20', '30', '40']


def test_curve_text_equals_table_text():
    d = _six()
    t = R.render_tables(d)
    curve, table = t['jgbcurve'], t['jgb']
    svg_text = re.findall(r'<text[^>]*>([^<]*)</text>', curve)
    for tenor in RT.TENORS:
        cells = _cells(table, f'JGB {tenor[:-1]}년')
        assert cells[0] in svg_text, tenor                     # 금리
        assert cells[3] in svg_text, tenor                     # 5거래일 변화
    assert curve.count('<polyline') == 2 and 'stroke-dasharray' in curve
    assert '점선은 5거래일 전 2026년 11월 25일' in curve or '점선은 5거래일 전 11월 25일' in curve


def test_week_line_needs_every_drawn_tenor():
    d = _six(week=False)                    # 20·40년 기록이 아직 없는 처음 며칠
    curve = R.render_tables(d)['jgbcurve']
    assert curve.count('<polyline') == 1 and 'stroke-dasharray' not in curve
    assert '1주 전과 비교할 수 있는 값이 없어 오늘 곡선만 그렸다' in curve


def test_dropped_extra_blank_row_and_not_drawn():
    d = _six(drop=('40Y',))
    t = R.render_tables(d)
    assert _cells(t['jgb'], 'JGB 40년')[0] == '—' and '40년은 확인하지 못해 비웠다' in t['jgb']
    assert '40년은 확인하지 못해 그리지 않았다' in t['jgbcurve']
    assert len(re.findall(r'>\d+년</text>', t['jgbcurve'])) == 5


def test_mof_day_caption_and_today_only():
    d = _six(week=False)
    for r in d['jgb'].values():
        r['source'], r['period'] = 'mof', d['prev_session']
    d['facts']['items'] = [x for x in d['facts']['items'] if not x['field_id'].startswith('b.jgb.')]
    curve = R.render_tables(d)['jgbcurve']
    assert '재무성 커브' in curve and '오늘 값이 아니다' in curve and 'stroke-dasharray' not in curve


def test_too_few_tenors_empty_fragment():
    d = _six(drop=('20Y', '40Y', '30Y'))
    assert R.render_tables(d)['jgbcurve'] == ''


def test_placeholder_required_and_position_checked():
    body = '<section class="card headline-card"><h1>x</h1></section>'
    assert any('<!--T:jgbcurve-->' in e for e in R.validate_body(body, R.order(None), schema=2, j=True))
    assert not any('<!--T:jgbcurve-->' in e for e in R.validate_body(body, R.order(None), schema=2))


def _page(d, nest=False):
    from japan import daily_b as B
    from japan import daily_contrib as CB
    from japan import daily_perf as PF
    prose = {s: '<p>흐름을 지켜본다.</p>' for s in R.SECTIONS}
    prose['news'] = PROSE['news']
    parts = ['<section class="card headline-card"><h1>초장기가 올랐다</h1><p>국채 금리가 올랐다.</p></section>']
    b_on, c_on, p_on, j_on = B.has_b(d), CB.is_on(d), PF.has_perf(d), RT.has_six(d)
    for g in (d.get('movers') or {}).get('groups') or []:
        m = g['members'][0]
        sign = '+' if m['change_pct'] > 0 else '-'
        prose['equity'] += f'<p data-mover="{g["id"]}">{m["name"]}({sign}{abs(m["change_pct"])}%)가 움직였다. 확인된 재료 없음.</p>'
    for s in R.SECTIONS:
        gens = ''.join(f'<!--G:{g}-->' for g in R.GEN_PLACEHOLDERS.get(s, ())
                       + (R.B_GEN_PLACEHOLDERS.get(s, ()) if b_on else ()) + (R.C_GEN_PLACEHOLDERS.get(s, ()) if c_on else ()))
        tables = ''.join(f'<!--T:{t}-->' for t in R.table_placeholders(c_on, p_on, j_on).get(s, ()))
        if nest and s == 'bonds':
            tables = tables.replace('<!--T:jgbcurve-->', '<div><!--T:jgbcurve--></div>')
        parts.append(f'<section class="card" data-section="{s}"><h2>{R.TITLES[s]}</h2>{gens}{prose[s]}{tables}</section>')
    body = '\n'.join(parts)
    errs = R.validate_body(body, R.order(None), schema=2, b=b_on, c=c_on, p=p_on, j=j_on)
    if errs:
        return None, errs
    body, errs = expand(body, NEWS)
    assert errs == []
    return RD.enhance_html(R.assemble(body, {'title': '초장기가 올랐다', 'summary': '국채 금리가 올랐다.'}, d)), []


def _gate(h, d):
    d = copy.deepcopy(d)
    d['calendar']['event_day'] = []
    return G.check(h, d, S, filename=f'{S}.html', news=NEWS)


def test_six_tenor_page_passes_gate_and_css_once():
    d = _six()
    d['calendar']['event_day'] = []
    h, errs = _page(d)
    assert errs == [] and h.count('.jgbc svg') == 1 and R.render_tables(d)['jgbcurve'] in h
    assert _gate(h, d) == []


def test_nested_placeholder_rejected():
    d = _six()
    d['calendar']['event_day'] = []
    _, errs = _page(d, nest=True)
    assert any('jgbcurve' in e and '바로 아래' in e for e in errs)


def test_empty_curve_day_clears_placeholder_and_no_css():
    d = _six(drop=('20Y', '40Y', '30Y'))
    d['calendar']['event_day'] = []
    h, errs = _page(d)
    assert errs == [] and '<!--T:jgbcurve-->' not in h and '.jgbc' not in h
    assert _gate(h, d) == []

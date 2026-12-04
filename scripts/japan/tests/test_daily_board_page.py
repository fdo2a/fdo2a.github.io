"""매크로 지표 표(보강 ④ 1차) — 실제 12/2 스냅샷에 표를 붙여 렌더·게이트를 본다.

표 값은 12/04 실측 꼴(실업률 10월 2.4·9월 2.4, 단칸 3분기 24)을 본떴고, 노동력조사가 12/2 에 나온 것처럼 일정 행을 지어냈다.
"""
import copy
import re

from japan import daily_b as B
from japan import daily_board as MB
from japan import daily_gate as G
from japan import daily_render as R
from japan.tests.test_daily_perf import _snap
from japan.tests.test_daily_v2_gate import NEWS

S = '2026-12-02'


def _months(y, m, vals):
    out = []
    for v in vals:
        out.append([f'{y}-{m:02d}', v])
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _cal(today_rows):
    covs = sorted({r[3] for r in MB.ROWS})
    return {'coverage': [{'id': c, 'from': '2026-11-13', 'through': '2027-01-29'} for c in covs],
            'events': [dict(r) for r in today_rows]
            + [{'date': '2026-11-20', 'cov': 'cpi_national', 'series': 'cpi_national', 'period': '2026-10',
                'kind': 'release'}]}


def _board_snap(unemp_pts=None, b=True, tankan_today=False):
    d = copy.deepcopy(_snap(S))
    if not b:
        d['facts']['items'] = [x for x in d['facts']['items'] if not x['field_id'].startswith('b.')]
    lf = {'date': S, 'kind': 'release', 'series': 'labour_force', 'cov': 'labour_force', 'period': '2026-10',
          'name_ko': '노동력조사 기본집계(10월)', 'tier': 'minor'}
    trade = {'date': S, 'kind': 'release', 'series': None, 'cov': 'trade', 'name_ko': '무역통계 속보(11월 상순)',
             'tier': 'minor'}
    today = [lf, trade]
    if tankan_today:
        today.append({'date': S, 'kind': 'release', 'series': 'tankan', 'cov': 'tankan', 'period': '2026Q4',
                      'name_ko': '단칸(12월 조사)', 'tier': 'minor'})
    cal = _cal(today)
    src = {'cpi_core': _months(2026, 5, [3.3, 3.1, 2.9, 1.7, 2.1, 2.2]),
           'cpi_corecore': _months(2026, 5, [3.4, 3.2, 3.0, 1.9, 2.4, 2.2]),
           'tokyo_core': _months(2026, 6, [3.0, 2.9, 2.7, 2.6, 2.6, 2.9]),
           'cgpi': _months(2026, 5, [6.1, 6.5, 7.0, 7.6, 6.8, 7.1]),
           'sppi': _months(2026, 5, [3.1, 3.2, 3.3, 3.5, 3.8, 4.2]),
           'unemp': unemp_pts or _months(2026, 5, [2.5, 2.5, 2.4, 2.5, 2.4, 2.4]),
           'iip': _months(2026, 5, [0.5, -1.1, 1.3, -2.4, 2.0, -1.6]),
           'tankan': [['2026Q2', 22.0], ['2026Q3', 24.0]] + ([['2026Q4', 20.0]] if tankan_today else []),
           'm2': _months(2026, 5, [2.2, 2.1, 2.0, 2.0, 1.9, 1.7]),
           'base': _months(2026, 6, [-11.0, -12.2, -14.0, -15.2, -13.6, -13.4])}
    board = MB.build_board(src, {}, cal, S)
    d['macro_board'] = board
    d['macro'] = MB.board_items(today, board, S)
    d['calendar']['today'] = today
    d['calendar']['event_day'] = []
    return d


def _page(d, macro):
    """test_daily_jgb6_render._page 와 같은 조립 — 매크로 절 문단만 바꿔 끼운다."""
    from japan import daily_contrib as CB
    from japan import daily_perf as PF
    from japan import daily_rates as RT
    from us import readability as RD
    from us.news_expand import expand
    from japan.tests.test_daily_v2_gate import PROSE
    prose = {s: '<p>흐름을 지켜본다.</p>' for s in R.SECTIONS}
    prose['news'] = PROSE['news']
    prose['macro'] = f'<p>{macro}</p>'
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
        parts.append(f'<section class="card" data-section="{s}"><h2>{R.TITLES[s]}</h2>{gens}{prose[s]}{tables}</section>')
    body = '\n'.join(parts)
    assert R.validate_body(body, R.order(None), schema=2, b=b_on, c=c_on, p=p_on, j=j_on) == []
    body, errs = expand(body, NEWS)
    assert errs == []
    return RD.enhance_html(R.assemble(body, {'title': '초장기가 올랐다', 'summary': '국채 금리가 올랐다.'}, d))


def _gate(h, d):
    return G.check(h, copy.deepcopy(d), S, filename=f'{S}.html', news=NEWS)


def _cells(table, label):
    row = re.search(rf'<tr><td>{re.escape(label)}</td>(.*?)</tr>', table).group(1)
    return [re.sub(r'<[^>]+>', '', c) for c in re.findall(r'<td>(.*?)</td>', row)]


def _idx(d, rid):
    return next(i for i, m in enumerate(d['macro']) if m.get('board_id') == rid)


# ── 렌더 ─────────────────────────────────────────────────────────────

def test_board_table_ten_rows_today_and_caption():
    d = _board_snap()
    t = R.render_tables(d)['macro']
    assert t.count('<tr><td>') == 10 and t.count('<tr class="grp">') == 5
    assert _cells(t, '실업률') == ['10월', '2.4%', '2.4%', '2.5% → 2.4%', '오늘']
    assert _cells(t, '단칸 대기업 제조업 업황 DI') == ['9월 조사', '24', '22', '—', '—']
    assert _cells(t, '본원통화(평잔)')[1] == '-13.4%'
    assert '오늘 표 밖 일정: 무역통계 속보(11월 상순).' in t
    assert '5,308,554' not in t


def test_pending_and_failed_rows():
    d = _board_snap(unemp_pts=_months(2026, 4, [2.5, 2.5, 2.5, 2.4, 2.5, 2.4]))   # 9월에 멈춘 원천
    t = R.render_tables(d)['macro']
    assert _cells(t, '실업률')[:2] == ['9월', '2.4% (오늘 발표분 미반영)']
    assert d['macro'][_idx(d, 'unemp')]['status'] == 'pending'
    d['macro_board'][0] = MB.board_row('cpi_core', None, {}, S, err='받은 파일 이름이 다르다')
    assert _cells(R.render_tables(d)['macro'], '전국 CPI 근원(신선식품 제외)')[1] == '확인 못 함'


def test_old_snapshot_macro_and_credits_unchanged():
    d = _snap(S)
    assert not MB.has_board(d)
    assert '단칸' not in R.render_tables(d)['macro'] and '총무성' not in R._credits(d)
    assert '총무성' in R._credits(_board_snap()) and '경제산업성(e-Stat)' in R._credits(_board_snap())


# ── 게이트 ───────────────────────────────────────────────────────────

def _unemp_para(d, prev_txt='2.4%', val_txt='2.4%', field='prev_value'):
    i = _idx(d, 'unemp')
    return (f'노동력조사에서 실업률은 9월 <span data-ref="macro.{i}.{field}">{prev_txt}</span>에서 '
            f'10월 <span data-ref="macro.{i}.value">{val_txt}</span>로 같았다.')


def test_released_value_and_prev_pass_with_and_without_b():
    for b in (True, False):
        d = _board_snap(b=b)
        assert B.has_b(d) is b
        assert _gate(_page(d, _unemp_para(d)), d) == [], b


def test_yoy_or_other_field_is_blocked():
    d = _board_snap()
    errs = _gate(_page(d, _unemp_para(d, field='yoy')), d)
    assert any('value·prev_value' in e for e in errs)


def test_macro_board_ref_blocked():
    d = _board_snap()
    para = '실업률은 10월 <span data-ref="macro_board.5.value">2.4%</span>였다.'
    errs = _gate(_page(d, para), d)
    assert any('매크로 지표 표 전용' in e for e in errs)


def test_pending_item_has_no_number_bound_or_unbound():
    d = _board_snap(unemp_pts=_months(2026, 4, [2.5, 2.5, 2.5, 2.4, 2.5, 2.4]), b=False)
    i = _idx(d, 'unemp')
    assert d['macro'][i]['value'] is None
    bound = _gate(_page(d, f'실업률은 9월 <span data-ref="macro.{i}.value">2.4%</span>였다.'), d)
    assert any('값이 없다' in e for e in bound)


def test_table_only_value_is_not_an_allowed_number():
    d = _board_snap(b=False)
    errs = _gate(_page(d, '기업 서비스가격은 10월 4.2% 올랐다.'), d)      # 표에만 있는 값(오늘 발표 아님)
    assert any('4.2' in e for e in errs)


def test_tankan_release_day_survey_month_and_no_percent():
    d = _board_snap(tankan_today=True)
    i = _idx(d, 'tankan')
    assert d['macro'][i]['status'] == 'released' and d['macro'][i]['unit'] == ''
    ok = (f'단칸 12월 조사에서 대기업 제조업 업황 DI 는 <span data-ref="macro.{i}.prev_value">24</span>에서 '
          f'<span data-ref="macro.{i}.value">20</span>으로 내려왔다.')
    assert _gate(_page(d, ok), d) == []
    bad = ok.replace('>20</span>으로', '>20%</span>로')
    assert any('단위' in e for e in _gate(_page(d, bad), d))

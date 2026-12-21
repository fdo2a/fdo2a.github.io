"""일본 주간 게이트."""
from japan import gate as G
from japan.render import SECTIONS

BOX = "<p data-interp>금리가 오르는데 신용이 조용하다는 조합은 시장이 강한 지표를 할인율 상승으로만 받아들이고 이익 전망은 건드리지 않았다는 뜻이다. 금리가 오르는데 신용이 조용하다는 조합은 시장이 강한 지표를 할인율 상승으로만 받아들이고 이익 전망은 건드리지 않았다는 뜻이다. 금리가 오르는데 신용이 조용하다는 조합은 시장이 강한 지표를 할인율 상승으로만 받아들이고 이익 전망은 건드리지 않았다는 뜻이다. </p>"


def _diag(**over):
    d = {'flows': {'res_foreign_ltdebt_word': '순매도', 'res_foreign_ltdebt_4w_word': '순매수',
                   'nonres_jp_equity_word': '순매도', 'nonres_jp_equity_4w': -1550,
                   'res_foreign_ltdebt_net': -200, 'res_foreign_ltdebt_4w': 500},
         'positioning': {'date': '2026-09-15', 'lev_net': 10},
         'next_events': [{'date': '2026-10-01', 'name_ko': '단칸(9월 조사)'}],
         'fetch_status': {}}
    d.update(over)
    return d


def _html(**prose):
    base = {s: '해설이다.' for s in SECTIONS}
    base['scenario'] = '인상 지속 신호가 둘, 인상 중단 신호가 하나다.'
    base['next'] = '단칸이 가를 것이다.'
    base['yen'] = '2026-09-15 기준 엔 선물 포지션은 엔 매수 쪽이다.'
    base.update(prose)
    secs = ''.join(f'<section data-section="{s}"><h2>{s}</h2><p>{base[s]}</p>'
                   f'{BOX if s in G.COMMENTARY_SECTIONS else ""}</section>' for s in SECTIONS)
    return f'<body data-register="da"><section class="card headline-card"><h1>제목</h1></section>{secs}</body>'


def test_clean_draft_passes():
    assert G.check(_html(), _diag()) == []


def test_bond_direction_word_must_match_the_data():
    out = G.check(_html(flows='이번 주 거주자는 해외채권을 순매수했다.'), _diag())
    assert any('해외채권' in v for v in out)


def test_four_week_sentence_is_checked_against_the_four_week_sum():
    assert G.check(_html(flows='4주 합계로는 해외 중장기채를 순매수했다.'), _diag()) == []
    out = G.check(_html(flows='4주 합계로는 해외 중장기채를 순매도했다.'), _diag())
    assert out


def test_hedge_paragraph_needs_the_approximation_label():
    out = G.check(_html(flows='헤지 후 미 국채가 JGB 보다 낮다.'), _diag())
    assert any('근사' in v for v in out)
    assert G.check(_html(flows='근사로 본 헤지 후 미 국채가 JGB 보다 낮다.'), _diag()) == []


def test_positioning_without_its_tuesday_date_is_blocked():
    out = G.check(_html(yen='CFTC 엔 선물 포지션은 엔 매수 쪽이다.'), _diag())
    assert any('기준일' in v for v in out)


def test_scenario_must_name_both_branches():
    out = G.check(_html(scenario='인상 지속 쪽으로 기울었다.'), _diag())
    assert any('인상 중단' in v for v in out)


def test_invented_number_is_blocked_but_a_news_number_is_allowed():
    out = G.check(_html(boj='물가가 3.7% 올랐다.'), _diag())
    assert any('3.7' in v for v in out)
    assert G.check(_html(boj='물가가 3.7% 올랐다.'), _diag(), news_texts=['CPI 3.7% 상승']) == []


def test_failed_source_blocks():
    out = G.check(_html(), _diag(fetch_status={'mof:week': 'error: 403'}))
    assert any('mof:week' in v for v in out)


def test_missing_section_is_named():
    html = _html().replace('data-section="equity"', 'data-section="x"')
    assert any('equity' in v for v in G.check(html, _diag()))


def test_korean_jo_eok_amounts_are_read_as_one_number():
    # 「1조 6,065억 엔」은 16,065억 엔이다. 쪼개 읽으면 6065 가 창작으로 걸린다.
    d = _diag(flows={**_diag()['flows'], 'res_foreign_ltdebt_4w': -16065,
                     'res_foreign_ltdebt_4w_word': '순매도'})
    assert G.check(_html(flows='4주 합계로 해외 중장기채를 1조 6,065억 엔 순매도했다.'), d) == []


def test_korean_dates_and_week_keys_are_not_figures():
    html = _html(boj='9월 회의(9월 17~18일)의 의견 요약은 10월 1일에 나온다.').replace(
        '<h1>제목</h1>', '<h1>제목</h1><p>2026-W39</p>')
    assert G.check(html, _diag()) == []


def test_analysis_sections_need_a_commentary_box():
    html = _html()
    i = html.index('data-section="flows"')
    j = html.index('</section>', i)
    out = G.check(html[:i] + html[i:j].replace(BOX, '') + html[j:], _diag())
    assert any('flows' in v and '해석' in v for v in out)


def test_standalone_jo_is_checked_as_a_unit_amount():
    # codex #13: 「2조 엔」은 작은 정수 2 로 면제되던 길.
    out = G.check(_html(flows='거주자는 해외채권을 2조 엔 순매도했다.'), _diag())
    assert any('20000' in v for v in out)


def test_direction_is_checked_outside_the_flows_section_too():
    out = G.check(_html(scenario='인상 지속과 인상 중단 가운데, 해외채권을 순매수한 흐름이 인상 지속을 받친다.'),
                  _diag())
    assert any('해외채권' in v for v in out)


def test_spread_legs_too_far_apart_are_blocked():
    d = _diag(core={'usjp2y': {'asof_gap_days': 5, 'asof_us': '2026-09-25', 'asof_jp': '2026-09-20'}})
    assert any('기준일' in v and '5일' in v for v in G.check(_html(), d))


def test_cli_reads_the_data_dir_it_is_given(tmp_path):
    """발행 뒤 재검사는 발행 커밋에서 꺼낸 근거를 본다 — 작업 폴더의 japan/data 가 아니다 (2026-10-01)."""
    import json
    import os
    import subprocess
    import sys
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    data = tmp_path / 'ev'
    data.mkdir()
    (data / '2099-W01.json').write_text(json.dumps({}), encoding='utf-8')
    (data / '2099-W01.news.json').write_text(json.dumps([]), encoding='utf-8')
    page = tmp_path / 'p.html'
    page.write_text('<html><body><p>x</p></body></html>', encoding='utf-8')
    p = subprocess.run([sys.executable, os.path.join(root, 'scripts/check_japan.py'), '--html', str(page),
                        '--key', '2099-W01', '--datadir', str(data)],
                       capture_output=True, text=True, cwd=str(tmp_path))
    assert 'FATAL' not in p.stdout + p.stderr and 'unrecognized' not in p.stderr


def test_research_estimates_and_article_urls_never_authorize_market_numbers():
    diag = _diag(brokers={'broker_dir_0': {'url':'https://www.dir.co.jp/54328', 'summary_ko':'3.7% 전망'}})
    for n in ('3.7', '54328'):
        assert any(n in v for v in G.check(_html(boj=f'물가가 {n}% 올랐다.'), diag))


def test_cftc_dates_are_checked_inside_the_corresponding_cells():
    from japan import core, render
    p = dict(date='2026-12-16', prev_date='2026-12-14', four_back_date='2026-11-24',
             lev_net=-27749, lev_net_chg=-6865, lev_net_chg_4w=-20067, pct_3y=63)
    d = _diag(positioning=p, core={}, flows=None, signals=core.signals({}, [], p))
    tables = dict(core=render._t_core(d), yen=render._t_yen(d), scenario=render._t_signals(d))
    def issues(tables):
        return [v for v in G.check(_html(**tables), d) if '비교일' in v]
    assert not issues(tables)
    for key, table in tables.items():
        altered = table.replace('2026-11-24', '2026-12-14') + '<p>2026-11-24 대비</p>'
        assert any(key in v for v in issues(dict(tables, **{key: altered})))

    for key in ('core', 'yen'):
        altered = tables[key].replace('2026-12-16', '2026-12-15')
        assert any(key in v for v in issues(dict(tables, **{key: altered})))
    bad = _html(**dict(tables, yen='12월 16일 화요일 기준 엔 선물 포지션.</p>' + tables['yen']))
    assert any('요일' in v for v in G.check(bad, d))

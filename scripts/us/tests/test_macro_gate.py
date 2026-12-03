from us import macro
from us.macro_gate import (_check_groups, check, parse_group_blocks,
                           parse_transmission_cells, section_macro)

REPORT_DATE = '2026-08-18'

DIRS = {'equities': 0, 'bonds': 1, 'fx': -1, 'energy': 0,
        'metals': 1, 'memory': 1, 'ai_infra': 0}


GROUP_TEXT = {
    'rates': '실질금리 상단이 눌린다. 확인 지표는 Core PCE 3.3% 하회.',
    'demand': '최종수요가 버티는 한 이익 추정치는 유지된다. 확인 지표는 소매판매 0.4% 반등.',
    'dollar': '금리차가 좁혀지며 달러가 약해진다. 확인 지표는 DXY 96.5 하회.',
    'ai_cycle': '캐펙스 사이클이 지표 사이클과 분리돼 있다. 확인 지표는 HBM 계약가 8% 인상.',
}


def strip(dirs):
    """The at-a-glance direction row — one badge per asset, marker inside."""
    items = ''.join(
        f'<span class="mt-item"><b>{a}</b> '
        f'<span data-macro-asset="{a}" data-direction="{d}">'
        f'{macro.TRANSMISSION_LABELS[d]}</span> '
        f'<span class="sub">4영업일</span></span>'
        for a, d in dirs.items())
    return f'<div class="mt-strip">{items}</div>'


def groups(text=None, skip=()):
    text = text or GROUP_TEXT
    out = ''
    for key, label, assets in macro.TRANSMISSION_GROUPS:
        if key in skip:
            continue
        out += (f'<div data-macro-group="{key}"><h4>{label}</h4>'
                f'<p>{text.get(key, "")}</p></div>')
    return out


def build_html(growth=0, inflation=-1, dirs=None, scores=(0.12, -0.55), prob=68.0,
               reconcile=(), extra='', group_text=None, skip_groups=(), anatomy='',
               axes=True):
    dirs = DIRS if dirs is None else dirs
    rec = ''.join(f'<p data-reconcile="{k}">구조적으로는 다르나 스윙 구간에서는…</p>'
                  for k in reconcile)
    # 2026-09-19: 스탠스 해소 문단이 없어지고 반증조건이 그 자리를 맡는다
    fals = ('<p data-falsifier="1">9월 FOMC가 동결을 선택하거나 성명에서 인하 신호를 '
            '거둬들이면 이 판단을 재검토한다.</p>')
    name = macro.regime_name(growth, inflation)
    return (
        '<section><h2>전략 코멘트</h2><p>…</p></section>'
        '<section><h2>매크로</h2>'
        f'<p>국면은 <span data-macro="regime" data-growth="{growth}" '
        f'data-inflation="{inflation}">{name}</span>이다. '
        f'성장축 {scores[0]}, 인플레축 {scores[1]}. '
        f'9월 인하 확률은 {prob}%.</p>'
        f'{ax_strip() if axes else ""}'
        f'{strip(dirs)}{rec}{fals}{extra}{groups(group_text, skip_groups)}</section>'
        f'<section><h2>13. 경제지표 대시보드</h2><table><tr><td>CPI YoY</td></tr></table>'
        f'{anatomy}</section>')


def macro_file(growth=0, inflation=-1, dirs=None, since='2026-08-10',
               date='2026-08-17', timing='2026-09 FOMC', prob=68.0, history=None):
    dirs = DIRS if dirs is None else dirs
    return {
        'report_date': date,
        'horizon': '3-6개월',
        'regime': {'growth': growth, 'inflation': inflation, 'since': since,
                   'thesis': '…'},
        'policy_path': {'stance': 'cut', 'timing': timing, 'prob_pct': prob,
                        'thesis': '…', 'falsifier': '…'},
        'transmission': {a: {'direction': d, 'since': since, 'channel': '…',
                             'confirm': '…'} for a, d in dirs.items()},
        'history': history or [],
        'last_seen': {},
    }


def eval_file(allowed=None, dirs=None, new_releases=('CPI YoY',), growth=0, inflation=-1):
    dirs = DIRS if dirs is None else dirs
    return {
        'report_date': REPORT_DATE,
        'bootstrap': False,
        'new_releases': list(new_releases),
        'allowed_regimes': allowed or [[growth, inflation], [growth - 1, inflation]],
        'regime': {'growth': growth, 'inflation': inflation},
        'scores': {'growth_score': 0.12, 'inflation_score': -0.55},
        'transmission': {a: {'direction': d,
                             'allowed_directions': sorted({d, 0, max(-1, d - 1),
                                                           min(1, d + 1)})}
                         for a, d in dirs.items()},
    }


FOUR_AXES = {'Labor': '보합', 'Activity': '악화',
             'Consumption': '악화', 'Inflation': '둔화'}


def next_file(**kw):
    kw.setdefault('date', REPORT_DATE)
    out = macro_file(**kw)
    # 4축 방향은 내일의 축약일 판정이 대조할 값이다 — 승계 계약의 일부(2026-08-30).
    out.setdefault('axis_directions', dict(FOUR_AXES))
    return out


# --- location ---------------------------------------------------------------

def test_macro_section_is_located_and_bounded():
    s = section_macro(build_html())
    assert 'data-macro="regime"' in s and '멀티에셋 매니저' not in s


def test_missing_section_is_the_only_violation():
    assert check('<p>없음</p>', macro_file(), eval_file(), next_file()) == \
        ['§8(매크로) 섹션을 찾을 수 없다']


def test_parse_reads_every_transmission_marker():
    cells = parse_transmission_cells(section_macro(build_html()))
    assert set(cells) == set(macro.TRANSMISSION_ASSETS)
    assert cells['bonds']['direction'] == 1


# --- regime -----------------------------------------------------------------

def test_clean_report_passes():
    assert check(build_html(), macro_file(), eval_file(), next_file()) == []


def test_regime_name_must_match_the_grid():
    html = build_html().replace('>골디락스<', '>완만한 디스인플레 국면<')
    assert any('통제 어휘' in x for x in
               check(html, macro_file(), eval_file(), next_file()))


def test_regime_outside_allowed_regimes_is_rejected():
    ev = eval_file(allowed=[[0, -1]])
    html = build_html(growth=-1, inflation=-1)
    nxt = next_file(growth=-1, inflation=-1, since=REPORT_DATE,
                    history=[{'date': REPORT_DATE, 'from': [0, -1], 'to': [-1, -1],
                              'reason': '…'}])
    assert any('허용 범위' in x for x in check(html, macro_file(), ev, nxt))


def test_axis_scores_must_be_quoted_in_the_section():
    html = build_html(scores=('', ''))
    assert any('축 점수' in x for x in
               check(html, macro_file(), eval_file(), next_file()))


# --- transmission -----------------------------------------------------------

def test_missing_transmission_badge_is_flagged():
    dirs = {k: v for k, v in DIRS.items() if k != 'metals'}
    html = build_html(dirs=dirs)
    assert any('metals' in x for x in
               check(html, macro_file(), eval_file(), next_file(dirs=dirs)))


def test_direction_outside_allowed_is_rejected():
    ev = eval_file()
    ev['transmission']['equities']['allowed_directions'] = [0]
    dirs = dict(DIRS, equities=1)
    html = build_html(dirs=dirs)
    nxt = next_file(dirs=dirs, since=REPORT_DATE)
    assert any('equities' in x and '허용' in x for x in check(html, macro_file(), ev, nxt))


def test_transmission_label_must_match_the_controlled_vocabulary():
    html = build_html().replace('>우호<', '>중립~우호<')
    assert any('통제 어휘' in x for x in
               check(html, macro_file(), eval_file(), next_file()))


# --- §9 reconciliation ------------------------------------------------------

def test_policy_timing_cannot_move_without_a_release_or_a_probability_jump():
    ev = eval_file(new_releases=())
    nxt = next_file(timing='2026-10 FOMC', prob=70.0)
    html = build_html(prob=70.0)
    assert any('정책 경로' in x for x in check(html, macro_file(), ev, nxt))


def test_policy_timing_may_move_on_a_large_probability_shift():
    ev = eval_file(new_releases=())
    nxt = next_file(timing='2026-10 FOMC', prob=40.0)
    html = build_html(prob=40.0)
    assert check(html, macro_file(), ev, nxt) == []


def test_policy_probability_must_appear_in_the_section():
    html = build_html(prob=68.0).replace('9월 인하 확률은 68.0%.', '9월 인하 우위.')
    assert any('확률' in x for x in check(html, macro_file(), eval_file(), next_file()))


# --- macro_next.json --------------------------------------------------------

def test_missing_next_file_is_fatal():
    assert any('macro_next.json' in x for x in
               check(build_html(), macro_file(), eval_file(), None))


def test_next_file_must_be_dated_today():
    assert any('report_date' in x for x in
               check(build_html(), macro_file(), eval_file(), next_file(date='2026-08-17')))


def test_next_file_regime_must_match_the_section():
    nxt = next_file(growth=-1, inflation=-1, since=REPORT_DATE)
    assert any('§8 표식' in x for x in check(build_html(), macro_file(), eval_file(), nxt))


def test_changed_regime_must_update_since_and_history():
    ev = eval_file(allowed=[[0, -1], [-1, -1]])
    html = build_html(growth=-1, inflation=-1)
    nxt = next_file(growth=-1, inflation=-1, since='2026-08-10')
    out = check(html, macro_file(), ev, nxt)
    assert any('since' in x for x in out)
    assert any('history' in x for x in out)


def test_changed_transmission_direction_must_update_since():
    ev = eval_file()
    dirs = dict(DIRS, energy=1)
    html = build_html(dirs=dirs)
    nxt = next_file(dirs=dirs)     # since left at the old date
    assert any('energy' in x and 'since' in x for x in check(html, macro_file(), ev, nxt))


# --- channel groups ---------------------------------------------------------

def test_every_channel_group_must_be_present():
    out = check(build_html(skip_groups=('dollar',)), macro_file(), eval_file(),
                next_file())
    assert any('dollar' in x for x in out)


def test_group_block_without_a_number_is_flagged():
    text = dict(GROUP_TEXT, rates='실질금리 상단이 눌린다. 추이를 지켜본다.')
    out = check(build_html(group_text=text), macro_file(), eval_file(), next_file())
    assert any('rates' in x and '확인 지표' in x for x in out)


def test_parse_group_blocks_slices_each_channel():
    blocks = parse_group_blocks(section_macro(build_html()))
    assert set(blocks) == {k for k, _, _ in macro.TRANSMISSION_GROUPS}
    assert 'Core PCE' in blocks['rates']
    assert 'Core PCE' not in blocks['demand']


# --- release anatomy --------------------------------------------------------

RELEASES = [{'key': 'cpi', 'label': '소비자물가(CPI)', 'tier': 1, 'agency': 'BLS',
             'url': 'https://www.bls.gov/news.release/cpi.nr0.htm',
             'primary': 'CPI YoY',
             'indicators': [{'name': 'CPI YoY', 'actual': 3.54, 'previous': 3.73,
                             'ref_period': '2026-07-01'}],
             'components': [{'label': '에너지', 'actual': -1.484},
                            {'label': '주거비(shelter)', 'actual': 0.139},
                            {'label': '서비스 ex-에너지', 'actual': 0.228}]}]

ANATOMY = ('<div data-release="cpi"><h4>7월 CPI 3.54%</h4>'
           '<p>헤드라인 3.54%는 전월 3.73%에서 내려왔다. 에너지가 -1.5% 빠지며 끌어내렸고 '
           '주거비는 +0.14%로 여전히 붙어 있다. 출처 BLS.</p></div>')


def rel_eval(releases=None, **kw):
    ev = eval_file(**kw)
    ev['headline_releases'] = RELEASES if releases is None else releases
    return ev


def test_new_release_requires_an_anatomy_block():
    out = check(build_html(), macro_file(), rel_eval(), next_file())
    assert any('cpi' in x for x in out)


def test_anatomy_block_satisfies_the_requirement():
    out = check(build_html(anatomy=ANATOMY), macro_file(), rel_eval(), next_file())
    assert out == []


def test_anatomy_must_quote_the_headline_number():
    block = (ANATOMY.replace('<h4>7월 CPI 3.54%</h4>', '<h4>7월 CPI</h4>')
                    .replace('헤드라인 3.54%는 전월 3.73%에서', '헤드라인은 전월 3.73%에서'))
    out = check(build_html(anatomy=block), macro_file(), rel_eval(), next_file())
    assert any('cpi' in x and '실제값' in x for x in out)


def test_anatomy_must_name_the_primary_source():
    block = ANATOMY.replace(' 출처 BLS.', '')
    out = check(build_html(anatomy=block), macro_file(), rel_eval(), next_file())
    assert any('cpi' in x and '원본 발표' in x for x in out)


def test_headline_number_alone_is_not_anatomy():
    block = ('<div data-release="cpi"><p>7월 CPI는 3.54%로 나왔다. 출처 BLS.</p></div>')
    out = check(build_html(anatomy=block), macro_file(), rel_eval(), next_file())
    assert any("cpi" in x and "구성 항목" in x for x in out)


def test_a_year_is_not_counted_as_a_component_figure():
    rel = dict(RELEASES[0]); rel.pop('components')
    block = ('<div data-release="cpi"><p>2026년 7월 CPI는 3.54%. 출처 BLS.</p></div>')
    out = check(build_html(anatomy=block), macro_file(), rel_eval([rel]), next_file())
    assert any('cpi' in x and '세부' in x for x in out)


def test_a_quiet_day_may_not_carry_a_market_comment_card():
    """2026-08-20 사용자 지시 — 새 발표가 없는 날은 굳이 코멘트를 달지 않는다.

    The 08-19 brief opened its 시장 해석 card with 「오늘은 새로 발표된 헤드라인
    경제지표가 없는 날이었다」 and then talked about something else entirely.
    """
    html = build_html(extra='<div class="card"><h4>시장 해석</h4><p>오늘은 발표가 없었다.</p></div>')
    out = check(html, macro_file(), eval_file(), next_file())
    assert any('시장 해석' in x for x in out)


def test_a_release_day_keeps_its_market_comment_card():
    html = build_html(anatomy=ANATOMY,
                      extra='<div class="card"><h4>시장 해석</h4><p>10년물 -1.8bp.</p></div>')
    assert check(html, macro_file(), rel_eval(), next_file()) == []


def test_the_next_release_calendar_is_welcome_on_a_quiet_day():
    html = build_html(extra='<div class="card"><h4>다음 발표 일정</h4><p>9/16 FOMC.</p></div>')
    assert check(html, macro_file(), eval_file(), next_file()) == []


def test_quiet_day_needs_no_anatomy_block():
    assert check(build_html(), macro_file(), rel_eval(releases=[]), next_file()) == []


def test_anatomy_must_cite_the_components_that_moved():
    """The whole point: a block that names no basket line has not decomposed anything."""
    block = ('<div data-release="cpi"><p>7월 CPI 3.54%는 전월 3.73%에서 0.19%p '
             '내려왔다. 출처 BLS.</p></div>')
    out = check(build_html(anatomy=block), macro_file(), rel_eval(), next_file())
    assert any("cpi" in x and "구성 항목" in x for x in out)


def test_one_component_is_not_enough():
    block = ('<div data-release="cpi"><p>7월 CPI 3.54%. 에너지가 -1.5% 빠졌다. '
             '전월 3.73%. 출처 BLS.</p></div>')
    out = check(build_html(anatomy=block), macro_file(), rel_eval(), next_file())
    assert any("cpi" in x and "구성 항목" in x for x in out)


def test_a_one_line_breakdown_asks_for_that_line_not_two():
    """2026-09-30 — retail-sales carries a single component (자동차 제외). Asking for two
    cited lines made every retail-sales day unpublishable; the 9/29 brief was held."""
    rel = dict(RELEASES[0], components=[{'label': '에너지', 'actual': -1.484}])
    block = ('<div data-release="cpi"><p>7월 CPI 3.54%는 전월 3.73%에서 내려왔다. '
             '에너지가 -1.484% 빠졌다. 출처 BLS.</p></div>')
    assert check(build_html(anatomy=block), macro_file(), rel_eval([rel]), next_file()) == []


def test_a_one_line_breakdown_still_has_to_be_cited():
    rel = dict(RELEASES[0], components=[{'label': '에너지', 'actual': -1.484}])
    block = ('<div data-release="cpi"><p>7월 CPI 3.54%, 전월 3.73%, MoM 0.07%. '
             '출처 BLS.</p></div>')
    out = check(build_html(anatomy=block), macro_file(), rel_eval([rel]), next_file())
    assert any("cpi" in x and "구성 항목" in x for x in out)


def test_a_one_line_breakdown_does_not_excuse_a_headline_only_block():
    """Citing the one line is not a dissection — the figure-count floor still applies."""
    rel = dict(RELEASES[0], components=[{'label': '에너지', 'actual': -1.484}])
    block = ('<div data-release="cpi"><p>에너지가 -1.484% 빠졌다. 출처 BLS.</p></div>')
    out = check(build_html(anatomy=block), macro_file(), rel_eval([rel]), next_file())
    assert any("cpi" in x and "헤드라인 수치에서 멈췄다" in x for x in out)


def test_a_one_line_breakdown_is_held_to_the_no_breakdown_floor():
    """codex 2026-09-30 — seven rounds of a tighter floor (unit-only figures, date masks,
    headline subtraction) each traded a bypass for a false block. The thin basket now asks
    exactly what a release with no breakdown asks, plus the one line it does have."""
    rel = dict(RELEASES[0], components=[{'label': '에너지', 'actual': -1.484}])
    block = ('<div data-release="cpi"><p>CPI는 3.54%로, 전월 3.73에서 내려왔다. '
             '에너지는 -1.484% 빠졌다. 출처 BLS.</p></div>')
    assert check(build_html(anatomy=block), macro_file(), rel_eval([rel]), next_file()) == []
    bare = dict(RELEASES[0]); bare.pop('components')
    assert check(build_html(anatomy=block), macro_file(), rel_eval([bare]), next_file()) == []


def test_a_release_without_a_known_breakdown_falls_back_to_the_figure_count():
    rel = dict(RELEASES[0]); rel.pop('components')
    block = ('<div data-release="cpi"><p>CPI 3.54%, 전월 3.73%, MoM 0.07%. 출처 BLS.</p></div>')
    assert check(build_html(anatomy=block), macro_file(), rel_eval([rel]), next_file()) == []


def test_anatomy_in_the_macro_section_is_not_where_it_belongs():
    """It was §8 briefly; the numbers live in §13, so the dissection sits with them."""
    out = check(build_html(extra=ANATOMY), macro_file(), rel_eval(), next_file())
    assert any('cpi' in x and '해부 블록이 없다' in x for x in out)


def test_merged_layout_keeps_the_dissection_with_the_axis_tables():
    """2026-08-20 사용자 지시 — 지표 표가 §8 안으로 들어와 축 진단 바로 아래 붙는다.

    There is no separate 경제지표 대시보드 section any more, so the dissection that used
    to live at the back now sits inside the macro section, still next to its numbers.
    """
    html = build_html(extra='<div class="card"><h3>물가</h3>' + ANATOMY + '</div>').replace(
        '<section><h2>13. 경제지표 대시보드</h2><table><tr><td>CPI YoY</td></tr></table></section>', '')
    assert '경제지표 대시보드' not in html
    assert check(html, macro_file(), rel_eval(), next_file()) == []


def test_merged_layout_wants_the_block_inside_an_axis_card():
    """2026-11-08: outside a card the block is not attached to any axis table."""
    html = build_html(extra=ANATOMY).replace(
        '<section><h2>13. 경제지표 대시보드</h2><table><tr><td>CPI YoY</td></tr></table></section>', '')
    out = check(html, macro_file(), rel_eval(), next_file())
    assert any('카드' in x for x in out)


def test_merged_layout_still_demands_the_dissection():
    html = build_html().replace(
        '<section><h2>13. 경제지표 대시보드</h2><table><tr><td>CPI YoY</td></tr></table></section>', '')
    out = check(html, macro_file(), rel_eval(), next_file())
    assert any('cpi' in x and '해부 블록이 없다' in x for x in out)


def test_a_release_block_does_not_swallow_the_following_section():
    block = '<div data-release="cpi"><p>CPI 3.54%. 출처 BLS.</p></div>'
    html = build_html(anatomy=block) + '<section><p>에너지 -1.484 주거비 0.139</p></section>'
    out = check(html, macro_file(), rel_eval(), next_file())
    assert any("cpi" in x and "구성 항목" in x for x in out)


# --- published-surface hygiene ----------------------------------------------

def test_internal_filenames_never_reach_the_page():
    """The 2026-08-17 brief published '…로 보도, research_notes.md)'."""
    html = build_html(extra='<p>동결 확률 68% (research_notes.md)</p>')
    out = check(html, macro_file(), eval_file(), next_file())
    assert any('research_notes.md' in x for x in out)


def test_every_pipeline_artifact_is_covered():
    for name in ('macro_metrics.json', 'econ_indicators.json',
                 'macro_next.json', 'market_data.json'):
        html = build_html(extra=f'<p>근거는 {name}이다</p>')
        out = check(html, macro_file(), eval_file(), next_file())
        assert any(name in x for x in out), name


def test_z_score_jargon_is_rejected():
    html = build_html(extra='<p>고용은 signed-z 0.895로 축을 끌어올렸다</p>')
    out = check(html, macro_file(), eval_file(), next_file())
    assert any('내부 지표' in x for x in out)


def test_ordinary_prose_is_untouched():
    html = build_html(extra='<p>고용은 구인건수가 개선을 주도했다</p>')
    assert check(html, macro_file(), eval_file(), next_file()) == []


def test_buy_side_label_is_rejected():
    """2026-08-22 사용자 지시 — 발행본에서 「buy-side」를 쓰지 않는다."""
    for word in ('buy-side 종합 해석', 'Buy-side 해석', 'buy side 관점', '바이사이드 시각'):
        html = build_html(extra=f'<p>{word}으로 정리하면</p>')
        out = check(html, macro_file(), eval_file(), next_file())
        assert any('buy-side' in x for x in out), word


def test_strategy_wording_passes():
    html = build_html(extra='<p>전략 코멘트로 정리하면 방어적이다</p>')
    assert check(html, macro_file(), eval_file(), next_file()) == []


def test_hygiene_covers_the_whole_page_not_just_the_macro_section():
    html = build_html() + '<section><p>출처 research_notes.md</p></section>'
    out = check(html, macro_file(), eval_file(), next_file())
    assert any('research_notes.md' in x for x in out)


# --- four-axis strip --------------------------------------------------------

def ax_strip(dirs=('개선', '개선', '악화', '둔화')):
    keys = ('Labor', 'Activity', 'Consumption', 'Inflation')
    items = ''.join(f'<span class="ax-item"><b>{k}</b> '
                    f'<span data-axis="{k}">{d}</span></span>'
                    for k, d in zip(keys, dirs))
    return f'<div class="ax-strip">{items}</div>'


def test_four_axis_strip_is_required():
    out = check(build_html(axes=False), macro_file(), eval_file(), next_file())
    assert any('4축' in x and '스트립' in x for x in out)


def test_four_axis_strip_satisfies_the_check():
    assert check(build_html(), macro_file(), eval_file(), next_file()) == []


def test_a_missing_axis_is_named():
    keys = ('Labor', 'Activity', 'Consumption')
    strip_html = ''.join(f'<span data-axis="{k}">개선</span>' for k in keys)
    out = check(build_html(axes=False, extra=strip_html), macro_file(), eval_file(),
                next_file())
    assert any('Inflation' in x for x in out)


# --- 축약일 완화 (설계 5, 2026-08-30) ---

STRIP_ONLY = ('<section><h2>매크로</h2>'
              '<p>전달경로 판정은 전일과 같다.</p></section>')


def test_abbreviated_posts_before_the_asset_view_keep_the_old_fold():
    """새 방식 전 글(축약일, 블록 없이 스트립만)은 발행 뒤 재검사에서도 통과한다 — 그날부터는 매일 블록."""
    from us.macro_gate import ASSET_VIEW_FROM, _check_transmission
    old, new = [], []
    _check_transmission(STRIP_ONLY, {'abbreviated': True, 'report_date': '2026-12-02', 'transmission': {}}, old)
    _check_transmission(STRIP_ONLY, {'abbreviated': True, 'report_date': ASSET_VIEW_FROM, 'transmission': {}}, new)
    assert not any('서술 블록' in x for x in old)
    assert sum('서술 블록' in x for x in new) == 4


def test_every_day_requires_narrated_blocks():
    """2026-12-03 — 축약일 면제 폐지: 경로 블록 넷은 매일 있어야 한다."""
    v = []
    _check_groups(STRIP_ONLY, v)
    assert len(v) == 4


def test_macro_next_must_carry_axis_directions():
    """4축 방향을 승계하지 않으면 축약일 판정이 조용히 무력해진다."""
    from us.macro_gate import _check_policy
    nxt = {'policy_path': {'timing': '2026-12', 'prob_pct': 68.4}}
    v = []
    _check_policy('동결 확률은 68.4%다.', {'policy_path': {'timing': '2026-12'}},
                  {}, nxt, v)
    assert any('axis_directions' in x for x in v)

    # 존재만 보면 못 막는다 — 축 하나만 담아도, 아무 키나 담아도 통과했다
    # (2026-09-06 codex 검토에서 `{"junk": "x"}` 로 재현).
    for broken in ({'Labor': '보합'}, {'junk': 'x'}, {'Labor': '보합', 'Activity': None,
                                                     'Consumption': '악화', 'Inflation': '둔화'}):
        v = []
        _check_policy('동결 확률은 68.4%다.', {'policy_path': {'timing': '2026-12'}},
                      {}, dict(nxt, axis_directions=broken), v)
        assert any('axis_directions' in x for x in v), broken

    v = []
    _check_policy('동결 확률은 68.4%다.', {'policy_path': {'timing': '2026-12'}},
                  {}, dict(nxt, axis_directions=FOUR_AXES), v)
    assert v == []


def test_carried_axis_directions_must_equal_todays_computed_ones():
    """승계값이 오늘 계산값과 달라도 통과하면 내일 판정이 엉뚱한 값과 대조한다."""
    from us.macro_gate import _check_policy
    nxt = {'policy_path': {'timing': '2026-12', 'prob_pct': 68.4},
           'axis_directions': dict(FOUR_AXES, Labor='개선')}
    v = []
    _check_policy('동결 확률은 68.4%다.', {'policy_path': {'timing': '2026-12'}},
                  {'axis_directions': FOUR_AXES}, nxt, v)
    assert any('오늘' in x for x in v), v

    v = []
    _check_policy('동결 확률은 68.4%다.', {'policy_path': {'timing': '2026-12'}},
                  {'axis_directions': FOUR_AXES},
                  dict(nxt, axis_directions=dict(FOUR_AXES)), v)
    assert v == []


def test_an_abbreviated_day_may_not_move_the_policy_path():
    """축약일은 「전일과 겹쳐 새로 쓸 것이 없는 날」이다. 그런 날 시점을 옮기면
    축약 판정 자체가 틀렸다는 뜻이므로 확률이 크게 움직였어도 세우고 본다
    (2026-09-06 codex 검토: 축약일 + timing 변경 + 50→70 이 통과했다)."""
    from us.macro_gate import _check_policy
    prev = {'policy_path': {'timing': '2026-12', 'prob_pct': 50.0}}
    nxt = {'policy_path': {'timing': '2026-10', 'prob_pct': 70.0},
           'axis_directions': FOUR_AXES}
    v = []
    _check_policy('확률은 70.0%다.', prev,
                  {'abbreviated': True, 'new_releases': []}, nxt, v)
    assert any('축약일' in x for x in v), v

    # 축약일이 아니면 15%p 이동은 지금까지처럼 정당한 근거다.
    v = []
    _check_policy('확률은 70.0%다.', prev,
                  {'abbreviated': False, 'new_releases': []}, nxt, v)
    assert v == []


# ── 2026-09-19 스탠스 삭제: 해소 문단이 사라지고 반증조건이 그 자리를 맡는다 ──
def _macro_page(extra=''):
    return ('<html><body><main><section><h2>매크로</h2>'
            '<p data-macro="regime">레짐 서술</p>'
            + extra + '</section></main></body></html>')


def test_the_falsifier_must_reach_the_page():
    """스탠스가 지던 「무엇이 나오면 이 판단이 바뀌나」를 매크로가 넘겨받는다."""
    from us.macro_gate import check_falsifier
    nxt = {'policy_path': {'falsifier': '9월 16일 FOMC가 동결을 선택하면 재검토한다.'}}
    assert check_falsifier(_macro_page(), nxt) != []


def test_a_page_carrying_the_falsifier_passes():
    from us.macro_gate import check_falsifier
    nxt = {'policy_path': {'falsifier': '9월 16일 FOMC가 동결을 선택하면 재검토한다.'}}
    page = _macro_page('<p data-falsifier="1">9월 16일 FOMC가 동결을 선택하면 '
                       '이 판단을 재검토한다.</p>')
    assert check_falsifier(page, nxt) == []


def test_an_empty_falsifier_marker_is_not_a_statement():
    from us.macro_gate import check_falsifier
    nxt = {'policy_path': {'falsifier': '동결이면 재검토'}}
    assert check_falsifier(_macro_page('<p data-falsifier="1"></p>'), nxt) != []


def test_no_falsifier_in_the_book_means_no_obligation():
    from us.macro_gate import check_falsifier
    assert check_falsifier(_macro_page(), {'policy_path': {}}) == []


def test_the_reconciliation_check_is_gone_with_the_stance_book():
    import us.macro_gate as g
    assert not hasattr(g, '_check_reconciliation')


# --- 정책 경로 확률: 면제·사건 연속성 ----------------------------------------
# FedWatch 원천 대조(moomoo 장부)는 2026-10-01 moomoo 제거와 함께 없앴다.
# 남은 두 계약은 원천과 무관하다 — 비울 때는 사유를 적고, 회의·구간을
# 갈아탄 확률 차이로 시점을 옮기지 않는다.

from us import macro_gate as MG  # noqa: E402


def _policy_html(prob):
    return (f'<section id="s8"><p>다음 회의 동결 확률은 {prob}%다.</p>'
            f'<p data-falsifier="1">근원 물가가 0.4%를 넘으면 이 판단은 틀린다.</p>'
            f'</section>')


def _nxt(**kw):
    path = {'timing': '12월', 'prob_pct': 57.6, 'prob_meeting': '2026-10-28',
            'prob_range_lower': 4.00}
    path.update(kw)
    return {'policy_path': path}


def _policy_violations(html, nxt, prev=None):
    v = []
    MG._check_policy(html, prev, None, nxt, v)
    return [x for x in v if '§8' in x or 'prob' in x]


def test_a_cited_probability_passes_without_a_source_ledger():
    assert _policy_violations(_policy_html('57.6'), _nxt()) == []


def test_the_fedwatch_ledger_check_is_gone_with_moomoo():
    assert not hasattr(MG, '_check_prob_source')


def test_a_missing_probability_needs_an_explicit_exemption():
    bare = _policy_violations(_policy_html('—'), _nxt(prob_pct=None))
    assert any('prob_status' in x for x in bare)
    excused = _policy_violations(
        _policy_html('—'),
        _nxt(prob_pct=None, prob_status='unavailable',
             prob_note='웹 검색으로 확인되지 않음'))
    assert excused == []


def test_same_event_needs_meeting_and_both_bounds_equal():
    a = {'prob_meeting': '2026-10-28', 'prob_range_lower': 4.00}
    assert MG.same_event(a, dict(a))
    assert not MG.same_event(a, dict(a, prob_range_upper=4.25))
    assert not MG.same_event(a, dict(a, prob_meeting='2026-12-09'))
    assert not MG.same_event({}, {})


def test_a_timing_move_across_different_events_is_blocked():
    """9월 회의 40% → 10월 회의 100% 를 +60%p 이동으로 읽던 경로."""
    prev = {'policy_path': {'timing': '9월', 'prob_pct': 40.0,
                            'prob_meeting': '2026-09-16', 'prob_range_lower': 4.00}}
    nxt = _nxt(timing='10월', prob_pct=100.0, prob_meeting='2026-10-28',
               prob_range_lower=4.00)
    v = []
    MG._check_policy(_policy_html('100.0'), prev, {}, nxt, v)
    assert any('같은 사건이 아니다' in x for x in v)


def test_a_timing_move_within_the_same_event_still_uses_the_jump_rule():
    prev = {'policy_path': {'timing': '9월', 'prob_pct': 40.0,
                            'prob_meeting': '2026-10-28', 'prob_range_lower': 4.00}}
    v = []
    MG._check_policy(_policy_html('57.6'), prev, {}, _nxt(timing='10월'), v)
    assert not any('같은 사건이 아니다' in x for x in v)


# --- 원문이 없는 날의 해부 블록 (2026-11-06 계약) ------------------------------------

from us.macro_gate import _cited_distinct, raw_release_available, structured_figures  # noqa: E402

NO_RAW = {'report_date': '2026-08-14', 'status': 'complete',
          'releases': [{'key': 'cpi', 'ok': False, 'note': 'period_mismatch'}]}
WITH_RAW = {'report_date': '2026-08-14', 'status': 'complete',
            'releases': [{'key': 'cpi', 'ok': True, 'url': 'u'}]}
DATED = dict(RELEASES[0], components=[
    {'label': '에너지', 'actual': -1.484, 'ref_period': '2026-07-01'},
    {'label': '주거비(shelter)', 'actual': 0.139, 'ref_period': '2026-07-01'},
    {'label': '중고차', 'actual': 0.9, 'ref_period': '2026-06-01'}])   # other month


def test_raw_availability_reads_the_index():
    assert raw_release_available(None, 'cpi')                      # no index: old strict reading
    assert raw_release_available({'releases': [{'key': 'cpi', 'ok': True}]}, 'cpi')   # old schema
    assert raw_release_available(WITH_RAW, 'cpi')
    assert not raw_release_available(NO_RAW, 'cpi')
    assert not raw_release_available({'status': 'aborted', 'releases': []}, 'cpi')
    assert not raw_release_available({'status': 'complete', 'releases': []}, 'cpi')


def test_structured_figures_keep_only_the_primarys_month_and_distinct_values():
    figs = structured_figures(DATED, DATED['indicators'][0])
    assert figs == [3.54, 3.73, -1.484, 0.139]
    same = dict(DATED, indicators=[{'name': 'CPI YoY', 'actual': 3.54, 'previous': 3.54,
                                    'ref_period': '2026-07-01'}], components=[])
    assert structured_figures(same, same['indicators'][0]) == [3.54]


def test_without_raw_text_the_block_owes_the_structured_figures():
    block = ('<div data-release="cpi"><p>7월 CPI는 3.54%로 전월 3.73%에서 내려왔다. '
             '에너지는 -1.5%였다. 출처 BLS.</p></div>')
    assert check(build_html(anatomy=block), macro_file(), rel_eval([DATED]), next_file(),
                 releases=NO_RAW) == []


def test_without_raw_text_a_headline_only_block_still_fails():
    block = '<div data-release="cpi"><p>7월 CPI는 3.54%였다. 출처 BLS.</p></div>'
    out = check(build_html(anatomy=block), macro_file(), rel_eval([DATED]), next_file(),
                releases=NO_RAW)
    assert any('구조 수치' in x for x in out)


def test_without_raw_text_two_figures_are_enough_when_only_two_exist():
    rel = dict(DATED, components=[])
    block = '<div data-release="cpi"><p>7월 CPI는 3.54%, 전월 3.73%. 출처 BLS.</p></div>'
    assert check(build_html(anatomy=block), macro_file(), rel_eval([rel]), next_file(),
                 releases=NO_RAW) == []


def test_with_raw_text_the_old_breakdown_rule_holds():
    block = '<div data-release="cpi"><p>7월 CPI는 3.54%, 전월 3.73%. 출처 BLS.</p></div>'
    out = check(build_html(anatomy=block), macro_file(), rel_eval([DATED]), next_file(),
                releases=WITH_RAW)
    assert any('구성 항목' in x for x in out)


def test_a_figure_inside_a_bigger_number_does_not_count():
    assert _cited_distinct('지수는 10.5에서 0.55로', [0.5]) == 0
    assert _cited_distinct('지수는 0.5', [0.5]) == 1


def test_one_printed_figure_cannot_stand_for_two_values():
    # -0.5 and 0.5 are two structured values; one 「0.5%」 in the text is one citation.
    assert _cited_distinct('에너지는 0.5% 내렸다', [-0.5, 0.5]) == 1
    assert _cited_distinct('에너지는 0.5% 내렸고 식품은 0.5% 올랐다', [-0.5, 0.5]) == 2


def test_thousands_separator_is_a_spelling_of_the_value():
    assert _cited_distinct('청구는 194,750건', [194750.0]) == 1
    assert _cited_distinct('청구는 194,750건', [194.0, 750.0]) == 0


def test_rounded_spelling_counts():
    # number_forms gives one- and two-decimal spellings: -1.484 is cited as -1.5 or 1.48.
    assert _cited_distinct('에너지 -1.5%', [-1.484]) == 1
    assert _cited_distinct('에너지 1.48%', [-1.484]) == 1


def test_primary_missing_from_indicators_is_a_violation():
    rel = dict(RELEASES[0], primary='Core CPI YoY')
    out = check(build_html(anatomy=ANATOMY), macro_file(), rel_eval([rel]), next_file())
    assert any('대표 지표' in x for x in out)


def test_weekly_components_must_be_the_same_week():
    rel = {'key': 'claims', 'components': [{'actual': 1.0, 'ref_period': '2026-10-24'},
                                           {'actual': 2.0, 'ref_period': '2026-10-31'}]}
    prim = {'actual': 189000.0, 'previous': 196000.0, 'ref_period': '2026-10-31'}
    assert structured_figures(rel, prim) == [189000.0, 196000.0, 2.0]


def test_cited_respects_number_boundaries():
    from us.macro_gate import _cited
    assert not _cited('블록에는 10.5 만 있다', 0.5)
    assert _cited('블록에는 0.5 가 있다', 0.5)

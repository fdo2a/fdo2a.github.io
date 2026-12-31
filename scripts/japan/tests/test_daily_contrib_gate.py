"""기여도 날 조립·게이트 — 표·생성 문장 바이트 대조, 이동 문단의 인용·숫자·「지수 기여」 (codex 설계 1회차 #7)."""
import copy

from japan import daily_contrib as CB
from japan import daily_facts as FX
from japan import daily_gate as G
from japan import daily_render as R
from japan.tests.test_daily_contrib import _build
from japan.tests.test_daily_v2_gate import NEWS, PROSE, S
from japan.tests.test_daily_v2_render import v2
from us import readability as RD
from us.news_expand import expand

STOCKS = {'session': S, 'items': [
    {'guid': 'sb1', 'code': '9984', 'title': 'ソフトバンクＧ－大幅に4日続伸', 'media': 'トレーダーズ・ウェブ',
     'published': f'{S}T09:20:03+09:00', 'kind': 'single',
     'summary_ko': '소프트뱅크그룹은 앤트로픽 주가 상승이 이어지며 크게 올랐다.'},
    {'guid': 'te1', 'code': '8035', 'title': '東エレク－続落', 'media': '株探ニュース',
     'published': f'{S}T11:00:00+09:00', 'kind': 'single',
     'summary_ko': '도쿄일렉트론은 반도체 장비주 차익 실현 매물에 밀렸다.'},
]}


def snap(ok=True):
    d = v2()
    c = _build()
    if not ok:
        c = CB.fail('비중 CSV 날짜 2026-11-27 ≠ 직전 세션')
    d['contrib'] = c
    if ok:
        d['movers'] = CB.movers(S, c)
    return d


def movers_html(d, cite=None, extra=''):
    out = []
    for g in d['movers']['groups']:
        m = g['members'][0]
        sign = '+' if m['change_pct'] > 0 else '-'
        attrs = f' data-cite="{cite[g["id"]]}"' if cite and g['id'] in cite else ''
        why = '' if attrs else ' 확인된 재료는 없다.'
        out.append(f'<p data-mover="{g["id"]}"{attrs}>{m["name"]}({sign}{abs(m["change_pct"])}%)는 지수 기여 '
                   f'{abs(m["contrib"]):.1f}엔이었다.{why}{extra}</p>')
    return ''.join(out)


def body(d, equity, c=True):
    prose = dict(PROSE, equity=equity)
    parts = ['<section class="card headline-card"><h1>엔저 속 대형주만 올랐다</h1><p>넓은 시장은 약했다.</p></section>']
    for s in R.SECTIONS:
        gens = ''.join(f'<!--G:{g}-->' for g in R.GEN_PLACEHOLDERS.get(s, ()) + (R.C_GEN_PLACEHOLDERS.get(s, ()) if c else ()))
        tables = ''.join(f'<!--T:{t}-->' for t in R.table_placeholders(c).get(s, ()))
        parts.append(f'<section class="card" data-section="{s}"><h2>{R.TITLES[s]}</h2>{gens}{prose[s]}{tables}</section>')
    return '\n'.join(parts)


def page(d, equity, c=True):
    b = body(d, equity, c)
    order = R.order(None)
    assert R.validate_body(b, order, schema=2, c=c) == []
    b, errs = expand(b, NEWS)
    assert errs == []
    return RD.enhance_html(R.assemble(b, {'title': '엔저 속 대형주만 올랐다', 'summary': '넓은 시장은 약했다.'}, d))


def gate(h, d, stocks=STOCKS):
    return G.check(h, d, S, filename=f'{S}.html', news=NEWS, stocks=stocks)


def test_contrib_day_table_sentence_and_movers_pass():
    d = snap()
    h = page(d, '<p>반등이 넓지 않았다.</p>' + movers_html(d))
    assert gate(h, d) == []
    c = d['contrib']
    assert FX.gen_contrib(d) in h and f'기여 합계 {c["sum"]:,.2f}엔 · 공식 등락 {c["index_change"]:,.2f}엔' in h


def test_contrib_placeholders_required_only_on_contrib_day():
    d = snap()
    b = body(d, '<p>x</p>', c=False)
    errs = R.validate_body(b, R.order(None), schema=2, c=True)
    assert any('<!--T:contrib-->' in e for e in errs) and any('<!--G:contrib-->' in e for e in errs)
    assert any('<!--G:contrib-->' in e for e in R.validate_body(body(d, '<p>x</p>'), R.order(None), schema=2))


def test_cite_own_stock_evidence_passes_and_other_stock_blocked():
    d = snap()
    g_sb = next(g['id'] for g in d['movers']['groups'] if g['members'][0]['code'] == '9984')
    h = page(d, movers_html(d, cite={g_sb: 'sb1'}))
    assert gate(h, d) == []
    h = page(d, movers_html(d, cite={g_sb: 'te1'}))
    assert any('이 묶음 종목의 근거가 아니다' in x for x in gate(h, d))


def test_cite_missing_everywhere_blocked():
    d = snap()
    gid = d['movers']['groups'][0]['id']
    h = page(d, movers_html(d, cite={gid: 'nope'}))
    assert any('일간 뉴스·종목 근거 파일에 없다' in x for x in gate(h, d))


def test_article_figure_in_mover_paragraph_blocked():
    d = snap()
    h = page(d, movers_html(d, extra=' 장중 8643엔까지 밀렸다.'))
    assert any('8643' in x for x in gate(h, d))


def test_no_cite_needs_confirmed_phrase():
    d = snap()
    h = page(d, movers_html(d).replace(' 확인된 재료는 없다.', ''))
    assert any('원인 근거가 없다' in x for x in gate(h, d))


def test_index_contrib_words_outside_mover_blocked():
    d = snap()
    h = page(d, '<p>지수 기여는 정보통신이 컸다.</p>' + movers_html(d))
    assert any('움직인 종목 문단에서만' in x for x in gate(h, d))


def test_fallback_day_keeps_old_rules():
    d = snap(ok=False)
    assert not CB.is_on(d) and 'contrib' not in R.render_tables(d) and 'contrib' not in FX.generated(d)
    h = page(d, '<p>반등이 넓지 않았다.</p>', c=False)
    assert gate(h, d) == []


def test_old_snapshot_render_unchanged_by_contrib_key():
    d = v2()
    e = copy.deepcopy(d)
    e['contrib'] = CB.fail('x')
    assert R.render_tables(d) == R.render_tables(e) and FX.generated(d) == FX.generated(e)


def _real_1201():
    import json
    import os
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
    with open(os.path.join(root, 'japan', 'data', 'daily', '2026-12-01.json'), encoding='utf-8') as fh:
        d = json.load(fh)
    d['contrib'] = _build()
    d['movers'] = CB.movers('2026-12-01', d['contrib'])
    d['calendar']['event_day'] = []
    return d


def test_real_1201_snapshot_with_b_passes_and_blocks_article_figures():
    from japan import daily_b as B
    d = _real_1201()
    assert B.has_b(d) and CB.is_on(d)
    prose = {s: '<p>흐름을 지켜본다.</p>' for s in R.SECTIONS}
    prose['news'] = PROSE['news']

    def page_b(equity):
        prose['equity'] = equity
        parts = ['<section class="card headline-card"><h1>소프트뱅크그룹이 끌었다</h1><p>넓은 시장이 올랐다.</p></section>']
        for s in R.SECTIONS:
            gens = ''.join(f'<!--G:{g}-->' for g in R.GEN_PLACEHOLDERS.get(s, ()) + R.B_GEN_PLACEHOLDERS.get(s, ())
                           + R.C_GEN_PLACEHOLDERS.get(s, ()))
            tables = ''.join(f'<!--T:{t}-->' for t in R.table_placeholders(True).get(s, ()))
            parts.append(f'<section class="card" data-section="{s}"><h2>{R.TITLES[s]}</h2>{gens}{prose[s]}{tables}</section>')
        b = '\n'.join(parts)
        assert R.validate_body(b, R.order(None), schema=2, b=True, c=True) == []
        b, errs = expand(b, NEWS)
        return RD.enhance_html(R.assemble(b, {'title': '소프트뱅크그룹이 끌었다', 'summary': '넓은 시장이 올랐다.'}, d))

    ok = G.check(page_b(movers_html(d)), d, '2026-12-01', filename='2026-12-01.html', news=NEWS, stocks=STOCKS)
    assert ok == []
    bad = G.check(page_b(movers_html(d, extra=' 장중 3.5% 넘게 오르기도 했다.')), d, '2026-12-01',
                  filename='2026-12-01.html', news=NEWS, stocks=STOCKS)
    assert any('3.5%' in x for x in bad)


def test_contrib_figure_elsewhere_bound_by_data_ref_passes():
    # codex 구현 1회차 #7 — 지시문대로 다른 절에서 묶은 기여 숫자가 막히면 안 된다
    d = snap()
    m = d['movers']['groups'][0]['members'][0]
    comment = (f'<p>상승분의 중심은 {m["name"]}였고 지수를 '
               f'<span data-ref="movers.groups.0.members.0.contrib">{m["contrib"]:.1f}</span>엔 움직였다.</p>')
    h = page(d, movers_html(d)).replace('<p>닛케이 225 는', comment + '<p>닛케이 225 는', 1)
    assert comment in h and gate(h, d) == []


def test_same_roundup_for_two_stocks_gets_two_guids():
    from japan import stock_news as SN
    assert SN.guid('/news/detail/x', '9984') != SN.guid('/news/detail/x', '4062')


def test_generated_mover_with_opposite_sign_to_yield_is_not_unbound():
    from japan.daily_movers import native_paragraphs
    d = snap()
    d['jgb']['5Y']['value'] = 2.169
    d['movers']['groups'][1]['members'][0]['change_pct'] = -2.2
    fixed = ''.join(native_paragraphs(d))
    h = page(d, '<p>반등이 넓지 않았다.</p>' + fixed)
    assert not [e for e in gate(h, d) if '핵심 값 2.2(jgb.5Y.value)' in e]
    h = page(d, '<p>JGB 금리는 -2.2%다.</p>' + fixed)
    assert any('핵심 값 2.2(jgb.5Y.value)' in e for e in gate(h, d))
    tampered = fixed.replace('-2.2%', '-2.2% 추가로 금리는 2.2%')
    h = page(d, '<p>반등이 넓지 않았다.</p>' + tampered)
    assert any('핵심 값 2.2(jgb.5Y.value)' in e for e in gate(h, d))
    forged = fixed.replace('<p data-mover="g2">', '<p data-mover="g2" data-cite="te1">')
    h = page(d, '<p>반등이 넓지 않았다.</p>' + forged)
    assert any('핵심 값 2.2(jgb.5Y.value)' in e for e in gate(h, d))
    positive = snap()
    positive['jgb']['5Y']['value'] = 4.73
    h = page(positive, '<p>반등이 넓지 않았다.</p>' + ''.join(native_paragraphs(positive)))
    assert not [e for e in gate(h, positive) if '핵심 값 4.73(jgb.5Y.value)' in e]


def test_failed_native_mover_reconstruction_keeps_unbound_checks(monkeypatch):
    from japan import daily_movers as DM
    d = snap()
    d['jgb']['5Y']['value'] = 2.169
    d['movers']['groups'][1]['members'][0]['change_pct'] = -2.2
    fixed = ''.join(DM.native_paragraphs(d))
    h = page(d, '<p>반등이 넓지 않았다.</p>' + fixed)
    def fail(_):
        raise AttributeError('malformed mover')
    monkeypatch.setattr(DM, 'native_paragraphs', fail)
    assert any('핵심 값 2.2(jgb.5Y.value)' in e for e in gate(h, d))

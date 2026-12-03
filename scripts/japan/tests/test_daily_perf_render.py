"""업종 기간 막대의 조립·게이트 — 실제 12/2 스냅샷에 p. 항목을 붙여(시험 kabutore) 표·캡션·CSS·같은 문장 규칙 (설계 ② v3)."""
import copy
import json
import os

from japan import daily_facts as FX
from japan import daily_gate as G
from japan import daily_perf as P
from japan import daily_render as R
from japan.tests.test_daily_perf import HD, ROOT, S, _kt, _snap
from japan.tests.test_daily_v2_gate import NEWS, PROSE
from us import readability as RD
from us.news_expand import expand


def _with_perf(kt='fake', d=None):
    d = copy.deepcopy(d or _snap())
    items, diag = P.compute(d['session'], d, ROOT, HD, kt=_kt() if kt == 'fake' else kt, kt_err='HTTP 403')
    d['facts']['items'] += items
    d['facts']['p_diag'] = diag
    return d


def _movers(d):
    out = []
    for g in (d.get('movers') or {}).get('groups') or []:
        m = g['members'][0]
        sign = '+' if m['change_pct'] > 0 else '-'
        out.append(f'<p data-mover="{g["id"]}">{m["name"]}({sign}{abs(m["change_pct"])}%)가 움직였다. 확인된 재료 없음.</p>')
    return ''.join(out)


def _page(d, equity='<p>흐름을 지켜본다.</p>', p=True):
    prose = {s: '<p>흐름을 지켜본다.</p>' for s in R.SECTIONS}
    prose['news'] = PROSE['news']
    prose['equity'] = equity + _movers(d)
    parts = ['<section class="card headline-card"><h1>대형 수출주가 끌었다</h1><p>넓은 시장이 올랐다.</p></section>']
    from japan import daily_b as B
    from japan import daily_contrib as CB
    b_on, c_on = B.has_b(d), CB.is_on(d)
    for s in R.SECTIONS:
        gens = ''.join(f'<!--G:{g}-->' for g in R.GEN_PLACEHOLDERS.get(s, ())
                       + (R.B_GEN_PLACEHOLDERS.get(s, ()) if b_on else ()) + (R.C_GEN_PLACEHOLDERS.get(s, ()) if c_on else ()))
        tables = ''.join(f'<!--T:{t}-->' for t in R.table_placeholders(c_on, p).get(s, ()))
        parts.append(f'<section class="card" data-section="{s}"><h2>{R.TITLES[s]}</h2>{gens}{prose[s]}{tables}</section>')
    body = '\n'.join(parts)
    assert R.validate_body(body, R.order(None), schema=2, b=b_on, c=c_on, p=p) == []
    body, errs = expand(body, NEWS)
    assert errs == []
    return RD.enhance_html(R.assemble(body, {'title': '대형 수출주가 끌었다', 'summary': '넓은 시장이 올랐다.'}, d))


def _gate(h, d):
    d = copy.deepcopy(d)
    d['calendar']['event_day'] = []
    return G.check(h, d, S, filename=f'{S}.html', news=NEWS)


def _real(d):
    d['calendar']['event_day'] = []
    return d


def test_five_blocks_sorted_with_kabutore_caption():
    d = _with_perf()
    frag = R.render_tables(d)['perf']
    assert frag.count('class="spf-block"') == 5 and frag.startswith('<div class="spf-grid">')
    for label in ('1일', '1주', '1개월', '6개월', '1년'):
        assert f'{label} 수익률' in frag
    assert '가부트레(kabutore.biz)' in frag and '싣지 않았다' not in frag
    assert '기준일 1일 12월 1일, 1주 11월 25일, 1개월 11월 2일, 6개월 6월 3일, 1년 2025년 12월 2일' in frag
    first = frag.split('class="spf-block"')[1]
    vals = [float(x) for x in __import__('re').findall(r'class="spf-val [pnz]">([+-]?[\d.]+)%', first)]
    assert vals == sorted(vals, reverse=True) and len(vals) == 17


def test_one_day_block_equals_sector_table():
    d = _with_perf()
    items = FX.items(d)
    for key, v, _ in P.blocks(d)[0][2]:
        assert v == items[f'sector.{key}.chg_pct']['value']


def test_without_kabutore_two_blocks_and_missing_sentence():
    d = _with_perf(kt=None)
    frag = R.render_tables(d)['perf']
    assert frag.count('class="spf-block"') == 2
    assert '1개월·6개월·1년 막대는 기준 값을 확인하지 못해 싣지 않았다.' in frag and 'kabutore' not in frag


def test_old_snapshot_unchanged():
    d = _snap()
    assert 'perf' not in R.render_tables(d) and not P.has_perf(d)
    assert R.table_placeholders() == R.PLACEHOLDERS


def test_perf_day_page_passes_gate_and_css_once():
    d = _real(_with_perf())
    h = _page(d)
    assert h.count('.spf-grid { display: grid') == 1 and R.render_tables(d)['perf'] in h
    assert _gate(h, d) == []


def test_empty_fragment_day_placeholder_required_and_cleared():
    d = _real(_snap())
    d['facts']['items'] += P.all_invalid(S, 'x')
    assert P.has_perf(d) and R.render_tables(d)['perf'] == ''
    h = _page(d)
    assert '<!--T:perf-->' not in h and '.spf-grid' not in h and _gate(h, d) == []


def test_placeholder_missing_on_perf_day_is_error():
    d = _with_perf()
    body = '<section class="card headline-card"><h1>x</h1></section>'
    errs = R.validate_body(body, R.order(None), schema=2, p=True)
    assert any('<!--T:perf-->' in e for e in errs)


def test_sector_value_same_sentence_blocked():
    d = _real(_with_perf())
    food_1d = abs(FX.items(d)['sector.Topix17Food.chg_pct']['value'])
    food_1m = abs(next(v for k, v, _ in P.blocks(d)[2][2] if k == 'Topix17Food'))
    for sent in (f'식품은 {food_1d:.2f}% 올랐다.', f'식품 업종은 한 달 {food_1m:.1f}% 빠졌다.'):
        h = _page(d, f'<p>흐름을 지켜본다. {sent}</p>')
        assert any('업종 기간 수익률' in x for x in _gate(h, d)), sent


def test_sector_name_alone_and_split_sentence_pass():
    d = _real(_with_perf())
    assert _gate(_page(d, '<p>식품이 한 달 내내 약했다가 이번 주에 되돌렸다.</p>'), d) == []


def test_real_kabutore_shape_parses_if_scratch_present():
    """로컬에 받아 둔 실제 페이지가 있으면 읽어 본다(커밋하지 않는다 — 없으면 건너뛴다)."""
    path = os.environ.get('KABUTORE_PAGE')
    if not path or not os.path.exists(path):
        return
    kt = P.parse_kabutore(open(path, 'rb').read())
    items, diag = P.compute(S, _snap(), ROOT, HD, kt=kt)
    assert any('대조 통과' in x for x in diag)
    assert len(P.blocks({'facts': {'items': items}})) == 5

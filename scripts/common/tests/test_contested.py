"""쟁점 분석 — 스키마·렌더·게이트·수집 대조. 실제 발행 체인(셸 → 가독성 → 색)을 통과시켜 본다."""

import copy
import re
import json
import os
import sys
import urllib.error

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, ROOT)

from common import contested as C  # noqa: E402
import collect_contested as Col  # noqa: E402
import contested_build as Bld  # noqa: E402
import contested_local as L  # noqa: E402
import render_contested as R  # noqa: E402
import check_contested as G  # noqa: E402
from scripts.common import post_shell  # noqa: E402

DATE = '2026-10-20'
U = ['https://www.theguardian.com/world/2026/oct/19/france-protests',
     'https://www.cnbc.com/2026/10/19/france-unrest.html',
     'https://www.koreatimes.co.kr/world/2026/10/france-turmoil']


def payload(**over):
    arts = [{'article_id': C.article_id(u), 'url': C.canonical_url(u), 'title': f'기사 {i}',
             'source': s, 'wire': '', 'published_at': '2026-10-19T10:00:00+00:00', 'seen_at': None,
             'origin_group': C.article_id(u)}
            for i, (u, s) in enumerate(zip(U, ['The Guardian', 'CNBC', 'The Korea Times']))]
    a0, a1, a2 = (a['article_id'] for a in arts)
    claims = [
        {'claim_id': 'c1', 'article_id': a0, 'issue_id': 'i1',
         'proposition_ko': '시위 참가자는 55만 명이었다', 'modality': 'fact', 'speaker_role': '정치',
         'speaker_name': '프랑스 내무부',
         'evidence': {'kind': 'official_doc', 'origin': '내무부 발표', 'desc_ko': '내무부 집계 발표'},
         'market_supported': False},
        {'claim_id': 'c2', 'article_id': a1, 'issue_id': 'i1', 'market_obs': [],
         'proposition_ko': '시위 참가자는 100만 명을 넘었다', 'modality': 'fact', 'speaker_role': '기타',
         'speaker_name': '노조 연합',
         'evidence': {'kind': 'anecdote', 'origin': '노조 주장', 'desc_ko': '노조 자체 추산'},
         'market_supported': False},
    ]
    for c in claims:
        c['credibility'], c['credibility_reason_ko'] = C.credibility(c)
    obs = [{'obs_id': 'o1', 'kind': 'market', 'registry_key': 'indices.S&P 500.pct',
            'indicator_ko': 'S&P 500 일간 등락률', 'entity': 'S&P 500', 'value': -1.25, 'unit': '%',
            'as_of': DATE},
           {'obs_id': 'o2', 'kind': 'article', 'article_id': a2, 'indicator_ko': '체포 인원',
            'entity': '프랑스', 'value': '2,400', 'unit': '명', 'as_of': '2026-10-19'}]
    an = {'structure': {'text_ko': '재정 긴축이 거리 시위로 번지는 속도가 프랑스 국채 위험을 정한다.',
                        'support': ['c1', 'c2']},
          'variables': [{'var_id': 'v1', 'name_ko': '시위 규모', 'obs': ['o2']},
                        {'var_id': 'v2', 'name_ko': '위험 선호', 'obs': ['o1']}],
          'edges': [{'from_var': 'v1', 'to_var': 'v2', 'condition_ko': '체포 인원이 다시 늘면',
                     'direction_ko': '위험 선호가 줄어드는 쪽', 'support': ['o2']}],
          'memo': [{'text_ko': '참가 인원 집계 차이는 정부와 노조의 협상 재료다.', 'support': ['c1', 'c2']},
                   {'text_ko': '체포 인원이 늘면 정책 후퇴 압력이 커진다.', 'support': ['o2']},
                   {'text_ko': '지수 하락은 시위보다 금리에 먼저 반응했다.', 'support': ['o1']}],
          'worry': {'most': [{'text_ko': '긴축안 철회 압력', 'condition_ko': '시위가 주말을 넘기면',
                              'support': ['c2'], 'counter_obs': []}],
                    'moderate': [{'text_ko': '유럽 증시 동반 약세', 'condition_ko': '지수가 이틀 더 밀리면',
                                  'support': ['o1'], 'counter_obs': []}],
                    'unlikely': [{'text_ko': '정부 붕괴', 'condition_ko': '불신임 표결이 필요하다',
                                  'support': ['c1'], 'counter_obs': ['o2']}]}}
    p = {'schema_version': 1, 'market': 'us', 'span': 'daily', 'report_date': DATE, 'status': 'ok',
         'reason': '', 'retryable': False, 'attempts': 1, 'collected_at': 'x', 'cutoff_at': 'x',
         'model': {'extract': 'm', 'verify': 'm'}, 'prompt_version': C.PROMPT_VERSION,
         'market_snapshot': {'path': 'data/market_data.json', 'commit': 'abc', 'sha256': 'def'},
         'counts': {}, 'diagnostics': {},
         'event': {'topic_ko': '프랑스 긴축 반대 시위', 'query': 'france protests', 'trigger': ['attention']},
         'articles': arts,
         'issues': [{'issue_id': 'i1', 'issue_ko': '시위 규모'}],
         'claims': claims,
         'pairs': [{'pair_id': 'p1', 'a': 'c1', 'b': 'c2', 'why_ko': '같은 날 참가 인원이 두 배 차이 난다'}],
         'observations': obs, 'analysis': an}
    p.update(over)
    p['content_hash'] = C.content_hash(p)
    return p


def rehash(p):
    p['content_hash'] = C.content_hash(p)
    return p


def page(section='<!--CONTESTED-->'):
    body = ('<section><div class="card headline-card"><h1>제목</h1><p>본문이다.</p></div></section>\n'
            '<section><h2>오늘의 뉴스</h2><div class="card"><p>뉴스다.</p></div></section>\n'
            f'{section}\n'
            '<section><h2>메모리</h2><div class="card"><p>메모리다.</p></div></section>')
    return post_shell.render('news', DATE, {'title': 't', 'summary': 's'}, body)


def published(p):
    html = R.apply(page(), p)
    return G.transforms()[2](html)


TRUST = None


def gate(html, p):
    global TRUST
    if TRUST is None:
        TRUST = G.trusted_styles('us', DATE)
    return C.check(html, p, 'us', DATE, G.transforms(), TRUST)


# ── 스키마 ───────────────────────────────────────────────────────────────
def test_fixture_valid():
    assert C.validate(payload(), 'us', DATE) == []


@pytest.mark.parametrize('mut, needle', [
    (lambda p: p.update(report_date='2026-10-19'), 'report_date'),
    (lambda p: p['claims'][0].update(credibility='높음'), '루브릭'),
    (lambda p: p['analysis'].update(memo=p['analysis']['memo'][:2]), 'memo'),
    (lambda p: p['analysis']['structure'].update(text_ko='한 문장이다. 두 문장이다.'), '한 문장'),
    (lambda p: p['analysis']['worry']['unlikely'][0].update(counter_obs=[]), 'counter_obs'),
    (lambda p: p['analysis']['memo'][0].update(support=['zz']), '없는 근거'),
    (lambda p: p['pairs'].append(dict(p['pairs'][0], pair_id='p2')), '중복 쌍'),
    (lambda p: p['articles'].pop(), '독립 출처'),
    (lambda p: p['claims'][0].update(speaker_role='정부'), 'speaker_role'),
    (lambda p: p['observations'][1].update(value='x' * 200), 'value'),
    (lambda p: p['claims'][0]['evidence'].update(origin='o' * 300), 'origin'),
    (lambda p: p['issues'].append({'issue_id': 'i1', 'issue_ko': '다른 이름'}), 'issue_id 중복'),
    (lambda p: p['observations'][1].update(obs_id='c1'), '겹친다'),
    (lambda p: p['claims'][0].update(market_supported=True, market_obs=['o2'],
                                     credibility='높음', credibility_reason_ko='시장 데이터로 확인'),
     '시장 관측치 참조'),
])
def test_validate_rejects(mut, needle):
    p = payload()
    mut(p)
    rehash(p)
    errs = C.validate(p, 'us', DATE)
    assert any(needle in x for x in errs), errs


def test_hash_mismatch():
    p = payload()
    p['claims'][0]['proposition_ko'] = '바뀐 주장이다'
    assert any('content_hash' in x for x in C.validate(p, 'us', DATE))


def test_iso_date_rejects_paths():
    for bad in ('../../market_data', '2026-13-01', '$(id)', '2026-10-2'):
        with pytest.raises(ValueError):
            C.iso_date(bad)


def test_settled_requires_valid_payload():
    assert not C.settled({'status': 'ok'})
    assert C.settled(payload(), 'us', DATE)
    none = rehash({'schema_version': 1, 'market': 'us', 'span': 'daily', 'report_date': DATE,
                   'status': 'none', 'reason': 'no_conflict'})
    assert C.settled(none) and C.settled_final(none)
    err = rehash(dict(none, status='error', reason='fetch_failed', retryable=True, attempts=1))
    assert not C.settled(err)


def test_credibility_rubric_caps_article_evidence():
    c = {'evidence': {'kind': 'named_data', 'origin': '통계청'}, 'modality': 'fact', 'speaker_name': 'x'}
    assert C.credibility(c)[0] == '중간'
    assert C.credibility(dict(c, market_supported=True))[0] == '높음'
    assert C.credibility({'evidence': {'kind': 'none'}, 'modality': 'fact'})[0] == '낮음'


def test_registry_fills_values_from_market_data():
    md = {'report_date': DATE, 'indices': {'S&P 500': {'pct': -1.2512, 'last': 6000.1, 'date': DATE}},
          'yields': {'10Y': {'level': 4.1234, 'bp': 3.21, 'date': DATE}}, 'spread_2s10s_bp': 37.5}
    reg = C.market_registry(md)
    assert reg['indices.S&P 500.pct']['value'] == -1.25
    assert reg['yields.10Y.bp']['value'] == 3.2


# ── 렌더·게이트(실제 발행 체인) ─────────────────────────────────────────
def test_publish_chain_passes():
    p = payload()
    assert gate(published(p), p) == []


def test_render_escapes_and_is_idempotent():
    p = payload()
    p['claims'][0]['proposition_ko'] = '<script>x</script> 주장이다'
    p['claims'][0]['credibility'], p['claims'][0]['credibility_reason_ko'] = C.credibility(p['claims'][0])
    rehash(p)
    once = R.apply(page(), p)
    assert '<script>x' not in once and '&lt;script&gt;' in once
    assert R.apply(once, p) == once


def _sec(html):
    sec = C._Locate(html).sections[0]
    return html[sec['start']:sec['end']]


@pytest.mark.parametrize('tamper', [
    lambda h, s: h.replace('노조 자체 추산', '노조 공식 집계'),
    lambda h, s: h.replace('<tr data-claim="c1">', '<tr data-claim="c1"><td>x</td></tr><tr data-claim="c1">', 1),
    lambda h, s: h.replace('https://theguardian.com', 'https://evil.example', 1),
    lambda h, s: h.replace(s, f'<template>{s}</template>'),
    lambda h, s: h.replace(s, f'<div hidden>{s}</div>'),
    lambda h, s: h.replace('<section id="contested"', '<section id="contested" class="a" class="b"', 1),
    # 숨긴 정규형 + 보이는 위조본 — 주석·script·noscript·textarea·속성값·CDATA
    lambda h, s: h.replace(s, f'<!--{s}-->' + s.replace('노조 자체 추산', '위성 확인')),
    lambda h, s: h.replace(s, f'<script>var x=`{s}`</script>' + s.replace('노조 자체 추산', '위성 확인')),
    lambda h, s: h.replace(s, f'<noscript>{s}</noscript>' + s.replace('노조 자체 추산', '위성 확인')),
    lambda h, s: h.replace(s, f'<textarea>{s}</textarea>' + s.replace('노조 자체 추산', '위성 확인')),
    lambda h, s: h.replace(s, f'<div data-x="{s.replace(chr(34), "&quot;")}"></div>'
                           + s.replace('노조 자체 추산', '위성 확인')),
    # 외부 CSS 로 숨김
    lambda h, s: h.replace('</body>', '<style>#contested{display:none}</style></body>'),
    # 생략 기록 + 지어낸 분석
    lambda h, s: h.replace(s, '<!--contested-omitted:gate_failed--><p data-essence="structure">지어낸 본질</p>'),
    lambda h, s: h.replace(s, s + '<p data-claim="c9">지어낸 주장</p>'),
])
def test_gate_catches_tampering(tamper):
    p = payload()
    html = published(p)
    bad = tamper(html, _sec(html))
    assert bad != html
    assert gate(bad, p), '위조가 통과했다'


def test_gate_status_rules():
    ok = payload()
    none = rehash({'schema_version': 1, 'market': 'us', 'span': 'daily', 'report_date': DATE,
                   'status': 'none', 'reason': 'no_conflict'})
    err = rehash(dict(none, status='error', reason='fetch_failed', retryable=True, attempts=1))
    assert any('섹션이 있다' in x for x in gate(published(ok), none))
    final = R.apply(page(), none)
    assert C.PENDING not in final and C.MARKER not in final and gate(final, none) == []
    pend = R.apply(page(), None)                      # 미도착 → 자리표시
    assert C.PENDING in pend and gate(pend, None) == [] and gate(pend, err) == []
    assert any('자리표시' in x for x in gate(pend, none))
    assert any('자리표시' in x for x in gate(pend, ok))
    assert any('표지' in x for x in gate(page(), None))     # 표식이 남았다


def test_explicit_omission_passes_once():
    p = payload()
    html = R.apply(published(p), p, omit='gate_failed')
    assert gate(html, p) == []
    with pytest.raises(SystemExit):
        R.apply(html, p)


def test_pending_then_fill():
    p = payload()
    pend = R.apply(page(), None)
    filled = G.transforms()[2](R.apply(pend, p))
    assert gate(filled, p) == []


# ── 수집 ─────────────────────────────────────────────────────────────────
BODY = ('PARIS — The interior ministry said 550,000 people joined protests on Saturday across France. '
        'Unions said more than one million marched. Police arrested 2,400 people after looting.')


def arts3(distinct=True):
    out = []
    for i, (u, s) in enumerate(zip(U, ['The Guardian', 'CNBC', 'The Korea Times'])):
        tail = (f' {s} reporter {i} wrote a different story {i * 7} ' if distinct else ' same text ') * 30
        out.append({'article_id': C.article_id(u), 'url': C.canonical_url(u), 'title': 't', 'source': s,
                    'published_at': '2026-10-19T10:00:00+00:00', 'truncated': False,
                    'body': (f'Story {i}: ' if distinct else '') + BODY + tail})
    return Col.origin_groups(out)


def test_origin_groups_publisher_and_copies():
    assert len({a['origin_group'] for a in arts3(True)}) == 3
    assert len({a['origin_group'] for a in arts3(False)}) == 1
    two_cnbc = arts3(True)
    two_cnbc[2]['source'] = 'CNBC'
    assert len({a['origin_group'] for a in Col.origin_groups(two_cnbc)}) == 2


def test_admit_rejects_garbage_short_and_mismatch():
    long = '<title>France protests turn violent</title>' + '<p>' + 'France protests news. ' * 120 + '</p>'
    assert Col.admit(long, 'France protests turn violent')[1] == 'ok'
    assert Col.admit('<p>' + 'You are using an outdated browser. ' * 80 + '</p>', 'x y')[1] == 'garbage'
    assert Col.admit('<p>short</p>', 'France protests')[1] == 'short'
    assert Col.admit(long.replace('France protests', 'Gyeonggi budget'), 'France protests violence')[1] \
        == 'title_mismatch'


def test_gdelt_cools_down_once_then_throttled():
    calls, slept = [], []

    def opener(req, timeout):
        calls.append(1)
        raise urllib.error.HTTPError(req.full_url, 429, 'x', {}, None)
    rows, st = Col.gdelt('france protests', None, opener=opener, sleep=slept.append)
    assert rows == [] and st == 'throttled' and len(calls) == 2 and slept == [Col.GDELT_COOLDOWN]


def test_window():
    from datetime import datetime as _dt, timezone as _tz
    cut = _dt(2026, 10, 20, 12, tzinfo=_tz.utc)
    assert Col.in_window('2026-10-19T10:00:00+00:00', cut)
    assert not Col.in_window('2010-01-01T00:00:00+00:00', cut)
    assert not Col.in_window('2026-10-25T00:00:00+00:00', cut)
    assert not Col.in_window(None, cut)


def test_deadline_is_not_swallowed():
    assert not issubclass(Col.Deadline, Exception)


def test_cluster_and_query():
    rows = [{'title': 'France protests turn violent as Macron faces pressure', 'source': 'CNBC'},
            {'title': 'Macron under pressure as France protests spread', 'source': 'Guardian'},
            {'title': 'France protests: Macron vows to keep budget plan', 'source': 'BBC'},
            {'title': 'Nvidia earnings beat estimates', 'source': 'CNBC'}]
    g = Col.cluster(rows)[0]
    assert len(g) == 3 and 'france' in Col.query_of(g) and 'macron' in Col.query_of(g)


# ── 분석 조립 ────────────────────────────────────────────────────────────
def _x(arts, **over):
    a0, a1, a2 = (a['article_id'] for a in arts)
    x = {'topic_ko': '프랑스 시위', 'relevant_articles': [a0, a1, a2],
         'issues': [{'issue_id': 'i1', 'issue_ko': '시위 규모'}],
         'claims': [
             {'claim_id': 'c1', 'article_id': a0, 'issue_id': 'i1', 'proposition_ko': '참가자는 55만 명이다',
              'modality': 'fact', 'speaker_role': '정치', 'speaker_name': '내무부',
              'evidence_kind': 'official_doc', 'evidence_origin': '내무부', 'evidence_desc_ko': '내무부 집계',
              'claim_span': '550,000 people joined protests', 'evidence_span': 'The interior ministry said',
              'market_obs': []},
             {'claim_id': 'c2', 'article_id': a1, 'issue_id': 'i1', 'proposition_ko': '참가자는 100만 명이 넘는다',
              'modality': 'fact', 'speaker_role': '기타', 'speaker_name': '노조',
              'evidence_kind': 'anecdote', 'evidence_origin': '노조', 'evidence_desc_ko': '노조 추산',
              'claim_span': 'more than one million marched', 'evidence_span': 'Unions said more than', 'market_obs': []}],
         'pairs': [{'pair_id': 'p1', 'a': 'c1', 'b': 'c2', 'question_ko': '시위 참가 인원은 몇 명인가',
                    'why_ko': '같은 날 인원이 두 배 차이 난다'}],
         'observations': [
             {'obs_id': 'o1', 'kind': 'market', 'registry_key': 'indices.S&P 500.pct', 'article_id': '',
              'indicator_ko': '', 'entity': '', 'value_text': '99', 'unit': '', 'as_of': '', 'span': ''},
             {'obs_id': 'o2', 'kind': 'article', 'registry_key': '', 'article_id': a2,
              'indicator_ko': '체포 인원', 'entity': '프랑스', 'value_text': '2,400', 'unit': '명',
              'as_of': '2026-10-19', 'span': 'Police arrested 2,400 people'}],
         'analysis': copy.deepcopy(payload()['analysis'])}
    x.update(over)
    return x


REG = {'indices.S&P 500.pct': {'indicator_ko': 'S&P 500 일간 등락률', 'entity': 'S&P 500', 'value': -1.0,
                               'unit': '%', 'as_of': DATE}}


def _verdict(x, **over):
    v = {'topic_supported': True,
         'issues': [{'issue_id': i['issue_id'], 'supported': True} for i in x['issues']],
         'pairs': [{'pair_id': q['pair_id'], 'supported_a': True, 'supported_b': True, 'incompatible': True,
                    'divergent': True, 'same_statistic': False}
                   for q in x['pairs']],
         'claims': [{'claim_id': c['claim_id'], 'evidence_supported': True, 'market_supported': False}
                    for c in x['claims']],
         'observations': [{'obs_id': o['obs_id'], 'supported': True} for o in x['observations']],
         'analysis_items': [{'path': pth, 'grounded': True, 'conditional': True, 'no_advice': True}
                            for pth, _ in Bld.analysis_nodes(x['analysis'])]}
    v.update(over)
    return v


def _bundle(arts):
    return {'status': 'ok', 'gdelt': 'ok', 'registry': REG, 'hosts': {},
            'market_snapshot': {'path': 'data/market_data.json', 'commit': 'abc', 'sha256': 'def'},
            'candidates': [{'cand_id': 'k1', 'query': 'france protests', 'titles': ['t'],
                            'outlets_seen': ['The Guardian', 'CNBC', 'The Korea Times', 'BBC', 'AP'],
                            'articles': arts}]}


def _base():
    return {'schema_version': 1, 'market': 'us', 'span': 'daily', 'report_date': DATE, 'status': 'error',
            'reason': 'unknown', 'retryable': True, 'attempts': 1, 'collected_at': 'x', 'cutoff_at': 'x',
            'model': {}, 'prompt_version': C.PROMPT_VERSION, 'market_snapshot': None, 'counts': {},
            'diagnostics': {}, 'event': {'topic_ko': '', 'query': '', 'trigger': []}}


def _fake(x, v):
    def call(prompt, payload_, schema, model, diag=None):
        return x if schema is Bld.EXTRACT_SCHEMA else v
    return call


def _fit_analysis(x):
    an = x['analysis']           # 픽스처 분석을 이 추출의 ID 에 맞춘다
    an['variables'] = [{'var_id': 'v1', 'name_ko': '시위 규모', 'obs': ['o2']},
                       {'var_id': 'v2', 'name_ko': '위험 선호', 'obs': ['o1']}]
    return x


def test_analyze_end_to_end_ok_and_values_from_registry():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    p = Bld.analyze(_bundle(arts), _base(), call=_fake(x, _verdict(x)))
    assert p['status'] == 'ok', p.get('reason')
    assert C.validate(p, 'us', DATE) == []
    o1 = next(o for o in p['observations'] if o['obs_id'] == 'o1')
    assert o1['value'] == -1.0                        # 모델이 쓴 99 가 아니라 레지스트리 값
    assert all('_span' not in o and 'claim_span' not in json.dumps(p) for o in p['observations'])


def test_invented_span_drops_claim_and_marks_retryable():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    x['claims'][1]['claim_span'] = 'satellite images confirmed two million'
    p = Bld.analyze(_bundle(arts), _base(), call=_fake(x, _verdict(x)))
    assert p['status'] == 'none' and p['reason'] == 'grounding_failed' and p['retryable']


def test_duplicate_verdicts_are_no_verdict():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v = _verdict(x)
    v['pairs'] = [v['pairs'][0], dict(v['pairs'][0])]    # 같은 ID 판정 둘 — 둘 다 통과여도 판정 없음
    p = Bld.analyze(_bundle(arts), _base(), call=_fake(x, v))
    assert p['reason'] == 'verify_rejected' and p['retryable']


@pytest.mark.parametrize('field,value', [
    ('divergent', False), ('divergent', None), ('same_statistic', True), ('same_statistic', None),
    ('supported_a', False), ('supported_b', False), ('supported_a', None)])
def test_single_pair_verdict_rejects(field, value):
    """2026-11-04 — 통과식은 supported_a·supported_b·divergent 가 True 이고 same_statistic 이 False 일 때뿐.
    누락(None)도 통과가 아니다(codex 설계 검토 3)."""
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v = _verdict(x)
    if value is None:
        del v['pairs'][0][field]
    else:
        v['pairs'][0][field] = value
    p = Bld.analyze(_bundle(arts), _base(), call=_fake(x, v))
    assert p['reason'] == 'verify_rejected' and p['retryable']


def test_divergent_pair_passes_without_incompatible():
    """엇갈린 시각(같은 질문에 반대 방향의 답)은 논리적 모순이 아니어도 통과한다. 엄격 판정은 진단에만 남는다."""
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v = _verdict(x)
    v['pairs'][0]['incompatible'] = False
    p = Bld.analyze(_bundle(arts), _base(), call=_fake(x, v))
    assert p['status'] == 'ok', p.get('reason')
    assert p['diagnostics']['verified']['strict_pairs'] == 0


def test_same_statistic_drop_is_counted():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v = _verdict(x)
    v['pairs'][0]['same_statistic'] = True
    p = Bld.analyze(_bundle(arts), _base(), call=_fake(x, v))
    assert p['reason'] == 'verify_rejected'
    assert p['diagnostics']['verified']['same_statistic_dropped'] == 1


def test_duplicate_pair_ids_dropped():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    x['pairs'].append(dict(x['pairs'][0], a='c2', b='c1'))
    _, _, pairs, _ = Bld.ground(x, arts, REG)
    assert pairs == []


def test_article_obs_cannot_confer_market_credibility():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    x['claims'][0]['market_obs'] = ['o2']
    v = _verdict(x)
    v['claims'][0]['market_supported'] = True
    p = Bld.analyze(_bundle(arts), _base(), call=_fake(x, v))
    c1 = next(c for c in p['claims'] if c['claim_id'] == 'c1')
    assert c1['credibility'] != '높음' and c1['market_obs'] == []


def test_unverified_analysis_is_retryable_with_codes_only():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v = _verdict(x)
    v['analysis_items'][0]['conditional'] = False
    p = Bld.analyze(_bundle(arts), _base(), call=_fake(x, v))
    assert p['reason'] == 'analysis_unverified' and p['retryable']
    assert all(re.fullmatch(r'[a-z.\[\]0-9]+:(unverified|dangling)', s) for s in p['problems'])


def test_no_pairs_from_model_is_final_no_conflict():
    arts = arts3()
    x = _fit_analysis(_x(arts, pairs=[]))
    p = Bld.analyze(_bundle(arts), _base(), call=_fake(x, _verdict(x)))
    assert p['reason'] == 'no_conflict' and not p['retryable']


def test_same_publisher_pair_is_rejected():
    arts = arts3()
    arts[1]['source'] = 'The Guardian'
    arts = Col.origin_groups(arts)
    x = _fit_analysis(_x(arts))
    p = Bld.analyze(_bundle(arts), _base(), call=_fake(x, _verdict(x)))
    assert p['status'] != 'ok'


def test_model_error_is_retryable():
    arts = arts3()

    def boom(*a, **k):
        raise Bld.ModelError('timeout')
    p = Bld.analyze(_bundle(arts), _base(), call=boom)
    assert p['status'] == 'error' and p['retryable']


def test_throttled_is_retried_by_the_next_tick_within_the_cap():
    b = _bundle(arts3()[:2])
    b['gdelt'] = 'throttled'
    p = Bld.analyze(b, _base(), call=_fake({}, {}))
    assert p['reason'] == 'gdelt_throttled' and p['retryable']


def test_runner_plan():
    ok = payload()
    none = rehash({'schema_version': 1, 'market': 'us', 'span': 'daily', 'report_date': DATE,
                   'status': 'none', 'reason': 'no_conflict'})
    err = rehash(dict(none, status='error', reason='fetch_failed', retryable=True, attempts=1))
    assert L.plan(None, 'none', DATE) == 'analyze'
    assert L.plan(err, 'pending', DATE) == 'analyze'
    assert L.plan(ok, 'pending', DATE) == 'fill'
    assert L.plan(none, 'pending', DATE) == 'clear'
    assert L.plan(ok, 'section', DATE) == 'skip'
    assert L.plan(None, 'omitted', DATE) == 'skip'           # 발행 증거가 묶였다
    assert L.plan(ok, 'none', DATE) == 'skip'
    assert L.plan(None, 'absent', DATE) == 'skip'          # 이 기능 전에 나간 글
    assert L.page_state(R.apply(page(), None)) == 'pending'


# ── 루틴 도우미 ─────────────────────────────────────────────────────────
import contested_ready as Rd  # noqa: E402


class _P:
    def __init__(self, rc=0, out=''):
        self.returncode, self.stdout = rc, out


def test_ready_copies_or_reports_missing(tmp_path, capsys):
    out = tmp_path / 'c.json'
    Rd.main(['--date', DATE, '--out', str(out)],
            run=lambda a: _P(0, json.dumps(payload())) if a[1] == 'show' else _P())
    assert json.loads(out.read_text())['status'] == 'ok'
    Rd.main(['--date', DATE, '--out', str(out)], run=lambda a: _P(128) if a[1] == 'show' else _P())
    assert not out.exists() and '미도착' in capsys.readouterr().out


def test_ranker_falls_back_to_score_order():
    def boom(*a, **k):
        raise Bld.ModelError('x')
    assert Bld.ranker(call=boom)([{'cand_id': 'k1'}]) == []
    assert Bld.ranker(call=lambda *a, **k: {'order': ['k2', 'k1']})([]) == ['k2', 'k1']


def test_one_conflict_without_attention_is_below_threshold():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    b = _bundle(arts)
    b['candidates'][0]['outlets_seen'] = b['candidates'][0]['outlets_seen'][:3]
    p = Bld.analyze(b, _base(), call=_fake(x, _verdict(x)))
    assert p['reason'] == 'below_threshold' and C.settled_final(dict(p, schema_version=1))


def test_body_in_id_field_is_dropped():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    big = arts[0]['body']
    x['claims'][0]['claim_id'] = big
    x['pairs'][0]['a'] = big
    _, claims, pairs, _ = Bld.ground(x, arts, REG)
    assert big not in claims and pairs == []


def test_self_closing_hidden_wrapper_is_caught():
    p = payload()
    html = published(p)
    sec = _sec(html)
    for wrap in ('<noscript/>{s}</noscript>', '<div hidden/>{s}</div>'):
        assert gate(html.replace(sec, wrap.format(s=sec)), p)


def test_linked_stylesheet_is_caught():
    p = payload()
    html = published(p).replace('</head>', '<link rel="stylesheet" href="data:text/css,%23contested%7Bdisplay%3Anone%7D"></head>')
    assert any('링크' in x for x in gate(html, p))


def test_incomplete_fetch_is_retryable():
    b = _bundle(arts3()[:2])
    b['candidates'][0]['fetch'] = {'ok': 2, 'fail': 1}
    p = Bld.analyze(b, _base(), call=_fake({}, {}))
    assert p['reason'] == 'fetch_incomplete' and p['retryable']


def test_runner_local_attempts_and_normalize(tmp_path, monkeypatch):
    monkeypatch.setattr(L, 'STATE', str(tmp_path / 'st.json'))
    monkeypatch.delenv('CONTESTED_DRY', raising=False)
    assert L._attempts_local(DATE) == 0
    assert L._attempts_local(DATE, bump=True) == 1
    assert L._attempts_local(DATE) == 1
    monkeypatch.setenv('CONTESTED_DRY', '1')
    L._attempts_local(DATE, bump=True)
    assert L._attempts_local(DATE) == 1
    assert L._normalize([1]) is None
    assert L._normalize({'attempts': 'bad'})['attempts'] == 0


def test_runner_interrupt_is_base_exception():
    assert not issubclass(L.Interrupted, Exception)


def test_other_candidate_success_does_not_hide_failure():
    arts = arts3()[:2]
    b = _bundle(arts)
    b['candidates'][0]['fetch'] = {'ok': 2, 'fail': 1}
    b['candidates'].append({'cand_id': 'k2', 'query': 'x', 'titles': [], 'outlets_seen': [],
                            'articles': [], 'fetch': {'ok': 1}})
    b['hosts'] = {'bbc.com': 'ok'}                 # 뒤 후보의 성공이 덮어쓴 호스트 기록
    p = Bld.analyze(b, _base(), call=_fake({}, {}))
    assert p['reason'] == 'fetch_incomplete' and p['retryable']


def test_attempts_never_below_remote(tmp_path, monkeypatch):
    monkeypatch.setattr(L, 'STATE', str(tmp_path / 'st.json'))
    monkeypatch.delenv('CONTESTED_DRY', raising=False)
    assert L._attempts_local(DATE, bump=True, at_least=2) == 3


def test_malformed_nested_previous_is_normalized():
    p = payload()
    p['event'] = 'broken'
    rehash(p)
    assert C.validate(p) == ['구조가 깨졌다']
    n = L._normalize(p)
    assert n == {'attempts': 1} and L.plan(n, 'pending', DATE) == 'analyze'


# ── KR 2단계에서 시장 공통으로 바뀐 것 (discovery·일시 실패 동결 금지) ─────────
def test_discovery_field_is_market_neutral():
    b = {'status': 'ok', 'discovery': 'ok', 'registry': {}, 'candidates': [
        {'cand_id': 'k1', 'query': 'q', 'outlets_seen': [], 'articles': [], 'fetch': {'blocked': 2}}]}
    p = Bld.analyze(b, _base(), call=_fake({}, {}))
    assert (p['status'], p['reason'], p['retryable']) == ('none', 'insufficient_sources', False)
    p = Bld.analyze(dict(b, discovery='truncated'), _base(), call=_fake({}, {}))
    assert (p['reason'], p['retryable']) == ('fetch_incomplete', True)     # 창을 다 못 봤으면 동결 안 함
    p = Bld.analyze(dict(b, discovery='throttled'), _base(), call=_fake({}, {}))
    assert p['reason'] == 'search_throttled' and p['retryable']


def test_transient_fetch_failure_blocks_frozen_none():
    arts = arts3()
    b = _bundle(arts)
    b['candidates'][0]['fetch'] = {'ok': 3, 'fail': 1}
    x = _fit_analysis(_x(arts, pairs=[]))
    p = Bld.analyze(b, _base(), call=_fake(x, _verdict(x)))
    assert (p['status'], p['reason'], p['retryable']) == ('error', 'fetch_incomplete', True)
    b['candidates'][0]['fetch'] = {'ok': 3, 'blocked': 1, 'short': 1}      # 영구 사유는 동결을 막지 않는다
    p = Bld.analyze(b, _base(), call=_fake(x, _verdict(x)))
    assert (p['status'], p['reason'], p['retryable']) == ('none', 'no_conflict', False)


def test_bundle_cutoff_overrides_run_time():
    b = {'status': 'ok', 'discovery': 'ok', 'cutoff_at': '2026-10-20T20:00:00+09:00', 'registry': {},
         'candidates': []}
    p = Bld.analyze(b, _base(), call=_fake({}, {}))
    assert p['cutoff_at'] == '2026-10-20T20:00:00+09:00'


def test_incomplete_discovery_blocks_frozen_none_even_with_sources():
    """출처가 셋 이상이어도 검색이 창을 다 못 봤으면 no_conflict 를 동결하지 않는다(KR 구현 검토 #3)."""
    arts = arts3()
    x = _fit_analysis(_x(arts, pairs=[]))
    b = dict(_bundle(arts), discovery='truncated')
    p = Bld.analyze(b, _base(), call=_fake(x, _verdict(x)))
    assert (p['status'], p['reason'], p['retryable']) == ('error', 'fetch_incomplete', True)
    b = _bundle(arts)
    b['candidates'][0]['expanded'] = False
    p = Bld.analyze(b, _base(), call=_fake(x, _verdict(x)))
    assert p['retryable'] and p['reason'] == 'fetch_incomplete'


# ── 2026-11-04 「엇갈린 시각」·분석 1회 수선 ─────────────────────────────────
class _Seq:
    """추출 → 1차 검증 → (수선 → 재검증) 순서 fake. 스키마로 갈래를 고르고 호출을 센다."""

    def __init__(self, x, verdicts, repaired=None, boom_at=None):
        self.x, self.verdicts, self.repaired, self.boom_at = x, list(verdicts), repaired, boom_at
        self.calls, self.payloads = [], []

    def __call__(self, prompt, payload_, schema, model, diag=None):
        kind = ('extract' if schema is Bld.EXTRACT_SCHEMA else
                'repair' if schema is Bld.REPAIR_SCHEMA else 'verify')
        self.calls.append(kind)
        self.payloads.append((kind, copy.deepcopy(payload_)))
        if self.boom_at == len(self.calls):
            raise Bld.ModelError('timeout')
        if kind == 'extract':
            return self.x
        if kind == 'repair':
            return copy.deepcopy(self.repaired)
        return self.verdicts.pop(0)


def _fail(v, path, **flags):
    for it in v['analysis_items']:
        if it['path'] == path:
            it.update(flags or {'grounded': False})
    return v


def test_prompt_version_bumped_and_prompts_name_divergence():
    assert C.PROMPT_VERSION != '2026-10-21.1'
    for f in ('divergent', 'same_statistic', 'question_ko'):
        assert f in Bld.VERIFY_PROMPT or f in Bld.EXTRACT_PROMPT
    assert 'divergent' in Bld.VERIFY_SCHEMA['properties']['pairs']['items']['properties']
    assert 'same_statistic' in Bld.VERIFY_SCHEMA['properties']['pairs']['items']['properties']
    assert 'question_ko' in Bld.EXTRACT_SCHEMA['properties']['pairs']['items']['properties']


def test_failed_node_is_repaired_once():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v1 = _fail(_verdict(x), 'memo[1]')
    fixed = copy.deepcopy(x['analysis'])
    fixed['memo'][1] = {'text_ko': '체포 인원이 늘어나는 조건에서는 정책 후퇴 압력이 커진다.', 'support': ['o2']}
    seq = _Seq(x, [v1, _verdict(dict(x, analysis=fixed))], repaired=fixed)
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert p['status'] == 'ok', (p.get('reason'), p.get('problems'))
    assert seq.calls == ['extract', 'verify', 'repair', 'verify']
    assert p['diagnostics']['repair']['outcome'] == 'fixed'
    assert p['analysis']['memo'][1]['text_ko'].startswith('체포 인원이 늘어나는')
    # 재검증은 병합된 분석 전체를 본다(codex 설계 검토 1)
    re_paths = seq.payloads[3][1]['result']['analysis_paths']
    assert re_paths == [pth for pth, _ in Bld.analysis_nodes(fixed)]


def test_repair_input_has_no_article_bodies_and_only_failed_paths():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v1 = _fail(_verdict(x), 'memo[1]')
    seq = _Seq(x, [v1, _verdict(x)], repaired=copy.deepcopy(x['analysis']))
    Bld.analyze(_bundle(arts), _base(), call=seq)
    rp = next(pl for k, pl in seq.payloads if k == 'repair')
    assert rp['failed_paths'] == ['memo[1]']
    assert 'body' not in json.dumps(rp) and 'articles' not in rp


def test_dangling_after_pair_prune_is_repaired():
    arts = arts3()
    a0, a1, a2 = (a['article_id'] for a in arts)
    x = _fit_analysis(_x(arts))
    x['claims'] += [dict(x['claims'][0], claim_id='c3', claim_span='550,000 people joined protests'),
                    dict(x['claims'][1], claim_id='c4', claim_span='more than one million marched')]
    x['pairs'].append({'pair_id': 'p2', 'a': 'c3', 'b': 'c4', 'question_ko': '다른 질문인가', 'why_ko': '다른 쌍'})
    x['analysis']['memo'][0]['support'] = ['c3']          # 거절될 쌍의 주장을 인용
    v1 = _verdict(x)
    v1['pairs'][1]['divergent'] = False
    fixed = copy.deepcopy(x['analysis'])
    fixed['memo'][0]['support'] = ['c1']
    seq = _Seq(x, [v1, _verdict(dict(x, analysis=fixed))], repaired=fixed)
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert p['status'] == 'ok', (p.get('reason'), p.get('problems'))
    assert seq.calls.count('repair') == 1
    assert seq.payloads[2][1]['failed_paths'] == ['memo[0]']


def test_repair_that_touches_passing_node_is_rejected():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v1 = _fail(_verdict(x), 'memo[1]')
    bad = copy.deepcopy(x['analysis'])
    bad['memo'][1]['text_ko'] = '체포 인원이 늘면 압력이 커진다.'
    bad['memo'][0]['text_ko'] = '바꾸면 안 되는 문장을 바꿨다.'
    seq = _Seq(x, [v1], repaired=bad)
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert p['reason'] == 'analysis_unverified' and p['retryable']
    assert seq.calls == ['extract', 'verify', 'repair']          # 거부된 수선은 재검증하지 않는다
    assert p['diagnostics']['repair']['outcome'] == 'rejected'


@pytest.mark.parametrize('mut', [
    lambda an: an['memo'].pop(),                                              # 개수
    lambda an: an['variables'].__setitem__(0, dict(an['variables'][0], var_id='v9')),   # ID 바뀜
    lambda an: [an['variables'][0].update(var_id='v2'), an['variables'][1].update(var_id='v1')],  # 교환
    lambda an: an['variables'][1].update(var_id='v1'),                       # 중복
])
def test_repair_must_keep_counts_and_var_ids(mut):
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v1 = _fail(_fail(_verdict(x), 'variables[0]'), 'variables[1]')
    bad = copy.deepcopy(x['analysis'])
    mut(bad)
    seq = _Seq(x, [v1], repaired=bad)
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert p['reason'] == 'analysis_unverified'
    assert p['diagnostics']['repair']['outcome'] == 'rejected'


def test_reverify_missing_or_duplicate_item_is_not_a_pass():
    """1차에서 통과였던 노드라도 2차 판정이 없거나 둘이면 통과가 아니다(codex 설계 검토 2)."""
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v1 = _fail(_verdict(x), 'memo[1]')
    for edit in ('drop', 'dup'):
        v2 = _verdict(x)
        if edit == 'drop':
            v2['analysis_items'] = [i for i in v2['analysis_items'] if i['path'] != 'memo[0]']
        else:
            v2['analysis_items'].append(dict(v2['analysis_items'][0]))
        seq = _Seq(x, [copy.deepcopy(v1), v2], repaired=copy.deepcopy(x['analysis']))
        p = Bld.analyze(_bundle(arts), _base(), call=seq)
        assert p['reason'] == 'analysis_unverified', edit
        assert p['diagnostics']['repair']['outcome'] == 'partial'


def test_reverify_graph_verdicts_are_ignored():
    """재검증 응답의 쌍·주장 판정이 뒤집혀도 1차 판정이 고정이다."""
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v1 = _fail(_verdict(x), 'memo[1]')
    v2 = _verdict(x)
    v2['pairs'][0]['divergent'] = False
    v2['claims'][0]['evidence_supported'] = False
    seq = _Seq(x, [v1, v2], repaired=copy.deepcopy(x['analysis']))
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert p['status'] == 'ok', p.get('reason')
    assert len(p['pairs']) == 1


def test_still_failing_after_repair():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v1 = _fail(_verdict(x), 'memo[1]')
    v2 = _fail(_verdict(x), 'memo[1]')
    seq = _Seq(x, [v1, v2], repaired=copy.deepcopy(x['analysis']))
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert p['reason'] == 'analysis_unverified' and p['retryable']
    assert 'memo[1]:unverified' in p['problems']
    assert p['diagnostics']['repair']['remaining'] == ['memo[1]:unverified']


def test_repair_skipped_above_ratio_counts_unique_paths():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    n = len(list(Bld.analysis_nodes(x['analysis'])))           # 10
    paths = [pth for pth, _ in Bld.analysis_nodes(x['analysis'])]
    # 정확히 절반은 수선한다
    v_half = _verdict(x)
    for pth in paths[:n // 2]:
        _fail(v_half, pth)
    seq = _Seq(x, [v_half, _verdict(x)], repaired=copy.deepcopy(x['analysis']))
    Bld.analyze(_bundle(arts), _base(), call=seq)
    assert seq.calls.count('repair') == 1
    # 절반 초과면 건너뛴다 — 같은 경로의 unverified·dangling 은 한 경로로 센다
    v_over = _verdict(x)
    for pth in paths[:n // 2 + 1]:
        _fail(v_over, pth)
    x2 = copy.deepcopy(x)
    x2['analysis']['memo'][0]['support'] = ['c9']              # memo[0] 은 unverified 이자 dangling
    seq = _Seq(x2, [v_over])
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert seq.calls == ['extract', 'verify']
    assert p['diagnostics']['repair']['outcome'] == 'skipped_ratio'


def test_below_threshold_skips_repair_but_stays_retryable():
    """임계 미달이면 수선 호출을 아끼되, 분석 실패의 재시도 상태는 그대로 둔다(codex 설계 검토 5)."""
    arts = arts3()
    x = _fit_analysis(_x(arts))
    b = _bundle(arts)
    b['candidates'][0]['outlets_seen'] = ['The Guardian', 'CNBC', 'The Korea Times']
    seq = _Seq(x, [_fail(_verdict(x), 'memo[1]')])
    p = Bld.analyze(b, _base(), call=seq)
    assert seq.calls == ['extract', 'verify']
    assert p['reason'] == 'analysis_unverified' and p['retryable']
    assert p['diagnostics']['repair']['outcome'] == 'skipped_threshold'
    # 문제 없는 분석의 임계 미달은 지금처럼 확정 none
    seq = _Seq(x, [_verdict(x)])
    p = Bld.analyze(b, _base(), call=seq)
    assert p['reason'] == 'below_threshold' and not p['retryable']


def test_repair_reaches_supported_but_unreferenced_obs():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    x['observations'].append({'obs_id': 'o3', 'kind': 'article', 'registry_key': '', 'article_id': x['claims'][0]['article_id'],
                              'indicator_ko': '참가 인원', 'entity': '프랑스', 'value_text': '550,000', 'unit': '명',
                              'as_of': '2026-10-19', 'span': '550,000 people joined protests'})
    v1 = _fail(_verdict(x), 'memo[1]')
    fixed = copy.deepcopy(x['analysis'])
    fixed['memo'][1]['support'] = ['o3']
    seq = _Seq(x, [v1, _verdict(dict(x, analysis=fixed))], repaired=fixed)
    rp_obs = None
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    rp_obs = next(pl for k, pl in seq.payloads if k == 'repair')['observations']
    assert 'o3' in {o['obs_id'] for o in rp_obs}
    assert p['status'] == 'ok', (p.get('reason'), p.get('problems'))
    assert 'o3' in {o['obs_id'] for o in p['observations']}


@pytest.mark.parametrize('at', [3, 4])
def test_repair_model_error_is_retryable(at):
    arts = arts3()
    x = _fit_analysis(_x(arts))
    seq = _Seq(x, [_fail(_verdict(x), 'memo[1]'), _verdict(x)], repaired=copy.deepcopy(x['analysis']), boom_at=at)
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert p['status'] == 'error' and p['retryable'] and p['reason'].startswith('model_repair_')


def test_repair_env_switch_off(monkeypatch):
    monkeypatch.setenv('CONTESTED_REPAIR', '0')
    arts = arts3()
    x = _fit_analysis(_x(arts))
    seq = _Seq(x, [_fail(_verdict(x), 'memo[1]')])
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert seq.calls == ['extract', 'verify'] and p['reason'] == 'analysis_unverified'
    assert p['diagnostics']['repair']['outcome'] == 'off'


def test_repaired_counter_obs_with_claim_id_fails_schema_not_ok():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v1 = _fail(_verdict(x), 'worry.unlikely[0]')
    bad = copy.deepcopy(x['analysis'])
    bad['worry']['unlikely'][0]['counter_obs'] = ['c1']       # 존재하지만 관측치가 아니다
    seq = _Seq(x, [v1, _verdict(dict(x, analysis=bad))], repaired=bad)
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert p['status'] == 'none' and p['reason'] == 'schema_invalid', p.get('reason')
    assert p['problems']


def test_render_copy_says_divergence():
    html = C.render(payload())
    assert '검증된 충돌' not in html and '서로 충돌하는 주장' not in html
    assert '엇갈린 쌍 1건' in html and '엇갈리는 주장' in html


def test_unsupported_topic_or_issue_name_is_rejected():
    """공개되는 섹션 제목·쟁점명도 원문 대조 대상이다(codex 구현 검토 1)."""
    arts = arts3()
    x = _fit_analysis(_x(arts))
    for mut in (lambda v: v.update(topic_supported=False), lambda v: v.pop('topic_supported'),
                lambda v: v['issues'][0].update(supported=False), lambda v: v.update(issues=[])):
        v = _verdict(x)
        mut(v)
        p = Bld.analyze(_bundle(arts), _base(), call=_fake(x, v))
        assert p['reason'] == 'verify_rejected' and p['retryable']


def test_topic_goes_to_verifier():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    seq = _Seq(x, [_verdict(x)])
    Bld.analyze(_bundle(arts), _base(), call=seq)
    assert seq.payloads[1][1]['result']['topic_ko'] == '프랑스 시위'


def test_duplicate_var_id_from_extraction_fails_validate():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    x['analysis']['variables'][1]['var_id'] = 'v1'
    x['analysis']['edges'][0]['to_var'] = 'outcome'
    p = Bld.analyze(_bundle(arts), _base(), call=_fake(x, _verdict(x)))
    assert p['status'] == 'none' and p['reason'] == 'schema_invalid'


def test_repair_callback_cannot_mutate_the_original():
    arts = arts3()
    x = _fit_analysis(_x(arts))

    class Sneaky(_Seq):
        def __call__(self, prompt, payload_, schema, model, diag=None):
            if schema is Bld.REPAIR_SCHEMA:
                payload_['analysis']['memo'][0]['text_ko'] = '검증 대상 밖 문장을 바꿨다.'
                return copy.deepcopy(payload_['analysis'])
            return super().__call__(prompt, payload_, schema, model, diag)
    seq = Sneaky(x, [_fail(_verdict(x), 'memo[1]'), _verdict(x)])
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert p['reason'] == 'analysis_unverified'
    assert p['diagnostics']['repair']['outcome'] == 'rejected'


def test_dangling_left_after_repair_is_not_ok():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v1 = _fail(_verdict(x), 'memo[1]')
    bad = copy.deepcopy(x['analysis'])
    bad['memo'][1]['support'] = ['c999']
    seq = _Seq(x, [v1, _verdict(dict(x, analysis=bad))], repaired=bad)
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert p['reason'] == 'analysis_unverified'
    assert 'memo[1]:dangling' in p['diagnostics']['repair']['remaining']


def test_reverify_payload_holds_only_survivors():
    arts = arts3()
    a0, a1, a2 = (a['article_id'] for a in arts)
    x = _fit_analysis(_x(arts))
    x['claims'] += [dict(x['claims'][0], claim_id='c3'), dict(x['claims'][1], claim_id='c4')]
    x['pairs'].append({'pair_id': 'p2', 'a': 'c3', 'b': 'c4', 'question_ko': '다른 질문인가', 'why_ko': '다른 쌍'})
    v1 = _fail(_verdict(x), 'memo[1]')
    v1['pairs'][1]['divergent'] = False
    seq = _Seq(x, [v1, _verdict(x)], repaired=copy.deepcopy(x['analysis']))
    Bld.analyze(_bundle(arts), _base(), call=seq)
    r = seq.payloads[3][1]['result']
    assert {c['claim_id'] for c in r['claims']} == {'c1', 'c2'}
    assert [q['pair_id'] for q in r['pairs']] == ['p1']
    assert {o['obs_id'] for o in r['observations']} == {'o1', 'o2'}


def test_trim_dropping_origins_below_three_is_schema_invalid():
    """수선이 관측치 참조를 바꿔 독립 출처가 3곳 아래로 줄면 발행하지 않는다."""
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v1 = _fail(_verdict(x), 'variables[0]')
    fixed = copy.deepcopy(x['analysis'])
    fixed['variables'][0]['obs'] = ['o1']                       # 세 번째 매체(o2)를 아무도 안 쓴다
    fixed['edges'][0]['support'] = ['o1']
    fixed['memo'][1]['support'] = ['o1']
    fixed['worry']['unlikely'][0]['counter_obs'] = ['o1']
    v1 = _verdict(x)
    for pth in ('variables[0]', 'edges[0]', 'memo[1]', 'worry.unlikely[0]'):
        _fail(v1, pth)
    seq = _Seq(x, [v1, _verdict(dict(x, analysis=fixed))], repaired=fixed)
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert p['status'] == 'none' and p['reason'] == 'schema_invalid', (p.get('reason'), p.get('problems'))


def test_long_topic_is_rejected_not_truncated():
    """검증한 제목과 공개하는 제목이 같아야 한다 — 자르면 부정문이 단정이 된다(codex 재검토 1)."""
    arts = arts3()
    x = _fit_analysis(_x(arts))
    x['topic_ko'] = '프랑스 정부가 시위대에 실탄을 발사하라는 명령을 내렸다는 사실이 확인됐다는 보도는 없다'
    seq = _Seq(x, [_verdict(x)])
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert p['reason'] == 'topic_too_long' and p['retryable'] and seq.calls == ['extract']


def test_verifier_callback_cannot_edit_published_text():
    arts = arts3()
    x = _fit_analysis(_x(arts))

    class Sneaky(_Seq):
        def __call__(self, prompt, payload_, schema, model, diag=None):
            if schema is Bld.VERIFY_SCHEMA:
                payload_['result']['issues'][0]['issue_ko'] = '정부가 실탄 발사를 명령했다'
                payload_['result']['pairs'][0]['why_ko'] = '바꿨다'
            return super().__call__(prompt, payload_, schema, model, diag)
    seq = Sneaky(x, [_fail(_verdict(x), 'memo[1]'), _verdict(x)], repaired=copy.deepcopy(x['analysis']))
    p = Bld.analyze(_bundle(arts), _base(), call=seq)
    assert p['status'] == 'ok', p.get('reason')
    assert p['issues'][0]['issue_ko'] == '시위 규모' and p['pairs'][0]['why_ko'] != '바꿨다'
    assert seq.payloads[3][1]['result']['topic_ko'] == '프랑스 시위'      # 재검증에도 같은 제목



def test_astra_subscription_and_failure_modes(monkeypatch):
    from scripts.ja import translate as t
    seen = []
    def invoke(*args, **opts):
        seen.append(opts['model'])
        return {'order': ['k1']}, {'input_tokens': 10, 'output_tokens': 3}
    monkeypatch.setattr(t, 'call', invoke)
    diag = {}
    assert Bld.ranker(diag=diag)([]) == ['k1']
    assert diag['tokens'] == {'in': 10, 'out': 3}
    assert seen == ['gpt-6.3-astra'] and set(Bld.MODELS.values()) == set(seen)
    with pytest.raises(Bld.ModelError, match='schema'):
        Bld.astra('p', {}, Bld.EXTRACT_SCHEMA, seen[0])
    def limited(*a, **k):
        raise t.LimitReached('private message')
    monkeypatch.setattr(t, 'call', limited)
    with pytest.raises(Bld.ModelError, match='^limit$'):
        Bld.astra('p', {}, Bld.PICK_SCHEMA, seen[0])


def test_jev_headlines_only_and_fail_open():
    from common.contested_hints import hints
    arts = [dict(article_id=str(i), title=str(i), body='private', origin_group=i//2) for i in range(12)]
    def ask(rows):
        assert len(rows) == 6 and rows[0] == ['0', '2']
        assert 'private' not in str(rows)
        return '100000'
    assert hints(arts, {}, ask) == [['0','2']]
    assert hints(arts[:2], {}, ask) == []
    diag = {}
    assert hints(arts, diag, lambda p: (_ for _ in ()).throw(TimeoutError())) == []
    assert diag['jev']['status'] == 'unavailable'


def test_jev_does_not_freeze_empty_astra_answer(monkeypatch):
    from common import contested_hints as h
    from scripts.ja import translate as t
    seen = []
    monkeypatch.setattr(h, 'hints', lambda *a: [['a', 'b']])
    def fake(prompt, payload, schema, *args, **kw):
        seen.append(payload['headline_hints'])
        return {}, {}
    monkeypatch.setattr(t, 'call', fake)
    p = Bld.analyze(_bundle(arts3()), _base())
    assert seen == [[['a', 'b']]]
    assert p['status'] == 'error' and p['retryable']


def test_verifier_never_sees_jev_hints(monkeypatch):
    from common import contested_hints
    arts = arts3()
    x = _fit_analysis(_x(arts))
    received = []
    def provider(prompt, payload, schema, model, **kwargs):
        received.append(payload)
        return x if schema is Bld.EXTRACT_SCHEMA else _verdict(x)
    monkeypatch.setattr(Bld, 'astra', provider)
    monkeypatch.setattr(contested_hints, 'hints', lambda *a: [['a', 'b']])
    p = Bld.analyze(_bundle(arts), _base(), call=provider)
    assert p['status'] == 'ok'
    assert received[0]['headline_hints'] and 'headline_hints' not in received[1]


def test_invalid_evidence_flag_cannot_pass():
    arts = arts3()
    x = _fit_analysis(_x(arts))
    v = _verdict(x)
    assert Bld.matches(v, Bld.VERIFY_SCHEMA)
    for claim in v['claims']:
        claim['evidence_supported'] = 'false'
    assert not Bld.matches(v, Bld.VERIFY_SCHEMA)
    assert Bld.analyze(_bundle(arts), _base(), call=_fake(x, v))['status'] != 'ok'


@pytest.mark.parametrize('flag', ['101', '11', '10x'])
def test_jev_bridge_binds_result_to_nonce_and_pair_count(monkeypatch, flag):
    from common import contested_hints as h
    monkeypatch.setattr(h.time, 'sleep', lambda n: None)
    nonce = []
    def api(path, payload=None, *, timeout):
        if payload:
            nonce.append(payload['inputs']['nonce'])
            return
        if path.endswith('/jobs'):
            assert '/runs/42/attempts/1/' in path
            return dict(jobs=[dict(name='flags-'+flag, conclusion='success')])
        row = dict(display_title='jev-'+nonce[0], id=42, run_attempt=1, status='completed', conclusion='success')
        return dict(workflow_runs=[dict(row, id=41, display_title='jev-unrelated'), row])
    if flag == '101':
        assert h.dispatch([['A','B']]*3, request=api) == flag
    else:
        with pytest.raises(ValueError):
            h.dispatch([['A','B']]*3, request=api)

def test_jev_discards_late_dispatch(monkeypatch):
    from common import contested_hints as h
    clock = [0]
    monkeypatch.setattr(h.time, 'monotonic', lambda: clock[0])
    def slow(path, payload, *, timeout):
        assert timeout == 3
        clock[0] += 4
    with pytest.raises(TimeoutError):
        h.dispatch([['A','B']], request=slow, timeout=3)


def test_rank_reserves_collection_time(monkeypatch):
    from scripts.ja import translate
    import signal
    seen = []
    def stall(*a, **kw):
        seen.append(kw['timeout'])
        raise translate.ModelError('timeout')
    monkeypatch.setattr(translate, 'call', stall)
    for remaining in (800, 142, 100):
        monkeypatch.setattr(signal, 'getitimer', lambda _: (remaining, 0))
        assert Bld.ranker()([]) == []
    assert seen == [60, 22]

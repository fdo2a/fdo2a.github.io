"""일본 일간 — 만기 순서 문장 막기 · 「표본…가장」 종목 알림 (2026-12-04, number-sources spec §22).

실제 사고: 11/05 「JGB 금리는 만기가 길수록 더 내렸다」(2·5·10·30년 −2.9·−5.7·−5.0·−7.2bp — 5년이 10년보다 더 내렸다),
10/30 「도쿄전력이 6.97% 내려 표본에서 낙폭이 가장 컸다」(무라타제작소 −7.72% 가 더 컸다, 정정 b4200909).
아래 문장·값은 발행 커밋(문장)과 그 커밋의 발행 스냅샷(값)에서 그대로 옮겼다 — 얕은 clone(Actions)에서도 돈다.
발행 커밋 전체를 다시 재는 시험은 그 커밋이 없으면 건너뛴다.
"""
import glob
import json
import os
import subprocess

import pytest

from japan import daily_gate as G

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))


def _page(*sents, section='bonds', title='제목'):
    body = ''.join(f'<p>{s}.</p>' for s in sents)
    return (f'<html><head><title>{title}</title></head><body><div class="container">'
            f'<section class="card" data-section="{section}"><h2>국채</h2>{body}</section></div>'
            f'<footer class="disclaimer"></footer></body></html>')


def _jgb(**bp):
    return {'jgb': {k.replace('y', '') + 'Y': {'value': 1.0, 'chg_bp': v, 'unit': '%'} for k, v in bp.items()}}


def _order(html, snap):
    return G._check_jgb_order(html, snap, None, '', [])


def _stocks(*pairs):
    return {'stocks': [{'code': str(1000 + i), 'name': n, 'value': 1.0, 'chg_pct': c} for i, (n, c) in enumerate(pairs)]}


def _warn(html, snap):
    return G._sample_rank_warnings(html, snap, None, '', [])


# ── 만기 순서 — 실제 문장 9곳(발행 커밋)과 그날 값 ─────────────────────────────────────────────
JGB = {
    '2026-10-29': dict(y2=0.4, y5=0.8, y10=1.2, y30=1.9),
    '2026-11-04': dict(y2=0.8, y5=2.6, y10=3.9, y30=5.2),
    '2026-11-05': dict(y2=-2.9, y5=-5.7, y10=-5.0, y30=-7.2),
    '2026-11-09': dict(y2=3.9, y5=3.3, y10=2.0, y30=0.5),
    '2026-11-10': dict(y2=1.0, y5=1.1, y10=2.6, y30=3.7),
    '2026-11-16': dict(y2=-0.3, y5=1.2, y10=2.3, y30=3.1),
    '2026-11-19': dict(y2=-1.6, y5=-3.2, y10=-5.0, y30=-6.7),
    '2026-12-03': dict(y2=1.5, y5=2.3, y10=3.0, y30=5.5),
}
ORDER_OK = [
    ('2026-10-29', '장기물일수록 더 올라 곡선이 가팔라졌다'),                                   # aec1a8c4
    ('2026-11-04', 'JGB 금리는 주식의 위험회피를 따르지 않고 만기가 길수록 더 올랐다'),          # bdc46605
    ('2026-11-09', '엔은 달러 대비 거의 제자리였고, 금리는 만기가 짧을수록 많이 올랐다'),          # 699d0268 머리
    ('2026-11-10', '달러/엔은 157.97엔으로 158엔 부근에 머물렀고, JGB는 만기가 길수록 더 올랐다'),  # 0ebd56db 머리
    ('2026-11-10', 'JGB는 전 구간에서 금리가 올랐고, 만기가 길수록 더 많이 올랐다'),              # 0ebd56db 본문
    ('2026-11-16', 'JGB 금리는 만기가 길수록 더 올랐다'),                                       # c50ed0b9 — 2년 −0.3
    ('2026-11-19', 'JGB 금리는 전 구간에서 내렸고, 만기가 길수록 많이 내렸다'),                   # 1a9358d6
    ('2026-12-03', 'JGB 금리는 전 구간에서 올랐고 길수록 더 올랐다'),                            # 37a19eb3
]


@pytest.mark.parametrize('session,sent', ORDER_OK)
def test_real_order_sentences_pass(session, sent):
    assert _order(_page(sent), _jgb(**JGB[session])) == []


def test_1105_longer_fell_more_is_blocked():
    """0e463de8 — 5년 −5.7 이 10년 −5.0 보다 더 내렸다: 「길수록 더 내렸다」 가 아니다."""
    v = _order(_page('JGB 금리는 만기가 길수록 더 내렸다'), _jgb(**JGB['2026-11-05']))
    assert len(v) == 1 and '만기가 길수록 더 내렸다' in v[0] and '5년 -5.7' in v[0]


def test_order_blocked_in_title_and_head_card():
    snap = _jgb(**JGB['2026-11-05'])
    assert _order(_page('본문', title='JGB는 만기가 길수록 더 내렸다'), snap)
    head = ('<html><body><div class="container"><section class="card headline-card"><h1>JGB는 만기가 길수록 더 내렸다</h1>'
            '</section></div><footer class="disclaimer"></footer></body></html>')
    assert _order(head, snap)


def test_order_end_tenor_sign_must_match_verb():
    """단조여도 끝 만기 부호가 동사와 다르면 막는다 — 「길수록 더 올랐다」 인데 30년이 내렸다."""
    snap = _jgb(y2=-3.0, y5=-2.0, y10=-1.0, y30=-0.5)
    assert _order(_page('JGB 금리는 만기가 길수록 더 올랐다'), snap)
    # 짧을수록 — 끝 만기는 가장 짧은 만기
    assert _order(_page('금리는 만기가 짧을수록 많이 올랐다'), _jgb(y2=-0.1, y5=-0.5, y10=-1.0, y30=-2.0))
    assert _order(_page('금리는 단기물일수록 더 내렸다'), _jgb(y2=-3.0, y5=-2.0, y10=-1.0, y30=0.4)) == []


def test_order_ties_within_one_decimal_pass():
    assert _order(_page('JGB 금리는 만기가 길수록 더 올랐다'), _jgb(y2=0.5, y5=0.5, y10=1.04, y30=1.0)) == []


def test_order_without_direction_verb_or_with_diminisher_is_not_judged():
    snap = _jgb(**JGB['2026-11-05'])
    assert _order(_page('만기가 길수록 변동성이 컸다'), snap) == []
    assert _order(_page('만기가 길수록 덜 내렸다'), snap) == []


def test_six_tenor_snapshot_with_20_40_missing_does_not_raise():
    """여섯 만기 경로(b7c4d3a7) — 20·40년이 실패로 빠진 날은 있는 만기만 숫자 순서로 본다."""
    snap = _jgb(y2=1.5, y5=2.3, y10=3.0, y30=5.5)
    snap['jgb_tenors'] = ['2Y', '5Y', '10Y', '20Y', '30Y', '40Y']
    assert _order(_page('JGB 금리는 전 구간에서 올랐고 길수록 더 올랐다'), snap) == []
    snap['jgb']['20Y'] = {'value': 2.0, 'chg_bp': 4.0, 'unit': '%'}       # 숫자 순서: 10 < 20 < 30
    assert _order(_page('JGB 금리는 길수록 더 올랐다'), snap) == []
    snap['jgb']['40Y'] = {'value': 3.0, 'chg_bp': 5.0, 'unit': '%'}       # 30년 5.5 > 40년 5.0 — 단조 아님
    assert _order(_page('JGB 금리는 길수록 더 올랐다'), snap)


def test_order_without_two_tenors_stops():
    v = _order(_page('JGB 금리는 만기가 길수록 더 올랐다'), {'jgb': {'10Y': {'value': 1.0, 'chg_bp': 1.0}}})
    assert v and '만기 값이 둘 미만' in v[0]


# ── 「표본…가장」 + 종목 — 알림(경고)만 ────────────────────────────────────────────────────────
RANK = [
    # (세션, 문장, 그날 표본에서 판정에 필요한 종목들, 경고 기대)
    ('2026-10-30', '정보통신·서비스에서는 오리엔탈랜드가 8.45% 올라 표본에서 가장 크게 올랐다',
     [('오리엔탈랜드', 8.45), ('다이이치산쿄', 5.21), ('무라타제작소', -7.72), ('도쿄전력', -6.97)], False),
    ('2026-10-30', '전력·가스에서는 도쿄전력이 6.97% 내려 표본에서 낙폭이 가장 컸다',
     [('오리엔탈랜드', 8.45), ('무라타제작소', -7.72), ('도쿄전력', -6.97)], True),
    ('2026-11-02', '정보통신·서비스에서는 리쿠르트가 표본에서 가장 크게 내렸다(리쿠르트 -6.41%)',
     [('리쿠르트', -6.41), ('HOYA', -5.48), ('도쿄일렉트론', 5.16)], False),
    ('2026-11-06', '정보통신·서비스에서는 소프트뱅크그룹이 크게 내려 표본에서 낙폭이 가장 컸다'
                   '(소프트뱅크그룹 -10.83%, 닌텐도 -7.91%, 리쿠르트 -5.61%)',
     [('소프트뱅크그룹', -10.83), ('다이이치산쿄', -10.1), ('닌텐도', -7.91), ('리쿠르트', -5.61), ('소프트뱅크', -2.0),
      ('다이킨공업', 1.51), ('결측', None)], False),
    ('2026-11-09', '소프트뱅크그룹(-4.2%)은 표본 종목 가운데 하락률이 가장 컸다',
     [('소프트뱅크그룹', -4.2), ('미쓰이부동산', -2.39), ('미쓰비시전기', 7.27)], False),
    ('2026-11-09', '전기·정밀에서는 미쓰비시전기(+7.27%)가 표본에서 가장 많이 올랐다',
     [('미쓰비시전기', 7.27), ('오리엔탈랜드', 6.91), ('소프트뱅크그룹', -4.2)], False),
    ('2026-11-10', '소프트뱅크그룹이 13.88% 올라 이날 표본에서 가장 크게 움직였다',
     [('소프트뱅크그룹', 13.88), ('무라타제작소', 6.91), ('도요타', -2.21), ('소프트뱅크', -1.93)], False),
    ('2026-11-26', '정보통신·서비스에서는 소프트뱅크그룹이 표본에서 가장 크게 올랐다(소프트뱅크그룹 +7.32%)',
     [('소프트뱅크그룹', 7.32), ('어드밴테스트', 4.57), ('소프트뱅크', 0.5), ('오리엔탈랜드', -2.37)], False),
    ('2026-12-01', '정보통신·서비스에서는 소프트뱅크그룹이 +4.73% 올라 표본 중 가장 많이 올랐다',
     [('소프트뱅크그룹', 4.73), ('무라타제작소', 3.03), ('소프트뱅크', 0.2), ('소니그룹', -2.98)], False),
]


@pytest.mark.parametrize('session,sent,stocks,want', RANK)
def test_real_sample_rank_sentences(session, sent, stocks, want):
    w = _warn(_page(sent, section='equity'), _stocks(*stocks))
    assert bool(w) is want, w
    if want:
        assert '도쿄전력' in w[0] and '무라타제작소(-7.72%)' in w[0]


def test_rank_name_matching_is_exact():
    """「소프트뱅크」 는 「소프트뱅크그룹」 의 앞부분이다 — 긴 이름을 먼저 잡는다."""
    snap = _stocks(('소프트뱅크', 0.3), ('소프트뱅크그룹', 5.0), ('도요타', 1.0))
    assert _warn(_page('소프트뱅크그룹이 표본에서 가장 크게 올랐다', section='equity'), snap) == []
    w = _warn(_page('소프트뱅크가 표본에서 가장 크게 올랐다', section='equity'), snap)
    assert w and '소프트뱅크(+0.3%)' in w[0] and '소프트뱅크그룹(+5%)' in w[0]


def test_rank_moved_most_uses_absolute_value():
    snap = _stocks(('A종목', 3.0), ('B종목', -6.0))
    assert _warn(_page('A종목이 표본에서 가장 크게 움직였다', section='equity'), snap)
    assert _warn(_page('B종목이 표본에서 가장 크게 움직였다', section='equity'), snap) == []


def test_rank_name_outside_sample_or_no_sample_word_is_silent():
    snap = _stocks(('A종목', 3.0), ('B종목', 6.0))
    assert _warn(_page('C종목이 표본에서 가장 크게 올랐다', section='equity'), snap) == []
    assert _warn(_page('A종목이 가장 크게 올랐다', section='equity'), snap) == []


def test_check_routes_order_to_violations_and_rank_to_warn_list():
    """`check()` — 만기 순서는 위반(v1 스냅샷에서도), 표본 순위는 `warn` 목록으로만(위반 목록은 그대로)."""
    snap = dict(_jgb(**JGB['2026-11-05']), **_stocks(('도쿄전력', -6.97), ('무라타제작소', -7.72)))
    snap.update(session='2026-11-05', complete=True, indices={'nikkei': {'value': 50000.0}})
    html = _page('JGB 금리는 만기가 길수록 더 내렸다', '도쿄전력이 표본에서 낙폭이 가장 컸다')
    warn = []
    v = G.check(html, snap, '2026-11-05', warn=warn)
    assert any('만기 순서' in x for x in v)
    assert not any('표본' in x and '도쿄전력' in x for x in v)
    assert len(warn) == 1 and '도쿄전력' in warn[0]
    assert G.check(html, snap, '2026-11-05') == v          # warn 없이 불러도 위반 목록은 같다


def test_cli_prints_warning_as_standalone_line(tmp_path, capsys):
    """CLI — 경고는 「경고:」 로 시작하는 독립 줄(재검사 `style_pass._INFO_LINE` 이 위반 비교에서 뺀다), 종료 코드는 그대로."""
    import check_japan_daily as CLI
    from review import style_pass as SP
    s = '2026-12-03'
    src = os.path.join(ROOT, 'japan', 'daily', f'{s}.html')
    if not os.path.exists(src):
        pytest.skip('발행본 없음')
    html = open(src, encoding='utf-8').read()
    snap = json.load(open(os.path.join(ROOT, 'japan', 'data', 'daily', f'{s}.json'), encoding='utf-8'))
    top = max((x for x in snap['stocks'] if x.get('chg_pct') is not None), key=lambda x: x['chg_pct'])
    low = min((x for x in snap['stocks'] if x.get('chg_pct') is not None), key=lambda x: x['chg_pct'])
    assert top['name'] != low['name']
    bad = html.replace('</h2>', f'</h2><p>{low["name"]}이 표본에서 가장 크게 올랐다.</p>', 1)
    page = tmp_path / f'{s}.html'
    page.write_text(bad, encoding='utf-8')
    base_page = tmp_path / 'base' / f'{s}.html'
    base_page.parent.mkdir()
    base_page.write_text(html, encoding='utf-8')
    base_code = CLI.main(['--session', s, '--root', ROOT, '--html', str(base_page)])
    base_out = capsys.readouterr()
    code = CLI.main(['--session', s, '--root', ROOT, '--html', str(page)])
    out = capsys.readouterr()
    assert code == base_code
    lines = [l for l in (out.out + out.err).splitlines() if l.startswith('경고:')]
    assert len(lines) == 1 and low['name'] in lines[0]
    assert SP._violations(out.err) == SP._violations(base_out.err).replace(str(base_page), str(page))


# ── 변경 때의 발행본 25편(10/27-12/03) — 막는 문장 0, 경고 0 ──────────────────────────────────────
# 그 뒤 글은 넣지 않는다 — 경고는 발행을 막지 않으니 경고 난 글이 나가면 이 시험이 수집 워크플로(`scripts/japan/tests`)를 죽인다.
LAST = '2026-12-03'


def _head_posts():
    return sorted(s for s in (os.path.basename(p)[:-5] for p in glob.glob(os.path.join(ROOT, 'japan', 'daily', '2026-*.html')))
                  if s <= LAST)


def test_head_posts_are_the_25_measured():
    assert len(_head_posts()) == 25


@pytest.mark.parametrize('session', _head_posts())
def test_head_posts_have_no_order_violation_or_rank_warning(session):
    html = open(os.path.join(ROOT, 'japan', 'daily', f'{session}.html'), encoding='utf-8').read()
    snap = json.load(open(os.path.join(ROOT, 'japan', 'data', 'daily', f'{session}.json'), encoding='utf-8'))
    assert _order(html, snap) == []
    assert _warn(html, snap) == []


# ── 발행 커밋 다시 재기 — 커밋이 없으면(얕은 clone) 건너뛴다 ─────────────────────────────────────
def _git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True)


def _pub(session):
    log = _git('log', '--diff-filter=A', '--format=%h', '--', f'japan/daily/{session}.html').stdout.split()
    if not log:
        return None
    c = log[-1]
    h, j = _git('show', f'{c}:japan/daily/{session}.html'), _git('show', f'{c}:japan/data/daily/{session}.json')
    if h.returncode or j.returncode:
        return None
    return c, h.stdout, json.loads(j.stdout)


def test_publish_commits_measurement():
    """발행 커밋 25편: 막힘은 11/05 한 곳, 경고는 10/30 도쿄전력 한 곳."""
    if _git('cat-file', '-e', '0e463de8^{commit}').returncode or _git('cat-file', '-e', '7cce012d^{commit}').returncode:
        pytest.skip('발행 커밋이 없는 clone')
    blocked, warned = {}, {}
    for s in _head_posts():
        got = _pub(s)
        if got is None:
            continue
        _, html, snap = got
        if (v := _order(html, snap)):
            blocked[s] = v
        if (w := _warn(html, snap)):
            warned[s] = w
    assert sorted(blocked) == ['2026-11-05'] and len(blocked['2026-11-05']) == 1
    assert sorted(warned) == ['2026-10-30'] and len(warned['2026-10-30']) == 1 and '도쿄전력' in warned['2026-10-30'][0]

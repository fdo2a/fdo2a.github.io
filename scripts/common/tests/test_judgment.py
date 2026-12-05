"""「시장 판단 및 전략」 — 전략 코멘트·시장 판단과 복기를 합친 일간 판단 섹션(2026-12-04).

어느 계약을 따르는지는 글의 구조(새 제목)와 거래일(파일 이름 날짜)로 정한다.
"""
import os

from common import judgment as J
from common import prev_post as pp
from us import editor_note as EN
from us.weight import check_lede

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, '..', '..', 'us', 'tests', 'fixtures', 'judgment', 'section_2026-12-03.html')


def _section():
    with open(FIXTURE, encoding='utf-8') as fh:
        return fh.read()


def _page(*sections):
    return ('<!doctype html><html><body><section class="card"><h1>제목</h1></section>\n'
            + '\n'.join(sections) + '\n<p class="disclaimer">면책.</p></body></html>')


OLD_TOP = ('<section class="card"><h2>전략 코멘트</h2><p data-lede="event">사건.</p>'
           '<p data-lede="meaning">의미.</p><p data-lede="action">행동.</p>'
           '<p data-lede="invalidation">무효.</p></section>')


def test_layout_by_structure_then_date():
    assert J.layout(_page(_section()), '2026-12-03') == 'new'      # 새 구조는 날짜와 상관없이
    assert J.layout(_page(OLD_TOP), '2026-12-04') == 'old'
    assert J.layout(_page(OLD_TOP), '2026-12-07') == 'missing'
    assert J.layout(_page(OLD_TOP), None) == 'old'
    # 주석·script 안의 제목은 섹션이 아니다
    assert not J.has_new('<!-- <h2>시장 판단 및 전략</h2> -->')


def test_fixture_passes_the_new_lede_check():
    assert check_lede(_page(_section()), 'us', '2026-12-07') == []


def test_new_check_reports_missing_parts():
    sec = _section().replace('data-lede="implication"', 'data-x="1"')
    v = check_lede(_page(sec), 'us', '2026-12-07')
    assert any('implication' in m for m in v)
    v = check_lede(_page(OLD_TOP), 'us', '2026-12-07')
    assert v and '시장 판단 및 전략' in v[0]
    # 새 글에 옛 섹션이 남아 있으면 지적
    v = check_lede(_page(_section(), OLD_TOP), 'us', '2026-12-07')
    assert any('전략 코멘트' in m for m in v)


def test_old_post_keeps_old_contract():
    assert check_lede(_page(OLD_TOP), 'us', '2026-12-04') == []


def test_prev_post_hands_over_the_whole_new_section():
    html = _page(_section(), '<section class="card"><h2>매크로</h2><p>길고 긴 본문.</p></section>')
    state, body = pp.digest(html, 'us')
    assert state == 'ok'
    assert 'data-research-cycle' in body and 'data-lede="narrative"' in body
    assert '전략적 시사점' in body and '길고 긴 본문' not in body
    assert body.count('data-lede="narrative"') == 1          # 안쪽 조각을 두 번 싣지 않는다


def test_editor_note_goes_right_after_the_new_section():
    html = _page(_section(), '<section class="card"><h2>오늘의 장</h2><p>본문.</p></section>')
    note = EN.render_note('# 노트\n\n편집자 의견.', '2026-12-07')
    out = EN.apply_note(html, note)
    assert out.index('판단 기록') < out.index('편집자 의견') < out.index('<h2>오늘의 장')

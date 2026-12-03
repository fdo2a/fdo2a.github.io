"""US 일간 — 받아들인 정정이 같은 주장을 한 모든 자리에 들어갔나(2026-12-04).

11/30 글: 발행 전 검토가 「2년물만 올랐다」를 지적했고 제목만 고쳤다. 리드와 전략 코멘트의 「2년물 금리만」이 그대로 나갔다.
"""
import json

import pytest

import prepub_review as cli

# 11/30 첫 발행본의 모양 — 제목은 고쳤고 리드·전략 코멘트에 같은 주장이 남았다.
HTML = """<html><head><title>11월 30일 — 국채 금리 전 만기 상승</title>
<meta name="description" content="채권시장에서는 새 지표 없이 2년물 금리만 올랐다.">
<style>.x::after { content: "2년물 금리만"; }</style></head><body>
<h1>국채 금리 전 만기 상승</h1>
<p>채권시장에서는 새 지표 없이 2년물 금리만 <span data-ref="md:x">3.9bp</span> 올랐다.</p>
<section><h2>전략 코멘트</h2><p>새 경제지표가 없는 날 2년물 &nbsp;금리만 올랐다.</p></section>
</body></html>"""
FIX = {'wrong': '2년물 금리만', 'right': '전 만기'}


def _check(tmp_path, capsys, html, fixes):
    h = tmp_path / 'post.html'
    h.write_text(html, encoding='utf-8')
    f = tmp_path / 'facts_fixes.jsonl'
    if fixes is not None:
        f.write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in fixes), encoding='utf-8')
    code = cli.main(['check-fixes', '--fixes', str(f), '--html', str(h)])
    return code, capsys.readouterr().out


def test_the_1130_partial_fix_stops(tmp_path, capsys):
    """메타 설명·리드·전략 코멘트 세 곳 — 스타일 안의 글자는 세지 않는다."""
    code, out = _check(tmp_path, capsys, HTML, [FIX])
    assert code == cli.FALLBACK and '3곳에 남았다' in out


def test_a_fix_in_every_place_passes(tmp_path, capsys):
    fixed = HTML.replace('2년물 금리만', '전 만기 금리가').replace('2년물 &nbsp;금리만', '전 만기 금리가')
    code, out = _check(tmp_path, capsys, fixed, [FIX])
    assert code == 0 and 'prepub: fixes ok 1' in out


def test_the_right_text_must_be_there(tmp_path, capsys):
    gone = HTML.replace('전 만기', '').replace('2년물 금리만', '').replace('2년물 &nbsp;금리만', '')
    code, out = _check(tmp_path, capsys, gone, [FIX])
    assert code == cli.FALLBACK and '맞는 글자가 없다' in out


def test_no_fixes_file_means_nothing_was_accepted(tmp_path, capsys):
    assert _check(tmp_path, capsys, HTML, None) == (0, 'prepub: fixes ok 0\n')


@pytest.mark.parametrize('row', [{'wrong': '', 'right': '나'}, {'wrong': '가'}, {'guid': 'g1', 'wrong': '가', 'right': '나'}])
def test_a_row_that_cannot_be_checked_stops(tmp_path, capsys, row):
    """guid 줄은 뉴스 글 꼴 — --news 없이는 대조할 요약이 없다."""
    assert _check(tmp_path, capsys, HTML, [row])[0] == cli.FALLBACK


def test_the_us_procedure_checks_before_facts_done():
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    sec = (root / '.claude' / 'PREPUB_REVIEW.md').read_text(encoding='utf-8').split('## 2. 정확성', 1)[1].split('## 3.', 1)[0]
    assert 'facts_fixes.jsonl' in sec
    assert sec.index('prepub_review.py check-fixes --fixes "$PREPUB_DIR/facts_fixes.jsonl"') < sec.index('prepub_review.py facts-done')

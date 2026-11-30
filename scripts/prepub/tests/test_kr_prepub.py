"""KR 마감브리프(`kr`)·KR 뉴스(`kr-news`) 발행 전 검토(2026-11-30, KR 설계 v1.2 — 로컬
`../plans/attachments/2026-11-17-prepub-all/kr_prepub_design_v1.md`).

막을 것(설계 §6): 뉴스 세움이 일간 기록·세움 횟수를 건드리지 않는다(7), 요청 ID 를 가진 세움 기록이 다음 런에서 세어진다,
받아들인 요약 정정이 글과 요약 두 쪽에 다 들어갔다(KR 뉴스도 같은 게이트), 지시문의 순서(4·5·6).
"""
import json
from pathlib import Path

import prepub_review as cli
from prepub import submit

D = '2026-11-27'
RID = {'kr': 'kr-2026-11-27-0123456789ab', 'kr-news': 'kr-news-2026-11-27-0123456789ab'}
ROOT = Path(__file__).resolve().parents[3]


def test_the_kr_request_ids_are_request_ids():
    assert all(cli.RID_RE.fullmatch(r) for r in RID.values())
    assert 'kr-news' in cli.SECTIONS


def _hold(tmp_path, monkeypatch, capsys, section, state, prev):
    (tmp_path / 'status.json').write_text(json.dumps({'state': state, 'request_id': RID[section]}))
    monkeypatch.setattr(cli, 'ROOT', str(tmp_path / 'repo'))
    uploads = []
    monkeypatch.setattr(submit, 'upload', lambda files, *a, **k: uploads.append(sorted(files)) or 'c' * 40)
    raw = None if prev is None else cli._dumps(prev).encode()
    msgs = []

    def fake(root, rel, message, build=None, **k):
        msgs.append((rel, message))
        assert build(raw)
        return 'd' * 40
    monkeypatch.setattr(cli, 'push_record', fake)
    assert cli.main(['hold', '--dir', str(tmp_path), '--section', section, '--date', D, '--push']) == 0
    out = capsys.readouterr().out.strip().splitlines()[-1]
    rec = json.loads((tmp_path / f'repo/reviews/prepublish/{section}/{D}.json').read_text(encoding='utf-8'))
    return out, rec, msgs, uploads


def test_a_kr_news_hold_writes_only_the_news_record_and_counts_across_runs(tmp_path, monkeypatch, capsys):
    out, rec, msgs, _ = _hold(tmp_path, monkeypatch, capsys, 'kr-news', 'timeout', None)
    assert rec['section'] == 'kr-news' and rec['request_id'] == RID['kr-news'] and rec['attempt'] == 1
    assert out.endswith('lock=release')
    assert msgs == [(f'reviews/prepublish/kr-news/{D}.json', f'Hold {D} KR news (prepub timeout)')]
    assert not (tmp_path / 'repo/reviews/prepublish/kr').exists()          # 일간 기록은 건드리지 않는다
    out2, rec2, _m, _u = _hold(tmp_path, monkeypatch, capsys, 'kr-news', 'timeout', rec)
    assert rec2['attempt'] == 2 and out2.endswith('lock=hold:recovery_needed') and rec2['next'] == 'person'


def test_a_kr_daily_hold_after_judging_keeps_materials_under_the_kr_section(tmp_path, monkeypatch, capsys):
    out, rec, msgs, uploads = _hold(tmp_path, monkeypatch, capsys, 'kr', 'recovery_needed', None)
    assert out.endswith('lock=hold:recovery_needed') and rec['section'] == 'kr'
    assert msgs[0][1] == f'Hold {D} KR brief (prepub recovery_needed)'
    assert uploads and all(k.startswith(f'holds/kr/{D}/{RID["kr"]}/') for k in uploads[0])
    assert not (tmp_path / 'repo/reviews/prepublish/kr-news').exists()


def test_the_us_hold_titles_are_unchanged():
    assert cli.HOLD_TITLE['us'] == 'brief' and cli.HOLD_TITLE['us-news'] == 'news-industry brief'
    assert set(cli.HOLD_TITLE) == set(cli.SECTIONS)


# ── 판정 · 기록 · 정정 대조(KR 뉴스) ─────────────────────────────────────────────────

NEWS_HTML = ('<html><body><section><h2>정치</h2>'
             '<div class="news-item" data-news="656-1"><p class="news-head">제목<span class="sub">대전일보 · 11월 27일</span></p>'
             '<p data-summary="656-1">농협 개혁, 환태평양경제동반자협정(CPTPP) 등 현안을 추진하겠다고 밝혔다.</p></div>'
             '</section></body></html>')


def test_split_and_record_take_the_kr_news_section(tmp_path, monkeypatch, capsys):
    import hashlib
    html = tmp_path / 'kr_news.html'
    html.write_text(NEWS_HTML, encoding='utf-8')
    sha = hashlib.sha256(html.read_bytes()).hexdigest()
    (tmp_path / 'status.json').write_text(json.dumps({'state': 'reviewed', 'request_id': RID['kr-news'],
                                                      'draft_sha': 'a' * 40, 'source_html_sha256': sha}))
    (tmp_path / 'review.md').write_text('지적 없음\n=== 문체 지적 ===\n없음\n', encoding='utf-8')
    monkeypatch.setattr(cli, 'ROOT', str(tmp_path / 'repo'))
    assert cli.main(['split', '--review', str(tmp_path / 'review.md'), '--html', str(html), '--section', 'kr-news',
                     '--date', D, '--out', str(tmp_path)]) == 0
    assert 'style candidates 0' in capsys.readouterr().out
    assert cli.main(['facts-done', '--dir', str(tmp_path), '--html', str(html)]) == 0
    assert cli.main(['record', '--dir', str(tmp_path), '--html', str(html), '--section', 'kr-news', '--date', D]) == 0
    rec = json.loads((tmp_path / f'repo/reviews/prepublish/kr-news/{D}.json').read_text(encoding='utf-8'))
    assert rec['section'] == 'kr-news' and rec['state'] == 'reviewed' and rec['request_id'] == RID['kr-news']


def _check(tmp_path, capsys, html, summary):
    h = tmp_path / 'kr_news.html'
    h.write_text(html, encoding='utf-8')
    n = tmp_path / 'kr_news_data' / 'news' / f'{D}.json'
    n.parent.mkdir(parents=True, exist_ok=True)
    n.write_text(json.dumps({'report_date': D, 'items': [{'guid': '656-1', 'summary_ko': summary}]},
                            ensure_ascii=False, indent=2), encoding='utf-8')
    f = tmp_path / 'news_fixes.json'
    f.write_text(json.dumps({'guid': '656-1', 'wrong': '개혁, 환태평양', 'right': '포괄적·점진적 환태평양'},
                            ensure_ascii=False) + '\n', encoding='utf-8')
    code = cli.main(['check-fixes', '--fixes', str(f), '--news', str(n), '--html', str(h)])
    return code, capsys.readouterr().out


def test_check_fixes_works_on_a_kr_news_post(tmp_path, capsys):
    """71fe0524(11/13 CPTPP 정식 이름) 꼴 — KR 뉴스도 같은 뉴스 게이트(us.news_gate)의 블록 읽기다."""
    fixed = '농협 개혁, 포괄적·점진적 환태평양경제동반자협정(CPTPP) 등 현안을 추진하겠다고 밝혔다.'
    old = '농협 개혁, 환태평양경제동반자협정(CPTPP) 등 현안을 추진하겠다고 밝혔다.'
    code, out = _check(tmp_path, capsys, NEWS_HTML.replace(old, fixed), fixed)
    assert code == 0 and 'prepub: fixes ok 1' in out
    code, out = _check(tmp_path, capsys, NEWS_HTML, fixed)                       # 글에 옛 글자가 남았다
    assert code == cli.FALLBACK and 'post' in out
    code, out = _check(tmp_path, capsys, NEWS_HTML.replace(old, fixed), old)      # 요약에 옛 글자가 남았다
    assert code == cli.FALLBACK and 'summary' in out


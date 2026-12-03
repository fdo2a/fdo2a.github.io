"""일본 일간 마감브리프(`jp`) 발행 전 검토(2026-12-03, 일본 설계 v1.5 — 로컬
`../plans/attachments/2026-11-17-prepub-all/jp_prepub_design_v1.md`).

막을 것(설계 §6): 검토기가 작성자가 읽은 것과 다른 자료·없는 파일과 맞대는 길(3 — 근거 커밋 = input_commit, 프롬프트는 그
커밋에 있는 경로만), 기록이 실행 폴더에 쓰여 발행기가 싣는 길(4), 세움 커밋 제목, 지시문 STEP 3.5 의 명령이 인자 검사를 지나는가.
"""
import argparse
import json
import re
import shlex
import subprocess
from pathlib import Path

import pytest

import prepub_review as cli
from prepub import bundle
from prepub import submit

S, P = '2026-11-24', '2026-11-20'
RID = 'jp-2026-11-24-0123456789ab'
ROOT = Path(__file__).resolve().parents[3]


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def jp_repo(tmp_path, prev='published', telegram=True, stocks=False, prev_session=P):
    """입력 고정이 읽는 커밋의 꼴 — 당일 후보(prev_session), 뉴스, boj/ 폴더(일정 파일), 고른 직전 세션 파일."""
    r = tmp_path / 'repo'
    files = {f'japan/data/daily/candidate/{S}.json': json.dumps({'schema': 2, 'session': S, 'prev_session': prev_session}),
             f'japan/data/news/daily/{S}.json': '{"items": []}',
             'japan/data/boj/schedule.json': '{"bank": "boj"}',
             'japan/data/boj/2026-10-30.txt': '원문'}
    if prev == 'published':
        files[f'japan/data/daily/{P}.json'] = '{"session": "%s"}' % P
    if prev in ('published', 'candidate'):
        files[f'japan/data/daily/candidate/{P}.json'] = '{"session": "%s"}' % P
    if telegram:
        files[f'japan/data/telegram/{S}.json'] = '{"usable": true}'
    if stocks:
        files[f'japan/data/news/daily/stocks/{S}.json'] = '{"items": []}'
    for rel, text in files.items():
        p = r / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')
    git(tmp_path, 'init', '-q', str(r))
    git(r, 'add', '-A')
    git(r, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '-m', 'x')
    return r, git(r, 'rev-parse', 'HEAD')


def draft(tmp_path):
    p = tmp_path / 'jpd.html'
    p.write_text('<html><body><p>닛케이가 올랐다.</p></body></html>', encoding='utf-8')
    return p


def build(tmp_path, repo, commit, notes=None):
    man = bundle.build(str(repo), 'jp', S, draft(tmp_path), tmp_path / 'b', data_commit=commit, notes_path=notes)
    return man, (tmp_path / 'b/prompt.txt').read_text(encoding='utf-8')


def test_the_jp_section_and_request_id():
    assert 'jp' in cli.SECTIONS and cli.RID_RE.fullmatch(RID) and cli.HOLD_TITLE['jp'] == 'JP daily'
    assert bundle.request_id('jp', S).startswith(f'jp-{S}-')


def test_a_jp_bundle_names_the_post_and_the_input_commit(tmp_path):
    repo, commit = jp_repo(tmp_path)
    man, text = build(tmp_path, repo, commit)
    assert man['post_path'] == f'japan/daily/{S}.html' and man['data_commit'] == commit
    assert man['section'] == 'jp' and set(man['files']) == {'post.html', 'prompt.txt'}
    assert f'`japan/daily/{S}.html`' in text and f'japan/data/daily/candidate/{S}.json' in text
    assert '=== 문체 지적 ===' in text                               # 문체 표식(러너가 요구)
    assert bundle.NOTES_LINE.strip() not in text                     # 공용 노트 문장(원인의 정본)은 쓰지 않는다


def test_a_jp_bundle_needs_the_input_commit(tmp_path):
    repo, _ = jp_repo(tmp_path)
    with pytest.raises(bundle.BundleError):
        bundle.build(str(repo), 'jp', S, draft(tmp_path), tmp_path / 'b')


def test_the_published_previous_session_is_the_evidence(tmp_path):
    repo, commit = jp_repo(tmp_path, prev='published')
    _, text = build(tmp_path, repo, commit)
    assert f'japan/data/daily/{P}.json' in text and '발행되지 않았다' not in text


def test_an_unpublished_previous_session_points_at_its_candidate(tmp_path):
    """11/24 ← 11/20(한도로 미발행) — 그 커밋에는 daily/candidate/2026-11-20.json 뿐이다(codex 설계 3회차 #3)."""
    repo, commit = jp_repo(tmp_path, prev='candidate')
    _, text = build(tmp_path, repo, commit)
    assert f'japan/data/daily/{P}.json' not in text
    assert f'japan/data/daily/candidate/{P}.json' in text and '발행되지 않았다' in text


def test_no_previous_session_file_says_so(tmp_path):
    repo, commit = jp_repo(tmp_path, prev='none')
    _, text = build(tmp_path, repo, commit)
    assert f'{P}.json' not in text and '직전 세션 파일 없음' in text


def test_telegram_and_stock_evidence_only_on_days_they_exist(tmp_path):
    repo, commit = jp_repo(tmp_path, telegram=False, stocks=False)
    _, text = build(tmp_path, repo, commit)
    assert f'telegram/{S}.json' not in text and 'stocks/' not in text
    repo2, commit2 = jp_repo(tmp_path / 'b2', telegram=True, stocks=True)
    _, text2 = build(tmp_path / 'b2', repo2, commit2)
    assert f'japan/data/telegram/{S}.json' in text2 and f'japan/data/news/daily/stocks/{S}.json' in text2


def test_the_boj_folder_is_a_fixed_line_not_a_probe(tmp_path):
    """boj/ 는 폴더라 탐침하면 _blob 이 BundleError — 고정 문구 하나(codex 설계 4회차 #3, 588221a9 재현)."""
    repo, commit = jp_repo(tmp_path)
    with pytest.raises(bundle.BundleError):
        bundle._blob(str(repo), commit, 'japan/data/boj')
    _, text = build(tmp_path, repo, commit)
    assert '`japan/data/boj/`' in text and '<key>.txt' in text and '실리지 않은 일본은행 이벤트는' in text


def test_without_notes_the_prompt_never_names_research_notes(tmp_path):
    repo, commit = jp_repo(tmp_path)
    _, text = build(tmp_path, repo, commit)
    assert 'research_notes.md' not in text
    assert 'chg_bp' in text and '정본' in text                         # 당일 대비 변화의 순서는 노트 없이도 있다


def test_with_notes_the_previous_post_is_flow_reference_only(tmp_path):
    repo, commit = jp_repo(tmp_path)
    notes = tmp_path / 'prev_daily.html'
    notes.write_text('<p>전날 글</p>', encoding='utf-8')
    man, text = build(tmp_path, repo, commit, notes=notes)
    assert 'research_notes.md' in man['files'] and (tmp_path / 'b/research_notes.md').read_text() == '<p>전날 글</p>'
    assert '`research_notes.md` 는 전날 글이다' in text and '사실의 근거가 아니다' in text
    assert bundle.NOTES_LINE.strip() not in text
    # 당일 후보가 먼저, 직전 파일은 출처·관측일 맞는 과거 값에만, 전날 글은 흐름 참고 — 이 순서로 적는다
    assert text.index('chg_bp') < text.index('출처(`source`)·관측일') < text.index('전날 글(`research_notes.md`)은 흐름 참고')


@pytest.mark.parametrize('cand', [None, {'schema': 2}, {'prev_session': '11/20'}])
def test_an_unreadable_candidate_is_not_bundled(tmp_path, cand):
    """당일 후보는 입력 고정의 필수 — 없거나 prev_session 을 못 읽으면 조용히 넘기지 않고 묶지 않는다(→ submit_failed)."""
    repo, _ = jp_repo(tmp_path)
    path = repo / f'japan/data/daily/candidate/{S}.json'
    if cand is None:
        path.unlink()
    else:
        path.write_text(json.dumps(cand), encoding='utf-8')
    git(repo, 'add', '-A')
    git(repo, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '-m', 'y')
    with pytest.raises(bundle.BundleError):
        build(tmp_path, repo, git(repo, 'rev-parse', 'HEAD'))


def test_the_eight_checks_are_in_the_prompt(tmp_path):
    repo, commit = jp_repo(tmp_path)
    _, text = build(tmp_path, repo, commit)
    for n in range(1, 9):
        assert f'\n{n}. ' in text
    for word in ('「장 마감 무렵」', '일본어 원제목', '`relay_firm`', '「전문가」', '`<p data-gen>`', '`data-ref`'):
        assert word in text, word


# ── 기록은 실행 폴더에(--to), 세움 제목 ─────────────────────────────────────────────

def _reviewed(tmp_path, html):
    import hashlib
    d = tmp_path / 'prepub'
    d.mkdir()
    sha = hashlib.sha256(Path(html).read_bytes()).hexdigest()
    (d / 'status.json').write_text(json.dumps({'section': 'jp', 'date': S, 'state': 'reviewed', 'request_id': RID,
                                               'draft_sha': 'a' * 40, 'source_html_sha256': sha}))
    (d / 'review.md').write_text('지적 없음\n\n=== 문체 지적 ===\n없음\n', encoding='utf-8')
    return d


def test_split_facts_done_record_to_writes_the_run_folder_not_the_repo(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, 'ROOT', str(tmp_path / 'repo'))
    html = draft(tmp_path)
    d = _reviewed(tmp_path, html)
    assert cli.main(['split', '--review', str(d / 'review.md'), '--html', str(html), '--section', 'jp',
                     '--date', S, '--out', str(d)]) == 0
    assert cli.main(['facts-done', '--dir', str(d), '--html', str(html)]) == 0
    out = tmp_path / 'run' / 'prepub_record.json'
    assert cli.main(['record', '--dir', str(d), '--section', 'jp', '--date', S, '--html', str(html),
                     '--to', str(out)]) == 0
    rec = json.loads(out.read_text(encoding='utf-8'))
    assert rec['section'] == 'jp' and rec['date'] == S and rec['state'] == 'reviewed' and rec['facts_done'] is True
    import hashlib
    assert rec['final_sha256'] == hashlib.sha256(html.read_bytes()).hexdigest()
    assert not (tmp_path / 'repo').exists()                          # 레포는 건드리지 않는다


def test_record_to_refuses_a_version_changed_after_facts_done(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, 'ROOT', str(tmp_path / 'repo'))
    html = draft(tmp_path)
    d = _reviewed(tmp_path, html)
    assert cli.main(['facts-done', '--dir', str(d), '--html', str(html)]) == 0
    html.write_text('<html><body><p>다시 조립한 판</p></body></html>', encoding='utf-8')
    out = tmp_path / 'run' / 'prepub_record.json'
    assert cli.main(['record', '--dir', str(d), '--section', 'jp', '--date', S, '--html', str(html),
                     '--to', str(out)]) == cli.FALLBACK
    assert not out.exists()


def test_a_jp_hold_is_titled_for_the_jp_daily(tmp_path, monkeypatch, capsys):
    (tmp_path / 'status.json').write_text(json.dumps({'state': 'timeout', 'request_id': RID}))
    monkeypatch.setattr(cli, 'ROOT', str(tmp_path / 'repo'))
    monkeypatch.setattr(submit, 'upload', lambda files, *a, **k: 'c' * 40)
    msgs = []

    def fake(root, rel, message, build=None, **k):
        msgs.append((rel, message))
        assert build(None)
        return 'd' * 40
    monkeypatch.setattr(cli, 'push_record', fake)
    assert cli.main(['hold', '--dir', str(tmp_path), '--section', 'jp', '--date', S, '--push']) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1].endswith('lock=release')
    assert msgs == [(f'reviews/prepublish/jp/{S}.json', f'Hold {S} JP daily (prepub timeout)')]


# ── 지시문 STEP 3.5 의 명령이 각 스크립트의 인자 검사를 지나는가(설계 §2.2-3 — 같은 갈래 지적 두 번, 꼴을 바꾼다) ──

class _Parsed(Exception):
    pass


def _step35():
    doc = (ROOT / '.claude' / 'JAPAN_DAILY_ORCHESTRATOR.md').read_text(encoding='utf-8')
    return doc.split('## STEP 3.5', 1)[1].split('## STEP 4', 1)[0]


# 지시문이 쓰는 셸 변수 — 루틴에서 실제로 들어가는 꼴의 값으로 바꿔 파서에 넣는다(int 인자도 그대로 본다).
# 모르는 변수가 나오면 실패한다 — 지시문에 새 변수가 생기면 여기에도 적는다.
SHELL_VARS = {'S': S, 'P': P, 'D': '_workspace/jpd/jpd-2026-11-24-1-1', 'IC': 'a' * 40, 'PREPUB_DIR': '/tmp/prepub-jp.x',
              'KEY': 'jpd-2026-11-24', 'APPLIED': '1', 'REJECTED': '2'}


def _expand(word):
    def one(m):
        name = m.group(1) or m.group(2)
        assert name in SHELL_VARS, f'지시문의 모르는 셸 변수 ${name}'
        return SHELL_VARS[name]
    return re.sub(r'\$\{(\w+)\}|\$(\w+)', one, word)


def _commands(text):
    """STEP 3.5 의 코드 블록 안 `python3 scripts/…` 줄 → [(스크립트, argv)]. 줄 끝 `\\` 는 잇는다."""
    out = []
    for block in re.findall(r'```bash\n(.*?)```', text, re.S):
        for line in block.replace('\\\n', ' ').splitlines():
            line = line.strip()
            m = re.search(r'python3 (scripts/\S+\.py)(.*)', line)
            if not m:
                continue
            rest = re.split(r'\s(?:>|2>|\|\||&&|\||;)\s', m.group(2))[0]
            out.append((m.group(1), [_expand(w) for w in shlex.split(rest)]))
    return out


def _parse_only(monkeypatch, script, argv):
    """그 스크립트의 main 이 만든 파서가 argv 를 받는가 — 실행은 하지 않는다(parse_args 가 끝나면 멈춘다)."""
    import importlib.util
    real = argparse.ArgumentParser.parse_args

    def stop(self, args=None, namespace=None):
        real(self, args, namespace)                    # 인자 오류면 SystemExit(2)
        raise _Parsed()
    monkeypatch.setattr(argparse.ArgumentParser, 'parse_args', stop)
    spec = importlib.util.spec_from_file_location(f'_doc_{Path(script).stem}', ROOT / script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    try:
        mod.main(argv)
    except _Parsed:
        return True
    except SystemExit as e:
        raise AssertionError(f'{script} {argv}: 인자 오류(exit {e.code})')
    raise AssertionError(f'{script} {argv}: parse_args 에 닿지 않았다')


def test_every_step35_command_parses(monkeypatch):
    cmds = _commands(_step35())
    seen = {(s, a[0] if a and not a[0].startswith('-') else None) for s, a in cmds}
    want = {('scripts/prepub_review.py', 'submit'), ('scripts/prepub_review.py', 'wait'),
            ('scripts/prepub_review.py', 'split'), ('scripts/prepub_review.py', 'facts-done'),
            ('scripts/prepub_review.py', 'record'), ('scripts/prepub_review.py', 'hold'),
            ('scripts/jp_daily_gates.py', None), ('scripts/build_japan_daily.py', 'assemble'),
            ('scripts/tg_news.py', 'strip')}
    assert want <= seen, want - seen                  # 빈 목록으로 통과하지 않게
    assert any(s == 'scripts/jp_daily_gates.py' and '--invalidate' in a for s, a in cmds)
    assert any(a[:1] == ['submit'] and '--notes' in a for s, a in cmds)
    assert any(a[:1] == ['submit'] and '--notes' not in a for s, a in cmds)
    assert any(a[:1] == ['record'] and '--to' in a for s, a in cmds)
    for script, argv in cmds:
        assert _parse_only(monkeypatch, script, argv), (script, argv)


def test_step35_order_and_the_prev_post_guard():
    text = _step35()
    assert text.index('submit --section jp') < text.index('wait --dir') < text.index('split --review') \
        < text.index('facts-done --dir') < text.index('record --dir')
    # 순서는 명령 블록 안에서 본다 — 판정 문단이 산문으로 strip 을 먼저 언급한다
    fix = text.split('고칠 것이 있으면', 1)[1].split('```bash', 1)[1]
    assert fix.index('--invalidate') < fix.index('build_japan_daily.py assemble') < fix.index('tg_news.py strip') \
        < fix.index('jp_daily_gates.py --run-dir') < fix.index('facts-done')
    # 전날 글은 커밋에 있을 때만 꺼낸다 — 실패한 git show 가 빈 파일을 남겨 --notes 로 붙지 않게
    assert text.index('git cat-file -e "$IC:japan/daily/$P.html"') < text.index('git show "$IC:japan/daily/$P.html"')


def test_step0_and_step4_know_the_jp_review():
    doc = (ROOT / '.claude' / 'JAPAN_DAILY_ORCHESTRATOR.md').read_text(encoding='utf-8')
    s0 = doc.split('## STEP 0', 1)[1].split('## STEP 1', 1)[0]
    assert 'HOLD' in s0 and 'exit 6' in s0
    s4 = doc.split('## STEP 4', 1)[1].split('## 규칙', 1)[0]
    assert 'prepub_record.json' in s4 and 'reviews/prepublish/jp/' in s4
    assert doc.index('## STEP 3 ') < doc.index('## STEP 3.5') < doc.index('## STEP 4')
    prepub = (ROOT / '.claude' / 'PREPUB_REVIEW.md').read_text(encoding='utf-8')
    assert '## 8. 일본 일간' in prepub and '[일본 글 막힘]' in prepub.split('## 8. 일본 일간', 1)[1]

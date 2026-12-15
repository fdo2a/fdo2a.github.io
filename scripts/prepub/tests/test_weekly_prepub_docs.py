"""주간 3종 발행 전 검토·늦은 글 지시문(2026-12-03) — WEEKLY_ORCHESTRATOR STEP 4-R·5-R·6·「늦은 글」, JAPAN_ORCHESTRATOR
STEP 3.5·4·「늦은 글」의 코드 블록 명령이 인자 검사를 지나는가, 순서가 설계대로인가(일본 일간 test_jp_prepub 와 같은 꼴).

막을 것: 지시문의 명령이 파서에서 떨어져 루틴이 첫 주에 멈추는 길, 검토 기록이 목록 갱신보다 늦어 커밋에서 빠지는 길,
US·KR 세움이 발행 push 보다 먼저 나가 다른 시장 글까지 세우는 길, 늦은 글의 고정 파일이 커밋에 실리는 길.
"""
import argparse
import importlib.util
import re
import shlex
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WD, KEY = '2026-11-27', '2026-W48'
# 지시문이 쓰는 셸 변수 — 루틴에서 실제로 들어가는 꼴의 값. 모르는 변수가 나오면 실패한다.
SHELL_VARS = {'WD': WD, 'USW_DIR': '/tmp/prepub-usw.x', 'KRW_DIR': '/tmp/prepub-krw.x', 'JPW_DIR': '/tmp/prepub-jpw.x',
              'APPLIED': '1', 'REJECTED': '2', 'C': 'a' * 40, 'CK': 'b' * 40, 'CJ': 'c' * 40, 'LW': '/tmp/weekly-late.x'}
PLACEHOLDERS = {'<KEY>': KEY, '<END_US>': WD, '<END_KR>': WD}
CHECKED = ('scripts/prepub_review.py', 'scripts/ci/late_workspace.py')   # 이번에 지시문에 새로 든 명령


def _doc(name):
    return (ROOT / '.claude' / name).read_text(encoding='utf-8')


def _expand(word):
    for k, v in PLACEHOLDERS.items():
        word = word.replace(k, v)

    def one(m):
        name = m.group(1) or m.group(2)
        assert name in SHELL_VARS, f'지시문의 모르는 셸 변수 ${name}'
        return SHELL_VARS[name]
    return re.sub(r'\$\{(\w+)\}|\$(\w+)', one, word)


def _commands(text):
    """코드 블록 안 `python3 scripts/…` 줄 → [(스크립트, argv)]. `$(…)` 안이면 닫는 괄호를 뗀다."""
    out = []
    for block in re.findall(r'```bash\n(.*?)```', text, re.S):
        for line in block.replace('\\\n', ' ').splitlines():
            m = re.search(r'python3 (scripts/\S+\.py)(.*)', line.strip())
            if not m or m.group(1) not in CHECKED:
                continue
            rest = re.split(r'\s(?:>>|>|2>|\|\||&&|\||;)\s', m.group(2))[0].rstrip()
            if '$(' in line[:line.index('python3')]:
                rest = rest.rstrip(')')
            out.append((m.group(1), [_expand(w) for w in shlex.split(rest)]))
    return out


class _Parsed(Exception):
    pass


def _parse_only(monkeypatch, script, argv):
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


def _sec(doc, start, end):
    return doc.split(start, 1)[1].split(end, 1)[0] if end else doc.split(start, 1)[1]


def test_every_weekly_command_parses(monkeypatch):
    cmds = _commands(_doc('WEEKLY_ORCHESTRATOR.md'))
    seen = {(s, a[0], a[a.index('--section') + 1] if '--section' in a else None) for s, a in cmds}
    want = {('scripts/prepub_review.py', verb, sec) for sec in ('us-weekly', 'kr-weekly')
            for verb in ('submit', 'split', 'record', 'hold')}
    want |= {('scripts/ci/late_workspace.py', 'find', None), ('scripts/ci/late_workspace.py', 'pin', None)}
    assert want <= seen, want - seen                  # 빈 목록으로 통과하지 않게
    assert sum(a[0] in ('wait', 'facts-done') for s, a in cmds) == 4
    for script, argv in cmds:
        assert _parse_only(monkeypatch, script, argv), (script, argv)


def test_every_japan_command_parses(monkeypatch):
    cmds = _commands(_doc('JAPAN_ORCHESTRATOR.md'))
    verbs = {a[0] for s, a in cmds}
    assert {'submit', 'wait', 'split', 'facts-done', 'hold', 'record', 'pin'} <= verbs, verbs
    assert all(a[a.index('--section') + 1] == 'jp-weekly' for s, a in cmds if '--section' in a)
    for script, argv in cmds:
        assert _parse_only(monkeypatch, script, argv), (script, argv)


def test_weekly_order_review_before_move_and_holds_after_push():
    doc = _doc('WEEKLY_ORCHESTRATOR.md')
    s0 = _sec(doc, '## STEP 0', '## STEP 1')
    assert 'exit 6' in s0 and 'week-friday' in s0
    assert doc.index('## STEP 4 ') < doc.index('## STEP 4-R') < doc.index('## STEP 5') < doc.index('## STEP 5-R') \
        < doc.index('## STEP 6')
    for sec, d in (('us-weekly', 'USW_DIR'), ('kr-weekly', 'KRW_DIR')):
        part = doc[doc.index(f'submit --section {sec}'):]
        assert part.index('wait --dir') < part.index('split --review') < part.index('facts-done --dir')
    s6 = _sec(doc, '## STEP 6', '## 늦은 글')
    # 기록은 목록 갱신 전에, 세움은 발행 push 뒤에(한 커밋에 두 시장 글이 있다)
    assert s6.index('record --dir "$USW_DIR"') < s6.index('update_archives.py --kind weekly')
    assert s6.index('record --dir "$KRW_DIR"') < s6.index('update_archives.py --kind kr-weekly')
    assert s6.index('commit → push') < s6.index('hold --dir "$USW_DIR"') and 'git add -A` 금지' in s6
    assert 'rm weekly/' not in s6 and 'mv weekly/<KEY>.html weekly_<KEY>.html' in s6     # 세우기가 올릴 판을 지우지 않는다
    assert 'reviews/prepublish/us-weekly/' in s6 and 'reviews/prepublish/kr-weekly/' in s6


def test_weekly_late_section_pins_and_undoes_before_commit():
    late = _sec(_doc('WEEKLY_ORCHESTRATOR.md'), '## 늦은 글', None)
    assert late.index('find --date <END_US>') < late.index('pin --commit "$C"')
    assert '--file kr/data/kr_market_data.json' in late and 'pin --commit "$CK" --dir kr/data >>' in late
    assert 'xargs git checkout HEAD -- < "$LW/pinned.txt"' in late and 'data-late=' in late


def test_japan_review_then_publish_then_late():
    doc = _doc('JAPAN_ORCHESTRATOR.md')
    s0 = _sec(doc, '## STEP 0', '## STEP 1')
    assert 'exit 6' in s0 and 'LATE <KEY>' in s0
    assert doc.index('## STEP 3 ') < doc.index('## STEP 3.5') < doc.index('## STEP 4') < doc.index('## 늦은 글')
    s35 = _sec(doc, '## STEP 3.5', '## STEP 4')
    assert s35.index('submit --section jp-weekly') < s35.index('wait --dir') < s35.index('split --review') \
        < s35.index('facts-done --dir') < s35.index('hold --dir')
    s4 = _sec(doc, '## STEP 4', '## 늦은 글')
    assert '`japan_<KEY>.html` 로 되돌리고' in s4
    assert s4.index('record --dir "$JPW_DIR"') < s4.index('japan/posts.json') and 'reviews/prepublish/jp-weekly/' in s4
    late = _sec(doc, '## 늦은 글', None)
    # 늦은 글은 STEP 1 에서 고정한다 — WD 는 STEP 3.5 보다 먼저 그 블록에서 정해야 한다(빈 WD 면 오늘 판이 고정된다)
    assert late.index('WD=$(python3 scripts/ci/routine_due.py week-friday <KEY>)') < late.index('git rev-list -1 --before=') \
        < late.index('pin --commit "$CJ" --dir japan/data')
    assert 'xargs git checkout HEAD -- < "$LW/pinned.txt"' in late and '"late": true' in late


def test_prepub_review_doc_has_the_weekly_section():
    doc = _doc('PREPUB_REVIEW.md')
    s9 = _sec(doc, '## 9. 주간 3종', None)
    for word in ('us-weekly', 'kr-weekly', 'jp-weekly', '[US 주간 막힘]', '[KR 주간 막힘]', '[일본 주간 막힘]', 'LATE'):
        assert word in s9, word


def test_japan_regular_codex_route_is_explicit_and_checked_before_push():
    doc = _doc("JAPAN_ORCHESTRATOR.md")
    route = _sec(doc, "### 정기 발행", "### 기존 작성")
    assert "config/weekly_roles.json" in route and "jp-weekly" in route
    assert "start jp-weekly" in route and "finish jp-weekly" in route
    assert "--reviewer claude" in route and "posts.json" in route
    assert route.index("staged jp-weekly") < route.index("committed jp-weekly") < route.index("git push")

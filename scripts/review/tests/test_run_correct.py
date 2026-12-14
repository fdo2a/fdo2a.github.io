"""Automatic correction consumes ready drafts independently of Codex quota."""
import sys
from types import SimpleNamespace

import review_gate as gate
from review.tests.test_run_cli import (repo, git, write, POST, KR_POST, PAGE,
                                      state_of, fake_claude, run)


def invoke(repo, monkeypatch, correct):
    monkeypatch.setattr(gate, 'repo_root', lambda: repo)
    monkeypatch.setitem(sys.modules, 'review.corrector',
                        SimpleNamespace(correct_one=correct))
    return gate.cmd_run(SimpleNamespace(timeout=10, correct=True, correction_timeout=10))


def test_ready_drafts_run_without_new_codex_calls(repo, tmp_path, monkeypatch):
    run(repo, 'run', claude=fake_claude(tmp_path))
    calls = []
    def correct(root, item, draft, commit, timeout):
        calls.append(item.path)
        assert draft == '지적 없음' and commit
        return '검증 완료', None
    assert invoke(repo, monkeypatch, correct) == 0
    assert set(calls) == {POST, KR_POST}
    assert state_of(repo)['correction_calls']


def test_correction_failure_is_reserved_and_stops_tick(repo, tmp_path, monkeypatch):
    run(repo, 'run', claude=fake_claude(tmp_path))
    calls = []
    def correct(*args):
        calls.append(args[1].path)
        return '', 'Claude failed'
    for _ in range(2):
        assert invoke(repo, monkeypatch, correct) == 1
    assert len(calls) == 2 and calls[0] == calls[1]
    assert '정정-us' in state_of(repo)['errors']


def test_published_ledger_prevents_repeat_with_stale_local_ledger(repo, tmp_path, monkeypatch):
    import json
    run(repo, 'run', claude=fake_claude(tmp_path))
    ledger = {'reviewed': {p: {'sha': git(repo, 'rev-parse', f'HEAD:{p}').stdout.strip(),
                              'at': '2026-09-10T00:00:00+09:00', 'findings': 0}
                           for p in (POST, KR_POST)}}
    write(repo, 'reviews/index.json', json.dumps(ledger))
    git(repo, 'add', 'reviews/index.json')
    git(repo, 'commit', '-qm', 'reviewed remotely')
    git(repo, 'push', '-q', 'origin', 'main')
    write(repo, 'reviews/index.json', '{"reviewed": {}}')
    def forbidden(*args):
        raise AssertionError('already reviewed remote version was called again')
    assert invoke(repo, monkeypatch, forbidden) == 0


def test_codex_failure_does_not_starve_existing_correction(repo, tmp_path, monkeypatch):
    from pathlib import Path
    run(repo, 'run', claude=fake_claude(tmp_path))
    for draft in (Path(repo) / 'reviews/pending').glob('*-us-*.md'):
        draft.unlink()
    monkeypatch.setattr(gate, 'review_one',
                        lambda *args, **kw: (None, 'Codex unavailable', gate.UNKNOWN, ''))
    calls = []
    def correct(root, item, *args):
        calls.append(item.path)
        return 'checked', None
    assert invoke(repo, monkeypatch, correct) == 1
    assert calls == [KR_POST]
    assert 'us' in state_of(repo)['errors']


def test_ready_correction_does_not_expire_while_waiting_for_quota(repo, tmp_path, monkeypatch):
    from datetime import date, timedelta
    run(repo, 'run', claude=fake_claude(tmp_path))
    monkeypatch.setattr(gate, 'today_kst', lambda: (date.today() + timedelta(days=4)).isoformat())
    calls = []
    def correct(root, item, *args):
        calls.append(item.path)
        return 'checked', None
    assert invoke(repo, monkeypatch, correct) == 0
    assert set(calls) == {POST, KR_POST}


# No date in the message, so the reset is always within the next 24 hours.
LIMIT_WHY = ("/Users/x/.local/bin/claude exited 1: You've hit your session limit"
             " · resets 11:59pm (UTC)")


def test_claude_limit_is_not_a_failed_round(repo, tmp_path, monkeypatch):
    """한도로 거부된 호출은 글의 결함이 아니다 — 세면 멀쩡한 글이 사람검토로 넘어간다."""
    run(repo, 'run', claude=fake_claude(tmp_path))
    calls = []
    def correct(root, item, *args):
        calls.append(item.path)
        return '', LIMIT_WHY
    invoke(repo, monkeypatch, correct)
    state = state_of(repo)
    assert not state.get('rounds')
    assert state['correction_blocked_until'].endswith('+00:00')
    assert '한도' in str(state['errors'])
    # The day's correction budget is returned: the call spent nothing.
    assert not any(state.get('correction_calls', {}).values())
    # While blocked, the next tick makes no Claude call at all.
    invoke(repo, monkeypatch, correct)
    assert len(calls) == 1


def test_missing_publication_never_costs_a_review(repo, monkeypatch):
    monkeypatch.setattr(gate, 'publish_commit', lambda *a: None)
    def forbidden(*args, **kwargs):
        raise AssertionError('no original evidence')
    monkeypatch.setattr(gate, 'review_one', forbidden)
    assert invoke(repo, monkeypatch, forbidden) == 1
    state = state_of(repo)
    assert not state.get('calls')
    assert '발행 커밋' in str(state['errors'])


def test_changed_review_cannot_trigger_a_correction(repo, tmp_path, monkeypatch):
    from pathlib import Path
    run(repo, 'run', claude=fake_claude(tmp_path))
    for draft in (Path(repo) / 'reviews/pending').glob('*.claude.md'):
        draft.write_text(draft.read_text() + 'altered')
    calls = []
    def correct(*args):
        calls.append(args)
        return '', None
    assert invoke(repo, monkeypatch, correct) == 1
    assert not calls and not state_of(repo).get('correction_calls')


def test_malformed_review_is_rejected(monkeypatch):
    import pytest
    monkeypatch.setattr(gate.claude_review, 'review', lambda *a, **k:
                        {'status': 'reviewed', 'findings': 'done', 'extra': True})
    with pytest.raises(gate.claude_review.ReviewError):
        gate._claude_findings('.', 'test', 10)


def test_missing_daily_publication_is_filtered_before_picking(repo, monkeypatch):
    from review.queue import Pending
    item = Pending(POST, 'us', 'a'*40, 'new')
    monkeypatch.setattr(gate, 'publish_commit', lambda *a: None)
    errs = {}
    assert not gate._drop_misdated(repo, [item], errs)
    assert '발행 커밋' in str(errs)


def test_approval_limit_is_not_a_failed_round_or_a_free_codex_run(repo, tmp_path, monkeypatch):
    run(repo, 'run', claude=fake_claude(tmp_path))
    def correct(*args):
        raise gate.claude_review.ReviewError('failed', failure="You've hit your session limit · resets 11:59pm (UTC)")
    assert invoke(repo, monkeypatch, correct) == 1
    state = state_of(repo)
    assert not state.get('rounds') and state['correction_blocked_until']
    assert state['correction_calls'][gate.today_kst()]['us'] == 1
    assert '정정-us' in state['errors']


def test_approval_timeout_does_not_count_against_the_report(repo, tmp_path, monkeypatch):
    run(repo, 'run', claude=fake_claude(tmp_path))
    def correct(*args):
        raise gate.claude_review.ReviewError('timeout', timed_out=True)
    assert invoke(repo, monkeypatch, correct) == 1
    state = state_of(repo)
    assert not state.get('rounds') and '정정-us' in state['errors']
    assert 'timeout' in str(state['errors'])

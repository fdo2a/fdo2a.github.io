import json
import subprocess
import sys

import pytest

from scripts.ci import jp_daily_shadow as shadow


from japan.tests import jpd_git as git


S = '2026-12-04'
P = '2026-12-03'
SNAP = f'japan/data/daily/candidate/{S}.json'


def test_replay_prepares_the_original_inputs_without_a_checkout(tmp_path):
    snapshot = json.dumps({'schema': 2, 'complete': True, 'session': S, 'prev_session': P,
                           'calendar': {}, 'movers': {'groups': []}, 'jgb_recollect': False})
    _, _, repo = git.setup(tmp_path, {SNAP: snapshot, f'japan/daily/{P}.html': 'previous'})
    pinned = git.head(repo)
    git.write(repo, SNAP, '{}')
    head = git.commit_all(repo, 'data moved')
    run_dir, author_dir = shadow.prepare(repo, S, pinned, tmp_path / 'trial')

    assert git.head(repo) == head
    assert json.loads((run_dir / 'inputs.json').read_bytes())['input_commit'] == pinned
    assert (run_dir / 'root' / SNAP).read_text() == snapshot
    assert (author_dir / 'inputs' / SNAP).read_bytes() == (run_dir / 'root' / SNAP).read_bytes()
    assert '절 순서' in (author_dir / 'diag.txt').read_text()
    assert (author_dir / 'previous.html').read_text() == 'previous'
    assert not (author_dir / '.git').exists()
    assert (author_dir / 'scripts/scan_translationese.py').is_file()
    assert not (author_dir / 'scripts/jp_daily_gates.py').exists()
    draft = author_dir / 'scan.html'
    draft.write_text('<section data-contested><p>환율에 대한 시장의 우려가 컸다.</p></section>')
    scan = subprocess.run([sys.executable, 'scripts/scan_translationese.py', str(draft)],
                          cwd=author_dir, check=True, capture_output=True, text=True)
    assert 'translationese: flagged 0' in scan.stdout
    assert not (run_dir / 'gates.json').exists()


def test_author_cannot_substitute_a_symlink_for_output(tmp_path):
    run_dir, author_dir = tmp_path / 'trusted', tmp_path / 'author'
    run_dir.mkdir()
    author_dir.mkdir()
    body, meta = shadow.output_names(S)
    outside = tmp_path / 'outside'
    outside.write_text('sentinel')
    (author_dir / body).symlink_to(outside)
    (author_dir / meta).write_text('{}')

    with pytest.raises(shadow.ShadowError, match='body.html'):
        shadow.copy_output(S, author_dir, run_dir)
    assert not (run_dir / body).exists()


def test_codex_child_does_not_receive_github_or_api_keys(tmp_path, monkeypatch):
    monkeypatch.setenv('GH_TOKEN', 'outside')
    monkeypatch.setenv('OPENAI_API_KEY', 'outside')
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'outside')

    def run(command, **kwargs):
        assert '--ignore-user-config' in command
        assert ['--sandbox', 'workspace-write'] == command[command.index('--sandbox'):command.index('--sandbox')+2]
        assert kwargs['cwd'] == tmp_path
        assert not {'GH_TOKEN', 'OPENAI_API_KEY', 'ANTHROPIC_API_KEY'}.intersection(kwargs['env'])
        return subprocess.CompletedProcess(command, 0)

    shadow.codex_author(tmp_path, 'write the draft', tmp_path / 'call.log', 'gpt-6.2-sol', 30, run=run)


def test_judgment_handoff_appends_a_cycle_with_the_pinned_evidence(tmp_path):
    day = '2026-12-07'
    run_dir = tmp_path / 'trusted'
    files = run_dir / 'root'
    market = files / f'japan/data/daily/candidate/{day}.json'
    market.parent.mkdir(parents=True)
    market.write_text('{"ran_at":"2026-12-07T08:30:00+00:00"}')
    cycle = {'id': f'jp-{day}-cycle', 'type': 'cycle', 'candidate_ids': [], 'reviewed_ids': [],
             'central_questions': ['닛케이 하락세가 넓어지는가'], 'unresolved': [],
             'no_candidate_reason': '오늘 값을 한 차례 더 확인한다'}

    records = shadow.append_research(run_dir, day, [cycle], now='2026-12-07T09:00:00+00:00')

    assert records[-1]['type'] == 'cycle'
    assert records[-1]['market'] == 'jp'
    assert records[-1]['sources'][0]['provenance'] == str(market.relative_to(files))
    assert (files / 'research/jp/ledger.jsonl').is_file()


def test_judgment_does_not_accept_mismatched_cycle(tmp_path):
    with pytest.raises(shadow.ShadowError, match='cycle'):
        shadow.append_research(tmp_path, '2026-12-07', [{'id': 'jp-2026-12-04-cycle', 'type': 'cycle'}])


def test_failed_research_cycle_does_not_leave_a_partial_ledger(tmp_path):
    from japan.tests.test_jpd_research import _hyp

    day = '2026-12-07'
    root = tmp_path / 'root'
    snapshot = root / f'japan/data/daily/candidate/{day}.json'
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text('{"ran_at":"2026-12-07T08:30:00+00:00"}')
    hyp = _hyp(snapshot, 'jp-dec7-test', day)
    cycle = {'id': f'jp-{day}-cycle', 'type': 'cycle', 'candidate_ids': [],
             'reviewed_ids': [], 'central_questions': ['검토'], 'unresolved': [],
             'no_candidate_reason': 'wrong candidate list'}

    with pytest.raises(ValueError, match='Cycle must include every same-date hypothesis'):
        shadow.append_research(tmp_path, day, [hyp, cycle], now='2026-12-07T09:00:00+00:00')

    assert not (root / 'research/jp/ledger.jsonl').exists()

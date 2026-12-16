"""Immediate retries after a confirmed release. Git stays local and HTTP is stubbed."""
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import subprocess

import pytest
import yaml

from scripts.ci import retry_gate as gate
from scripts.ci import retry_release as release

ROOT = Path(__file__).resolve().parents[3]
LOCK = ROOT / 'scripts/ci/run_lock.sh'
DAY = '2026-12-16'
KEY = 'kr-' + DAY
SHA = 'a' * 40
LINE = 'DUE 2026-12-16 미발행: kr/posts/2026-12-16.html'


def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git('init', '-q', '--bare', 'remote')
    git('clone', '-q', 'remote', 'local')
    monkeypatch.chdir('local')
    return tmp_path / 'local'


def lock(cmd, key=KEY, *args, **kwargs):
    return subprocess.run(['bash', str(LOCK), cmd, key, *args], capture_output=True,
                          text=True, check=True, **kwargs)


def test_release_only_if_ours_and_not_held(repo):
    # Spy at the shell boundary, including the implicit hold on a marked lease.
    target = repo / 'run_lock.sh'
    target.write_bytes(LOCK.read_bytes())
    (repo / 'retry_release.py').write_text(
        'import sys\nopen("events", "a").write(" ".join(sys.argv[1:])+"\\n")\n')
    def call(*args):
        subprocess.run(['bash', str(target), *args], check=True, capture_output=True,
                       env=dict(os.environ, CLAUDE_CODE_REMOTE='true'))
    call('acquire', KEY)
    call('release', KEY)
    sha = git('rev-parse', 'origin/locks/' + KEY)
    call('release', KEY)
    call('acquire', KEY)
    call('renew', KEY, 'judging')
    call('release', KEY)
    call('unhold', KEY)
    assert Path('events').read_text().splitlines() == [KEY + ' ' + sha]


def test_exact_release_claimed_once_and_capped(repo, monkeypatch):
    sent = []
    monkeypatch.setattr(release, 'dispatch', lambda *args: sent.append(args))
    for n in range(1, 6):
        lock('acquire')
        lock('release')
        sha = git('rev-parse', 'origin/locks/' + KEY)
        for line in ['HOLD '+DAY, 'WAIT '+DAY, 'BUSY '+DAY, 'SKIP '+DAY, 'DONE '+DAY,
                     'DUE fetch 실패', 'DUE 2026-12-15 미발행', LINE+' (fetch 실패 — 가진 origin/main 기준)']:
            release.request(KEY, sha, lambda k: line)
        assert len(sent) == n-1
        for _ in range(2):
            release.request(KEY, sha, lambda k: LINE)
        assert len(sent) == min(n, 4)
        if n <= 3:
            assert sent[-1] == ('kr', f'{KEY}/{n}/{sha}')
            assert release.valid('kr', sent[-1][1], LINE)
        lock('acquire')
        assert not release.valid('kr', sent[-1][1], LINE)
        lock('release')
        release.request(KEY, sha, lambda k: LINE)
        assert len(sent) == min(n, 4)


@pytest.mark.parametrize('kind,name,key,utc', [
    ('us', 'us', DAY, (16,22,1)), ('kr', 'kr', DAY, (16,9,41)),
    ('jp_daily','jpd',DAY,(16,10,30)), ('weekly','weekly','2026-W51',(19,6,15)),
    ('japan','japan','2026-W50',(14,4,10))])
def test_exact_kind_only_after_main(kind, name, key, utc, repo, monkeypatch):
    keyname = f'{name}-{key}'
    lock('acquire', keyname)
    lock('release', keyname)
    sha = git('rev-parse', 'origin/locks/' + keyname)
    sent = []
    monkeypatch.setattr(release, 'dispatch', lambda *args: sent.append(args))
    line = 'DUE '+key+' 미발행: path'
    release.request(keyname, sha, lambda k: line)
    assert sent == [(kind, f'{keyname}/1/{sha}')]
    calls = []
    class Resp(io.BytesIO):
        status = 200
    def run(at, line, token=sent[0][1], mode='gate'):
        return gate.main(['--kinds', kind, '--mode',mode,'--released',token],
                         env={gate.ROUTINES[kind][1]:'x'}, run_due=lambda k:line,
                         opener=lambda *a, **kw: calls.append(a) or Resp(b'{"type":"routine_fire","claude_code_session_id":"x"}'),
                         now=datetime(2026,12,*at,tzinfo=timezone.utc),
                         holidays={'us':(), 'kr':(), 'jp':()})
    assert run(utc, line) == 0 and len(calls) == 1
    run(utc, line, mode='check')
    run(utc, line, token=f'{keyname}/1/{SHA}')
    run(utc, 'DONE '+key)
    run(utc, 'HOLD '+key)
    run(utc, 'LATE 2026-12-09 미발행')
    if kind == 'kr':
        run((16,8,50), line)
        run((17,6,55), line)
    assert len(calls) == 1


def test_workflow_uses_separate_release_group_and_optional_input():
    doc = yaml.safe_load((ROOT/'.github/workflows/retry-gate.yml').read_text())
    assert doc[True]['workflow_dispatch']['inputs']['released'].get('required') is not True
    assert 'inputs.released' in doc['concurrency']['group']
    step = doc['jobs']['gate']['steps'][-1]
    assert 'inputs.released' in step['env']['RELEASED']
    assert '--released "$RELEASED"' in step['run']


def test_cloud_dispatch_input_and_local_recovery(monkeypatch):
    seen = []
    monkeypatch.setattr(release, 'git', lambda *a: 'http://local_proxy@127.0.0.1:1/git/'+release.REPO)
    monkeypatch.setattr(release, 'request', lambda name, sha, due: seen.append((name,sha)))
    monkeypatch.delenv('CLAUDE_CODE_REMOTE', raising=False)
    release.main(KEY, SHA)
    monkeypatch.setattr(release, 'git', lambda *a: 'https://github.com/'+release.REPO+'.git')
    release.main(KEY, SHA)
    assert seen == [(KEY, SHA)]
    submitted = []
    monkeypatch.setattr(release.subprocess, 'run', lambda cmd, **kw: submitted.append((cmd, kw)))
    release.dispatch('kr', KEY+'/2/'+SHA)
    cmd, kw = submitted[0]
    assert cmd[-3:] == ['repos/fdo2a/fdo2a.github.io/actions/workflows/retry-gate.yml/dispatches','--input','-']
    assert json.loads(kw['input']) == {'ref':'main', 'inputs':{'mode':'gate','kinds':'kr','released':KEY+'/2/'+SHA}}
    assert kw['check'] and kw['timeout'] <= 30


def test_failed_retry_service_does_not_relock(repo):
    target = repo / 'run_lock.sh'
    target.write_bytes(LOCK.read_bytes())
    (repo/'retry_release.py').write_text('raise SystemExit(1)\n')
    lock('acquire')
    result = subprocess.run(['bash',str(target),'release',KEY], capture_output=True, text=True)
    assert result.returncode == 0 and 'immediate retry unavailable' in result.stderr
    lock('acquire')


def test_late_missing_issue_matches_only_its_own_lease():
    assert release.matches('LATE 2026-W49 미발행: weekly/2026-W49.html','2026-W49')
    assert release.matches('LATE 2026-12-15 — 늦은 글','2026-12-15')
    assert not release.matches('LATE 2026-W49 미발행: weekly/2026-W49.html','2026-W50')


def test_dispatch_diagnostic_preserves_status_only():
    err = subprocess.CalledProcessError(1, ['gh', 'api'], stderr='gh: sensitive details (HTTP 403)')
    assert release.diagnostic(err) == 'workflow_dispatch HTTP 403'
    assert release.diagnostic(subprocess.TimeoutExpired(['git', 'push'], 10)) == 'git timeout'


def test_repair_is_once_after_three_retries_even_if_dispatch_response_lost(repo, monkeypatch):
    calls = []
    monkeypatch.setattr(release, 'dispatch', lambda *args: calls.append(args))
    for slot in ('1', '2', '3', 'repair'):
        result = lock('acquire')
        assert 'run_lock: repair ' not in result.stdout
        lock('release')
        sha = git('rev-parse', 'origin/locks/' + KEY)
        for _ in range(2):
            release.request(KEY, sha, lambda kind: LINE)
        ticket = f'{KEY}/{slot}/{sha}'
        assert calls[-1] == ('kr', ticket)
        assert release.valid('kr', ticket, LINE)
    assert len(calls) == 4
    assert not release.valid('kr', ticket, 'DONE '+DAY)
    assert not release.valid('kr', ticket, 'DUE 2026-12-17')
    # A scheduled acquisition can consume the same pending repair.
    won = lock('acquire')
    assert 'run_lock: repair ' + KEY in won.stdout
    assert not release.valid('kr', ticket, LINE)
    lost = subprocess.run(['bash', str(LOCK), 'acquire', KEY], text=True, capture_output=True)
    assert lost.returncode == 3 and 'run_lock: repair ' not in lost.stdout
    lock('release')
    release.request(KEY, git('rev-parse', 'origin/locks/' + KEY), lambda kind: LINE)
    assert len(calls) == 4
    assert 'run_lock: repair ' not in lock('acquire').stdout


def test_repair_cannot_skip_retry_slots_or_follow_unhold(repo):
    lock('acquire')
    lock('release')
    sha = git('rev-parse', 'origin/locks/' + KEY)
    git('push', 'origin', sha + ':refs/heads/immediate/' + KEY + '/repair')
    assert not release.valid('kr', f'{KEY}/repair/{sha}', LINE)
    assert 'run_lock: repair ' not in lock('acquire').stdout
    lock('renew', KEY, 'judging')
    lock('release')
    lock('unhold')
    sha = git('rev-parse', 'origin/locks/' + KEY)
    git('push', 'origin', sha + ':refs/heads/immediate/' + KEY + '/1')
    assert not release.valid('kr', f'{KEY}/1/{sha}', LINE)

"""Request a bounded immediate retry after releasing a report lease. Never unhold."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

MAX_RETRIES = 3
RETRIES = tuple(str(i) for i in range(1, MAX_RETRIES + 1))
REPAIR = 'repair'
REPO = 'fdo2a/fdo2a.github.io'
KEY = re.compile(r'(?:(us|kr|jpd)-(\d{4}-\d\d-\d\d)|(weekly|japan)-(\d{4}-W\d\d))')
OID = re.compile('[0-9a-f]{40}')


def target(name):
    match = KEY.fullmatch(name)
    if not match:
        return None, None
    daily, day, weekly, week = match.groups()
    return ('jp_daily' if daily == 'jpd' else daily or weekly), day or week


def matches(line, key):
    parts = line.split()
    return (len(parts) >= 2 and parts[0] in ('DUE', 'LATE') and parts[1] == key
            and 'fetch 실패' not in line)


def git(*args):
    return subprocess.run(['git', *args], check=True, capture_output=True,
                          text=True, timeout=20).stdout.strip()


def tips(name):
    lock = 'refs/heads/locks/' + name
    prefix = f'refs/heads/immediate/{name}/'
    refs = {ref: oid for oid, ref in (row.split() for row in
            git('ls-remote', 'origin', lock, prefix+'*').splitlines())}
    return refs.get(lock), {s: refs.get(prefix+s) for s in (*RETRIES, REPAIR)}


def exhausted(slots):
    previous = [slots[s] for s in RETRIES]
    return all(previous) and len(set(previous)) == MAX_RETRIES and slots[REPAIR] not in previous


def released(name, sha):
    subject = git('log', '-1', '--format=%s', sha)
    return subject.startswith('released '+name+' ') and not subject.endswith(' unhold')


def lease_file(name):
    return Path(git('rev-parse', '--git-dir')) / ('run_lock_'+name)


def acquired(name, previous, owner):
    # The compare-and-swap winner knows the exact release it replaced. A scheduled
    # acquisition can take over if the dispatch response was lost.
    if not target(name)[0] or not OID.fullmatch(previous):
        return
    tip, slots = tips(name)
    if (tip != owner or slots[REPAIR] != previous or not exhausted(slots)
            or not released(name, previous)):
        return
    lease_file(name).with_suffix('.repair').write_text(previous)
    print(f'run_lock: repair {name} — .claude/REPORT_RECOVERY.md', flush=True)
    try:
        report = subprocess.run([sys.executable, '-m', 'scripts.ci.report_recovery', 'diagnose', name],
                                timeout=55, check=True, capture_output=True, text=True)
        print(report.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        print('repair:', *target(name), 'REPRODUCE')


def dispatch(kind, ticket):
    # The cloud proxy supports REST and rejects the GraphQL lookup in gh workflow run.
    body = {'ref': 'main', 'inputs': {'kinds': kind, 'mode': 'gate', 'released': ticket}}
    subprocess.run(['gh', 'api', '-X', 'POST',
                    f'repos/{REPO}/actions/workflows/retry-gate.yml/dispatches', '--input', '-'],
                   input=json.dumps(body), capture_output=True, text=True, timeout=30, check=True)


def request(name, sha, due, *, send=None):
    kind, key = target(name)
    if not kind or not OID.fullmatch(sha) or not matches(due(kind), key):
        return
    tip, slots = tips(name)
    if tip != sha or sha in slots.values():
        return
    slot = next((s for s in RETRIES if not slots[s]), REPAIR)
    if slots[REPAIR] or (slot == REPAIR and (not exhausted(slots) or not released(name, sha))):
        print(f'immediate: {name} 추가 즉시 실행 중단, 예약 유지', file=sys.stderr)
        return
    ref = f'refs/heads/immediate/{name}/{slot}'
    # Only the creator dispatches. A concurrent identical push can return "up to date".
    result = git('push', '--porcelain', '--force-with-lease='+ref+':', 'origin', sha+':'+ref)
    if not any(row.startswith('*\t') for row in result.splitlines()):
        return
    (send or dispatch)(kind, f'{name}/{slot}/{sha}')
    action = '원인 진단과 복구' if slot == REPAIR else f'즉시 재시도 {slot}/{MAX_RETRIES}'
    print(f'immediate: {name} {action} 요청')


def valid(kind, ticket, line):
    """The same unclaimed release must still be current on the Actions runner."""
    fields = ticket.split('/')
    if len(fields) != 3:
        return False
    name, slot, sha = fields
    expected, key = target(name)
    if kind != expected or not OID.fullmatch(sha) or not matches(line, key):
        return False
    tip, slots = tips(name)
    if tip != sha or slots.get(slot) != sha or (slot == REPAIR and not exhausted(slots)):
        return False
    git('fetch', '-q', 'origin', 'refs/heads/locks/'+name)
    return git('rev-parse', 'FETCH_HEAD') == sha and released(name, sha)


def main(name, sha):
    if not target(name)[0]:
        return
    url = git('remote', 'get-url', 'origin').removesuffix('.git')
    if not url.endswith(('/'+REPO, ':'+REPO)):
        return
    if os.getenv('CLAUDE_CODE_REMOTE') != 'true' and '/git/'+REPO not in url:
        return
    def due(kind):
        return subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), 'routine_due.py'), kind],
                              capture_output=True, text=True, check=True, timeout=30).stdout.strip()
    request(name, sha, due)


def diagnostic(exc):
    """Report the failing step and status without exposing commands, URLs or response bodies."""
    if isinstance(exc, (subprocess.CalledProcessError, subprocess.TimeoutExpired)):
        stage = {'gh': 'workflow_dispatch', 'git': 'git'}.get(exc.cmd[0], 'routine_due')
        if isinstance(exc, subprocess.TimeoutExpired):
            return stage + ' timeout'
        status = re.search(r'HTTP [0-9]{3}', exc.stderr or '')
        return stage + ' ' + (status.group() if status else f'exit {exc.returncode}')
    return type(exc).__name__


if __name__ == '__main__':
    try:
        if sys.argv[1] == '--acquired':
            acquired(*sys.argv[2:])
        else:
            main(*sys.argv[1:])
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f'immediate: {diagnostic(exc)}, 즉시 재시도 확인 실패, 예약 유지', file=sys.stderr)
        sys.exit(1)

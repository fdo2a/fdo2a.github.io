"""Recover a missed workflow_run notification without downloading unpublished work."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import subprocess

REPO = 'fdo2a/review-runner'
RETRY = '.github/workflows/astra-retry.yml'
CHILDREN = {'.github/workflows/' + f for f in ('codex-report-replay.yml', 'jp-native.yml', 'review.yml')}


def missing(runs, artifacts, now):
    resumes = {r['display_title'] for r in runs if r['path'] == RETRY}
    ids = []
    for r in runs:
        if (r['path'] not in CHILDREN or r['status'] != 'completed' or r['run_attempt'] != 1
                or r['event'] != 'workflow_dispatch' or r['head_branch'] != 'main'
                or (r.get('head_repository') or {}).get('full_name') != REPO
                or (r.get('actor') or {}).get('login') != 'github-actions[bot]'
                or f"Astra resume {r['id']}" in resumes):
            continue
        if (now - datetime.fromisoformat(r['created_at'])).total_seconds() >= 6000:
            continue
        if (now - datetime.fromisoformat(r['updated_at'])).total_seconds() < 90:
            continue
        tag = r['display_title'].split()[-1]
        label = 'retry-' + sha256(tag.encode()).hexdigest()
        if any(a['name'] == label and not a['expired'] for a in artifacts(label)):
            ids.append(int(r['id']))
    return ids


def api(path, *args):
    return subprocess.check_output(['gh', 'api', f'repos/{REPO}/actions/{path}', *args], timeout=40)


def pending():
    runs = json.loads(api('runs?per_page=100&branch=main'))['workflow_runs']
    def artifacts(label):
        return json.loads(api('artifacts?name=' + label))['artifacts']
    return missing(runs, artifacts, datetime.now(timezone.utc))


if __name__ == '__main__':
    for rid in pending():
        api('workflows/astra-retry.yml/dispatches', '--method', 'POST', '-f', 'ref=main',
            '-f', 'inputs[kind]=resume', '-f', 'inputs[probe]=false', '-f', f'inputs[completed_run]={rid}')
        print('Requested callback for', rid)

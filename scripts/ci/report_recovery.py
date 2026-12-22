"""Evidence for one recovery session. Only fixed action codes reach the orchestrator."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from hashlib import sha256
from io import BytesIO
import json
import re
import subprocess
import sys
import time
from zipfile import ZipFile, BadZipFile

from scripts.ci import retry_release
from scripts.prepub import submit

FOLDERS = {'us': 'posts', 'kr': 'kr/posts', 'us-news': 'news', 'kr-news': 'kr/news',
           'us-weekly': 'weekly', 'kr-weekly': 'kr/weekly', 'jp-weekly': 'japan/posts',
           'jp': 'japan/daily'}
GROUPS = {'us': ('us', 'us-news'), 'kr': ('kr', 'kr-news'), 'jp_daily': ('jp',),
          'weekly': ('us-weekly', 'kr-weekly'), 'japan': ('jp-weekly',)}
INPUTS = {'us': ('data/market_data.json', 'report_date'),
          'kr': ('kr/data/kr_market_data.json', 'report_date'),
          'jp': ('japan/data/daily/{}.json', 'session')}
LIMIT = 2_000_000


def parts(name):
    group, key = retry_release.target(name)
    if group not in GROUPS:
        raise ValueError('Unknown report lease')
    if '-W' in key:
        date.fromisocalendar(int(key[:4]), int(key[-2:]), 5)
    else:
        date.fromisoformat(key)
    return GROUPS[group], key


def missing(name, present):
    kinds, key = parts(name)
    absent = [k for k in kinds if f'{FOLDERS[k]}/{key}.html' not in present]
    # The brief must exist before deciding whether the news article is required.
    return absent[:1] if kinds[0] in ('us', 'kr') else absent


def workflow(kind):
    return 'jp-native.yml' if kind == 'jp' else 'codex-report-replay.yml'


def latest(rows, kind, key):
    prefix = ('US daily' if kind == 'us' else 'Weekly '+kind if kind.endswith('-weekly')
              else 'Report '+kind)
    title = (rf'Japan native jpd-{key}-[0-9]+-[0-9]+' if kind == 'jp'
             else rf'{prefix} {key} [0-9a-f]{{32}}')
    matches = [r for r in rows if r.get('path') == '.github/workflows/'+workflow(kind)
               and r.get('event') == 'workflow_dispatch' and r.get('head_branch') == 'main'
               and re.fullmatch(title, r.get('display_title', ''))]
    return max(matches, key=lambda r: r['id'], default=None)


def classify(data, kind, key):
    """Read two small JSON members, never extract or reproduce model text."""
    if not 0 < len(data) <= LIMIT:
        return 'REPRODUCE'
    try:
        with ZipFile(BytesIO(data)) as archive:
            def member(path):
                info = archive.getinfo(path)
                if info.file_size > 150_000 or archive.namelist().count(path) != 1:
                    raise ValueError('Unexpected evidence')
                return json.loads(archive.read(info))
            proof = member('replay.json')
            attempt = proof['attempt']
            if (proof['kind'] != kind or proof['key'] != key or proof['published'] is not False
                    or type(attempt) is not int or attempt not in (1, 2)):
                return 'REPRODUCE'
            review = member(f'attempt-{attempt}/review.json')
            if review['verdict'] == 'changes_required':
                findings = ' '.join(review['findings']).lower()
                if re.search(r'quote|attribut|no support|unsupported|not supported|인용|출처|근거', findings):
                    return 'SOURCE'
                return 'REVISE'
    except (BadZipFile, ValueError, KeyError, TypeError, RuntimeError, OSError):
        pass
    return 'REPRODUCE'


def budget(seconds, deadline):
    if deadline is None:
        return seconds
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError('Recovery diagnosis deadline')
    return min(seconds, left)


def api(path, deadline):
    result, _ = submit._api('GET', path, subprocess.run, timeout=budget(8, deadline))
    if result is None:
        raise OSError('History unavailable')
    return result


def private_replay(run, deadline):
    artifacts = api(f'actions/runs/{run}/artifacts', deadline)['artifacts']
    bundles = [a for a in artifacts if a['name'] == 'private-replay' and not a['expired']
               and 0 < a['size_in_bytes'] <= LIMIT]
    if len(bundles) == 1:
        aid = int(bundles[0]['id'])
        data = subprocess.run(['gh', 'api', f'repos/{submit.RUNNER_REPO}/actions/artifacts/{aid}/zip'],
                              capture_output=True, timeout=budget(23, deadline), check=True).stdout
        return data


def previous_failure(kind, key, current):
    deadline = time.monotonic() + 35
    path = f'actions/workflows/{workflow(kind)}/runs?branch=main&event=workflow_dispatch&per_page=100'
    rows = api(path, deadline)['workflow_runs']
    row = latest([r for r in rows if r['id'] < current], kind, key)
    if row and row['conclusion'] == 'failure' and row['run_attempt'] == 1:
        return private_replay(row['id'], deadline)


def history(kind, key, deadline=None):
    runs = api(f'actions/workflows/{workflow(kind)}/runs?branch=main&event=workflow_dispatch&per_page=100', deadline)
    row = latest(runs['workflow_runs'], kind, key)
    if not row or row['status'] != 'completed':
        return 'REPRODUCE'
    if row['conclusion'] == 'success':
        return 'HANDOFF'
    run = int(row['id'])
    if kind != 'jp':
        data = private_replay(run, deadline)
        if data:
            return classify(data, kind, key)
    jobs = api(f'actions/runs/{run}/jobs', deadline)['jobs']
    failed = {s['name'] for job in jobs for s in job['steps'] if s['conclusion'] == 'failure'}
    if failed & {'Check the frozen daily research packet', 'Validate frozen replay inputs',
                 'Validate immutable inputs', 'Verify request and fetch frozen data'}:
        return 'REFREEZE'
    if failed & {'Package private candidate', 'Package the approved files'}:
        return 'HANDOFF'
    return 'REPRODUCE'


def diagnose(kind, key, read, deadline=None):
    if kind in INPUTS:
        path, field = INPUTS[kind]
        try:
            data = json.loads(read(path.format(key)))
            if data[field] != key or data['complete'] is not True:
                return 'COLLECT'
        except (TypeError, KeyError, ValueError):
            return 'COLLECT'
    try:
        return history(kind, key, deadline)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return 'REPRODUCE'


def outputs(kind, key):
    if kind in ('us', 'kr'):
        return ({'data/macro.json', f'assets/yield_curve_{key}.png'} if kind == 'us'
                else {'kr/data/kr_stance.json'}) | {f'research/{kind}/ledger.jsonl'}
    if kind in ('us-news', 'kr-news'):
        return {('kr/' if kind == 'kr-news' else '') + f'data/news/{key}.json'}
    if kind == 'jp-weekly':
        return {f'japan/data/{key}.json', f'japan/data/{key}.news.json'}
    return {'data/period_scorecard.json', 'data/history/period_scorecard.jsonl',
            f'recap_{kind[:2]}.json', (f'data/weekly_ext/{key}.insight.json' if kind == 'us-weekly'
                                      else f'kr/data/weekly/{key}.json')}


def check(name, changed, present, read):
    """Additional recovery-only restriction. The normal market gates still run."""
    kinds, key = parts(name)
    if 'jp' in kinds:
        raise ValueError('Use the native paired publisher')
    allowed = {'sitemap.xml'}
    published = []
    for kind in missing(name, present):
        folder = FOLDERS[kind]
        post, index = f'{folder}/{key}.html', folder+'.json'
        if post not in changed:
            continue
        day = date.fromisocalendar(int(key[:4]), int(key[-2:]), 5).isoformat() if '-W' in key else key
        record = f'reviews/prepublish/{kind}/{day}.json'
        if not {record, index} <= changed:
            raise ValueError('Missing review or archive')
        review = json.loads(read(record))
        if (review.get('section') != kind or review.get('date') != day or review.get('state') != 'reviewed'
                or review.get('facts_done') is not True or review.get('final_sha256') != sha256(read(post)).hexdigest()):
            raise ValueError('No matching final review')
        rows = json.loads(read(index))
        if sum(key in (row.get('key'), row.get('date')) for row in rows) != 1:
            raise ValueError('Missing or duplicate archive entry')
        allowed.update({post, record, index} | outputs(kind, key))
        if kind in ('us', 'kr', 'us-news'):
            evidence = f'verification/{kind}/{day}.json'
            if evidence not in changed:
                raise ValueError('Missing verification')
            checks = json.loads(read(evidence))
            if (checks.get('market') != kind or checks.get('date') != day
                    or checks.get('post', {}).get('path') != post
                    or checks['post'].get('sha256') != review['final_sha256']
                    or checks.get('summary', {}).get('verified') is not True
                    or checks['summary'].get('publish_ok') is not True):
                raise ValueError('No matching verification')
            allowed.add(evidence)
        if kind in ('us', 'kr'):
            allowed.update(path for path in changed
                           if re.fullmatch(rf'research/{kind}/evidence/[a-f0-9]{{64}}', path))
        published.append(kind)
    if not published or changed - allowed:
        raise ValueError('Unexpected recovery paths or previously published post')
    return published


def git(*args):
    return subprocess.run(['git', *args], check=True, capture_output=True,
                          timeout=90 if args[0] == 'push' else 20).stdout


def inspect(name, rev):
    parent = git('rev-parse', rev+'^').decode().strip()
    if git('rev-list', '--parents', '-1', rev).decode().split()[1:] != [parent]:
        raise ValueError('Expected one publication commit')
    changes = git('diff', '--no-renames', '--raw', '-z', parent, rev).decode().rstrip('\0').split('\0')
    if len(changes) % 2 or any(row.split()[1] != '100644' for row in changes[::2]):
        raise ValueError('Unexpected deletion or file mode')
    changed = set(changes[1::2])
    _, key = parts(name)
    paths = [f'{folder}/{key}.html' for folder in FOLDERS.values()]
    present = set(git('ls-tree', '--name-only', '-r', parent, '--', *paths).decode().splitlines())
    return check(name, changed, present, lambda p: git('show', rev+':'+p))


def require_owner(name):
    owner = retry_release.lease_file(name)
    tip, slots = retry_release.tips(name)
    marker = owner.with_suffix('.repair')
    if (not marker.is_file() or not owner.is_file() or not retry_release.exhausted(slots)
            or marker.read_text().strip() != slots['repair'] or owner.read_text().strip() != tip):
        raise ValueError('Lost recovery lease')


def publish(name, rev, kinds):
    require_owner(name)
    try:
        git('push', 'origin', rev+':refs/heads/main')
    except (subprocess.SubprocessError, OSError):
        # The remote may have accepted the commit. Check once without resending it.
        pass
    git('fetch', '-q', 'origin', 'main')
    git('merge-base', '--is-ancestor', rev, 'origin/main')
    _, key = parts(name)
    paths = []
    for k in kinds:
        day = date.fromisocalendar(int(key[:4]), int(key[-2:]), 5).isoformat() if '-W' in key else key
        paths.extend([f'{FOLDERS[k]}/{key}.html', FOLDERS[k]+'.json',
                      f'reviews/prepublish/{k}/{day}.json'])
    git('diff', '--quiet', rev, 'origin/main', '--', *paths)
    print('repair: confirmed', *kinds)


def main(action, name):
    deadline = time.monotonic()+50
    kinds, key = parts(name)
    git('fetch', '-q', 'origin', 'main')
    pin = git('rev-parse', 'origin/main').decode().strip()
    if action in ('check', 'publish'):
        rev = git('rev-parse', 'HEAD').decode().strip()
        if git('rev-parse', rev+'^').decode().strip() != pin:
            raise ValueError('Publication base moved. Recheck the remote before publishing.')
        verified = inspect(name, rev)
        print('repair: checked', *verified)
        if action == 'publish':
            publish(name, rev, verified)
        return
    if action != 'diagnose':
        raise ValueError('Unknown recovery task')
    paths = [f'{FOLDERS[k]}/{key}.html' for k in kinds]
    present = set(git('ls-tree', '--name-only', '-r', pin, '--', *paths).decode().splitlines())
    def read(path):
        if git('ls-tree', '--name-only', '-r', pin, '--', path):
            return git('show', pin+':'+path)
        return None
    todo = missing(name, present)
    if not todo:
        print('repair: DONE')
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = {k: pool.submit(diagnose, k, key, read, deadline) for k in todo}
        for kind, job in jobs.items():
            print('repair:', kind, key, job.result())


if __name__ == '__main__':
    main(*sys.argv[1:])

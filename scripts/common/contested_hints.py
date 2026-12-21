"""Request optional JEV hints for public titles from distinct source groups."""
import json
import re
import secrets
import subprocess
import time
from itertools import combinations

REPO = "repos/fdo2a/review-runner/actions"
FLOW = REPO + "/workflows/jev-headlines.yml"


def api(path, payload=None, *, timeout):
    args = ["/opt/homebrew/bin/gh", "api", path]
    if payload is not None:
        args += ["--input", "-"]
    p = subprocess.run(args, input=json.dumps(payload) if payload is not None else None,
                       capture_output=True, text=True, timeout=timeout, check=True)
    return json.loads(p.stdout or "{}")


def dispatch(pairs, request=api, timeout=150):
    nonce = secrets.token_hex(16)
    end = time.monotonic() + timeout

    def send(path, payload=None):
        remaining = end - time.monotonic()
        if remaining <= 0:
            raise TimeoutError()
        result = request(path, payload, timeout=min(12, remaining))
        if time.monotonic() >= end:
            raise TimeoutError()
        return result

    send(FLOW + "/dispatches", {"ref": "main", "inputs": {
        "nonce": nonce, "pairs": json.dumps(pairs, ensure_ascii=False)}})
    while time.monotonic() < end:
        time.sleep(max(0, min(5, end - time.monotonic())))
        runs = send(FLOW + "/runs?branch=main&event=workflow_dispatch&per_page=30")
        found = [r for r in runs["workflow_runs"] if r["display_title"] == "jev-" + nonce]
        if not found:
            continue
        if len(found) != 1 or found[0]["run_attempt"] != 1:
            raise ValueError("ambiguous check")
        run = found[0]
        if run["status"] != "completed":
            continue
        if run["conclusion"] != "success":
            raise ValueError("failed check")
        jobs = send(REPO + f"/runs/{int(run['id'])}/attempts/1/jobs")["jobs"]
        flags, = [j["name"][6:] for j in jobs if j["name"].startswith("flags-")
                  and j["conclusion"] == "success"]
        if not re.fullmatch("[01]{%d}" % len(pairs), flags):
            raise ValueError("invalid hints")
        return flags
    raise TimeoutError()


def hints(articles, diag, ask=dispatch):
    pairs, seen = [], set()
    for a, b in combinations(articles, 2):
        origins = frozenset((a['origin_group'], b['origin_group']))
        titles = [(x.get('title') or '').strip()[:300] for x in (a, b)]
        if (len(origins) != 2 or origins in seen or titles[0] == titles[1]
                or any(t in ('', '(제목 없음)') for t in titles)):
            continue
        seen.add(origins)
        pairs.append((titles, [a['article_id'], b['article_id']]))
        if len(pairs) == 6:
            break
    if not pairs:
        return []
    try:
        flags = ask([p[0] for p in pairs])
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, TimeoutError):
        diag['jev'] = {'status': 'unavailable'}
        return []
    result = [p[1] for p, bit in zip(pairs, flags) if bit == '1']
    diag['jev'] = {'status': 'ok', 'checked': len(pairs), 'opposed': len(result)}
    return result

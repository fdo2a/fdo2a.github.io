"""Receive a private weekly candidate under the existing weekly lease. Never push a post."""
import argparse
from base64 import b64decode
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
from urllib.parse import urlencode
from zipfile import BadZipFile, ZipFile

from scripts.ci import news_snapshot as ns, report_handoff as H
from scripts.ci.codex_report_replay import report_path, unpack
from scripts.ci import weekly_snapshot as weekly
from tempfile import TemporaryDirectory
from datetime import date
from scripts.ci.report_handoff import Hold
from scripts.prepub import submit

ROOT = Path(__file__).resolve().parents[2]
FLOW = "codex-report-replay.yml"
REPORT_AUTHOR = "0cb8dde23dffe408afbda028a4ea80c13132987e"
AUTHOR = "0cb8dde23dffe408afbda028a4ea80c13132987e"
JAPAN_AUTHOR = "0cb8dde23dffe408afbda028a4ea80c13132987e"
WORKER_FILES = {
    ".github/workflows/codex-report-replay.yml": "18df7acde60c217d47443d34c34ebfc36c1b134a",
    "bin/weekly_delivery.py": "86618793cb5bf07192d2f8e6bc9be8dd0434281a",
    ".github/workflows/review.yml": "7e47f79013eb41676349d677c10b746c26735e20",
    "bin/assemble.py": "5cc97e4543f8d2dd72946df7cd16998810d84e78",
    "bin/run_review.py": "de36de4a49cf575f36bd9370e9c656def677afc2",
}
CONFIG = ROOT / "config/weekly_roles.json"


def api(path, body=None):
    result, error = submit._api("POST" if body else "GET", path, subprocess.run, body=body)
    if result is None:
        raise Hold(f"Could not confirm private handoff: {error[:100]}")
    return result


def worker_version(ref="main", *, expected=WORKER_FILES):
    # The private main branch advances whenever it receives a review result.
    commit = api(f"commits/{ref}")
    tree = api("git/trees/" + commit["commit"]["tree"]["sha"] + "?recursive=1")
    files = {f["path"]: f["sha"] for f in tree["tree"] if f["type"] == "blob"}
    if tree["truncated"] or not all(files.get(name) == oid for name, oid in expected.items()):
        raise Hold("Unrecognized private workflow or verifier")
    return commit["sha"]


def author_for(kind):
    if kind == "jp-weekly":
        return JAPAN_AUTHOR
    if kind == "kr-weekly":
        return AUTHOR
    if kind == "us-weekly":
        return "0cb8dde23dffe408afbda028a4ea80c13132987e"
    if kind == "kr-news":
        return "0cb8dde23dffe408afbda028a4ea80c13132987e"
    if kind in ("kr", "us-news"):
        return REPORT_AUTHOR
    raise Hold("No regular author for this kind")


def title(request):
    if not re.fullmatch("[0-9a-f]{32}", request["delivery"]):
        raise Hold("Invalid delivery ID")
    if request["kind"] == "us":
        return f'US daily {request["key"]} {request["delivery"]}'
    if request["kind"] in ("kr", "us-news", "kr-news"):
        return f'Report {request["kind"]} {request["key"]} {request["delivery"]}'
    return f'Weekly {request["kind"]} {request["key"]} {request["delivery"]}'


def match(runs, request):
    rows = [r for r in runs if r.get("display_title") == title(request)]
    if not rows:
        return None
    row = rows[0]
    if (len(rows) != 1 or row["head_branch"] != "main" or row["run_attempt"] != 1
            or row["path"] != f".github/workflows/{FLOW}" or row["event"] != "workflow_dispatch"
            or row["head_sha"] != request["workflow"] or row["created_at"] < request["since"]):
        raise Hold("Duplicate, stale or unrecognized job")
    if row["status"] == "completed":
        H.confirm_job(rows, title(request), request["workflow"], row["id"], 1)
    return row


def lookup(request):
    query = urlencode(dict(branch="main", event="workflow_dispatch", per_page=100,
                           created=">=" + request["since"]))
    result = api(f"actions/workflows/{FLOW}/runs?{query}")
    if result["total_count"] != len(result["workflow_runs"]):
        raise Hold("Incomplete job listing")
    return match(result["workflow_runs"], request)


def unpack_result(data, digest, request, *, mode=weekly.MODE, author=None):
    if author is None:
        author = author_for(request["kind"])
    if not 0 < len(data) <= 1_000_000 or sha256(data).hexdigest() != digest:
        raise Hold("Private candidate archive mismatch")
    try:
        with ZipFile(BytesIO(data)) as archive:
            if any(not 0 < x.file_size <= 5_000_000 for x in archive.infolist()):
                raise Hold("Invalid file size")
            proof = json.loads(archive.read("replay.json"))
            if (proof["kind"] != request["kind"] or proof["key"] != request["key"]
                    or proof["mode"] != mode or proof["published"] is not False
                    or proof["input_commit"] != request["pin"] or proof["harness_commit"] != author):
                raise Hold("Different private submission")
            n = proof["attempt"]
            if type(n) is not int or n not in (1, 2):
                raise Hold("Invalid author attempt")
            expected = ["replay.json", "delivery.txt"] + [f"attempt-{i}/{file}"
                        for i in range(1, n+1) for file in ("draft.html", "review.json", "checks.log")]
            if sorted(expected) != sorted(archive.namelist()):
                raise Hold("Unexpected private handoff contents")
            files = {name: archive.read(name) for name in expected}
            if files["delivery.txt"] != request["delivery"].encode():
                raise Hold("Wrong private request")
            return files
    except (KeyError, BadZipFile, TypeError, ValueError) as exc:
        raise Hold("Invalid delivery archive") from exc


def receive(job, request, *, unpacker=unpack_result):
    daily = request["kind"] == "us"
    series = "daily" if daily else "weekly"
    label = "Deliver private US daily" if daily else "Deliver private weekly"
    if request["kind"] in ("kr", "us-news", "kr-news"):
        series, label = "report", "Deliver private report"
    run = job["id"]
    jobs = api(f"actions/runs/{run}/attempts/1/jobs")["jobs"]
    digests = [m[1] for j in jobs if j["name"] == label and j["conclusion"] == "success"
               for step in j["steps"] if step["conclusion"] == "success"
               and (m := re.fullmatch(r"Store " + series + r" ZIP ([0-9a-f]{64})", step["name"]))]
    if len(digests) != 1:
        raise Hold("Missing independent result digest")
    response = api(f"contents/result.zip?ref={series}-result-{run}-1")
    if response.get("encoding") != "base64" or not 0 < response["size"] <= 1_000_000:
        raise Hold("Invalid result metadata")
    blob = b64decode("".join(response["content"].split()), validate=True)
    if len(blob) != response["size"]:
        raise Hold("Truncated archive")
    files = unpacker(blob, digests[0], request)
    again = lookup(request)
    if not again or again["id"] != run or again["status"] != "completed":
        raise Hold("Run changed during delivery")
    return files


def git(*args):
    return ns._git(ROOT, *args).decode().strip()


def enabled(kind):
    return kind in weekly.KINDS and json.loads(CONFIG.read_bytes()).get(kind) is True


class LostLease(Hold):
    """No market can publish until a new run owns the weekly lock."""


def renew(key, kind=None):
    prefix = "japan-" if kind == "jp-weekly" else "weekly-"
    try:
        subprocess.run(["bash", "scripts/ci/run_lock.sh", "renew", prefix + key],
                       cwd=ROOT, check=True, timeout=120)
    except (subprocess.SubprocessError, OSError) as exc:
        raise LostLease("Cannot confirm the weekly lock") from exc


def remote_head():
    subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=ROOT, check=True, timeout=120)
    return git("rev-parse", "origin/main")


def japan_compatible(pin, remote):
    from scripts.ci import us_daily_delivery
    return us_daily_delivery.compatible({"pin": pin}, remote, japan_weekly=True)


def publication_base(request, parent):
    pin = request["pin"]
    if parent != pin and (request["kind"] != "jp-weekly" or not japan_compatible(pin, parent)):
        raise Hold("Unexpected publication base")
    return parent


def current(request, parent=None):
    kind, key, pin = (request[k] for k in ("kind", "key", "pin"))
    renew(key, kind)
    base = publication_base(request, parent or pin)
    if remote_head() != base or git("ls-tree", "--name-only", base, "--", report_path(kind, key)):
        raise Hold("Remote changed or post already exists")


def start(folder, kind, key):
    pin = git("rev-parse", "HEAD")
    request = dict(pin=pin, kind=kind, key=key, delivery=secrets.token_hex(16),
                   workflow=worker_version(), deadline=time.time()+3600,
                   since=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    current(request)
    folder.mkdir(mode=0o700)
    (folder / "request.json").write_text(json.dumps(request))
    api(f"actions/workflows/{FLOW}/dispatches", dict(ref="main", inputs=dict(
        kind=kind, key=key, commit=pin, delivery_id=request["delivery"])))
    from scripts.prepub.retry_channel import suspend
    suspend(folder)


def japan_index(key, title, rows):
    from scripts.common.datelabel import range_ko
    if not title.strip() or any(row["key"] == key for row in rows):
        raise Hold("Empty Japan headline or duplicate week")
    start = date.fromisoformat(key + "-1").isoformat()
    end = date.fromisoformat(key + "-5").isoformat()
    item = dict(key=key, title="일본 시장 주간 — " + title, headline=title,
                start_date=start, end_date=end, label=range_ko(start, end))
    return (json.dumps([item, *rows], ensure_ascii=False, indent=2) + "\n").encode()


def restore_weekly_inputs(tree, pin, inputs):
    """A detached retry starts in a fresh clone, without the generated recap and scores."""
    pending = {}
    for name in ("recap_us.json", "data/period_scorecard.json", "data/history/period_scorecard.jsonl"):
        path = ROOT / name
        data = (tree / name).read_bytes()
        if (sha256(data).hexdigest() != inputs[name] or path.resolve() != path
                or not path.is_file() or path.stat().st_nlink != 1):
            raise Hold("Unsafe weekly workspace")
        current = path.read_bytes()
        if current == data:
            continue
        if current != ns._git(ROOT, "show", f"{pin}:{name}"):
            raise Hold("Weekly workspace changed")
        pending[path] = (current, data)
    for path, (current, data) in pending.items():
        with TemporaryDirectory(dir=path.parent) as folder:
            staged = Path(folder) / "input"
            staged.write_bytes(data)
            if path.resolve() != path or path.stat().st_nlink != 1 or path.read_bytes() != current:
                raise Hold("Weekly workspace changed")
            staged.replace(path)


def candidate(request, files, resume=False):
    pin, kind, key = (request[name] for name in ("pin", "kind", "key"))
    proof = json.loads(files["replay.json"])
    n = proof["attempt"]
    first = files["attempt-1/draft.html"]
    html = H.verify_weekly_trial(ROOT, kind, key, pin, author_for(kind), proof, first,
                                 files[f"attempt-{n}/draft.html"], files[f"attempt-{n}/review.json"],
                                 files["attempt-1/review.json"])
    outputs = {"draft.html": html, "first.html": first, "as_of.txt": proof["as_of"].encode()}
    inputs = dict(proof["inputs"])
    if kind == "jp-weekly":
        rows = json.loads(ns._git(ROOT, "show", f"{pin}:japan/posts.json"))
        title = json.loads(proof["writer"]["meta.json"])["title"].strip()
        outputs["posts.json"] = japan_index(key, title, rows)
    if kind in ("jp-weekly", "us-weekly"):
        with TemporaryDirectory() as tmp:
            tree = Path(tmp)
            unpack(ROOT, pin, tree)
            weekly.restore_close(ROOT, pin, tree, kind, key)
            weekly.verify(tree, kind, key, proof["as_of"], proof, html)
            if kind == "jp-weekly":
                # The public diag command starts its calendar on Friday. Use the
                # independently rebuilt calendar at the frozen publication time.
                diag = f"japan/data/{key}.json"
                outputs["diagnostic.json"] = (tree / diag).read_bytes()
                if sha256(outputs["diagnostic.json"]).hexdigest() != inputs[diag]:
                    raise Hold("Japan diagnostic changed during reconstruction")
            else:
                diag = f"data/weekly_ext/{key}.insight.json"
                outputs["insight.json"] = (tree / diag).read_bytes()
                inputs[diag] = sha256(outputs["insight.json"]).hexdigest()
                if resume:
                    current(request)
                    if time.time() >= request["deadline"]:
                        raise Hold("Late weekly result")
                    restore_weekly_inputs(tree, pin, inputs)
    return outputs, inputs


def confirm_bytes(request, outputs, inputs, action):
    kind, key = request["kind"], request["key"]
    for name, digest in inputs.items():
        if action == "finish" and kind == "jp-weekly" and name == f"japan/data/{key}.json":
            if sha256(outputs["diagnostic.json"]).hexdigest() != digest:
                raise Hold("Japan calendar differs from the reviewed diagnostic")
            continue
        if action == "finish" and name.endswith(".insight.json"):
            continue
        if sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise Hold("Weekly workspace changed")
    if action == "finish":
        return
    ref = "" if action == "staged" else "HEAD"
    parent = publication_base(request, git("rev-parse", "HEAD" if not ref else "HEAD^"))
    for name, digest in inputs.items():
        if sha256(ns._git(ROOT, "show", f"{ref}:{name}")).hexdigest() != digest:
            raise Hold("Mismatched staged evidence")
    post = ns._git(ROOT, "show", f"{ref}:{report_path(kind, key)}")
    day = date.fromisoformat(key + "-5").isoformat()
    record_path = f"reviews/prepublish/{kind}/{day}.json"
    record = json.loads(ns._git(ROOT, "show", f"{ref}:{record_path}"))
    if kind == "jp-weekly":
        if action == "committed" and git("show", "-s", "--format=%P", "HEAD") != parent:
            raise Hold("Japan weekly publication must have exactly one parent")
        if ns._git(ROOT, "show", f"{ref}:japan/posts.json") != outputs["posts.json"]:
            raise Hold("Japan weekly index changed")
        evidence = {f"japan/data/{key}.json", f"japan/data/{key}.news.json"}
        expected = {report_path(kind, key), "japan/posts.json", record_path, *evidence}
        target = "--cached" if action == "staged" else "HEAD"
        diff = git("diff", "--raw", "--no-renames", parent, target, "--")
        modes = {path: meta.split()[1] for meta, path in
                 (line.split("\t", 1) for line in diff.splitlines())}
        if not evidence.issubset(inputs) or modes != dict.fromkeys(expected, "100644"):
            raise Hold("Unexpected Japan weekly publication files")
    if (post != outputs["draft.html"] or record.get("final_sha256") != sha256(post).hexdigest()
            or record.get("state") != "reviewed" or record.get("facts_done") is not True
            or record.get("reviewer") != "codex"
            or record.get("review_model") != "gpt-6.3-astra" or record.get("author") != "codex"
            or record.get("section") != kind or record.get("date") != day):
        raise Hold("Publication differs from approved weekly submission")


def finish(folder, kind, key, action):
    req = json.loads((folder / "request.json").read_bytes())
    if (req["key"] != key or req["kind"] != kind or not all(
            re.fullmatch("[0-9a-f]{40}", req[k]) for k in ("pin", "workflow"))):
        raise Hold("Changed weekly request")
    parent = git("rev-parse", "HEAD^" if action == "committed" else "HEAD") if kind == "jp-weekly" else req["pin"]
    current(req, parent)
    # A later byte check may follow the other market and the independent review.
    deadline = req["deadline"] if action == "finish" else req["deadline"] + 7200
    end = min(time.time() + 360, deadline)
    while time.time() < end:
        job = lookup(req)
        if job and job["status"] == "completed":
            worker_version(req["workflow"])
            resume = (kind == "us-weekly" and action == "finish" and os.getenv("REPORT_RETRY_DETACH") == "1"
                      and bool(os.getenv("REPORT_RETRY_CHANNEL")))
            outputs, inputs = candidate(req, receive(job, req), resume)
            confirm_bytes(req, outputs, inputs, action)
            current(req, parent)
            if time.time() >= deadline:
                raise Hold("Late weekly result")
            for name, data in outputs.items():
                path = folder / name
                if path.is_symlink():
                    raise Hold("Unexpected output link")
                if action == "finish" and not path.exists():
                    with path.open("xb") as out:
                        out.write(data)
                if path.read_bytes() != data:
                    raise Hold("Changed candidate")
            print("Weekly candidate verified")
            return 0
        if action != "finish":
            raise Hold("Missing weekly approval")
        time.sleep(20)
    if action != "finish" or time.time() >= deadline:
        raise Hold("Weekly worker timed out")
    return 11


def command():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "finish", "staged", "committed"))
    parser.add_argument("kind", choices=weekly.KINDS)
    parser.add_argument("key")
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    report_path(args.kind, args.key)
    if not enabled(args.kind):
        raise Hold("Market not enabled for weekly delivery")
    if args.action == "start":
        start(args.folder, args.kind, args.key)
        return 0
    return finish(args.folder, args.kind, args.key, args.action)


def main():
    try:
        return command()
    except LostLease as exc:
        print(str(exc), file=sys.stderr)
        return 12
    except Hold as exc:
        print(str(exc), file=sys.stderr)
        return 10


if __name__ == "__main__":
    raise SystemExit(main())

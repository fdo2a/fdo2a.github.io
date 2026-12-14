"""Receive a Codex KR news candidate under the existing daily lease. Never push a post."""
import argparse
from base64 import b64decode
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import secrets
import subprocess
import time
from urllib.parse import urlencode
from zipfile import BadZipFile, ZipFile

from scripts.ci import news_snapshot as ns, report_handoff as H
from scripts.ci.codex_report_replay import correction_evidence, report_path
from scripts.ci.report_handoff import Hold
from scripts.prepub import submit

ROOT = Path(__file__).resolve().parents[2]
FLOW = "codex-report-replay.yml"
AUTHOR = "1c19a26abaf1764752eb6706a6a3f0722faabae4"
WORKER_FILES = {
    ".github/workflows/codex-report-replay.yml": "13408b44b8b5fc4d9ca3c2bea9861d73ec192238",
    "bin/news_delivery.py": "fb5f2551d36a6525c0746b4d0e3e7a1044b217b0",
    ".github/workflows/claude-prepub-review.yml": "473b1bd9525ceb5cfa00e911bc774e6e979b988b",
    "bin/run_claude_review.py": "3797f2259959e817a77aba729bdda8fbee512e7c",
    "bin/assemble.py": "5cc97e4543f8d2dd72946df7cd16998810d84e78",
    "bin/run_review.py": "c59cd6da815b618a05ef0b8dbdf7fa11020de453",
}
KIND = "kr-news"


def api(path, body=None):
    result, error = submit._api("POST" if body else "GET", path, subprocess.run, body=body)
    if result is None:
        raise Hold(f"Could not confirm private handoff: {error[:100]}")
    return result


def worker_version(ref="main"):
    # The private main branch advances whenever it receives a review result.
    commit = api(f"commits/{ref}")
    tree = api("git/trees/" + commit["commit"]["tree"]["sha"] + "?recursive=1")
    files = {f["path"]: f["sha"] for f in tree["tree"] if f["type"] == "blob"}
    if tree["truncated"] or not all(files.get(name) == oid for name, oid in WORKER_FILES.items()):
        raise Hold("Unrecognized private workflow or verifier")
    return commit["sha"]


def title(request):
    if not re.fullmatch("[0-9a-f]{32}", request["delivery"]):
        raise Hold("Invalid delivery ID")
    return f'KR news {request["day"]} {request["delivery"]}'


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


def unpack_result(data, digest, request):
    if not 0 < len(data) <= 1_000_000 or sha256(data).hexdigest() != digest:
        raise Hold("Private candidate archive mismatch")
    try:
        with ZipFile(BytesIO(data)) as archive:
            if any(not 0 < x.file_size <= 5_000_000 for x in archive.infolist()):
                raise Hold("Invalid file size")
            n = json.loads(archive.read("replay.json"))["attempt"]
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


def receive(job, request):
    run = job["id"]
    jobs = api(f"actions/runs/{run}/attempts/1/jobs")["jobs"]
    digests = [m[1] for j in jobs if j["name"] == "Deliver private news" and j["conclusion"] == "success"
               for step in j["steps"] if step["conclusion"] == "success"
               and (m := re.fullmatch(r"Store news ZIP ([0-9a-f]{64})", step["name"]))]
    if len(digests) != 1:
        raise Hold("Missing independent result digest")
    response = api(f"contents/result.zip?ref=news-result-{run}-1")
    if response.get("encoding") != "base64" or not 0 < response["size"] <= 1_000_000:
        raise Hold("Invalid result metadata")
    blob = b64decode("".join(response["content"].split()), validate=True)
    if len(blob) != response["size"]:
        raise Hold("Truncated archive")
    files = unpack_result(blob, digests[0], request)
    again = lookup(request)
    if not again or again["id"] != run or again["status"] != "completed":
        raise Hold("Run changed during delivery")
    return files


def current(day, pin):
    report_path(KIND, day)
    subprocess.run(["bash", "scripts/ci/run_lock.sh", "renew", "kr-" + day],
                   cwd=ROOT, check=True, timeout=120)
    subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=ROOT, check=True, timeout=120)
    head = ns._git(ROOT, "rev-parse", "origin/main").decode().strip()
    if pin is None:
        pin = ns._git(ROOT, "log", "-1", "--diff-filter=A", "--format=%H", head, "--",
                      report_path("kr", day)).decode().strip()
    ns.select_brief(ROOT, KIND, day, pin, ref=head)
    initial = ns.snapshot(ROOT, pin, KIND, day)
    if ns.snapshot(ROOT, head, KIND, day, allow_retry=True) != initial:
        raise Hold("Remote publication or frozen inputs changed")
    return pin


def candidate(request, files, root):
    pin, day = request["pin"], request["day"]
    proof = json.loads(files["replay.json"])
    n = proof["attempt"]
    first = files["attempt-1/draft.html"]
    prior = files["attempt-1/review.json"]
    draft = H.verify_news_trial(root, "origin/main", KIND, day, pin, AUTHOR, proof, first,
                                files[f"attempt-{n}/draft.html"], files[f"attempt-{n}/review.json"],
                                prior, first_log=files["attempt-1/checks.log"])
    original = ns._git(root, "cat-file", "blob", f"{pin}:kr/data/news/{day}.json")
    fixes, news = b"", original
    if "correction" in proof:
        news, fixes, _ = correction_evidence(original, prior, proof["correction"]["rows"], first, draft)
    return {"draft.html": draft, "news_fixes.json": fixes, f"original/news/{day}.json": original,
            f"derived/news/{day}.json": news}


def check_outputs(outputs, directory):
    for name, data in outputs.items():
        path = directory / name
        if path.resolve() != directory.resolve() / name or path.read_bytes() != data:
            raise Hold("Candidate changed after delivery")


def start(folder, day):
    if ns._git(ROOT, "rev-parse", "--is-shallow-repository").strip() == b"true":
        subprocess.run(["git", "fetch", "-q", "--unshallow", "origin", "main"], cwd=ROOT,
                       check=True, timeout=180)
    pin = current(day, None)
    worker = worker_version()
    folder.mkdir(mode=0o700)
    request = dict(pin=pin, day=day, workflow=worker, delivery=secrets.token_hex(16),
                   since=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), deadline=time.time()+3600)
    (folder / "request.json").write_text(json.dumps(request))
    api(f"actions/workflows/{FLOW}/dispatches", dict(ref="main", inputs=dict(
        kind=KIND, key=day, commit=pin, delivery_id=request["delivery"])))


def finish(folder, day, verify):
    request = json.loads((folder / "request.json").read_bytes())
    if request["day"] != day or not re.fullmatch("[a-f0-9]{40}", request["workflow"]):
        raise Hold("Changed request")
    current(day, request["pin"])
    end = min(time.time() + 360, request["deadline"]) if not verify else time.time() + 1
    while time.time() < end:
        job = lookup(request)
        if job and job["status"] == "completed":
            worker_version(request["workflow"])
            outputs = candidate(request, receive(job, request), ROOT)
            current(day, request["pin"])
            if verify:
                check_outputs(outputs, folder)
            else:
                for name, data in outputs.items():
                    path = folder / name
                    if path.resolve() != folder.resolve() / name:
                        raise Hold("Unexpected candidate path")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if not path.is_file():
                        with path.open("xb") as out:
                            out.write(data)
                check_outputs(outputs, folder)
            print("KR news candidate verified")
            return 0
        if verify:
            raise Hold("No successful worker")
        time.sleep(20)
    if time.time() >= request["deadline"] or verify:
        raise Hold("News worker timed out")
    return 11


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "finish", "verify"))
    parser.add_argument("day")
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    report_path(KIND, args.day)
    if args.action == "start":
        start(args.folder, args.day)
        return 0
    return finish(args.folder, args.day, args.action == "verify")


if __name__ == "__main__":
    raise SystemExit(main())

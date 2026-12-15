"""Receive an unpublished US brief under the original cloud routine's lock. Never publish."""
import argparse
import json
import re
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.ci import report_handoff as H, us_daily_snapshot as daily, weekly_delivery as wire
from scripts.ci.codex_report_replay import report_path, unpack
from scripts.ci.news_snapshot import _git
from scripts.ci.report_handoff import Hold
from scripts.prepub import submit

ROOT = Path(__file__).resolve().parents[2]
AUTHOR = "7b744ddab94a5639ee8d21b00085c587def4d4a8"
WORKER_FILES = {
    **wire.WORKER_FILES,
    ".github/workflows/codex-report-replay.yml": "7a233bf4b63438f5b29faff34a7f7737fc1db76f",
    "bin/weekly_delivery.py": "e1428a9ac91d4249f127744f8d9af7964be285fe",
}
LOCK_KEY = Path("/tmp/us-lock-key")
CONFIG = ROOT / "config/us_daily_roles.json"


def digest(raw):
    return sha256(raw).hexdigest()


def unpack_result(raw, checksum, request):
    if request["kind"] != "us":
        raise Hold("Unexpected market")
    files = wire.unpack_result(raw, checksum, request, mode=daily.MODE, author=AUTHOR)
    if json.loads(files["replay.json"])["inputs"]["research_sha256"] != request["research"]:
        raise Hold("Unrecognized research packet")
    return files


def candidate(req, files, raw):
    """Re-read the collected data and all research rather than trusting author files."""
    day, pin = req["key"], req["pin"]
    proof = json.loads(files["replay.json"])
    first = files["attempt-1/draft.html"]
    n = proof["attempt"]
    if (req["kind"] != "us" or proof.get("mode") != daily.MODE or proof.get("published") is not False
            or digest(raw) != req["research"] or type(n) is not int or n not in (1, 2)):
        raise Hold("Historical or unrelated US submission")
    review = files[f"attempt-{n}/review.json"]
    draft = files[f"attempt-{n}/draft.html"]
    H.verify_trial("us", day, pin, AUTHOR, proof, first, draft, review, source=ROOT,
                   daily_input=(raw, req["research"], proof["inputs"]))
    outputs = {"draft.html": draft, "first.html": first}
    attempts = [proof]
    if n == 2:
        prev = proof["first_attempt"]
        initial = files["attempt-1/review.json"]
        verdict = json.loads(initial)["verdict"]
        if (prev["review"] != verdict or prev["review_sha256"] != digest(initial)
                or verdict not in ("changes_required", "approved")
                or (verdict == "approved" and not any(prev["checks"].values()))
                or prev["draft_sha256"] != digest(first) or prev["attempt"] != 1
                or any(prev[name] != proof[name] for name in (
                    "first_sha256", "inputs", "kind", "key", "input_commit", "gate_commit",
                    "harness_commit", "author", "reviewer", "mode", "published"))):
            raise Hold("Missing first review or unrequested revision")
        attempts.insert(0, prev)
    elif "first_attempt" in proof:
        raise Hold("Unexpected earlier review")
    for item in attempts:
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            for name, text in item["writer"].items():
                if name not in ("macro_next.json", "removed.json") or not isinstance(text, str):
                    raise Hold("Unexpected daily output")
                (folder / name).write_bytes(text.encode())
            actual = daily.writer_files(folder, day, proof["inputs"]["cycle"],
                                        draft if item is proof else first)
            if actual != item["writer"]:
                raise Hold("Inconsistent writer result")
    packet = json.loads(raw)
    rev = daily.revision(packet)
    if rev:
        original = rev["files"]["first.html"].encode()
        if (digest(original) != proof["inputs"]["first_ever_sha256"]
                or rev["run"] != proof["inputs"]["revision_of"]
                or draft == rev["files"]["draft.html"].encode()):
            raise Hold("Inconsistent original submission or uncorrected draft")
        outputs["first.html"] = original
    outputs["review-notes.md"] = (packet["notes"] + "\n\nSTEP 1 research ledger (source material):\n"
                                  + packet["delta"] + "\nCodex proposed macro book (review target):\n"
                                  + proof["writer"]["macro_next.json"]).encode()
    outputs.update({name: text.encode() for name, text in proof["writer"].items()})
    expected = {report_path("us", day): digest(draft), "data/macro.json": digest(outputs["macro_next.json"]),
                daily.LEDGER: proof["inputs"]["ledger_sha256"],
                f"assets/yield_curve_{day}.png": digest(_git(ROOT, "show", f"{pin}:data/yield_curve.png"))}
    # prepare() already checked the SHA-256 content address of every file.
    for name in packet["evidence"]:
        expected[f"research/us/evidence/{name}"] = name
    return outputs, expected


def confirm(day, expected, read):
    for name, value in expected.items():
        if digest(read(name)) != value:
            raise Hold("The staged report or its inputs changed")
    post = report_path("us", day)
    rec = json.loads(read(f"reviews/prepublish/us/{day}.json"))
    checks = json.loads(read(f"verification/us/{day}.json"))
    if (rec.get("section") != "us" or rec.get("date") != day or rec.get("author") != "codex"
            or rec.get("reviewer") != "claude" or rec.get("facts_done") is not True
            or rec.get("state") != "reviewed" or rec.get("final_sha256") != expected[post]
            or checks["market"] != "us" or checks["date"] != day or checks["post"]["path"] != post
            or checks["post"]["sha256"] != expected[post] or checks["summary"]["verified"] is not True
            or checks["summary"]["publish_ok"] is not True):
        raise Hold("Missing US approval or verification record")


def current(req):
    try:
        key = LOCK_KEY.read_text().strip()
    except OSError as exc:
        raise wire.LostLease("Missing original US lock") from exc
    if key != req["lock"] or key != "us-" + req["key"]:
        raise wire.LostLease("The US lock changed")
    try:
        subprocess.run(["bash", "scripts/ci/run_lock.sh", "renew", key], cwd=ROOT,
                       timeout=120, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise wire.LostLease("Cannot confirm US lock") from exc
    if wire.remote_head() != req["pin"]:
        raise Hold("New remote revision. Recheck collection and publication before retrying")


def correction(parent, box, day, pin, raw):
    req = json.loads((parent / "request.json").read_bytes())
    if (day != req["key"] or req["pin"] != pin or req["kind"] != "us"
            or raw != (parent / "input.json").read_bytes() or "revision" in json.loads(raw)
            or time.time() > req["deadline"] + 7200):
        raise Hold("Stale or repeated correction")
    current(req)
    job = wire.lookup(req)
    if not job or job["status"] != "completed":
        raise Hold("Missing private approval")
    wire.worker_version(req["workflow"], expected=WORKER_FILES)
    files = wire.receive(job, req, unpacker=unpack_result)
    outputs, _ = candidate(req, files, raw)
    status = json.loads((box / "status.json").read_bytes())
    result = json.loads((box / "result.json").read_bytes())
    if ((box / "original.html").read_bytes() != outputs["draft.html"]
            or result["review"] != (box / "review.md").read_text()
            or not (box / "split.json").is_file()):
        raise Hold("Supplementary review is not for this submission")
    revised = daily.revise(raw, outputs, status, result, (box / "facts.md").read_text(),
                           job["id"], (box / "bundle/manifest.json").read_bytes())
    try:
        (parent / "correction-requested").touch(exist_ok=False)
    except FileExistsError as exc:
        raise Hold("Already requested a correction") from exc
    return revised


def start(folder, day, cycle, notes, parent=None, review=None):
    pin = wire.git("rev-parse", "HEAD")
    req = dict(pin=pin, kind="us", key=day, delivery=secrets.token_hex(16),
               lock="us-" + day, workflow=wire.worker_version(expected=WORKER_FILES))
    current(req)
    raw = daily.build(ROOT, pin, day, cycle, notes.read_text(encoding="utf-8"))
    if bool(parent) != bool(review):
        raise Hold("Missing parent or review")
    if parent:
        raw = correction(parent, review, day, pin, raw)
    req["research"] = digest(raw)
    with TemporaryDirectory() as tmp:
        tree = Path(tmp)
        unpack(ROOT, pin, tree)
        daily.prepare(tree, raw, req["research"], pin, day)
    folder.mkdir(mode=0o700)
    path = folder / "input.json"
    path.write_bytes(raw)
    submit.upload({"input.json": str(path)}, "us-input-" + req["delivery"], "Private US research")
    current(req)
    req.update(deadline=time.time()+3600, since=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    (folder / "request.json").write_text(json.dumps(req))
    wire.api(f"actions/workflows/{wire.FLOW}/dispatches", dict(ref="main", inputs=dict(
        kind="us", key=day, commit=pin, delivery_id=req["delivery"], research_sha256=req["research"])))
    (folder / "submitted").touch()


def finish(folder, day, action):
    req = json.loads((folder / "request.json").read_bytes())
    if (req["kind"] != "us" or req["key"] != day or not all(
            re.fullmatch("[a-f0-9]{40}", req[k]) for k in ("workflow", "pin"))):
        raise Hold("Invalid daily request")
    current(req)
    deadline = req["deadline"] + (0 if action == "finish" else 7200)
    end = min(deadline, time.time()+360)
    while time.time() < end:
        job = wire.lookup(req)
        if not job and not (folder / "submitted").exists() and time.time() > req["deadline"] - 3480:
            raise Hold("Could not establish dispatch after two minutes")
        if job and job["status"] == "completed":
            wire.worker_version(req["workflow"], expected=WORKER_FILES)
            files = wire.receive(job, req, unpacker=unpack_result)
            outputs, expected = candidate(req, files, (folder / "input.json").read_bytes())
            for name, data in outputs.items():
                path = folder/name
                if action == "finish" and not path.exists():
                    with path.open("xb") as f:
                        f.write(data)
                if path.is_symlink() or path.read_bytes() != data:
                    raise Hold("Changed US candidate")
            if action != "finish":
                ref = "" if action == "staged" else "HEAD"
                if wire.git("rev-parse", "HEAD" if not ref else "HEAD^") != req["pin"]:
                    raise Hold("Changed publication base")
                confirm(day, expected, lambda path: _git(ROOT, "show", f"{ref}:{path}"))
            current(req)
            if time.time() >= deadline:
                raise Hold("Expired US approval")
            return 0
        if action != "finish":
            raise Hold("Approval no longer available")
        time.sleep(20)
    if time.time() >= deadline:
        raise Hold("US author timed out")
    return 11


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "finish", "staged", "committed"))
    parser.add_argument("day")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--notes", type=Path)
    parser.add_argument("--cycle")
    parser.add_argument("--parent", type=Path)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    try:
        report_path("us", args.day)
        if json.loads(CONFIG.read_bytes()).get("us") is not True:
            raise Hold("US daily handoff is not enabled")
        if args.action == "start":
            if not args.cycle or not args.notes:
                raise Hold("Missing STEP 1 inputs")
            start(args.folder, args.day, args.cycle, args.notes, args.parent, args.review)
            return 0
        return finish(args.folder, args.day, args.action)
    except wire.LostLease as exc:
        print(str(exc), file=sys.stderr)
        return 12
    except Hold as exc:
        print(str(exc), file=sys.stderr)
        return 10


if __name__ == "__main__":
    raise SystemExit(main())

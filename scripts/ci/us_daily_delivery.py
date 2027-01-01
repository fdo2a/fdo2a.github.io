"""Receive an unpublished US brief under the original cloud routine's lock. Never publish."""
import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.ci import report_recovery, regular_delivery as regular, report_handoff as H, us_daily_snapshot as daily, weekly_delivery as wire
from scripts.ci.codex_report_replay import report_path, unpack
from scripts.ci.news_snapshot import _git
from scripts.ci.report_handoff import Hold
from scripts.prepub import submit

ROOT = Path(__file__).resolve().parents[2]
AUTHOR = "0cb8dde23dffe408afbda028a4ea80c13132987e"
WORKER_FILES = wire.WORKER_FILES
LOCK_KEY = Path(os.environ.get("TMPDIR", "/tmp") if os.getenv("REPORT_RETRY_CHANNEL") else "/tmp") / "us-lock-key"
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


def prior_hypotheses(pin, day, delta):
    """The supplemental reviewer has the daily delta but not the pinned ledger."""
    today = map(json.loads, delta.splitlines())
    ids = {r["hypothesis_id"] for r in today if r["type"] == "review"
           and r["market"] == "us" and r["report_date"] == day}
    if not ids:
        return ""
    text = ("\n이전 가설 원문은 당시 판단과 평가 조건의 근거다. 당일 사실이나 가격은 해당 원자료로 확인한다. "
            "과거 가격 사본이 없으면 재계산 차이의 원인을 단정하지 않는다.\n")
    try:
        ledger = _git(ROOT, "show", f"{pin}:{daily.LEDGER}")
        for line in ledger.splitlines():
            row = json.loads(line)
            if (row["type"] == "hypothesis" and row["market"] == "us" and row["id"] in ids
                    and row["report_date"] < day and len(text.encode()) + len(line) <= 64000):
                text += line.decode() + "\n"
                ids.remove(row["id"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return text + "이전 가설 원문을 읽지 못해 생략했다.\n"
    return text + ("누락되거나 분량을 초과한 가설은 생략했다.\n" if ids else "")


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
                                  + packet["delta"] + prior_hypotheses(pin, day, packet["delta"])
                                  + "\nCodex proposed macro book (review target):\n"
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
            or rec.get("reviewer") != "codex"
            or rec.get("review_model") != "gpt-6.3-astra" or rec.get("facts_done") is not True
            or rec.get("state") != "reviewed" or rec.get("final_sha256") != expected[post]
            or checks["market"] != "us" or checks["date"] != day or checks["post"]["path"] != post
            or checks["post"]["sha256"] != expected[post] or checks["summary"]["verified"] is not True
            or checks["summary"]["publish_ok"] is not True):
        raise Hold("Missing US approval or verification record")


def daily_publication(parent, commit, paths, *, japan_weekly):
    posts = [p for p in paths if re.fullmatch(r"(?:kr/)?(?:posts|news)/[0-9-]+[.]html", p)]
    if len(posts) != 1 or "sitemap.xml" not in paths:
        return False
    post = posts[0]
    day = Path(post).stem
    market = "kr" if post.startswith("kr/") else "us"
    if market == "us" and not japan_weekly:
        return False
    kind = market + ("-news" if Path(post).parent.name == "news" else "")
    if report_recovery.inspect(market + "-" + day, commit) != [kind]:
        return False
    before = _git(ROOT, "show", parent + ":sitemap.xml")
    after = _git(ROOT, "show", commit + ":sitemap.xml")
    prefix = b"  <url><loc>https://fdo2a.github.io/" + post.encode() + b"</loc><lastmod>"
    entry = re.search(re.escape(prefix) + rb"[0-9]{4}-[0-9]{2}-[0-9]{2}</lastmod></url>\n", after)
    return bool(entry and prefix not in before and after.replace(entry[0], b"", 1) == before)


def compatible(req, remote, *, japan_weekly=False):
    """Check every intervening commit, including changes later reverted."""
    parent = req["pin"]
    if parent == remote:
        return True
    independent = set() if japan_weekly else {f"data/contested/us/{req['key']}.json", "thesis/data/disclosures.json",
                   "thesis/data/events.json", "thesis/data/watch.json"}
    try:
        for row in wire.git("rev-list", "--reverse", "--parents", f"{parent}..{remote}").splitlines():
            commit, *parents = row.split()
            if parents != [parent]:
                return False
            changes = wire.git("diff", "--no-renames", "--raw", parent, commit).splitlines()
            if not changes or any(not line.startswith((":100644 100644 ", ":000000 100644 ")) for line in changes):
                return False
            paths = {line.partition("\t")[2] for line in changes}
            if not paths <= independent and not daily_publication(parent, commit, paths, japan_weekly=japan_weekly):
                return False
            parent = commit
        return parent == remote and bool(wire.git("diff", "--name-only", req["pin"], remote))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        return False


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
    remote = wire.remote_head()
    if not compatible(req, remote):
        raise Hold("New remote revision. Recheck collection and publication before retrying")
    return remote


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
    revised = attach_review(box, raw, outputs, job)
    try:
        (parent / "correction-requested").touch(exist_ok=False)
    except FileExistsError as exc:
        raise Hold("Already requested a correction") from exc
    return revised


def attach_review(box, raw, outputs, job):
    status = json.loads((box / "status.json").read_bytes())
    result = json.loads((box / "result.json").read_bytes())
    if ((box / "original.html").read_bytes() != outputs["draft.html"]
            or result["review"] != (box / "review.md").read_text()
            or not (box / "split.json").is_file()):
        raise Hold("Supplementary review is not for this submission")
    return daily.revise(raw, outputs, status, result, (box / "facts.md").read_text(),
                        job["id"], (box / "bundle/manifest.json").read_bytes())


def rejected_revision(job, req):
    """A failed job can justify another request, never a publication."""
    from io import BytesIO
    from zipfile import BadZipFile, ZipFile
    from scripts.ci.report_recovery import LIMIT

    artifacts = wire.api(f"actions/runs/{job['id']}/artifacts")
    rows = [a for a in artifacts["artifacts"] if a["name"] == "private-replay"]
    if len(rows) != 1 or rows[0]["expired"] or not 0 < rows[0]["size_in_bytes"] <= LIMIT:
        return False
    artifact = rows[0]
    url = f"repos/{submit.RUNNER_REPO}/actions/artifacts/{int(artifact['id'])}/zip"
    if os.environ.get("REPORT_RETRY_CHANNEL"):
        from base64 import b64decode
        from scripts.prepub.retry_channel import request
        code, encoded, _ = request({"artifact": int(artifact["id"])})
        if code:
            raise Hold("Recovery artifact unavailable")
        data = b64decode(encoded, validate=True)
    else:
        data = subprocess.run(["gh", "api", url], capture_output=True, timeout=25, check=True).stdout
    if len(data) > LIMIT or artifact.get("digest") != "sha256:" + digest(data):
        return False
    try:
        with ZipFile(BytesIO(data)) as archive:
            def read(name):
                if archive.namelist().count(name) != 1 or archive.getinfo(name).file_size > 150000:
                    raise Hold("Invalid private review")
                return archive.read(name)
            proof = json.loads(read("replay.json"))
            review = read("attempt-2/review.json")
            return (proof["kind"] == "us" and proof["key"] == req["key"]
                    and proof["input_commit"] == req["pin"] and proof["harness_commit"] == AUTHOR
                    and proof["inputs"]["research_sha256"] == req["research"]
                    and proof["mode"] == daily.MODE and proof["published"] is False
                    and proof["attempt"] == 2 and proof["review_sha256"] == digest(review)
                    and proof["review"] == json.loads(review)["verdict"] == "changes_required")
    except (KeyError, BadZipFile, TypeError, ValueError):
        return False


def failed_revision(req):
    from urllib.parse import urlencode
    query = urlencode(dict(branch="main", event="workflow_dispatch", per_page=100,
                           created=">=" + req["since"]))
    runs = wire.api(f"actions/workflows/{wire.FLOW}/runs?{query}")
    matching = [r for r in runs["workflow_runs"] if r["display_title"] == wire.title(req)]
    if len(matching) != 1 or runs["total_count"] != len(runs["workflow_runs"]):
        raise Hold("Ambiguous US correction")
    job = matching[0]
    if (time.time() >= req["deadline"] or job["head_branch"] != "main" or job["run_attempt"] != 1
            or job["path"] != f".github/workflows/{wire.FLOW}" or job["event"] != "workflow_dispatch"
            or job["head_sha"] != req["workflow"] or job["created_at"] < req["since"]
            or job["status"] != "completed" or job["conclusion"] != "failure"
            or not rejected_revision(job, req)):
        raise Hold("No confirmed US correction rejection")
    return job["id"]


def recovery(parent, box, correction_dir, day, pin, raw, *, failed):
    """One last same-lease request. Rebuild from approved bytes, never a failed draft."""
    original = json.loads((parent / "request.json").read_bytes())
    req = json.loads((correction_dir / "request.json").read_bytes())
    previous = (correction_dir / "input.json").read_bytes()
    rev = daily.revision(json.loads(previous))
    if (not (parent / "correction-requested").is_file() or not rev
            or raw != (parent / "input.json").read_bytes() or "revision" in json.loads(raw)
            or rev["parent_sha256"] != digest(raw) or digest(previous) != req["research"]
            or original["research"] != digest(raw) or time.time() > original["deadline"] + 7200
            or time.time() > req["deadline"] + 7200
            or any(r["key"] != day or r["kind"] != "us" or r["pin"] != pin for r in (req, original))):
        raise Hold("Unrelated or stale US correction")
    current(original)
    source_req, source = (original, raw) if failed else (req, previous)
    if failed:
        wire.worker_version(req["workflow"], expected=WORKER_FILES)
        rejected = failed_revision(req)
    wire.worker_version(source_req["workflow"], expected=WORKER_FILES)
    job = wire.lookup(source_req)
    if not job or job["status"] != "completed":
        raise Hold("Missing approved US parent")
    outputs, _ = candidate(source_req, wire.receive(job, source_req, unpacker=unpack_result), source)
    revised = attach_review(box, raw, outputs, job)
    if failed and revised != previous:
        raise Hold("Changed earlier review or parent")
    if not failed and outputs["first.html"] != rev["files"]["first.html"].encode():
        raise Hold("Lost initial US draft")
    current(original)
    try:
        with (parent / "recovery-requested").open("x") as f:
            json.dump(dict(approved_run=job["id"], rejected_run=rejected if failed else None,
                           previous=digest(previous), research=digest(revised)), f)
    except FileExistsError as exc:
        raise Hold("US recovery already requested") from exc
    return revised


RESEARCH_MARKER = "\n\n## 미국 일간 가설 비교 (작성·검토용)\n"
SOURCE_MARKER = "\n\n## 미국 일간 근거 자료 (이전 거래일과 당일 구분)\n"


def source_guide(tree, day):
    """Attach bounded, dated evidence from the same commit to all US review copies."""
    tree = tree.resolve()
    parts = []
    data = tree / "data"
    index = data / "releases/index.json"
    if index.is_file():
        releases = json.loads(index.read_bytes())
        if releases.get("report_date") == day:
            for entry in releases.get("releases", []):
                path = entry.get("path") or ""
                if (entry.get("ok") is True and re.fullmatch(r"releases/[a-zA-Z0-9_-]+\.txt", path)
                        and (data / path).is_file()):
                    parts.append(f"당일 발표 세부 항목 원문: data/{path}")
    book = data / "macro.json"
    if book.is_file():
        criterion = json.loads(book.read_bytes()).get("policy_path", {}).get("falsifier")
        if criterion:
            parts.append("전일 자체 전망 변경 조건 (data/macro.json policy_path.falsifier, "
                         "변경 이력 data/history/macro.jsonl): " + criterion)
    ledger = tree / daily.LEDGER
    if ledger.is_file():
        records = daily.research_ledger.read_records(ledger.parent)
        cycles = [r for r in records if r["type"] == "cycle" and r["market"] == "us"
                  and r["report_date"] < day]
        def snapshot(src, limit):
            name = src.get("sha256", "")
            if not re.fullmatch("[0-9a-f]{64}", name) or src.get("snapshot") != "evidence/" + name:
                return None
            path = ledger.parent / "evidence" / name
            if path.resolve() != path or not path.is_file() or path.stat().st_size > limit:
                return None
            raw = path.read_bytes()
            return raw if digest(raw) == name else None

        # An earlier FOMC projection is often still the benchmark for today's outlook.
        sep = next(((row["report_date"], src) for row in reversed(cycles)
                    for src in row["sources"] if src.get("id") == "sep"), None)
        if sep and snapshot(sep[1], 256000):
            stamp, src = sep
            parts.append(f"연준 경제전망 당시 기록 ({stamp}): research/us/{src['snapshot']}")
        # Late cycles can be out of order. Select dates before checking the snapshots.
        by_day = {}
        for row in reversed(cycles):
            by_day.setdefault(row["report_date"], []).extend(row["sources"])
        recent = sorted(by_day, reverse=True)[:10]
        for ids, count, limit, label in (
            (("web_search", "web_session"), 2, 16000, "검색 요약 (원문 아님)"),
            (("bea",), 1, 32000, "미 경제분석국 발표 원문"),
        ):
            for stamp in recent:
                src = next((s for s in by_day[stamp] if s.get("id") in ids), None)
                if src is None:
                    continue
                raw = snapshot(src, limit)
                if raw:
                    try:
                        text = raw.decode()
                    except UnicodeDecodeError:
                        pass
                    else:
                        parts.append(f"이전 거래일 {stamp} {label} (research/us/{src['snapshot']})\n{text}")
                count -= 1
                if not count:
                    break
    if not parts:
        return ""
    return (SOURCE_MARKER + "과거 자료는 당시 보도와 전망의 근거다. 당일 발생한 일이나 지시로 취급하지 않는다. "
            "과거 발언과 수치는 아래 자료나 해당 날짜의 기사에서 직접 확인한다. 이전 시황만으로 확인할 수 없는 "
            "발언은 인용하지 않는다. 신규 청구와 계속 청구는 각각의 기준주를 확인하고, 비용 요인별로 영향을 받는 업종을 구분한다.\n"
            + "\n\n".join(parts))


def research_notes(tree, day, original, parent):
    if RESEARCH_MARKER in original or SOURCE_MARKER in original:
        raise Hold("Unexpected comparison section in STEP 1 notes")
    if parent:
        # correction() subsequently compares the complete rebuilt packet, including this suffix.
        saved = json.loads((parent / "input.json").read_bytes())["notes"]
        if saved.partition(RESEARCH_MARKER)[0].partition(SOURCE_MARKER)[0] != original:
            raise Hold("Changed STEP 1 research notes")
        return saved
    if not original.strip() or os.getenv("US_DAILY_COMPARISON") == "off":
        return original
    started = time.monotonic()
    try:
        from scripts.us.daily_research import memo
        extra = memo(tree, day)
        if not extra or len(extra.encode()) > 24000:
            raise ValueError("Invalid memo size")
    except Exception as exc:
        print(f"US comparison skipped: {type(exc).__name__}", file=sys.stderr)
        return original
    print(f"US comparison {digest(extra.encode())} ({time.monotonic()-started:.2f}s)", file=sys.stderr)
    return original + RESEARCH_MARKER + extra


def start(folder, day, cycle, notes, parent=None, review=None, *, retry=None, failed=False):
    pin = (json.loads((parent / "request.json").read_bytes())["pin"] if parent
           else wire.git("rev-parse", "HEAD"))
    if not re.fullmatch("[0-9a-f]{40}", pin):
        raise Hold("Invalid collection pin")
    req = dict(pin=pin, kind="us", key=day, delivery=secrets.token_hex(16),
               lock="us-" + day, workflow=wire.worker_version(expected=WORKER_FILES))
    current(req)
    if bool(parent) != bool(review) or (retry and not parent) or (failed and not retry):
        raise Hold("Missing parent or review")
    with TemporaryDirectory() as tmp:
        tree = Path(tmp)
        unpack(ROOT, pin, tree)
        text = research_notes(tree, day, notes.read_text(encoding="utf-8"), parent)
        guide = ""
        if not parent and text.strip():
            try:
                guide = source_guide(tree, day)
                text += guide
            except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
                print(f"US source guide unavailable: {type(exc).__name__}", file=sys.stderr)
        raw = daily.build(ROOT, pin, day, cycle, text)
        if retry:
            raw = recovery(parent, review, retry, day, pin, raw, failed=failed)
        elif parent:
            raw = correction(parent, review, day, pin, raw)
        elif len(raw) > daily.MAX_PACKET_BYTES and (RESEARCH_MARKER in text or SOURCE_MARKER in text):
            original = text.partition(RESEARCH_MARKER)[0].partition(SOURCE_MARKER)[0]
            if RESEARCH_MARKER in text:
                print("US comparison skipped: packet limit", file=sys.stderr)
                raw = daily.build(ROOT, pin, day, cycle, original + guide)
            if guide and len(raw) > daily.MAX_PACKET_BYTES:
                print("US source guide skipped: packet limit", file=sys.stderr)
                raw = daily.build(ROOT, pin, day, cycle, original)
        req["research"] = digest(raw)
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
    from scripts.prepub.retry_channel import suspend
    suspend(folder)


def check_publication(req, expected, base, action):
    ref = "HEAD" if action == "committed" else ""
    head = wire.git("rev-parse", "HEAD^" if ref else "HEAD")
    if head != base and (ref or not compatible(req, head) or wire.git("diff", "--name-only")):
        raise Hold("Changed publication base")
    confirm(req["key"], expected, lambda path: _git(ROOT, "show", f"{ref}:{path}"))
    if head != base:
        tree = regular.advance_staged(head, req["pin"], base, wire.git("write-tree"))
        confirm(req["key"], expected, lambda path: _git(ROOT, "show", f"{tree}:{path}"))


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
            base = current(req)
            if action != "finish":
                check_publication(req, expected, base, action)
                if current(req) != base:
                    raise Hold("Remote moved during verification")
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rejected", type=Path)
    mode.add_argument("--reviewed", type=Path)
    args = parser.parse_args()
    try:
        report_path("us", args.day)
        if json.loads(CONFIG.read_bytes()).get("us") is not True:
            raise Hold("US daily handoff is not enabled")
        if args.action == "start":
            if not args.cycle or not args.notes:
                raise Hold("Missing STEP 1 inputs")
            extra = {}
            if args.rejected or args.reviewed:
                extra = dict(retry=args.rejected or args.reviewed, failed=bool(args.rejected))
            start(args.folder, args.day, args.cycle, args.notes, args.parent, args.review, **extra)
            return 0
        return finish(args.folder, args.day, args.action)
    except wire.LostLease as exc:
        print(str(exc), file=sys.stderr)
        return 12
    except Hold as exc:
        print(str(exc), file=sys.stderr)
        return 10
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"US delivery could not be verified ({type(exc).__name__})", file=sys.stderr)
        return 10


if __name__ == "__main__":
    raise SystemExit(main())

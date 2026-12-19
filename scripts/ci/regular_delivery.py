"""Receive Korean daily and both independent news posts. Never publish here."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
import time

from scripts.ci import news_snapshot as news, report_handoff as handoff
from scripts.ci import us_daily_snapshot as daily, weekly_delivery as wire
from scripts.ci.codex_report_replay import correction_evidence, report_path, unpack
from scripts.ci.report_handoff import Hold
from scripts.prepub import submit

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "config/regular_roles.json"
KINDS = ("kr", "us-news", "kr-news")


def enabled(kind):
    return kind in KINDS and json.loads(CONFIG.read_bytes()).get(kind) is True


def digest(data):
    return sha256(data).hexdigest()


def lock_file(market):
    return Path(f"/tmp/{market}-lock-key")


def compatible(kind, pin, remote):
    """Only linear changes outside the requested report inputs may intervene."""
    if kind not in KINDS:
        return False
    allowed = [":(exclude)japan/data/**"]
    if kind == "kr":
        # The separate news article owns these records, never the Korean close.
        allowed.append(":(exclude,glob)data/contested/kr/[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].json")
    if kind == "us-news":
        allowed.append(":(exclude)ja/**")
    return linear_changes(pin, remote, allowed)


def linear_changes(pin, remote, allowed):
    """Require each intervening commit to be a direct child with only allowed changes."""
    parent = pin
    for row in wire.git("rev-list", "--reverse", "--parents", f"{pin}..{remote}").splitlines():
        commit, *parents = row.split()
        if parents != [parent] or wire.git("diff", "--no-renames", "--name-only",
                                           parent, commit, "--", ".", *allowed):
            return False
        parent = commit
    return parent == remote


def fast_forward(head, pin, remote):
    if (wire.git("merge-base", pin, head) != pin or wire.git("merge-base", head, remote) != head
            or wire.git("rev-parse", "HEAD") != head):
        raise Hold("Unexpected local base")
    try:
        wire.git("merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore", remote)
    except subprocess.CalledProcessError as exc:
        raise Hold("Cannot safely fast-forward") from exc
    if wire.git("rev-parse", "HEAD") != remote:
        raise Hold("Unexpected fast-forward result")


def advance(kind, pin, remote):
    head = wire.git("rev-parse", "HEAD")
    if head == remote:
        return
    allowed = [":(exclude)research/kr/**"] if kind == "kr" else []
    if (wire.git("diff", "--cached", "--name-only")
            or wire.git("diff", "--name-only", "--no-renames", "--", ".", *allowed)):
        raise Hold("Cannot fast-forward a modified checkout")
    fast_forward(head, pin, remote)
    if wire.git("diff", "--cached", "--name-only"):
        raise Hold("Unexpected staged files")


def current(req, *, before_copy=False):
    kind, day = req["kind"], req["key"]
    market = kind[:2]
    key = market + "-" + day
    try:
        if lock_file(market).read_text().strip() != key:
            raise wire.LostLease("Different market lock")
        subprocess.run(["bash", "scripts/ci/run_lock.sh", "renew", key], cwd=ROOT, timeout=120, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise wire.LostLease("Cannot confirm original lock") from exc
    remote = wire.remote_head()
    if remote != req["pin"]:
        if not compatible(kind, req["pin"], remote):
            raise Hold("Remote changed. Check for an existing publication")
        if before_copy:
            advance(kind, req["pin"], remote)
    return remote


def start(folder, kind, day, notes=None, cycle=None):
    pin = wire.git("rev-parse", "HEAD")
    if kind in ("us-news", "kr-news"):
        original = wire.git("log", "-1", "--diff-filter=A", "--format=%H", pin, "--", report_path(kind[:2], day))
        if not original or (original != pin and not compatible(kind, original, pin)):
            raise Hold("News must use the original daily publication")
        pin = original
    req = dict(kind=kind, key=day, pin=pin, delivery=secrets.token_hex(16), workflow=wire.worker_version())
    current(req)
    args = dict(kind=kind, key=day, commit=pin, delivery_id=req["delivery"])
    if kind == "kr":
        if not notes or not cycle:
            raise Hold("Missing Korean research")
        raw = daily.build(ROOT, pin, day, cycle, notes.read_text(encoding="utf-8"), market=kind)
        req["research"] = args["research_sha256"] = digest(raw)
        with TemporaryDirectory() as temp:
            unpack(ROOT, pin, Path(temp))
            daily.prepare(Path(temp), raw, digest(raw), pin, day, market=kind)
    else:
        if notes or cycle:
            raise Hold("Unexpected research packet")
        news.select_brief(ROOT, kind, day, pin)
        news.snapshot(ROOT, pin, kind, day)
    folder.mkdir(mode=0o700)
    if kind == "kr":
        path = folder / "input.json"
        path.write_bytes(raw)
        submit.upload({"input.json": str(path)}, "kr-input-" + req["delivery"], "Private Korean research")
    current(req)
    req.update(deadline=time.time()+3600, since=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    (folder/"request.json").write_text(json.dumps(req))
    wire.api(f"actions/workflows/{wire.FLOW}/dispatches", dict(ref="main", inputs=args))


def unpack_result(data, checksum, req):
    mode = "private_kr_daily_preflight" if req["kind"] == "kr" else "private_news_preflight"
    return wire.unpack_result(data, checksum, req, mode=mode, author=wire.author_for(req["kind"]))


def candidate(req, files, raw=None):
    kind, day, pin = req["kind"], req["key"], req["pin"]
    proof = json.loads(files["replay.json"])
    n = proof["attempt"]
    first = files["attempt-1/draft.html"]
    html = files[f"attempt-{n}/draft.html"]
    review = files[f"attempt-{n}/review.json"]
    prior = files["attempt-1/review.json"]
    args = kind, day, pin, wire.author_for(kind), proof, first, html, review
    outputs = {"draft.html": html, "first.html": first}
    expected = {report_path(kind, day): digest(html)}
    if n == 2:
        prev = proof["first_attempt"]
        if (prev["attempt"] != 1 or prev["draft_sha256"] != digest(first)
                or prev["review_sha256"] != digest(prior) or prev["review"] != json.loads(prior)["verdict"]
                or prev["review"] not in ("approved", "changes_required")
                or (prev["review"] == "approved" and not any(prev["checks"].values()))
                or any(prev[k] != proof[k] for k in ("kind", "key", "input_commit", "gate_commit", "mode",
                    "harness_commit", "author", "reviewer", "published", "inputs", "first_sha256"))):
            raise Hold("Unexpected first submission")
    elif n != 1 or "first_attempt" in proof:
        raise Hold("Unexpected attempt")
    if kind == "kr":
        if (not raw or digest(raw) != req["research"] or proof.get("published") is not False
                or proof.get("mode") != "private_kr_daily_preflight"):
            raise Hold("Missing Korean prepublication research")
        handoff.verify_trial(*args, source=ROOT, daily_input=(raw, req["research"], proof["inputs"]))
        packet = json.loads(raw)
        for receipt, draft in [(proof, html)] + ([(prev, first)] if n == 2 else []):
            with TemporaryDirectory() as tmp:
                for name, value in receipt["writer"].items():
                    if name not in ("kr_stance_next.json", "removed.json"):
                        raise Hold("Unexpected writer output")
                    (Path(tmp)/name).write_bytes(value.encode())
                if daily.writer_files(Path(tmp), day, packet["cycle"], draft, market="kr") != receipt["writer"]:
                    raise Hold("Writer output mismatch")
        outputs.update({name: text.encode() for name, text in proof["writer"].items()})
        outputs["review-notes.md"] = (packet["notes"] + "\n" + packet["delta"]).encode()
        expected["kr/data/kr_stance.json"] = digest(outputs["kr_stance_next.json"])
        expected["research/kr/ledger.jsonl"] = proof["inputs"]["ledger_sha256"]
        for name in packet["evidence"]:
            expected["research/kr/evidence/"+name] = name
    else:
        handoff.verify_news_trial(ROOT, "HEAD", *args, prior=prior, first_log=files["attempt-1/checks.log"])
        brief, record, path, telegram, contested, *_ = news._paths(kind, day)
        for name in (brief, record, path, telegram, contested):
            expected[name] = proof["inputs"][name]
        if "correction" in proof:
            original = news._git(ROOT, "show", f"{pin}:{path}")
            data, fixes, _ = correction_evidence(original, prior, proof["correction"]["rows"], first, html)
            outputs["corrected.json"], outputs["news_fixes.json"] = data, fixes
            expected[path] = digest(data)
    return outputs, expected


def scope(kind, day, expected, changed):
    post = report_path(kind, day)
    allowed = {post, post.rsplit("/", 1)[0] + ".json", "sitemap.xml",
               f"reviews/prepublish/{kind}/{day}.json"}
    if kind != "kr-news":
        allowed.add(f"verification/{kind}/{day}.json")
    if kind == "kr":
        allowed.update(expected)
    else:
        allowed.add(news._paths(kind, day)[2])
    if set(changed) - allowed:
        raise Hold("Unrelated changes in publication")


def confirm(kind, day, expected, read):
    post = report_path(kind, day)
    for name, value in expected.items():
        raw = read(name)
        if (None if raw is None else digest(raw)) != value:
            raise Hold("Approved publication or evidence changed")
    def record(folder):
        try:
            item = json.loads(read(f"{folder}/{kind}/{day}.json"))
        except (TypeError, ValueError) as exc:
            raise Hold("Missing or invalid publication record") from exc
        if not isinstance(item, dict):
            raise Hold("Invalid publication record")
        return item
    rec = record("reviews/prepublish")
    counts = [rec.get(key) for key in ("facts_applied", "facts_rejected", "accuracy_findings")]
    if (any(type(n) is not int or n < 0 for n in counts) or counts[0] or counts[1] < counts[2]
            or rec.get("date") != day or rec.get("section") != kind or rec.get("state") != "reviewed"
            or rec.get("author") != "codex" or rec.get("reviewer") != "claude"
            or rec.get("facts_done") is not True or rec.get("final_sha256") != expected[post]):
        raise Hold("Missing independent approval")
    if kind != "kr-news":
        checks = record("verification")
        if (checks.get("market") != kind or checks.get("date") != day or checks["post"]["path"] != post
                or checks["post"]["sha256"] != expected[post] or checks["summary"]["verified"] is not True
                or checks["summary"]["publish_ok"] is not True):
            raise Hold("Publication not verified")
        if kind == "kr":
            # A late collection may have arrived between recording and staging.
            name = news._paths("kr-news", day)[4]
            raw = read(name)
            try:
                hashes = {item["sha256"] for item in checks["inputs"]["files"]
                          if item["ref"] == "repo:" + name}
            except (KeyError, TypeError) as exc:
                raise Hold("Invalid Korean news input record") from exc
            if hashes != ({digest(raw)} if raw is not None else set()):
                raise Hold("Korean news input changed, repeat record and verify")


def inspect_tree(kind, day, expected, base, tree):
    changed = wire.git("diff", "--no-renames", "--name-only", base, tree).splitlines()
    scope(kind, day, expected, changed)

    def read(name):
        if not wire.git("ls-tree", "--name-only", tree, "--", name):
            return None
        return news._git(ROOT, "show", f"{tree}:{name}")
    confirm(kind, day, expected, read)


def check_publication(req, expected, base, action):
    kind, day = req["kind"], req["key"]
    if action == "committed":
        if wire.git("rev-parse", "HEAD^") != base:
            raise Hold("Changed publication base")
        inspect_tree(kind, day, expected, base, "HEAD")
        return
    head, tree = wire.git("rev-parse", "HEAD"), wire.git("write-tree")
    inspect_tree(kind, day, expected, head, tree)
    if head == base:
        return
    if not compatible(kind, req["pin"], base) or wire.git("diff", "--name-only"):
        raise Hold("Cannot move staged publication")

    updated = advance_staged(head, req["pin"], base, tree)
    inspect_tree(kind, day, expected, base, updated)


def advance_staged(head, pin, base, tree):
    # Compare paths, file modes and full blob IDs, including archive and sitemap.
    def changes(parent, snapshot):
        return news._git(ROOT, "diff", "--raw", "--no-abbrev", "--no-renames", "-z", parent, snapshot)
    before = changes(head, tree)
    fast_forward(head, pin, base)
    updated = wire.git("write-tree")
    if changes(base, updated) != before:
        raise Hold("Changed staged publication")
    return updated


def finish(folder, kind, day, action):
    req = json.loads((folder/"request.json").read_bytes())
    if req["kind"] != kind or req["key"] != day:
        raise Hold("Different request")
    current(req)
    deadline = req["deadline"] + (0 if action == "finish" else 7200)
    end = min(deadline, time.time()+360)
    while time.time() < end:
        job = wire.lookup(req)
        if job and job["status"] == "completed":
            wire.worker_version(req["workflow"])
            files = wire.receive(job, req, unpacker=unpack_result)
            raw = (folder/"input.json").read_bytes() if kind == "kr" else None
            outputs, expected = candidate(req, files, raw)
            base = current(req, before_copy=action == "finish")
            for name, data in outputs.items():
                path = folder / name
                if action == "finish" and not path.exists():
                    with path.open("xb") as f:
                        f.write(data)
                if path.is_symlink() or path.read_bytes() != data:
                    raise Hold("Changed approved file")
            if action != "finish":
                check_publication(req, expected, base, action)
            if current(req) != base:
                raise Hold("Remote moved during verification")
            if time.time() >= deadline:
                raise Hold("Expired approval")
            return 0
        if action != "finish":
            raise Hold("No completed approval")
        time.sleep(20)
    if action != "finish" or time.time() >= deadline:
        raise Hold("Expired request")
    return 11


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "finish", "staged", "committed"))
    parser.add_argument("kind", choices=KINDS)
    parser.add_argument("day")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--notes", type=Path)
    parser.add_argument("--cycle")
    a = parser.parse_args()
    try:
        report_path(a.kind, a.day)
        if not enabled(a.kind):
            raise Hold("Regular delivery is disabled")
        if a.action == "start":
            start(a.folder, a.kind, a.day, a.notes, a.cycle)
            return 0
        return finish(a.folder, a.kind, a.day, a.action)
    except wire.LostLease as exc:
        print(exc)
        return 12
    except Hold as exc:
        print(exc)
        return 10


if __name__ == "__main__":
    raise SystemExit(main())

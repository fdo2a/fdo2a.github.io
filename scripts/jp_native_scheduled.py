#!/usr/bin/env python3
"""Japan daily approvals and publication gates in the existing scheduler's run directory."""

import argparse
from base64 import b64decode, b64encode
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from scripts import jp_daily_gates as G, jp_native_daily as flow, publish_japan_daily as publish
from scripts.ci import jpd_clean_start
from scripts.japan import native_daily as N, native_dispatch, native_handoff as H, native_release as release
from scripts.prepub.submit import SubmitError

ROOT = Path(__file__).resolve().parent.parent
IDENTITY = ("schedule_run_id", "script_commit", "research_ledger_sha256")


def identity(request):
    return {key: request[key] for key in IDENTITY}


def revision_digest(run_dir, rec, previous):
    files = dict(rec["files"])
    if G.BOJ_COVERED in files:
        # covered.json embeds the commit even when only the code has changed.
        files[G.BOJ_COVERED] = json.loads((run_dir / "root" / G.BOJ_COVERED).read_bytes())["keys"]
    ledger = (run_dir / "root" / G.RESEARCH_LEDGER).read_bytes()
    return N.digest([rec["session"], files, rec["previous_daily"], previous, rec["research"], G.sha256(ledger)])


def revision_feedback(seed, run_dir, rec, previous):
    """Only editorial input. Neither worker evidence nor approvals come from this file."""
    fields = {"session", "files_sha256", "rejected_draft", "review_required_changes"}
    paired = isinstance(seed, dict) and seed.get("type") == "paired_draft"
    if paired:
        fields = {"session", "files_sha256", "type", "ja", "ko"}
    if (not isinstance(seed, dict) or set(seed) != fields or seed["session"] != rec["session"]
            or seed["files_sha256"] != revision_digest(run_dir, rec, previous)):
        raise N.Invalid("Revision does not match the frozen Japan inputs")
    allowed = set(N.BASE_FIELDS) | set(N.PARAGRAPHS["comment"]) | set(N.PARAGRAPHS["today"])
    if paired:
        ja, ko = seed["ja"], seed["ko"]
        allowed.update(("news_head", "news_body", "boj_change"))
        dynamic = r"hypothesis_[0-9]+|boj_(?:intro|idea|invalidation)_[0-9]+|boj_quote_[0-9]+_[ab]"
        if (not isinstance(ja, dict) or not isinstance(ko, dict) or ja.keys() != ko.keys()
                or not set(N.BASE_FIELDS + ("news_head", "news_body")) <= ja.keys()
                or any(not re.fullmatch(dynamic, k) for k in ja.keys() - allowed)
                or any(not isinstance(v, str) or not v.strip() or len(v) > 4000 or re.search(r"[<>\r\n]", v)
                       for v in [*ja.values(), *ko.values()])):
            raise N.Invalid("Invalid Japan editorial pair")
        return {"paired_draft": {"ja": ja, "ko": ko}}
    draft = seed["rejected_draft"]
    note = seed["review_required_changes"]
    if (not isinstance(draft, dict) or not draft or not set(draft) <= allowed
            or any(not isinstance(v, str) or not v.strip() or len(v) > 4000 or re.search(r"[<>\r\n]", v)
                   for v in [note, *draft.values()])):
        raise N.Invalid("Invalid Japan revision paragraphs")
    return {"rejected_draft": draft, "review_required_changes": note}


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise N.Invalid("Duplicate Japan revision keys")
    return dict(pairs)


def load_revision(run_dir, rec):
    path = run_dir / "native-revision.json"
    if not path.is_symlink() and not path.exists():
        return {}
    if (run_dir.resolve().parent != ROOT / "_workspace" / "jpd" or
            subprocess.run(["git", "check-ignore", "-q", "--", str(path.resolve())], cwd=ROOT).returncode):
        raise N.Invalid("Japan revisions require an ignored _workspace/jpd run directory")
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077 or path.stat().st_size > 96_000:
        raise N.Invalid("Invalid Japan revision file")

    try:
        seed = json.loads(path.read_bytes(), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise N.Invalid("Invalid Japan revision JSON") from None
    revision_feedback(seed, run_dir, rec, previous_macro(ROOT, run_dir, rec, rec["session"]))
    return {"revision": seed}


def request_for(run_dir, session, script_commit):
    run_id = G.check_run_id(str(run_dir), session)
    if not re.fullmatch(r"[0-9a-f]{40}", script_commit):
        raise N.Invalid("Invalid site script commit")
    rec = json.loads((run_dir / "inputs.json").read_bytes())
    if rec["run_id"] != run_id or rec["session"] != session or G._moved(str(run_dir), session, rec):
        raise N.Invalid("Scheduled inputs changed after they were pinned")
    errors, ledger_sha, evidence = G.research_problems(str(run_dir), rec)
    if errors:
        raise N.Invalid("The Japan research ledger failed validation")
    actual = G.research_copy(str(run_dir))
    length = rec["research"]["ledger_bytes"]
    delta = {}
    if G.RESEARCH_LEDGER in actual:
        delta[G.RESEARCH_LEDGER] = b64encode(actual[G.RESEARCH_LEDGER][length:]).decode()
    for name in evidence:
        path = G.RESEARCH_EVIDENCE + name
        delta[path] = b64encode(actual[path]).decode()
    return {"session": session, "schedule_run_id": run_id, "input_commit": rec["input_commit"],
            "script_commit": script_commit, "research_ledger_sha256": ledger_sha, "research_delta": delta,
            **load_revision(run_dir, rec)}


def replay_research(run_dir, rec, request):
    for path, data in request["research_delta"].items():
        raw = b64decode(data, validate=True)
        dest = run_dir / "root" / path
        if path == G.RESEARCH_LEDGER:
            dest.parent.mkdir(parents=True, exist_ok=True)
            old = dest.read_bytes() if dest.exists() else b""
            dest.write_bytes(old + raw)
        elif re.fullmatch(re.escape(G.RESEARCH_EVIDENCE) + r"[0-9a-f]{64}", path):
            if dest.name != G.sha256(raw):
                raise N.Invalid("Research evidence hash mismatch")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)
        else:
            raise N.Invalid("Unexpected research path in the worker request")
    errors, ledger_sha, _ = G.research_problems(str(run_dir), rec)
    if errors or ledger_sha != request["research_ledger_sha256"]:
        raise N.Invalid("Worker input does not reproduce the scheduler's validated research ledger")


def previous_macro(root, pinned, rec, session):
    path = N.J.snapshot_path(pinned / "root", session)
    expanded = path.exists() and "desk" in json.loads(path.read_bytes())
    native = release.previous_macro(root, session, commit=rec["input_commit"], expanded=expanded)
    rel = rec["previous_daily"]
    if rel:
        prior_day = Path(rel).stem
        if native and native["session"] == prior_day:
            return native
        return release.previous_korean_macro(pinned / "root", rel, expanded=expanded)
    return native


def work(root, request, scratch, out, *, models=None):
    from scripts.japan import native_sources as S

    session = request["session"]
    run_dir = scratch / request["schedule_run_id"]
    rec = G.pin(str(root), str(run_dir), session, input_commit=request["input_commit"])
    replay_research(run_dir, rec, request)
    print("JP_NATIVE_STAGE frozen", flush=True)
    frozen = run_dir / "root"
    news = json.loads(N.J.news_path(frozen, session).read_bytes())
    snap = json.loads(N.J.snapshot_path(frozen, session).read_bytes())
    packet = S.collect_daily(news, snap, session)
    print("JP_NATIVE_STAGE collected", flush=True)
    previous = previous_macro(root, run_dir, rec, session)
    daily = N.load_daily(frozen, session, packet, previous)
    feedback, options = None, {}
    if "revision" in request:
        feedback = revision_feedback(request["revision"], run_dir, rec, previous)
        if "paired_draft" in feedback:
            options, feedback = feedback, None
            if set(options["paired_draft"]["ja"]) != set(daily.keys):
                raise N.Invalid("Editorial pair does not match Japan paragraph keys")
        elif not set(feedback["rejected_draft"]) <= set(daily.keys):
            raise N.Invalid("Revision does not match Japan paragraph keys")
    out.mkdir(mode=0o700)
    print("JP_NATIVE_STAGE authoring", flush=True)
    flow.build(daily, out, models or flow.Models(out),
               rec["input_commit"], feedback=feedback, request=identity(request), **options)


def accept(run_dir, request, incoming, *, root=ROOT):
    session = request["session"]
    rec = json.loads((run_dir / "inputs.json").read_bytes())
    if request_for(run_dir, session, request["script_commit"]) != request:
        raise N.Invalid("Scheduler inputs changed during private generation")
    pair, _pages, _news = H.verify(run_dir, session, incoming)
    approval = pair["approvals"]["ja"]
    if any(approval.get(k) != v for k, v in identity(request).items()):
        raise N.Invalid("Worker output belongs to a different request")
    prior = previous_macro(root, run_dir, rec, session)
    if approval["previous_sha256"] != N.digest(prior):
        raise N.Invalid("Worker used a different previous macro view")
    target = run_dir / H.STAGED
    target.mkdir(mode=0o700, exist_ok=True)
    for name in H.ARTIFACTS:
        (target / name).write_bytes((incoming / name).read_bytes())
    ok, _ = G.run_gates(str(run_dir), session, native=True)
    if not ok:
        raise N.Invalid(f"Publication gates rejected the approved editions: {run_dir / 'gates.log'}")

    gates = json.loads((run_dir / "gates.json").read_bytes())
    flow.write_json(run_dir / "prepub_record.json", {
        "section": "jp", "date": session, "state": "reviewed", "facts_done": True,
        "final_sha256": gates["html_sha256"], "reviewer": "codex", "review_model": "gpt-6.3-astra",
        "workflow": "jp-native", "input_commit": request["input_commit"],
        "schedule_run_id": request["schedule_run_id"], "script_commit": request["script_commit"],
        "japanese_sha256": gates["native"]["ja_sha256"],
        "original_verdict_sha256": approval["verdict_sha256"],
        "pair_verdict_sha256": pair["approvals"]["ko"]["verdict_sha256"],
    })


def _renew(root, key):
    subprocess.run(["bash", str(ROOT / "scripts/ci/run_lock.sh"), "renew", key], cwd=root, check=True, timeout=60)


def _confirm_frozen_base(root, run_dir, session, base):
    rec = json.loads((run_dir / "inputs.json").read_bytes())
    fresh = G.boj_blobs(str(root), base, session)
    for rel in G.inputs(session):
        fresh[rel] = G._blob(str(root), base, rel)
    previous = G._previous_daily(str(root), base, session)
    if previous:
        fresh[previous] = G._blob(str(root), base, previous)
    if G.BOJ_COVERED in fresh:
        expected_coverage = json.loads((run_dir / "root" / G.BOJ_COVERED).read_bytes())
        actual_coverage = json.loads(fresh[G.BOJ_COVERED])
        if actual_coverage["keys"] != expected_coverage["keys"]:
            raise N.Invalid("The set of previously covered BOJ events changed during review")
        fresh[G.BOJ_COVERED] = (run_dir / "root" / G.BOJ_COVERED).read_bytes()
    if previous != rec["previous_daily"] or previous_macro(root, run_dir, rec, session) != previous_macro(
        root, run_dir, dict(rec, input_commit=base), session
    ) or {p: G.sha256(b) if b is not None else None for p, b in fresh.items()} != rec["files"]:
        raise N.Invalid("Frozen market, news, BOJ or previous-day inputs moved while the report was in review")


PUSH_TIMEOUT = 90


def check_deadline(deadline, reserve=0):
    if time.time() + reserve >= deadline:
        raise N.Invalid("The private Japan worker missed the publication deadline")


def publish_pair(root, run_dir, request, deadline):
    """Use the existing publisher, start guard and one non-forced push."""
    session, key = request["session"], f'jpd-{request["session"]}'
    for attempt in range(3):
        _renew(root, key)
        jpd_clean_start.start(str(root), key, session)
        base = release._git(root, "rev-parse", "HEAD").decode().strip()
        _confirm_frozen_base(root, run_dir, session, base)
        if (root / publish.paths(session)["post"]).exists():
            raise publish.AlreadyPublished(f"{session} was published by another run")
        paths = publish.publish_run(str(root), str(run_dir), request["schedule_run_id"])
        release._git(root, "add", "--", *paths)
        publish.check_staged(str(root), str(run_dir))
        release._git(root, "commit", "-m", f"Add JP daily [{session}]")
        publish.verify_head(str(root), str(run_dir))
        _renew(root, key)
        check_deadline(deadline, reserve=PUSH_TIMEOUT)
        pushed = subprocess.run(["git", "push", "origin", "HEAD:refs/heads/main"], cwd=root, timeout=PUSH_TIMEOUT,
                                capture_output=True, text=True)
        if not pushed.returncode:
            return release._git(root, "rev-parse", "HEAD").decode().strip()
        if attempt == 2 or not any(why in pushed.stderr for why in ("fetch first", "non-fast-forward")):
            raise N.Invalid("Japan daily push was rejected; the start guard can restore this run's outputs")
    raise N.Invalid("Publication push did not complete")


def write_request(run_dir, request):
    if (run_dir / "native-dispatch.json").exists():
        raise N.Invalid("This scheduled run has already submitted a private worker")
    try:
        with open(run_dir / "native-request.json", "x", encoding="utf-8",
                  opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
            json.dump(request, stream, ensure_ascii=False, indent=2)
    except FileExistsError:
        raise N.Invalid("Japan request already exists. Use a fresh run directory.") from None


def submit_run(root, run_dir, session, script_commit, trial_bundle=None, trial_base=None):
    key = f"jpd-{session}"
    _renew(root, key)
    if script_commit != release._git(ROOT, "rev-parse", "HEAD").decode().strip():
        raise N.Invalid("Scheduled site scripts do not match their declared commit")
    request = request_for(run_dir, session, script_commit)
    path = run_dir / "native-dispatch.json"
    write_request(run_dir, request)
    committed = native_dispatch.stage_request(run_dir, request, trial_bundle)
    workflow = native_dispatch.dispatch(request, committed, trial_base)
    flow.write_json(path, {"workflow": workflow, "request_sha256": N.digest(request),
                           "deadline": time.time() + native_dispatch.ATTEMPT_LIMIT})
    from scripts.prepub.retry_channel import suspend
    suspend(run_dir)


def finish_run(root, run_dir, session, seconds):
    key = f"jpd-{session}"
    _renew(root, key)
    request = json.loads((run_dir / "native-request.json").read_bytes())
    state = json.loads((run_dir / "native-dispatch.json").read_bytes())
    if request["session"] != session or N.digest(request) != state["request_sha256"]:
        raise N.Invalid("The queued Japan worker request changed")
    remaining = state["deadline"] - time.time()
    if remaining <= 0:
        raise N.Invalid("The private Japan worker missed the publication deadline")
    with TemporaryDirectory(prefix="native-worker-", dir=run_dir) as tmp:
        bundle = Path(tmp) / "approved"
        worker = native_dispatch.wait(request["schedule_run_id"], state["workflow"], bundle,
                                      lambda: _renew(root, key), seconds=min(seconds, remaining))
        check_deadline(state["deadline"])
        accept(run_dir, request, bundle, root=root)
    check_deadline(state["deadline"])
    commit = publish_pair(root, run_dir, request, state["deadline"])
    print(f"Published both Japan daily editions in {commit}; private worker {worker}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    req = sub.add_parser("request")
    req.add_argument("--run-dir", required=True, type=Path)
    req.add_argument("--session", required=True)
    req.add_argument("--script-commit", required=True)
    worker = sub.add_parser("work")
    worker.add_argument("--request", required=True, type=Path)
    worker.add_argument("--scratch", required=True, type=Path)
    worker.add_argument("--out", required=True, type=Path)
    result = sub.add_parser("accept")
    result.add_argument("--run-dir", required=True, type=Path)
    result.add_argument("--request", required=True, type=Path)
    result.add_argument("--bundle", required=True, type=Path)
    submit = sub.add_parser("submit")
    submit.add_argument("--run-dir", required=True, type=Path)
    submit.add_argument("--session", required=True)
    submit.add_argument("--script-commit", required=True)
    finish = sub.add_parser("finish")
    finish.add_argument("--run-dir", required=True, type=Path)
    finish.add_argument("--session", required=True)
    scheduled = sub.add_parser("run")
    scheduled.add_argument("--run-dir", required=True, type=Path)
    scheduled.add_argument("--session", required=True)
    scheduled.add_argument("--script-commit", required=True)
    scheduled.add_argument("--trial-root", type=Path)
    scheduled.add_argument("--trial-base")
    args = parser.parse_args(argv)
    try:
        if args.command == "request":
            request = request_for(args.run_dir.resolve(), args.session, args.script_commit)
            write_request(args.run_dir, request)
        elif args.command == "work":
            request = json.loads(args.request.read_bytes(), object_pairs_hook=unique)
            work(ROOT, request, args.scratch, args.out)
        elif args.command == "accept":
            request = json.loads(args.request.read_bytes(), object_pairs_hook=unique)
            accept(args.run_dir.resolve(), request, args.bundle)
        elif args.command == "submit":
            submit_run(ROOT, args.run_dir.resolve(), args.session, args.script_commit)
        elif args.command == "finish":
            finish_run(ROOT, args.run_dir.resolve(), args.session, seconds=420)
        else:
            run_dir = args.run_dir.resolve()
            root = ROOT
            trial_bundle = None
            if bool(args.trial_root) != bool(args.trial_base):
                raise N.Invalid("A private trial requires both a local repository and the public base commit")
            if args.trial_root:
                root = args.trial_root.resolve()
                remote = release._git(root, "remote", "get-url", "origin").decode().strip()
                if not Path(remote).is_absolute() or not Path(remote).is_dir():
                    raise N.Invalid("The scheduled trial must publish only to a local Git remote")
                if not re.fullmatch(r"[0-9a-f]{40}", args.trial_base):
                    raise N.Invalid("Invalid trial base")
                trial_bundle = run_dir / "site.bundle"
                release._git(ROOT, "bundle", "create", str(trial_bundle), "HEAD", "^" + args.trial_base)
            submit_run(root, run_dir, args.session, args.script_commit, trial_bundle, args.trial_base)
            finish_run(root, run_dir, args.session, seconds=native_dispatch.ATTEMPT_LIMIT)
    except native_dispatch.Pending:
        print("Private Japan daily worker still running")
        return 2
    except (OSError, KeyError, ValueError, G.GateError, N.J.BojInputError, subprocess.SubprocessError) as exc:
        print(f"Japan daily held: {exc}", file=sys.stderr)
        return 1
    except (SubmitError, publish.Mismatch, publish.AlreadyPublished, jpd_clean_start.Refuse) as exc:
        print(f"Japan daily held: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

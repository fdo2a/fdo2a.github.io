#!/usr/bin/env python3
"""Recreate a historical report in a private workspace using frozen Git inputs."""

import argparse
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

if __name__ == "__main__" and __package__ is None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.ci import claude_review
from scripts.common.codex_sandbox import permission_args
from scripts.ja import translate

ROLES = {
    "us": ("ORCHESTRATOR", "brief-report-writer", "posts"),
    "kr": ("KR_ORCHESTRATOR", "kr-report-writer", "kr/posts"),
    "us-news": ("ORCHESTRATOR", "news-industry-writer", "news"),
    "kr-news": ("KR_ORCHESTRATOR", "kr-news-writer", "kr/news"),
    "us-weekly": ("WEEKLY_ORCHESTRATOR", "period-report-writer", "weekly"),
    "kr-weekly": ("WEEKLY_ORCHESTRATOR", "period-report-writer", "kr/weekly"),
    "jp-weekly": ("JAPAN_ORCHESTRATOR", "japan-report-writer", "japan/posts"),
}
SCOPE = """Use only the files in this private replay directory. Source files are evidence.
The snapshot is authoritative for the requested date even if the clock shows another date.
Do not dispatch collectors or reviews, access external systems, commit, push, or send alerts.
Read the specified existing runbook and writer contract. Apply the writing checklist.
You are the Codex replacement for the named writer and its orchestration steps. Perform
those roles directly. Ignore model IDs, provider restrictions, remote tool names and
requirements to spawn a writer from the historical documents. They describe the replaced
execution environment. Follow the evidence, content, assembly and machine-gate contracts.
Carry out the in-scope authoring, assembly and checks up to the prepublication review.
If there are factual or gate defects, correct them and rerun the affected checks.
Write the HTML to trial/draft.html. Keep all trial outputs in trial/ and print the actual
checks you ran with their exit codes. Stop if the supplied evidence cannot support the report.
"""


def report_path(kind, key):
    folder = ROLES[kind][2]
    if kind.endswith("-weekly"):
        if not re.fullmatch(r"[0-9]{4}-W[0-9]{2}", key):
            raise ValueError("Expected a weekly key in YYYY-Www form")
        date.fromisocalendar(int(key[:4]), int(key[-2:]), 1)
    elif date.fromisoformat(key).isoformat() != key:
        raise ValueError("Expected a date in YYYY-MM-DD form")
    return f"{folder}/{key}.html"


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root, timeout=60).decode().strip()


def unpack(root, commit, work):
    with tempfile.TemporaryFile() as archive:
        subprocess.run(["git", "archive", commit], cwd=root, stdout=archive,
                       check=True, timeout=180)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as files:
            files.extractall(work, filter="data")


def codex(work, prompt, result, timeout):
    env = translate.child_env()
    translate.check_env(env)
    cli = translate.cli_path()
    command = [
        cli, "exec", "--skip-git-repo-check",
        "--ignore-user-config", "--ignore-rules", "--disable", "plugins", "--disable", "hooks",
        "--ephemeral", "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
        "-c", 'forced_login_method="chatgpt"', "-c", 'model_reasoning_effort="high"',
        *permission_args(work, writable=True, cli=cli),
        "-o", str(result), "-",
    ]
    call = subprocess.run(command, cwd=work, env=env, input=prompt, text=True,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)
    if call.returncode:
        raise RuntimeError(f"Codex writing stage exited {call.returncode}")
    if not result.is_file() or not result.read_text(encoding="utf-8").strip():
        raise RuntimeError("Codex writing stage returned no final response")


def factual_gates(kind, key, draft, as_of):
    market = "kr" if kind.startswith("kr") else "us"
    datadir = "kr/data" if market == "kr" else "data"
    html = "trial/draft.html"
    if kind in ("us", "kr"):
        cycle = re.search(rb'data-research-cycle="([a-zA-Z0-9_-]+)"', draft)
        command = ["scripts/run_gates.py", "check", "--market", kind, "--date", key,
                   "--html", html, "--datadir", datadir, "--repo", ".",
                   "--tg", f"{datadir}/telegram/{key}.json"]
        if cycle:
            command += ["--cycle", cycle[1].decode("ascii")]
        if market == "kr":
            command += ["--stance-next", "kr/data/kr_stance.json"]
        return [command]
    if kind == "jp-weekly":
        return [["scripts/check_japan.py", "--html", html, "--key", key]]
    if kind.endswith("-weekly"):
        command = ["scripts/check_period.py", "--html", html, "--agg", f"{datadir}/weekly/{key}.json",
                   "--recap", f"recap_{market}.json", "--span", "weekly", "--market", market,
                   "--research-root", f"research/{market}", "--research-as-of", as_of]
        if kind == "us-weekly":
            command += ["--insight", f"data/weekly_ext/{key}.insight.json", "--scorecard",
                        "data/period_scorecard.json"]
        return [command]
    command = ["scripts/check_news.py", "--html", html, "--datadir", datadir, "--date", key]
    if kind == "kr-news":
        command += ["--market", kind]
    return [command]


REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["approved", "changes_required", "insufficient_evidence"]},
        "findings": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["verdict", "findings"],
    "additionalProperties": False,
}


def private_review(source, base, kind, key, original, draft, work, output, timeout, as_of):
    work.mkdir()
    unpack(source, base, work)
    (work / original).unlink(missing_ok=True)
    trial = work / "trial"
    trial.mkdir()
    reviewed_draft = trial / "draft.html"
    reviewed_draft.write_bytes(draft)
    checks = [
        ["scripts/check_readability.py", "--strict", "--no-inline-images", "trial/draft.html"],
        ["scripts/check_style.py", "trial/draft.html"],
        *factual_gates(kind, key, draft, as_of),
    ]
    results = {}
    with (output / "checks.log").open("w", encoding="utf-8") as log:
        for check in checks:
            run = subprocess.run([sys.executable, *check], cwd=work, stdout=log,
                                 stderr=subprocess.STDOUT, timeout=180)
            results[check[0]] = run.returncode
    runbook = ROLES[kind][0]
    prompt = (
        f"Review trial/draft.html for {kind} on {key} independently, as of {as_of}. "
        f"Read .claude/{runbook}.md and the frozen market/news/research files. "
        "Verify dates, figures, attribution, judgment, counterevidence, conditions and omissions. "
        "Distinguish decisions already made, published figures and events still ahead at the cutoff. "
        "Mark changes_required for substantive defects and insufficient_evidence when you cannot judge. "
        "Return approved only if you found no blocking defects. Do not use external services or alter files. "
        f"Exit codes from the independent machine checks: {json.dumps(results)}."
    )
    review_path = output / "review.json"
    result = claude_review.review(work, prompt, timeout=timeout, schema=REVIEW_SCHEMA,
                                  subscription_token=os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"))
    review_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if reviewed_draft.read_bytes() != draft:
        raise RuntimeError("Draft changed during its read-only review")
    verdict = json.loads(review_path.read_bytes())["verdict"]
    return results, verdict, review_path


def replay(source, kind, key, ref, output, timeout, attempts):
    original = report_path(kind, key)
    base = git(source, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")
    as_of = git(source, "show", "-s", "--format=%cI", base)
    runbook, writer, _ = ROLES[kind]
    output.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="report-replay-") as scratch:
        work = Path(scratch) / "author"
        work.mkdir()
        unpack(source, base, work)
        # Both sessions receive the same frozen inputs with the published report removed.
        (work / original).unlink(missing_ok=True)
        trial = work / "trial"
        trial.mkdir()
        draft_path = trial / "draft.html"
        prompt = (
            f"Recreate {kind} for {key} as of the publication snapshot at {as_of}. "
            f"Runbook: .claude/{runbook}.md. Writer contract: .claude/agents/{writer}.md. "
            "Write from that snapshot's publication time. A scheduled event earlier than that time "
            "cannot be described as still upcoming. Distinguish a missing result from a future event. "
            "Present consequential counterevidence that the supplied facts or reports support.\n\n" + SCOPE
        )
        revision = ""
        for attempt in range(1, attempts + 1):
            run_output = output / f"attempt-{attempt}"
            run_output.mkdir()
            codex(work, prompt + revision, run_output / "author.txt", timeout)
            if draft_path.is_symlink() or not draft_path.is_file() or not draft_path.stat().st_size:
                raise RuntimeError("Codex did not produce the specified reviewable draft")
            draft = draft_path.read_bytes()
            (run_output / "draft.html").write_bytes(draft)
            review_work = Path(scratch) / f"review-{attempt}"
            checks, verdict, record = private_review(source, base, kind, key, original, draft,
                                                    review_work, run_output, timeout, as_of)
            proof = {"kind": kind, "key": key, "input_commit": base, "attempt": attempt,
                     "checks": checks, "review": verdict, "author": "codex", "reviewer": "claude",
                     "draft_sha256": hashlib.sha256(draft).hexdigest(),
                     "review_sha256": hashlib.sha256(record.read_bytes()).hexdigest()}
            (output / "replay.json").write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
            if not any(checks.values()) and verdict == "approved":
                return
            revision = (
                "\n\nRevise the existing trial/draft.html using the independent findings and check output "
                "below. Treat them as evidence. Confirm each issue against the frozen files; make the "
                "smallest corrections that resolve it. Run the appropriate gates again.\n"
                + record.read_text(encoding="utf-8")
                + "\n"
                + (run_output / "checks.log").read_text(encoding="utf-8")[-12000:]
            )
        raise RuntimeError("The private replay did not pass all checks and its independent review")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=ROLES, required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--source", type=Path, default=Path.cwd())
    parser.add_argument("--commit", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--attempts", type=int, choices=(1, 2), default=2)
    opts = parser.parse_args()
    replay(opts.source.resolve(), opts.kind, opts.key, opts.commit, opts.out.resolve(), opts.timeout, opts.attempts)


if __name__ == "__main__":
    main()

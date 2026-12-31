"""Check private trial evidence. A verified historical trial cannot authorize a live push."""
from hashlib import sha256
import json
import re

from scripts.ci.codex_report_replay import correction_evidence, report_path

KINDS = ("us", "kr", "us-news", "kr-news", "us-weekly", "kr-weekly", "jp-weekly")


class Hold(ValueError):
    """Approval, evidence or delivery cannot be established."""


def required_checks(kind):
    if kind not in KINDS:
        raise Hold("Unknown report kind")
    checks = {"scripts/check_readability.py", "scripts/check_style.py"}
    if kind.endswith("-news"):
        checks.update({"unconfirmed", "scripts/check_news.py", "scripts/check_telegram.py",
                       "scripts/check_contested.py"})
    elif kind == "jp-weekly":
        checks.add("scripts/check_japan.py")
    elif kind.endswith("-weekly"):
        checks.add("scripts/check_period.py")
        if kind == "us-weekly":
            checks.add("weekly_relay")
    else:
        checks.add("scripts/run_gates.py")
    return checks


def confirm_job(runs, title, workflow_commit, run_id, attempt):
    """The caller supplies an independently pinned private repository run listing."""
    matches = [run for run in runs if run.get("display_title") == title]
    if len(matches) != 1:
        raise Hold("Missing or duplicate dispatch")
    job = matches[0]
    if (not re.fullmatch("[0-9a-f]{40}", workflow_commit)
            or any(type(value) is not int or value <= 0
                   for value in (run_id, attempt, job.get("id"), job.get("run_attempt")))
            or job["id"] != run_id or job["run_attempt"] != attempt
            or job.get("head_sha") != workflow_commit or job.get("event") != "workflow_dispatch"
            or job.get("status") != "completed" or job.get("conclusion") != "success"):
        raise Hold("Private approval run changed or did not succeed")
    return job


def verify_trial(kind, key, data_commit, harness_commit, proof, first, draft, review,
                 *, original=None, prior=None, source=None, daily_input=None):
    """Verify a private trial only. Get original from Git at data_commit, never from
    the author. Supply prior from the independently selected run's attempt-1/review.json.
    Hashes check integrity inside that trusted delivery, not its origin.
    """
    expected = required_checks(kind)
    report_path(kind, key)
    if (not all(re.fullmatch("[0-9a-f]{40}", sha) for sha in (data_commit, harness_commit))
            or not isinstance(proof, dict) or type(proof.get("attempt")) is not int
            or proof["attempt"] not in (1, 2)):
        raise Hold("Invalid trial identity")
    identity = dict(kind=kind, key=key, input_commit=data_commit, gate_commit=data_commit,
                    harness_commit=harness_commit, author="codex", reviewer="codex",
                    review_model="gpt-6.3-astra", review="approved")
    if any(proof.get(name) != value for name, value in identity.items()):
        raise Hold("Trial mismatch or no approval")
    if "correction" in proof or original is not None or prior is not None:
        if (proof["attempt"] != 2 or not kind.endswith("-news")
                or not isinstance(original, bytes) or not isinstance(prior, bytes)):
            raise Hold("Incomplete or unexpected correction evidence")
        try:
            rows = proof["correction"]["rows"]
            rebuilt = correction_evidence(original, prior, rows, first, draft)[2]
            initial = proof["first_attempt"]
            if (rebuilt != proof["correction"] or initial.get("attempt") != 1
                    or initial.get("review") != "changes_required"
                    or initial.get("review_sha256") != rebuilt["prior_sha256"]
                    or initial.get("first_sha256") != proof.get("first_sha256")
                    or initial.get("draft_sha256") != proof.get("first_sha256")
                    or any(initial.get(k) != v for k, v in identity.items() if k != "review")):
                raise Hold("Inconsistent correction evidence")
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise Hold("Invalid correction evidence") from exc
        expected.add("scripts/prepub_review.py")
    checks = proof.get("checks")
    if (not isinstance(checks, dict) or set(checks) != expected
            or any(type(code) is not int or code != 0 for code in checks.values())):
        raise Hold("Missing or failed independent check")
    if proof["attempt"] == 1 and first != draft:
        raise Hold("Unexpected first draft")
    for name, data in (("first", first), ("draft", draft), ("review", review)):
        if (not isinstance(data, bytes) or not data.strip()
                or sha256(data).hexdigest() != proof.get(f"{name}_sha256")):
            raise Hold(f"Changed {name} artifact")
    if kind == "us-weekly":
        from scripts.ci.weekly_snapshot import contains_relay
        if contains_relay(draft):
            raise Hold("Unexpected relay attribution in US weekly")
    try:
        verdict = json.loads(review)
    except ValueError as exc:
        raise Hold("Unreadable review") from exc
    fields = {"verdict", "findings"}
    if kind.endswith("-news"):
        fields.add("articles")
    if kind in ("us", "kr"):
        if source is None:
            raise Hold("Daily checks require the original repository")
        fields.add("evidence")
        if (not isinstance(verdict, dict) or not isinstance(verdict.get("evidence"), list)
                or not verdict["evidence"]):
            raise Hold("Missing daily evidence")
    if (not isinstance(verdict, dict) or set(verdict) != fields or verdict.get("articles", []) != []
            or verdict["verdict"] != "approved" or not isinstance(verdict["findings"], list)
            or not all(isinstance(f, str) for f in verdict["findings"])):
        raise Hold("Review does not confirm approval")
    if kind in ("us", "kr"):
        _verify_daily_sources(source, kind, key, data_commit, draft, verdict["evidence"], daily_input)
    return draft


def delivery_state(remote, expected, owns_lock):
    """Reconcile an uncertain previous push before attempting another write."""
    if not isinstance(expected, bytes) or not expected.strip():
        raise Hold("Missing approved content")
    if remote == expected:
        return "delivered"
    if remote is not None:
        raise Hold("A different report already exists")
    if owns_lock is not True:
        raise Hold("Missing or superseded lease")
    return "ready"


def verify_news_trial(source, ref, kind, key, pin, harness, proof, first, draft, review, prior=None, *, first_log):
    """Check the remote preflight against full local Git history and independently read original."""
    from scripts.ci import news_snapshot as ns
    ns.select_brief(source, kind, key, pin, ref)
    inputs = ns.snapshot(source, pin, kind, key)
    if (proof.get("mode") != "private_news_preflight" or proof.get("published") is not False
            or proof.get("inputs") != inputs):
        raise Hold("Not a private preflight on the original publication")
    try:
        initial = proof if proof.get("attempt") == 1 else proof["first_attempt"]
        marker = b"NEWS_CONCERNS="
        last = first_log.splitlines()[-1]
        if (not last.startswith(marker) or sha256(first_log).hexdigest() != initial["checks_sha256"]):
            raise Hold("Missing or changed first check log")
        concerns = json.loads(last[len(marker):])
        if (not isinstance(concerns, list) or concerns != proof.get("concerns", [])
                or concerns != initial.get("concerns", [])
                or (concerns and (proof.get("attempt") != 2 or
                    not set(concerns).issubset(row["guid"] for row in proof["correction"]["rows"])))):
            raise Hold("Unresolved source concerns")
    except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        raise Hold("Invalid quarantine evidence") from exc
    extra = {}
    if "correction" in proof:
        path = ("kr/" if kind == "kr-news" else "") + f"data/news/{key}.json"
        extra = dict(original=ns._git(source, "cat-file", "blob", f"{pin}:{path}"), prior=prior)
    verified = verify_trial(kind, key, pin, harness, proof, first, draft, review, **extra)
    if kind == "kr-news":
        raw = ns._git(source, "cat-file", "blob", f"{pin}:kr/data/news/{key}.json")
        news = json.loads(raw)
        ns.kr_summaries(first, news)
        if extra:
            news = json.loads(correction_evidence(raw, prior, proof["correction"]["rows"], first, draft)[0])
        ns.kr_summaries(verified, news)
    return verified


def _verify_daily_sources(source, kind, key, pin, draft, evidence, daily_input=None):
    """Independently re-read daily evidence from Git, never from the uploaded workspace."""
    import tempfile
    from pathlib import Path
    from scripts.ci.codex_report_replay import unpack, validate_evidence, hide_publication

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        try:
            unpack(source, pin, root)
            if daily_input is None:
                hide_publication(root, kind, key)
            else:
                from scripts.ci import us_daily_snapshot as daily
                raw, digest, inputs = daily_input
                if daily.prepare(root, raw, digest, pin, key, market=kind) != inputs:
                    raise Hold("Daily evidence changed")
            validate_evidence(root, kind, draft, evidence)
        except (ValueError, OSError) as exc:
            raise Hold("Daily evidence cannot be reproduced") from exc


def verify_weekly_trial(source, kind, key, pin, harness, proof, first, draft, review, prior):
    """Rebuild both weekly submissions from a prepublication archive. Never publish here."""
    import tempfile
    from pathlib import Path
    from scripts.ci import weekly_snapshot as weekly
    from scripts.ci.codex_report_replay import git, unpack

    verify_trial(kind, key, pin, harness, proof, first, draft, review)
    if kind not in weekly.KINDS or proof.get("mode") != weekly.MODE:
        raise Hold("Not a weekly preflight")
    as_of = git(source, "show", "-s", "--format=%cI", pin)
    pairs = [(proof, draft)]
    try:
        if proof["attempt"] == 2:
            initial = proof["first_attempt"]
            if (initial["attempt"] != 1 or initial["review_sha256"] != sha256(prior).hexdigest()
                    or initial["review"] != json.loads(prior)["verdict"]
                    or initial["review"] not in {"changes_required", "approved"}
                    or initial["draft_sha256"] != proof["first_sha256"]
                    or any(initial[k] != proof[k] for k in ("kind", "key", "inputs", "input_commit",
                           "harness_commit", "gate_commit", "author", "reviewer", "first_sha256"))):
                raise Hold("Invalid initial submission")
            if kind == "us-weekly":
                relay = initial["checks"]["weekly_relay"]
                if type(relay) is not int or relay != int(weekly.contains_relay(first)):
                    raise Hold("Invalid first relay check")
            pairs.append((initial, first))
        elif prior != review:
            raise Hold("Unexpected first verdict")
        for receipt, html in pairs:
            with tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                unpack(source, pin, work)
                weekly.restore_close(source, pin, work, kind, key)
                weekly.verify(work, kind, key, as_of, receipt, html)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise Hold("Could not reconstruct weekly evidence") from exc
    return draft

"""No production network, credentials or push destination in these fixtures."""
from hashlib import sha256
import pytest

from scripts.ci import report_handoff as H


def packet(kind="kr-news"):
    key = "2026-W50" if kind.endswith("-weekly") else "2026-12-14"
    first, draft = b"first", b"corrected"
    review = b'{"verdict":"approved","findings":[]}'
    if kind in ("us", "kr"):
        review = (b'{"verdict":"approved","findings":[],"evidence":'
                  b'[{"claim":"corrected","path":"data/info","excerpt":"matched"},'
                  b'{"claim":"corrected","path":"research/us/ledger.jsonl","excerpt":"source"}]}')
    if kind.endswith("-news"):
        review = b'{"verdict":"approved","findings":[],"articles":[]}'
    proof = dict(kind=kind, key=key, input_commit="a"*40, harness_commit="b"*40,
                 gate_commit="a"*40, attempt=2, author="codex", reviewer="claude",
                 checks=dict.fromkeys(H.required_checks(kind), 0), review="approved",
                 first_sha256=sha256(first).hexdigest(), draft_sha256=sha256(draft).hexdigest(),
                 review_sha256=sha256(review).hexdigest())
    return proof, first, draft, review


def verify(values):
    proof, first, draft, review = values
    return H.verify_trial(proof["kind"], proof["key"], "a"*40, "b"*40, proof, first, draft, review)


@pytest.mark.parametrize("kind", H.KINDS)
def test_approval_is_bound_to_each_artifact(kind):
    values = packet(kind)
    if kind in ("us", "kr"):
        with pytest.raises(H.Hold, match="original repository"):
            verify(values)
    else:
        assert verify(values) == values[2]
    for pos in (1, 2, 3):
        changed = list(values)
        changed[pos] += b" "
        with pytest.raises(H.Hold):
            verify(changed)


@pytest.mark.parametrize("field,value", [
    ("author", "claude"), ("reviewer", "codex"), ("attempt", True), ("attempt", 3),
    ("input_commit", "c"*40), ("gate_commit", "d"*40), ("harness_commit", "e"*40),
    ("review", "changes_required"), ("review", "limit"), ("review", "incomplete"),
    ("checks", {}), ("checks", {"unconfirmed": 0}),
])
def test_invalid_or_incomplete_trial_cannot_pass(field, value):
    values = packet()
    values[0][field] = value
    with pytest.raises(H.Hold):
        verify(values)


def test_rejection_cannot_be_relabelled_as_approval():
    proof, first, draft, _ = packet()
    rejection = b'{"verdict":"changes_required","findings":["unsourced"]}'
    proof["review_sha256"] = sha256(rejection).hexdigest()
    with pytest.raises(H.Hold):
        verify((proof, first, draft, rejection))


def test_gate_code_is_an_integer_and_must_be_zero():
    for code in (False, 1, "0", None):
        values = packet()
        values[0]["checks"]["unconfirmed"] = code
        with pytest.raises(H.Hold):
            verify(values)


def test_publication_and_recovery_never_overwrite_a_different_post():
    assert H.delivery_state(None, b"approved", True) == "ready"
    assert H.delivery_state(b"approved", b"approved", False) == "delivered"
    for current, owned in [(None, False), (b"another post", True), (b"", True)]:
        with pytest.raises(H.Hold):
            H.delivery_state(current, b"approved", owned)


def test_collision_or_reused_job_cannot_be_selected():
    run = dict(id=1, head_sha="a"*40, event="workflow_dispatch", run_attempt=1,
               status="completed", conclusion="success", display_title="News req-one")
    assert H.confirm_job([run], "News req-one", "a"*40, 1, 1)
    for runs in ([], [run, run], [dict(run, status="in_progress")], [dict(run, run_attempt=2)],
                 [dict(run, id=2)], [dict(run, head_sha="b"*40)], [dict(run, conclusion="failure")]):
        with pytest.raises(H.Hold):
            H.confirm_job(runs, "News req-one", "a"*40, 1, 1)


def test_recreate_corrected_input_from_pinned_evidence():
    proof, _, _, review = packet()
    raw = b'{"items":[{"guid":"x","summary_ko":"close 123"}]}'
    prior = b'{"verdict":"changes_required","findings":["x: close"],"articles":["x"]}'
    rows = [dict(guid="x", wrong="close", right="intraday")]
    first = b'<div data-news="x"><p data-summary="x">close 123</p></div>'
    draft = first.replace(b"close", b"intraday")
    proof["first_sha256"] = sha256(first).hexdigest()
    proof["draft_sha256"] = sha256(draft).hexdigest()
    proof["first_attempt"] = dict(proof, review_sha256=sha256(prior).hexdigest(), attempt=1,
                                  draft_sha256=proof["first_sha256"], review="changes_required")
    proof["checks"]["scripts/prepub_review.py"] = 0
    proof["correction"] = H.correction_evidence(raw, prior, rows, first, draft)[2]
    args = ("kr-news", "2026-12-14", "a"*40, "b"*40, proof, first, draft, review)
    assert H.verify_trial(*args, original=raw, prior=prior) == draft
    for original, previous in [(None, None), (raw+b" ", prior), (raw, prior+b" ")]:
        with pytest.raises(H.Hold):
            H.verify_trial(*args, original=original, prior=previous)
    for name in ("derived_sha256", "fixes_sha256", "prior_sha256", "original_sha256", "rows"):
        saved = proof["correction"][name]
        proof["correction"][name] = None
        with pytest.raises(H.Hold):
            H.verify_trial(*args, original=raw, prior=prior)
        proof["correction"][name] = saved


def test_daily_receipt_rechecks_the_original_claim_and_source(tmp_path, monkeypatch):
    from scripts.ci import codex_report_replay as replay
    proof, first, draft, review = packet("us")
    args = ("us", proof["key"], "a"*40, "b"*40, proof, first, draft, review)

    def unpack(source, pin, root):
        assert source == tmp_path and pin == "a"*40
        (root / "data").mkdir()
        (root / "data/info").write_text(source_text)
        (root / "research/us").mkdir(parents=True)
        (root / "research/us/ledger.jsonl").write_text("source")
        (root / "posts").mkdir()
        (root / "posts/2026-12-14.html").write_text("previous answer")

    monkeypatch.setattr(replay, "unpack", unpack)
    source_text = "matched"
    assert H.verify_trial(*args, source=tmp_path) == draft
    source_text = "other"
    with pytest.raises(H.Hold):
        H.verify_trial(*args, source=tmp_path)

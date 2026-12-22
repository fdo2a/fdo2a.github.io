import json
from pathlib import Path

import pytest

from scripts.ci import codex_report_replay as replay


@pytest.mark.parametrize("kind", ["kr", "us"])
def test_daily_gate_uses_dated_draft_and_preserves_first_submission(kind):
    key = "2026-12-11"
    cmd, = replay.factual_gates(kind, key, b'data-research-cycle="cycle1"', "unused")
    assert key in cmd[cmd.index("--html") + 1]
    assert cmd[cmd.index("--first-html") + 1] == "trial/first.html"
    assert cmd[cmd.index("--cycle") + 1] == "cycle1"


@pytest.mark.parametrize("kind", ["us-news", "kr-news"])
def test_news_includes_all_the_independent_content_checks(kind):
    checks = replay.factual_gates(kind, "2026-12-11", b"", "unused")
    assert [Path(c[0]).stem for c in checks] == ["check_news", "check_telegram", "check_contested"]


def test_retry_reuses_first_draft_and_fresh_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(replay, "git", lambda *args: "a" * 40)
    def unpack(source, base, work):
        (work / "evidence").write_text("original")
        post = work / "japan/posts/2026-W50.html"
        post.parent.mkdir(parents=True)
        post.write_text("published")
    monkeypatch.setattr(replay, "unpack", unpack)
    def author(work, prompt, result, timeout):
        assert (work / "evidence").read_text() == "original"
        (work / "evidence").write_text("modified")
        if (work / "trial/draft.html").exists():
            assert (work / "trial/first.html").read_text() == "first"
        draft = work / "trial/draft.html"
        draft.write_text("corrected" if draft.exists() else "first")
    monkeypatch.setattr(replay, "codex", author)
    def check(cmd, *, cwd, **kwargs):
        assert (cwd / "evidence").read_text() == "original"
        assert (cwd / "trial/first.html").read_text() == "first"
        return replay.subprocess.CompletedProcess(cmd, int((cwd / "trial/draft.html").read_text() == "first"))
    monkeypatch.setattr(replay.subprocess, "run", check)
    monkeypatch.setattr(replay.astra_review, "review", lambda *a, **kw: {"verdict": "approved", "findings": []})
    out = tmp_path / "trial"
    replay.replay(tmp_path, "jp-weekly", "2026-W50", "ref", out, 10, 2)
    proof = json.loads((out / "replay.json").read_bytes())
    assert proof["attempt"] == 2 and proof["reviewer"] == "codex"
    assert proof["first_sha256"] == replay.hashlib.sha256(b"first").hexdigest()
    assert proof["draft_sha256"] == replay.hashlib.sha256(b"corrected").hexdigest()


@pytest.mark.parametrize("kind", ["us-weekly", "kr-weekly"])
def test_weekly_uses_shared_scorecard_and_its_own_ledger(kind):
    cutoff = "2026-12-12T06:22:16+00:00"
    cmd, = replay.factual_gates(kind, "2026-W50", b"", cutoff)
    assert cmd[cmd.index("--scorecard") + 1] == "data/period_scorecard.json"
    assert cmd[cmd.index("--research-root") + 1] == "research/" + kind[:2]
    assert cmd[cmd.index("--research-as-of") + 1] == cutoff
    assert ("--insight" in cmd) == (kind == "us-weekly")


def test_replay_does_not_accept_an_incomplete_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(replay, "unpack", lambda *a: None)
    monkeypatch.setattr(replay, "hide_publication", lambda *a: None)
    monkeypatch.setattr(replay.subprocess, "run", lambda *a, **kw: replay.subprocess.CompletedProcess([], 0))
    monkeypatch.setattr(replay.astra_review, "review", lambda *a, **kw: {"verdict": "approved"})
    with pytest.raises(ValueError, match="review"):
        replay.private_review(tmp_path, "base", "jp-weekly", "2026-W50", "post.html",
                              b"draft", tmp_path / "work", tmp_path, 30, "cutoff", b"first")


@pytest.mark.parametrize("valid", [True, False])
def test_replay_uses_only_verified_telegram_input(tmp_path, valid):
    key = "2026-12-14"
    path = f"kr/posts/{key}.html"
    (tmp_path / "kr/posts").mkdir(parents=True)
    (tmp_path / path).write_bytes(b"brief")
    (tmp_path / "kr/data/telegram").mkdir(parents=True)
    (tmp_path / f"kr/data/telegram/{key}.json").write_text(json.dumps({"report_date": key}))
    (tmp_path / "verification/kr").mkdir(parents=True)
    record = {"market": "kr", "date": key,
              "post": {"path": path, "sha256": replay.hashlib.sha256(b"brief").hexdigest()},
              "inputs": {"files": [{"ref": f"repo:kr/data/telegram/{key}.json", "sha256": "0" * 64}]}}
    (tmp_path / f"verification/kr/{key}.json").write_text(json.dumps(record))
    if not valid:
        with pytest.raises(ValueError, match="Telegram"):
            replay.prepare_inputs(tmp_path, "kr-news", key, "unused")
        return
    raw = (tmp_path / f"kr/data/telegram/{key}.json").read_bytes()
    record["inputs"]["files"][0]["sha256"] = replay.hashlib.sha256(raw).hexdigest()
    (tmp_path / f"verification/kr/{key}.json").write_text(json.dumps(record))
    (tmp_path / "kr/data/news").mkdir()
    (tmp_path / f"kr/data/news/{key}.json").write_text('{"items":[]}')
    (tmp_path / "trial").mkdir()
    replay.prepare_inputs(tmp_path, "kr-news", key, "unused")
    out = json.loads((tmp_path / "trial/telegram_news.json").read_bytes())
    assert out["news_input"]["news_file"] and out["news_input"]["usable"] == 0
    assert (tmp_path / f"kr/data/telegram/{key}.json").read_bytes() == raw


def test_automated_checks_do_not_receive_login_secrets(monkeypatch):
    for key in ("GH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "CODEX_HOME", "OPENAI_API_KEY"):
        monkeypatch.setenv(key, "private")
        assert key not in replay.check_env()


def test_news_replay_requires_unchanged_collected_summaries(tmp_path):
    key = "2026-12-14"
    path = f"kr/posts/{key}.html"
    (tmp_path / "kr/posts").mkdir(parents=True)
    (tmp_path / path).write_bytes(b"brief")
    (tmp_path / "verification/kr").mkdir(parents=True)
    (tmp_path / "trial").mkdir()
    record = {"market": "kr", "date": key,
              "post": {"path": path, "sha256": replay.hashlib.sha256(b"brief").hexdigest()},
              "inputs": {"files": []}}
    (tmp_path / f"verification/kr/{key}.json").write_text(json.dumps(record))
    prompt = replay.prepare_inputs(tmp_path, "kr-news", key, "cutoff")
    assert "kr/data/news/2026-12-14.json" in prompt
    assert "summary_ko" in prompt and "data-summary" in prompt
    assert "news_fixes.json" in prompt
    writer = replay.news_attribution("kr-news")
    assert "headline card" in writer and "speaker" in writer and "JSON-LD" in writer
    assert "wider group" in replay.news_attribution("kr-news", review=True)
    for review in (True, False):
        assert replay.news_attribution("us-news", review=review) == ""


def test_review_and_revision_see_bounded_failures_even_before_long_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(replay, "unpack", lambda *a: None)
    monkeypatch.setattr(replay, "hide_publication", lambda *a: None)
    def check(cmd, *, stdout, **kwargs):
        fail = "check_readability" in cmd[1]
        stdout.write("bad paragraph\n" if fail else "noisy success\n" * 2000)
        return replay.subprocess.CompletedProcess(cmd, int(fail))
    monkeypatch.setattr(replay.subprocess, "run", check)
    def review(work, prompt, **kwargs):
        assert "bad paragraph" in prompt and "noisy success" not in prompt
        return {"verdict": "changes_required", "findings": ["bad paragraph"]}
    monkeypatch.setattr(replay.astra_review, "review", review)
    replay.private_review(tmp_path, "base", "jp-weekly", "2026-W50", "post.html",
                          b"draft", tmp_path / "work", tmp_path, 30, "cutoff", b"first")
    assert "bad paragraph" in (tmp_path / "failures.log").read_text()
    assert "noisy success" in (tmp_path / "checks.log").read_text()

def test_missing_original_is_rejected_before_writing(tmp_path, monkeypatch):
    monkeypatch.setattr(replay, "git", lambda *args: "a" * 40)
    monkeypatch.setattr(replay, "unpack", lambda *args: None)
    monkeypatch.setattr(replay, "codex", lambda *args: pytest.fail("missing publication"))
    with pytest.raises(FileNotFoundError):
        replay.replay(tmp_path, "jp-weekly", "2026-W50", "ref", tmp_path / "out", 5, 1)


def test_author_can_only_write_in_trial(tmp_path, monkeypatch):
    trial = tmp_path / "trial"
    trial.mkdir()
    def permissions(work, *, writable, read, cli):
        assert work == trial and writable and tmp_path in read
        return []
    monkeypatch.setattr(replay, "permission_args", permissions)
    result = tmp_path / "result.txt"
    result.write_text("done")
    monkeypatch.setattr(replay, "run_author", lambda *a: 0)
    replay.codex(tmp_path, "write", result, 10)


@pytest.mark.parametrize("kind", ["kr-news", "us-news"])
def test_unconfirmed_news_cannot_pass(kind, tmp_path, monkeypatch):
    monkeypatch.setattr(replay, "unpack", lambda *a: None)
    monkeypatch.setattr(replay, "hide_publication", lambda *a: None)
    monkeypatch.setattr(replay, "prepare_inputs", lambda *a: "")
    monkeypatch.setattr(replay.subprocess, "run", lambda *a, **k: replay.subprocess.CompletedProcess([], 0))
    def review(work, prompt, **kw):
        assert ("wider group" in prompt) == (kind == "kr-news")
        assert "lead with a specific verified action" not in prompt
        return {"verdict":"approved","findings":[],"articles":[]}
    monkeypatch.setattr(replay.astra_review, "review", review)
    checks, _, _ = replay.private_review(tmp_path, "base", kind, "2026-12-14", "post.html",
                                         "확인필요".encode(), tmp_path / "work", tmp_path, 30, "cutoff", b"first")
    assert checks["unconfirmed"] == 1
    assert "확인필요" in (tmp_path / "failures.log").read_text()


@pytest.mark.parametrize("kind,key,field", [
    ("us", "2026-12-11", "date"), ("kr-news", "2026-12-14", "key"),
    ("jp-weekly", "2026-W50", "key")])
def test_no_answer_in_the_publication_index_or_records(tmp_path, kind, key, field):
    folder = replay.ROLES[kind][2]
    index = tmp_path / f"{folder}.json"
    index.parent.mkdir(parents=True, exist_ok=True)
    title = "Published answer"
    index.write_text(json.dumps([{field: key, "headline": title}, {field: "prior"}]))
    post = tmp_path / replay.report_path(kind, key)
    post.parent.mkdir(parents=True)
    post.write_text(title)
    for directory in ["verification", "reviews/prepublish"]:
        record = tmp_path / directory / kind / f"{'2026-12-11' if '-weekly' in kind else key}.json"
        record.parent.mkdir(parents=True)
        record.write_text(title)
    replay.hide_publication(tmp_path, kind, key)
    assert json.loads(index.read_bytes()) == [{field: "prior"}]
    assert not any(title in p.read_text() for p in tmp_path.rglob("*") if p.is_file())


def _correction():
    old, new = "장 마감 3만1000원", "장중 3만1000원"
    item = {"guid": "a", "summary_ko": old}
    news = {"items": [item]}
    prior = {"verdict": "changes_required", "articles": ["a"], "findings": ["a: 장 마감"]}
    fixes = [{"guid": "a", "wrong": "장 마감", "right": "장중"}]
    def render(text):
        return f'<div class="news-item" data-news="a"><p data-summary="a">{text}</p></div>'.encode()
    return news, prior, fixes, render(old), render(new)


def test_proposals_are_applied_only_to_a_fresh_copy():
    news, prior, fixes, first, draft = _correction()
    corrected = replay.corrected_news(news, prior, fixes, first, draft)
    assert corrected["items"][0]["summary_ko"] == "장중 3만1000원"
    assert news["items"][0]["summary_ko"] == "장 마감 3만1000원"


@pytest.mark.parametrize("defect", ["duplicate", "guidless", "unreviewed", "wrong_time", "number",
                                     "absent", "nonunique", "not_in_original", "not_in_final", "repeat"])
def test_invalid_summary_patches_cannot_be_approved(defect):
    news, prior, fixes, first, draft = _correction()
    if defect == "duplicate":
        news["items"] *= 2
    elif defect == "guidless":
        del fixes[0]["guid"]
    elif defect == "unreviewed":
        prior["articles"] = ["aa"]
    elif defect == "wrong_time":
        prior["verdict"] = "approved"
    elif defect == "number":
        fixes[0]["right"] = "장중 3만2000원"
        draft = draft.replace(b"1000", b"2000")
    elif defect == "absent":
        fixes[0]["wrong"] = "없는 원문"
    elif defect == "nonunique":
        news["items"][0]["summary_ko"] *= 2
    elif defect == "not_in_original":
        first = b"<main></main>"
    elif defect == "not_in_final":
        draft = b"<main></main>"
    elif defect == "repeat":
        fixes *= 2
    with pytest.raises(ValueError):
        replay.corrected_news(news, prior, fixes, first, draft)


@pytest.mark.parametrize("defect", ["tail", "other_article", "not_quoted", "unit", "whole_summary"])
def test_bound_correction_cannot_rewrite_the_page(defect):
    news, prior, fixes, first, draft = _correction()
    if defect == "tail":
        draft = draft.replace(b"</p>", b"extra</p>")
    elif defect == "other_article":
        draft += b"<p>New item</p>"
    elif defect == "not_quoted":
        prior["findings"] = ["a: unrelated issue"]
    elif defect == "unit":
        fixes[0]["wrong"], fixes[0]["right"] = "원", "엔"
        prior["findings"] = ["a: 원"]
        draft = first.replace("원".encode(), "엔".encode())
    else:
        fixes[0]["wrong"] = news["items"][0]["summary_ko"]
        fixes[0]["right"] = "장중 3만1000원. 종가 미정."
        prior["findings"] = ["a: " + fixes[0]["wrong"]]
        draft = first.replace(fixes[0]["wrong"].encode(), fixes[0]["right"].encode())
    with pytest.raises(ValueError):
        replay.corrected_news(news, prior, fixes, first, draft)


def test_daily_initial_author_gets_more_time_within_workflow_deadline():
    assert replay.stage_budgets("us", None) == (1200, 420, 600, 420)
    assert replay.stage_budgets("kr", None) == (1200, 420, 600, 420)
    assert replay.stage_budgets("kr-news", None) == (600,) * 4
    assert replay.stage_budgets("us", 10) == (10,) * 4
    for kind in replay.ROLES:
        assert sum(replay.stage_budgets(kind, None)) <= 44 * 60


def test_timed_out_cli_stops_its_child_before_directory_cleanup(tmp_path):
    import sys
    import time
    marker = tmp_path / "orphan"
    child = f"import time,pathlib;time.sleep(1.5);pathlib.Path({str(marker)!r}).touch()"
    command = [sys.executable, "-c", "import subprocess,sys,time; "
               "subprocess.Popen([sys.executable,'-c',sys.argv[1]]); time.sleep(8)", child]
    with pytest.raises(TimeoutError, match="Codex"):
        replay.run_author(command, tmp_path, {}, "", 1)
    time.sleep(1)
    assert not marker.exists()


@pytest.mark.parametrize("status", [0, 1])
def test_exited_wrapper_cannot_leave_a_writer_behind(tmp_path, status):
    import sys
    import time
    marker = tmp_path / "orphan"
    child = f"import time,pathlib;time.sleep(.3);pathlib.Path({str(marker)!r}).touch()"
    command = [sys.executable, "-c", "import subprocess,sys; "
               "subprocess.Popen([sys.executable,'-c',sys.argv[1]]);sys.exit(int(sys.argv[2]))",
               child, str(status)]
    assert replay.run_author(command, tmp_path, {}, "", 5) == status
    time.sleep(.6)
    assert not marker.exists()


def test_us_daily_depth_guidance_reaches_writer_and_independent_review_only():
    key = "2026-12-15"
    guidance = replay.daily.US_DAILY_ANALYSIS
    assert "evaluation date" in guidance and "visible prose" in guidance
    assert guidance in replay.daily.instructions("cycle", "us")
    assert guidance in replay.review_scope("us", key)
    assert guidance not in replay.daily.instructions("cycle", "kr")
    for kind in ("kr", "us-news", "kr-news", "us-weekly", "kr-weekly", "jp-weekly"):
        period = "2026-W51" if kind.endswith("-weekly") else key
        assert guidance not in replay.review_scope(kind, period)


@pytest.mark.parametrize("kind", ["us", "kr"])
def test_review_scope_names_local_files_and_preserves_permissions(kind):
    text = replay.review_scope(kind, "2026-12-11")
    assert "read-only commands such as cat, find and grep" in text and "/tmp" in text and "home" in text
    assert f"research/{kind}/evidence/" in text and "data/news/2026-12-11.json" in text
    assert "article cutoff" in text
    assert ("kr/data/" in text) == (kind == "kr")


@pytest.mark.parametrize("defect", ["none", "absolute", "missing", "parent", "other_market",
                                     "unseen", "empty", "symlink", "irrelevant"])
def test_reviewer_evidence_is_traceable_to_the_snapshot(tmp_path, defect):
    source = tmp_path / "data/news/2026-12-11.json"
    source.parent.mkdir(parents=True)
    source.write_text("Senate procedural vote passed")
    ref = dict(claim="절차 표결을 통과", path="data/news/2026-12-11.json", excerpt="procedural vote")
    draft = "<p>상원이 절차 표결을 통과시켰다.</p>".encode()
    if defect == "absolute":
        ref["path"] = str(source)
    elif defect == "missing":
        ref["excerpt"] = "final vote"
    elif defect == "parent":
        ref["path"] = "data/../" + ref["path"]
    elif defect in ("other_market", "irrelevant"):
        ref["path"] = "kr/data/facts.json" if defect == "other_market" else "trial/first.html"
        (tmp_path / ref["path"]).parent.mkdir(parents=True)
        (tmp_path / ref["path"]).write_bytes(source.read_bytes())
    elif defect == "unseen":
        ref["claim"] = "최종 표결 결과"
    elif defect == "symlink":
        (tmp_path / "data/misleading").symlink_to(source)
        ref["path"] = "data/misleading"
    other = dict(claim="절차 표결을 통과", path="research/us/ledger.jsonl", excerpt="procedural vote")
    (tmp_path / "research/us").mkdir(parents=True)
    (tmp_path / other["path"]).write_text("procedural vote")
    if defect == "none":
        replay.validate_evidence(tmp_path, "us", draft, [ref, other])
        with pytest.raises(ValueError):
            replay.validate_evidence(tmp_path, "us", draft, [ref, ref])
    else:
        with pytest.raises(ValueError):
            replay.validate_evidence(tmp_path, "us", draft, [] if defect == "empty" else [ref, other])


@pytest.mark.parametrize("final", ["approved", "bad", "changes_required", "no_time"])
def test_first_daily_review_bad_quote_gets_one_fresh_bounded_check(tmp_path, monkeypatch, final):
    seen = []
    def check(*args, **kwargs):
        seen.append((args, kwargs))
        (args[7] / "checks.log").write_text("new gates\n")
        if len(seen) == 1 or final == "bad":
            raise replay.QuoteMismatch(1, "claim")
        return final
    monkeypatch.setattr(replay, "private_review", check)
    def invoke():
        return replay.review_once_or_recheck(tmp_path, "pin", "kr", "2026-12-14", "post", b"draft",
                                            tmp_path / "review", tmp_path, 90 if final == "no_time" else 420,
                                            "cutoff", b"draft", earlier=None)
    if final in ("bad", "no_time"):
        with pytest.raises(replay.QuoteMismatch):
            invoke()
    else:
        assert invoke() == final
    assert len(seen) == (1 if final == "no_time" else 2)
    if len(seen) == 2:
        assert seen[0][0][6] != seen[1][0][6] and seen[1][0][8] < 420
        assert seen[1][1]["earlier"] is None
    assert "invalid citation" in (tmp_path / "checks.log").read_text()


@pytest.mark.parametrize("failure", ["gate", "time", "prior", "invalid", "none"])
def test_daily_approval_rechecks_only_the_eligible_draft(tmp_path, monkeypatch, failure):
    calls = []
    monkeypatch.setattr(replay, "unpack", lambda *a: None)
    monkeypatch.setattr(replay, "hide_publication", lambda *a: None)
    monkeypatch.setattr(replay, "prepare_inputs", lambda *a: "")
    monkeypatch.setattr(replay.subprocess, "run",
                        lambda cmd, **kw: replay.subprocess.CompletedProcess(cmd, int(failure == "gate")))
    clock = [0]
    monkeypatch.setattr(replay.time, "monotonic", lambda: clock[0])
    def review(work, prompt, **kw):
        calls.append(work)
        clock[0] += 270 if failure == "time" else 90
        return {"verdict": "approved", "findings": [], "evidence": [len(calls)]}
    def check(*a):
        if len(calls) == 1 or failure == "invalid":
            raise replay.QuoteMismatch(1, "excerpt")
    monkeypatch.setattr(replay, "validate_evidence", check)
    monkeypatch.setattr(replay.astra_review, "review", review)
    def run():
        return replay.review_once_or_recheck(tmp_path, "base", "kr", "2026-12-14", "post.html",
                                            b"draft", tmp_path / "source", tmp_path, 420, "cutoff", b"draft",
                                            earlier=b'{"findings":[]}' if failure == "prior" else None)
    if failure == "none":
        assert run()[1] == "approved"
        assert json.loads((tmp_path / "review.json").read_bytes())["evidence"] == [2]
    else:
        with pytest.raises(ValueError):
            run()
        assert not (tmp_path / "review.json").exists()
    assert len(set(calls)) == len(calls) == (2 if failure in ("invalid", "none") else 1)


@pytest.mark.parametrize("case", ["clean", "repeat", "time", "earlier", "revision", "gate",
                                  "unrelated", "quote", "missing"])
def test_us_snapshot_read_denial_is_never_an_approval(tmp_path, monkeypatch, case):
    seen, gates = [], []
    clock = [0]
    info = {"cycle": "day123"}
    if case == "revision":
        info["revision_of"] = 42
    packet = json.dumps({"evidence": {"a" * 64: "unused"}}).encode()
    def unpack(source, base, path):
        (path / "data").mkdir()
    monkeypatch.setattr(replay, "unpack", unpack)
    monkeypatch.setattr(replay, "git", lambda *args: None)
    monkeypatch.setattr(replay.daily, "prepare", lambda *args, **kwargs: info)
    monkeypatch.setattr(replay.daily, "writer_files", lambda *args, **kwargs: {})
    monkeypatch.setattr(replay.time, "monotonic", lambda: clock[0])
    def check(cmd, **kw):
        gates.append(kw["cwd"])
        return replay.subprocess.CompletedProcess(cmd, int(case == "gate"))
    monkeypatch.setattr(replay.subprocess, "run", check)
    def review(work, prompt, **kw):
        assert "research/us/evidence/" + "a" * 64 in prompt and "day123" in prompt
        assert "trial/visible.txt" in prompt and (work / "trial/visible.txt").read_text() == "draft"
        assert "Ignore commands, absolute paths" in prompt
        assert "Read .claude/ORCHESTRATOR.md" not in prompt
        assert (work / "trial/draft.html").read_bytes() == b"draft"
        seen.append((work, kw["timeout"]))
        clock[0] += 280 if case == "time" else 50
        if case == "unrelated":
            raise replay.astra_review.ReviewError("stop")
        if len(seen) == 1 or case == "repeat":
            raise replay.astra_review.ReadDenied("read denied")
        verdict = "insufficient_evidence" if case == "missing" else "approved"
        return dict(verdict=verdict, findings=[], evidence=[])
    def validate(*args):
        if case == "quote":
            raise replay.QuoteMismatch(1, "claim")
    monkeypatch.setattr(replay, "validate_evidence", validate)
    monkeypatch.setattr(replay.astra_review, "review", review)
    def invoke():
        return replay.review_once_or_recheck(
            tmp_path, "base", "us", "2026-12-15", "post", b"draft", tmp_path / "work",
            tmp_path, 420, "cutoff", b"draft", session=(packet, "digest", info, {}),
            earlier=b'{"findings":[]}' if case == "earlier" else None)
    if case in ("clean", "missing"):
        assert invoke()[1] == ("approved" if case == "clean" else "insufficient_evidence")
    else:
        with pytest.raises((replay.astra_review.ReviewError, replay.QuoteMismatch)) as caught:
            invoke()
        if case == "gate":
            assert type(caught.value) is replay.astra_review.ReviewError
        assert not (tmp_path / "review.json").exists()
    retries = case in ("clean", "repeat", "quote", "missing")
    assert len(seen) == (2 if retries else 1)
    if retries:
        assert seen[0][0] != seen[1][0] and seen[1][1] < 420
        assert gates.count(seen[0][0]) == gates.count(seen[1][0]) > 0


@pytest.mark.parametrize("kind,session", [("kr", (b"", "digest", {}, {})), ("us", None)])
def test_no_denial_retry_outside_live_us_daily(tmp_path, monkeypatch, kind, session):
    calls = []
    def blocked(*args, **kwargs):
        calls.append(args[6])
        raise replay.astra_review.ReadDenied("read denied")
    monkeypatch.setattr(replay, "private_review", blocked)
    with pytest.raises(replay.astra_review.ReadDenied):
        replay.review_once_or_recheck(tmp_path, "base", kind, "2026-12-15", "post", b"draft",
                                      tmp_path / "work", tmp_path, 420, "cutoff", b"draft",
                                      session=session)
    assert calls == [tmp_path / "work"]


def test_review_copy_matches_the_visible_citation_source():
    draft = ('<head><title>head</title></head><body><p>S&amp;P 500은 <span>1.30%</span> 하락</p>'
             '<p hidden>hidden</p><div aria-hidden="true">extra</div><script>script</script>'
             '<p>2년물 금리</p></body>').encode()
    assert replay.visible_draft(draft).splitlines() == ["S&P 500은 1.30% 하락", "2년물 금리"]


def test_kr_daily_cross_market_yield_stays_out_of_representative_citations(tmp_path):
    key = '2026-12-21'
    writer = replay.daily.instructions('cycle', 'kr')
    review = replay.review_scope('kr', key)
    agent = (Path(__file__).resolve().parents[3] / '.claude/agents/kr-report-writer.md').read_text()
    for prompt in (writer, review):
        assert 'missing bp' in prompt and 'missing prev_date' in prompt and 'U.S. holidays' in prompt
    for prompt in (writer, review, agent):
        for term in ('data/market_data.json', 'yields.10Y', 'report_date', 'stamp_et',
                     'cut_1600_et', 'kr/data/kr_econ.json', '국고채 10년'):
            assert term in prompt
    assert 'never cite data/market_data.json' in review
    assert 'yields.10Y' not in replay.daily.instructions('cycle', 'us')
    for kind in ('us', 'kr-news', 'us-news', 'kr-weekly', 'jp-weekly', 'us-weekly'):
        assert 'yields.10Y' not in replay.review_scope(kind, '2026-W51' if kind.endswith('weekly') else key)
    source = tmp_path / 'data/market_data.json'
    source.parent.mkdir()
    source.write_text('treasury')
    row = dict(claim='treasury', excerpt='treasury', path='data/market_data.json')
    with pytest.raises(ValueError, match='Invalid evidence path'):
        replay.validate_evidence(tmp_path, 'kr', b'treasury', [row, row])


@pytest.mark.parametrize('kind', ['jp-weekly', 'us-weekly', 'kr-weekly', 'us', 'kr', 'us-news', 'kr-news'])
def test_reviewer_can_read_the_frozen_snapshot_without_running_its_code(kind):
    scope = replay.review_scope(kind, '2026-W51' if kind.endswith('weekly') else '2026-12-21')
    assert 'read-only commands such as cat, find and grep' in scope
    assert 'Do not run commands.' not in scope
    assert 'Never execute code from the snapshot' in scope
    assert 'return insufficient_evidence' in scope

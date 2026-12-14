"""News preflight must start before the public news and any bundled corrections exist."""
import hashlib
import json
import subprocess

import pytest

from scripts.ci import news_snapshot as ns


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root).decode().strip()


DAY = "2026-12-14"
ITEM = f"kr/data/news/{DAY}.json"
BRIEF = f"kr/posts/{DAY}.html"
RECORD = f"verification/kr/{DAY}.json"
TELEGRAM = f"kr/data/telegram/{DAY}.json"
CONTESTED = f"data/contested/kr/{DAY}.json"


def write(root, name, value):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())


def commit(root):
    git(root, "add", ".")
    git(root, "-c", "user.name=test", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "test")
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def example(tmp_path):
    git(tmp_path, "init", "-q", "--template=")
    write(tmp_path, BRIEF, b"brief\n")
    write(tmp_path, ITEM, b'{"items":[]}\n')
    write(tmp_path, "kr/news.json", [])
    digest = lambda path: hashlib.sha256((tmp_path / path).read_bytes()).hexdigest()
    write(tmp_path, RECORD, {"market": "kr", "date": DAY, "summary": {"publish_ok": True, "verified": True},
                             "post": {"path": BRIEF, "sha256": digest(BRIEF)},
                             "inputs": {"files": [{"ref": "repo:" + ITEM, "sha256": digest(ITEM)}]}})
    return tmp_path


def test_source_and_absence_are_bound(example):
    sha = commit(example)
    manifest = ns.snapshot(example, sha, "kr-news", DAY)
    assert ns.select_brief(example, "kr-news", DAY, sha) == sha
    assert manifest[TELEGRAM] is manifest[CONTESTED] is None
    ns.check(example, manifest)
    for name in (ITEM, TELEGRAM, BRIEF, CONTESTED, RECORD, "kr/news.json"):
        path = example / name
        data = path.read_bytes() if path.exists() else None
        write(example, name, b"x")
        with pytest.raises(ValueError):
            ns.check(example, manifest)
        if data is None:
            path.unlink()
        else:
            path.write_bytes(data)
    write(example, "new", b"recollection")
    with pytest.raises(ValueError):
        ns.select_brief(example, "kr-news", DAY, commit(example))


@pytest.mark.parametrize("defect", [ITEM, BRIEF, TELEGRAM, CONTESTED, "trial/news_fixes.json",
                                     "dir/news_fixes.json", "kr/news.json", f"kr/news/{DAY}.html",
                                     f"reviews/prepublish/kr-news/{DAY}.json", f"verification/kr-news/{DAY}.json",
                                     "symlink", "missing_tg", "missing_contested", "invalid_date", "failed"])
def test_bad_evidence_is_not_a_trial(example, defect):
    if defect == "symlink":
        (example / ITEM).unlink()
        (example / ITEM).symlink_to(example / BRIEF)
    elif defect in ("missing_tg", "missing_contested", "invalid_date", "failed"):
        record = json.loads((example / RECORD).read_bytes())
        if defect == "invalid_date":
            record["date"] = "2026-01-01"
        elif defect == "failed":
            record["summary"]["publish_ok"] = False
        else:
            path = TELEGRAM if defect == "missing_tg" else CONTESTED
            record["inputs"]["files"].append({"ref": "repo:" + path, "sha256": "f" * 64})
        write(example, RECORD, record)
    else:
        write(example, defect, [{"key": DAY}])
    with pytest.raises(ValueError):
        ns.snapshot(example, commit(example), "kr-news", DAY)


def test_not_news_and_missing_objects_are_rejected(example):
    with pytest.raises(ValueError):
        ns.snapshot(example, commit(example), "kr", DAY)
    with pytest.raises((ValueError, subprocess.CalledProcessError)):
        ns.snapshot(example, "f"*40, "kr-news", DAY)


def test_quarantined_draft_is_never_approved_even_if_reviewer_misses_issue(example, monkeypatch):
    from scripts.ci import codex_report_replay as replay
    from scripts.ci import report_handoff as handoff

    first = _block("at close 123", g="item")
    raw = b'{"items":[{"guid":"item","summary_ko":"at close 123"}]}'
    write(example, ITEM, raw)
    record = json.loads((example / RECORD).read_bytes())
    record["inputs"]["files"][0]["sha256"] = hashlib.sha256(raw).hexdigest()
    write(example, RECORD, record)
    pin = commit(example)

    def author(root, prompt, result, timeout):
        if (root / "trial/first.html").is_file():
            assert "one factual text replacement" in prompt
            write(root, "trial/news_fixes.json", {"guid": "item", "wrong": "at close", "right": "intraday"})
            write(root, "trial/draft.html", first.replace(b"at close", b"intraday"))
        else:
            write(root, "trial/draft.html", first.replace(b"123</p>", b"123 added link</p>"))
            write(root, "trial/concerns.json", ["item"])

    def judge(source, base, kind, key, original, draft, work, output, *args, **kwargs):
        proposed = kwargs["correction"]
        result = {"verdict": "approved", "findings": [], "articles": []}
        checks = dict.fromkeys(handoff.required_checks(kind), 0)
        if proposed:
            checks["scripts/prepub_review.py"] = 0
        elif catch:
            result = {"verdict": "changes_required", "findings": ["item at close"], "articles": ["item"]}
        write(output, "review.json", result)
        write(output, "failures.log", b"")
        return checks, result["verdict"], output / "review.json"

    monkeypatch.setattr(replay, "codex", author)
    monkeypatch.setattr(replay, "private_review", judge)
    catch = False
    with pytest.raises(RuntimeError, match="Quarantined"):
        replay.replay(example, "kr-news", DAY, pin, example / "failed", 5, 2)
    assert json.loads((example / "failed/replay.json").read_bytes())["review"] != "approved"
    catch = True
    out = example / "success"
    replay.replay(example, "kr-news", DAY, pin, out, 5, 2)
    proof = json.loads((out / "replay.json").read_bytes())
    assert (out / "attempt-1/draft.html").read_bytes() == first
    draft = (out / "attempt-2/draft.html").read_bytes()
    args = (example, "HEAD", "kr-news", DAY, pin, pin, proof, first, draft,
            (out / "attempt-2/review.json").read_bytes(), (out / "attempt-1/review.json").read_bytes())
    first_log = (out / "attempt-1/checks.log").read_bytes()
    assert handoff.verify_news_trial(*args, first_log=first_log) == draft
    with pytest.raises(handoff.Hold):
        handoff.verify_news_trial(*args, first_log=first_log + b"NEWS_CONCERNS=[]\n")
    proof.pop("concerns")
    with pytest.raises(handoff.Hold):
        handoff.verify_news_trial(*args, first_log=first_log)
    proof["concerns"] = ["item"]
    proof.pop("first_attempt")
    with pytest.raises(handoff.Hold):
        handoff.verify_news_trial(*args, first_log=first_log)
    proof.update(json.loads((out / "replay.json").read_bytes()))
    proof["inputs"][TELEGRAM] = "f" * 64
    with pytest.raises(handoff.Hold):
        handoff.verify_news_trial(*args, first_log=first_log)


def test_unrecognized_concern_is_rejected(example):
    from scripts.ci import codex_report_replay as replay
    manifest = ns.snapshot(example, commit(example), "kr-news", DAY)
    write(example, "trial/concerns.json", ["unknown"])
    with pytest.raises(ValueError, match="Unknown"):
        replay.flagged_articles(example / "trial", manifest, 1)


def test_only_explicit_unpublished_retry_receipt_is_tolerated_after_brief(example):
    expected = ns.snapshot(example, commit(example), "kr-news", DAY)
    path = f"reviews/prepublish/kr-news/{DAY}.json"
    receipt = dict(section="kr-news", date=DAY, hold=True, state="timeout", next="retry")
    write(example, path, receipt)
    pin = commit(example)
    assert ns.snapshot(example, pin, "kr-news", DAY, allow_retry=True) == expected
    with pytest.raises(ValueError):
        ns.snapshot(example, pin, "kr-news", DAY)
    write(example, path, dict(receipt, next="person"))
    with pytest.raises(ValueError):
        ns.snapshot(example, commit(example), "kr-news", DAY, allow_retry=True)


def _block(text="장중 A &amp; B &lt; C", g="a"):
    return (f'<div class="news-item" data-news="{g}"><p class="news-head">head</p>'
            f'<p data-summary="{g}">{text}</p></div>').encode()


@pytest.mark.parametrize("defect", ["untouched", "tail", "no_space", "tag", "other", "duplicate", "sibling",
                                     "case", "quotes", "prefix"])
def test_kr_preflight_uses_only_the_canonical_summary(defect):
    data = {"items": [{"guid": "a", "summary_ko": "장중 A & B < C"}]}
    clean = _block()
    doc = {"untouched": clean, "tail": _block("장중 A &amp; B &lt; C 주석이다."),
           "no_space": _block("장중 A &amp; B &lt; C기타"), "tag": _block("장중 A &amp; B &lt; C <i>X</i>"),
           "other": _block(g="b"), "duplicate": clean * 2, "sibling": clean.replace(b"</div>", b"<p>X</p></div>"),
           "case": clean.replace(b"data-summary", b"DATA-SUMMARY"),
           "quotes": clean.replace(b'="a"', b"='a'"), "prefix": _block("장중 A")}[defect]
    if defect in ("untouched", "tail"):
        assert ns.kr_summaries(doc, data, assemble=True) == clean
        assert ns.kr_summaries(clean, data) == clean
    if defect != "untouched":
        with pytest.raises(ValueError):
            ns.kr_summaries(doc, data)
    if defect not in ("untouched", "tail"):
        with pytest.raises(ValueError):
            ns.kr_summaries(doc, data, assemble=True)

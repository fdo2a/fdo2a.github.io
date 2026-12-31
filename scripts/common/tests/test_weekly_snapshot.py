import json
from pathlib import Path

import pytest

from scripts.ci import weekly_snapshot as W

KEY = "2026-W50"
STAMP = "2026-12-12T06:07:00+00:00"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def fixture(root):
    for m, base in (("us", ""), ("kr", "kr/")):
        write(root / (base + "weekly.json"), [])
        write(root / f"{base}data/weekly/{KEY}.json", dict(key=KEY, complete=True, span="weekly",
              start_date="2026-12-07", end_date="2026-12-11"))
    write(root / "data/market_holidays.json", {m: dict(dates=[], valid_through="2026-12-31")
                                              for m in ("us", "kr")})
    write(root / f"data/weekly_ext/{KEY}.json", dict(key=KEY, end_date="2026-12-11"))


@pytest.mark.parametrize("kind", ["kr-weekly", "us-weekly"])
def test_weekly_prepublication_requires_closed_sessions(tmp_path, kind):
    fixture(tmp_path)
    assert W.validate(tmp_path, kind, KEY, STAMP)["end_date"] == "2026-12-11"
    with pytest.raises(ValueError):
        W.validate(tmp_path, kind, KEY, "2026-12-11T01:00:00+00:00")


@pytest.mark.parametrize("path", [".git", f"weekly/{KEY}.html", f"data/weekly_ext/{KEY}.insight.json",
                                 "reviews/prepublish/us-weekly/2026-12-11.json"])
def test_reject_published_answers(tmp_path, path):
    fixture(tmp_path)
    write(tmp_path / path, {})
    with pytest.raises(ValueError):
        W.validate(tmp_path, "us-weekly", KEY, STAMP)


def test_kr_retry_has_own_listing_and_does_not_require_us_diagnosis(tmp_path):
    fixture(tmp_path)
    write(tmp_path / "weekly.json", [dict(key=KEY)])
    (tmp_path / f"data/weekly_ext/{KEY}.json").unlink()
    W.validate(tmp_path, "kr-weekly", KEY, STAMP)
    write(tmp_path / "kr/weekly.json", [dict(key=KEY)])
    with pytest.raises(ValueError):
        W.validate(tmp_path, "kr-weekly", KEY, STAMP)


def test_stale_scorecard_week(tmp_path):
    fixture(tmp_path)
    write(tmp_path / f"data/weekly/{KEY}.json", dict(key="2026-W49"))
    with pytest.raises(ValueError):
        W.validate(tmp_path, "kr-weekly", KEY, STAMP)


def test_writer_cannot_substitute_files(tmp_path):
    (tmp_path / "trial").mkdir()
    (tmp_path / "draft").write_text("not the draft")
    (tmp_path / "trial/body.html").symlink_to(tmp_path / "draft")
    (tmp_path / "trial/meta.json").write_text("{}")
    with pytest.raises(ValueError):
        W.writer_files(tmp_path, "us-weekly")


def test_weekly_mode_is_explicit_and_only_weekly(tmp_path):
    from scripts.ci import codex_report_replay as R
    with pytest.raises(ValueError, match="weekly mode"):
        R.replay(tmp_path, "us", "2026-12-11", "pin", tmp_path, None, 1, weekly_preflight=True)


@pytest.mark.parametrize("change", ["writer", "inputs", "clock", "mode", "published", None])
def test_independent_assembly_must_match(monkeypatch, tmp_path, change):
    from hashlib import sha256
    monkeypatch.setattr(W,"us_sources",lambda *args: "guide")
    reference = dict(guide_sha256=sha256(b"guide").hexdigest(),mode=W.MODE, published=False, as_of=STAMP, writer={"body.html": "original"},
                     inputs={"recap": "expected"})
    mutation = dict(writer={}, inputs={}, as_of="bad", mode="historical", published=True)
    if change:
        key = "as_of" if change == "clock" else change
        reference[key] = mutation[key]
    monkeypatch.setattr(W, "prepare", lambda *a: {"recap": "expected"})
    monkeypatch.setattr(W, "assemble", lambda *a: b"ok" if a[-1] else b"bad")
    monkeypatch.setattr(W, "digests", lambda *a: {"recap": "expected"})
    if change:
        with pytest.raises(ValueError):
            W.verify(tmp_path, "us-weekly", KEY, STAMP, reference, b"ok")
    else:
        assert W.verify(tmp_path, "us-weekly", KEY, STAMP, reference, b"ok") == reference["inputs"]


def test_revise_and_receive_both_us_assemblies(tmp_path, monkeypatch):
    from scripts.ci import codex_report_replay as R, report_handoff as H
    restored = []
    monkeypatch.setattr(W, "restore_close", lambda *args: restored.append(args[1]))
    monkeypatch.setattr(W, "us_sources", lambda *args: "unique test source guide")
    pin = "1"*40
    monkeypatch.setattr(R, "git", lambda root, *args: STAMP if args[0] == "show" else pin)
    monkeypatch.setattr(R, "unpack", lambda *a: None)
    monkeypatch.setattr(R, "prepare_inputs", lambda *a, **kw: "prepared")
    monkeypatch.setattr(W, "prepare", lambda *a: {})
    monkeypatch.setattr(W, "assemble", lambda work, kind, key, fields: fields["body.html"].encode())
    monkeypatch.setattr(R.subprocess, "run", lambda cmd, **kw: R.subprocess.CompletedProcess(cmd, 0))

    def author(work, prompt, result, timeout):
        assert "unique test source guide" in prompt
        body = work / "trial/body.html"
        if body.exists():
            assert body.read_bytes() == (work / "trial/first.html").read_bytes() == b"first"
            body.write_text("corrected")
        else:
            body.write_text("first")
            (work / "trial/meta.json").write_text("{}")

    def review(work, prompt, **kw):
        assert "unique test source guide" in prompt
        revised = (work / "trial/draft.html").read_bytes() == b"corrected"
        return dict(verdict="approved" if revised else "changes_required", findings=[])

    monkeypatch.setattr(R, "codex", author)
    monkeypatch.setattr(R.astra_review, "review", review)
    out = tmp_path / "result"
    R.replay(tmp_path, "us-weekly", KEY, pin, out, 10, 2, weekly_preflight=True)
    proof = json.loads((out / "replay.json").read_bytes())
    files = [out / f"attempt-{i}/{name}" for name, i in
             (("draft.html", 1), ("draft.html", 2), ("review.json", 2), ("review.json", 1))]
    args = (tmp_path, "us-weekly", KEY, pin, pin, proof, *(f.read_bytes() for f in files))
    assert H.verify_weekly_trial(*args) == b"corrected"
    assert restored == [pin]*6
    original = proof["guide_sha256"]
    proof["guide_sha256"] = "substituted"
    with pytest.raises(H.Hold):
        H.verify_weekly_trial(*args)
    proof["guide_sha256"] = original
    proof["first_attempt"]["writer"]["body.html"] = "substituted"
    with pytest.raises(H.Hold):
        H.verify_weekly_trial(*args)


@pytest.mark.parametrize("stamp,ok", [
    ("2026-12-12T06:07:00Z", True), (STAMP, True),
    ("2026-12-12T06:07:01Z", False), ("2026-12-12T06:07:00", False),
    ("2026-12-12T06:07:00+09:00", False), ("2026-12-12T06:07:00ZZ", False), (None, False)])
def test_git_utc_spelling_at_receipt(monkeypatch, tmp_path, stamp, ok):
    record = dict(mode=W.MODE, published=False, as_of=stamp, writer={}, inputs={})
    monkeypatch.setattr(W, "prepare", lambda *a: {})
    if ok:
        assert W.verify(tmp_path, "kr-weekly", KEY, STAMP, record, b"body") == {}
    else:
        with pytest.raises(ValueError):
            W.verify(tmp_path, "kr-weekly", KEY, STAMP, record, b"body")


def test_git_utc_spelling_reverse(monkeypatch, tmp_path):
    record = dict(mode=W.MODE, published=False, as_of=STAMP, writer={}, inputs={})
    monkeypatch.setattr(W, "prepare", lambda *a: {})
    assert W.verify(tmp_path, "kr-weekly", KEY, "2026-12-12T06:07:00Z", record, b"body") == {}


def test_weekly_source_guide(tmp_path):
    from hashlib import sha256
    raw=b"original evidence"
    name=sha256(raw).hexdigest()
    for p in ["research/us/evidence","data/weekly_ext","data/weekly"]:
        (tmp_path/p).mkdir(parents=True,exist_ok=True)
    def save(path,obj):
        (tmp_path/path).write_text(json.dumps(obj))
    save(f"data/weekly/{KEY}.json",{"start_date":"2026-12-07","end_date":"2026-12-11"})
    save(f"data/weekly_ext/{KEY}.json",{"jgb":[{"date":"2026-12-08","2Y":1.2}],"mof_flows":[{"week_end":"2026-12-05"}]})
    save("data/market_data.json",{"report_date":"2026-12-11","yield_drivers":{"rows":{"hy_spread":{"level":3.76},"real_10y":{"level":2.8}}}})
    save("data/macro_lens.json",{"report_date":"2026-12-11","rows":{"nfci":{"value":-0.422}}})
    save("data/yields_1600.json",{"2026-12-11":{"source":"naver"},"2026-12-14":{"source":"never"}})
    save("research/us/ledger.jsonl",{"report_date":"2026-12-11","sources":[{"snapshot":"evidence/"+name,"sha256":name}]})
    blob=tmp_path/"research/us/evidence"/name
    blob.write_bytes(raw)
    guide=W.us_sources(tmp_path,KEY)
    assert "3.76" in guide and "-0.422" in guide and name in guide
    assert "never" not in guide and "original evidence" not in guide
    alias = tmp_path/"alias"
    alias.symlink_to(tmp_path, target_is_directory=True)
    assert W.us_sources(alias,KEY)==guide
    blob.rename(tmp_path/"saved")
    blob.symlink_to(tmp_path/"saved")
    with pytest.raises(ValueError): W.us_sources(tmp_path,KEY)
    blob.unlink()
    with pytest.raises(ValueError): W.us_sources(tmp_path,KEY)
    blob.write_bytes(b"modified")
    with pytest.raises(ValueError): W.us_sources(tmp_path,KEY)


def test_japan_preflight_rebuilds_diagnostic_and_news(tmp_path, monkeypatch):
    from scripts.ci import weekly_snapshot as W
    from scripts.ci.report_handoff import required_checks
    assert "jp-weekly" in W.KINDS
    assert required_checks("jp-weekly") == {"scripts/check_japan.py", "scripts/check_style.py",
                                            "scripts/check_readability.py"}
    (tmp_path / "japan/data").mkdir(parents=True)
    (tmp_path / "japan/data/calendar.json").write_text('{"events":[]}')
    (tmp_path / "japan/posts.json").write_text("[]")
    (tmp_path / "data/weekly_ext").mkdir(parents=True)
    (tmp_path / "data/weekly_ext/2026-W50.json").write_text("{}")
    (tmp_path / "data/market_holidays.json").write_text('{"jp":{"valid_through":"2027-12-31","dates":[]}}')
    calls = []
    def run(work, *args):
        calls.append(args)
        if "diag" in args:
            for ext in (".json", ".news.json"):
                (work / f"japan/data/2026-W50{ext}").write_text("{}")
    monkeypatch.setattr(W, "run", run)
    args = (tmp_path, "jp-weekly", "2026-W50", "2026-12-14T21:00:00+09:00")
    with pytest.raises(ValueError, match="MOF"):
        W.prepare(*args[:3], "2026-12-13T21:00:00+09:00")
    assert set(W.prepare(*args)) == {"japan/data/2026-W50.json", "japan/data/2026-W50.news.json",
                                     "data/weekly_ext/2026-W50.json"}
    assert calls == [("scripts/ci/snapshot_ready.py", "japan", "--key", "2026-W50", "--end", "2026-12-11"),
                     ("scripts/build_japan_weekly.py", "diag", "--key", "2026-W50")]
    (tmp_path / "japan/posts.json").write_text('[{"key":"2026-W50"}]')
    with pytest.raises(ValueError):
        W.prepare(*args)
    (tmp_path / "japan/posts.json").write_text("[]")
    (tmp_path / "japan/posts").mkdir()
    (tmp_path / "japan/posts/2026-W50.html").touch()
    with pytest.raises(ValueError):
        W.prepare(*args)


def test_japan_upcoming_uses_the_frozen_tokyo_time_instead_of_friday():
    events = [{"date": "2026-12-14", "time_jst": "08:50"},
              {"date": "2026-12-14", "time_jst": None},
              {"date": "2026-12-17", "time_jst": None},
              {"date": "2026-12-28", "time_jst": "08:50"},
              {"date": "2026-12-29", "time_jst": "08:50"}]
    assert W.japan_upcoming(events, "2026-12-13T23:49:00+00:00") == [events[0], *events[2:4]]
    assert W.japan_upcoming(events, "2026-12-14T08:50:00+09:00") == events[2:4]
    assert W.japan_upcoming(events, "2026-12-14T23:12:46+09:00") == events[2:4]


def japan_hold(root, **changes):
    from scripts import prepub_review as pub
    path = root / "reviews/prepublish/jp-weekly/2026-12-11.json"
    write(root / "japan/posts.json", [])
    write(root / "data/market_holidays.json", {"jp": dict(dates=[], valid_through="2026-12-31")})
    obj, _ = pub._hold_rec("jp-weekly", "2026-12-11", "jp-weekly-2026-12-11-0123456789ab",
                           "recovery_needed", (0, None), True)
    obj.update(changes)
    path.parent.mkdir(parents=True)
    path.write_text(pub._dumps(obj))
    return path


def test_japan_archived_hold_only(tmp_path, monkeypatch):
    path = japan_hold(tmp_path)
    monkeypatch.setattr(W, "run", lambda *a: None)
    W.validate(tmp_path, "jp-weekly", KEY, "2026-12-15T00:00:00+09:00")
    assert not path.exists()


@pytest.mark.parametrize("change", [dict(section="us-weekly"), dict(date="2026-12-04"),
    dict(request_id="jp-weekly-2026-12-04-0123456789ab"), dict(request_id=None),
    dict(state="reviewed"), dict(hold=False), dict(facts_done=True), dict(final_sha256="a"*64),
    dict(next="retry"), dict(reason="unexpected")])
def test_japan_ambiguous_review_stays_blocked(tmp_path, change):
    path = japan_hold(tmp_path, **change)
    with pytest.raises(ValueError, match="Unexpected weekly receipt"):
        W.validate(tmp_path, "jp-weekly", KEY, "2026-12-15T00:00:00+09:00")
    assert path.exists()


@pytest.mark.parametrize("other", [".git", "japan/posts/2026-W50.html", "japan/posts.json",
     "verification/jp-weekly/2026-12-11.json", "symlink", "duplicate"])
def test_japan_hold_never_masks_publication(tmp_path, other):
    path = japan_hold(tmp_path)
    if other == "symlink":
        path.rename(tmp_path / "real")
        path.symlink_to(tmp_path / "real")
    elif other == "duplicate":
        path.write_text('{"state":"reviewed",' + path.read_text()[1:])
    else:
        write(tmp_path / other, [dict(key=KEY)])
    with pytest.raises(ValueError):
        W.validate(tmp_path, "jp-weekly", KEY, "2026-12-15T00:00:00+09:00")
    assert path.exists()

@pytest.mark.parametrize("initial", [True, False])
def test_readiness_cannot_create_or_replace_review(tmp_path, monkeypatch, initial):
    path = japan_hold(tmp_path)
    if not initial:
        path.unlink()
    monkeypatch.setattr(W, "run", lambda *a: write(path, dict(state="reviewed")))
    with pytest.raises(ValueError, match="receipt"):
        W.validate(tmp_path, "jp-weekly", KEY, "2026-12-15T00:00:00+09:00")
    assert path.exists()


@pytest.mark.parametrize("missing", [".json", ".news.json"])
def test_diagnostic_needs_both_new_outputs(tmp_path, monkeypatch, missing):
    japan_hold(tmp_path)
    files = {ext: tmp_path / f"japan/data/{KEY}{ext}" for ext in (".json", ".news.json")}
    for p in files.values():
        write(p, {})
    def run(work, *args):
        if "diag" in args:
            for ext, p in files.items():
                if ext != missing:
                    write(p, {})
    monkeypatch.setattr(W, "run", run)
    with pytest.raises(ValueError, match="fresh weekly output"):
        W.prepare(tmp_path, "jp-weekly", KEY, "2026-12-15T00:00:00+09:00")


def test_late_us_week_uses_complete_close_from_pinned_history_only(tmp_path):
    import subprocess
    from scripts.ci.codex_report_replay import unpack
    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=test", "-c", "user.email=t@example.org",
                                        *args], cwd=tmp_path, text=True).strip()
    def commit(day):
        write(tmp_path/"data/market_data.json", dict(report_date=day, complete=True))
        write(tmp_path/"data/macro_lens.json", dict(report_date=day))
        write(tmp_path/"data/2026-12-11.json", day)
        git("add", "data")
        git("commit", "-qm", day)
        return git("rev-parse", "HEAD")
    git("init", "-q")
    fixture(tmp_path)
    close = commit("2026-12-11")
    pin = commit("2026-12-14")
    commit("2026-12-15")
    tree = tmp_path/"work"
    tree.mkdir()
    unpack(tmp_path, pin, tree)
    def restore(ref):
        W.restore_close(tmp_path, ref, tree, "us-weekly", KEY)
    with pytest.raises(ValueError):
        restore(git("commit-tree", git("rev-parse", pin+"^{tree}"), "-m", "isolated"))
    restore(pin)
    assert (tree/"data/macro_lens.json").read_text() == git("show", close+":data/macro_lens.json")
    assert json.loads((tree/"data/market_data.json").read_bytes())["report_date"] == "2026-12-11"
    assert json.loads((tree/"data/2026-12-11.json").read_bytes()) == "2026-12-14"
    assert not git("status", "--porcelain", "--", "data")
    (tree/"data/market_data.json").unlink()
    (tree/"data/market_data.json").symlink_to(tmp_path/"data/market_data.json")
    with pytest.raises(ValueError):
        restore(pin)

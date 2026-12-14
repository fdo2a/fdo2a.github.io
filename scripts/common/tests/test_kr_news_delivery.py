from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile

import pytest

from scripts.ci import kr_news_delivery as D
from scripts.ci.report_handoff import Hold


def request():
    return dict(delivery="d"*32, day="2026-12-14", pin="a"*40, workflow="b"*40, since="2026-12-14T09:32:06Z")


def package(bad=None):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("delivery.txt", "d"*32 if bad != "nonce" else "e"*32)
        archive.writestr("replay.json", json.dumps(dict(attempt=2)))
        for i in [1, 2]:
            for kind in ["draft.html", "review.json", "checks.log"]:
                if bad == "missing" and i == 2 and kind == "review.json":
                    continue
                archive.writestr(f"attempt-{i}/{kind}", "content")
        if bad == "extra":
            archive.writestr("other", "content")
    return stream.getvalue()


@pytest.mark.parametrize("bad", ["extra", "missing", "nonce", "digest", "size", "bad_zip", None])
def test_only_one_exact_private_archive(bad):
    data = package(bad)
    if bad == "size":
        data = b"X" * 1000001
    elif bad == "bad_zip":
        data = b"not a zip"
    digest = sha256(data).hexdigest() if bad != "digest" else "0"*64
    if not bad:
        assert D.unpack_result(data, digest, request())["attempt-1/draft.html"] == b"content"
    else:
        with pytest.raises(Hold):
            D.unpack_result(data, digest, request())


@pytest.mark.parametrize("bad", ["duplicate", "attempt", "workflow", "before", "branch", "event", "failure", None])
def test_pin_job_and_prohibit_reuse(bad):
    r = request()
    row = dict(id=1, display_title=D.title(r), status="completed", conclusion="success", run_attempt=1,
               head_branch="main", event="workflow_dispatch", head_sha=r["workflow"],
               created_at="2026-12-14T09:33:34Z", path=".github/workflows/codex-report-replay.yml")
    if bad == "duplicate":
        with pytest.raises(Hold):
            D.match([row, row], r)
    elif bad:
        row.update({"attempt":dict(run_attempt=2), "workflow":dict(head_sha="f"*40),
                    "before":dict(created_at="2026-12-14T08:00:00Z"), "branch":dict(head_branch="old"),
                    "event":dict(event="push"), "failure":dict(conclusion="failure")}[bad])
        with pytest.raises(Hold):
            D.match([row], r)
    else:
        assert D.match([row], r) == row and D.match([], r) is None


def test_lease_must_survive_until_delivery(tmp_path, monkeypatch):
    request_body = dict(request(), deadline=10**11)
    (tmp_path / "request.json").write_text(json.dumps(request_body))
    calls = []
    def current(*args):
        if calls:
            raise Hold("no longer owner")
        calls.append("verified")
    monkeypatch.setattr(D, "current", current)
    monkeypatch.setattr(D, "worker_version", lambda *a: None)
    monkeypatch.setattr(D, "lookup", lambda r: {"status": "completed"})
    monkeypatch.setattr(D, "receive", lambda *a: {})
    monkeypatch.setattr(D, "candidate", lambda *a: {"draft.html": b"approved"})
    with pytest.raises(Hold):
        D.finish(tmp_path, request_body["day"], False)
    assert not (tmp_path / "draft.html").exists()


def test_late_result_does_not_deliver(tmp_path, monkeypatch):
    (tmp_path / "request.json").write_text(json.dumps(dict(request(), deadline=0)))
    monkeypatch.setattr(D, "current", lambda *a: None)
    monkeypatch.setattr(D, "lookup", lambda *a: pytest.fail("expired"))
    with pytest.raises(Hold):
        D.finish(tmp_path, request()["day"], False)


def test_same_weekly_and_daily_schedules_do_not_enable_other_news():
    doc = (D.ROOT / ".claude/KR_ORCHESTRATOR.md").read_text().split("## STEP 3.5", 1)[1].split("## STEP 4", 1)[0]
    assert "kr_news_delivery start" in doc and "kr_news_delivery verify" in doc
    assert "subagent_type" not in doc
    for name in ["ORCHESTRATOR", "WEEKLY_ORCHESTRATOR"]:
        assert "kr_news_delivery start" not in (D.ROOT / f".claude/{name}.md").read_text()


def test_no_write_through_linked_directory(tmp_path, monkeypatch):
    folder = tmp_path / "request"
    folder.mkdir()
    (folder / "request.json").write_text(json.dumps(dict(request(), deadline=10**11)))
    (folder / "original").symlink_to(tmp_path, target_is_directory=True)
    monkeypatch.setattr(D, "current", lambda *a: None)
    monkeypatch.setattr(D, "worker_version", lambda *a: None)
    monkeypatch.setattr(D, "lookup", lambda r: {"status": "completed"})
    monkeypatch.setattr(D, "receive", lambda *a: {})
    monkeypatch.setattr(D, "candidate", lambda *a: {"original/news/sample.json": b"approved"})
    with pytest.raises(Hold, match="Unexpected candidate path"):
        D.finish(folder, request()["day"], False)
    assert not (tmp_path / "news").exists()

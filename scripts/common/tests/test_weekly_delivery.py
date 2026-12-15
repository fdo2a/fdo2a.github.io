from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile

import pytest

from scripts.ci import weekly_delivery as D
from scripts.ci.report_handoff import Hold


def request():
    return dict(delivery="d"*32, key="2026-W50", kind="kr-weekly", pin="a"*40, workflow="b"*40, since="2026-12-14T09:32:06Z")


def package(bad=None):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("delivery.txt", "d"*32 if bad != "nonce" else "e"*32)
        archive.writestr("replay.json", json.dumps(dict(attempt=2, key="2026-W50", kind="kr-weekly", input_commit="a"*40, mode="private_weekly_preflight", published=False, harness_commit=D.AUTHOR)))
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


@pytest.mark.parametrize("changed", [dict(key="2026-W49"), dict(kind="us-weekly"), dict(pin="f"*40)])
def test_wrong_weekly_receipt(changed):
    data = package()
    with pytest.raises(Hold):
        D.unpack_result(data, sha256(data).hexdigest(), dict(request(), **changed))


def test_remote_drift_or_superseded_lease(monkeypatch):
    monkeypatch.setattr(D, "renew", lambda key: None)
    monkeypatch.setattr(D, "remote_head", lambda: "e"*40)
    with pytest.raises(Hold):
        D.current(request())
    monkeypatch.setattr(D, "renew", lambda key: (_ for _ in ()).throw(Hold("lost")))
    with pytest.raises(Hold, match="lost"):
        D.current(request())


def test_timeout_blocks_any_receipt(tmp_path, monkeypatch):
    (tmp_path / "request.json").write_text(json.dumps(dict(request(), deadline=0)))
    monkeypatch.setattr(D, "lookup", lambda *_: pytest.fail("expired"))
    monkeypatch.setattr(D, "current", lambda *_: None)
    with pytest.raises(Hold):
        D.finish(tmp_path, "kr-weekly", "2026-W50", "finish")


@pytest.mark.parametrize("defect", ["wrong reviewer", "changed post", "missing approval", "moved", None])
def test_last_version_before_push(monkeypatch, defect):
    r = request()
    html = b"approved"
    rec = dict(section="kr-weekly", date="2026-12-11", author="codex", reviewer="claude",
               facts_done=True, state="reviewed", final_sha256=sha256(html).hexdigest())
    if defect == "wrong reviewer":
        rec["reviewer"] = "codex"
    if defect == "missing approval":
        rec["facts_done"] = False
    def show(root, command, path):
        assert command == "show"
        if path.endswith(".html"):
            return b"changed" if defect == "changed post" else html
        return json.dumps(rec).encode()
    monkeypatch.setattr(D, "git", lambda *args: "b"*40 if defect == "moved" else r["pin"])
    monkeypatch.setattr(D.ns, "_git", show)
    for phase in ["staged", "committed"]:
        if defect is None:
            D.confirm_bytes(r, {"draft.html": html}, {}, phase)
        else:
            with pytest.raises(Hold):
                D.confirm_bytes(r, {"draft.html": html}, {}, phase)


def test_missing_role_is_never_enabled(tmp_path, monkeypatch):
    p = tmp_path / "roles.json"
    p.write_text('{"kr-weekly":true,"us-weekly":"false"}')
    monkeypatch.setattr(D, "CONFIG", p)
    assert D.enabled("kr-weekly") and not D.enabled("us-weekly") and not D.enabled("kr-news")


def test_real_renew_without_lease_stops_both_markets(tmp_path, monkeypatch):
    import shutil
    import subprocess
    subprocess.run(["git", "init", "-q", "--template="], cwd=tmp_path, check=True)
    folder = tmp_path / "scripts/ci"
    folder.mkdir(parents=True)
    shutil.copy(D.ROOT / "scripts/ci/run_lock.sh", folder)
    monkeypatch.setattr(D, "ROOT", tmp_path)
    monkeypatch.setattr(D, "command", lambda: D.renew("2026-W50"))
    assert D.main() == 12
    monkeypatch.setattr(D, "command", lambda: (_ for _ in ()).throw(Hold("unavailable")))
    assert D.main() == 10


def test_existing_approval_can_be_checked_after_other_market(tmp_path, monkeypatch):
    (tmp_path / "request.json").write_text(json.dumps(dict(request(), deadline=100)))
    (tmp_path / "draft.html").write_bytes(b"approved")
    monkeypatch.setattr(D.time, "time", lambda: 200)
    monkeypatch.setattr(D, "current", lambda *_: None)
    monkeypatch.setattr(D, "lookup", lambda *_: dict(status="completed"))
    monkeypatch.setattr(D, "worker_version", lambda *_: None)
    monkeypatch.setattr(D, "receive", lambda *_: {})
    monkeypatch.setattr(D, "candidate", lambda *_: ({"draft.html": b"approved"}, {}))
    monkeypatch.setattr(D, "confirm_bytes", lambda *_: None)
    assert D.finish(tmp_path, "kr-weekly", "2026-W50", "staged") == 0
    with pytest.raises(Hold):
        D.finish(tmp_path, "kr-weekly", "2026-W50", "finish")

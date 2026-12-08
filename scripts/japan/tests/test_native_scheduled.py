from base64 import b64encode
import hashlib
import io
import json
from zipfile import ZipFile

import pytest

from scripts import jp_native_scheduled as S
from scripts.japan import native_dispatch as dispatch, native_handoff as handoff
from scripts.prepub.submit import SubmitError


def test_dispatch_uses_the_pinned_site_and_data_commits(monkeypatch):
    sent = []
    monkeypatch.setattr(dispatch, "workflow_blob", lambda ref: "workflow-blob")
    monkeypatch.setattr(dispatch, "api", lambda *args, **kwargs: sent.append(kwargs["data"]))
    request = {"schedule_run_id": "jpd-2026-12-07-1-222", "script_commit": "a" * 40, "input_commit": "b" * 40}
    assert dispatch.dispatch(request, "c" * 40) == "workflow-blob"
    assert sent == [{"ref": "main", "inputs": {
        "run_id": request["schedule_run_id"], "request_sha": "c" * 40,
        "site_sha": "a" * 40, "data_sha": "b" * 40,
    }}]


def _package(files):
    buf = io.BytesIO()
    with ZipFile(buf, "w") as zip_file:
        for name, data in files.items():
            zip_file.writestr(name, data)
    return buf.getvalue()


@pytest.mark.parametrize("tampered", [False, True])
def test_wait_reads_the_workflow_attested_result_from_github_contents(tampered, monkeypatch, tmp_path):
    run_id = "jpd-2026-12-08-1-2"
    head = "a" * 40
    payload = {name: f"approved {name}\n".encode() for name in handoff.ARTIFACTS}
    archive = _package(payload)
    digest = hashlib.sha256(archive).hexdigest()
    received = archive + b"changed" if tampered else archive
    api_paths = {
        "actions/workflows/jp-native.yml/runs?event=workflow_dispatch&per_page=30": {
            "workflow_runs": [{"display_title": f"Japan native {run_id}", "head_branch": "main", "id": 42}],
        },
        "actions/runs/42": {
            "status": "completed", "conclusion": "success", "head_sha": head, "run_attempt": 2,
        },
        f"contents/.github/workflows/jp-native.yml?ref={head}": {"sha": "expected-workflow"},
        "actions/runs/42/attempts/2/jobs": {"jobs": [{
            "name": "Deliver approved editions", "conclusion": "success",
            "steps": [{"name": f"Store approved ZIP {digest}", "conclusion": "success"}],
        }]},
        "contents/result.zip?ref=jp-native-result-42-2": {
            "type": "file", "encoding": "base64", "size": len(received),
            "content": b64encode(received).decode() + "\n",
        },
    }

    def api(path):
        assert path in api_paths, f"Unexpected endpoint: {path}"
        return api_paths[path]

    monkeypatch.setattr(dispatch, "api", api)
    out = tmp_path / "worker"
    if tampered:
        with pytest.raises(SubmitError, match="does not match the workflow digest"):
            dispatch.wait(run_id, "expected-workflow", out, lambda: None)
        assert not out.exists()
    else:
        assert dispatch.wait(run_id, "expected-workflow", out, lambda: None) == 42
        assert {path.name: path.read_bytes() for path in out.iterdir()} == payload


def test_artifact_allowlist_rejects_other_payloads(tmp_path):
    files = dict.fromkeys(handoff.ARTIFACTS, "approved")
    with pytest.raises(SubmitError, match="unexpected files"):
        dispatch.unpack_result(_package(files | {"source-private.json": "private"}), tmp_path / "bad")
    assert not (tmp_path / "bad").exists()
    dispatch.unpack_result(_package(files), tmp_path / "good")
    assert set(p.name for p in (tmp_path / "good").iterdir()) == set(handoff.ARTIFACTS)


def test_worker_rejects_path_outside_the_research_ledger(tmp_path):
    with pytest.raises(ValueError, match="Unexpected research path"):
        S.replay_research(tmp_path, {}, {"research_delta": {"../data.json": "dHJpYWw="}})
    assert list(tmp_path.iterdir()) == []


def test_previous_macro_uses_legacy_korean_prose_when_it_has_no_macro_marker(tmp_path, monkeypatch):
    monkeypatch.setattr(S.release, "previous_macro", lambda *args, **kwargs: None)
    rel = "japan/daily/2026-12-07.html"
    previous = tmp_path / "root" / rel
    previous.parent.mkdir(parents=True)
    previous.write_text(
        '<section class="card" data-section="comment"><p>인상 보도 이후 엔화 반응은 작았다.</p></section>'
        '<section class="card" data-section="macro"><p>경기동행지수는 올랐다.</p>'
        '<p class="caption">표 설명</p></section>',
        encoding="utf-8",
    )
    rec = {"input_commit": "a" * 40, "previous_daily": rel}
    view = S.previous_macro(tmp_path, tmp_path, rec, "2026-12-08")
    assert view == {"session": "2026-12-07", "path": rel, "lang": "ko",
                    "macro": "경기동행지수는 올랐다.\n인상 보도 이후 엔화 반응은 작았다."}


def test_poll_deadline_survives_a_second_scheduler_invocation(tmp_path, monkeypatch):
    session = "2026-12-07"
    request = {"session": session, "schedule_run_id": "jpd-2026-12-07-1-222"}
    (tmp_path / "native-request.json").write_text(json.dumps(request))
    state = {"workflow": "workflow-blob", "request_sha256": S.N.digest(request), "deadline": 600}
    (tmp_path / "native-dispatch.json").write_text(json.dumps(state))
    monkeypatch.setattr(S, "_renew", lambda *args: None)
    clock = [200]
    monkeypatch.setattr(S.time, "time", lambda: clock[0])
    durations = []

    def still_running(*args, seconds):
        durations.append(seconds)
        raise dispatch.Pending

    monkeypatch.setattr(dispatch, "wait", still_running)
    with pytest.raises(dispatch.Pending):
        S.finish_run(tmp_path, tmp_path, session, 420)
    assert durations == [400]
    clock[0] = 600
    with pytest.raises(ValueError, match="missed the publication deadline"):
        S.finish_run(tmp_path, tmp_path, session, 420)
    assert durations == [400]


def test_finish_can_read_the_same_approval_again_after_an_interrupted_accept(tmp_path, monkeypatch):
    session = "2026-12-08"
    request = {"session": session, "schedule_run_id": "jpd-2026-12-08-1-2"}
    (tmp_path / "native-request.json").write_text(json.dumps(request))
    state = {"workflow": "workflow-blob", "request_sha256": S.N.digest(request), "deadline": 600}
    (tmp_path / "native-dispatch.json").write_text(json.dumps(state))
    monkeypatch.setattr(S, "_renew", lambda *args: None)
    archive = _package(dict.fromkeys(handoff.ARTIFACTS, "approved"))
    monkeypatch.setattr(S.time, "time", lambda: 200)

    def wait(_run_id, _workflow, out, _renew, **_kwargs):
        dispatch.unpack_result(archive, out)
        return 42

    monkeypatch.setattr(dispatch, "wait", wait)
    attempts = []

    def accept(_run_dir, _request, bundle, **_kwargs):
        assert (bundle / "pair.json").read_text() == "approved"
        attempts.append(bundle)
        if len(attempts) == 1:
            raise S.N.Invalid("Interrupted acceptance")

    monkeypatch.setattr(S, "accept", accept)
    published = []
    monkeypatch.setattr(S, "publish_pair", lambda *args: published.append(args) or "published")

    with pytest.raises(S.N.Invalid, match="Interrupted acceptance"):
        S.finish_run(tmp_path, tmp_path, session, 420)
    S.finish_run(tmp_path, tmp_path, session, 420)
    assert len(attempts) == 2
    assert len(published) == 1

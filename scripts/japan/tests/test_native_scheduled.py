import io
import json
from subprocess import CompletedProcess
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


def test_artifact_allowlist_rejects_other_payloads(monkeypatch, tmp_path):
    def package(names):
        buf = io.BytesIO()
        with ZipFile(buf, "w") as z:
            for name in names:
                z.writestr(name, name)
        return buf.getvalue()

    monkeypatch.setattr(dispatch.subprocess, "run", lambda *a, **k: CompletedProcess(a, 0, package(
        [*handoff.ARTIFACTS, "source-private.json"]), b""))
    with pytest.raises(SubmitError, match="unexpected files"):
        dispatch.copy_artifact("private artifact", tmp_path / "bad")
    assert not (tmp_path / "bad").exists()
    monkeypatch.setattr(dispatch.subprocess, "run", lambda *a, **k: CompletedProcess(a, 0, package(
        handoff.ARTIFACTS), b""))
    dispatch.copy_artifact("private artifact", tmp_path / "good")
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

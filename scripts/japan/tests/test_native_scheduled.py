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


def test_private_revision_is_optional_and_bound_to_market_inputs(tmp_path, monkeypatch):
    rec = dict(session='2026-12-21', previous_daily='previous', files={S.G.BOJ_COVERED: 'a', 'news': 'b'}, research={})
    prior = {'macro': '前回'}
    monkeypatch.setattr(S, 'previous_macro', lambda *args: prior)
    monkeypatch.setattr(S, 'ROOT', tmp_path)
    monkeypatch.setattr(S.subprocess, 'run', lambda *a, **kw: type('Checked', (), {'returncode': 0})())
    tmp_path = tmp_path / '_workspace' / 'jpd' / 'jpd-2026-12-21-1-1'
    path = tmp_path / 'native-revision.json'
    assert S.load_revision(tmp_path, rec) == {}
    covered = tmp_path / 'root' / S.G.BOJ_COVERED
    covered.parent.mkdir(parents=True)
    covered.write_text(json.dumps({'keys': ['presser'], 'input_commit': 'x'}))
    ledger = tmp_path / 'root' / S.G.RESEARCH_LEDGER
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_bytes(b'cycle')
    seed = dict(session=rec['session'], files_sha256=S.revision_digest(tmp_path, rec, prior),
                rejected_draft={'yen': '東京時間の観測値', 'comment': '{{broker_dir_1}}の判断'}, review_required_changes='比較時点を確認する。')
    path.write_text(json.dumps(seed))
    path.chmod(0o644)
    with pytest.raises(S.N.Invalid):
        S.load_revision(tmp_path, rec)
    path.chmod(0o600)
    path.write_bytes(b'x'*96_001)
    with pytest.raises(S.N.Invalid):
        S.load_revision(tmp_path, rec)
    path.write_text(json.dumps(seed))
    rec['files'][S.G.BOJ_COVERED] = 'new'
    assert S.load_revision(tmp_path, rec) == {'revision': seed}
    import shutil
    other = tmp_path.with_name('jpd-2026-12-21-2-2')
    (tmp_path / 'inputs.json').write_text(json.dumps(rec))
    shutil.copytree(tmp_path, other)
    assert S.load_revision(other, rec) == {'revision': seed}
    monkeypatch.setattr(S, 'request_for', lambda folder, *a: {'script_commit': 'v', 'session': rec['session'],
                                                            **S.load_revision(folder, rec)})
    submitted = S.request_for(other)
    other_path = other / path.name
    other_path.write_text(json.dumps(seed | {'review_required_changes': '変更'}))
    with pytest.raises(S.N.Invalid, match='inputs changed'):
        S.accept(other, submitted, other)
    other_path.unlink()
    with pytest.raises(S.N.Invalid, match='inputs changed'):
        S.accept(other, submitted, other)
    assert set(S.revision_feedback(seed, tmp_path, rec, prior)) == {'rejected_draft', 'review_required_changes'}
    for changes in [dict(session='2026-12-20'), dict(evidence={}), dict(rejected_draft={'news_body': 'raw'}),
                    dict(rejected_draft={'yen': 'a'*5000}), dict(rejected_draft={'yen': 'a\nb'}), dict(review_required_changes='')]:
        with pytest.raises(S.N.Invalid):
            S.revision_feedback(seed | changes, tmp_path, rec, prior)
    with pytest.raises(S.N.Invalid):
        S.revision_feedback(seed, tmp_path, rec, {})
    ledger.write_bytes(b'changed')
    with pytest.raises(S.N.Invalid):
        S.load_revision(tmp_path, rec)
    ledger.write_bytes(b'cycle')
    covered.write_text(json.dumps({'keys': []}))
    with pytest.raises(S.N.Invalid):
        S.load_revision(tmp_path, rec)
    path.write_text('{"a":1,"a":2}')
    with pytest.raises(S.N.Invalid):
        S.load_revision(tmp_path, rec)
    path.unlink()
    path.symlink_to(covered)
    with pytest.raises(S.N.Invalid):
        S.load_revision(tmp_path, rec)


def test_repeat_submit_preserves_first_request(tmp_path, monkeypatch):
    monkeypatch.setattr(S, '_renew', lambda *a: None)
    monkeypatch.setattr(S.release, '_git', lambda *a: b'commit')
    monkeypatch.setattr(S, 'request_for', lambda *a: {'different': True})
    request = tmp_path / 'native-request.json'
    request.write_text('{}')
    (tmp_path / 'native-dispatch.json').write_text('{}')
    with pytest.raises(S.N.Invalid):
        S.submit_run(tmp_path, tmp_path, '2026-12-21', 'commit')
    assert request.read_text() == '{}'

    (tmp_path / 'native-dispatch.json').unlink()
    with pytest.raises(S.N.Invalid):
        S.write_request(tmp_path, {'different': True})
    assert request.read_text() == '{}'
    request.unlink()
    S.write_request(tmp_path, {'private': True})
    assert not request.stat().st_mode & 0o077


@pytest.mark.parametrize('with_seed', [False, True])
def test_worker_still_starts_new_authoring_with_its_own_evidence(tmp_path, monkeypatch, with_seed):
    from types import SimpleNamespace
    from scripts.japan import native_sources
    source = tmp_path / 'source.json'
    source.write_text('{}')
    rec = dict(session='2026-12-21', files={}, previous_daily=None, research={}, input_commit='a'*40)
    req = dict(session=rec['session'], input_commit='a'*40, script_commit='b'*40,
               schedule_run_id='test-run', research_ledger_sha256='c'*64)
    run = tmp_path / 'test-run'
    ledger = run / 'root' / S.G.RESEARCH_LEDGER
    ledger.parent.mkdir(parents=True)
    ledger.write_bytes(b'cycle')
    monkeypatch.setattr(S.G, 'pin', lambda *a, **kw: rec)
    monkeypatch.setattr(S, 'replay_research', lambda *a: None)
    monkeypatch.setattr(S.N.J, 'snapshot_path', lambda *a: source)
    monkeypatch.setattr(S.N.J, 'news_path', lambda *a: source)
    monkeypatch.setattr(S, 'previous_macro', lambda *a: None)
    monkeypatch.setattr(native_sources, 'collect_daily', lambda *a: {'data': 'fresh'})
    monkeypatch.setattr(S.N, 'load_daily', lambda _, session, packet, prior:
                        SimpleNamespace(keys=['yen'], packet=packet))
    draft = {'yen': '東京時間の観測値'}
    if with_seed:
        req['revision'] = dict(session=rec['session'], files_sha256=S.revision_digest(run, rec, None),
                               rejected_draft=draft, review_required_changes='時刻を確認する。')
    def build(daily, out, models, commit, *, request, feedback):
        assert daily.packet == {'data': 'fresh'} and request == S.identity(req)
        assert feedback == (dict(rejected_draft=draft, review_required_changes='時刻を確認する。') if with_seed else None)
        raise S.N.Invalid('review blocked')
    monkeypatch.setattr(S.flow, 'build', build)
    with pytest.raises(S.N.Invalid, match='review blocked'):
        S.work(tmp_path, req, tmp_path, tmp_path / 'out', models=object())
    assert not list((tmp_path / 'out').iterdir())


@pytest.mark.parametrize('expire_at', ['wait', 'accept'])
def test_queue_budget_never_renews_an_existing_deadline(tmp_path, monkeypatch, expire_at):
    req = dict(session='2026-12-21', schedule_run_id='run')
    state = dict(workflow='workflow', request_sha256=S.N.digest(req), deadline=600)
    (tmp_path / 'native-request.json').write_text(json.dumps(req))
    (tmp_path / 'native-dispatch.json').write_text(json.dumps(state))
    now = [200]
    monkeypatch.setattr(S, '_renew', lambda *a: None)
    monkeypatch.setattr(S.time, 'time', lambda: now[0])
    def wait(*a, seconds):
        assert seconds == 400
        if expire_at == 'wait':
            now[0] = 600
    def accept(*a, **kwargs):
        assert expire_at == 'accept'
        now[0] = 601
    monkeypatch.setattr(dispatch, 'wait', wait)
    monkeypatch.setattr(S, 'accept', accept)
    monkeypatch.setattr(S, 'publish_pair', lambda *a: pytest.fail('expired publication'))
    with pytest.raises(S.N.Invalid, match='deadline'):
        S.finish_run(tmp_path, tmp_path, req['session'], 420)
    assert dispatch.ATTEMPT_LIMIT == (42 + 42 + 5 + 2)*60


def test_reserve_the_git_push_timeout(monkeypatch):
    monkeypatch.setattr(S.time, 'time', lambda: 100)
    with pytest.raises(S.N.Invalid, match='deadline'):
        S.check_deadline(190, reserve=S.PUSH_TIMEOUT)
    S.check_deadline(191, reserve=S.PUSH_TIMEOUT)


def test_bilingual_draft_only_contains_proposed_prose(monkeypatch, tmp_path):
    monkeypatch.setattr(S, 'revision_digest', lambda *a: 'pin')
    keys = [*S.N.BASE_FIELDS, 'news_head', 'news_body', 'hypothesis_0', 'boj_intro_0', 'boj_quote_0_a']
    ja, ko = dict.fromkeys(keys, '原稿'), dict.fromkeys(keys, '원고')
    seed = dict(type='paired_draft', session='2026-12-21', files_sha256='pin', ja=ja, ko=ko)
    def validate(change):
        return S.revision_feedback(seed | change, tmp_path, {'session': seed['session']}, {})
    assert validate({}) == {'paired_draft': {'ja': ja, 'ko': ko}}
    for bad in [{'approvals': {}}, {'ja': ja | {'news_body': '<html>'}}, {'files_sha256': 'changed'},
                {'ko': {}}, {'ko': ko | {'extra': 'x'}}, {'ja': ja | {'sources': 'x'}, 'ko': ko | {'sources': 'x'}}]:
        with pytest.raises(S.N.Invalid):
            validate(bad)
    with pytest.raises(S.N.Invalid):
        json.loads('{"ja": {}, "ja": {}}', object_pairs_hook=S.unique)


@pytest.mark.parametrize('issue', [
    None, 'steps', 'missing', 'extra_job', 'retry', 'title', 'repo', 'failed_review', 'expired',
    'replaced', 'wrong_run', 'duplicate', 'spoof', 'corrupt', 'oversize', 'race', 'symlink',
])
def test_recover_only_a_verified_upload_when_delivery_never_started(tmp_path, monkeypatch, issue):
    from zipfile import ZipInfo
    buf = io.BytesIO()
    with ZipFile(buf, 'w') as z:
        for name in handoff.ARTIFACTS:
            entry = ZipInfo(name)
            if issue == 'symlink':
                entry.external_attr = 0o120777 << 16
            z.writestr(entry, 'approved')
    data = buf.getvalue()
    sha = hashlib.sha256(data).hexdigest()
    repo = dict(full_name=dispatch.REPO, id=8)
    worker = dict(id=42, status='completed', conclusion='failure', run_attempt=1, head_sha='a'*40,
                  display_title='Japan native daily', event='workflow_dispatch', head_branch='main',
                  path='.github/workflows/jp-native.yml', repository=repo, head_repository=repo)
    common = dict(run_id=42, run_attempt=1, head_sha=worker['head_sha'], status='completed')
    steps = [dict(name=n, conclusion='success') for n in
             ['Generate and review both editions', 'Run actions/upload-artifact@v4']]
    native = dict(common, id=23, name='native', conclusion='success', steps=steps)
    delivery = dict(common, id=24, name=dispatch.RESULT_JOB, conclusion='failure', steps=[])
    origin = dict(id=42, head_sha=worker['head_sha'], head_branch='main', repository_id=8, head_repository_id=8)
    artifact = dict(id=55, name='jp-approved-editions', size_in_bytes=len(data), expired=False,
                    digest='sha256:'+sha, workflow_run=origin)
    prefix = 'native\tRun actions/upload-artifact@v4\t2026-12-21T15:19:40.1234567Z '
    log = (prefix+'SHA256 digest of uploaded artifact zip is '+sha+'\n'+prefix+
           'Artifact jp-approved-editions.zip successfully finalized. Artifact ID 55\n')
    if issue == 'steps': delivery['steps'] = [dict(conclusion='failure')]
    if issue == 'missing': del delivery['steps']
    if issue == 'retry': worker['run_attempt'] = 2
    if issue == 'title': worker['display_title'] += '-wrong'
    if issue == 'repo': repo['full_name'] = 'other/other'
    if issue == 'failed_review': steps[0]['conclusion'] = 'failure'
    if issue == 'expired': artifact['expired'] = True
    if issue == 'replaced': artifact['id'] = 56
    if issue == 'wrong_run': origin['id'] = 41
    if issue == 'duplicate': log *= 2
    if issue == 'spoof': log = log.replace('Run actions/upload-artifact@v4', 'other')
    if issue == 'corrupt': data = b'X'+data[1:]
    if issue == 'oversize': artifact['size_in_bytes'] = dispatch.RESULT_LIMIT+1
    runs = iter([worker, worker | {'run_attempt': 2 if issue == 'race' else 1}])
    def api(path):
        if path.startswith('actions/workflows/'):
            return {'workflow_runs': [dict(display_title='Japan native daily', head_branch='main', id=42)]}
        if path == 'actions/runs/42': return next(runs)
        if path.endswith('/jobs'): return dict(total_count=3 if issue == 'extra_job' else 2, jobs=[native, delivery])
        if path.endswith('/artifacts'): return dict(total_count=1, artifacts=[artifact])
        pytest.fail(path)
    monkeypatch.setattr(dispatch, 'api', api)
    monkeypatch.setattr(dispatch, 'workflow_blob', lambda _: 'blob')
    monkeypatch.setattr(dispatch, '_download', lambda cmd, limit: log.encode() if 'view' in cmd else data)
    out = tmp_path/'approved'
    if issue:
        with pytest.raises(SubmitError):
            dispatch.wait('daily', 'blob', out, lambda: None)
        assert not out.exists()
    else:
        assert dispatch.wait('daily', 'blob', out, lambda: None) == 42
        assert {f.name for f in out.iterdir()} == set(handoff.ARTIFACTS)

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
    monkeypatch.setattr(D, "renew", lambda key, kind: None)
    monkeypatch.setattr(D, "remote_head", lambda: "e"*40)
    with pytest.raises(Hold):
        D.current(request())
    monkeypatch.setattr(D, "renew", lambda key, kind: (_ for _ in ()).throw(Hold("lost")))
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
    rec = dict(section="kr-weekly", date="2026-12-11", author="codex", reviewer="codex", review_model="gpt-6.3-astra",
               facts_done=True, state="reviewed", final_sha256=sha256(html).hexdigest())
    if defect == "wrong reviewer":
        rec["reviewer"] = "claude"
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


@pytest.mark.parametrize("kind,lock", [("us-weekly", "weekly"), ("kr-weekly", "weekly"), ("jp-weekly", "japan")])
def test_use_the_markets_own_lease(kind, lock, monkeypatch):
    calls = []
    monkeypatch.setattr(D.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
    monkeypatch.setattr(D, "remote_head", lambda: request()["pin"])
    monkeypatch.setattr(D, "git", lambda *args: "")
    D.current(dict(request(), kind=kind))
    assert calls == [["bash", "scripts/ci/run_lock.sh", "renew", lock + "-2026-W50"]]


def test_japan_author_and_prior_pins():
    assert D.author_for("jp-weekly") == "0cb8dde23dffe408afbda028a4ea80c13132987e"
    assert D.author_for("kr-weekly") == "0cb8dde23dffe408afbda028a4ea80c13132987e"
    assert D.author_for("us-weekly") == "0cb8dde23dffe408afbda028a4ea80c13132987e"


def test_japan_index_preserves_history_and_rejects_duplicates():
    rows = [{"key": "2026-W49"}]
    entries = json.loads(D.japan_index("2026-W50", "금리와 엔", rows))
    assert entries[0]["headline"] == "금리와 엔"
    assert entries[0]["key"] == "2026-W50"
    assert entries[0]["end_date"] == "2026-12-11"
    assert entries[1:] == rows
    with pytest.raises(Hold):
        D.japan_index("2026-W50", "금리와 엔", entries)


def test_japan_candidate_uses_the_frozen_listing_and_approved_title(monkeypatch):
    req = dict(request(), kind="jp-weekly")
    proof = dict(attempt=1, as_of="frozen", inputs={"japan/data/2026-W50.json": sha256(b"rebuilt calendar").hexdigest()}, writer={"meta.json": json.dumps({"title": " 엔화 "})})
    files = {"replay.json": json.dumps(proof).encode(), "attempt-1/draft.html": b"approved",
             "attempt-1/review.json": b"review"}
    monkeypatch.setattr(D.H, "verify_weekly_trial", lambda *args: b"approved")
    def read(root, command, path):
        assert command == "show" and path == req["pin"] + ":japan/posts.json"
        return b'[{"key":"2026-W49"}]'
    monkeypatch.setattr(D.ns, "_git", read)
    def unpack(root, pin, tree):
        path = tree / "japan/data/2026-W50.json"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"rebuilt calendar")
    monkeypatch.setattr(D, "unpack", unpack)
    monkeypatch.setattr(D.weekly, "verify", lambda *a: None)
    outputs, _ = D.candidate(req, files)
    assert outputs["diagnostic.json"] == b"rebuilt calendar"
    assert outputs["posts.json"] == D.japan_index("2026-W50", "엔화", [{"key": "2026-W49"}])


@pytest.mark.parametrize("defect", ["extra", "missing", "listing", "post", "merge", "mode", "data", "news", None])
def test_japan_staged_and_committed_trees(tmp_path, monkeypatch, defect):
    import subprocess
    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                                        "-c", "commit.gpgsign=false", *args], cwd=tmp_path, text=True).strip()
    git("init", "-q", "--template=")
    git("commit", "-qm", "snapshot", "--allow-empty")
    pin = git("rev-parse", "HEAD")
    monkeypatch.setattr(D, "ROOT", tmp_path)
    req = dict(request(), pin=pin, kind="jp-weekly")
    out = {"draft.html": b"approved", "posts.json": b"[]"}
    rec = dict(section="jp-weekly", date="2026-12-11", author="codex", reviewer="codex", review_model="gpt-6.3-astra",
               facts_done=True, state="reviewed", final_sha256=sha256(out["draft.html"]).hexdigest())
    files = {"japan/posts/2026-W50.html": b"edited" if defect == "post" else out["draft.html"],
             "japan/posts.json": b"[1]" if defect == "listing" else out["posts.json"],
             "reviews/prepublish/jp-weekly/2026-12-11.json": json.dumps(rec).encode(),
             "japan/data/2026-W50.json": b"{}", "japan/data/2026-W50.news.json": b"[]"}
    inputs = {name: sha256(data).hexdigest() for name, data in files.items() if name.startswith("japan/data/")}
    if defect in ("news", "data"):
        suffix = ".news.json" if defect == "news" else ".json"
        files["japan/data/2026-W50" + suffix] = b"changed"
    if defect == "extra":
        files["other"] = b"x"
    if defect == "missing":
        files.pop("japan/data/2026-W50.news.json")
        inputs.pop("japan/data/2026-W50.news.json")
    for name, data in files.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
    git("add", ".")
    if defect == "mode":
        git("update-index", "--chmod=+x", "japan/posts.json")
    for phase in ("staged", "committed"):
        if phase == "committed":
            if defect == "merge":
                tree = git("write-tree")
                other = git("commit-tree", tree, "-m", "unrelated")
                merge = git("commit-tree", tree, "-p", pin, "-p", other, "-m", "merge")
                git("update-ref", "HEAD", merge, pin)
            else:
                git("commit", "-qm", "publication")
        if defect is None or (phase == "staged" and defect == "merge"):
            D.confirm_bytes(req, out, inputs, phase)
        else:
            with pytest.raises(Hold):
                D.confirm_bytes(req, out, inputs, phase)


@pytest.mark.network
def test_current_runner_matches_approved_files():
    """Run with --run-network after changing the author or review workflows."""
    assert D.worker_version()


@pytest.mark.parametrize('path', sorted(D.WORKER_FILES))
def test_unapproved_runner_change_stops_before_dispatch(monkeypatch, path):
    blobs = dict(D.WORKER_FILES)
    blobs[path] = '0'*40
    commit = {'commit': {'tree': {'sha': 'a'*40}}, 'sha': 'b'*40}
    tree = {'tree': [dict(type='blob', path=k, sha=v) for k, v in blobs.items()], 'truncated': False}
    monkeypatch.setattr(D, 'api', lambda url: commit if url == 'commits/main' else tree)
    with pytest.raises(Hold, match='Unrecognized private workflow'):
        D.worker_version()


@pytest.mark.parametrize("issue", ["changed", "link", "wrong_digest", None])
def test_resume_recovers_only_untouched_weekly_files(tmp_path, monkeypatch, issue):
    root, tree = tmp_path/"checkout", tmp_path/"verified"
    monkeypatch.setattr(D, "ROOT", root)
    monkeypatch.setattr(D.ns, "_git", lambda *args: b"before")
    inputs = {}
    for name in ("recap_us.json", "data/period_scorecard.json", "data/history/period_scorecard.jsonl"):
        for directory, content in ((root, b"before"), (tree, b"after")):
            (directory/name).parent.mkdir(parents=True, exist_ok=True)
            (directory/name).write_bytes(content)
        inputs[name] = sha256(b"after").hexdigest()
    if issue == "changed":
        (root/name).write_bytes(b"appended")
    if issue == "link":
        (root/name).unlink()
        (root/name).symlink_to(root/"recap_us.json")
    if issue == "wrong_digest":
        inputs[name] = "0"*64
    if issue:
        with pytest.raises(Hold):
            D.restore_weekly_inputs(tree, "a"*40, inputs)
        assert (root/"recap_us.json").read_bytes() == b"before"
    else:
        D.restore_weekly_inputs(tree, "a"*40, inputs)
        D.restore_weekly_inputs(tree, "a"*40, inputs)
        assert all((root/f).read_bytes() == b"after" for f in inputs)


@pytest.mark.parametrize('market', ['kr','us'])
def test_only_verified_daily_commits_may_intervene_in_japan_weekly(tmp_path, monkeypatch, market):
    from scripts.ci import us_daily_delivery as us
    from scripts.us.archives import merge_sitemap
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(D, 'ROOT', tmp_path)
    monkeypatch.setattr(us, 'ROOT', tmp_path)
    def commit(files):
        for path, data in files.items():
            path = tmp_path / path
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(data if isinstance(data,str) else json.dumps(data))
        D.git('add', '.')
        D.git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','-qm','test')
        return D.git('rev-parse','HEAD')
    D.git('init','-q')
    day='2026-12-30'
    folder='kr/posts' if market=='kr' else 'posts'
    post=f'{folder}/{day}.html'
    other = 'posts' if market == 'kr' else 'kr/posts'
    old=merge_sitemap('', [f'https://fdo2a.github.io/{other}/{day}.html'], day)
    pin=commit({'sitemap.xml':old})
    digest=sha256(b'approved').hexdigest()
    files={post:'approved',folder+'.json':[dict(date=day)],
           f'reviews/prepublish/{market}/{day}.json':dict(section=market,date=day,state='reviewed',facts_done=True,final_sha256=digest),
           f'verification/{market}/{day}.json':dict(market=market,date=day,post=dict(path=post,sha256=digest),
                                                 summary=dict(verified=True,publish_ok=True)),
           'sitemap.xml':merge_sitemap(old,['https://fdo2a.github.io/'+post],day)}
    latest=commit(files)
    assert D.japan_compatible(pin, latest)
    assert us.compatible(dict(pin=pin,key=day),latest) == (market=='kr')
    monkeypatch.setattr(D,'renew',lambda *args:None)
    monkeypatch.setattr(D,'remote_head',lambda:latest)
    req=dict(request(),pin=pin,kind='jp-weekly')
    D.current(req, latest)
    with pytest.raises(Hold):
        D.current(req)
    with pytest.raises(Hold):
        D.current(dict(req,kind='us-weekly'),latest)
    for name in ('scripts/check_japan.py','japan/data/calendar.json','thesis/data/watch.json',post,'sitemap.xml'):
        D.git('checkout','-q','--detach',pin)
        assert not D.japan_compatible(pin,commit(files|{name:'changed'}))

from hashlib import sha256
import json
import pytest
from scripts.ci import weekly_delivery as wire, us_daily_delivery as us, regular_delivery as d
from scripts.ci.report_handoff import Hold

DAY = '2026-12-14'

@pytest.mark.parametrize("kind", ["kr","us-news","kr-news"])
def test_distinct_regular_kinds(kind):
    req = dict(kind=kind, delivery="d"*32, key=DAY)
    assert wire.title(req)==f"Report {kind} {DAY} "+req["delivery"]
    assert not d.enabled("us")
    assert wire.author_for("kr-weekly")==wire.author_for("us-weekly")==us.AUTHOR
    assert us.AUTHOR=="a3854c1ec78a529431374bb22d02fd489edd84f2"
    assert us.WORKER_FILES==wire.WORKER_FILES

@pytest.mark.parametrize("kind", ["kr","us-news","kr-news"])
@pytest.mark.parametrize("bad", [None, "author","reviewer","model","sha","verification","evidence"])
def test_final_bytes(kind,bad):
    path=d.report_path(kind,DAY)
    digest=sha256(b'article').hexdigest()
    record=dict(section=kind, date=DAY, author="claude" if bad=="author" else "codex",
                reviewer="claude" if bad=="reviewer" else "codex", state="reviewed",
                review_model="old" if bad=="model" else "gpt-6.3-astra",
                facts_done=True, facts_applied=0, facts_rejected=1, accuracy_findings=1, final_sha256="x" if bad=="sha" else digest)
    check=dict(market=kind,date=DAY,post=dict(path=path,sha256=digest),inputs=dict(files=[]),
               summary=dict(verified=True,publish_ok=bad!="verification"))
    data={path:b"article", "input":b"changed" if bad=="evidence" else b"article",
          f"reviews/prepublish/{kind}/{DAY}.json":json.dumps(record).encode()}
    if kind!="kr-news":
        data[f"verification/{kind}/{DAY}.json"]=json.dumps(check).encode()
    args=kind,DAY,{path:digest,"input":digest},data.get
    if bad and not (kind=="kr-news" and bad=="verification"):
        with pytest.raises(Hold): d.confirm(*args)
    else: d.confirm(*args)

@pytest.mark.parametrize("kind",["kr","us-news","kr-news"])
def test_bad_lease_and_remote_drift(tmp_path,kind,monkeypatch):
    req = dict(kind=kind,key=DAY,pin="a"*40)
    lock=tmp_path/"lease"
    monkeypatch.setattr(d,"lock_file",lambda market: lock)
    with pytest.raises(wire.LostLease): d.current(req)
    lock.write_text(kind[:2]+"-"+DAY)
    monkeypatch.setattr(d.subprocess,"run",lambda *a,**k:None)
    monkeypatch.setattr(wire,"remote_head",lambda:"b"*40)
    monkeypatch.setattr(d,"compatible",lambda *a:False)
    with pytest.raises(Hold, match="Remote"): d.current(req)


@pytest.mark.parametrize("name,allowed", [("kr/posts.json",True),("kr/data/kr_stance.json",True),
                                         ("kr/data/kr_econ.json",False),("kr/posts/other.html",False),
                                         ("news/other.html",False),("sitemap.xml",True)])
def test_staged_scope(name,allowed):
    expected={"kr/data/kr_stance.json":"a"*64}
    if allowed:
        d.scope("kr",DAY,expected,{name})
    else:
        with pytest.raises(Hold): d.scope("kr",DAY,expected,{name})


def test_only_translation_changes(tmp_path,monkeypatch):
    import subprocess
    def git(*args):
        return subprocess.check_output(["git",*args],cwd=tmp_path).decode().strip()
    git("init","-q")
    def commit(path):
        p=tmp_path/path
        p.parent.mkdir(exist_ok=True)
        p.write_text(path)
        git("add",path)
        git("-c","user.name=Test","-c","user.email=test@example.invalid","commit","-qm",path)
        return git("rev-parse","HEAD")
    pin=commit("brief")
    translated=commit("ja/posts.json")
    drift=commit("data/other")
    monkeypatch.setattr(wire,"git",git)
    assert d.compatible("us-news", pin,translated)
    assert not d.compatible("us-news", pin,drift)
    assert not d.compatible("us-news", translated,pin)


@pytest.mark.parametrize("kind,index", [("kr-news","kr/news.json"), ("us-news","news.json")])
def test_only_own_news_article_and_source(kind,index):
    path=d.report_path(kind,DAY)
    allowed={path,index,"sitemap.xml",d.news._paths(kind,DAY)[2],f"reviews/prepublish/{kind}/{DAY}.json"}
    d.scope(kind,DAY,{},allowed)
    for wrong in ("kr/posts.json","data/market_data.json",d.report_path(kind[:2],DAY)):
        with pytest.raises(Hold):
            d.scope(kind,DAY,{},allowed|{wrong})


@pytest.mark.parametrize("kind", ["kr", "kr-news"])
def test_korean_collection_overlap(tmp_path, monkeypatch, kind):
    import subprocess
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path).decode().strip()

    git("init", "-q")
    def commit(name):
        f = tmp_path/name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(name)
        git("add", name)
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", name)
        return git("rev-parse", "HEAD")

    pin = commit("research/kr/ledger.jsonl")
    git("branch", "first")
    collected = commit("japan/data/daily/candidate/2026-12-14.json")
    git("switch", "-q", "first")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "merge", "-q", "--no-ff", collected, "-m", "merge")
    merged = git("rev-parse", "HEAD")
    git("checkout", "-q", "--detach", collected)
    mixed = commit("kr/data/kr_market_data.json")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "revert", "--no-edit", mixed)
    reverted = git("rev-parse", "HEAD")
    git("checkout", "-q", "--detach", pin)
    news_only = commit("data/contested/kr/2026-12-16.json")
    nested = commit("data/contested/kr/extra/2026-12-16.json")
    git("checkout", "-q", "--detach", pin)
    archive = commit("versions/kr/2026-12-14/runs/run/manifest.json")
    git("rm", "-q", "versions/kr/2026-12-14/runs/run/manifest.json")
    removed = commit("versions/kr/2026-12-14/runs/run2/manifest.json")
    git("checkout", "-q", "--detach", pin)
    shared = commit("sitemap.xml")
    git("checkout", "-q", "--detach", pin)
    translation = commit("ja/posts.json")
    git("checkout", "-q", "--detach", pin)
    (tmp_path/"japan/data").mkdir(parents=True, exist_ok=True)
    git("mv", "research/kr/ledger.jsonl", "japan/data/renamed")
    commit("japan/data/moved")
    moved = git("rev-parse", "HEAD")
    git("checkout", "-q", "--detach", pin)
    monkeypatch.setattr(wire, "git", git)
    assert d.compatible(kind, pin, news_only) == (kind == "kr")
    assert not d.compatible("us-news", pin, news_only)
    assert not d.compatible(kind, pin, nested)
    assert d.compatible(kind, pin, archive)
    assert not d.compatible(kind, pin, removed)
    assert d.compatible(kind, pin, collected)
    assert d.compatible("us-news", pin, collected)
    for bad in (mixed, reverted, shared, translation, moved, merged):
        assert not d.compatible(kind, pin, bad)
    assert not d.compatible(kind, collected, pin)
    with pytest.raises(Hold):
        d.advance(kind, shared, collected)
    ledger = tmp_path/"research/kr/ledger.jsonl"
    ledger.write_text("pending cycle")
    git("add", str(ledger))
    with pytest.raises(Hold):
        d.advance(kind, pin, collected)
    git("restore", "--staged", str(ledger))
    if kind == "kr-news":
        with pytest.raises(Hold):
            d.advance(kind, pin, collected)
        git("restore", str(ledger))
    d.advance(kind, pin, collected)
    assert git("rev-parse", "HEAD") == collected
    if kind == "kr":
        assert ledger.read_text() == "pending cycle"
    assert not git("diff", "--cached", "--name-only")


@pytest.mark.parametrize("changes", [None, {"facts_applied": 1}, {"facts_applied": True},
                                     {"facts_applied": "0"}, {"facts_rejected": 0}])
def test_missing_or_inconsistent_review(changes):
    post = d.report_path("kr-news", DAY)
    digest = d.digest(b"post")
    rec = dict(section="kr-news", date=DAY, author="codex", reviewer="codex", review_model="gpt-6.3-astra", state="reviewed",
               facts_done=True, final_sha256=digest, facts_applied=0, facts_rejected=1, accuracy_findings=1)
    payload = None if changes is None else json.dumps({**rec, **changes}).encode()
    with pytest.raises(Hold):
        d.confirm("kr-news", DAY, {post: digest}, lambda path: b"post" if path == post else payload)


def test_kr_news_uses_original_brief_after_collection(tmp_path, monkeypatch):
    pin, tip = "a"*40, "b"*40
    called = []
    def git(*args):
        if args == ("rev-parse", "HEAD"):
            return tip
        assert args[-1] == "kr/posts/" + DAY + ".html"
        return pin
    monkeypatch.setattr(wire, "git", git)
    monkeypatch.setattr(d, "compatible", lambda k, p, t: (k, p, t) == ("kr-news", pin, tip))
    monkeypatch.setattr(wire, "worker_version", lambda: "c"*40)
    monkeypatch.setattr(d, "current", lambda req: called.append(req["pin"]))
    monkeypatch.setattr(d.news, "select_brief", lambda root, k, day, p: called.append(p))
    monkeypatch.setattr(d.news, "snapshot", lambda root, p, k, day: called.append(p))
    monkeypatch.setattr(wire, "api", lambda url, data: called.append(data["inputs"]["commit"]))
    d.start(tmp_path/"candidate", "kr-news", DAY)
    assert called == [pin]*5


@pytest.mark.parametrize("kind", ["us-news", "kr-news", "kr"])
def test_late_collection_keeps_exact_staged_bytes(tmp_path, monkeypatch, kind):
    import subprocess
    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c",
                                        "user.email=test@example.invalid", *args], cwd=tmp_path).decode().strip()
    monkeypatch.setattr(wire, "git", git)
    monkeypatch.setattr(d, "ROOT", tmp_path)
    git("init", "-q")
    git("commit", "-qm", "original", "--allow-empty")
    pin = git("rev-parse", "HEAD")
    for folder in ["japan/data", "ja" if kind == "us-news" else "japan/data"]:
        name = tmp_path/folder/"item"
        name.parent.mkdir(parents=True, exist_ok=True)
        name.write_text(git("rev-parse", "HEAD"))
        git("add", folder)
        git("commit", "-qm", "parallel")
    remote = git("rev-parse", "HEAD")
    git("checkout", "-q", "--detach", remote+"^")
    head = git("rev-parse", "HEAD")
    post = d.report_path(kind, DAY)
    (tmp_path/post).parent.mkdir(parents=True)
    (tmp_path/post).write_text("approved")
    git("add", post)
    assert d.compatible(kind, pin, remote)
    calls = []
    def inspect(k, day, expected, base, tree):
        calls.append(base)
        d.scope(k, day, expected, git("diff", "--name-only", base, tree).splitlines())
        assert git("show", tree+":"+post) == "approved"
    monkeypatch.setattr(d, "inspect_tree", inspect)
    req = dict(kind=kind, key=DAY, pin=pin)
    with pytest.raises(Hold):
        d.check_publication(req, {}, remote, "committed")
    (tmp_path/post).write_text("unreviewed")
    with pytest.raises(Hold):
        d.check_publication(req, {}, remote, "staged")
    git("restore", post)
    assert git("rev-parse", "HEAD") == head
    calls.clear()
    d.check_publication(req, {}, remote, "staged")
    assert calls == [head, remote]
    assert git("rev-parse", "HEAD") == remote
    assert git("diff", "--cached", "--name-only") == post
    git("commit", "-qm", "news")
    d.check_publication(req, {}, remote, "committed")


def test_reviewed_harness_is_shared_by_all_markets():
    assert wire.author_for("us-weekly") == "a3854c1ec78a529431374bb22d02fd489edd84f2"
    assert wire.author_for("kr-weekly") == "a3854c1ec78a529431374bb22d02fd489edd84f2"
    assert wire.author_for("kr-news") == "a3854c1ec78a529431374bb22d02fd489edd84f2"
    assert wire.author_for("kr") == wire.author_for("us-news") == "a3854c1ec78a529431374bb22d02fd489edd84f2"

@pytest.mark.parametrize("current", [b"none", None, b"changed"])
@pytest.mark.parametrize("recorded", [True, False])
def test_kr_contested_matches_publication_tree(current, recorded):
    post = d.report_path("kr", DAY)
    name = f"data/contested/kr/{DAY}.json"
    article = d.digest(b"article")
    files = [{"ref": "repo:" + name, "sha256": d.digest(b"none")}] if recorded else []
    checks = dict(market="kr", date=DAY, post=dict(path=post, sha256=article),
                  summary=dict(verified=True, publish_ok=True), inputs=dict(files=files))
    review = dict(section="kr", date=DAY, author="codex", reviewer="codex", review_model="gpt-6.3-astra", state="reviewed",
                  facts_done=True, facts_applied=0, facts_rejected=0, accuracy_findings=0, final_sha256=article)
    data = {post: b"article", name: current, f"verification/kr/{DAY}.json": json.dumps(checks),
            f"reviews/prepublish/kr/{DAY}.json": json.dumps(review)}
    args = "kr", DAY, {post: article}, data.get
    if current == (b"none" if recorded else None):
        d.confirm(*args)
    else:
        with pytest.raises(Hold, match="news"):
            d.confirm(*args)

    if current is None and not recorded:
        for invalid in (None, {"files": [{}]}, {"files": None}):
            data[f"verification/kr/{DAY}.json"] = json.dumps({**checks, "inputs": invalid})
            with pytest.raises(Hold, match="news"):
                d.confirm(*args)


@pytest.mark.parametrize('bad', ['date', 'section', 'state', 'hold', 'post', 'record', 'none'])
def test_kr_route(bad):
    from datetime import datetime, timedelta
    end = datetime.fromisoformat("2026-12-15T09:00:00+09:00")
    hold = dict(section="kr", date=DAY, state="recovery_needed", hold=True, request_id=f"kr-{DAY}-123456789abc")
    files = {"kr/data/kr_market_data.json": dict(report_date=DAY, complete=True),
             "kr/data/kr_movers.json": dict(report_date=DAY, groups=[{}], collect=dict(
                 status="ok", required_ok=True, empty="has_data", as_of=DAY, checked=56, expected=60))}
    early = end - timedelta(seconds=1)
    assert d.kr_route(files, DAY, early) == 'regular'
    assert d.kr_route(files, DAY, end) == 'recovery'
    files[f"reviews/prepublish/kr/{DAY}.json"] = hold
    assert d.kr_route(files, DAY, early) == 'recovery'
    if bad == 'none':
        files["kr/data/kr_movers.json"]["collect"]["checked"] = 0
        assert d.kr_route(files, DAY, early) == 'refresh'
        assert d.kr_route(files, DAY, end) == 'refresh'
        return
    if bad in ('post', 'record'):
        files[(f"kr/posts/{DAY}.html" if bad == 'post' else f"verification/kr/{DAY}.json")] = {}
    else:
        hold[bad] = False
    with pytest.raises(Hold):
        d.kr_route(files, DAY, end)


def test_kr_start_checks_before_author(monkeypatch, tmp_path):
    monkeypatch.setattr(wire, "git", lambda *args: "a"*40)
    monkeypatch.setattr(wire, "worker_version", lambda: "b"*40)
    monkeypatch.setattr(d, "current", lambda req: req["pin"])
    monkeypatch.setattr(d, "kr_preflight", lambda pin, day: "refresh")
    with pytest.raises(d.KoreanRoute, match="refresh"):
        d.start(tmp_path/"out", "kr", DAY, tmp_path/"absent", "cycle")


def test_late_kr_news_keeps_approved_brief_and_stops_on_prior_output(monkeypatch):
    from datetime import datetime, timedelta
    end = datetime.fromisoformat("2026-12-15T09:00:00+09:00")
    prior = set()
    monkeypatch.setattr(d, 'current', lambda req: req['pin'])
    monkeypatch.setattr(wire, 'git', lambda *args: '\n'.join(prior) if args[0] == 'ls-tree' else 'a'*40)
    with pytest.raises(Hold):
        d.kr_news_route(DAY, end)
    prior.update({f'kr/posts/{DAY}.html', f'verification/kr/{DAY}.json'})
    assert d.kr_news_route(DAY, end - timedelta(seconds=1)) == 'regular'
    assert d.kr_news_route(DAY, end) == 'recovery'
    prior.add(f'reviews/prepublish/kr-news/{DAY}.json')
    with pytest.raises(Hold):
        d.kr_news_route(DAY, end)
    prior.remove(f'reviews/prepublish/kr-news/{DAY}.json')
    prior.add(f'kr/news/{DAY}.html')
    with pytest.raises(Hold):
        d.kr_news_route(DAY, end)

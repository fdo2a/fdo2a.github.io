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
    assert wire.author_for("kr-weekly")!=wire.author_for("us-weekly")
    assert us.AUTHOR=="7b744ddab94a5639ee8d21b00085c587def4d4a8"
    assert us.WORKER_FILES==wire.WORKER_FILES

@pytest.mark.parametrize("kind", ["kr","us-news","kr-news"])
@pytest.mark.parametrize("bad", [None, "author","reviewer","sha","verification","evidence"])
def test_final_bytes(kind,bad):
    path=d.report_path(kind,DAY)
    digest=sha256(b'article').hexdigest()
    record=dict(section=kind, date=DAY, author="claude" if bad=="author" else "codex",
                reviewer="codex" if bad=="reviewer" else "claude", state="reviewed",
                facts_done=True, final_sha256="x" if bad=="sha" else digest)
    check=dict(market=kind,date=DAY,post=dict(path=path,sha256=digest),
               summary=dict(verified=True,publish_ok=bad!="verification"))
    data={path:b"article", "input":b"changed" if bad=="evidence" else b"article",
          f"reviews/prepublish/{kind}/{DAY}.json":json.dumps(record).encode()}
    if kind!="kr-news":
        data[f"verification/{kind}/{DAY}.json"]=json.dumps(check).encode()
    args=kind,DAY,{path:digest,"input":digest},data.__getitem__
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
    monkeypatch.setattr(d,"translations_only",lambda *a:False)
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
    assert d.translations_only(pin,translated)
    assert not d.translations_only(pin,drift)
    assert not d.translations_only(translated,pin)


@pytest.mark.parametrize("kind,index", [("kr-news","kr/news.json"), ("us-news","news.json")])
def test_only_own_news_article_and_source(kind,index):
    path=d.report_path(kind,DAY)
    allowed={path,index,"sitemap.xml",d.news._paths(kind,DAY)[2],f"reviews/prepublish/{kind}/{DAY}.json"}
    d.scope(kind,DAY,{},allowed)
    for wrong in ("kr/posts.json","data/market_data.json",d.report_path(kind[:2],DAY)):
        with pytest.raises(Hold):
            d.scope(kind,DAY,{},allowed|{wrong})

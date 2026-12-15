from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile
import pytest

from scripts.ci import us_daily_delivery as d, weekly_delivery as wire
from scripts.ci.report_handoff import Hold

KEY = "2026-12-14"
REQ = dict(kind="us", key=KEY, pin="a"*40, workflow="b"*40, delivery="c"*32,
           research="f"*64, since="2026-12-14T22:08:00Z")


@pytest.mark.parametrize("issue", ["nonce", "research", "author", "mode", "extra", "ok"])
def test_us_wire_not_weekly(issue):
    buf = BytesIO()
    proof = dict(mode=d.daily.MODE, kind="us", key=KEY, published=False, input_commit=REQ["pin"],
                 harness_commit=d.AUTHOR, attempt=1, inputs=dict(research_sha256=REQ["research"]))
    if issue == "research":
        proof["inputs"]["research_sha256"] = "d"*64
    if issue == "author":
        proof["harness_commit"] = wire.AUTHOR
    if issue == "mode":
        proof["mode"] = wire.weekly.MODE
    with ZipFile(buf,"w") as z:
        z.writestr("delivery.txt", "d"*32 if issue == "nonce" else REQ["delivery"])
        z.writestr("replay.json", json.dumps(proof))
        for f in ("draft.html","checks.log","review.json"):
            z.writestr("attempt-1/"+f,"content")
        if issue == "extra":
            z.writestr("attempt-1/author.txt","private")
    raw = buf.getvalue()
    args = raw, sha256(raw).hexdigest(), REQ
    with pytest.raises(Hold):
        wire.unpack_result(*args)
    if issue == "ok":
        assert d.unpack_result(*args)["attempt-1/draft.html"] == b"content"
    else:
        with pytest.raises(Hold):
            d.unpack_result(*args)


@pytest.mark.parametrize("issue", ["post","ledger","book","decision","approval","curve","receipt","ok"])
def test_confirm_us_publication(issue):
    raw=b"approved"
    files={"data/macro.json":b"book","research/us/ledger.jsonl":b"ledger",
           "posts/"+KEY+".html":raw, "assets/yield_curve_"+KEY+".png":b"curve"}
    digest=sha256(raw).hexdigest()
    proof=dict(date=KEY,market="us",summary={"verified":True,"publish_ok":True},
               post=dict(path="posts/"+KEY+".html",sha256=digest))
    record=dict(date=KEY,section="us",state="reviewed",facts_done=True,author="codex",
                reviewer="claude",final_sha256=digest)
    expected={k:sha256(v).hexdigest() for k,v in files.items()}
    if issue in ("post","ledger","book","curve"):
        files[list(files)[["book","ledger","post","curve"].index(issue)]]=b"changed"
    if issue=="decision":
        record["facts_done"]=False
    if issue=="approval":
        record["reviewer"]="codex"
    if issue=="receipt":
        proof["summary"]["publish_ok"]=False
    files["reviews/prepublish/us/"+KEY+".json"]=json.dumps(record).encode()
    files["verification/us/"+KEY+".json"]=json.dumps(proof).encode()
    if issue=="ok":
        d.confirm(KEY,expected,files.__getitem__)
    else:
        with pytest.raises(Hold):
            d.confirm(KEY,expected,files.__getitem__)


def test_lease_belongs_to_initial_session(tmp_path, monkeypatch):
    lock = tmp_path/"lock"
    monkeypatch.setattr(d,"LOCK_KEY",lock)
    monkeypatch.setattr(wire,"remote_head",lambda:REQ["pin"])
    calls=[]
    monkeypatch.setattr(d.subprocess,"run",lambda cmd, **kw:calls.append(cmd))
    req=dict(REQ,lock="us-"+KEY)
    with pytest.raises(wire.LostLease):
        d.current(req)
    lock.write_text("us-2026-12-11")
    with pytest.raises(wire.LostLease):
        d.current(req)
    lock.write_text("us-"+KEY+"\n")
    d.current(req)
    assert calls[0][-2:]==["renew","us-"+KEY]
    monkeypatch.setattr(wire,"remote_head",lambda:"e"*40)
    with pytest.raises(Hold):
        d.current(req)


@pytest.mark.parametrize("action,elapsed,expected",[
    ("finish",3601,"blocked"),("finish",3,11),("staged",3900,0),
    ("committed",10799,0),("committed",10801,"blocked")])
def test_revalidation_order_and_deadline(tmp_path,monkeypatch,action,elapsed,expected):
    (tmp_path/"request.json").write_text(json.dumps(dict(REQ,deadline=3600)))
    (tmp_path/"submitted").touch()
    (tmp_path/"input.json").write_bytes(b"packet")
    clock=[elapsed]
    monkeypatch.setattr(d.time,"time",lambda:clock[0])
    monkeypatch.setattr(d.time,"sleep",lambda n:clock.__setitem__(0,clock[0]+n))
    monkeypatch.setattr(d,"current",lambda req:None)
    monkeypatch.setattr(wire,"lookup",lambda req: None if expected==11 else dict(status="completed"))
    monkeypatch.setattr(wire,"worker_version",lambda *a,**kw:None)
    monkeypatch.setattr(wire,"receive",lambda *a,**kw:{})
    monkeypatch.setattr(d,"candidate",lambda *a:({},{}))
    calls=[]
    monkeypatch.setattr(wire,"git",lambda *a:calls.append(a[-1]) or REQ["pin"])
    monkeypatch.setattr(d,"_git",lambda *a:calls.append(a[-1]))
    monkeypatch.setattr(d,"confirm",lambda day,exp,read:read("file"))
    if expected=="blocked":
        with pytest.raises(Hold):
            d.finish(tmp_path,KEY,action)
        assert not calls
    else:
        assert d.finish(tmp_path,KEY,action)==expected
        assert calls=={"finish":[],"staged":["HEAD",":file"],"committed":["HEAD^","HEAD:file"]}[action]


@pytest.mark.parametrize("status", [10,11,12])
def test_exit_codes(tmp_path,monkeypatch,status):
    config = tmp_path/"switch"
    config.write_text('{"us":true}')
    monkeypatch.setattr(d,"CONFIG",config)
    monkeypatch.setattr(d.sys,"argv",["tool","finish",KEY,str(tmp_path)])
    def finish(*args):
        if status==11:
            return 11
        raise (wire.LostLease if status==12 else Hold)("blocked")
    monkeypatch.setattr(d,"finish",finish)
    assert d.main()==status


def test_rework_requires_the_same_original_and_only_one_request(tmp_path, monkeypatch):
    parent = tmp_path/"parent"
    parent.mkdir()
    previous = dict(REQ,deadline=4000,lock="us-"+KEY)
    (parent/"request.json").write_text(json.dumps(previous))
    (parent/"input.json").write_bytes(b"{}")
    monkeypatch.setattr(d,"current",lambda req:None)
    monkeypatch.setattr(wire,"worker_version",lambda *a, **kw:REQ["workflow"])
    monkeypatch.setattr(wire,"lookup",lambda req:{"id":12,"status":"completed"})
    monkeypatch.setattr(wire,"receive",lambda *a, **kw:{})
    monkeypatch.setattr(d,"candidate",lambda *a:({"draft.html":b"original"},{}))
    monkeypatch.setattr(d.time,"time",lambda:3600)
    box = tmp_path/"box"
    box.mkdir()
    for name, data in (("original.html",b"wrong"), ("review.md",b"review"), ("facts.md",b"facts"),
                       ("status.json",b"{}"), ("result.json",b'{"review":"review"}'),
                       ("split.json",b"{}")):
        (box/name).write_bytes(data)
    (box/"bundle").mkdir()
    (box/"bundle/manifest.json").write_bytes(b"{}")
    monkeypatch.setattr(d.daily,"revise",lambda *a:b"correction")
    with pytest.raises(Hold):
        d.correction(parent,box,KEY,REQ["pin"],b"changed")
    with pytest.raises(Hold):
        d.correction(parent,box,KEY,REQ["pin"],b"{}")
    (box/"original.html").write_bytes(b"original")
    assert d.correction(parent,box,KEY,REQ["pin"],b"{}")==b"correction"
    with pytest.raises(Hold):
        d.correction(parent,box,KEY,REQ["pin"],b"{}")


def test_correction_cli_preserves_parent_and_new_folder(tmp_path, monkeypatch):
    cfg = tmp_path/"flag"
    cfg.write_text('{"us":true}')
    monkeypatch.setattr(d, "CONFIG", cfg)
    monkeypatch.setattr(d.sys, "argv", ["tool", "start", KEY, "new",
                        "--cycle", "cycle", "--notes", "notes", "--parent", "first", "--review", "review"])
    calls = []
    monkeypatch.setattr(d, "start", lambda *args: calls.append(tuple(map(str, args))))
    assert d.main() == 0
    assert calls == [("new", KEY, "cycle", "notes", "first", "review")]
    cfg.write_text('{"us":false}')
    assert d.main() == 10 and len(calls) == 1

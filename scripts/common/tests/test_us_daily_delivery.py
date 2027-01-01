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
        proof["harness_commit"] = "50a9a8d429e9d8a0df142bd51fcd5b69a922acae"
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
                reviewer="codex", review_model="gpt-6.3-astra",final_sha256=digest)
    expected={k:sha256(v).hexdigest() for k,v in files.items()}
    if issue in ("post","ledger","book","curve"):
        files[list(files)[["book","ledger","post","curve"].index(issue)]]=b"changed"
    if issue=="decision":
        record["facts_done"]=False
    if issue=="approval":
        record["reviewer"]="claude"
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
    monkeypatch.setattr(wire,"git",lambda *args:"data/market_data.json")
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
    monkeypatch.setattr(d,"current",lambda req:req["pin"])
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


def test_source_guide_uses_collected_release_and_prior_book(tmp_path):
    data = tmp_path / "data"
    (data/"releases").mkdir(parents=True)
    (data/"releases/jobs.txt").write_text("report")
    (data/"releases/index.json").write_text(json.dumps(dict(report_date=KEY, releases=[
        dict(ok=True,path="releases/jobs.txt"),dict(ok=True,path="../secret"),
        dict(ok=False,path="releases/bad.txt")])))
    (data/"macro.json").write_text(json.dumps(dict(policy_path=dict(falsifier="prior criterion"))))
    text = d.source_guide(tmp_path, KEY)
    assert "data/releases/jobs.txt" in text and "prior criterion" in text
    assert "secret" not in text and "bad.txt" not in text
    assert "jobs.txt" not in d.source_guide(tmp_path, "2026-12-15")


@pytest.mark.parametrize("problem", ["duplicate", "other", "rerun", "late", "missing", "cancelled",
                                     "timed_out", "expired", "unverified", "ok"])
def test_recovery_needs_confirmed_failed_revision(problem,monkeypatch):
    req = dict(REQ, deadline=3600)
    row = dict(display_title=wire.title(req), head_branch="main", run_attempt=1,
               path=".github/workflows/"+wire.FLOW,event="workflow_dispatch",head_sha=req["workflow"],
               created_at=req["since"],status="completed",conclusion="failure",id=77)
    if problem=="other":
        row["head_sha"]="d"*40
    elif problem=="rerun":
        row["run_attempt"]=2
    elif problem=="late":
        row["created_at"]="2026-12-12T00:00:00Z"
    elif problem in ("cancelled","timed_out"):
        row["conclusion"]=problem
    rows = [row,row] if problem=="duplicate" else [row]
    monkeypatch.setattr(d.time,"time",lambda:4000 if problem=="expired" else 3000)
    monkeypatch.setattr(wire,"api",lambda path:dict(workflow_runs=rows,total_count=len(rows)+(problem=="missing")))
    monkeypatch.setattr(d,"rejected_revision",lambda job,r:problem!="unverified")
    if problem=="ok":
        assert d.failed_revision(req)==77
    else:
        with pytest.raises(Hold):
            d.failed_revision(req)


def test_guide_recovers_dated_sources_across_empty_and_late_cycles(tmp_path, monkeypatch):
    evidence = tmp_path / "research/us/evidence"
    evidence.mkdir(parents=True)
    (evidence.parent / "ledger.jsonl").touch()
    rows = []

    def add(day, **sources):
        items = []
        for kind, body in sources.items():
            name = d.digest(body)
            (evidence / name).write_bytes(body)
            items.append(dict(id=kind, sha256=name, snapshot="evidence/" + name))
        rows.append(dict(type="cycle", market="us", report_date=f"2026-12-{day:02}", sources=items))

    add(1, bea=b"outside", web_search=b"old")
    for day in range(2, 8):
        add(day)
    add(9, web_session=b"superseded")
    add(9, web_search=b"newer")
    add(8, web_search=b"earlier")
    add(8)
    add(11)
    add(10, bea=b"release")
    add(10)
    monkeypatch.setattr(d.daily.research_ledger, "read_records", lambda root: rows)
    text = d.source_guide(tmp_path, KEY)
    assert "release" in text and "2026-12-10" in text
    assert "earlier" in text and "newer" in text and "superseded" not in text
    add(11, bea=b"x" * 32001, web_search=b"\xff")
    text = d.source_guide(tmp_path, KEY)
    assert "newer" in text and "earlier" not in text and "release" not in text
    assert "xxxx" not in text
    rows[:] = [r for r in rows if r["report_date"] < "2026-12-08"]
    for day in range(8, 12):
        add(day)
    assert not d.source_guide(tmp_path, KEY)


def test_guide_carries_only_prior_two_sessions_and_checks_digest(tmp_path, monkeypatch):
    rows = []
    evidence = tmp_path/"research/us/evidence"
    evidence.mkdir(parents=True)
    (evidence.parent/"ledger.jsonl").touch()
    for day in ("10", "11", "12", "14", "15"):
        body = ("summary-" + day).encode()
        name = d.digest(body)
        (evidence/name).write_bytes(body)
        rows.append(dict(type="cycle", market="us", report_date="2026-12-"+day,
                         sources=[dict(id="web_search", sha256=name, snapshot="evidence/"+name)]))
    monkeypatch.setattr(d.daily.research_ledger, "read_records", lambda root: rows)
    text = d.source_guide(tmp_path, KEY)
    assert "summary-11" in text and "summary-12" in text and text.count("summary-")==2
    alias = tmp_path/"alias"
    alias.symlink_to(tmp_path, target_is_directory=True)
    assert d.source_guide(alias, KEY)==text
    (evidence/d.digest(b"summary-11")).write_bytes(b"altered")
    text = d.source_guide(tmp_path, KEY)
    assert "altered" not in text and text.count("summary-")==1
    (tmp_path/"input.json").write_text(json.dumps(dict(notes="base"+text)))
    assert d.research_notes(tmp_path, KEY, "base", tmp_path)=="base"+text
    with pytest.raises(Hold):
        d.research_notes(tmp_path, KEY, "base"+text, None)


@pytest.mark.parametrize("fault", ["ok", "hash", "proof", "verdict", "attempt", "archive"])
def test_rejection_archive_is_diagnostic_only(fault, monkeypatch):
    review = json.dumps(dict(verdict="approved" if fault=="verdict" else "changes_required")).encode()
    proof = dict(kind="us", key=KEY, input_commit=REQ["pin"], harness_commit=d.AUTHOR,
                 inputs=dict(research_sha256="0"*64 if fault=="proof" else REQ["research"]),
                 mode=d.daily.MODE, published=False, attempt=1 if fault=="attempt" else 2,
                 review_sha256="" if fault=="hash" else d.digest(review), review="changes_required")
    buf = BytesIO()
    with ZipFile(buf,"w") as z:
        z.writestr("replay.json", json.dumps(proof))
        z.writestr("attempt-2/review.json", review)
    data = buf.getvalue()
    artifact = dict(id=2, name="private-replay", expired=False, size_in_bytes=len(data),
                    digest="sha256:" + ("" if fault=="archive" else d.digest(data)))
    monkeypatch.setattr(wire, "api",lambda url:dict(artifacts=[artifact]))
    monkeypatch.setattr(d.subprocess, "run",lambda *a,**kw:d.subprocess.CompletedProcess([],0,data))
    assert d.rejected_revision({"id":77},REQ) == (fault=="ok")


def review_box(folder, raw, approved, run):
    draft = approved["draft.html"]
    status = dict(reviewer="codex", review_model="gpt-6.3-astra", section="us", date=KEY, state="reviewed", request_id=f"r{run}",
                  draft_sha="hash",source_html_sha256=d.digest(draft))
    manifest = json.dumps(dict(data_commit=REQ["pin"],request_id=status["request_id"],
                               source_html_sha256=d.digest(draft)))
    result = dict(status="reviewed",reviewer="codex", model="gpt-6.3-astra",request_id=status["request_id"],draft_sha="hash",
                  manifest_sha256=d.digest(manifest.encode()),review="check")
    (folder/"bundle").mkdir(parents=True)
    for name, text in {"status.json":json.dumps(status), "result.json":json.dumps(result),
                       "bundle/manifest.json":manifest, "facts.md":f"facts {run}", "review.md":"check",
                       "split.json":"{}", "original.html":draft.decode()}.items():
        (folder/name).write_text(text)
    return d.daily.revise(raw,approved,status,result,f"facts {run}",run,manifest.encode())


@pytest.mark.parametrize("failed",[True,False])
@pytest.mark.parametrize("fault",["ok","lease","wrong_review","pin","marker","expired","input"])
def test_same_session_recovery_keeps_first_and_uses_approved_only(tmp_path, monkeypatch, failed, fault):
    parent, correction = tmp_path/"parent", tmp_path/"correction"
    parent.mkdir()
    correction.mkdir()
    if fault!="marker":
        (parent/"correction-requested").touch()
    raw = d.daily.encode(REQ["pin"], KEY, "cycle", "delta", {}, "notes")
    original = {"draft.html":b"accepted original","first.html":b"oldest",
                "macro_next.json":json.dumps(dict(report_date=KEY)).encode()}
    changed = dict(original, **{"draft.html":b"accepted correction", "removed.json":b"[]"})
    previous = review_box(tmp_path/"first",raw,original,42)
    next_packet = review_box(tmp_path/"second",raw,changed,43)
    for folder, value in [(parent,raw),(correction,previous)]:
        req = dict(REQ, deadline=5000, research=d.digest(value))
        if fault=="pin" and folder==correction:
            req["pin"]="0"*40
        (folder/"request.json").write_text(json.dumps(req))
        (folder/"input.json").write_bytes(value)
    now=13000 if fault=="expired" else 3000
    monkeypatch.setattr(d.time,"time",lambda:now)
    def current(req):
        if fault=="lease":
            raise wire.LostLease("lost")
    monkeypatch.setattr(d,"current",current)
    monkeypatch.setattr(wire,"worker_version",lambda *a, **kw:None)
    monkeypatch.setattr(d,"failed_revision",lambda r:43)
    monkeypatch.setattr(wire,"lookup",lambda r:dict(id=42 if r["research"]==d.digest(raw) else 43,status="completed"))
    def receive(job,req,unpacker):
        assert job["id"] == (42 if failed else 43)
        return original if failed else changed
    monkeypatch.setattr(wire,"receive",receive)
    monkeypatch.setattr(d,"candidate",lambda req,files,source:(files,{}))
    box = tmp_path/("first" if failed != (fault=="wrong_review") else "second")
    args = (parent,box,correction,KEY,REQ["pin"], b"changed" if fault=="input" else raw)
    if fault!="ok":
        with pytest.raises(Hold):
            d.recovery(*args,failed=failed)
        assert not (parent/"recovery-requested").exists()
        return
    output = d.recovery(*args,failed=failed)
    assert output == (previous if failed else next_packet)
    assert d.daily.revision(json.loads(output))["files"]["first.html"] == "oldest"
    with pytest.raises(Hold):
        d.recovery(*args,failed=failed)


def test_guide_locates_earlier_fed_projections(tmp_path, monkeypatch):
    ledger = tmp_path / d.daily.LEDGER
    ledger.parent.mkdir(parents=True)
    ledger.touch()
    evidence = ledger.parent/"evidence"
    evidence.mkdir()
    for item in (b"a", b"b", b"c"):
        (evidence/d.digest(item)).write_bytes(item)
    rows = [dict(type="cycle", market="us", report_date=date,
                 sources=[dict(id="sep",sha256=d.digest(name.encode()), snapshot="evidence/"+d.digest(name.encode()))])
            for date,name in [("2026-11-10","a"),("2026-12-09","b"),(KEY,"c")]]
    monkeypatch.setattr(d.daily.research_ledger,"read_records",lambda root:rows)
    guide = d.source_guide(tmp_path, KEY)
    assert "2026-12-09" in guide and "research/us/evidence/"+d.digest(b"b") in guide
    assert d.digest(b"a") not in guide and d.digest(b"c") not in guide
    (evidence/d.digest(b"b")).write_bytes(b"broken")
    assert d.digest(b"b") not in d.source_guide(tmp_path, KEY)


@pytest.mark.parametrize("flag",["--rejected","--reviewed"])
def test_recovery_cli(tmp_path,monkeypatch,flag):
    cfg = tmp_path/"flag"
    cfg.write_text('{"us":true}')
    monkeypatch.setattr(d, "CONFIG",cfg)
    monkeypatch.setattr(d.sys,"argv",["tool","start",KEY,"retry","--cycle","id","--notes","notes",
                                      "--parent","first","--review","review",flag,"correction"])
    def start(folder,day,cycle,notes,parent,review,*,retry,failed):
        assert str(folder)=="retry" and str(parent)=="first" and str(retry)=="correction"
        assert failed == (flag=="--rejected")
    monkeypatch.setattr(d,"start",start)
    assert d.main()==0


@pytest.mark.parametrize("fits", [True,False])
def test_packet_limit_keeps_sources_before_optional_comparison(tmp_path, monkeypatch, fits):
    notes = tmp_path/"notes"
    notes.write_text("mandatory")
    guide = d.SOURCE_MARKER+"evidence"
    monkeypatch.setattr(wire,"git",lambda *a:REQ["pin"])
    monkeypatch.setattr(wire,"worker_version",lambda **kw:REQ["workflow"])
    monkeypatch.setattr(d,"current",lambda req:None)
    monkeypatch.setattr(wire,"api",lambda *a:None)
    monkeypatch.setattr(d.submit,"upload",lambda *a:None)
    monkeypatch.setattr(d,"unpack",lambda *a:None)
    monkeypatch.setattr(d,"research_notes",lambda *a:"mandatory"+d.RESEARCH_MARKER+"extra")
    monkeypatch.setattr(d,"source_guide",lambda *a:guide)
    monkeypatch.setattr(d.daily,"build",lambda root,pin,day,cycle,text:text.encode())
    monkeypatch.setattr(d.daily,"prepare",lambda *a:None)
    monkeypatch.setattr(d.daily,"MAX_PACKET_BYTES",len(("mandatory"+guide).encode())-(not fits))
    d.start(tmp_path/"request",KEY,"cycle",notes)
    assert (tmp_path/"request/input.json").read_text() == "mandatory"+(guide if fits else "")


def test_us_news_refresh_during_review(tmp_path, monkeypatch):
    import subprocess

    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            cwd=tmp_path).decode().strip()

    def commit(path, data):
        f = tmp_path / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(data)
        git("add", path)
        git("commit", "-qm", path)
        return git("rev-parse", "HEAD")

    monkeypatch.setattr(wire, "git", git)
    monkeypatch.setattr(d, "ROOT", tmp_path)
    monkeypatch.setattr(d.regular, "ROOT", tmp_path)
    git("init", "-q")
    news = f"data/contested/us/{KEY}.json"
    pin = commit("data/market_data.json", "prices")
    first = commit(news, "first")
    base = commit(news, "retry")
    for file in ("events", "disclosures", "watch"):
        base = commit(f"thesis/data/{file}.json", "refresh")
    req = dict(REQ, pin=pin)
    assert d.compatible(req, first) and d.compatible(req, base)
    assert not d.compatible(dict(req, pin=base), first)
    commit("data/market_data.json", "temporary change")
    assert not d.compatible(req, commit("data/market_data.json", "prices"))
    for name in ("thesis/data/other.json", "data/market_data.json", "data/contested/us/2026-12-15.json",
                 "japan/data/news.json", "scripts/check_news.py", f"posts/{KEY}.html"):
        git("checkout", "-q", "--detach", base)
        assert not d.compatible(req, commit(name, "other"))
    git("checkout", "-q", "--detach", pin)
    post = "posts/" + KEY + ".html"
    (tmp_path / "posts").mkdir(exist_ok=True)
    (tmp_path / post).write_text("approved")
    git("add", post)
    reads = []

    def confirm(day, expected, read):
        reads.append(read(post))
        assert reads[-1] == b"approved"

    monkeypatch.setattr(d, "confirm", confirm)
    d.check_publication(req, {}, base, "staged")
    assert git("rev-parse", "HEAD") == base
    assert git("show", ":" + news) == "retry"
    assert len(reads) == 2
    git("commit", "-qm", "published")
    d.check_publication(req, {}, base, "committed")
    with pytest.raises(Hold):
        d.check_publication(req, {}, first, "committed")


@pytest.mark.parametrize("retry,failed", [(False,False),(True,False),(True,True)])
def test_correction_keeps_original_collection_when_only_thesis_changed(monkeypatch, tmp_path, retry, failed):
    (tmp_path / "request.json").write_text(json.dumps(REQ))
    monkeypatch.setattr(wire, "git", lambda *args: "d"*40)
    monkeypatch.setattr(wire, "worker_version", lambda **kw: "b"*40)
    def check(req):
        assert req["pin"] == REQ["pin"]
        raise Hold("checked original")
    monkeypatch.setattr(d, "current", check)
    with pytest.raises(Hold, match="checked original"):
        d.start(tmp_path/"candidate", KEY, "cycle", None, tmp_path, tmp_path,
                retry=tmp_path if retry else None, failed=failed)


def test_kr_publication_during_us_review(tmp_path, monkeypatch):
    from scripts.us.archives import merge_sitemap

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(wire, "ROOT", tmp_path)
    monkeypatch.setattr(d, "ROOT", tmp_path)
    def commit(files):
        for name, data in files.items():
            path = tmp_path / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(data if isinstance(data, str) else json.dumps(data))
        wire.git("add", ".")
        wire.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "test")
        return wire.git("rev-parse", "HEAD")

    wire.git("init", "-q")
    old = merge_sitemap("", ["https://fdo2a.github.io/posts/old.html"], KEY)
    req = dict(REQ, pin=commit({"sitemap.xml": old}))
    post = f"kr/posts/{KEY}.html"
    url = "https://fdo2a.github.io/" + post
    digest = sha256(b"approved").hexdigest()
    files = {post: "approved", "kr/posts.json": [dict(date=KEY)],
             f"reviews/prepublish/kr/{KEY}.json": dict(section="kr", date=KEY, state="reviewed",
                                                       facts_done=True, final_sha256=digest),
             f"verification/kr/{KEY}.json": dict(market="kr", date=KEY, post=dict(path=post, sha256=digest),
                                                 summary=dict(verified=True, publish_ok=True)),
             "sitemap.xml": merge_sitemap(old, [url], KEY)}
    for extra in ({"sitemap.xml": old}, {"sitemap.xml": merge_sitemap(old, [url, "extra"], KEY)},
                  {"sitemap.xml": files["sitemap.xml"].replace("old", "edit")}, {post: "changed"},
                  {"data/market_data.json": "price"}, {"thesis/data/watch.json": "mixed"}):
        wire.git("checkout", "-q", "--detach", req["pin"])
        assert not d.compatible(req, commit(files | extra))
    wire.git("checkout", "-q", "--detach", req["pin"])
    base = commit(files)
    assert d.compatible(req, base)
    assert d.compatible(req, commit({"thesis/data/watch.json": "refresh"}))
    assert not d.compatible(req, commit({post: "revised"}))
    wire.git("checkout", "-q", "--detach", base)
    news = f"kr/news/{KEY}.html"
    second = commit({news: "approved", "kr/news.json": [dict(date=KEY)],
                     f"reviews/prepublish/kr-news/{KEY}.json": dict(section="kr-news", date=KEY,
                         state="reviewed", facts_done=True, final_sha256=digest),
                     "sitemap.xml": merge_sitemap(files["sitemap.xml"], ["https://fdo2a.github.io/" + news], KEY)})
    assert d.compatible(req, second)
    tree = wire.git("rev-parse", second+"^{tree}")
    merge = wire.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                     "commit-tree", tree, "-p", base, "-p", second, "-m", "merge")
    assert not d.compatible(req, merge)
    assert not d.compatible(dict(req, pin="0"*40), base)
    wire.git("checkout", "-q", "--detach", req["pin"])
    (tmp_path / "sitemap.xml").write_text("staged US sitemap")
    wire.git("add", "sitemap.xml")
    with pytest.raises(Hold):
        d.regular.fast_forward(req["pin"], req["pin"], base)
    assert wire.git("show", ":sitemap.xml") == "staged US sitemap"


def test_review_receives_only_referenced_prior_us_hypotheses(monkeypatch):
    rows = [dict(type="hypothesis", id="prior", market="us", report_date="2026-12-10",
                 test_start_at="original time")]
    rows += [dict(rows[0], id="other"), dict(rows[0], id="foreign", market="kr"),
             dict(rows[0], id="today", report_date=KEY), dict(rows[0], id="huge", title="a"*70000)]
    def read(root, command, spec):
        assert command == "show" and spec == REQ["pin"] + ":research/us/ledger.jsonl"
        return b"\n".join(json.dumps(row).encode() for row in rows)
    monkeypatch.setattr(d, "_git", read)
    delta = "\n".join(json.dumps(dict(type="review", hypothesis_id=i, market="us", report_date=KEY))
                      for i in ("prior", "foreign", "today", "huge"))
    notes = d.prior_hypotheses(REQ["pin"], KEY, delta)
    assert "original time" in notes and "생략" in notes
    assert all(word not in notes for word in ("other", "foreign", "today", "huge"))
    assert not d.prior_hypotheses(REQ["pin"], KEY, '{"type":"cycle"}')

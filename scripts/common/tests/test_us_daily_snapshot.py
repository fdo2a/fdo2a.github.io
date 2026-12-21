import json
from hashlib import sha256

import pytest
from scripts.ci import us_daily_snapshot as daily

DAY = "2026-12-14"
PIN = "a"*40
CYCLE = "us-2026-12-14-daily-cycle"


def packet(root):
    for folder in ("research/us/evidence", "data"):
        (root/folder).mkdir(parents=True)
    for name, obj in [("posts.json", []), ("data/macro.json", {"report_date":"2026-12-11"}),
                      ("data/market_data.json", {"complete":True,"report_date":DAY})]:
        (root/name).write_text(json.dumps(obj))
    (root/"research/us/ledger.jsonl").write_bytes(b"")
    row = dict(type="cycle", id=CYCLE, market="us", report_date=DAY, sources=[],
               recorded_at="2026-12-14T22:00:00+00:00")
    return daily.encode(PIN, DAY, CYCLE, json.dumps(row)+"\n", {}, "evidence only")


@pytest.mark.parametrize("problem", ["published", "listed", "future_macro", "bad_pin", "stale",
                                    "extra", "wrong_cycle", "changed", "ok"])
def test_daily_input(tmp_path, monkeypatch, problem):
    raw = packet(tmp_path)
    p = json.loads(raw)
    monkeypatch.setattr(daily.research_ledger, "read_records", lambda root:[json.loads(p["delta"])])
    if problem=="published":
        (tmp_path/"posts").mkdir()
        (tmp_path/f"posts/{DAY}.html").touch()
    if problem=="listed": (tmp_path/"posts.json").write_text(json.dumps([dict(date=DAY)]))
    if problem=="future_macro": (tmp_path/"data/macro.json").write_text(json.dumps(dict(report_date=DAY)))
    if problem=="bad_pin": p["pin"]="b"*40
    if problem=="stale": (tmp_path/"data/market_data.json").write_text("{}")
    if problem=="extra": p["evidence"]["../macro.json"]="poison"
    if problem=="wrong_cycle": p["cycle"]="other"
    raw=json.dumps(p).encode()
    digest=sha256(raw).hexdigest()
    if problem=="changed": raw+=b" "
    if problem=="ok":
        assert daily.prepare(tmp_path,raw,digest,PIN,DAY)["cycle"]==CYCLE
        assert not (tmp_path/"data/macro_next.json").exists()
    else:
        with pytest.raises(ValueError):daily.prepare(tmp_path,raw,digest,PIN,DAY)


@pytest.mark.parametrize("bad", ["wrong_date", "missing", "link", "wrong_cycle", "ok"])
def test_daily_decisions(tmp_path,bad):
    macro=tmp_path/"macro_next.json"
    if bad=="link":macro.symlink_to(tmp_path/"book")
    if bad!="missing":macro.write_text(json.dumps(dict(report_date="2026-12-11" if bad=="wrong_date" else DAY)))
    draft=f'<p data-research-cycle="{CYCLE}"></p>'.encode() if bad!="wrong_cycle" else b"no cycle"
    if bad=="ok":
        assert daily.writer_files(tmp_path,DAY,CYCLE,draft)["macro_next.json"]==macro.read_text()
    else:
        with pytest.raises(ValueError):daily.writer_files(tmp_path,DAY,CYCLE,draft)


@pytest.mark.parametrize("correction", [False, True])
def test_daily_fresh_book_and_revision(monkeypatch, tmp_path, correction):
    from scripts.ci import codex_report_replay as R
    raw = packet(tmp_path)
    if correction:
        approved = f'<p data-research-cycle="{CYCLE}">parent</p>'.encode()
        status = dict(state="reviewed", section="us", date=DAY, reviewer="codex", review_model="gpt-6.3-astra", request_id="us-x",
                      source_html_sha256=sha256(approved).hexdigest(), draft_sha=PIN)
        result = dict(status="reviewed", reviewer="codex", model="gpt-6.3-astra", review="check", request_id="us-x", draft_sha=PIN)
        raw = daily.revise(raw, {"draft.html":approved, "first.html":b"oldest",
                            "macro_next.json":json.dumps(dict(report_date=DAY)).encode()},
                           status, result, "check claims", 123, manifest_for(status, result))
    data = raw, sha256(raw).hexdigest()
    monkeypatch.setattr(R, "git", lambda root, *args: "2026-12-14T21:55:00Z" if args[0] == "show" else PIN)
    monkeypatch.setattr(R, "unpack", lambda src, pin, work: packet(work))
    monkeypatch.setattr(daily.research_ledger, "read_records",
                        lambda root: [json.loads((root/"ledger.jsonl").read_bytes())])
    monkeypatch.setattr(R.subprocess, "run", lambda cmd, **kw: R.subprocess.CompletedProcess(cmd, 0))
    def write(work, prompt, result, timeout):
        assert "PREVIOUS" in prompt
        assert not (work/"data/macro_next.json").exists()
        trial=work/"trial"
        if correction:
            assert (trial/"first.html").read_bytes()==b"oldest"
            assert (trial/"feedback.txt").read_text()=="check claims"
            revised = "initial" in (trial/"draft.html").read_text()
        else:
            revised=(trial/"first.html").exists()
        if revised:
            assert json.loads((trial/"macro_next.json").read_bytes())["value"]==1
        (trial/"draft.html").write_text(f'<body data-research-cycle="{CYCLE}">market claim research claim '
                                        + ("corrected" if revised else "initial") + "</body>")
        (trial/"macro_next.json").write_text(json.dumps(dict(report_date=DAY,value=1+revised)))

    def review(work, prompt, **kwargs):
        revised="corrected" in (work/"trial/draft.html").read_text()
        if correction:
            assert (work/"trial/first.html").read_bytes()==b"oldest"
            assert (work/"trial/previous.html").read_bytes()==approved
            assert "feedback.txt" in prompt
        assert json.loads((work/"data/macro_next.json").read_bytes())["value"]==1+revised
        assert json.loads((work/"data/macro.json").read_bytes())["report_date"]<DAY
        return dict(verdict="approved" if revised else "changes_required",findings=["first finding"],
                    evidence=[dict(claim="market claim",path="data/market_data.json",excerpt="complete"),
                              dict(claim="research claim",path=daily.LEDGER,excerpt=CYCLE)])
    monkeypatch.setattr(R, "codex", write)
    monkeypatch.setattr(R.astra_review, "review", review)
    out=tmp_path/"output"
    R.replay(tmp_path,"us",DAY,PIN,out,10,2,daily_input=data)
    proof=json.loads((out/"replay.json").read_bytes())
    assert proof["review"]=="approved" and proof["attempt"]==2
    assert proof["first_attempt"]["review"]=="changes_required"
    assert proof["first_attempt"]["writer"]!=proof["writer"]
    assert proof["inputs"]["research_sha256"]==data[1]
    with pytest.raises(ValueError):
        R.replay(tmp_path,"kr",DAY,PIN,out,10,2,daily_input=data)


@pytest.mark.parametrize("case", ["truncated", "early", "late", "corrupt", "valid"])
def test_research_clock_and_contents(tmp_path, case, monkeypatch):
    data = json.loads(packet(tmp_path))
    row = json.loads(data["delta"])
    digest = sha256(b"report").hexdigest()
    row["sources"] = [dict(sha256=digest, snapshot="evidence/"+digest)]
    if case == "early":
        row["recorded_at"] = "2026-12-14T19:30:00Z"
    if case == "late":
        row["recorded_at"] = "2026-12-15T14:30:00Z"
    delta = json.dumps(row) + ("" if case == "truncated" else "\n")
    raw = daily.encode(PIN, DAY, CYCLE, delta, {digest: b"changed" if case=="corrupt" else b"report"}, "notes")
    monkeypatch.setattr(daily.research_ledger, "read_records", lambda root: [row])
    args = tmp_path, raw, sha256(raw).hexdigest(), PIN, DAY
    if case=="valid":
        assert daily.prepare(*args)["cycle"] == CYCLE
    else:
        with pytest.raises(ValueError):
            daily.prepare(*args)


@pytest.mark.parametrize("fault", ["stale","nested","book","first","reviewer","empty","ok"])
def test_one_supplementary_revision(tmp_path, fault):
    raw = packet(tmp_path)
    html = f'<p data-research-cycle="{CYCLE}">initial</p>'.encode()
    approved = html.replace(b"initial",b"approved")
    review = dict(status="reviewed", reviewer="codex", model="gpt-6.3-astra", review="check claims", request_id="us-x",draft_sha=PIN)
    if fault == "reviewer":
        review["reviewer"]="claude"
    status = dict(state="reviewed",section="us",date=DAY,reviewer="codex", review_model="gpt-6.3-astra",request_id="us-x",
                  source_html_sha256=sha256(approved).hexdigest(),draft_sha=PIN)
    if fault == "stale":
        status["source_html_sha256"]="0"*64
    files = {"draft.html":approved,"first.html":html,
             "macro_next.json":json.dumps(dict(report_date=DAY)).encode()}
    def make():
        data = daily.revise(raw, files, status, review, "check" if fault!="empty" else "", 123, manifest_for(status,review))
        if fault=="nested":
            daily.revise(data,files,status,review,"again",123,manifest_for(status,review))
        body = json.loads(data)
        if fault in ("book","first"):
            body["revision"]["files"]["first.html" if fault=="first" else "macro_next.json"]=json.dumps(dict(report_date=DAY,modified=True))
        return daily.revision(body)
    if fault=="ok":
        assert make()["files"]["first.html"].encode()==html
    else:
        with pytest.raises(ValueError):
            make()


def manifest_for(status, result):
    raw = json.dumps(dict(data_commit=PIN, request_id=status["request_id"],
                          source_html_sha256=status["source_html_sha256"])).encode()
    result["manifest_sha256"] = sha256(raw).hexdigest()
    return raw

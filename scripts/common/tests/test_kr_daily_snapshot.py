import json
from hashlib import sha256
import pytest
from scripts.ci import us_daily_snapshot as daily, codex_report_replay as replay

DAY = "2026-12-14"
PIN = "a"*40

@pytest.mark.parametrize("case", ["old", "published", "wrong_market", "wrong_time", "stale", "ok"])
def test_kr_prior_and_research(tmp_path, monkeypatch, case):
    (tmp_path/"research/kr/evidence").mkdir(parents=True)
    (tmp_path/"kr/data").mkdir(parents=True)
    (tmp_path/"research/kr/ledger.jsonl").write_bytes(b"")
    (tmp_path/"kr/data/kr_stance.json").write_text(json.dumps({"date":DAY if case=="stale" else "2026-12-11"}))
    (tmp_path/"kr/data/kr_market_data.json").write_text(json.dumps({"report_date":DAY, "complete":case!="old"}))
    (tmp_path/"kr/posts.json").write_text('[{"date":"2026-12-14"}]' if case=="published" else "[]")
    row = dict(type="cycle", id="cycle1", market="us" if case=="wrong_market" else "kr",
               report_date=DAY, sources=[], recorded_at=DAY+("T03:11:00Z" if case=="wrong_time" else "T09:21:00Z"))
    raw = daily.encode(PIN, DAY, "cycle1", json.dumps(row)+"\n", {}, "notes")
    monkeypatch.setattr(daily.research_ledger, "read_records",lambda root:[row])
    def prepare():
        return daily.prepare(tmp_path,raw,sha256(raw).hexdigest(),PIN,DAY,market="kr")
    if case!="ok":
        with pytest.raises(ValueError): prepare()
    else:
        assert prepare()["cycle"]=="cycle1"
        assert json.loads((tmp_path/"kr/data/kr_stance.json").read_bytes())["date"] < DAY


def test_kr_new_stance(tmp_path):
    draft = b'<div data-research-cycle="c"></div>'
    path = tmp_path/"kr_stance_next.json"
    path.write_text('{"date":"2026-12-11"}')
    with pytest.raises(ValueError): daily.writer_files(tmp_path,DAY,"c",draft,market="kr")
    path.write_text(json.dumps({"date":DAY}))
    assert daily.writer_files(tmp_path,DAY,"c",draft,market="kr")=={path.name:path.read_text()}
    command, = replay.factual_gates("kr",DAY,draft,"",live_kr=True)
    assert command[command.index("--stance-next")+1]=="trial/kr_stance_next.json"

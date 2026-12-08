"""Bind the Japanese-first worker output to the scheduler's frozen inputs."""

import json
from pathlib import Path

from scripts.japan import native_daily as N

SOURCE_FIELDS = ("news_url", "news_title", "news_published", "official_url",
                 "official_title", "official_published")
ARTIFACTS = ("pair.json", "ja.html", "ko.html")
STAGED = "native"
APPROVED_NEWS = "native-news.json"


def metadata(packet):
    return {key: packet[key] for key in SOURCE_FIELDS}


def approved_news(session, collected, source, korean):
    if set(source) != set(SOURCE_FIELDS):
        raise N.Invalid("Invalid source metadata fields")
    # Use the same URL and calendar checks without transferring the original bodies.
    N.source_packet(source | {"day": session, "news_text": "checked", "official_text": "checked"}, session)
    if collected.get("report_date") != session:
        raise N.Invalid("Wrong session in the frozen news collection")
    current = [row for row in collected["items"] if row.get("url") == source["news_url"]]
    if len(current) != 1:
        raise N.Invalid("Article does not uniquely match the frozen news collection")
    row = N._news_row(source, korean["news_body"])
    return dict(collected, items=[row, *[r for r in collected["items"] if r is not current[0]]])


def verify(run_dir, session, bundle):
    from scripts.japan import native_release as R

    run_dir = Path(run_dir)
    day, pair, pages = R._validated(Path(bundle))
    if day != session or pair.get("corrects") is not None:
        raise N.Invalid("Wrong report session or a correction bundle was submitted for first publication")
    record = json.loads((run_dir / "inputs.json").read_bytes())
    context = N.approval_context(pair["approvals"]["ja"])
    if context.get("input_commit") != record["input_commit"]:
        raise N.Invalid("Approval uses a different frozen commit")
    if context.get("schedule_run_id") != record["run_id"]:
        raise N.Invalid("Approval belongs to a different scheduled run")
    sources = pair["sources"]
    if N.digest(sources) != context.get("source_meta_sha256"):
        raise N.Invalid("Approved source metadata changed")
    root = run_dir / "root"
    snap = json.loads(N.J.snapshot_path(root, session).read_bytes())
    records = N.research_ledger.read_records(N.J.research_root(root)) if N.R.J.required(session) else []
    boj = N.J.boj_state(root, session)
    for key, payload in (("snapshot_sha256", snap), ("research_sha256", records), ("boj_sha256", boj)):
        if context.get(key) != N.digest(payload):
            raise N.Invalid(f"Approved input changed: {key}")
    raw_news = json.loads(N.J.news_path(root, session).read_bytes())
    news = approved_news(session, raw_news, sources, pair["ko"])
    return pair, pages, news


def public_record(pair):
    return {
        "owner": "jp-native",
        "session": pair["session"],
        "titles": {lang: {"date": pair["session"], "title": pair[lang]["title"],
                          "headline": pair[lang]["summary"]} for lang in ("ja", "ko")},
        "sources": pair["sources"],
        "news_body": pair["ko"]["news_body"],
        "approvals": pair["approvals"],
        "corrects": pair.get("corrects"),
        "version": 1,
    }


def published_news(root, session, collected):
    from scripts.ja.native_owner import OWNERS

    path = Path(root) / OWNERS / f"{session}.json"
    if not path.exists():
        return collected
    record = json.loads(path.read_bytes())
    source = record["sources"]
    if (record["owner"] != "jp-native" or record["session"] != session
            or N.digest(source) != record["approvals"]["ja"]["source_meta_sha256"]):
        raise N.Invalid("Invalid published native news provenance")
    return approved_news(session, collected, source, record)

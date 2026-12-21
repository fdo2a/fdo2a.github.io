"""Supply only the in-progress daily research cycle to an unpublished collector snapshot."""
from base64 import b64decode, b64encode
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from hashlib import sha256
import json
import re

from scripts.common import research_ledger, numsrc
from scripts.ci.news_snapshot import _git

MODE = "private_us_daily_preflight"
LEDGER = "research/us/ledger.jsonl"
MAX_PACKET_BYTES = 12_000_000


def encode(pin, day, cycle, delta, evidence, notes):
    return json.dumps(dict(pin=pin, day=day, cycle=cycle, delta=delta, notes=notes,
                           evidence={k: b64encode(v).decode() for k, v in evidence.items()}),
                      sort_keys=True, ensure_ascii=False).encode()


def referenced(rows, day, market="us"):
    names = set()
    for row in rows:
        if row["market"] != market or row["report_date"] != day:
            raise ValueError("Unexpected research market or session")
        for item in row["sources"]:
            name = item["sha256"]
            if not re.fullmatch("[a-f0-9]{64}", name) or item["snapshot"] != "evidence/" + name:
                raise ValueError("Invalid evidence reference")
            names.add(name)
    return names


def paths(market):
    if market not in ("us", "kr"):
        raise ValueError("Invalid daily market")
    return ("kr/" if market == "kr" else ""), f"research/{market}/ledger.jsonl"


def build(root, pin, day, cycle, notes, *, market="us"):
    _, ledger = paths(market)
    root = root.resolve()
    before = _git(root, "show", f"{pin}:{ledger}")
    updated = (root / ledger).read_bytes()
    if not updated.startswith(before) or len(updated) == len(before):
        raise ValueError("Daily research must append to the original ledger")
    delta = updated[len(before):].decode()
    names = referenced([json.loads(x) for x in delta.splitlines()], day, market)
    evidence = {}
    for name in sorted(names):
        path = root / f"research/{market}/evidence" / name
        if not path.is_file() or path.resolve() != path.absolute():
            raise ValueError("Missing research source or unexpected link")
        evidence[name] = path.read_bytes()
    return encode(pin, day, cycle, delta, evidence, notes)


def kr_window(day):
    start = datetime.combine(date.fromisoformat(day), time(17), ZoneInfo("Asia/Seoul"))
    return start, start + timedelta(hours=16)


def prepare(root, raw, digest, pin, day, *, market="us"):
    prefix, ledger_name = paths(market)
    kr = market == "kr"
    root = root.resolve()
    if (not 0 < len(raw) <= MAX_PACKET_BYTES or sha256(raw).hexdigest() != digest
            or not re.fullmatch("[0-9a-f]{40}", pin) or date.fromisoformat(day).isoformat() != day):
        raise ValueError("Wrong or oversized daily input")
    p = json.loads(raw)
    if kr and "revision" in p:
        raise ValueError("Unexpected Korean revision packet")
    rev = revision(p)
    if (set(p) - {"revision"} != {"pin", "day", "cycle", "delta", "evidence", "notes"}
            or p["pin"] != pin or p["day"] != day or not re.fullmatch("[a-zA-Z0-9_-]+", p["cycle"])
            or not isinstance(p["notes"], str) or not p["notes"].strip()):
        raise ValueError("Wrong research packet")
    forbidden = (".git", "trial", f"{prefix}posts/{day}.html", f"verification/{market}/{day}.json",
                 f"reviews/prepublish/{market}/{day}.json", f"{prefix}data/removed.json",
                 "kr/data/kr_stance_next.json" if kr else "data/macro_next.json", "research_notes.md")
    if any((root / x).exists() or (root / x).is_symlink() for x in forbidden):
        raise ValueError("Unexpected prior output at daily publication pin")
    def load(name):
        return json.loads((root/name).read_bytes())
    collection = load("kr/data/kr_market_data.json" if kr else "data/market_data.json")
    prior = load("kr/data/kr_stance.json")["date"] if kr else load("data/macro.json")["report_date"]
    if (collection.get("complete") is not True or collection.get("report_date") != day
            or date.fromisoformat(prior) >= date.fromisoformat(day)
            or any(row["date"] >= day for row in load(prefix + "posts.json"))):
        raise ValueError("Stale, incomplete or already published session")
    if not p["delta"].endswith("\n"):
        raise ValueError("Incomplete ledger delta")
    entries = [json.loads(x) for x in p["delta"].splitlines()]
    if (not entries or entries[-1]["type"] != "cycle" or entries[-1]["id"] != p["cycle"]
            or referenced(entries, day, market) != set(p["evidence"])):
        raise ValueError("Unexpected evidence or cycle")
    ledger = root / ledger_name
    if ledger.resolve() != ledger or not ledger.is_file():
        raise ValueError("Untrusted ledger path")
    for name, encoded in p["evidence"].items():
        path = ledger.parent / "evidence" / name
        data = b64decode(encoded, validate=True)
        if (sha256(data).hexdigest() != name or path.resolve() != path
                or path.exists() and path.read_bytes() != data):
            raise ValueError("Evidence mismatch")
        if not path.exists():
            path.write_bytes(data)
    with ledger.open("ab") as f:
        f.write(p["delta"].encode())
    saved = research_ledger.read_records(ledger.parent)
    last = saved[-1]
    if saved[-len(entries):] != entries:
        raise ValueError("Invalid final cycle")
    start = datetime.combine(date.fromisoformat(day), time(16, 45), ZoneInfo("America/New_York"))
    end = start + timedelta(hours=16, minutes=45)
    if kr:
        start, end = kr_window(day)
    for entry in entries:
        stamp = datetime.fromisoformat(entry["recorded_at"])
        if stamp.tzinfo is None or not start <= stamp < end:
            raise ValueError("Research outside the regular daily run window")
    (root / "research_notes.md").write_text(p["notes"], encoding="utf-8")
    extra = dict(first_ever_sha256=rev["first_ever_sha256"], revision_of=rev["run"]) if rev else {}
    return dict(cycle=p["cycle"], as_of=last["recorded_at"], research_sha256=digest, **extra,
                ledger_sha256=sha256(ledger.read_bytes()).hexdigest())


def writer_files(trial, day, cycle, draft, *, market="us"):
    paths(market)
    kr = market == "kr"
    if f'data-research-cycle="{cycle}"'.encode() not in draft or "확인필요".encode() in draft:
        raise ValueError("Missing daily cycle or unresolved text")
    files = {}
    for name, size in (("kr_stance_next.json" if kr else "macro_next.json", 256000), ("removed.json", 64000)):
        path = trial / name
        if name == "removed.json" and not path.exists() and not path.is_symlink():
            continue
        if (not path.is_file() or path.is_symlink() or path.stat().st_nlink != 1
                or not 0 < path.stat().st_size <= size):
            raise ValueError("Invalid daily writer output")
        files[name] = path.read_bytes().decode()
        # The complete macro and removal-history checks run in run_gates on a fresh copy.
        if name == "removed.json":
            numsrc.load_removed(path)
        elif json.loads(files[name]).get("date" if kr else "report_date") != day:
            raise ValueError("Expected today's new decision")
    return files


# The independent US reviewer sees the frozen evidence without the writer runbook.
US_DAILY_ANALYSIS = (
    "US daily editorial guidance for writing and review. Keep the reasoning behind the investment "
    "view in visible prose. Summarize any material gap between market pricing and our forecast "
    "over the same horizon. Explain the drivers of major releases, how they affect assets, and "
    "what conflicting indicators in tables imply. Keep relevant counterevidence and alternatives. "
    "Through the evaluation date, compare each tracked hypothesis's latest result with its original "
    "window, benchmark, support and weakening criteria and material limits on causal inference. "
    "Distinguish interim from final results. State data gaps without inventing observations or rules. "
    "Use precise financial terms and informative subheadings. Retain figures serving distinct "
    "analytical purposes. Do not reject for length or stylistic preference alone. All factual, "
    "mandatory wording and validation requirements still apply. "
)


KR_US_YIELD_CHECK = (
    "For any comparison with the prior U.S. session, read data/market_data.json in this frozen "
    "checkout. For the U.S. 10-year Treasury check yields.10Y. The U.S. file's report_date and "
    "row date must both match the last completed U.S. trading session before the Korean close. "
    "Skip U.S. holidays and weekends. A later or stale observation, missing row, missing bp or "
    "missing prev_date cannot support a direction. Verify source, level, bp and prev_date. "
    "For basis cut_1600_et use the actual stamp_et "
    "near 16:00 ET, not an official close. Check Korean yields separately in kr/data/kr_econ.json "
    "using each series' own observation date. Identify both tenors explicitly and compare the "
    "U.S. 10Y with 국고채 10년 independently of any Korean 3Y quote. Notes alone cannot "
    "substantiate either rate. "
)


def instructions(cycle, market="us"):
    if market == "kr":
        return (f"KR STEP 1 is complete. The active research cycle is {cycle}. Read research_notes.md "
                "and research/kr/ledger.jsonl. kr/data/kr_stance.json is the prior stance. Create the new "
                "trial/kr_stance_next.json and trial/draft.html with today's stance and an exact cycle marker. "
                "Use trial/ for scratch files and --workspace, kr/data as --datadir. Render the report, "
                "fill numbers, apply readability, and check gates. For gate commands use a dated HTML "
                "copy and --stance-next trial/kr_stance_next.json. Preserve trial/first.html on revision, "
                "record any removed numbers in trial/removed.json. Never change the original data. "
                + KR_US_YIELD_CHECK
                + "If the U.S. observation is missing, stale or inconsistent, omit the unsupported "
                  "comparison and explain the data limitation. ")

    return (f"US daily STEP 1 is complete. Use the active cycle {cycle} from research/us/ledger.jsonl "
            "and research_notes.md. data/macro.json is the PREVIOUS session's book. Write a NEW "
            "trial/macro_next.json for today's session as well as trial/draft.html. Do not change "
            "the source data. Use trial/ for your temporary workspace. For run_gates.py put a copy "
            "of the data directory and your macro_next.json in a scratch datadir inside trial/. "
            "Run the mandatory render, number fill, readability and colors steps. Use trial/first.html "
            "as the first submitted draft on revision, record removed numbers in trial/removed.json. "
            "Reviewers get a fresh copy of STEP 1, the new book and the HTML. "
            "After editing, restore any lost evidence or reasoning supported by the snapshot. "
            + US_DAILY_ANALYSIS)


def revise(raw, approved, status, result, facts, run, manifest):
    """Attach one real Claude supplemental review to an already verified private candidate."""
    packet = json.loads(raw)
    if "revision" in packet:
        raise ValueError("A second supplementary correction requires recovery")
    files = {k: approved[k].decode() for k in ("first.html", "draft.html", "macro_next.json", "removed.json")
             if k in approved}
    packet["revision"] = dict(files=files, depth=1, run=run, status=status, result=result, facts=facts,
                              manifest=manifest.decode(),
                              hashes={name:sha256(value.encode()).hexdigest() for name, value in files.items()},
                              first_ever_sha256=sha256(approved["first.html"]).hexdigest(),
                              parent_sha256=sha256(raw).hexdigest())
    revision(packet)
    return json.dumps(packet, sort_keys=True, ensure_ascii=False).encode()


def revision(packet):
    try:
        return _revision(packet)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Malformed correction") from exc


def _revision(packet):
    if "revision" not in packet:
        return None
    prior = packet.copy()
    rev = prior.pop("revision")
    files, status, result = rev["files"], rev["status"], rev["result"]
    manifest = json.loads(rev["manifest"])
    if (sha256(rev["manifest"].encode()).hexdigest() != result["manifest_sha256"]
            or manifest["data_commit"] != packet["pin"] or manifest["request_id"] != result["request_id"]
            or manifest["source_html_sha256"] != status["source_html_sha256"]
            or rev["hashes"] != {k:sha256(v.encode()).hexdigest() for k, v in files.items()}
            or rev["depth"] != 1 or type(rev["run"]) is not int or rev["run"] < 1
            or rev["parent_sha256"] != sha256(json.dumps(prior, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            or set(files) - {"first.html", "draft.html", "macro_next.json", "removed.json"}
            or sha256(files["first.html"].encode()).hexdigest() != rev["first_ever_sha256"]
            or sha256(files["draft.html"].encode()).hexdigest() != status["source_html_sha256"]
            or status["state"] != "reviewed" or result["status"] != "reviewed"
            or result["reviewer"] != "codex" or status["reviewer"] != "codex"
            or result.get("model") != "gpt-6.3-astra" or status.get("review_model") != "gpt-6.3-astra"
            or status["section"] != "us" or status["date"] != packet["day"]
            or any(result[k] != status[k] for k in ("request_id", "draft_sha"))
            or not result["review"].strip() or not rev["facts"].strip()
            or json.loads(files["macro_next.json"])["report_date"] != packet["day"]):
        raise ValueError("Invalid or stale supplemental review")
    return rev

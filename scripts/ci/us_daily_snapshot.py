"""Supply only the in-progress US research cycle to an unpublished collector snapshot."""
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


def encode(pin, day, cycle, delta, evidence, notes):
    return json.dumps(dict(pin=pin, day=day, cycle=cycle, delta=delta, notes=notes,
                           evidence={k: b64encode(v).decode() for k, v in evidence.items()}),
                      sort_keys=True, ensure_ascii=False).encode()


def referenced(rows, day):
    names = set()
    for row in rows:
        if row["market"] != "us" or row["report_date"] != day:
            raise ValueError("Unexpected research market or session")
        for item in row["sources"]:
            name = item["sha256"]
            if not re.fullmatch("[a-f0-9]{64}", name) or item["snapshot"] != "evidence/" + name:
                raise ValueError("Invalid evidence reference")
            names.add(name)
    return names


def build(root, pin, day, cycle, notes):
    root = root.resolve()
    before = _git(root, "show", f"{pin}:{LEDGER}")
    updated = (root / LEDGER).read_bytes()
    if not updated.startswith(before) or len(updated) == len(before):
        raise ValueError("Daily research must append to the original ledger")
    delta = updated[len(before):].decode()
    names = referenced([json.loads(x) for x in delta.splitlines()], day)
    evidence = {}
    for name in sorted(names):
        path = root / "research/us/evidence" / name
        if not path.is_file() or path.resolve() != path.absolute():
            raise ValueError("Missing research source or unexpected link")
        evidence[name] = path.read_bytes()
    return encode(pin, day, cycle, delta, evidence, notes)


def prepare(root, raw, digest, pin, day):
    root = root.resolve()
    if (not 0 < len(raw) <= 12_000_000 or sha256(raw).hexdigest() != digest
            or not re.fullmatch("[0-9a-f]{40}", pin) or date.fromisoformat(day).isoformat() != day):
        raise ValueError("Wrong or oversized daily input")
    p = json.loads(raw)
    if (set(p) != {"pin", "day", "cycle", "delta", "evidence", "notes"}
            or p["pin"] != pin or p["day"] != day or not re.fullmatch("[a-zA-Z0-9_-]+", p["cycle"])
            or not isinstance(p["notes"], str) or not p["notes"].strip()):
        raise ValueError("Wrong research packet")
    forbidden = (".git", "trial", f"posts/{day}.html", f"verification/us/{day}.json",
                 f"reviews/prepublish/us/{day}.json", "data/macro_next.json", "data/removed.json",
                 "research_notes.md")
    if any((root / x).exists() or (root / x).is_symlink() for x in forbidden):
        raise ValueError("Unexpected prior output at the US publication pin")
    def load(name):
        return json.loads((root/name).read_bytes())
    market = load("data/market_data.json")
    if (market.get("complete") is not True or market.get("report_date") != day
            or date.fromisoformat(load("data/macro.json")["report_date"]) >= date.fromisoformat(day)
            or any(row["date"] >= day for row in load("posts.json"))):
        raise ValueError("Stale, incomplete or already published US session")
    if not p["delta"].endswith("\n"):
        raise ValueError("Incomplete ledger delta")
    entries = [json.loads(x) for x in p["delta"].splitlines()]
    if (not entries or entries[-1]["type"] != "cycle" or entries[-1]["id"] != p["cycle"]
            or referenced(entries, day) != set(p["evidence"])):
        raise ValueError("Unexpected evidence or cycle")
    ledger = root / LEDGER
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
    for entry in entries:
        stamp = datetime.fromisoformat(entry["recorded_at"])
        if stamp.tzinfo is None or not start <= stamp < end:
            raise ValueError("Research outside the regular US run window")
    (root / "research_notes.md").write_text(p["notes"], encoding="utf-8")
    return dict(cycle=p["cycle"], as_of=last["recorded_at"], research_sha256=digest,
                ledger_sha256=sha256(ledger.read_bytes()).hexdigest())


def writer_files(trial, day, cycle, draft):
    if f'data-research-cycle="{cycle}"'.encode() not in draft or "확인필요".encode() in draft:
        raise ValueError("Missing daily cycle or unresolved text")
    files = {}
    for name, size in (("macro_next.json", 256000), ("removed.json", 64000)):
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
        elif json.loads(files[name]).get("report_date") != day:
            raise ValueError("Expected today's new macro book")
    return files


def instructions(cycle):
    return (f"US daily STEP 1 is complete. Use the active cycle {cycle} from research/us/ledger.jsonl "
            "and research_notes.md. data/macro.json is the PREVIOUS session's book. Write a NEW "
            "trial/macro_next.json for today's session as well as trial/draft.html. Do not change "
            "the source data. Use trial/ for your temporary workspace. For run_gates.py put a copy "
            "of the data directory and your macro_next.json in a scratch datadir inside trial/. "
            "Run the mandatory render, number fill, readability and colors steps. Use trial/first.html "
            "as the first submitted draft on revision, record removed numbers in trial/removed.json. "
            "Reviewers get a fresh copy of STEP 1, the new book and the HTML. ")

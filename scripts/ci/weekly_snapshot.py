"""Regenerate the weekly inputs before either model sees the private snapshot."""
from datetime import date, datetime
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from scripts.ci import routine_due as due

MODE = "private_weekly_preflight"
KINDS = ("us-weekly", "kr-weekly")


def validate(work, kind, key, as_of):
    if kind not in KINDS or date.fromisoformat(key + "-1").strftime("%G-W%V") != key:
        raise ValueError("Unknown weekly market or key")
    now = datetime.fromisoformat(as_of)
    if now.tzinfo is None:
        raise ValueError("Missing frozen timezone")
    market = kind[:2]
    base = "kr/" if market == "kr" else ""
    friday = date.fromisoformat(key + "-5").isoformat()
    forbidden = [".git", f"{base}weekly/{key}.html", f"reviews/prepublish/{kind}/{friday}.json",
                 f"verification/{kind}/{friday}.json"]
    if market == "us":
        forbidden.append(f"data/weekly_ext/{key}.insight.json")
    if any((work / name).exists() or (work / name).is_symlink() for name in forbidden):
        raise ValueError("Weekly snapshot contains a published answer")
    if any(row.get("key") == key for row in json.loads((work / f"{base}weekly.json").read_bytes())):
        raise ValueError("Weekly report already listed")
    cal = json.loads((work / "data/market_holidays.json").read_bytes())
    markets = {"us", market}
    calendars = {m: (cal[m]["dates"], cal[m]["valid_through"]) for m in markets}
    aggs = {}
    for m in markets:
        path = ("kr/" if m == "kr" else "") + f"data/weekly/{key}.json"
        agg = aggs[m] = json.loads((work / path).read_bytes())
        if (agg["key"] != key or agg["span"] != "weekly" or not
                date.fromisoformat(key + "-1") <= date.fromisoformat(agg["start_date"]) <=
                date.fromisoformat(agg["end_date"]) <= date.fromisoformat(friday)):
            raise ValueError("Mismatched weekly aggregate")
    if due.weekly_holds(key, markets, now, calendars, aggs):
        raise ValueError("Weekly sessions or data are incomplete")
    if market == "us":
        ext = json.loads((work / f"data/weekly_ext/{key}.json").read_bytes())
        if ext["key"] != key or ext["end_date"] != aggs[market]["end_date"]:
            raise ValueError("Wrong weekly snapshot")
    return aggs[market]


# The archived CLI uses datetime.now solely for FOMC table freshness. Bind
# that one module's clock to the original instant without editing the archive.
DIAG = """import datetime as dt, sys, types
from scripts import build_weekly_insight as tool
instant=dt.datetime.fromisoformat(sys.argv[2])
class Clock(dt.datetime):
    @classmethod
    def now(cls, tz):
        return instant.astimezone(tz)
tool.dt=types.SimpleNamespace(datetime=Clock, timezone=dt.timezone, timedelta=dt.timedelta)
raise SystemExit(tool.main(['diag','--key',sys.argv[1]]))
"""


def run(work, *args):
    from scripts.ci.codex_report_replay import check_env
    subprocess.run([sys.executable, *args], cwd=work, check=True, timeout=120,
                   env=dict(check_env(), PYTHONDONTWRITEBYTECODE="1", TZ="Asia/Seoul"),
                   stdout=subprocess.DEVNULL)


def digests(work, names):
    return {name: sha256((work / name).read_bytes()).hexdigest() for name in names}


def prepare(work, kind, key, as_of):
    agg = validate(work, kind, key, as_of)
    market = kind[:2]
    prefix = "kr/" if market == "kr" else ""
    recap = f"recap_{market}.json"
    score = "data/period_scorecard.json"
    run(work, "scripts/build_recap_source.py", "--posts-dir", prefix+"posts", "--listing",
        prefix+"posts.json", "--span", "weekly", "--key", key, "--start", agg["start_date"],
        "--end", agg["end_date"], "--out", recap)
    run(work, "scripts/build_scorecard.py", "--agg", f"data/weekly/{key}.json", "--datadir",
        "data", "--spans", "4,12", "--out", score)
    paths = [recap, score, "data/history/period_scorecard.jsonl", f"{prefix}data/weekly/{key}.json"]
    if market == "us":
        run(work, "-c", DIAG, key, as_of)
        path = f"data/weekly_ext/{key}.insight.json"
        if "next_events" in json.loads((work / path).read_bytes()):
            raise ValueError("Unexpected writer events")
        paths.extend([path, f"data/weekly_ext/{key}.json"])
    return digests(work, paths)


def writer_files(work, kind):
    if kind == "kr-weekly":
        return {}
    result = {}
    for name in ("body.html", "meta.json"):
        path = work / "trial" / name
        if (path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1 or
                not 0 < path.stat().st_size <= 250000):
            raise ValueError("Invalid author file")
        result[name] = path.read_bytes().decode()
    return result


def assemble(work, kind, key, fields):
    if kind == "kr-weekly":
        if fields != {}:
            raise ValueError("Unexpected US inputs")
        return
    if (kind != "us-weekly" or set(fields) != {"body.html", "meta.json"}
            or any(not isinstance(s, str) or not 0 < len(s.encode()) <= 250000 for s in fields.values())):
        raise ValueError("Invalid assembly input")
    # Only read the two approved strings. Never execute the writer's files.
    with TemporaryDirectory(dir=work) as tmp:
        folder = Path(tmp)
        for name, value in fields.items():
            (folder / name).write_bytes(value.encode())
        out = folder / "assembled.html"
        run(work, "scripts/build_weekly_insight.py", "assemble", "--key", key,
            "--body", folder / "body.html", "--meta", folder / "meta.json", "--out", out)
        run(work, "scripts/apply_readability.py", out)
        return out.read_bytes()


def verify(work, kind, key, as_of, receipt, draft):
    # Git versions render the zero UTC offset as either Z or +00:00.
    allowed = (as_of,)
    if as_of.endswith("+00:00"):
        allowed += (as_of[:-6] + "Z",)
    elif as_of.endswith("Z"):
        allowed += (as_of[:-1] + "+00:00",)
    if (receipt.get("mode") != MODE or receipt.get("published") is not False
            or receipt.get("as_of") not in allowed or prepare(work, kind, key, as_of) != receipt["inputs"]):
        raise ValueError("Weekly evidence mismatch")
    rebuilt = assemble(work, kind, key, receipt["writer"])
    if rebuilt is not None and rebuilt != draft:
        raise ValueError("Weekly assembly mismatch")
    return digests(work, receipt["inputs"])

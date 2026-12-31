"""Regenerate the weekly inputs before either model sees the private snapshot."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from hashlib import sha256
import json
import re
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from scripts.ci import routine_due as due

MODE = "private_weekly_preflight"
KINDS = ("us-weekly", "kr-weekly", "jp-weekly")


def contains_relay(draft):
    """Weekly attribution names the original speaker, never an intermediary."""
    from html import unescape
    from urllib.parse import unquote
    from scripts.common.telegram_gate import BANNED, CHANNEL_WORDS, TAG_RE, word_violations

    html = draft.decode("utf-8")
    raw = unescape(unquote(html)).casefold()
    text = raw + "\n" + TAG_RE.sub("", raw)
    return bool(BANNED.search(text) or any(w.casefold() in text for w in CHANNEL_WORDS)
                or word_violations(html))


def japan_hold(work, receipt, kind, friday):
    from scripts.prepub_review import _carried
    if any(p.is_symlink() for p in (work, *receipt.parents[:3], receipt)):
        raise ValueError("Linked weekly receipt")
    if not receipt.exists():
        return None
    if not receipt.is_file() or receipt.stat().st_nlink != 1:
        raise ValueError("Unsafe weekly receipt")
    raw = receipt.read_bytes()
    record = json.loads(raw)
    if (_carried(raw, kind, friday) is None or record.get("state") != "recovery_needed"
            or record.get("next") != "person" or not re.fullmatch(
                rf"{kind}-{friday}-[0-9a-f]{{12}}", record.get("request_id") or "")):
        raise ValueError("Unexpected weekly receipt")
    return raw


def validate(work, kind, key, as_of):
    if kind not in KINDS or date.fromisoformat(key + "-1").strftime("%G-W%V") != key:
        raise ValueError("Unknown weekly market or key")
    now = datetime.fromisoformat(as_of)
    if now.tzinfo is None:
        raise ValueError("Missing frozen timezone")
    market = kind[:2]
    base = "kr/" if market == "kr" else ""
    friday = date.fromisoformat(key + "-5").isoformat()
    posts = "japan/posts" if market == "jp" else f"{base}weekly"
    receipt = work / f"reviews/prepublish/{kind}/{friday}.json"
    forbidden = [".git", f"{posts}/{key}.html",
                 f"verification/{kind}/{friday}.json"]
    if market == "us":
        forbidden.append(f"data/weekly_ext/{key}.insight.json")
    if market == "jp":
        forbidden.extend([f"reviews/prepublish/{kind}/{key}.json", f"verification/{kind}/{key}.json"])
    else:
        forbidden.append(receipt.relative_to(work))
    if any((work / name).exists() or (work / name).is_symlink() for name in forbidden):
        raise ValueError("Weekly snapshot contains a published answer")
    if any(row.get("key") == key for row in json.loads((work / f"{posts}.json").read_bytes())):
        raise ValueError("Weekly report already listed")
    cal = json.loads((work / "data/market_holidays.json").read_bytes())
    if market == "jp":
        # Only in the unpacked snapshot. The retry gate owns the live lock.
        original = japan_hold(work, receipt, kind, friday)
        post = due.japan_post_day(key, cal["jp"]["dates"])
        if now.astimezone(due.SEOUL).date() < post or post > date.fromisoformat(cal["jp"]["valid_through"]):
            raise ValueError("Missing MOF publication date or calendar coverage")
        run(work, "scripts/ci/snapshot_ready.py", "japan", "--key", key, "--end", friday)
        if original != japan_hold(work, receipt, kind, friday):
            raise ValueError("Weekly receipt changed during preflight")
        if original is not None:
            receipt.unlink()
        return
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


def japan_upcoming(events, as_of):
    """Keep scheduled times still ahead in Tokyo through the 14th calendar day."""
    instant = datetime.fromisoformat(as_of)
    if instant.tzinfo is None:
        raise ValueError("Japan calendar needs a frozen timezone")
    now = instant.astimezone(ZoneInfo("Asia/Tokyo"))
    result = []
    for event in events:
        day = date.fromisoformat(event["date"])
        if day == now.date():
            # No release time means the same-day status needs separate evidence.
            if not event.get("time_jst") or time.fromisoformat(event["time_jst"]) <= now.time():
                continue
        if now.date() <= day <= now.date() + timedelta(days=14):
            result.append(event)
    return result


def restore_close(source, pin, work, kind, key):
    """Mirror late_workspace.pin in the disposable archive, never the Git checkout."""
    if kind != "us-weekly":
        return
    from scripts.ci import late_workspace as late
    work = work.resolve()
    data = work / "data"
    market = data / "market_data.json"
    agg = data / "weekly" / f"{key}.json"
    if any(p.resolve() != p for p in (market, agg)) or (work / ".git").exists():
        raise ValueError("Expected an isolated weekly archive")
    end = json.loads(agg.read_bytes())["end_date"]
    if date.fromisoformat(json.loads(market.read_bytes())["report_date"]) <= date.fromisoformat(end):
        return

    def git(*args, binary=False):
        try:
            return subprocess.run(["git", *args], cwd=source, capture_output=True, text=not binary,
                                  check=True, timeout=120)
        except subprocess.SubprocessError as exc:
            raise ValueError("Cannot read weekly collection history") from exc

    try:
        commit = late.find_commit(end, ref=pin, git=git)
    except late.LookupFailed as exc:
        raise ValueError("Weekly history unavailable") from exc
    if not commit:
        raise ValueError("Missing complete week-end collection")
    tree = git("ls-tree", "-z", commit, "--", "data/").stdout
    for row in tree.split("\0"):
        if not row:
            continue
        meta, name = row.split("\t", 1)
        mode, typ, oid = meta.split()
        path = work / name
        if typ != "blob" or path.parent != data or late.DATED.search(path.name):
            continue
        if mode not in ("100644", "100755") or path.is_symlink():
            raise ValueError("Linked week-end input")
        if path.is_file():
            path.write_bytes(git("cat-file", "blob", oid, binary=True).stdout)


def prepare(work, kind, key, as_of):
    agg = validate(work, kind, key, as_of)
    if kind == "jp-weekly":
        diagnostic = work / f"japan/data/{key}.json"
        outputs = (diagnostic, work / f"japan/data/{key}.news.json")
        for path in outputs:
            if path.resolve() != work.resolve() / path.relative_to(work) or path.is_symlink():
                raise ValueError("Linked weekly output")
            path.unlink(missing_ok=True)
        run(work, "scripts/build_japan_weekly.py", "diag", "--key", key)
        if not all(p.is_file() and not p.is_symlink() and p.stat().st_nlink == 1 for p in outputs):
            raise ValueError("Missing fresh weekly output")
        data = json.loads(diagnostic.read_bytes())
        calendar = json.loads((work / "japan/data/calendar.json").read_bytes())
        data["next_events"] = japan_upcoming(calendar["events"], as_of)
        diagnostic.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return digests(work, [f"japan/data/{key}.json", f"japan/data/{key}.news.json",
                              f"data/weekly_ext/{key}.json"])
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
    if (kind not in ("us-weekly", "jp-weekly") or set(fields) != {"body.html", "meta.json"}
            or any(not isinstance(s, str) or not 0 < len(s.encode()) <= 250000 for s in fields.values())):
        raise ValueError("Invalid assembly input")
    # Only read the two approved strings. Never execute the writer's files.
    with TemporaryDirectory(dir=work) as tmp:
        folder = Path(tmp)
        for name, value in fields.items():
            (folder / name).write_bytes(value.encode())
        out = folder / "assembled.html"
        builder = "build_japan_weekly" if kind == "jp-weekly" else "build_weekly_insight"
        run(work, f"scripts/{builder}.py", "assemble", "--key", key,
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
    if kind == "us-weekly" and receipt.get("guide_sha256") != sha256(us_sources(work, key).encode()).hexdigest():
        raise ValueError("US weekly source guide mismatch")
    rebuilt = assemble(work, kind, key, receipt["writer"])
    if rebuilt is not None and rebuilt != draft:
        raise ValueError("Weekly assembly mismatch")
    return digests(work, receipt["inputs"])


def us_sources(work, key):
    """A compact reading guide to original, date-bounded observations on this pin."""
    work = work.resolve()
    def read(path):
        file = work/path
        if file.resolve() != file or not file.is_file():
            raise ValueError("Missing or linked source")
        return file.read_bytes()

    def load(path):
        return json.loads(read(path))

    agg = load(f"data/weekly/{key}.json")
    start, end = agg["start_date"], agg["end_date"]
    data = load("data/market_data.json")
    lens = load("data/macro_lens.json")
    ext = f"data/weekly_ext/{key}.json"
    external = load(ext)
    if data["report_date"] != end or lens["report_date"] != end:
        raise ValueError("Missing week-end research data")
    drivers = data["yield_drivers"]["rows"]
    def recent(rows, field):
        dated = [row for row in rows if date.fromisoformat(row[field]) <= date.fromisoformat(end)]
        if not dated:
            raise ValueError("Unverified external series")
        return sorted(dated, key=lambda row: row[field])[-8:]

    quotes = load("data/yields_1600.json")
    index = {}
    for line in read("research/us/ledger.jsonl").splitlines():
        row = json.loads(line)
        day = row.get("report_date", "")
        if not start <= day <= end:
            continue
        for item in row["sources"]:
            name = item["sha256"]
            if (len(name) != 64 or any(c not in "0123456789abcdef" for c in name)
                    or item["snapshot"] != "evidence/"+name):
                raise ValueError("Invalid weekly evidence address")
            if sha256(read("research/us/evidence/"+name)).hexdigest() != name:
                raise ValueError("Missing or altered weekly evidence")
            index.setdefault(day, set()).add(name)
    guide = {
        "data/market_data.json yield_drivers.rows": {k: drivers[k] for k in ("hy_spread", "real_10y")},
        "data/macro_lens.json rows.nfci": lens["rows"]["nfci"],
        "data/yields_1600.json": {k: v for k,v in quotes.items() if start <= k <= end},
        ext+" jgb": recent(external["jgb"], "date"),
        ext+" mof_flows": recent(external["mof_flows"], "week_end"),
        "research/us/evidence/ by ledger date": {k: sorted(v) for k,v in index.items()},
    }
    encoded = json.dumps(guide, ensure_ascii=False, sort_keys=True)
    if not all(guide.values()) or len(encoded.encode()) > 32000:
        raise ValueError("Incomplete or oversized US weekly source guide")
    return encoded

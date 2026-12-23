"""Hand off one collector to the private subscription worker. Never transfer raw articles."""
import argparse
from base64 import b64decode, b64encode
from datetime import date, datetime
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
from zipfile import ZipFile

REPO = "fdo2a/review-runner"
FLOW = "subscription-collect.yml"
DAY = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
LIMIT = 8_000_000
REPLY_LIMIT = 16_000_000
TASKS = {"us", "kr", "us-tg", "kr-tg", "jp", "jp-tg", "stocks", "weekly", "brokers",
         "shadow", "shadow-eval", "probe"}


def check(r):
    t, d, prev, extra = (r[k] for k in ("task", "day", "prev", "extra"))
    if (t not in TASKS or not re.fullmatch("[0-9a-f]{40}", r["base"])
            or not re.fullmatch("[0-9a-f]{32}", r["nonce"]) or type(r["refresh"]) is not bool
            or (r["refresh"] and t != "weekly")):
        raise ValueError("Bad request")
    if d or t not in {"weekly", "brokers", "shadow", "shadow-eval", "probe"}:
        if date.fromisoformat(d).isoformat() != d:
            raise ValueError("Bad session")
    if t in {"stocks", "jp-tg"}:
        if date.fromisoformat(prev).isoformat() != prev or prev >= d:
            raise ValueError("Bad prior session")
    elif prev:
        raise ValueError("Unexpected prior session")
    if t == "stocks":
        for group, code, name in extra:
            if not re.fullmatch("[0-9A-Z]{4}", code) or not isinstance(name, str) or len(name) > 256:
                raise ValueError("Bad stock")
    elif t == "jp-tg":
        for item in extra:
            if set(item) != {"guid", "url"} or not all(isinstance(v, str) for v in item.values()):
                raise ValueError("Bad link")
    elif extra is not None:
        raise ValueError("Unexpected context")


def pattern(r):
    t, d = r["task"], r["day"] or DAY
    if t in {"us", "kr", "us-tg", "kr-tg"}:
        prefix = "kr/" if t.startswith("kr") else ""
        sub = "telegram" if t.endswith("-tg") else "news"
        return f"{prefix}data/{sub}/(numbers/)?{d}[.]json"
    sub = {"jp": "news/daily", "jp-tg": "telegram", "stocks": "news/daily/stocks",
           "weekly": "news", "brokers": "news/brokers", "shadow": "news/region_shadow/result",
           "shadow-eval": "eval/news/region_shadow/result"}.get(t)
    return f"japan/data/{sub}/{d}[.]json" if sub else r"(?!)"


def validate(r, name, data):
    if len(data) > LIMIT or not re.fullmatch(pattern(r), name):
        raise ValueError("Unexpected output")
    day = Path(name).stem
    date.fromisoformat(day)
    doc = json.loads(data)
    if r["task"].startswith("shadow"):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from scripts.japan.region_shadow import valid_result
        if not valid_result(doc) or doc.get("session") != day:
            raise ValueError("Invalid comparison")
    elif r["task"] == "brokers":
        if not isinstance(doc, list) or not all(isinstance(x, dict) and x.get("summary_ko") for x in doc):
            raise ValueError("Invalid research")
    elif (not isinstance(doc, dict) or doc.get("report_date", doc.get("session")) != day
          or not isinstance(doc.get("items"), list) or not all(isinstance(x, dict) for x in doc["items"])):
        raise ValueError("Invalid daily data")

    def inspect(obj):
        if isinstance(obj, list):
            for v in obj:
                inspect(v)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if k in {"body", "raw", "article_body", "full_text", "access_token", "refresh_token"}:
                    raise ValueError("Non-public field")
                if k == "summary_ko" and v is not None and (not isinstance(v, str) or len(v) > 1200):
                    raise ValueError("Invalid summary")
                inspect(v)
    inspect(doc)
    return True


def digest(data):
    return sha256(data).hexdigest()


def bundle(r, code, changes):
    files = {}
    for name, (old, new) in changes.items():
        validate(r, name, new)
        files[name] = [digest(old), b64encode(new).decode()]
    return dict(request=r, files=files, code=code)


def apply(r, result):
    if result["request"] != r or result["code"] not in (0, 1):
        raise ValueError("Private result does not match this request")
    writes = []
    for name, (before, encoded) in result["files"].items():
        data = b64decode(encoded, validate=True)
        validate(r, name, data)
        p = Path(name)
        if p.resolve() != Path.cwd()/p:
            raise ValueError("Local input changed")
        current = p.read_bytes() if p.exists() else b""
        if digest(current) != before:
            raise ValueError("Local input changed")
        # The overnight listing can be empty even when the crawler reports complete.
        if r["task"] == "jp" and current and not json.loads(data)["items"]:
            try:
                prior = json.loads(current)
            except ValueError:
                prior = None
            if (isinstance(prior, dict) and prior.get("report_date") == r["day"]
                    and prior.get("cut") == "16:30" and prior.get("complete") is True
                    and isinstance(prior.get("items"), list) and prior["items"]):
                print(f"Keeping {name}: no articles returned on retry")
                continue
        writes.append((p, data))
    for p, data in writes:
        p.parent.mkdir(exist_ok=True, parents=True)
        tmp = p.with_suffix("." + r["nonce"])
        with tmp.open("xb") as f:
            f.write(data)
        tmp.replace(p)
    print(f"Subscription collection {r['task']}: {len(writes)} updated files")
    return result["code"]


def api(path, body=None, binary=False):
    cmd = ["gh", "api", f"repos/{REPO}/actions/{path}"]
    if body is not None:
        cmd += ["--method", "POST", "--input", "-"]
    raw = subprocess.check_output(cmd, input=json.dumps(body).encode() if body is not None else None, timeout=60)
    return raw if binary else json.loads(raw or b"{}")


def dispatch(r):
    check(r)
    flow = f"workflows/{FLOW}"
    title = "collect-" + r["nonce"]
    api(flow+"/dispatches", {"ref": "main", "inputs": {"nonce": r["nonce"], "request": json.dumps(r)}})
    # The shared subscription lock can queue multiple markets before a daily job starts.
    daily = r["task"] in {"us", "kr", "jp", "us-tg", "kr-tg", "jp-tg", "stocks"}
    execution = 1800 if r["task"] == "weekly" else 840
    end = time.monotonic() + (1200 if daily else execution)
    started = False
    rid = None
    while time.monotonic() < end:
        time.sleep(10)
        if not rid:
            runs = api(flow+"/runs?branch=main&event=workflow_dispatch&per_page=50")["workflow_runs"]
            rid = next((v["id"] for v in runs if v["display_title"] == title), None)
            if not rid:
                continue
        run = api(f"runs/{rid}")
        if daily and not started and run["status"] == "in_progress":
            started = True
            end = time.monotonic() + execution
        if run["status"] != "completed":
            continue
        if (run["conclusion"] != "success" or run["run_attempt"] != 1 or run["head_branch"] != "main"
                or run["display_title"] != title or run["event"] != "workflow_dispatch"
                or run["path"] != ".github/workflows/"+FLOW):
            raise ValueError("Unsuccessful or unexpected collection run")
        artifacts = api(f"runs/{rid}/artifacts")["artifacts"]
        artifact, = [a for a in artifacts if a["name"] == title and not a["expired"]]
        if artifact["size_in_bytes"] > REPLY_LIMIT:
            raise ValueError("Oversized reply")
        raw = api(f"artifacts/{artifact['id']}/zip", binary=True)
        if artifact["digest"] != "sha256:"+digest(raw):
            raise ValueError("Bad artifact digest")
        with ZipFile(BytesIO(raw)) as z:
            info, = z.infolist()
            if info.filename != "reply.json" or info.file_size > REPLY_LIMIT:
                raise ValueError("Unexpected archive")
            return apply(r, json.loads(z.read(info)))
    if rid and api(f"runs/{rid}")["status"] in {"pending", "waiting", "queued"}:
        api(f"runs/{rid}/cancel", {})
    raise TimeoutError("Subscription worker did not finish")


def needs_worker(task, day, refresh):
    """Only skip work when the collector itself would return without writing."""
    if refresh:
        return True
    if task == "weekly":
        from scripts import fetch_japan_news as news
        today = datetime.now(news.N.JST).date().isoformat()
        if day:
            return day >= today or not news.done(news._path("japan/data", day))
        return bool(news.pending_dates("japan/data", today))
    if not day:
        return True
    if task == "us":
        from scripts import fetch_news
        path = Path(f"data/news/{day}.json")
        return not fetch_news.frozen(path) or fetch_news.stamp_unfinished(path, day)
    if task in ("us-tg", "kr-tg"):
        from scripts import fetch_telegram
        root = Path("kr/data" if task == "kr-tg" else "data")
        return not fetch_telegram.frozen(root / "telegram" / f"{day}.json")
    if task == "stocks":
        return not Path(f"japan/data/news/daily/stocks/{day}.json").is_file()
    if task in ("jp", "jp-tg") and Path(f"japan/data/daily/{day}.json").is_file():
        return False
    if task == "jp-tg":
        path = Path(f"japan/data/telegram/{day}.json")
        if path.is_file():
            old = json.loads(path.read_bytes())
            return not (old.get("usable") is True and old.get("report_date") == day)
    return True


def main():
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=TASKS)
    p.add_argument("--date", default="")
    p.add_argument("--prev", default="")
    p.add_argument("--refresh", action="store_true")
    a = p.parse_args()
    if a.date and date.fromisoformat(a.date).isoformat() != a.date:
        raise ValueError("Bad session")
    try:
        if not needs_worker(a.task, a.date, a.refresh):
            print(f"Already collected: {a.task} {a.date}")
            return 0
    except Exception as exc:  # The worker still validates the full request.
        print(f"Collection status uncertain ({type(exc).__name__}), checking on the worker")
    extra = None
    if a.task == "stocks":
        from scripts.fetch_japan_stock_news import members
        extra = members(json.loads(Path(f"japan/data/daily/candidate/{a.date}.json").read_bytes()))
        if not extra:
            return 0
    if a.task == "jp-tg":
        news = Path(f"japan/data/news/daily/{a.date}.json")
        rows = json.loads(news.read_bytes())["items"] if news.exists() else []
        extra = [{k: row.get(k) or "" for k in ("guid", "url")} for row in rows]
    base = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    r = dict(task=a.task, day=a.date, prev=a.prev, refresh=a.refresh, extra=extra,
             base=base, nonce=secrets.token_hex(16))
    return dispatch(json.loads(json.dumps(r)))


if __name__ == "__main__":
    sys.exit(main())

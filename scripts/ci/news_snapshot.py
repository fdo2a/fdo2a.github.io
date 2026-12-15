"""Bind private, unpublished news trials to the original daily brief snapshot."""

from datetime import date
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re
import subprocess


def _git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root, timeout=90)


def _paths(kind, key):
    if kind not in ("us-news", "kr-news") or date.fromisoformat(key).isoformat() != key:
        raise ValueError("Expected a news kind and date")
    market = kind[:2]
    prefix = "kr/" if market == "kr" else ""
    return (f"{prefix}posts/{key}.html", f"verification/{market}/{key}.json",
            f"{prefix}data/news/{key}.json", f"{prefix}data/telegram/{key}.json",
            f"data/contested/{market}/{key}.json", f"{prefix}news.json",
            f"{prefix}news/{key}.html", f"verification/{kind}/{key}.json",
            f"reviews/prepublish/{kind}/{key}.json")


def select_brief(root, kind, key, pin, ref="HEAD"):
    """Caller with full history verifies the pin, independently of the shallow worker."""
    paths = _paths(kind, key)
    if _git(root, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("Cannot establish the original publication in shallow history")
    for name in paths[:2]:
        added = _git(root, "log", "--diff-filter=A", "--format=%H", ref, "--", name)
        if added.decode().splitlines() != [pin]:
            raise ValueError("Expected the unique original brief and verification commit")
    return pin


def snapshot(root, commit, kind, key, *, allow_retry=False):
    paths = _paths(kind, key)
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Expected the pinned commit")
    brief, record, news, telegram, contested, index, *absent = paths
    payload = {}
    for entry in _git(root, "ls-tree", "-rz", commit).split(b"\0"):
        if not entry:
            continue
        header, raw = entry.split(b"\t", 1)
        name = raw.decode()
        if name.startswith("trial/") or PurePosixPath(name).name == "news_fixes.json":
            raise ValueError("Prior trial output in the original snapshot")
        if name not in paths:
            continue
        mode, typ, oid = header.split()
        if allow_retry and name == absent[-1] and mode == b"100644" and typ == b"blob":
            hold = json.loads(_git(root, "cat-file", "blob", oid.decode()))
            if (hold.get("hold") is True and hold.get("next") == "retry"
                    and hold.get("section") == kind and hold.get("date") == key
                    and hold.get("state") not in ("reviewed", "facts_done", "recovery_needed")
                    and "final_sha256" not in hold):
                continue
        if mode != b"100644" or typ != b"blob" or name in absent:
            raise ValueError(f"Invalid or already published input: {name}")
        payload[name] = _git(root, "cat-file", "blob", oid.decode())
    if any(name not in payload for name in (brief, record, news, index)):
        raise ValueError("Missing original brief, verification, news or index")
    rows = json.loads(payload[index])
    if not isinstance(rows, list) or any(not isinstance(row, dict) or key in
                                         (row.get("key"), row.get("date")) for row in rows):
        raise ValueError("Invalid index or article already listed")
    digests = {name: sha256(payload[name]).hexdigest() if name in payload else None for name in paths}
    original = json.loads(payload[record])
    if (original["date"] != key or original["market"] != kind[:2]
            or original["post"]["path"] != brief or original["post"]["sha256"] != digests[brief]
            or original["summary"]["verified"] is not True or original["summary"]["publish_ok"] is not True):
        raise ValueError("Brief is not verified at this snapshot")
    for name in (news, telegram, contested):
        hashes = {item["sha256"] for item in original["inputs"]["files"] if item["ref"] == "repo:" + name}
        if hashes != ({digests[name]} if name in payload else set()):
            raise ValueError(f"Brief input mismatch: {name}")
    return digests


def check(root, manifest):
    for name, digest in manifest.items():
        path = root / name
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Unexpected link: {name}")
        if digest is None:
            if path.exists():
                raise ValueError(f"Unexpected file: {name}")
        elif not path.is_file() or sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Changed evidence: {name}")


def kr_summaries(draft, news, *, assemble=False):
    """Private KR author only. Freeze the expander's paragraph before the first review."""
    from html import escape, unescape
    from bs4 import BeautifulSoup

    source = draft.decode("utf-8")
    dom = BeautifulSoup(source, "html.parser")
    blocks = dom.find_all(attrs={"data-news": True})
    if (not blocks or len(blocks) != len(dom.find_all(attrs={"data-summary": True}))
            or len(blocks) != len(re.findall(r"\bdata-summary\s*=", source, re.I))):
        raise ValueError("Unexpected KR summary structure")
    seen = set()
    for block in blocks:
        guid = block["data-news"]
        items = [r for r in news["items"] if r.get("guid") == guid]
        nodes = [x for x in block.contents if str(x).strip()]
        if (block.name != "div" or "news-item" not in block.get("class", [])
                or not guid or guid in seen or len(items) != 1 or len(nodes) != 2
                or nodes[0].name != "p" or "news-head" not in nodes[0].get("class", [])
                or nodes[1].name != "p" or nodes[1].get("data-summary") != guid or nodes[1].find()):
            raise ValueError("Invalid article block")
        seen.add(guid)
        text = (items[0].get("summary_ko") or "").strip()
        start = f'<p data-summary="{escape(guid)}">'
        if not text or source.count(start) != 1:
            raise ValueError("Missing canonical article marker")
        left = source.index(start) + len(start)
        right = source.index("</p>", left)
        paragraph = source[left:right]
        want = escape(text, quote=False)
        tail = paragraph[len(want):]
        if (not paragraph.startswith(want) or (tail and
                (not assemble or not tail[0].isspace() or "<" in tail or "&" in tail))
                or nodes[1].get_text() != unescape(paragraph)):
            raise ValueError("Article summary differs from its evidence")
        if tail:
            source = source[:left] + want + source[right:]
    return source.encode()

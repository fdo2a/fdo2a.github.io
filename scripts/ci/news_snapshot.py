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


def snapshot(root, commit, kind, key):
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

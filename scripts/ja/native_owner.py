"""Native Japan daily releases are read-only to the legacy translator."""

from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

OWNERS = "japan/data/daily/native"
_DAILY = re.compile(r"japan/daily/(\d{4}-\d{2}-\d{2})\.html")


def descriptor(page):
    """Return the approval record's relative path for a Japan daily page."""
    match = _DAILY.fullmatch(page or "")
    return f"{OWNERS}/{match[1]}.json" if match else None


def paths(root):
    folder = Path(root) / OWNERS
    if not folder.exists():
        return set()
    out = set()
    for descriptor in folder.glob("*.json"):
        try:
            day = date.fromisoformat(descriptor.stem).isoformat()
        except ValueError:
            continue
        out.add(f"japan/daily/{day}.html")
    return out


def owns(root, page):
    rel = descriptor(page)
    return bool(rel and (Path(root) / rel).is_file())


def listing(root, page):
    match = _DAILY.fullmatch(page or "")
    if not match:
        return None
    day = match[1]
    p = Path(root) / OWNERS / f"{day}.json"
    if not p.exists():
        return None
    try:
        value = json.loads(p.read_bytes())
        row = value["titles"]["ja"]
        if (value["owner"] != "jp-native" or value["session"] != day or row["date"] != day
                or not all(isinstance(row[k], str) and row[k].strip() for k in ("title", "headline"))):
            raise ValueError("所在と記録が一致しない")
        for lang, path in (("ja", "ja/" + page), ("ko", page)):
            raw = (Path(root) / path).read_bytes()
            if sha256(raw).hexdigest() != value["approvals"][lang]["html_sha256"]:
                raise ValueError(f"{lang} HTML の変更を検出した")
        return row
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ValueError(f"日本語原本の所有記録が無効: {p.name}") from exc

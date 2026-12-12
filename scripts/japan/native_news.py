"""Article identity and provenance for Japanese-first daily reports."""

from hashlib import sha256
import json
from urllib.parse import urlsplit


class Invalid(ValueError):
    """Missing, mismatched or unapproved Japanese daily evidence."""


def digest(value):
    data = value.encode() if isinstance(value, str) else json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return sha256(data).hexdigest()


def news_row(source, prose):
    url, title, published = (source[key] for key in ("news_url", "news_title", "news_published"))
    if not all(isinstance(value, str) and value for value in (url, title, published)):
        raise Invalid("Invalid published article metadata")
    publisher = "카부탄" if urlsplit(url).hostname == "s.kabutan.jp" else "기사"
    return {"guid": digest(url)[:24], "title": title, "url": url, "source": publisher,
            "published": published, "category": "industry", "summary_ko": prose}


def read_published_record(path, session):
    record = json.loads(path.read_bytes())
    if (record["owner"] != "jp-native" or record["session"] != session
            or digest(record["sources"]) != record["approvals"]["ja"]["source_meta_sha256"]):
        raise Invalid("Invalid published native news provenance")
    return record

"""Publish both approved editions to a local, non-branch preview ref."""

import argparse
from datetime import date
from html import unescape
import json
import os
import re
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from scripts import jp_daily_gates
from scripts.japan import daily_gate, native_daily as N

PREVIEW_REF = "refs/jp-native/preview"
OWNERS = "japan/data/daily/native"
LISTS = {"ja": "ja/japan/daily.json", "ko": "japan/daily.json"}


def owner_path(session):
    return f"{OWNERS}/{session}.json"


def html_path(session, lang):
    return ("ja/" if lang == "ja" else "") + f"japan/daily/{session}.html"


def _git(root, *args, env=None, input=None, check=True):
    p = subprocess.run(["git", *args], cwd=root, env=env, input=input, capture_output=True, timeout=30)
    if check and p.returncode:
        raise N.Invalid(p.stderr.decode(errors="replace").strip())
    return p.stdout if p.returncode == 0 else None


def preview_tip(root):
    val = _git(root, "rev-parse", "--verify", PREVIEW_REF, check=False)
    return val.decode().strip() if val else None


def _blob(root, commit, path):
    return _git(root, "show", f"{commit}:{path}", check=False)


def owner(root, commit, session):
    raw = _blob(root, commit, owner_path(session))
    return json.loads(raw) if raw is not None else None


def _prior_sections(page):
    sections = dict(daily_gate._SEC.findall(page))
    return {key: [unescape(re.sub(r"<[^>]+>", "", body)).strip()
                  for _, body in daily_gate._P.findall(sections[key])]
            for key in ("comment", "next") if key in sections}


def previous_macro(root, session, *, commit=None, expanded=False):
    tip = commit or preview_tip(root)
    if not tip:
        return None
    files = _git(root, "ls-tree", "-r", "--name-only", tip, OWNERS).decode().splitlines()
    days = [Path(p).stem for p in files if Path(p).stem < session]
    if not days:
        return None
    day = max(days)
    record = owner(root, tip, day)
    file = html_path(day, "ja")
    page = _blob(root, tip, file).decode()
    if record["approvals"]["ja"]["html_sha256"] != N.digest(page):
        raise N.Invalid("前回の日本語原本が承認済み版と異なる")
    m = re.search(r"<p data-macro-view>(.*?)</p>", page, re.S)
    if not m:
        raise N.Invalid("前回の日本語原本にマクロ判断がない")
    return {**(_prior_sections(page) if expanded else {}), "session": day, "path": file, "lang": "ja", "macro": re.sub(r"<[^>]+>", "", m[1]),
            "macro_sha256": record["approvals"]["ja"]["macro_sha256"]}


def previous_korean_macro(frozen, rel, *, expanded=False):
    """Read the pinned Korean outlook, including editions before the macro marker."""
    if not rel:
        return None
    page = (frozen / rel).read_text(encoding="utf-8")
    marked = re.search(r"<p data-macro-view>(.*?)</p>", page, re.S)
    if marked:
        paragraphs = [marked[1]]
    else:
        sections = dict(daily_gate._SEC.findall(page))
        paragraphs = [body for section in ("macro", "comment")
                      for _, body in daily_gate._P.findall(sections.get(section, ""))]
    text = "\n".join(unescape(re.sub(r"<[^>]+>", "", p)).strip() for p in paragraphs)
    if not text.strip():
        return None
    return {**(_prior_sections(page) if expanded else {}), "session": Path(rel).stem, "path": rel, "lang": "ko", "macro": text}


def _json(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def _listing(root, parent, path, entry):
    old = _blob(root, parent, path)
    rows = json.loads(old) if old else []
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise N.Invalid(f"既存の目次が無効: {path}")
    rest = [row for row in rows if row.get("date") != entry["date"]]
    return _json(sorted([*rest, entry], key=lambda r: r.get("date", ""), reverse=True))


def _validated(folder):
    pair = json.loads((folder / "pair.json").read_bytes())
    s = pair["session"]
    if date.fromisoformat(s).isoformat() != s:
        raise N.Invalid("発行対象日が無効")
    ja, ko = (pair["approvals"][lang] for lang in ("ja", "ko"))
    context = N.approval_context(ja)
    if (context != N.approval_context(ko) or context["session"] != s
            or context.get("corrects") != pair.get("corrects")):
        raise N.Invalid("両言語の承認根拠、日付または修正対象が一致しない")
    pages = {}
    for lang in LISTS:
        page = (folder / f"{lang}.html").read_bytes()
        binding = pair["approvals"][lang]
        expected_context = context if lang == "ja" else context | {"original_approval_sha256": N.digest(ja)}
        N.check_approval(binding, pair[lang], page.decode(), expected_context)
        if not N.readability.has_override(page.decode()):
            raise N.Invalid(f"本文の組版検証がない: {lang}")
        pages[lang] = page
    N.check_translation(pair["ja"], pair["ko"])
    return s, pair, pages


def advance(root, folder, *, expected=None, replace_legacy=None, replace_legacy_ja=None):
    """CAS-update only the local preview ref, without writing to the checkout."""
    root, folder = Path(root), Path(folder)
    s, pair, pages = _validated(folder)
    current = preview_tip(root)
    if current != expected:
        raise N.Invalid("前のプレビューが更新済み。参照し直す必要がある")
    parent = current or _git(root, "rev-parse", "HEAD").decode().strip()
    context = N.approval_context(pair["approvals"]["ja"])
    input_commit = context["input_commit"]
    if _git(root, "merge-base", "--is-ancestor", input_commit, parent, check=False) is None:
        raise N.Invalid("現在の版と市場データの固定コミットがつながらない")
    # The run pins the candidate in jp_daily_gates.inputs(); the published
    # snapshot adds publication metadata and is not that run's input.
    snapshot = (_blob(root, parent, f"japan/data/daily/candidate/{s}.json")
                or _blob(root, parent, f"japan/data/daily/{s}.json"))
    if not snapshot or N.digest(json.loads(snapshot)) != context.get("snapshot_sha256"):
        raise N.Invalid("市場データが承認後に変わった")
    ledger = _blob(root, parent, "research/jp/ledger.jsonl") if N.R.J.required(s) else None
    records = [json.loads(line) for line in (ledger or b"").splitlines() if line.strip()]
    if N.digest(records) != context.get("research_sha256"):
        raise N.Invalid("市場判断記録が承認後に変わった")
    if "boj_sha256" in context:
        with TemporaryDirectory(prefix="jp-native-boj-") as tmp:
            for path, raw in jp_daily_gates.boj_blobs(str(root), parent, s).items():
                if raw is not None:
                    item = Path(tmp) / path
                    item.parent.mkdir(parents=True, exist_ok=True)
                    item.write_bytes(raw)
            state = N.J.boj_state(tmp, s)
            if N.digest(state) != context["boj_sha256"]:
                raise N.Invalid("日銀の資料または掲載判定が承認後に変わった")
    previous = owner(root, parent, s)
    if previous:
        if (not current or pair.get("corrects") != current or
                context.get("prior_approvals_sha256") != N.digest(previous["approvals"])):
            raise N.Invalid("修正は現在の承認済み版を対象にする")
        if all(previous["approvals"][lang]["html_sha256"] == pair["approvals"][lang]["html_sha256"]
               for lang in LISTS):
            raise N.Invalid("両言語版に変更がない")
    else:
        if pair.get("corrects") or context.get("prior_approvals_sha256"):
            raise N.Invalid("承認済みの修正対象がない")
        for lang, replacement in (("ko", replace_legacy), ("ja", replace_legacy_ja)):
            legacy = _blob(root, parent, html_path(s, lang))
            if legacy and replacement != N.digest(legacy.decode()):
                raise N.Invalid(f"既存の記事を使った試験には、その版のSHA-256が必要: {lang}")
    files = {html_path(s, lang): page for lang, page in pages.items()}
    titles = {lang: {"date": s, "title": pair[lang]["title"], "headline": pair[lang]["summary"]}
              for lang in LISTS}
    for lang, path in LISTS.items():
        files[path] = _listing(root, parent, path, titles[lang])
    files[owner_path(s)] = _json({"session": s, "owner": "jp-native", "titles": titles,
                                  "approvals": pair["approvals"], "corrects": pair.get("corrects"),
                                  "version": previous.get("version", 1) + 1 if previous else 1})
    with TemporaryDirectory(prefix="jp-native-index-") as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        _git(root, "read-tree", parent, env=env)
        for path, data in files.items():
            obj = _git(root, "hash-object", "-w", "--stdin", input=data).decode().strip()
            _git(root, "update-index", "--add", "--cacheinfo", f"100644,{obj},{path}", env=env)
        tree = _git(root, "write-tree", env=env).decode().strip()
        for path, data in files.items():
            if _blob(root, tree, path) != data:
                raise N.Invalid(f"コミットに検証済みの内容がない: {path}")
        commit = _git(root, "commit-tree", tree, "-p", parent, "-m",
                      f"Private Japanese-first {'correction' if previous else 'preview'} [{s}]").decode().strip()
        _git(root, "update-ref", PREVIEW_REF, commit, expected or "0" * len(commit))
    return commit


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--expected")
    parser.add_argument("--replace-legacy")
    parser.add_argument("--replace-legacy-ja")
    args = parser.parse_args(argv)
    try:
        print(advance(Path.cwd(), args.run, expected=args.expected,
                      replace_legacy=args.replace_legacy, replace_legacy_ja=args.replace_legacy_ja))
    except (N.Invalid, OSError, ValueError, KeyError, subprocess.SubprocessError,
            jp_daily_gates.GateError, N.J.BojInputError) as exc:
        print(f"Preview held: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

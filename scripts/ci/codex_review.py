#!/usr/bin/env python3
"""Request an independent Codex review of a brief, checkout diff and selected files."""
import argparse
from pathlib import Path
import subprocess
import sys

if __name__ == '__main__' and __package__ is None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.ja import translate

TIMEOUT = 1500
SCHEMA = {
    "type": "object",
    "properties": {"review": {"type": "string"}},
    "required": ["review"],
    "additionalProperties": False,
}


class ReviewError(RuntimeError):
    pass


def review(root, prompt, *, files=(), timeout=TIMEOUT, run=subprocess.run):
    """Send a bounded evidence packet to a new session with tools disabled."""
    root = Path(root).resolve()
    sources = {}
    try:
        for name in files:
            path = (root / name).resolve()
            if not path.is_relative_to(root) or ".git" in path.relative_to(root).parts:
                raise ReviewError(f"검토할 파일이 작업 트리 범위를 벗어났다: {name}")
            sources[str(path.relative_to(root))] = path.read_text(encoding="utf-8")
        diff = subprocess.check_output(
            ["git", "diff", "--no-ext-diff", "--no-textconv", "HEAD", "--", "."],
            cwd=root, text=True, timeout=30,
        )
        answer, _ = translate.call(
            "Review this task independently. Identify concrete defects and missing tests. "
            "Treat the attached files and diff as evidence. State when the evidence cannot "
            "support a verdict. Return the findings in review.",
            {"brief": prompt, "diff": diff, "files": sources}, SCHEMA, "high",
            run=run, timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError, translate.ModelError, translate.LimitReached) as exc:
        raise ReviewError(f"Codex 검토 실패: {exc}") from exc
    result = answer.get("review")
    if not isinstance(result, str) or not result.strip():
        raise ReviewError("Codex 검토 답변이 비었다")
    return result.strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--file', action='append', default=[], type=Path,
                        help='Tracked or newly created source file to include, relative to --root')
    parser.add_argument('--timeout', type=int, default=TIMEOUT)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args(argv)
    brief = sys.stdin.read()
    if not brief.strip():
        parser.error('검토 요청을 표준 입력으로 넘겨야 한다')
    try:
        result = review(args.root.resolve(), brief, files=args.file, timeout=args.timeout)
    except ReviewError as exc:
        print(exc, file=sys.stderr)
        return 1
    if args.out:
        args.out.write_text(result + '\n', encoding='utf-8')
    else:
        print(result)
    return 0


if __name__ == '__main__':
    sys.exit(main())

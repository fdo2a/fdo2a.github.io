"""Supplement the Japanese close and weekly inputs with dated local analysis."""
import argparse
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.japan import broker_collect as C
from scripts.japan.native_sources import download
from scripts.us.news_summary import summarize_items


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--session")
    parser.add_argument("--prev")
    parser.add_argument("--directory", type=Path, default=Path("japan/data/news"))
    args = parser.parse_args()
    today = datetime.now(C.B.JST).date().isoformat()
    if args.session and (args.session != today or not args.prev or
                         (args.directory.parent / "daily" / f"{today}.json").exists()):
        print("Skip live research outside today's session")
        return
    rows = C.discover(download)
    if args.session:
        C.daily(args.directory, args.session, args.prev, rows, download)
    else:
        C.weekly(args.directory, today, rows, summarize_items)


if __name__ == "__main__":
    main()

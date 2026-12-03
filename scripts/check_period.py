#!/usr/bin/env python3
"""Publication gate for the weekly recaps.

  python3 scripts/check_period.py --html weekly_2026-W34.html \
      --agg data/weekly/2026-W34.json --recap recap_source.json \
      --scorecard data/scorecard.json --span weekly

Exit 0 = publishable. Exit 1 = violations printed, one per line; hand them back to the
writer subagent verbatim and re-run.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from us.period_gate import check  # noqa: E402


from common.jsonfile import load_json_if_exists as load  # noqa: E402 — 공용 JSON 읽기(2026-11-22)


def weekly_slots(html, agg, insight, agg_path):
    """US 주간 글의 칸(`data-ref`)을 숫자 출처 검사와 같은 풀이기(`us/weekly_facts.py`)로 다시 푼다 — 칸이 없으면 None
    (판정은 칸 이전과 같다). 원장은 집계 옆 `history/market.jsonl`(`--agg data/weekly/<KEY>.json` → `data`)."""
    import html as _html
    import re
    refs = re.findall(r'<span\b[^>]*\bdata-ref="([^"]*)"', html)
    if not refs:
        return None
    from us import weekly_facts as WF
    from us.facts import Miss
    datadir = os.path.dirname(os.path.dirname(os.path.abspath(agg_path)))
    book = WF.Book(datadir, agg.get('key'), agg=agg, insight=insight)
    out = {'values': [], 'errors': []}
    for ref in refs:
        name = _html.unescape(ref).split('|')[0].strip()
        try:
            f = book.resolve(name)
        except Miss as e:
            out['errors'].append(f'칸 「{name}」 을 풀지 못했다({e.kind} — {e.msg}) — 그 숫자는 출처가 없다')
            continue
        out['values'].append(f.value)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--html', required=True)
    ap.add_argument('--agg', required=True)
    ap.add_argument('--recap', required=True)
    ap.add_argument('--scorecard', default=None)
    ap.add_argument('--span', choices=('weekly',), required=True)
    ap.add_argument('--research-root', help='Verified append-only research directory')
    ap.add_argument('--research-as-of', help='Timezone-aware frozen review cutoff')
    ap.add_argument('--market', choices=('us', 'kr'))
    ap.add_argument('--insight', help='US 주간 인사이트 진단 (data/weekly/<KEY>.insight.json)')
    ap.add_argument('--posts-dir', default='posts',
                    help='US 주간: 다음 주 표의 발행본 예고 일정을 대조할 발행본 폴더 (--research-frozen 이면 건너뛴다)')
    ap.add_argument('--research-frozen', metavar='ORIGINAL',
                    help='발행 뒤 재검사: 연구 요약이 이 원본과 바이트까지 같으면 떼고 나머지를 검사한다 '
                         '(as-of 를 복원할 수 없는 codex 문체 수정용)')
    args = ap.parse_args()

    try:
        with open(args.html, encoding='utf-8') as fh:
            html = fh.read()
        agg = load(args.agg)
        recap = load(args.recap)
    except OSError as e:
        print(f'FATAL: {e}', file=sys.stderr)
        sys.exit(2)
    if agg is None or recap is None:
        print('FATAL: 집계 파일 또는 발행본 회수 파일이 없다', file=sys.stderr)
        sys.exit(2)

    research_summary = None
    if args.research_frozen:
        if args.research_root or args.research_as_of:
            ap.error('--research-frozen excludes --research-root/--research-as-of')
        from common.research_gate import frozen_summary_body
        try:
            with open(args.research_frozen, encoding='utf-8') as fh:
                html = frozen_summary_body(html, fh.read())
        except OSError as e:
            print(f'FATAL: {e}', file=sys.stderr)
            return 2
        except ValueError as e:
            print('기간 리포트 게이트 실패 — 1건')
            print(f'  - {e}')
            return 1
    elif args.research_root or args.research_as_of:
        if not (args.research_root and args.research_as_of and args.market):
            ap.error('--research-root, --research-as-of and --market are required together')
        from pathlib import Path
        from common.research_ledger import summarize
        try:
            research_summary = summarize(Path(args.research_root), args.market,
                                         agg['start_date'], agg['end_date'], args.research_as_of)
        except (OSError, ValueError, KeyError) as e:
            print(f'FATAL: research ledger: {e}', file=sys.stderr)
            return 2
    insight = load(args.insight) if args.insight else None
    if args.insight and insight is None:
        print(f'FATAL: 진단 파일이 없다: {args.insight}', file=sys.stderr)
        return 2
    post_texts = None
    if insight is not None and not args.research_frozen:
        # 발행 때만 대조한다. 발행 뒤 재검사는 그때 통과한 표를 진단 파일에서 다시 그리고, 지금
        # 폴더의 발행본은 그 뒤 고쳐졌을 수 있다(codex 2026-10-17 #1).
        post_texts = {}
        for post in recap.get('posts') or []:
            path = os.path.join(args.posts_dir, f"{post.get('date')}.html")
            if os.path.exists(path):
                with open(path, encoding='utf-8') as fh:
                    post_texts[post['date']] = fh.read()
    slots = weekly_slots(html, agg, insight, args.agg) if insight is not None else None
    violations = check(html, agg, load(args.scorecard), recap, args.span,
                       research_summary=research_summary, insight=insight, post_texts=post_texts, slots=slots)
    if args.market == 'kr':
        # KR 은 노출 등급을 본문에 쓰지 않는다 — 원장에만(2026-10-04, scripts/kr/grade_talk.py).
        from kr import grade_talk
        violations += grade_talk.violations(html)
    if insight is not None:
        from us.weekly_insight_gate import warnings as insight_warnings
        for w in insight_warnings(html, insight):
            print(f'경고: {w}')
    if not violations:
        print('기간 리포트 게이트 통과')
        return
    print(f'기간 리포트 게이트 실패 — {len(violations)}건')
    for x in violations:
        print(f'  - {x}')
    sys.exit(1)


if __name__ == '__main__':
    sys.exit(main())

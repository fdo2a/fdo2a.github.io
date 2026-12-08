#!/usr/bin/env python3
"""일본 일간 발행 게이트 CLI (2026-10-27). 순수 로직 `japan/daily_gate.py`.

    python3 scripts/check_japan_daily.py --session 2026-10-26 [--html japan/daily/2026-10-26.html]

스냅샷은 발행 스냅샷이 있으면 그것, 없으면 수집 후보. 뉴스 파일은 숫자 원천(움직인 종목 문단)으로만 쓰고,
뉴스 절 자체는 `check_news.py --market jp-daily` 가 본다. 위반이 하나라도 있으면 1.
「증권사 견해·시장 의견」 절(2026-11-15)의 근거는 `build_japan_daily.telegram_path` — 발행 전이면 수집기 파일,
발행 뒤면 발행 단계가 고정한 사본. `usable: true` 가 아니면 없는 것으로 본다. 통과하면 문단과 요약을
나란히 찍는다 — 뜻이 같은지는 루틴이 읽는다.
「표본…가장」 종목이 그날 표본의 최대·최소가 아니면 「경고:」 줄을 찍는다(2026-12-04) — 종료 코드는 바꾸지 않는다.
「일본은행」 절(2026-11-27)의 의무는 `--root` 아래 고정 입력(`japan/data/boj/` + 입력 고정이 만든 `covered.json`)으로
`build_japan_daily.boj_state` 가 정한다. 켠 뒤 세션인데 장부가 없으면 위반(빈 집합으로 읽지 않는다).
「시장 판단 및 전략」 글(2026-12-04)은 `--root` 아래 `research/jp` 원장으로 cycle 을 대조한다(`load_research`).
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from build_japan_daily import BojInputError, boj_state, load_telegram, news_path, snapshot_path, stock_news_path  # noqa: E402
from japan import daily_gate  # noqa: E402
from japan import daily_render as R  # noqa: E402


def load_research(root, session):
    """「시장 판단 및 전략」 글의 원장(2026-12-04) — {'records': …} 또는 {'error': 이유}.
    `--root` 에 발행 기록 `japan/data/daily/runs/<S>.json` 이 있으면(발행된 글의 재검사) 원장을 그 기록의
    `research_sha256` 과 해시가 같은 앞머리까지만 읽는다 — 정정 커밋의 원장에는 뒤 세션 기록이 붙어 있다.
    없으면(발행 전 실행) 원장 전체."""
    from build_japan_daily import research_root
    from common.research_ledger import read_records, read_records_prefix
    runs = os.path.join(root, 'japan', 'data', 'daily', 'runs', f'{session}.json')
    try:
        if os.path.exists(runs):
            with open(runs, encoding='utf-8') as fh:
                sha = json.load(fh).get('research_sha256')
            if not sha:
                return {'error': f'발행 기록 {runs} 에 research_sha256 이 없다'}
            return {'records': read_records_prefix(research_root(root), sha)}
        return {'records': read_records(research_root(root))}
    except (OSError, ValueError) as e:
        return {'error': str(e)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--session', required=True)
    ap.add_argument('--html', default=None)
    ap.add_argument('--root', default='.')
    ap.add_argument('--approved-news', help='검수된 일본어 원본 발행의 뉴스 자료')
    ap.add_argument('--require-macro-view', action='store_true', help='매크로 판단을 이어 쓰는 새 발행 실행')
    args = ap.parse_args(argv)
    path = args.html or os.path.join(args.root, 'japan', 'daily', f'{args.session}.html')
    with open(path, encoding='utf-8') as fh:
        html = fh.read()
    with open(snapshot_path(args.root, args.session), encoding='utf-8') as fh:
        snap = json.load(fh)
    np = news_path(args.root, args.session)
    news = json.loads(np.read_text(encoding='utf-8')) if np.exists() else None
    from scripts.japan import native_handoff
    if args.approved_news:
        with open(args.approved_news, encoding='utf-8') as fh:
            news = json.load(fh)
    else:
        news = native_handoff.published_news(args.root, args.session, news)
    sp = stock_news_path(args.root, args.session)
    stocks = json.loads(sp.read_text(encoding='utf-8')) if sp.exists() else None
    tg, why = load_telegram(args.root, args.session)
    if why:
        print(f'경고: 견해·의견 파일을 없는 것으로 본다 — {why}')
    pairs, warn = [], []
    try:
        boj, boj_err = boj_state(args.root, args.session), None
    except BojInputError as e:
        boj, boj_err = None, f'일본은행 절을 판정할 수 없다 — {e}'
    research = load_research(args.root, args.session) if R.judgment_layout(html, args.session) == 'new' else None
    v = daily_gate.check(html, snap, args.session, filename=os.path.basename(path), news=news, tg=tg, pairs=pairs,
                         boj=boj, stocks=stocks, research=research, warn=warn,
                         require_macro_view=args.require_macro_view)
    for w in warn:                                  # 막지 않는 알림 — 「경고:」 로 시작하는 독립 줄(재검사가 위반 비교에서 뺀다)
        print(f'경고: {w}')
    if boj_err:
        v = [boj_err] + v
    if v:
        print(f'일본 일간 게이트 위반 {len(v)}건 ({path}):', file=sys.stderr)
        for m in v:
            print(f'  - {m}', file=sys.stderr)
        return 1
    print(f'일본 일간 게이트 통과 — {path}')
    if pairs:
        print(f'견해·의견 다시 읽기 {len(pairs)}건 — 문단이 요약과 같은 뜻인지, 요약에 없는 평가·전망을 덧붙이지 않았는지 읽는다.')
        for tid, text, summ in pairs:
            print(f'  [{tid}]\n    문단: {text}\n    요약: {summ}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

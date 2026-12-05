#!/usr/bin/env python3
"""§2 판단(2026-12-07 부터 「시장 판단 및 전략」) · 판단 원장 게이트.

python3 scripts/check_kr_stance.py --html kr_brief_2026-09-22.html --datadir kr/data \
    --next kr_stance_next.json

Exit 0 = 발행 가능. Exit 1 = 위반이 한 줄씩 찍힌다 — 그대로 writer 에게 돌려주고
다시 돌린다. 비-코어가 아니다: 원장이 틀어지면 다음 회차의 복기가 통째로 거짓이 된다.
Exit 2 = 미완료(2026-11-17): 수집 자료(kr_stance_eval·kr_top_value·kr_index_etf·kr_market_data)가 없거나
읽히지 않는다 — 재수집. 작성자가 낸 원장(--next)이 없거나 틀린 것은 위반(1)이다.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verification.inputs import enforcing  # noqa: E402 — 1a 를 켰는가(꺼져 있으면 1a 전 판정 그대로)
from kr import stance as kr_stance          # noqa: E402
from kr.stance_gate import check, liquidity_index, parse_day   # noqa: E402


from common.jsonfile import load_json_if_exists as _load  # noqa: E402 — 공용 JSON 읽기(2026-11-22)


def _need(path):
    """수집 자료 — 없거나 깨졌으면 미완료(2)."""
    try:
        v = _load(path)
    except (OSError, ValueError) as e:
        v, why = None, type(e).__name__
    else:
        why = "없다"
    if v is None:
        print(f"FATAL: {os.path.basename(path)} 이 {why} — 미완료, 수집을 다시 돌린다", file=sys.stderr)
        sys.exit(2)
    return v


def _post_date(args):
    """글의 거래일 — `--date`, 없으면 파일 이름(`kr_brief_<날짜>.html`·`kr/posts/<날짜>.html`)의 날짜, 둘 다
    없으면 None(그때 새 섹션 계약은 글의 생김새로만 고른다)."""
    if args.date:
        return args.date
    m = re.search(r"\d{4}-\d{2}-\d{2}", os.path.basename(args.html))
    return m.group(0) if m else None


def _main_1a():
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", required=True)
    ap.add_argument("--datadir", default="kr/data")
    ap.add_argument("--next", dest="next_path", default="kr_stance_next.json",
                    help="작성자가 낸 다음 회차 원장")
    ap.add_argument("--date", help="글의 거래일 YYYY-MM-DD — 없으면 --html 파일 이름의 날짜. 「시장 판단 및 전략」 "
                    "의무를 고른다(수집 파일 report_date 는 옛 글 재검사 때 덮어쓴 값이라 쓰지 않는다)")
    args = ap.parse_args()

    with open(args.html, encoding="utf-8") as f:
        html_doc = f.read()
    try:
        nxt = _load(args.next_path)
    except (OSError, ValueError) as e:
        print(f"고칠 것 1건 — {args.html}\n- {args.next_path} 를 읽지 못했다({type(e).__name__})")
        return 1
    ev = _need(os.path.join(args.datadir, "kr_stance_eval.json"))

    violations = []
    if nxt is None:
        violations.append(f"{args.next_path} 가 없다 — 오늘 판단을 원장에 남겨야 내일이 복기한다")
    else:
        violations += [f"원장: {x}" for x in kr_stance.validate(nxt)]
    liquidity = liquidity_index(_need(os.path.join(args.datadir, "kr_top_value.json")),
                                _need(os.path.join(args.datadir, "kr_index_etf.json")))
    # 배치 계약(stance_gate.LAYOUT_V2_FROM)은 발행일로 고른다 — 수집 파일의 report_date 가 정본,
    # 없으면 작성자가 낸 원장의 date.
    md = _need(os.path.join(args.datadir, "kr_market_data.json"))
    report_date = md.get("report_date") or (nxt or {}).get("date")
    if not report_date:
        violations.append("report_date 를 알 수 없다(kr_market_data.json·원장 date 둘 다 없다) — "
                          "배치 계약을 고를 수 없어 발행하지 않는다")
    elif parse_day(report_date) is None:
        violations.append(f"report_date 「{report_date}」가 YYYY-MM-DD 날짜가 아니다 — 배치 계약을 고를 수 없다")
    elif nxt and md.get("report_date") and nxt.get("date") != md["report_date"]:
        violations.append(f"원장 date 가 {nxt.get('date')} 인데 수집 데이터는 {md['report_date']} 다 — "
                          "오늘 판단을 오늘 날짜로 적는다")
    violations += check(html_doc, nxt or {}, ev or {}, liquidity, report_date=report_date,
                        post_date=_post_date(args))

    if violations:
        print(f"고칠 것 {len(violations)}건 — {args.html}")
        for x in violations:
            print(f"- {x}")
        return 1
    print(f"§2·판단 원장 이상 없음 — {args.html}")
    return 0

def _main_pre1a():
    """1a 를 켜기 전의 판정 — 1a 전 `main()` 그대로."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", required=True)
    ap.add_argument("--datadir", default="kr/data")
    ap.add_argument("--next", dest="next_path", default="kr_stance_next.json",
                    help="작성자가 낸 다음 회차 원장")
    ap.add_argument("--date", help="글의 거래일 YYYY-MM-DD — 없으면 --html 파일 이름의 날짜. 「시장 판단 및 전략」 "
                    "의무를 고른다(수집 파일 report_date 는 옛 글 재검사 때 덮어쓴 값이라 쓰지 않는다)")
    args = ap.parse_args()

    with open(args.html, encoding="utf-8") as f:
        html_doc = f.read()
    nxt = _load(args.next_path)
    ev = _load(os.path.join(args.datadir, "kr_stance_eval.json"))

    violations = []
    if nxt is None:
        violations.append(f"{args.next_path} 가 없다 — 오늘 판단을 원장에 남겨야 내일이 복기한다")
    else:
        violations += [f"원장: {x}" for x in kr_stance.validate(nxt)]
    liquidity = liquidity_index(_load(os.path.join(args.datadir, "kr_top_value.json")),
                                _load(os.path.join(args.datadir, "kr_index_etf.json")))
    # 배치 계약(stance_gate.LAYOUT_V2_FROM)은 발행일로 고른다 — 수집 파일의 report_date 가 정본,
    # 없으면 작성자가 낸 원장의 date.
    md = _load(os.path.join(args.datadir, "kr_market_data.json")) or {}
    report_date = md.get("report_date") or (nxt or {}).get("date")
    if not report_date:
        violations.append("report_date 를 알 수 없다(kr_market_data.json·원장 date 둘 다 없다) — "
                          "배치 계약을 고를 수 없어 발행하지 않는다")
    elif parse_day(report_date) is None:
        violations.append(f"report_date 「{report_date}」가 YYYY-MM-DD 날짜가 아니다 — 배치 계약을 고를 수 없다")
    elif nxt and md.get("report_date") and nxt.get("date") != md["report_date"]:
        violations.append(f"원장 date 가 {nxt.get('date')} 인데 수집 데이터는 {md['report_date']} 다 — "
                          "오늘 판단을 오늘 날짜로 적는다")
    violations += check(html_doc, nxt or {}, ev or {}, liquidity, report_date=report_date,
                        post_date=_post_date(args))

    if violations:
        print(f"고칠 것 {len(violations)}건 — {args.html}")
        for x in violations:
            print(f"- {x}")
        return 1
    print(f"§2·판단 원장 이상 없음 — {args.html}")
    return 0



def main():
    return _main_1a() if enforcing() else _main_pre1a()


if __name__ == "__main__":
    sys.exit(main())

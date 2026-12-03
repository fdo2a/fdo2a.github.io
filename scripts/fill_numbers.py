#!/usr/bin/env python3
"""조립 단계 — 글의 `data-ref` 칸 안 숫자를 칸 값으로 다시 쓴다(US 일간·KR 마감브리프, 2026-11-27 「숫자는 코드가 채운다」 1차).

  python3 scripts/fill_numbers.py --market us --date D --html <W>/morning_brief_D.html --datadir <W> --repo . \\
          [--meta <W>/morning_brief_D.meta.json] [--report <W>/fill_report.json]
  python3 scripts/fill_numbers.py --market kr --date D --html <W>/kr_brief_D.html --datadir kr/data --repo . \\
          [--meta <W>/kr_brief_D.meta.json] --report <W>/fill_report.json
  python3 scripts/fill_numbers.py --market us-weekly --key <KEY> --html weekly_<KEY>.html [--repo .] \
          [--report weekly_<KEY>.fill_report.json]
  python3 scripts/fill_numbers.py --market kr-weekly --key <KEY> --html kr_weekly_<KEY>.html [--repo .] \
          --report kr_weekly_<KEY>.fill_report.json

순서: 작성(render_post) → **fill_numbers** → apply_readability → apply_colors → run_gates check → 위반이면 수리 → 처음부터.
글을 제자리에서 덮어쓰고(두 번 돌려도 같다) `fill_report.json` 에 칸마다 이름표·자산·관측일·상태·쓴 글자·채운 글자를 쓴다.
쓴 값 ≠ 칸 값, 모양 규칙 위반, 풀 수 없는·무효인 칸은 덮지 않고 되돌린다 — 목록을 작성자에게 넘긴다.
관측일이 글 날짜와 다른 칸은 숫자 바로 뒤에 「(M월 D일 기준)」(월값은 「(M월 기준)」)을, KR 의 그날 잠정 수급 칸은 문단의
첫 수급 칸 뒤에 「(당일 잠정)」을 코드가 찍는다(표 칸 안은 찍지 않는다). KR 은 `--datadir` 가 레포 `kr/data` 라
`--report` 를 작업 공간으로 준다(기본값은 글 옆).
Exit 0 = 되돌릴 것 없음 / 1 = 되돌릴 것 있음(목록을 찍는다, 글은 맞는 칸만 채운 채 저장) / 2 = 입력 오류.
적용일(US `common.numsrc.FILL_EFFECTIVE`, KR `KR_FILL_EFFECTIVE`, US 뉴스 `NEWS_FILL_EFFECTIVE`, US 주간
`WEEKLY_FILL_EFFECTIVE` — 따로 켠다) 전 글은 아무것도 바꾸지 않고 0. US 주간은 `--key` 만 받는다 — 날짜는 집계
`data/weekly/<KEY>.json` 의 end_date, 자료는 레포 `data`(집계·진단·원장, `us/weekly_facts.py`). KR 주간(`kr-weekly`,
`KR_WEEKLY_FILL_EFFECTIVE`, 2026-12-03)도 `--key` 만 — 자료는 레포 `kr/data`(집계·세션 원장·지수 원장·kr_flows.json,
`kr/weekly_facts.py`), 기본 `--report` 는 글 옆이 아니라 작업 공간으로 준다.
로직 scripts/us/fill.py, 구역 config/number_fill.json.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.dirname(HERE))      # US 주간 조립기(`scripts.common…`)를 부르는 모듈이 레포 뿌리를 쓴다

from common import numsrc as S  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--market', choices=('us', 'kr', 'us-news', 'us-weekly', 'kr-weekly'), required=True)
    ap.add_argument('--date')
    ap.add_argument('--key', help='US·KR 주간 기간 키(2026-W49) — 날짜는 집계 end_date')
    ap.add_argument('--html', required=True)
    ap.add_argument('--datadir')
    ap.add_argument('--repo', default='.')
    ap.add_argument('--meta')
    ap.add_argument('--report')
    ap.add_argument('--effective', help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.market in ('us-weekly', 'kr-weekly'):
        if a.market == 'us-weekly':
            from us import weekly_facts as WF
        else:
            from kr import weekly_facts as WF      # KR 주간(2026-12-03) — 자료는 레포 kr/data
        if not a.key or a.date:
            print(f'FATAL: {a.market} 는 --key 만 받는다(날짜는 집계 end_date)', file=sys.stderr)
            return 2
        a.datadir = a.datadir or os.path.join(a.repo, 'data' if a.market == 'us-weekly' else 'kr/data')
        a.date = WF.end_date(a.datadir, a.key)
        if a.date is None:
            print(f'FATAL: 집계 weekly/{a.key}.json 을 읽지 못했다', file=sys.stderr)
            return 2
    elif not a.date or not a.datadir or a.key:
        print('FATAL: --date·--datadir 가 있어야 한다(--key 는 us-weekly·kr-weekly 만)', file=sys.stderr)
        return 2
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', a.date):
        print('FATAL: --date 는 YYYY-MM-DD', file=sys.stderr)
        return 2
    eff = a.effective or S.fill_effective(a.market)
    if a.date < eff:
        print(f'fill numbers: 적용일({eff}) 전 글이라 채우지 않는다')
        return 0
    from us import fill as FL
    from us import zones as Z
    try:
        with open(a.html, encoding='utf-8') as fh:
            html = fh.read()
        meta = None
        if a.meta:
            with open(a.meta, encoding='utf-8') as fh:
                meta = json.load(fh)
        if a.market not in ('us-weekly', 'kr-weekly'):
            mdf = 'kr_market_data.json' if a.market == 'kr' else 'market_data.json'
            with open(os.path.join(a.datadir, mdf), encoding='utf-8') as fh:
                md = json.load(fh)
            if md.get('report_date') != a.date:
                print(f'FATAL: {mdf} report_date {md.get("report_date")} 가 글 날짜 {a.date} 와 다르다', file=sys.stderr)
                return 2
        new, rep = FL.fill(html, os.path.abspath(a.datadir), a.date, os.path.abspath(a.repo), meta=meta,
                           market=a.market, key=a.key)
    except (OSError, ValueError, S.InputError, Z.ConfigError) as e:
        print(f'FATAL: {e}', file=sys.stderr)
        return 2
    if new != html:
        with open(a.html, 'w', encoding='utf-8') as fh:
            fh.write(new)
    report = a.report or os.path.join(os.path.dirname(os.path.abspath(a.html)), 'fill_report.json')
    with open(report, 'w', encoding='utf-8') as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1)
    c = rep['counts']
    print(f"fill numbers: 칸 {c['slots']}개 — 채움 {c['filled']}(글자 바뀜 {c['changed']}) · 기준일 찍음 {c['stale_stamped']} · "
          + (f"잠정 표지 {c['note_stamped']} · " if 'note_stamped' in c else '')
          + f"되돌림 {c['blocking']} · 참고 {c['problems'] - c['blocking']}")
    for p in rep['problems']:
        tag = '되돌림' if p.get('blocking') else '참고'
        print(f"  {tag}({p['problem']}) [{p.get('zone', '')}] {p.get('ref', '')} — 쓴 글자 「{p.get('written', '')}」"
              + (f" · 칸 값으로 찍으면 「{p['filled']}」" if p.get('filled') else '') + f" — {p.get('why', '')}")
    return 1 if c['blocking'] else 0


if __name__ == '__main__':
    sys.exit(main())

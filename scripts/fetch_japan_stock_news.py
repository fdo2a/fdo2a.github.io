#!/usr/bin/env python3
"""일본 일간 ① — 기여 묶음 종목의 근거 기사 `japan/data/news/daily/stocks/<S>.json` (2026-12-02).

수집 후보(`japan/data/daily/candidate/<S>.json`)의 `movers` 가 기여도 묶음(`basis: contrib`)인 날만 돈다.
묶음 종목마다 야후 파이낸스(일본) 종목 뉴스 목록 1번 + 상세 최대 6번, 요청 간격 1.5초, **처음 거절(200 아님)에서
모든 요청을 멈춘다** — 같은 서버에서 경제 뉴스도 받는데, 종목마다 빠르게 81번 요청하자 막혔다(12/02 실측).
그래서 이 단계는 경제 뉴스 수집 **뒤**에 돈다(`collect-japan-daily.yml`). 실패해도 일간은 그대로(파일이 없으면 근거 없음).

근거 글(일본어 대목)은 `--bodydir`(gitignore)에만, 저장 파일에는 제목·매체·시각·한국어 요약만.
순수 로직 `japan/stock_news.py`.

  python3 scripts/fetch_japan_stock_news.py --session 2026-12-01 --prev 2026-11-30 --datadir japan/data \
      --bodydir _workspace/japan_stock_news
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import weekly_sources as WS  # noqa: E402
from japan import stock_news as SN  # noqa: E402

BASE = 'https://finance.yahoo.co.jp'
GAP = 1.5


class Refused(Exception):
    pass


class Live:
    def __init__(self, gap=GAP):
        self.ctx = WS.ssl_context()
        self.gap = gap
        self.calls = 0

    def get(self, path):
        if self.calls:
            time.sleep(self.gap)
        self.calls += 1
        try:
            return WS.http_get(BASE + path, self.ctx, timeout=20).decode('utf-8', errors='replace')
        except Exception as e:                       # 4xx·5xx·시간 초과 — 더 두드리지 않는다
            raise Refused(f'{path} — {type(e).__name__}: {e}') from e


def out_path(datadir, session):
    return os.path.join(datadir, 'news', 'daily', 'stocks', f'{session}.json')


def members(snap):
    mv = (snap or {}).get('movers') or {}
    if mv.get('basis') != 'contrib':
        return []
    seen, out = set(), []
    for g in mv.get('groups') or []:
        for m in g.get('members') or []:
            if m.get('code') and m['code'] not in seen:
                seen.add(m['code'])
                out.append((g['id'], m['code'], m['name']))
    return out


def collect(snap, session, prev, fetch, bodydir, log=print):
    """-> (rows, notes, complete). rows 에는 아직 요약이 없다."""
    rows, notes = [], []
    os.makedirs(bodydir, exist_ok=True)
    try:
        for gid, code, name in members(snap):
            items = SN.parse_list(fetch.get(f'/quote/{code}.T/news'))
            opened = 0
            for it in items:
                if opened >= SN.MAX_DETAILS:
                    break
                if not SN.worth_opening(it, session, prev):
                    continue
                opened += 1
                d = SN.parse_detail(fetch.get(it['link']))
                if not d or not SN.in_window(d['published'], session, prev):
                    continue
                ev = SN.evidence(d['description'], code)
                if not ev:
                    continue
                kind, text = ev
                r = SN.row(code, it, d, kind)
                if any(x['guid'] == r['guid'] for x in rows):
                    continue
                body = f'제목: {it["headline"]}\n종목: {name}\n대목: {text}\n'
                r['body_file'] = f'{session}_{code}_{r["guid"]}.txt'
                with open(os.path.join(bodydir, r['body_file']), 'w', encoding='utf-8') as fh:
                    fh.write(body)
                r['body_chars'] = len(body)
                rows.append(r)
            log(f'  {code} {name}: 목록 {len(items)}건, 상세 {opened}건 열람, 근거 {sum(x["code"] == code for x in rows)}건')
    except Refused as e:
        notes.append(f'거절에서 멈춤 — {e}')
        return rows, notes, False
    return rows, notes, True


def finish(rows, summarize, bodydir):
    from us.news_summary import usable_summary
    summarize(rows, bodydir, system=SN.SYSTEM_REASON)
    kept = []
    for r in rows:
        s = r.get('summary_ko')
        if usable_summary(s) and SN.NO_REASON not in s:
            kept.append({k: v for k, v in r.items() if k not in ('body_file', 'body_chars', 'summary_note')})
    return kept


def save(datadir, session, prev, rows, notes, complete):
    path = out_path(datadir, session)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump({'session': session, 'prev_session': prev, 'cut': SN.CUT, 'source': 'finance.yahoo.co.jp',
                   'complete': complete, 'notes': notes, 'items': rows}, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    os.replace(tmp, path)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--session', required=True)
    ap.add_argument('--prev', required=True)
    ap.add_argument('--datadir', default='japan/data')
    ap.add_argument('--bodydir', default='_workspace/japan_stock_news')
    a = ap.parse_args(argv)
    cand = os.path.join(a.datadir, 'daily', 'candidate', f'{a.session}.json')
    with open(cand, encoding='utf-8') as fh:
        snap = json.load(fh)
    if not members(snap):
        print(f'{a.session}: 기여도 묶음이 없다 — 종목 근거를 모으지 않는다')
        return 0
    if os.path.exists(out_path(a.datadir, a.session)):
        print(f'{a.session}: 종목 근거 파일이 이미 있다 — 다시 받지 않는다(같은 날 글이 같은 근거를 본다)')
        return 0
    rows, notes, complete = collect(snap, a.session, a.prev, Live(), a.bodydir)
    from us.news_summary import summarize_items
    kept = finish(rows, summarize_items, a.bodydir)
    path = save(a.datadir, a.session, a.prev, kept, notes, complete)
    print(f'{a.session}: 근거 후보 {len(rows)}건 → 요약 통과 {len(kept)}건 — {path}' + (f' ({notes[0]})' if notes else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())

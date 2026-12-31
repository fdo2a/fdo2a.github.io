#!/usr/bin/env python3
"""주간 스냅샷(data/weekly_ext/<KEY>.json)을 그대로 써도 되는가 (2026-10-02).

    python3 scripts/ci/snapshot_ready.py us|japan --key 2026-W40 --end 2026-10-02
        → 한 줄 `READY` 또는 `STALE <이유>`. exit 0 = READY, 1 = STALE.

루틴 환경은 금융 호스트에 닿지 못한다(2026-10-02 실측 — Yahoo·MOF·CFTC·FRED 전부 연결 실패,
yfinance 없음). 그래서 스냅샷은 `collect-weekly-data.yml`(Actions)만 받고, 루틴은 이 판정이
STALE 일 때 그 워크플로를 띄운다.

- 공용 파일의 종료일은 미국 최종 거래일이다. 일본은 해당 주 금요일까지의 실제 관측을 확인한다.
- US 는 **모든** 소스가 ok 여야 한다 — US 진단은 실패 소스를 전부 게이트로 넘긴다(일본 전용 포함).
- 일본은 일본이 쓰는 소스만(`japan.core._japan_source`) 보고, **종료일 이하의 마지막 도쿄 거래일**
  자료(JGB 10년·닛케이)가 있어야 한다. 토요일 새벽 스냅샷은 금요일분이 비어 있다(2026-09-26 실측).
  도쿄 휴장은 추정하지 않고 달력(`data/market_holidays.json` 의 `jp`, JPX 공식)으로만 본다 —
  「일요일에 받았는데 없으면 휴장」은 반영이 늦은 거래일을 휴장으로 오판한다(구현 검토 #3).
  종료일 뒤의 관측은 세지 않는다 — 다음 주 자료가 대상 주 금요일의 누락을 가리지 않게(#4).
"""
import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from japan.core import _japan_source, us_calendar, us_week_end, week_bounds  # noqa: E402

TOKYO_SERIES = (('JGB 10년', lambda s: [r['date'] for r in s.get('jgb') or [] if r.get('10Y') is not None]),
                ('닛케이', lambda s: [d for d, value in ((s.get('prices') or {}).get('Nikkei 225') or {})
                                      .get('daily') or [] if value is not None]))


def _calendar():
    try:
        return json.loads((ROOT / 'data' / 'market_holidays.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def us_close(key, calendar):
    end = us_week_end(key, us_calendar(calendar))
    if not end or end < week_bounds(key)[0]:
        return None
    try:
        start = date.fromisoformat(calendar['us'].get('valid_from', end))
    except (TypeError, ValueError):
        return None
    return end if start <= date.fromisoformat(end) else None


def last_tokyo_day(end, holidays=()):
    d, hol = date.fromisoformat(end), set(holidays)
    while d.weekday() >= 5 or d.isoformat() in hol:
        d -= timedelta(days=1)
    return d


def verdict(market, snap, key, end, jp_holidays=None, *, calendar=None):
    if not snap:
        return 'STALE', '스냅샷 없음'
    ends = [end]
    if market == 'japan':
        calendar = _calendar() if calendar is None else calendar
        try:
            _, friday = week_bounds(key)
            jp = calendar['jp']
            if end != friday or date.fromisoformat(jp['valid_through']) < date.fromisoformat(friday):
                return 'STALE', '일본 주간 금요일 또는 달력 적용 기간 불일치'
            if not isinstance(jp['dates'], list):
                return 'STALE', '일본 휴장일 목록 오류'
        except (KeyError, TypeError, ValueError):
            return 'STALE', '일본 주간 키 또는 달력 오류'
        us_end = us_close(key, calendar)
        if us_end:
            ends.append(us_end)
        if jp_holidays is None:
            jp_holidays = jp['dates']
    if snap.get('key') != key or snap.get('end_date') not in ends:
        return 'STALE', f'키·종료일 불일치 ({snap.get("key")} {snap.get("end_date")})'
    status = snap.get('fetch_status') or {}
    mine = _japan_source if market == 'japan' else (lambda s: True)
    bad = sorted(k for k, v in status.items() if v != 'ok' and mine(k))
    if bad:
        return 'STALE', '실패 소스: ' + ', '.join(bad)
    if market == 'japan':
        want = last_tokyo_day(end, jp_holidays)
        for label, dates in TOKYO_SERIES:
            if want.isoformat() not in dates(snap):
                return 'STALE', f'{label} 도쿄 마지막 거래일 {want.isoformat()} 관측 없음'
    return 'READY', ''


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('market', choices=['us', 'japan'])
    ap.add_argument('--key', required=True)
    ap.add_argument('--end', required=True)
    ap.add_argument('--path')
    a = ap.parse_args(argv)
    path = Path(a.path or ROOT / 'data' / 'weekly_ext' / f'{a.key}.json')
    try:
        snap = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        snap = None
    v, why = verdict(a.market, snap, a.key, a.end)
    print(f'{v} {why}'.strip())
    return 0 if v == 'READY' else 1


if __name__ == '__main__':
    sys.exit(main())

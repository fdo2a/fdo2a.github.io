#!/usr/bin/env python3
"""§9 매크로 렌즈 숫자 칸을 `data/macro_lens.json`·`data/macro_lens_tables.html` 로(2026-12-03, 묶음 ①).

  python3 scripts/build_macro_lens.py --datadir data

비-코어다. 원천 하나가 실패하면 그 행만 null + `missing`(사람 말 사유)으로 두고 파일은 늘 쓴다 — 파일이
안 바뀌면 어제 값이 오늘 것처럼 남는다. `market_data.json` 을 못 읽을 때만 exit 2(글 날짜를 모르면
어느 판인지 적을 수 없다). 계산은 전부 `us/macro_lens.py`(순수 함수)가 한다.
"""

import argparse
import datetime as dt
import json
import math
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import collect_status as C  # noqa: E402
from us import fomc_official  # noqa: E402
from us import macro_lens as L  # noqa: E402
from us import naver_yields  # noqa: E402
from us import release_day  # noqa: E402
from us import survey_releases  # noqa: E402

KST = dt.timezone(dt.timedelta(hours=9))
NAVER = ('https://m.stock.naver.com/front-api/marketIndex/prices?category=bond&reutersCode={code}'
         '&page=1&pageSize={size}')
# 1달 변화에 22거래일 + 휴장 여유. 차트 주소(pricesByPeriod)는 장중 틱이라 쓰지 않는다.
NAVER_PAGE = 40
SOURCE = 'FRED·야후·네이버·Alternative Markets.AI'


def _ssl():
    from us.fred import _ssl_context
    return _ssl_context()


def fetch_fred(sids, cache=None):
    from us.fred import FredClient, scrub
    client = FredClient(ssl_ctx=_ssl())
    out, err = {}, {}
    for sid in sids:
        last = None
        for _ in range(2):
            try:
                rows = (cache.series(sid, client.series, lambda fid: (client.blank_dates.get(fid),
                                                                      client.unclear_dates.get(fid)))
                        if cache else client.series(sid))
                out[sid] = [(str(d)[:10], float(v)) for d, v in rows]
                break
            except Exception as e:      # 한 시리즈 실패는 그 행만 비운다
                last = e
        if sid not in out:
            err[sid] = f'FRED {sid} 수집 실패: {scrub(str(last))[:120]}'
    return out, err, client.transport


def fetch_naver(codes):
    import ssl
    ctx = _ssl() or ssl.create_default_context()
    out, err = {}, {}
    for code in codes:
        try:
            req = urllib.request.Request(NAVER.format(code=code, size=NAVER_PAGE),
                                         headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
                rows = naver_yields.parse_prices(json.loads(r.read().decode('utf-8')))
            if rows:
                out[code] = rows
            else:
                err[code] = f'네이버 {code} 응답에 종가 행이 없다'
        except Exception as e:
            err[code] = f'네이버 {code} 수집 실패: {type(e).__name__}'
    return out, err


def fetch_yf(tickers, period):
    """{ticker: [(date, close, volume)]}. 날짜는 거래소 현지 날짜."""
    out, err = {}, {}
    try:
        import yfinance as yf
    except Exception as e:
        return {}, {t: f'yfinance 를 불러오지 못했다: {type(e).__name__}' for t in tickers}
    for t in tickers:
        try:
            h = yf.Ticker(t).history(period=period, auto_adjust=False)
            rows = []
            for idx, c, v in zip(h.index, h['Close'], h['Volume']):
                if c is None or (isinstance(c, float) and math.isnan(c)):
                    continue
                vol = 0 if v is None or (isinstance(v, float) and math.isnan(v)) else int(v)
                rows.append((idx.date().isoformat(), float(c), vol))
            if rows:
                out[t] = rows
            else:
                err[t] = f'야후 {t} 시세가 비었다'
        except Exception as e:
            err[t] = f'야후 {t} 수집 실패: {type(e).__name__}'
    return out, err


def fetch_spy_pe():
    try:
        import yfinance as yf
        v = yf.Ticker('SPY').info.get('trailingPE')
        if isinstance(v, (int, float)) and math.isfinite(v) and v > 0:
            return float(v), None
        return None, 'SPY 종목 정보에 후행 P/E 가 없다'
    except Exception as e:
        return None, f'SPY 후행 P/E 수집 실패: {type(e).__name__}'


def _read(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return None


def yield_hist(datadir):
    """16:00 ET 컷 기준 미국 금리 이력 {date: {'2Y': v, '10Y': v}} — 옛 종가 기준 행은 섞지 않는다."""
    out = {}
    for d, row in (_read(os.path.join(datadir, 'yields_1600.json')) or {}).items():
        ten = (row or {}).get('tenors') or {}
        out[d] = {k: (ten.get(k) or {}).get('value') for k in ('2Y', '10Y')}
    try:
        with open(os.path.join(datadir, 'history', 'market.jsonl'), encoding='utf-8') as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if ((r.get('basis') or {}).get('yields') == 'cut_1600_et' and r.get('report_date')
                        and r['report_date'] not in out):
                    y = r.get('yields') or {}
                    out[r['report_date']] = {'2Y': y.get('2Y'), '10Y': y.get('10Y')}
    except OSError:
        pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--datadir', default='data')
    args = ap.parse_args()
    dd = args.datadir

    md = _read(os.path.join(dd, 'market_data.json'))
    rd = (md or {}).get('report_date') if isinstance(md, dict) else None
    try:
        dt.date.fromisoformat(str(rd))
    except ValueError:
        print('market_data.json 이 없거나 report_date 를 읽지 못했다 — macro_lens 를 쓰지 않는다', file=sys.stderr)
        return 2

    now = dt.datetime.now(dt.timezone.utc)
    as_of_kst = now.astimezone(KST).date()
    meetings, fomc_reason = fomc_official.load(os.path.join(dd, 'fomc_dates.json'), as_of=as_of_kst)
    meetings = [m.isoformat() for m in meetings]
    target = [m for m in meetings if m > rd][:2]

    calendar = release_day.read(os.path.join(dd, 'calendar.json'))
    scheduled = release_day.due(calendar, rd)
    cache = release_day.SeriesCache(dd, rd, scheduled, release_day.LENS_RELEASES)
    fred, fred_err, transport = fetch_fred(L.FRED_SERIES, cache)
    cache.save()
    naver, naver_err = fetch_naver(L.NAVER_CODES.values())
    vol, vol_err = fetch_yf(list(L.VOL_TICKERS.values()), '2y')
    fut = sorted({t for m in target for t in L.ff_contracts_for(m)}
                 | {L.ff_ticker(*L.ff_horizon_month(rd, n)) for n in (3, 6)}
                 | {t for pair in L.cl_candidates(rd) for t in pair})
    futs, fut_err = fetch_yf(fut, '3mo')
    pe, pe_err = fetch_spy_pe()
    try:
        surveys, survey_errors = survey_releases.update_snapshot(dd, rd, scheduled)
    except (OSError, ValueError) as exc:
        why = f'민간 설문 저장본 오류 ({type(exc).__name__})'
        print(why, file=sys.stderr)
        surveys, survey_errors = {}, dict.fromkeys(L.SURVEY_KEYS, why)

    inputs = {'fred': fred, 'fred_err': fred_err, 'yf': {**vol, **futs}, 'yf_err': {**vol_err, **fut_err},
              'spy_pe': pe, 'spy_pe_err': pe_err, 'naver': naver, 'naver_err': naver_err,
              'us_yields': md.get('yields') or {}, 'yield_hist': yield_hist(dd),
              'meetings': meetings, 'fomc_reason': fomc_reason,
              'calendar': calendar,
              'surveys': surveys, 'survey_errors': survey_errors}
    code = 0
    try:
        lens = L.build(inputs, rd, as_of_kst=as_of_kst.isoformat(),
                       collected_at=now.strftime('%Y-%m-%dT%H:%M:%SZ'), run_id=os.environ.get('GITHUB_RUN_ID'),
                       source=SOURCE)
        tables = L.render_tables(lens)
    except Exception as e:          # 계산 버그 — 어제 파일이 남지 않게 실패 판으로 덮는다
        lens = {'report_date': rd, 'collected_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
                'collect': C.failed(rd, SOURCE, f'{type(e).__name__}: {e}'),
                'fomc': {'as_of_kst': as_of_kst.isoformat(), 'meetings': []},
                'missing': [{'key': '*', 'series': '', 'why': f'계산 실패: {type(e).__name__}'}], 'rows': {}}
        tables = ''
        code = 1
    lens['fred_transport'] = transport
    lens['scheduled_releases'] = sorted(scheduled)
    if survey_errors:
        lens['survey_refresh_errors'] = survey_errors
    with open(os.path.join(dd, 'macro_lens.json'), 'w', encoding='utf-8') as fh:
        json.dump(lens, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    with open(os.path.join(dd, 'macro_lens_tables.html'), 'w', encoding='utf-8') as fh:
        fh.write(tables)
    n = sum(1 for r in lens['rows'].values() if r['value'] is not None)
    print(f'macro_lens {rd}: 행 {len(lens["rows"])}개 중 값 {n}개, 빠짐 {len(lens["missing"])}개 '
          f'({lens["collect"]["status"]}, FRED {transport})')
    for m in lens['missing']:
        print(f'  - {m["key"]}: {m["why"]}')
    return code


if __name__ == '__main__':
    sys.exit(main())

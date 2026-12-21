#!/usr/bin/env python3
"""일본 일간 수집 — 수집 후보 스냅샷 `japan/data/daily/candidate/<session>.json` (2026-10-27).

**Actions 에서만 돈다**(`collect-japan-daily.yml`) — 루틴 환경은 금융 호스트에 닿지 못한다. 루틴은
세션을 정해 이 워크플로를 dispatch 하고 결과를 기다린다(AGENTS.md 규칙 10②).

- 닛케이: 일경 공식 CSV 의 세션 행 = 종가, yfinance `fast_info.lastPrice` 와 0.01% 안이어야 `complete`.
  분모도 공식 CSV 의 직전 세션 행이다. CSV 는 복제·재배포 금지 문구가 있어 **커밋하지 않는다**.
- ETF·개별주: 5분봉 마지막 봉 날짜가 세션일 때만 `lastPrice`. 분모는 발행 이력 → yfinance 일봉의
  **정확히 직전 세션 행**뿐. ±15% 는 분할 검증 트리거.
- 엔: 5분봉의 16:30 JST 에 끝난 봉. 직전 세션도 같은 컷이 있어야 등락을 낸다.
- JGB: 네이버증권 지표물 도쿄 마감(당일, 전 만기 한 날짜) → 안 되면 MOF 커브(T+1) 직전 세션 행.
  두 원천을 섞지 않는다(`fetch_status.jgb_naver` 가 폴백 사유). BOJ: 콜 O/N·매크로 시리즈(키 없음, 실행당 10회 이내).
- **발행된 세션은 덮지 않는다**(`AlreadyPublished`) — 발행 스냅샷은 발행 단계(`publish_japan_daily.py`)의 것이다.
- 실패한 원천은 `fetch_status` 에 사유로 남는다. 닛케이만 코어이고, 나머지는 그 블록만 빠진다.

순수 로직은 `japan/daily_*.py`. 설계 docs/superpowers/specs/2026-10-27-japan-daily-design.md §13.

  python3 scripts/collect_japan_daily.py --session 2026-10-26 --prev 2026-10-23
"""
import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import weekly_sources as WS  # noqa: E402
from japan import desk  # noqa: E402
from japan import daily_b as BD  # noqa: E402
from japan import daily_board as MB  # noqa: E402
from japan import daily_calendar as CAL  # noqa: E402
from japan import daily_contrib as CB  # noqa: E402
from japan import daily_facts as JF  # noqa: E402
from japan import daily_index as IX  # noqa: E402
from japan import daily_macro as MAC  # noqa: E402
from japan import daily_movers as MOV  # noqa: E402
from japan import daily_perf as PF  # noqa: E402
from japan import daily_prices as PR  # noqa: E402
from japan import daily_rates as RT  # noqa: E402

DAILY_DIR = os.path.join('japan', 'data', 'daily')
HISTORY = os.path.join('japan', 'data', 'history', 'jp_daily.jsonl')
NIKKEI_WEIGHTS = 'https://indexes.nikkei.co.jp/nkave/archives/file/nikkei_stock_average_weight_jp.csv'
SPARK = 'https://query1.finance.yahoo.com/v7/finance/spark'
SPARK_BATCH = 20
SPARK_RANGE = '3mo'      # 비중 CSV 는 월말 기준(12/03 실측) — 그 날짜 일봉까지 닿아야 굴릴 수 있다
CHART = 'https://query1.finance.yahoo.com/v8/finance/chart'
REFILL_MAX = 10          # spark 가 일봉을 빠뜨린 종목만 chart 로 다시 받는다(12/03 실측: 60일 중 15일, 하루 1-2종목)
JPX_LISTING = 'https://www.jpx.co.jp/markets/statistics-equities/misc/tvdivq0000001vg2-att/data_j.xlsx'
SECTOR17_PATH = os.path.join('japan', 'data', 'daily', 'jpx_sector17.json')
BOJ_API = 'https://www.stat-search.boj.or.jp/api/v1'
ESTAT_FILE = 'https://www.e-stat.go.jp/stat-search/file-download'
ESTAT_REQUEST_SEC = 30
ESTAT_GAP_SEC = 1.0
NAVER_PRICES = 'https://m.stock.naver.com/front-api/marketIndex/prices'
JST = timezone(timedelta(hours=9))
BOJ_SERIES_CACHE = os.path.join(DAILY_DIR, 'boj_series.json')
FX = (('usdjpy', 'JPY=X', 'USD/JPY'), ('eurjpy', 'EURJPY=X', 'EUR/JPY'),
      ('krw_per_100jpy', 'JPYKRW=X', '100엔당 원'))
CUT = '16:30'
NAVER_TOPIX = 'https://api.stock.naver.com'
INDEX_REQUEST_SEC = 10     # JPX·네이버 요청당
INDEX_TOTAL_SEC = 60       # JPX·네이버 전체 — 넘으면 TOPIX·업종 invalid, 나머지 수집은 그대로
MISMATCH_PCT = 0.05


class AlreadyPublished(Exception):
    pass


def _why(e):
    return f'{type(e).__name__}: {str(e)[:160]}'


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _published_history(root):
    """발행 이력 {세션: 스냅샷 요약}. 분모의 첫 원천이다 — 발행 당시 숫자가 다음 날의 기준이다."""
    out = {}
    path = os.path.join(root, HISTORY)
    if os.path.exists(path):
        with open(path, encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if line:
                    row = json.loads(line)
                    out[row['session']] = row
    return out


def _prev_snapshot(root, prev):
    for sub in ('', 'candidate'):
        path = os.path.join(root, DAILY_DIR, sub, f'{prev}.json')
        if os.path.exists(path):
            with open(path, encoding='utf-8') as fh:
                return json.load(fh)
    return None


def _instrument(fetch, ticker, session, prev, hist_value, status, key):
    """ETF·개별주 한 종목 → {value, chg_pct, denom, ok, why}."""
    try:
        q = fetch.quote(ticker)
        value = PR.same_session_price(q.get('last'), q.get('bar_date'), session)
    except Exception as e:
        status[key] = _why(e)
        return {'value': None, 'chg_pct': None, 'denom': None, 'ok': False, 'why': '시세 수집 실패'}
    if value is None:
        return {'value': None, 'chg_pct': None, 'denom': None, 'ok': False,
                'why': f'세션 {session} 봉 없음 — 전날 값일 수 있다'}
    denom = {'date': prev, 'value': hist_value, 'source': 'published'} if _finite(hist_value) else None
    if denom is None:
        try:
            denom = PR.denominator(fetch.daily_closes(ticker), prev)
        except Exception as e:
            status[key] = _why(e)
    if denom is None:
        return {'value': value, 'chg_pct': None, 'denom': None, 'ok': True, 'why': '직전 세션 분모 없음'}
    raw = PR.change(value, denom)
    if raw is not None and abs(raw) > PR.JUMP_PCT:
        # yfinance 일봉은 이미 분할조정이다 — 분할 보정은 발행 이력 분모에만(codex 구현 검토 #10)
        splits = []
        if denom['source'] == 'published':
            try:
                splits = fetch.splits(ticker)
            except Exception as e:
                status[key] = _why(e)
        jump = PR.verify_jump(value, denom, splits, session)
        if not jump['ok']:
            return {'value': None, 'chg_pct': None, 'denom': denom, 'ok': False, 'why': jump['why']}
        denom = dict(denom, value=jump['adjusted_denom'])
    return {'value': value, 'chg_pct': PR.change(value, denom), 'denom': denom, 'ok': True, 'why': None}


def _nikkei(fetch, session, prev, status):
    try:
        text = fetch.nikkei_csv()
        status['nikkei_csv'] = 'ok'
    except Exception as e:
        status['nikkei_csv'] = _why(e)
        status['nikkei'] = '공식 CSV 수집 실패'
        return {'value': None, 'ok': False, 'why': '공식 CSV 수집 실패', 'chg_pct': None, 'denom': None}
    official = PR.nikkei_official(text, session)
    try:
        q = fetch.quote('^N225')
        fast = q.get('last')
    except Exception as e:
        status['nikkei_quote'] = _why(e)
        fast = None
    got = PR.nikkei_close(official, fast)
    status['nikkei'] = 'ok' if got['ok'] else got['why']
    prev_v = PR.nikkei_official(text, prev)
    denom = {'date': prev, 'value': prev_v, 'source': 'nikkei_official'} if prev_v else None
    got.update(denom=denom, chg_pct=PR.change(got['value'], denom) if got['ok'] else None,
               source='Nikkei Inc. official close')
    return got


def _fx(fetch, session, prev, status):
    out = {}
    for key, ticker, label in FX:
        try:
            bars = fetch.fx_bars(ticker)
        except Exception as e:
            status['fx'] = _why(e)
            return {}
        now, before = PR.fx_cut(bars, session, CUT), PR.fx_cut(bars, prev, CUT)
        if now is None:
            continue
        mult = 100 if key == 'krw_per_100jpy' else 1
        value = round(now['value'] * mult, 4)
        prev_v = round(before['value'] * mult, 4) if before else None
        out[key] = dict(now, label=label, value=value, multiplier=mult, prev_value=prev_v,
                        prev_period=prev if before else None,
                        chg_pct=PR.change(value, {'value': prev_v}) if prev_v else None)
    status.setdefault('fx', 'ok')
    return out


def _jgb_status(jgb):
    """실린 블록이 완전할 때만 ok — 결측 만기·bp 결측을 상태에 남긴다(codex 설계 검토 #4)."""
    if 'why' in jgb:
        return jgb['why']
    # CORE 네 만기만 「결측」으로 센다 — 20·40년 실패는 `jgb_naver_extra` 에 따로 남는다(2026-12-03)
    gaps = [t for t in RT.CORE if not jgb.get(t)] + [f'{t} bp' for t in RT.CORE
                                                      if jgb.get(t) and jgb[t].get('chg_bp') is None]
    return 'ok' if not gaps else f'결측 {",".join(gaps)}'


def _rates(fetch, session, prev, status, holidays=(), now=None, raw=None):
    """`raw` 에 dict 를 주면 실린 블록의 만기별 원시 호가 글자를 채운다(스프레드 — facts 로만 간다)."""
    mof = None
    try:
        # 이력 + 이번 달 — 월초에도 직전 채권 영업일 행이 있다(codex 구현 검토 #12)
        mof = fetch.jgb_rows()
    except Exception as e:
        status['jgb_mof'] = _why(e)
    jst = (now or datetime.now(timezone.utc)).astimezone(JST)
    fetched = (jst.date().isoformat(), jst.strftime('%H:%M'))
    try:
        # 네이버 당일 1순위, MOF 는 대조 겸 폴백 — 출처를 섞지 않는다
        got_raw, extra_why = {}, {}
        jgb, why, check = RT.jgb_naver(fetch.naver_bonds(), session, prev, fetched, mof, raw=got_raw,
                                       extra_why=extra_why)
    except Exception as e:
        jgb, why, check, extra_why = None, _why(e), None, {}
    status['jgb_naver'] = 'ok' if jgb else why
    if jgb and extra_why:
        status['jgb_naver_extra'] = extra_why
    if check:
        status['jgb_mof_check'] = check
    if jgb and raw is not None:
        raw.update(got_raw)
    if not jgb:
        got_raw = {}
        jgb = RT.jgb_block(mof, prev, holidays=holidays, raw=got_raw) if mof is not None else {}
        if raw is not None:
            raw.update(got_raw)
    status['jgb'] = _jgb_status(jgb) if jgb else status.get('jgb_mof', 'JGB 없음')
    try:
        call = RT.call_rate(fetch.boj('FM01', 'STRDCLUCON'), session, holidays=holidays)
        status['call_rate'] = 'ok' if call else '최신 관측이 3거래일보다 오래됐다'
    except Exception as e:
        status['call_rate'] = _why(e)
        call = None
    # 마감 확정 전 수집(16:30 예약 실행)의 후보는 루틴이 다시 수집한다 — 오케스트레이터 STEP 1
    return jgb, call, not RT.naver_ready(session, fetched), mof


def _boj_macro(fetch, status):
    """BOJ 4계열(기업물가·서비스가격·M2·본원통화) — 실패한 계열은 `failed` 에, 사유는 status 에."""
    values, failed = {}, set()
    try:
        codes = fetch.boj_codes()
    except Exception as e:
        status['macro'] = _why(e)
        codes, failed = None, set(MAC.SERIES)
    for key, (db, code) in (codes or {}).items():
        try:
            got = RT.boj_values(fetch.boj(db, code))
            if got:
                values[key] = got[0]
        except Exception as e:
            status[f'macro_{key}'] = _why(e)
            failed.add(key)
    if codes is not None:
        failed |= set(MAC.SERIES) - set(codes)
        status.setdefault('macro', 'ok')
    return values, failed


_BOJ_ROWS = (('cgpi', 'cgpi'), ('sppi', 'sppi'), ('money_stock', 'm2'), ('monetary_base', 'base'))


def _board(fetch, cal, session, values, status):
    """매크로 지표 표 10줄(2026-12-04) — 원천 하나가 실패하면 그 원천의 줄만 failed, 사유는
    `fetch_status.macro_board[줄 id]`. 발행을 막지 않는다."""
    src, err = {}, {}
    for key, rid in _BOJ_ROWS:
        if key in values:
            src[rid] = MB.yoy(values[key]['points'])
        else:
            err[rid] = status.get(f'macro_{key}') or (status.get('macro') if status.get('macro') != 'ok' else None) \
                or '일본은행 시계열을 받지 못했다'
    try:
        got = RT.boj_values(fetch.boj(*MB.TANKAN))
        src['tankan'] = got[0]['points'] if got else []
    except Exception as e:
        err['tankan'] = _why(e)
    for cov, (sid, kind, name) in MB.ESTAT.items():
        ids = MB.EXPAND[cov]
        try:
            fname, raw = fetch.estat(sid, kind)
            if fname != name:
                raise ValueError(f'받은 파일 이름 {fname!r} 이 기대({name})와 다르다')
            if cov in ('cpi_national', 'cpi_tokyo'):
                got = MB.cpi_yoy_csv(raw)
                part = {'cpi_core': got['core'], 'cpi_corecore': got['corecore'], 'tokyo_core': got['core']}
                for rid in ids:
                    src[rid] = part[rid]
            elif cov == 'labour_force':
                src['unemp'] = MB.unemp_xlsx(raw)
            else:
                src['iip'] = MB.iip_xlsx(raw)
        except Exception as e:
            for rid in ids:
                err[rid] = _why(e)
    board = MB.build_board(src, err, cal, session)
    bad = {r['id']: r['why'] for r in board if r['status'] == 'failed'}
    if bad:
        status['macro_board'] = bad
    return board


def _macro(fetch, cal, events_today, session, prev_snap, status):
    # 조회에 실패한 원천의 발표 행은 pending(「시계열 미반영」)이 아니라 fetch_failed 다 — 발표됐는지 모른다.
    # 코드 목록이 실패해도 일정 행은 남긴다(비우면 렌더러가 「오늘 일정에 발표 없음」으로 읽는다).
    # 표 판(2026-12-04)부터 작성자가 묶는 `macro` 항목은 표 줄에서 펼친다(`daily_board.board_items`).
    values, _ = _boj_macro(fetch, status)
    board = _board(fetch, cal, session, values, status)
    items = MB.board_items(events_today, board, session)
    periods = dict((prev_snap or {}).get('macro_periods') or {})
    periods.update(MAC.latest_periods(values))
    return items, periods, board


class _Budget:
    """JPX·네이버 호출의 전체 시간 상한. 요청마다 남은 시간을 요청 제한으로 주고(최대 10초), 응답을 받은 **뒤에도**
    기한을 다시 본다 — 마지막 호출이 상한을 넘겨 돌아오면 그 응답을 채택하지 않는다(codex 구현 1회 #8)."""

    def __init__(self, clock, limit=INDEX_TOTAL_SEC):
        self.clock, self.limit, self.start = clock, limit, clock()

    def remaining(self):
        return self.limit - (self.clock() - self.start)

    def check(self):
        if self.remaining() <= 0:
            raise TimeoutError('JPX·네이버 전체 시간 상한 초과')

    def timeout(self):
        left = self.remaining()
        if left <= 0:
            raise TimeoutError('JPX·네이버 전체 시간 상한 초과')
        return min(INDEX_REQUEST_SEC, left)


def _index(fetch, session, prev, status):
    """TOPIX·업종(JPX + 네이버 대조). 예외·시간 초과는 두 블록 invalid 로만 끝난다 — 닛케이·엔·JGB·뉴스와
    `complete` 에 영향을 주지 않는다(§8)."""
    import time
    clock = getattr(fetch, 'clock', time.monotonic)
    sleep = getattr(fetch, 'sleep', time.sleep)
    budget = _Budget(clock)

    def timed(fn):
        def call(*a):
            out = fn(*a, timeout=budget.timeout())
            budget.check()                  # 응답이 기한을 넘겨 돌아왔으면 버린다
            return out
        return call
    try:
        get, day = timed(fetch.jpx), timed(fetch.naver_topix_day)
        out = IX.collect(get, session, prev, sleep, naver_basic=timed(fetch.naver_topix_basic),
                         naver_day=lambda: day(session, prev))
        budget.check()                      # 채택 직전에 한 번 더
    except Exception as e:  # noqa: BLE001 — 지수 수집 실패는 그 두 블록만
        why = f'지수 수집 실패({type(e).__name__})'
        out = {'topix': {'status': 'invalid', 'why': why}, 'sectors': {'status': 'invalid', 'why': why}}
    for name in ('topix', 'sectors'):
        status[name] = 'ok' if out[name]['status'] == 'current' else out[name]['why']
    return out


def _jp_holidays(root):
    try:
        with open(os.path.join(root, 'data', 'market_holidays.json'), encoding='utf-8') as fh:
            return tuple((json.load(fh).get('jp') or {}).get('dates') or ())
    except (OSError, ValueError):
        return ()


def _add_b(snap, root, session):
    """B(평소와의 차이)를 `facts` 에 더한다 — 예외는 B 전체 invalid + 진단 한 줄, A 는 그대로(설계 B §6)."""
    try:
        with open(os.path.join(root, 'data', 'market_holidays.json'), encoding='utf-8') as fh:
            hd = json.load(fh)
        items, diag = BD.compute(session, snap, root, hd)
    except Exception as e:  # noqa: BLE001 — B 는 발행을 막지 않는다
        items, diag = BD.all_invalid(session, f'계산 실패: {_why(e)}'), [f'B 계산 실패 — {_why(e)}']
    snap['facts']['items'] += items
    snap['facts']['b_diag'] = diag


def _add_perf(snap, root, session, fetch):
    """업종 기간 막대(`japan/daily_perf.py`) — kabutore 받기·읽기 실패는 우리 기록만으로, 계산 예외는 전부 invalid.
    어느 쪽도 발행을 막지 않는다(설계 ② v3)."""
    kt, err = None, None
    try:
        kt = PF.parse_kabutore(fetch.kabutore_t17())
    except Exception as e:  # noqa: BLE001 — 막대는 발행을 막지 않는다
        err = f'받기·읽기 실패 — {_why(e)}'
    try:
        with open(os.path.join(root, 'data', 'market_holidays.json'), encoding='utf-8') as fh:
            hd = json.load(fh)
        items, diag = PF.compute(session, snap, root, hd, kt=kt, kt_err=err)
    except Exception as e:  # noqa: BLE001
        items, diag = PF.all_invalid(session, f'계산 실패: {_why(e)}'), [f'업종 기간 막대 계산 실패 — {_why(e)}']
    snap['facts']['items'] += items
    snap['facts']['p_diag'] = diag


def _sectors17(fetch, codes, root, status):
    """종목 → TOPIX-17 번호. 커밋된 표에 없는 코드가 있으면(구성 종목 교체) JPX 목록을 다시 받아 표를 바꾼다."""
    path = os.path.join(root, SECTOR17_PATH)
    try:
        with open(path, encoding='utf-8') as fh:
            book = json.load(fh)
    except (OSError, ValueError):
        book = {'codes': {}}
    if all(c in book.get('codes', {}) for c in codes):
        return book['codes']
    try:
        got = CB.parse_jpx_listing(fetch.jpx_listing())
    except Exception as e:
        status['contrib_sectors'] = _why(e)
        return book.get('codes', {})
    book = {'as_of': got['as_of'], 'source': JPX_LISTING, 'codes': dict(sorted(got['codes'].items()))}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(book, fh, ensure_ascii=False, separators=(',', ':'))
    status['contrib_sectors'] = f'JPX 목록 {got["as_of"]} 로 업종표를 새로 받았다'
    return book['codes']


def _refill(fetch, responses, codes, session, prev, day, status):
    """spark 가 일봉을 빠뜨린 종목(12/03 실측: 12/1 3382 등 60일 중 15일)을 chart 로 다시 받아 응답을 갈아 끼운다.
    `day` = 비중 날짜(굴릴 때) 또는 None. 빠진 종목이 REFILL_MAX 를 넘으면 받지 않는다(그대로 실패로 간다)."""
    got, _ = CB.parse_spark(responses, session, prev)
    need = {c for c in codes if c not in got}
    if day:
        need |= {c for c in codes if c not in CB.base_closes(responses, day)[0]}
    if not need:
        return responses
    if len(need) > REFILL_MAX:
        status['contrib_refill'] = f'종가·일봉이 빠진 종목 {len(need)}개 — {REFILL_MAX}개를 넘어 다시 받지 않았다(일봉 빠짐이 아닌 다른 고장)'
        return responses
    try:
        extra = fetch.chart(sorted(need))
    except Exception as e:
        status['contrib_refill'] = f'chart 로 다시 받기 실패 — {_why(e)}'
        return responses
    back = {(it.get('symbol') or '')[:-2] for r in extra for it in ((r or {}).get('spark') or {}).get('result') or []}
    kept = [{'spark': {'result': [it for it in ((r or {}).get('spark') or {}).get('result') or []
                                  if (it.get('symbol') or '')[:-2] not in back]}} for r in responses or []]
    status['contrib_refill'] = f'chart 로 다시 받음: {", ".join(sorted(need))} (받은 것 {len(back)}개)'
    return kept + list(extra)


def _contrib(fetch, session, prev, nikkei, status, root):
    """닛케이 기여도(`japan/daily_contrib.py`). 실패는 `contrib.ok=False` 와 사유 — 발행은 막지 않는다.
    비중 CSV 는 월말 기준이라(12/03 실측) 날짜가 prev 보다 이르면 그날 닛케이 공식 종가·종목 종가로 굴린다."""
    try:
        weights = CB.parse_weights(fetch.nikkei_weights())
    except Exception as e:
        status['contrib'] = f'비중 CSV — {_why(e)}'
        return CB.fail(f'비중 CSV 를 받지 못했다 — {_why(e)}')
    codes = [r['code'] for r in weights['rows']]
    day = weights['date'] if weights['date'] < prev else None
    try:
        responses = fetch.spark(codes)
    except Exception as e:
        status['contrib'] = f'종가 묶음 — {_why(e)}'
        return CB.fail(f'종가 묶음을 받지 못했다 — {_why(e)}', weights_date=weights['date'])
    responses = _refill(fetch, responses, codes, session, prev, day, status)
    prices = CB.parse_spark(responses, session, prev)
    base = None
    if day:
        try:
            idx = PR.nikkei_official(fetch.nikkei_csv(), day)
        except Exception as e:
            idx = None
            status['contrib_base'] = f'닛케이 CSV — {_why(e)}'
        base = {'index': idx, 'closes': CB.base_closes(responses, day)}
    c = CB.build(session, prev, weights, prices, nikkei, _sectors17(fetch, codes, root, status), base=base)
    status['contrib'] = 'ok' if c['ok'] else c['why']
    if c.get('names_missing'):
        status['contrib_names'] = '한국어 이름 없음: ' + ', '.join(c['names_missing'])
    return c


def collect(session, prev, fetch, now, root='.', calendar=None, scheduled_at=None, holidays=None):
    if os.path.exists(os.path.join(root, DAILY_DIR, f'{session}.json')):
        raise AlreadyPublished(f'{session} 은 이미 발행됐다 — 수집 후보를 덮지 않는다')
    cal = calendar if calendar is not None else CAL.load(os.path.join(root, CAL.PATH))
    status = {}
    hist = _published_history(root).get(prev) or {}
    hist_prices = hist.get('prices') or {}
    prev_snap = _prev_snapshot(root, prev)

    nikkei = _nikkei(fetch, session, prev, status)
    contrib = _contrib(fetch, session, prev, nikkei, status, root)
    index = _index(fetch, session, prev, status)
    rows, stocks = [], []
    for code, name, sector in MOV.UNIVERSE:
        r = _instrument(fetch, f'{code}.T', session, prev, hist_prices.get(code), status, f'stock_{code}')
        if r['ok'] and r['value'] is not None:
            stocks.append({'code': code, 'name': name, 'value': r['value'], 'chg_pct': r['chg_pct']})
        if r['ok'] and r['chg_pct'] is not None:
            rows.append({'code': code, 'name': name, 'change_pct': r['chg_pct'], 'close': r['value']})
    hol = _jp_holidays(root) if holidays is None else holidays
    raw = {}
    jgb, call, recollect, mof_rows = _rates(fetch, session, prev, status, hol, now, raw=raw)
    try:
        week = BD.jgb_week(root, session, jgb, hol, mof_rows)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        status['jgb_week'] = _why(exc)
        week = None
    curve = RT.spreads(jgb, raw, session)
    for seg, c in curve.items():
        status[f'curve_{seg}'] = 'ok' if c['status'] != 'invalid' else c['why']
    today = CAL.today_events(cal, session)
    macro, periods, board = _macro(fetch, cal, today, session, prev_snap, status)
    snap = {
        'schema': JF.SCHEMA,
        'session': session, 'prev_session': prev, 'cut': CUT,
        'scheduled_at': scheduled_at, 'ran_at': now.astimezone(timezone.utc).isoformat(),
        'complete': bool(nikkei['ok']), 'fetch_status': status,
        # TOPIX·업종·스프레드는 facts 에만 — ETF(1306·1617~1633) 수집은 없앴다(v2)
        # 기여도 날(`contrib.ok`)은 움직인 종목이 닛케이 225 기여 묶음이다 — 아니면 지금처럼 43종목 표본
        'indices': {'nikkei': nikkei}, 'stocks': stocks,
        'movers': CB.movers(session, contrib) if CB.is_on({'contrib': contrib}) else MOV.build(session, rows),
        'contrib': contrib,
        'jgb': jgb, 'jgb_week': week, 'jgb_tenors': list(RT.TENORS), 'jgb_recollect': recollect,
        'call_rate': call, 'fx': _fx(fetch, session, prev, status),
        'macro': macro, 'macro_periods': periods, 'macro_board': board,
        'calendar': {'version': CAL.version(cal), 'today': today,
                     'event_day': CAL.event_day(cal, session), 'upcoming': CAL.upcoming(cal, session),
                     'coverage': CAL.coverage(cal, session)},
        'news_file': f'japan/data/news/daily/{session}.json',
        'facts': JF.build(session, prev, index, jgb, raw, curve),
    }
    try:
        bars = fetch.fx_bars('^N225')
    except Exception as exc:
        status['nikkei_intraday'] = _why(exc)
        bars = []
    snap['desk'] = desk.build(snap, prev_snap, bars)
    count = len(set(desk.BARS.values()).intersection(snap['desk']['facts']))
    status.setdefault('nikkei_intraday', 'ok' if count == len(desk.BARS) else f'{count} samples')
    _add_b(snap, root, session)
    _add_perf(snap, root, session, fetch)
    path = os.path.join(root, DAILY_DIR, 'candidate', f'{session}.json')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(snap, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    return snap


def reconcile(prev_published, later_closes):
    """발행된 어제 숫자 ↔ 나중에 채워진 일봉. 발행 스냅샷은 고치지 않는다 — 기록만 남긴다."""
    out = []
    s = prev_published.get('session')
    pairs = [('indices.nikkei', '^N225', (prev_published.get('indices') or {}).get('nikkei', {}).get('value'))]
    for row in prev_published.get('sectors') or []:
        pairs.append((f'sectors.{row["code"]}', f'{row["code"]}.T', row.get('value')))
    for field, ticker, published in pairs:
        later = next((v for d, v in later_closes.get(ticker) or [] if d == s), None)
        if not _finite(published) or not _finite(later):
            continue
        diff = abs(later / published - 1) * 100
        if diff == 0:
            continue
        out.append({'session': s, 'field': field, 'published': published, 'later': later,
                    'diff_pct': round(diff, 4), 'kind': 'rounding' if diff <= MISMATCH_PCT else 'mismatch'})
    return out


class Live:
    """실제 네트워크. Actions 에서만 쓴다."""

    def __init__(self, root='.'):
        self.ctx = WS.ssl_context()
        self.root = root
        self.calls = 0

    def nikkei_csv(self):
        return WS.http_get(PR.NIKKEI_CSV, self.ctx)

    def nikkei_weights(self):
        return WS.http_get(NIKKEI_WEIGHTS, self.ctx)

    def spark(self, codes):
        """해외판 야후 spark — 20종목씩 묶어 225 종목을 12번에(일본 야후는 종목마다 요청하면 81번째에 막혔다)."""
        import time
        from curl_cffi import requests as cr
        s = cr.Session(impersonate='chrome')
        out = []
        for i in range(0, len(codes), SPARK_BATCH):
            syms = ','.join(f'{c}.T' for c in codes[i:i + SPARK_BATCH])
            r = s.get(f'{SPARK}?symbols={syms}&range={SPARK_RANGE}&interval=1d', timeout=30)
            r.raise_for_status()
            out.append(r.json())
            time.sleep(1)
        return out

    def chart(self, codes):
        """spark 가 빠뜨린 종목만 v8 chart 로 하나씩 — 결과를 spark 응답 한 묶음 모양으로 감싼다(meta·timestamp·close 같은 꼴)."""
        import time
        from curl_cffi import requests as cr
        s = cr.Session(impersonate='chrome')
        out = []
        for c in codes:
            try:
                r = s.get(f'{CHART}/{c}.T?range={SPARK_RANGE}&interval=1d', timeout=30)
                r.raise_for_status()
                out.append({'spark': {'result': [{'symbol': f'{c}.T', 'response': r.json()['chart']['result']}]}})
            except Exception:
                pass                # 못 받은 종목은 spark 응답이 남아 「종가 없음」 사유로 실패한다
            time.sleep(1)
        return out

    def kabutore_t17(self):
        """kabutore 업종지수 페이지(≈2 MB, TOPIX-17 종가 시계열 내장) — 기준 시점 값만 쓴다(`daily_perf`)."""
        return WS.http_get(PF.KT_URL, self.ctx, timeout=30)

    def jpx_listing(self):
        return WS.http_get(JPX_LISTING, self.ctx, timeout=60)

    def quote(self, ticker):
        import yfinance as yf
        t = yf.Ticker(ticker)
        last = t.fast_info['lastPrice']
        bars = t.history(period='1d', interval='5m')
        bar_date = bars.index[-1].tz_convert('Asia/Tokyo').date().isoformat() if len(bars) else None
        return {'last': float(last) if last is not None else None, 'bar_date': bar_date}

    def daily_closes(self, ticker):
        return WS.fetch_closes(ticker, period='1mo')

    def splits(self, ticker):
        import yfinance as yf
        s = yf.Ticker(ticker).splits
        return [[i.date().isoformat(), float(v)] for i, v in s.items()] if s is not None else []

    def fx_bars(self, ticker):
        import yfinance as yf
        h = yf.Ticker(ticker).history(period='5d', interval='5m')
        return [(i.isoformat(), float(v)) for i, v in h['Close'].items()]

    def jgb_rows(self):
        return WS.fetch_jgb(self.ctx, keep=40)

    def jpx(self, url, timeout=INDEX_REQUEST_SEC):
        """(status, headers, bytes) — 404 도 예외가 아니라 응답으로 돌려준다(슬롯 표가 뺀다)."""
        import urllib.error
        import urllib.request
        req = urllib.request.Request(url, headers={'User-Agent': WS.UA})
        try:
            with urllib.request.urlopen(req, context=self.ctx, timeout=timeout) as r:
                return r.status, dict(r.headers.items()), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers.items()) if e.headers else {}, b''

    def naver_topix_basic(self, timeout=INDEX_REQUEST_SEC):
        return WS.http_get(f'{NAVER_TOPIX}/index/.TOPX/basic', self.ctx, timeout=timeout)

    def naver_topix_day(self, session, prev, timeout=INDEX_REQUEST_SEC):
        start = (datetime.fromisoformat(prev) - timedelta(days=10)).strftime('%Y%m%d0000')
        end = (datetime.fromisoformat(session) + timedelta(days=1)).strftime('%Y%m%d0000')
        return WS.http_get(f'{NAVER_TOPIX}/chart/foreign/index/.TOPX/day?startDateTime={start}&endDateTime={end}',
                           self.ctx, timeout=timeout)

    def naver_bonds(self):
        """만기별 `marketIndex/prices` 응답. `pageSize` 는 10 미만을 거부한다(`too_small`)."""
        out = {}
        for tenor, code in RT.NAVER_CODES.items():
            url = f'{NAVER_PRICES}?category=bond&reutersCode={quote(code, safe="")}&page=1&pageSize=10'
            try:
                out[tenor] = json.loads(WS.http_get(url, self.ctx))
            except Exception as e:
                if tenor in RT.CORE:
                    raise           # CORE 는 전부-아니면-전무 — 호출부가 MOF 로 내린다
                out[tenor] = {'error': _why(e)}   # 20·40년만 그 만기의 사유로(블록은 내리지 않는다)
        return out

    def _boj_get(self, path):
        self.calls += 1
        if self.calls > 10:
            raise RuntimeError('BOJ API 호출 상한(실행당 10회) 초과')
        return json.loads(WS.http_get(f'{BOJ_API}/{path}', self.ctx))

    def boj(self, db, code):
        # 25개월 — 표의 전년비 여섯 달(최근 3 + 그 앞 3)과 그 1년 전 값까지(2026-12-04, 전 430일)
        now = datetime.now(timezone.utc)
        y, m = divmod(now.year * 12 + now.month - 1 - 25, 12)
        # 분기 DB(단칸 `CO`)는 시작일도 분기 꼴 YYYY0Q 다 — 월(202411)을 주면 400(12/04 실측)
        start = f'{y}{m // 3 + 1:02d}' if db == 'CO' else f'{y}{m + 1:02d}'
        return self._boj_get(f'getDataCode?format=json&lang=en&db={db}&code={code}&startDate={start}')

    def estat(self, stat_inf_id, file_kind):
        """e-Stat 키 없는 파일 받기 → (content-disposition 파일 이름, 바이트). 요청 사이 1초(2026-12-04)."""
        import time
        import urllib.request
        from email.message import Message
        wait = getattr(self, '_estat_at', 0) + ESTAT_GAP_SEC - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(f'{ESTAT_FILE}?statInfId={stat_inf_id}&fileKind={file_kind}',
                                     headers={'User-Agent': WS.UA})
        try:
            with urllib.request.urlopen(req, context=self.ctx, timeout=ESTAT_REQUEST_SEC) as r:
                msg = Message()
                msg['content-disposition'] = r.headers.get('content-disposition') or ''
                return msg.get_filename(), r.read()
        finally:
            self._estat_at = time.monotonic()

    def boj_codes(self):
        """시리즈 코드는 이름으로 찾되 7일 동안 캐시한다 — 메타데이터는 DB 하나에 수만 행이다."""
        path = os.path.join(self.root, BOJ_SERIES_CACHE)
        if os.path.exists(path):
            with open(path, encoding='utf-8') as fh:
                cache = json.load(fh)
            age = datetime.now(timezone.utc) - datetime.fromisoformat(cache['resolved_at'])
            if age < timedelta(days=7) and set(cache['codes']) == set(MAC.SERIES):
                return {k: tuple(v) for k, v in cache['codes'].items()}
        codes = {}
        for key, spec in MAC.SERIES.items():
            meta = self._boj_get(f'getMetadata?format=json&lang=en&db={spec["db"]}')
            code = MAC.resolve_latest_base(meta, spec['pattern'])
            if code:
                codes[key] = (spec['db'], code)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'resolved_at': datetime.now(timezone.utc).isoformat(), 'codes': codes}, fh,
                      ensure_ascii=False, indent=1)
        return codes


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--session', required=True)
    ap.add_argument('--prev', required=True)
    ap.add_argument('--root', default='.')
    ap.add_argument('--scheduled-at', default=None)
    args = ap.parse_args(argv)
    try:
        snap = collect(args.session, args.prev, Live(args.root), datetime.now(timezone.utc),
                       root=args.root, scheduled_at=args.scheduled_at)
    except AlreadyPublished as e:
        print(e)
        return 0
    bad = {k: v for k, v in snap['fetch_status'].items() if v != 'ok'}
    print(f'{args.session} complete={snap["complete"]} 닛케이={snap["indices"]["nikkei"]["value"]} '
          f'실패 {len(bad)}건')
    for k, v in bad.items():
        print(f'  {k}: {v}', file=sys.stderr)
    prev = os.path.join(args.root, DAILY_DIR, f'{args.prev}.json')
    if os.path.exists(prev):
        with open(prev, encoding='utf-8') as fh:
            pub = json.load(fh)
        later = {'^N225': [[args.prev, PR.nikkei_official(Live(args.root).nikkei_csv(), args.prev)]]}
        for row in pub.get('sectors') or []:
            try:
                later[f'{row["code"]}.T'] = WS.fetch_closes(f'{row["code"]}.T', period='1mo')
            except Exception:
                pass
        checks = reconcile(pub, later)
        if checks:
            with open(os.path.join(args.root, DAILY_DIR, 'checks.jsonl'), 'a', encoding='utf-8') as fh:
                for c in checks:
                    fh.write(json.dumps(c, ensure_ascii=False) + '\n')
    return 0 if snap['complete'] else 1


if __name__ == '__main__':
    sys.exit(main())

"""일본 일간 ① — 닛케이 225 를 움직인 업종·종목 (2026-12-02).

사용자(12/02): 「전체 시장을 먼저 정리하고, 그날 시장 움직임에 가장 큰 영향을 준 섹터, 종목 순서로」.

닛케이 = Σ p·f / D. 직전 세션 종가 기준 비중 w(공식 CSV, 날짜 = prev)와 그날 등락률 r 로
    기여_i = I_prev · w_i · r_i,   Σ 기여 = I − I_prev   (제수·환산계수가 그대로인 날 정확히)
12/1 실측 Σ = 285.10 = 공식, 11/30 1359.64 = 공식. **전부 아니면 없음**: 비중 날짜 ≠ prev, 225 중 하나라도
15:30 종가·prev 일봉이 없음, |Σ − 공식 등락| > 0.5엔 → `ok: False` 와 사유(발행은 막지 않고 43종목 표본으로 돌아간다).

종가는 해외판 야후 spark 묶음 응답 — `meta.regularMarketPrice` 가 세션 15:30 JST 에 찍힌 것만(마감 경매가).
세션 일봉은 다음 날 새벽에도 null 이었고(12/02 실측), 5분봉은 15:25 에서 끝나 합계가 314.70 으로 틀렸다.
업종은 TOPIX-17(지금 글의 업종 표와 같은 분류) — JPX 상장 종목 목록의 17업종 코드.
Pure — 네트워크 없음. 설계·검토: plans/2026-12-02-일본-일간-기여도.md
"""
import csv
import io
import re
import zipfile
from datetime import datetime, timedelta, timezone

from common import movers as CM
from japan import daily_index as IX
from japan import daily_names as NM

JST = timezone(timedelta(hours=9))
CLOSE_HHMM = '15:30'
TOLERANCE_YEN = 0.5
TOP_N = 2              # 방향마다 기여 상·하위
BIG_SHARE = 0.10       # |기여| ≥ |등락| × 이 비율이면 묶음 후보에 더한다
MAX_STOCKS = 6
TABLE_SECTORS = 3
TABLE_STOCKS = 5
UNIVERSE_NAME = '닛케이 225'
WEIGHT_HEADER = ['日付', 'コード', '社名', '業種', 'セクター', 'ウエート']


# ── 원천 읽기 ──────────────────────────────────────────────────────────

def parse_weights(raw):
    """CP932 바이트(또는 글자) → {'date': 'YYYY-MM-DD', 'rows': [{code, name_ja, weight}]}.
    머리줄이 다르거나 날짜가 섞이면 ValueError — 꼬리의 저작권 줄(ウエート 없음)은 건너뛴다."""
    text = raw.decode('cp932') if isinstance(raw, (bytes, bytearray)) else raw
    rd = csv.reader(io.StringIO(text))
    header = next(rd, None)
    if header != WEIGHT_HEADER:
        raise ValueError(f'비중 CSV 머리줄이 다르다: {header}')
    rows, dates = [], set()
    for rec in rd:
        if len(rec) < 6 or not rec[5].strip():
            continue
        m = re.fullmatch(r'(\d+(?:\.\d+)?)%', rec[5].strip())
        if not m:
            raise ValueError(f'비중 값을 읽지 못했다: {rec}')
        dates.add(rec[0].strip())
        rows.append({'code': rec[1].strip(), 'name_ja': rec[2].strip(), 'weight': float(m.group(1)) / 100})
    if len(dates) != 1:
        raise ValueError(f'비중 CSV 의 날짜가 하나가 아니다: {sorted(dates)}')
    return {'date': dates.pop().replace('/', '-'), 'rows': rows}


def _jst(ts):
    return datetime.fromtimestamp(ts, JST)


def parse_spark(responses, session, prev):
    """spark 응답 목록 → ({code: (prev_close, close)}, {code: 사유}).
    close = `regularMarketPrice` 이고 `regularMarketTime` 이 `session` 15:30 JST 일 때만.
    prev_close = 날짜(JST)가 정확히 `prev` 인 일봉 종가."""
    got, bad = {}, {}
    for resp in responses or []:
        for it in ((resp or {}).get('spark') or {}).get('result') or []:
            sym = it.get('symbol') or ''
            code = sym[:-2] if sym.endswith('.T') else sym
            try:
                r = it['response'][0]
                meta = r['meta']
                t = _jst(meta['regularMarketTime'])
                close = meta.get('regularMarketPrice')
                days = {_jst(a).strftime('%Y-%m-%d'): b
                        for a, b in zip(r.get('timestamp') or [], r['indicators']['quote'][0]['close'])}
            except (KeyError, IndexError, TypeError) as e:
                bad[code] = f'응답 모양이 다르다({type(e).__name__})'
                continue
            if t.strftime('%Y-%m-%d') != session or t.strftime('%H:%M') != CLOSE_HHMM:
                bad[code] = f'마감가 시각이 {t.strftime("%Y-%m-%d %H:%M")} — 세션 {session} {CLOSE_HHMM} 이 아니다'
            elif not isinstance(close, (int, float)) or close <= 0:
                bad[code] = '마감가가 없다'
            elif not isinstance(days.get(prev), (int, float)) or days[prev] <= 0:
                bad[code] = f'직전 세션 {prev} 일봉이 없다'
            else:
                got[code] = (float(days[prev]), float(close))
    return got, bad


def base_closes(responses, day):
    """spark 응답 목록 → ({code: 비중 날짜 `day` 의 일봉 종가}, {code: 사유}). 비중 굴리기의 분모(설계 ① 고침, 12/03)."""
    got, bad = {}, {}
    for resp in responses or []:
        for it in ((resp or {}).get('spark') or {}).get('result') or []:
            sym = it.get('symbol') or ''
            code = sym[:-2] if sym.endswith('.T') else sym
            try:
                r = it['response'][0]
                days = {_jst(a).strftime('%Y-%m-%d'): b
                        for a, b in zip(r.get('timestamp') or [], r['indicators']['quote'][0]['close'])}
            except (KeyError, IndexError, TypeError) as e:
                bad[code] = f'응답 모양이 다르다({type(e).__name__})'
                continue
            v = days.get(day)
            if isinstance(v, (int, float)) and v > 0:
                got[code] = float(v)
            else:
                bad[code] = f'비중 날짜 {day} 일봉이 없다'
    return got, bad


def _col(ref):
    return re.match(r'[A-Z]+', ref).group(0)


def parse_jpx_listing(raw):
    """JPX 상장 종목 목록 xlsx 바이트 → {'as_of': 'YYYY-MM-DD', 'codes': {code: 17업종 번호 1..17}}.
    openpyxl 없이 읽는다(수집 잡에 없다). 셀은 열 글자로 맞춘다 — 빈 셀은 XML 에서 빠진다."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    ss = [re.sub(r'<[^>]+>', '', s) for s in
          re.findall(r'<si>(.*?)</si>', z.read('xl/sharedStrings.xml').decode('utf-8'), re.S)]
    sheet = z.read('xl/worksheets/sheet1.xml').decode('utf-8')

    def cells(row):
        out = {}
        for c in re.finditer(r'<c r="([A-Z]+\d+)"([^>]*?)(?:/>|>(.*?)</c>)', row, re.S):
            v = re.search(r'<v>(.*?)</v>', c.group(3) or '')
            if v:
                out[_col(c.group(1))] = ss[int(v.group(1))] if 't="s"' in c.group(2) else v.group(1)
        return out

    rows = [cells(r) for r in re.findall(r'<row\b[^>]*>(.*?)</row>', sheet, re.S)]
    if not rows:
        raise ValueError('JPX 목록에 행이 없다')
    col = {v: k for k, v in rows[0].items()}
    for need in ('日付', 'コード', '17業種コード'):
        if need not in col:
            raise ValueError(f'JPX 목록에 {need} 열이 없다')
    codes, dates = {}, set()
    for r in rows[1:]:
        code, s17 = r.get(col['コード']), r.get(col['17業種コード'])
        if code and s17 and s17.strip().isdigit() and 1 <= int(s17) <= 17:
            codes[code.strip()] = int(s17)
            dates.add(r.get(col['日付']))
    if len(dates) != 1:
        raise ValueError(f'JPX 목록 날짜가 하나가 아니다: {sorted(d for d in dates if d)[:3]}')
    d = dates.pop()
    return {'as_of': f'{d[:4]}-{d[4:6]}-{d[6:8]}', 'codes': codes}


def sector_name(n):
    """17업종 번호(1..17, JPX 순서 = `daily_index.SECTORS` 순서) → 한국어 이름."""
    return IX.SECTORS[n - 1][1]


# ── 계산 ───────────────────────────────────────────────────────────────

def fail(why, **extra):
    return dict({'ok': False, 'why': why}, **extra)


def build(session, prev, weights, prices, nikkei, sectors17, base=None):
    """weights = parse_weights 결과, prices = parse_spark 의 (got, bad), nikkei = 스냅샷 `indices.nikkei`,
    sectors17 = {code: 1..17}. → 스냅샷 `contrib`.

    비중 날짜 m 이 prev 보다 이르면(12/02 실측: 공식 CSV 는 월말 기준으로 12/1 에 한 번 올라오고 12/3 까지 그대로)
    `base` = {'index': 날짜 m 의 닛케이 공식 종가, 'closes': (base_closes 결과)} 로 굴린다. 가격가중이라
    f_i / D = w_i(m) · I(m) / p_i(m) 이고 기여_i = (p_i − p_i,prev) · f_i / D. m = prev 이면 지금 식과 같다.
    m 과 그날 사이에 환산계수·제수·구성이 바뀌면 합계 검사(±0.5엔)가 걸러 낸다."""
    if not (nikkei or {}).get('ok') or not (nikkei.get('denom') or {}).get('value'):
        return fail('닛케이 공식 종가·직전 세션 분모가 없다')
    if (nikkei['denom'].get('date')) != prev:
        return fail(f'닛케이 분모 날짜 {nikkei["denom"].get("date")} ≠ 직전 세션 {prev}')
    if weights is None:
        return fail('비중 CSV 를 읽지 못했다')
    rolled = weights['date'] != prev
    if rolled and not (weights['date'] < prev and base):
        return fail(f'비중 CSV 날짜 {weights["date"]} ≠ 직전 세션 {prev}', weights_date=weights['date'])
    if rolled and not ((base or {}).get('index') or 0) > 0:
        return fail(f'비중 날짜 {weights["date"]} 의 닛케이 공식 종가가 없다', weights_date=weights['date'])
    got, bad = prices
    rows = weights['rows']
    missing = [r['code'] for r in rows if r['code'] not in got]
    if missing:
        why = '; '.join(f'{c} {bad.get(c, "응답에 없다")}' for c in missing[:3])
        return fail(f'225 종목 중 {len(missing)}종목 종가 없음 — {why}', weights_date=weights['date'])
    nosec = [r['code'] for r in rows if r['code'] not in sectors17]
    if nosec:
        return fail(f'업종을 모르는 종목 {len(nosec)}개 — {", ".join(nosec[:5])}', weights_date=weights['date'])
    if rolled:
        bgot, bbad = base['closes']
        nobase = [r['code'] for r in rows if r['code'] not in bgot]
        if nobase:
            why = '; '.join(f'{c} {bbad.get(c, "응답에 없다")}' for c in nobase[:3])
            return fail(f'비중 날짜 {weights["date"]} 종가 없음 {len(nobase)}종목 — {why}', weights_date=weights['date'])
    i_prev, i_now = nikkei['denom']['value'], nikkei['value']
    change = i_now - i_prev
    stocks = []
    for r in rows:
        p0, p1 = got[r['code']]
        rr = p1 / p0 - 1
        c = (r['weight'] * base['index'] * (p1 - p0) / bgot[r['code']]) if rolled else i_prev * r['weight'] * rr
        stocks.append({'code': r['code'], 'name_ja': r['name_ja'], 'name_ko': NM.name_ko(r['code']),
                       'sector17': sectors17[r['code']], 'close': p1, 'prev_close': p0,
                       'chg_pct': round(rr * 100, 2), 'contrib': c})
    total = sum(s['contrib'] for s in stocks)
    if abs(total - change) > TOLERANCE_YEN:
        return fail(f'기여 합계 {total:.2f}엔 ≠ 공식 등락 {change:.2f}엔(허용 {TOLERANCE_YEN}엔) — '
                    '제수·구성 변경일이거나 비중 파일이 어긋났다', weights_date=weights['date'])
    by = {}
    for s in stocks:
        b = by.setdefault(s['sector17'], {'sector17': s['sector17'], 'contrib': 0.0, 'n': 0})
        b['contrib'] += s['contrib']
        b['n'] += 1
    for s in stocks:
        s['contrib'] = round(s['contrib'], 4)
    sectors = sorted(by.values(), key=lambda b: -b['contrib'])
    for b in sectors:
        b['contrib'] = round(b['contrib'], 4)
    stocks.sort(key=lambda s: -s['contrib'])
    return {'ok': True, 'why': None, 'weights_date': weights['date'], 'weights_rolled': rolled,
            'index_prev': i_prev, 'index': i_now,
            'index_change': round(change, 2), 'sum': round(total, 2), 'stocks': stocks, 'sectors': sectors,
            'names_missing': [s['code'] for s in stocks if not s['name_ko']]}


def display_name(s):
    return s['name_ko'] or s['name_ja']


def _pick(stocks, change):
    """묶음 후보: 방향마다 기여 상·하위 TOP_N + |기여| ≥ |등락|·BIG_SHARE, 합쳐 |기여| 큰 순 MAX_STOCKS."""
    big = abs(change) * BIG_SHARE
    ups = [s for s in stocks if s['contrib'] > 0]
    downs = sorted((s for s in stocks if s['contrib'] < 0), key=lambda s: s['contrib'])
    pick = {}
    for side, reason in ((ups, CM.UP), (downs, CM.DOWN)):
        for i, s in enumerate(side):
            if i < TOP_N or abs(s['contrib']) >= big:
                pick[s['code']] = (s, reason)
    return sorted(pick.values(), key=lambda x: -abs(x[0]['contrib']))[:MAX_STOCKS]


def movers(session, contrib):
    """`contrib.ok` 인 날의 스냅샷 `movers` — `common.movers` 묶음 모양 + 멤버마다 `code`·`contrib`."""
    picked = _pick(contrib['stocks'], contrib['index_change'])
    cands = [{'name': display_name(s), 'change_pct': s['chg_pct'], 'close': s['close'], 'value': 0,
              'industry': sector_name(s['sector17']), 'reasons': [reason], 'score': s['contrib']}
             for s, reason in picked]
    by_name = {display_name(s): s for s, _ in picked}
    groups = CM.group_movers(cands, CM.MAX_GROUPS)
    for g in groups:
        for m in g['members']:
            m.pop('value', None)
            s = by_name[m['name']]
            m['code'] = s['code']
            m['contrib'] = round(s['contrib'], 2)
    return {'report_date': session, 'universe': UNIVERSE_NAME, 'threshold_pct': None,
            'basis': 'contrib', 'groups': groups}


def is_on(d):
    """기여도 날 — 작성자 지시문·게이트·조립이 같은 정의를 쓴다."""
    return bool(((d or {}).get('contrib') or {}).get('ok') is True)

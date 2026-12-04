"""일본 일간 매크로 지표 표 — 발표가 없는 날에도 매일 싣는 10줄 (2026-12-04, 보강 ④ 1차).

줄마다 값의 뜻이 정해져 있다: CPI·기업물가·서비스가격·M2·본원통화는 전년비 %, 실업률은 계절조정 %, 광공업생산은
계절조정 지수의 전월비 %, 단칸은 대기업 제조업 업황 DI. 수준값(본원통화 1억 엔 등)은 찍지 않는다.

- CPI 전년비는 총무성 공식 전년비 파일만 쓴다 — 지수에서 나눠 계산하면 공식과 다르다(12/04 실측: 도쿄 근원 11월
  계산 2.8 vs 공식 2.9).
- 기대 기간 검사(드러내는 장치): 그 계열의 일정표 행 중 오늘 이전(오늘 포함) 가장 최근 행의 `period` 가 기대 기간이다.
  원천이 그보다 새로우면 failed, 오래됐으면 기대 행이 오늘이면 pending(옛 값을 「오늘 발표분 미반영」 으로),
  오늘 이전이면 failed. 확인 창 밖이거나 창 안에 오늘 이전 행이 없으면 검사 없이 원천 최신값(발표일 「—」).
- 작성자가 묶는 `macro.<i>` 는 표 줄에서 펼친다(`board_items`) — released 만 숫자가 있고 yoy 는 없다.

순수 — 네트워크 없음. 원천 바이트를 받아 [[기간, 값], ...] 으로 바꾼다.
"""
import csv
import io
import re
from decimal import ROUND_HALF_UP, Decimal

from common import xlsx_lite

# (id, 묶음, 이름, 일정표 계열, 단위) — 표 순서
ROWS = (
    ('cpi_core', '물가', '전국 CPI 근원(신선식품 제외)', 'cpi_national', '%'),
    ('cpi_corecore', '물가', '전국 CPI 근원근원(신선식품·에너지 제외)', 'cpi_national', '%'),
    ('tokyo_core', '물가', '도쿄 CPI 근원(신선식품 제외)', 'cpi_tokyo', '%'),
    ('cgpi', '물가', '기업물가', 'cgpi', '%'),
    ('sppi', '물가', '기업 서비스가격', 'sppi', '%'),
    ('unemp', '고용', '실업률', 'labour_force', '%'),
    ('iip', '생산', '광공업생산(전월 대비)', 'industrial_production', '%'),
    ('tankan', '기업 심리', '단칸 대기업 제조업 업황 DI', 'tankan', ''),
    ('m2', '돈', 'M2(평잔)', 'money_stock', '%'),
    ('base', '돈', '본원통화(평잔)', 'monetary_base', '%'),
)
IDS = tuple(r[0] for r in ROWS)
SPEC = {r[0]: {'group': r[1], 'name_ko': r[2], 'cov': r[3], 'unit': r[4]} for r in ROWS}
# 일정표 행 하나 → 표 줄(전국 CPI 는 근원·근원근원 둘)
EXPAND = {}
for _id, _g, _n, _cov, _u in ROWS:
    EXPAND.setdefault(_cov, []).append(_id)
EXPAND = {k: tuple(v) for k, v in EXPAND.items()}

# e-Stat 키 없는 파일 받기 — (statInfId, fileKind, 기대 파일 이름)
ESTAT = {
    'cpi_national': ('000040482953', 1, 'zmy2025s.csv'),
    'cpi_tokyo': ('000040482975', 1, 'tmy2025s.csv'),
    'labour_force': ('000031831358', 0, 'lt01-a10.xlsx'),
    'industrial_production': ('000040172363', 0, 'b2020_gsm1j.xlsx'),
}
TANKAN = ('CO', 'TK99F1000601GCQ01000')
CPI_COLS = {'core': '生鮮食品を除く総合', 'corecore': '生鮮食品及びエネルギーを除く総合'}


def r1(x):
    return float(Decimal(repr(x)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP))


def _num(s):
    s = (s or '').strip()
    if not s or s in ('-', '…', '***', '*'):
        return None
    try:
        return float(s)
    except ValueError:
        return None


# ── 원천 파서 ─────────────────────────────────────────────────────────

def cpi_yoy_csv(raw):
    """총무성 CPI 전년비 CSV(cp932) → {'core': pts, 'corecore': pts}. 머리 열 이름이 없으면 ValueError."""
    rows = list(csv.reader(io.StringIO(raw.decode('cp932'))))
    head = rows[0] if rows else []
    idx = {}
    for k, name in CPI_COLS.items():
        if name not in head:
            raise ValueError(f'머리 열 「{name}」 이 없다')
        idx[k] = head.index(name)
    out = {k: [] for k in CPI_COLS}
    for r in rows[1:]:
        if not r or not re.fullmatch(r'\d{6}', r[0].strip()):
            continue
        p = f'{r[0][:4]}-{r[0][4:6]}'
        for k, i in idx.items():
            v = _num(r[i]) if i < len(r) else None
            if v is not None:
                out[k].append([p, v])
    return out


_ERA = {'昭和': 1925, '平成': 1988, '令和': 2018}


def _era_year(s):
    m = re.match(r'\s*(昭和|平成|令和)\s*(\d+|元)年', s or '')
    if not m:
        return None
    return _ERA[m.group(1)] + (1 if m.group(2) == '元' else int(m.group(2)))


def unemp_xlsx(raw):
    """노동력조사 장기 시계열(lt01-a10.xlsx) → 실업률 계절조정 男女計 [[YYYY-MM, %]]."""
    sheets = xlsx_lite.read(raw)
    if '季節調整値' not in sheets:
        raise ValueError('시트 「季節調整値」 가 없다')
    rows = sheets['季節調整値']
    col = None
    for r in rows[:12]:
        if '完全失業率（％）' in r:
            col = r.index('完全失業率（％）')
            break
    if col is None:
        raise ValueError('머리 열 「完全失業率（％）」 이 없다')
    out, year = [], None
    for r in rows:
        m = re.fullmatch(r'(\d{1,2})月', (r[1] if len(r) > 1 else '').strip())
        if not m:
            continue
        mon = int(m.group(1))
        first = (r[0] or '').strip()
        if re.fullmatch(r'\d{4}', first):
            if year is not None and int(first) != year:
                raise ValueError(f'연도가 이어지지 않는다({year} → {first})')
            year = int(first)
        elif mon == 1:
            year = _era_year(first) or (year + 1 if year is not None else None)
        if year is None:
            continue
        v = _num(r[col]) if col < len(r) else None
        if v is not None:
            out.append([f'{year}-{mon:02d}', v])
    return out


def iip_xlsx(raw):
    """광공업생산 계절조정 지수(b2020_gsm1j.xlsx, 시트 生産, 鉱工業 행) → 전월비 [[YYYY-MM, %]]."""
    sheets = xlsx_lite.read(raw)
    if '生産' not in sheets:
        raise ValueError('시트 「生産」 이 없다')
    rows = sheets['生産']
    head = next((r for r in rows if r and r[0] == '品目番号'), None)
    line = next((r for r in rows if r and r[0] == '1000000000'), None)
    if head is None or line is None or (len(line) > 1 and line[1] != '鉱工業'):
        raise ValueError('머리 행 「品目番号」 또는 「1000000000 鉱工業」 행이 없다')
    level = []
    for i, h in enumerate(head):
        m = re.fullmatch(r'(?:p\s*)?(\d{4})(\d{2})', (h or '').strip())
        v = _num(line[i]) if m and i < len(line) else None
        if m and v is not None:
            level.append([f'{m.group(1)}-{m.group(2)}', v])
    return mom(level)


def _next_month(p):
    y, m = int(p[:4]), int(p[5:7])
    return f'{y + m // 12}-{m % 12 + 1:02d}'


def _year_ago(p):
    return f'{int(p[:4]) - 1}{p[4:]}'


def mom(level):
    out = []
    for (p0, v0), (p1, v1) in zip(level, level[1:]):
        if _next_month(p0) == p1 and v0:
            out.append([p1, r1((v1 / v0 - 1) * 100)])
    return out


def yoy(level):
    """BOJ 지수·평잔 수준 → 전년비 % (소수 1자리)."""
    by = dict((p, v) for p, v in level)
    out = []
    for p, v in level:
        base = by.get(_year_ago(p))
        if base:
            out.append([p, r1((v / base - 1) * 100)])
    return out


# ── 표 줄 ─────────────────────────────────────────────────────────────

def _window(cal, cov, session):
    w = next((c for c in (cal or {}).get('coverage') or [] if c.get('id') == cov), None)
    return bool(w) and (w.get('from') or '') <= session <= (w.get('through') or '')


def _rows_of(cal, cov):
    return [e for e in (cal or {}).get('events') or []
            if e.get('cov') == cov and e.get('kind') == 'release' and e.get('period') and e.get('date')]


def expected(cal, cov, session):
    """기대 최신 행 — 확인 창 안에서 오늘 이전(오늘 포함) 가장 최근 발표 행. 없으면 None(검사 없음)."""
    if not _window(cal, cov, session):
        return None
    past = [e for e in _rows_of(cal, cov) if e['date'] <= session]
    return max(past, key=lambda e: e['date']) if past else None


def _avg(vals):
    return r1(sum(vals) / len(vals))


def _trend(pts):
    """최근 3기간 평균과 그 앞 3기간 평균 — 여섯 기간이 끊김 없이 이어질 때만."""
    if len(pts) < 6:
        return None, None
    six = pts[-6:]
    if any(_next_month(a[0]) != b[0] for a, b in zip(six, six[1:])):
        return None, None
    return _avg([v for _, v in six[:3]]), _avg([v for _, v in six[3:]])


def _shown(v, unit):
    return int(round(v)) if unit == '' else r1(v)


def board_row(rid, pts, cal, session, err=None):
    spec = SPEC[rid]
    row = {'id': rid, 'group': spec['group'], 'name_ko': spec['name_ko'], 'period': None, 'value': None,
           'prev_period': None, 'prev_value': None, 'avg_prior': None, 'avg_recent': None,
           'unit': spec['unit'], 'released_on': None, 'today': False, 'status': 'ok', 'why': None}
    if err:
        row.update(status='failed', why=err)
        return row
    pts = sorted((p for p in pts or [] if p and p[1] is not None), key=lambda p: p[0])
    if not pts:
        row.update(status='failed', why='원천에 값이 없다')
        return row
    latest = pts[-1][0]
    exp = expected(cal, spec['cov'], session)
    if exp:
        if latest > exp['period']:
            row.update(status='failed', why=f'원천 최신 기간 {latest} 이 일정표 기대 {exp["period"]} 보다 새롭다')
            return row
        if latest < exp['period']:
            if exp['date'] != session:
                row.update(status='failed', why=f'원천이 {latest} 에 멈췄다 — 일정표 기대 {exp["period"]}'
                                                f'({exp["date"]} 발표)')
                return row
            row.update(status='pending', why=f'오늘 발표분({exp["period"]}) 미반영')
    row['period'], row['value'] = latest, _shown(pts[-1][1], spec['unit'])
    if len(pts) > 1:
        row['prev_period'], row['prev_value'] = pts[-2][0], _shown(pts[-2][1], spec['unit'])
    if spec['unit'] == '%':
        row['avg_prior'], row['avg_recent'] = _trend(pts)
    hit = next((e for e in _rows_of(cal, spec['cov']) if e['period'] == latest and e['date'] <= session), None)
    if hit:
        row['released_on'] = hit['date']
        row['today'] = hit['date'] == session
    return row


def build_board(sources, errors, cal, session):
    """sources: {표 줄 id: pts}, errors: {표 줄 id: 사유} → 10줄."""
    return [board_row(rid, (sources or {}).get(rid), cal, session, (errors or {}).get(rid)) for rid in IDS]


def has_board(d):
    return isinstance((d or {}).get('macro_board'), list) and bool(d['macro_board'])


def board_items(events_today, board, session):
    """그날 일정 행 → 작성자가 묶는 `macro.<i>`. 표 줄이 있는 계열은 줄마다 하나씩 펼친다.

    released 만 숫자가 있다(표에 찍힌 자릿수 그대로, yoy 없음). pending·fetch_failed 는 숫자 필드가 모두 None.
    """
    rows = {r['id']: r for r in board or []}
    out = []
    for e in events_today or []:
        if e.get('kind') != 'release':
            continue
        ids = EXPAND.get(e.get('series')) or ()
        base = {'name_ko': e.get('name_ko'), 'series': e.get('series'), 'status': 'event', 'period': None,
                'value': None, 'prev_period': None, 'prev_value': None, 'yoy': None,
                'released': None, 'unit': None, 'source': e.get('source')}
        if not ids:
            out.append(base)
            continue
        for rid in ids:
            r = rows.get(rid) or {}
            it = dict(base, name_ko=SPEC[rid]['name_ko'], board_id=rid)
            if r.get('status') == 'failed' or not r:
                it['status'] = 'fetch_failed'
            elif r.get('status') == 'ok' and e.get('period') and r.get('period') == e['period']:
                it.update(status='released', period=r['period'], value=r['value'],
                          prev_period=r['prev_period'], prev_value=r['prev_value'], released=session,
                          unit=r['unit'])
            else:
                it['status'] = 'pending'
            out.append(it)
    return out

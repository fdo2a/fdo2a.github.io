"""Build US writer notes from a pinned, unpublished collection. Never score a hypothesis."""
from datetime import date, datetime, time
from hashlib import sha256
import json
import re
import sys

from scripts.fund.calendar import load, us_sessions
from scripts.us.research_review import compare, ET, MARKET

NVDA_ID = 'us-2026-12-14-nvidia-guarantor-financing-risk'
NVDA = ['memory/Nvidia']
MU = ['memory/Micron']
TECH = ['sectors/Technology']
DISK = ['memory/Seagate', 'memory/Western Digital']
POWER = ['ai_infra/GE Vernova', 'ai_infra/Vertiv']
OPTICS = ['ai_infra/Marvell', 'ai_infra/Coherent', 'ai_infra/Lumentum']
SUPPLIERS = MU + DISK + POWER + OPTICS
ASSETS = MARKET + TECH + NVDA + SUPPLIERS
LABELS = dict(zip(ASSETS, ['S&P 500', '기술 업종', '엔비디아', '마이크론', '시게이트',
                           '웨스턴디지털', 'GE 버노바', '버티브', '마벨', '코히런트', '루멘텀']))
# Supplemental comparisons only. The original tests and their decision rules remain in the ledger.
LEGACY = {
    NVDA_ID: [('2026-12-14', NVDA, TECH), ('2026-12-14', NVDA, SUPPLIERS)],
    'us-2026-12-11-ai-buildout-vs-chips-split': [('2026-12-11', POWER, OPTICS)],
    'us-2026-12-15-micron-print-vs-memory-peak': [('2026-12-17', MU, DISK)],
}
GUIDE = """시장 판단 및 전략에서 당일 판단에 영향을 준 차이를 설명한다. 시장가격·설문·보도된 견해를 구분한다.
시장 기대가 미상이면 시장 예상과 달랐다고 쓰지 않는다. 가격 방향과 원인의 근거를 따로 대조하고,
경쟁 설명과 구분되는 공시·발표 근거가 없으면 원인을 유보한다. 동시 사건, 사전 유보 조건과 기한을 지킨다.
아래 비교는 종가 기준의 보조 분석이다. 기존 원장 판정을 바꾸지 않는다. 짧은 표본과 비교군 구성에 유의한다.
확인된 비교 방향과 추정의 한계를 관련 문단에 녹인다. 내부 계산 수치를 그대로 옮기지 않고 기존 출처 검사를 지킨다.
검토자는 근거 없는 인과 주장과 중간 결과를 최종 판정으로 쓴 문장을 바로잡는다."""


def _day(stamp):
    return datetime.fromisoformat(stamp).astimezone(ET).date().isoformat()


def active(h, day):
    # Compare only full sessions. An intraday trigger is not a close-to-close experiment.
    start = datetime.fromisoformat(h['test_start_at']).astimezone(ET)
    if start.time() > time(9, 30):
        return False
    close = datetime.combine(date.fromisoformat(day), time(16), ET)
    return (h['prospective'] and h['report_date'] < day
            and start <= close <= datetime.fromisoformat(h['deadline']))


def cases(tree, h):
    if h['id'] in LEGACY:
        items = [dict(start=s, target=t, peer=p) for s,t,p in LEGACY[h['id']]]
    else:
        source = next((s for s in h['sources'] if s['id']=='us_comparison_v1'), None)
        if not source:
            return []
        name = source['sha256']
        if not re.fullmatch('[0-9a-f]{64}', name):
            raise ValueError('invalid source')
        path = tree.resolve()/'research/us/evidence'/name
        if path.resolve() != path.absolute() or path.stat().st_size > 2048:
            raise ValueError('invalid comparison file')
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != name:
            raise ValueError('mismatched comparison evidence')
        items = [json.loads(raw)]
    for item in items:
        if not isinstance(item, dict) or set(item) != {'start','target','peer'}:
            raise ValueError('unexpected comparison fields')
        start = item['start']
        if (date.fromisoformat(start).isoformat() != start or start < h['report_date']
                or start >= _day(h['test_start_at'])):
            raise ValueError('invalid baseline')
        for group in ('target', 'peer'):
            names = item[group]
            if (not isinstance(names, list) or not 1 <= len(names) <= len(ASSETS)
                    or any(k not in LABELS for k in names)):
                raise ValueError('unknown comparison basket')
    return items


def _verified_dates(row, day, proof):
    # Only legacy levels that match the dated, complete archived collection.
    if day not in proof:
        return {}
    values = {}
    for key in ASSETS:
        group, name = key.split('/', 1)
        values[key] = (row.get(group) or {}).get(name)
    raw = json.dumps([day, values], sort_keys=True).encode()
    if sha256(raw).hexdigest() != proof[day][1]:
        return {}
    dates = {}
    for key in ASSETS:
        group, name = key.split('/', 1)
        dates.setdefault(group, {})[name] = day
    return dates


def prices(tree, day):
    data = tree/'data'
    market = json.loads((data/'market_data.json').read_bytes())
    if market['report_date'] != day or market['complete'] is not True:
        raise ValueError('wrong collection')
    try:
        proof = json.loads((tree/'config/us_research_close_proof.json').read_bytes())
    except (OSError, ValueError):
        print('US comparison: no legacy price proofs', file=sys.stderr)
        proof = {}
    rows = {}
    for row in map(json.loads, (data/'history/market.jsonl').read_text().splitlines()):
        session = row['report_date']
        if session > day:
            continue
        if session in rows:
            raise ValueError('duplicate market session')
        if 'dates' not in row:
            row['dates'] = _verified_dates(row, session, proof)
        rows[session] = row
    today = rows[day]
    for key in ASSETS:
        group, name = key.split('/',1)
        quote = (market.get(group) or {}).get(name) or {}
        levels = today.get(group) or {}
        if quote.get('date') != day or quote.get('last') != levels.get(name):
            levels.pop(name, None)
    return rows


def _label(keys):
    if keys == SUPPLIERS:
        return '엔비디아 제외 공급망 8종목'
    if keys == POWER:
        return '전력설비 2종목'
    if keys == OPTICS:
        return '광학·네트워킹 3종목'
    return '·'.join(LABELS[k] for k in keys)


def _direction(value):
    return '우위' if value > 0 else '열위' if value < 0 else '동일'


def describe(case, result):
    if 'error' in result or 'peer_error' in result:
        raise ValueError('unconfirmed closing prices')
    target, peer = _label(case['target']), _label(case['peer'])
    lines = [f"{case['start']}~{case['end']} 미국 종가, 복수 종목은 동일가중. {target}의 수익률은 "
             f"S&P 500 대비 {_direction(result['market_gap_pp'])}, "
             f"{peer} 대비 {_direction(result['peer_gap_pp'])}."]
    if case['peer'] == TECH:
        lines.append('기술 업종 ETF에 대상 종목이 포함될 수 있다.')
    for n, w in result['windows'].items():
        if 'without_largest_pp' in w and not w['undated_levels_days']:
            lines.append(f"{n}거래일 시장 베타 조정 후 {_direction(w['adjusted_pp'])}, "
                         f"일간 등락률 절댓값이 가장 큰 날({w['removed_day']})을 추정에서 빼면 "
                         f"{_direction(w['without_largest_pp'])}.")
    if result['sign_sensitive']:
        lines.append('추정 방식에 따라 부호가 바뀌어 종목 고유 요인으로 단정하기 어렵다.')
    history = result['history']
    if 'mean_abs_pp' in history:
        lines.append(f"직전 60거래일을 같은 길이로 나눈 {history['n']}개 비중첩 구간 중 "
                     f"시장 대비 차이의 절댓값이 이번 이상인 구간은 {history['as_large_abs']}개다. "
                     '통계적 유의성을 뜻하지 않는다.')
    return ' '.join(lines)


def memo(tree, day):
    """The original pinned ledger predates today's reviews. Keep today's closing tests in scope."""
    rows = prices(tree, day)
    calendar = load(tree/'data/market_holidays.json')
    if not us_sessions(day, day, calendar):
        raise ValueError('uncovered session')
    records = list(map(json.loads, (tree/'research/us/ledger.jsonl').read_text().splitlines()))
    closed = {r['hypothesis_id'] for r in records if r['type']=='review'
              and r['status']=='closed' and r['report_date'] < day}
    lines = [GUIDE]
    for h in records:
        if h['type'] != 'hypothesis' or h['id'] in closed:
            continue
        try:
            if not active(h, day):
                continue
            studies = cases(tree, h)
        except (OSError, KeyError, TypeError, ValueError) as exc:
            print(f"US comparison {h['id']!r} omitted: invalid definition ({type(exc).__name__})",
                  file=sys.stderr)
            continue
        for item in studies:
            case = dict(item, end=day, estimate_through=h['report_date'])
            try:
                result = compare(rows, calendar, case)
                line = describe(case, result)
            except (ArithmeticError, KeyError, TypeError, ValueError):
                print(f"US comparison {h['id']!r} omitted: unavailable inputs", file=sys.stderr)
                continue
            if sum(map(len, lines)) + len(line) <= 6000:
                lines.append(line)
    return '\n'.join(lines)

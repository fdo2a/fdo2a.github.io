"""Private US research diagnostics. No scoring, ledger writes or publication dependencies."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from statistics import covariance, mean, variance
from zoneinfo import ZoneInfo

from scripts.fund.calendar import us_sessions

MARKET = ['indices/S&P 500']
WINDOWS = (20, 40, 60)
REASONS = {'missing', 'condition', 'neutral', 'confound', 'indistinct'}
ET = ZoneInfo('America/New_York')


def audit(records, through, reasons):
    """Cohort by US report date, not a reconstruction of knowledge at publication."""
    eligible = {r['id']: r['hash'] for r in records if r['type'] == 'review'
                and r['status'] == 'closed' and r['mechanism'] == 'undecidable'}
    for key, label in reasons.items():
        if (key not in eligible or not isinstance(label, dict)
                or label.get('hash') != eligible[key]
                or not isinstance(label.get('reason'), str) or label['reason'] not in REASONS
                or not isinstance(label.get('note'), str) or not label['note'].strip()):
            raise ValueError(f'invalid review annotation: {key}')
    hypotheses, closed = {}, []
    counts = {'prospective': Counter(), 'retrospective': Counter()}
    unresolved = Counter()
    for row in records:
        if row['report_date'] > through:
            continue
        if row['type'] == 'hypothesis':
            hypotheses[row['id']] = row
        if row['type'] != 'review' or row['status'] != 'closed':
            continue
        h = hypotheses.pop(row['hypothesis_id'], None)
        if h is None:
            raise ValueError(f"missing hypothesis or duplicate closure: {row['id']}")
        group = 'prospective' if h['prospective'] else 'retrospective'
        counts[group][row['direction'] + '/' + row['mechanism']] += 1
        entry = {k: row[k] for k in ('id', 'hash', 'hypothesis_id', 'report_date',
                                     'direction', 'mechanism')}
        entry.update(title=h['title'], cohort=group, expectation=h['expectation']['kind'])
        if row['mechanism'] == 'undecidable':
            label = reasons.get(row['id'])
            if label is not None:
                entry.update(reason=label['reason'], note=label['note'])
            unresolved[entry.get('reason', 'unclassified')] += 1
        closed.append(entry)
    return dict(closed=closed, open=list(hypotheses), counts=counts, reasons=unresolved,
                open_expectations={k: h['expectation']['kind'] for k, h in hypotheses.items()})


def _number(value):
    return type(value) in (int, float) and isfinite(value)


def _level(rows, day, key):
    group, name = key.split('/', 1)
    row = rows.get(day, {})
    if 'dates' in row and ((row['dates'] or {}).get(group) or {}).get(name) != day:
        raise ValueError(f'{day} {key}: missing or mismatched observation date')
    value = (row.get(group) or {}).get(name)
    if not _number(value) or value <= 0:
        raise ValueError(f'{day} {key}: missing or invalid close')
    return value


def _change(rows, keys, start, end):
    return mean(100 * (_level(rows, end, key) / _level(rows, start, key) - 1)
                for key in keys)


def _fit(series, stock, index):
    _, y, x = zip(*series)
    if variance(x) == 0:
        raise ValueError('constant benchmark')
    beta = covariance(y, x) / variance(x)
    return beta, stock - beta * index


def _window(rows, days, target, stock, index):
    daily = [(b, _change(rows, target, a, b), _change(rows, MARKET, a, b))
             for a, b in zip(days, days[1:])]
    beta, spread = _fit(daily, stock, index)
    largest = max(daily, key=lambda point: abs(point[1]))
    result = dict(start=days[0], end=days[-1], beta=beta, adjusted_pp=spread,
                  undated_levels_days=sum('dates' not in rows[d] for d in days),
                  removed_day=largest[0], removed_return_pct=largest[1])
    try:
        trimmed = [point for point in daily if point != largest]
        result['without_largest_beta'], result['without_largest_pp'] = _fit(trimmed, stock, index)
    except ValueError as exc:
        result['sensitivity_error'] = str(exc)
    return result


def _history(rows, days, target, horizon, observed):
    # Non-overlapping close-to-close blocks, working backwards from the baseline.
    gaps = []
    for end in range(len(days)-1, horizon-1, -horizon):
        a, b = days[end-horizon], days[end]
        gaps.append(_change(rows, target, a, b) - _change(rows, MARKET, a, b))
    result = dict(n=len(gaps), sessions=horizon)
    if len(gaps) >= 10:
        result.update(mean_abs_pp=mean(map(abs, gaps)),
                      as_large_abs=sum(abs(g) >= abs(observed) for g in gaps),
                      min_pp=min(gaps), max_pp=max(gaps))
    return result


def compare(rows, calendar, case):
    """Compare fixed baskets between two US closes. Never infer announcement effects."""
    start, end = case['start'], case['end']
    target, peer = case['target'], case['peer']
    if (not target or not peer or MARKET[0] in target
            or len(set(target + peer)) != len(target + peer)):
        raise ValueError('expected two nonempty disjoint baskets with unique names')
    if not calendar or start >= end:
        return dict(error='invalid calendar or period')
    days = us_sessions(calendar['valid_from'], end, calendar)
    if not days or days[-1] != end or start not in days:
        return dict(error='uncovered or non-session endpoint')
    cutoff = case.get('estimate_through', start)
    if cutoff > start or cutoff not in days:
        return dict(error='invalid pre-window cutoff')
    base = days.index(cutoff)
    period = days[days.index(start):]
    try:
        for day in period:
            for key in target + MARKET:
                _level(rows, day, key)
        stock = _change(rows, target, start, end)
        index = _change(rows, MARKET, start, end)
    except ValueError as exc:
        return dict(error=str(exc))
    result = dict(target_pct=stock, market_pct=index, market_gap_pp=stock-index,
                  sessions=len(period)-1, undated_period_days=sum('dates' not in rows[d] for d in period),
                  windows={})
    try:
        for day in period:
            for key in peer:
                _level(rows, day, key)
        result['peer_gap_pp'] = stock - _change(rows, peer, start, end)
    except ValueError as exc:
        result['peer_error'] = str(exc)
    estimates = []
    for n in WINDOWS:
        try:
            if base < n:
                raise ValueError('insufficient calendar coverage')
            window = _window(rows, days[base-n:base+1], target, stock, index)
            estimates.append(window['adjusted_pp'])
            if 'without_largest_pp' in window:
                estimates.append(window['without_largest_pp'])
        except ValueError as exc:
            window = dict(error=str(exc))
        result['windows'][str(n)] = window
    result['sign_sensitive'] = None
    if estimates and min(estimates) < 0 < max(estimates):
        result['sign_sensitive'] = True
    elif len(estimates) == len(WINDOWS)*2:
        result['sign_sensitive'] = False
    # Require every underlying daily observation even for multi-day blocks.
    result['history'] = dict(n=0, error='incomplete 60-session history')
    if 'beta' in result['windows']['60']:
        result['history'] = _history(rows, days[base-60:base+1], target, len(period)-1, stock-index)
    return result


def _instant(text):
    instant = datetime.fromisoformat(text)
    if instant.tzinfo is None:
        raise ValueError('explicit UTC offset required')
    return instant.astimezone(timezone.utc)


def event_changes(event, through):
    """Exact -5 to +5/+30 minute observations. No interpolation from daily OHLC."""
    at = _instant(event['at'])
    unit = event['unit']
    if unit not in ('yield_pct', 'price') or not all(event[k].strip() for k in ('source', 'quote_source')):
        raise ValueError('identify release, quote source and unit')
    quotes, seen = {}, set()
    for stamp, value in event['quotes'].items():
        t = _instant(stamp)
        if t in seen or not _number(value) or (unit == 'price' and value <= 0):
            raise ValueError('invalid or duplicate observation')
        seen.add(t)
        if t.astimezone(ET).date() <= date.fromisoformat(through):
            quotes[t] = value
    before = quotes.get(at - timedelta(minutes=5))
    result = dict(at=event['at'], unit='bp' if unit == 'yield_pct' else '%',
                  source=event['source'], quote_source=event['quote_source'])
    for minutes in (5, 30):
        after = quotes.get(at + timedelta(minutes=minutes))
        change = None
        if before is not None and after is not None:
            change = 100 * (after-before if unit == 'yield_pct' else after/before-1)
        result[f'plus{minutes}'] = change
    result['state'] = ('waiting' if at.astimezone(ET).date() > date.fromisoformat(through)
                       else 'missing' if None in (result['plus5'], result['plus30'])
                       else 'observed')
    return result

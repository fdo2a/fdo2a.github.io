"""Frozen Nikkei participation, reversal and intraday evidence for both editions."""
from datetime import datetime, timedelta, timezone
import math

JST = timezone(timedelta(hours=9))
BARS = {'09:00': 'am_first', '11:25': 'am_last', '12:30': 'pm_first', '15:00': 'pm_late'}
UNITS = {'issues': ('銘柄', '개 종목'), 'points': ('円', '포인트'), '%': ('%', '%')}


def _members(snapshot):
    group = snapshot.get('contrib') or {}
    rows = group.get('stocks') or []
    if not group.get('ok') or len(rows) != 225 or len({s['code'] for s in rows}) != 225:
        return []
    if not math.isclose(sum(s['contrib'] for s in rows), group['index_change'], abs_tol=0.5):
        return []
    return rows


def build(snapshot, previous, bars):
    day = snapshot['session']
    facts = {}
    result = {'facts': facts, 'universe': 'Nikkei 225', 'leaders': []}

    def add(key, value, unit, source='contrib.stocks', **detail):
        facts[key] = dict(field_id=key, observation_date=day, value=value, unit=unit,
                          status='current', source_id=source, **detail)

    for stamp, price in bars:
        start = datetime.fromisoformat(stamp)
        if not start.tzinfo or not math.isfinite(price) or price <= 0:
            continue
        start = start.astimezone(JST)
        key = BARS.get(start.strftime('%H:%M'))
        if key and start.date().isoformat() == day and not start.second:
            add(key, round(price, 2), 'points', 'Yahoo ^N225 5m Close', bar_start=start.strftime('%H:%M'),
                bar_end=(start + timedelta(minutes=5)).strftime('%H:%M'), timezone='Asia/Tokyo')

    rows = _members(snapshot)
    if not rows:
        return result
    up = sum(s['close'] > s['prev_close'] for s in rows)
    down = sum(s['close'] < s['prev_close'] for s in rows)
    for k, value in [('advances', up), ('declines', down), ('unchanged', 225 - up - down)]:
        add(k, value, 'issues')
    change = snapshot['contrib']['index_change']
    ranked = sorted(rows, key=lambda s: s['contrib'], reverse=change > 0)
    if change and ranked[2]['contrib'] * change > 0:
        result['leaders'] = [{k: s[k] for k in ('code', 'name_ja', 'name_ko', 'chg_pct')}
                             for s in ranked[:3]]
        for key, members in [('top_three', ranked[:3]), ('rest', ranked[3:])]:
            add(key, round(sum(s['contrib'] for s in members), 2), 'points')

    if not previous or not previous.get('complete') or previous['session'] != snapshot['prev_session']:
        return result
    old = {s['code']: s for s in _members(previous)}
    if not old or previous['indices']['nikkei']['value'] != snapshot['indices']['nikkei']['denom']['value']:
        return result
    dates = dict(base_date=previous['prev_session'], decline_date=previous['session'])
    prior_change = previous['contrib']['index_change']
    if prior_change < 0 < change:
        add('recovery', round(-100 * change / prior_change, 1), '%', 'contrib.index_change', **dates)
    # Compare names that actually drove either session, including yesterday's laggards.
    focus = {s['code'] for s in result['leaders']}
    focus.update(s['code'] for s in sorted(old.values(), key=lambda x: x['contrib'])[:3])
    for s in rows:
        before = old.get(s['code'])
        if not before or s['code'] not in focus or before['close'] != s['prev_close']:
            continue
        loss = before['prev_close'] - before['close']
        if loss > 0 and s['close'] > s['prev_close']:
            add('recovery_' + s['code'], round(100 * (s['close'] - s['prev_close']) / loss, 1),
                '%', name_ja=s['name_ja'], name_ko=s['name_ko'], **dates)
    return result

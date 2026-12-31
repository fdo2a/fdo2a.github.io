"""주간·일본 주간의 세움(HOLD)과 늦은 글(LATE) — 2026-12-03 주간 발행 전 검토(주간 설계 v1.4 §2.7).

세운 주는 재시도가 처음부터 다시 쓰지 않는다(HOLD — 고친 코드 push 가 푼다). 주가 넘어간 빠진 글은 지난 2주까지
그 주 자료로 늦은 글을 낸다. 주간은 화-금 내내 현재 키가 WAIT 라 「DUE·BUSY 가 아닐 때」 본다.
"""
import importlib.util
import os
import sys
from datetime import date, datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    'routine_due_wl', os.path.join(HERE, '..', '..', 'ci', 'routine_due.py'))
rd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rd)

US_HOL = ('2026-11-26',)
CAL = {'us': (US_HOL, '2027-12-31'), 'kr': ((), '2027-12-31')}
TUE = datetime(2026, 12, 8, 4, 37, tzinfo=timezone.utc)        # 화 13:37 KST — 키는 W50, W49 는 넘어갔다


def agg(end):
    return {'complete': True, 'end_date': end}


def test_a_held_week_is_hold_not_due():
    aggs = {'us': agg('2026-11-27'), 'kr': agg('2026-11-27')}
    sat = datetime(2026, 11, 28, 9, 0, tzinfo=timezone.utc)
    assert rd.decide_weekly('2026-W48', aggs, set(), None, sat, CAL, 'held')[0] == 'HOLD'
    # US 만 선 주 — KR 은 나갔다. 풀리면(표시 없음) 남은 US 만 DUE
    one = {'kr/weekly/2026-W48.html'}
    verdict, why = rd.decide_weekly('2026-W48', aggs, one, None, sat, CAL, 'held')
    assert verdict == 'HOLD' and 'weekly/2026-W48.html' in why and 'kr/weekly' not in why
    assert rd.decide_weekly('2026-W48', aggs, one, None, sat, CAL)[0] == 'DUE'
    both = one | {'weekly/2026-W48.html'}
    assert rd.decide_weekly('2026-W48', aggs, both, None, sat, CAL, 'held')[0] == 'DONE'


def test_a_held_japan_week_is_hold():
    assert rd.decide_japan('2026-W48', set(), 500, date(2026, 11, 30), (), 'held')[0] == 'HOLD'
    assert rd.decide_japan('2026-W48', {'japan/posts/2026-W48.html'}, 500, date(2026, 11, 30), (), 'held')[0] == 'DONE'
    assert rd.decide_japan('2026-W48', set(), 500, date(2026, 11, 30), ())[0] == 'DUE'


def test_the_late_window_is_the_two_weeks_before_the_current_key():
    assert rd.LATE_WEEKS == 2
    assert rd.late_keys('2026-W50') == ['2026-W48', '2026-W49']
    assert rd.late_keys('2027-W01') == ['2026-W52', '2026-W53']


def row(key, missing=True, age=None, flag=None, notready=None, us=True):
    paths = ([f'weekly/{key}.html'] if us else []) + [f'kr/weekly/{key}.html'] if missing else []
    return (key, paths, age, flag, notready)


def test_late_needs_the_current_key_to_be_neither_due_nor_busy():
    rows = [row('2026-W48')]
    for word in ('DUE', 'BUSY'):
        assert rd.decide_period_late((word, 'x'), rows, 240) == (word, 'x')
    for word in ('WAIT', 'DONE', 'HOLD'):
        assert rd.decide_period_late((word, 'x'), rows, 240) == (
            'LATE', '2026-W48 미발행: weekly/2026-W48.html, kr/weekly/2026-W48.html')


def test_the_oldest_ready_unheld_week_goes_first_and_one_at_a_time():
    cur = ('WAIT', '2026-W50 …')
    assert rd.decide_period_late(cur, [row('2026-W48'), row('2026-W49')], 240)[1].startswith('2026-W48 ')
    # 세운 주는 건너뛴다 — 고친 코드 push 가 푼다
    assert rd.decide_period_late(cur, [row('2026-W48', flag='held', age=900), row('2026-W49')], 240)[1] \
        .startswith('2026-W49 ')
    # 준비 안 된 주(집계·스냅샷·수집 커밋)는 대상이 아니다
    assert rd.decide_period_late(cur, [row('2026-W48', notready='us 집계 불완전')], 240) == cur
    # 다른 런이 쓰는 중이면 BUSY — 늦은 글은 한 번에 하나
    verdict, why = rd.decide_period_late(cur, [row('2026-W48', age=30), row('2026-W49')], 240)
    assert verdict == 'BUSY' and '늦은 글' in why
    # 오래된 잠금(240분 넘음)은 넘겨받는다
    assert rd.decide_period_late(cur, [row('2026-W48', age=300)], 240)[0] == 'LATE'
    assert rd.decide_period_late(cur, [row('2026-W48', missing=False)], 240) == cur


def test_notready_checks_the_aggregate_snapshot_and_the_week_end_commits(monkeypatch):
    seen = []

    class LW:
        @staticmethod
        def find_commit(day, ref, path='data/market_data.json'):
            seen.append((day, path))
            return None if path.startswith('kr/') and NO_KR[0] else 'c' * 40
    NO_KR = [False]
    monkeypatch.setitem(sys.modules, 'late_workspace', LW)
    monkeypatch.setattr(rd, '_snapshot_ready', lambda m, k, e: ('READY', '') if e == '2026-11-27' else ('STALE', e))
    missing = {'us': 'weekly/2026-W48.html', 'kr': 'kr/weekly/2026-W48.html'}
    aggs = {'us': agg('2026-11-27'), 'kr': agg('2026-11-27')}
    assert rd.weekly_late_notready('2026-W48', missing, TUE, CAL, aggs) is None
    assert seen == [('2026-11-27', 'data/market_data.json'), ('2026-11-27', 'kr/data/kr_market_data.json')]
    NO_KR[0] = True
    assert rd.weekly_late_notready('2026-W48', missing, TUE, CAL, aggs) == 'kr 2026-11-27 수집 커밋 없음'
    assert '집계 불완전' in rd.weekly_late_notready('2026-W48', missing, TUE, CAL, {'us': None, 'kr': agg('2026-11-27')})
    # US 스냅샷이 STALE 이면 US 가 빠진 주는 아직이다
    monkeypatch.setattr(rd, '_snapshot_ready', lambda m, k, e: ('STALE', '실패 소스: cftc'))
    assert rd.weekly_late_notready('2026-W48', missing, TUE, CAL, aggs).startswith('us 스냅샷 STALE')
    NO_KR[0] = False
    assert rd.weekly_late_notready('2026-W48', {'kr': 'kr/weekly/2026-W48.html'}, TUE, CAL, aggs) is None   # KR 만 — 스냅샷 안 본다


def _stub(monkeypatch, files, locks, now=TUE):
    import types
    monkeypatch.setattr(rd, '_git', lambda *a: types.SimpleNamespace(returncode=0, stdout='', stderr=''))
    monkeypatch.setattr(rd, '_holidays', lambda m, ref='origin/main': US_HOL if m == 'us' else ())
    monkeypatch.setattr(rd, '_calendar', lambda m, ref='origin/main': CAL[m])
    monkeypatch.setattr(rd, '_files', lambda *a, **k: set(files))
    monkeypatch.setattr(rd, '_show_json', lambda path, ref='origin/main': None)
    seen = []
    monkeypatch.setattr(rd, '_lock_state', lambda name, now: seen.append(name) or locks.get(name, (None, None)))
    monkeypatch.setattr(rd, 'datetime', type('D', (), {'now': staticmethod(lambda tz=None: now)}))
    return seen


def test_main_weekly_prints_late_for_a_missed_week(monkeypatch, capsys):
    pub = {f'{p}/2026-W{w}.html' for p in ('weekly', 'kr/weekly') for w in (48,)} | {'kr/weekly/2026-W49.html'}
    seen = _stub(monkeypatch, pub, {})
    monkeypatch.setattr(rd, 'weekly_late_notready', lambda k, missing, now, cal, aggs: None)
    assert rd.main(['weekly']) == 0
    assert capsys.readouterr().out.strip() == 'LATE 2026-W49 미발행: weekly/2026-W49.html'
    assert seen == ['weekly-2026-W50', 'weekly-2026-W49']           # 빠진 지난 주의 잠금만 본다


def test_main_weekly_skips_a_held_missed_week(monkeypatch, capsys):
    pub = {f'{p}/2026-W48.html' for p in ('weekly', 'kr/weekly')}
    _stub(monkeypatch, pub, {'weekly-2026-W49': (900, 'held')})
    monkeypatch.setattr(rd, 'weekly_late_notready', lambda *a: (_ for _ in ()).throw(AssertionError('세운 주는 보지 않는다')))
    assert rd.main(['weekly']) == 0
    assert capsys.readouterr().out.startswith('WAIT 2026-W50')


def test_main_japan_prints_late_for_a_missed_week(monkeypatch, capsys):
    # 화 13:37 KST — 키 W49(지난 금요일), 게시일 월요일 지나 DUE 가 아니라면… W49 는 나갔고 W48 이 빠졌다
    seen = _stub(monkeypatch, {'japan/posts/2026-W49.html', 'japan/posts/2026-W47.html'}, {})
    monkeypatch.setattr(rd, '_snapshot_ready', lambda m, k, e: ('READY', '') if (m, e) == ('japan', '2026-11-27') else None)
    assert rd.main(['japan']) == 0
    assert capsys.readouterr().out.strip() == 'LATE 2026-W48 미발행: japan/posts/2026-W48.html'
    assert seen == ['japan-2026-W49', 'japan-2026-W48']


def test_week_friday_command(capsys):
    assert rd.main(['week-friday', '2026-W48']) == 0
    assert capsys.readouterr().out.strip() == '2026-11-27'
    assert rd.main(['week-friday', '2026-11-27']) == 2


def test_japan_late_and_recollection_use_the_requested_week(monkeypatch, capsys):
    key, thu, fri = '2026-W52', '2026-12-24', '2026-12-25'
    cal = {m: {'dates': [fri], 'valid_through': fri} for m in ('us', 'jp')}
    files = {'data/market_holidays.json': cal,
             f'data/weekly_ext/{key}.json': {'key': key, 'end_date': thu, 'jgb': [{'date': thu, '10Y': 2}],
                                             'prices': {'Nikkei 225': {'daily': [[thu, 1]]}}}}
    monkeypatch.setattr(rd, '_show_json', lambda path, ref='origin/main': files[path])
    assert rd._snapshot_ready('japan', key, fri)[0] == 'READY'
    monkeypatch.setattr(rd, 'us_session', lambda now, days: '2026-12-23')
    assert rd.main(['week-end', key]) != 0
    monkeypatch.setattr(rd, 'us_session', lambda now, days: '2026-12-30')
    assert rd.main(['week-end', key]) == 0
    assert capsys.readouterr().out.strip() == thu
    cal['us']['valid_from'] = fri
    assert rd._snapshot_ready('japan', key, fri)[0] == 'STALE'
    assert rd.main(['week-end', key]) != 0
    del cal['us']['valid_from']
    cal['us']['valid_through'] = thu
    assert rd._snapshot_ready('japan', key, fri)[0] == 'STALE'
    assert rd.main(['week-end', key]) != 0

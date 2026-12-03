"""일본 일간 — 도쿄 세션·잠금·발행 판정 (2026-10-27).

세션은 잠금 전에 고정한다(codex 설계 검토 #11). 자정을 넘긴 재시도가 새 달력 날짜로
넘어가면 어제 세션을 놓친다.
"""
from datetime import datetime, timezone
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    'routine_due', os.path.join(HERE, '..', '..', 'ci', 'routine_due.py'))
rd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rd)


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_jp_session_evening():
    assert rd.jp_session(utc(2026, 10, 26, 10, 0)) == '2026-10-26'      # 19:00 KST


def test_jp_session_before_close():
    assert rd.jp_session(utc(2026, 10, 26, 5, 0)) == '2026-10-23'       # 14:00 KST 월요일


def test_jp_session_after_midnight():
    assert rd.jp_session(utc(2026, 10, 26, 15, 30)) == '2026-10-26'     # 10/27 00:30 KST


def test_jp_session_skips_holiday():
    assert rd.jp_session(utc(2026, 11, 3, 10, 0), ('2026-11-03',)) == '2026-11-02'


def test_jp_prev_session_holiday():
    assert rd.jp_prev_session('2026-11-04', ('2026-11-03',)) == '2026-11-02'
    assert rd.jp_prev_session('2026-10-26') == '2026-10-23'


def test_decide_jp_daily_done_busy_due():
    now = utc(2026, 10, 26, 10, 0)
    assert rd.decide_jp_daily(now, {'japan/daily/2026-10-26.html'}, None)[0] == 'DONE'
    assert rd.decide_jp_daily(now, set(), 30)[0] == 'BUSY'
    assert rd.decide_jp_daily(now, set(), rd.STALE_MIN['jp_daily'] + 1)[0] == 'DUE'
    assert rd.decide_jp_daily(now, {'japan/posts/2026-W43.html'}, None)[0] == 'DUE'


def test_lock_name_jp_daily():
    assert rd.lock_name('jp_daily', utc(2026, 10, 26, 15, 30)) == 'jpd-2026-10-26'


def test_lock_name_cli_accepts_jp_daily(capsys, monkeypatch):
    monkeypatch.setattr(rd, '_holidays', lambda m: ())
    assert rd.main(['lock-name', 'jp_daily']) == 0
    assert capsys.readouterr().out.startswith('jpd-')


def test_jp_session_cli(capsys, monkeypatch):
    monkeypatch.setattr(rd, '_holidays', lambda m: ())
    assert rd.main(['jp-session']) == 0
    s, prev = capsys.readouterr().out.split()
    assert prev < s


def test_weekly_japan_lock_unchanged():
    assert rd.lock_name('japan', utc(2026, 10, 26, 10, 0), 'W43') == 'japan-W43'


def test_holiday_does_not_backfill_previous_session():
    # codex 구현 검토 #11 — 11/3 휴장일 19:00 JST 에 11/2 미발행이어도 보충 발행하지 않는다
    v, why = rd.decide_jp_daily(utc(2026, 11, 3, 10, 0), set(), None, ['2026-11-03'])
    assert v == 'SKIP' and '2026-11-02' in why


def test_weekend_skips():
    assert rd.decide_jp_daily(utc(2026, 10, 24, 10, 0), set(), None)[0] == 'SKIP'


def test_after_midnight_retry_still_due():
    assert rd.decide_jp_daily(utc(2026, 10, 26, 15, 30), set(), None)[0] == 'DUE'


# 일본 일간 발행 전 검토(2026-12-03, 일본 설계 v1.5 §2.7-1) — 세운 세션은 HOLD, 재시도 관문이 쏘지 않는다
def test_a_held_jp_daily_session_is_hold_not_due():
    now = utc(2026, 10, 26, 13, 0)                                     # 22:00 KST — 120분 넘게 지난 세움
    assert rd.decide_jp_daily(now, set(), rd.STALE_MIN['jp_daily'] + 60, flag='held')[0] == 'HOLD'
    assert rd.decide_jp_daily(now, {'japan/daily/2026-10-26.html'}, 300, flag='held')[0] == 'DONE'   # 풀려 발행됐다
    assert rd.decide_jp_daily(utc(2026, 10, 24, 10, 0), set(), 300, flag='held')[0] == 'SKIP'          # 보충 발행 없음 그대로


def test_main_jp_daily_passes_the_lock_flag(monkeypatch, capsys):
    monkeypatch.setattr(rd, '_git', lambda *a: type('R', (), {'returncode': 0, 'stdout': '', 'stderr': ''})())
    monkeypatch.setattr(rd, '_holidays', lambda m, ref='origin/main': ())
    monkeypatch.setattr(rd, '_files', lambda *a, **k: set())
    seen = []
    monkeypatch.setattr(rd, '_lock_state', lambda name, now: seen.append(name) or (300, 'held'))
    monkeypatch.setattr(rd, 'datetime', type('D', (), {'now': staticmethod(lambda tz=None: utc(2026, 10, 26, 13, 0))}))
    assert rd.main(['jp_daily']) == 0
    assert capsys.readouterr().out.startswith('HOLD 2026-10-26 발행 전 검사로 세움') and seen == ['jpd-2026-10-26']

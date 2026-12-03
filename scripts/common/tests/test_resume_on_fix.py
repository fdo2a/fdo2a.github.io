"""고친 코드 push 뒤 세운 US 글을 자동으로 푼다 (2026-11-27) — 임시 bare 레포로 실제 push 를 돌린다.

11/23 은 사람이 unhold·손 발화를 했고, 11/24 는 고친 코드(0432ee0c)가 올라온 뒤에도 잠금이 `held` 로 남았다.
세션당 3번, push 하나당 한 번만 푼다 — 같은 이유로 되풀이해 멈추면 한도를 태우지 않고 사람에게 간다.
"""
from datetime import datetime, timedelta, timezone
import importlib.util
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
CI = HERE.parents[1] / 'ci'
spec = importlib.util.spec_from_file_location('resume_on_fix', CI / 'resume_on_fix.py')
rf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rf)

T0 = datetime(2026, 11, 27, 0, 0, tzinfo=timezone.utc)


def held(at=T0 - timedelta(days=1)):
    return (at, 'held us-x 2026-11-25T00:00:00Z pid 1 abc reason=style_abort')


# ── 판정(순수) ────────────────────────────────────────────────────────────────

def test_a_hold_before_the_push_is_resumed_once_per_push_and_three_times_per_session():
    assert rf.plan(['d'], {'d': held()}, {}, 'aaaaaaaaaaaa', T0) == [('d', 'resume', '자동 해제 1번째')]
    assert rf.plan(['d'], {'d': held()}, {'d': {'aaaaaaaaaaaa'}}, 'aaaaaaaaaaaa', T0)[0][1] == 'skip'
    three = {'d': {'a' * 12, 'b' * 12, 'c' * 12}}
    assert rf.plan(['d'], {'d': held()}, three, 'd' * 12, T0)[0][:2] == ('d', 'skip')
    assert rf.plan(['d'], {'d': held()}, {'d': {'a' * 12, 'b' * 12}}, 'd' * 12, T0)[0][1] == 'resume'


def test_a_hold_after_the_push_is_not_this_pushs_fix():
    assert rf.plan(['d'], {'d': held(T0 + timedelta(minutes=1))}, {}, 'a' * 12, T0)[0][1] == 'skip'


def test_only_held_locks_are_touched():
    tips = {'a': None, 'b': (T0 - timedelta(days=1), 'released us-b …'),
            'c': (T0 - timedelta(days=1), 'lock us-c … state=judging')}
    assert rf.plan(['a', 'b', 'c'], tips, {}, 'a' * 12, T0) == []


def test_push_time_reads_epoch_and_iso():
    assert rf.parse_time('1764201600') == datetime(2025, 11, 27, 0, 0, tzinfo=timezone.utc)
    assert rf.parse_time('2026-11-27T00:00:00Z') == T0


def test_the_window_is_the_current_session_and_the_late_window():
    hol = ('2026-11-26',)
    assert rf.sessions(T0, hol) == ['2026-11-18', '2026-11-19', '2026-11-20', '2026-11-23', '2026-11-24',
                                    '2026-11-25']


# ── 실제 push (bare 레포) ───────────────────────────────────────────────────────

def _git(cwd, *args):
    return subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def _setup(tmp_path):
    remote = tmp_path / 'remote.git'
    subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', str(remote)], check=True)
    seed = tmp_path / 'seed'
    subprocess.run(['git', 'clone', '-q', str(remote), str(seed)], check=True, capture_output=True)
    (seed / 'posts').mkdir()
    (seed / 'posts' / 'README').write_text('x')
    _git(seed, 'add', '-A')
    _git(seed, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'seed')
    _git(seed, 'push', '-q', 'origin', 'HEAD:main')
    run = tmp_path / 'run'
    subprocess.run(['git', 'clone', '-q', str(remote), str(run)], check=True, capture_output=True)
    return seed, run


def _lock(cwd, *args):
    return subprocess.run(['bash', str(CI / 'run_lock.sh'), *args], cwd=cwd, capture_output=True, text=True)


def _resume(cwd, sha, pushed_at, *extra):
    return subprocess.run(['python3', str(CI / 'resume_on_fix.py'), *extra, '--sha', sha,
                           '--pushed-at', str(int(pushed_at.timestamp()))],
                          cwd=cwd, capture_output=True, text=True)


def _subject(cwd, name):
    _git(cwd, 'fetch', '-q', 'origin', f'refs/heads/locks/{name}')
    return _git(cwd, 'log', '-1', '--format=%s', 'FETCH_HEAD')


def _resume_refs(cwd, day, market='us'):
    return sorted(line.split('/')[-1] for line in
                  _git(cwd, 'ls-remote', 'origin', f'refs/heads/resume/{market}-{day}/*').split('\n') if line)


def test_a_fix_push_unholds_the_session_and_counts_it(tmp_path):
    seed, run = _setup(tmp_path)
    rd = rf.rd
    later = datetime.now(timezone.utc) + timedelta(minutes=5)          # push 는 세움 뒤에 왔다
    day = rd.us_late_sessions(later, rd._holidays('us'))[-1]
    name = f'us-{day}'
    assert _lock(seed, 'acquire', name, '120').returncode == 0
    assert _lock(seed, 'hold', name, 'style_abort').returncode == 0

    r = _resume(run, 'a' * 40, later)
    assert r.returncode == 0, r.stdout + r.stderr
    assert f'us-{day}: 풀었다' in r.stdout
    assert _subject(run, name).startswith('released ')
    assert _resume_refs(run, day) == ['a' * 12]

    # 같은 push 가 다시 와도(재실행) 세움이 없으니 아무것도 하지 않는다
    assert _resume(run, 'a' * 40, later).returncode == 0

    # 다시 서면 push 마다 한 번씩, 세 번까지
    for sha in ('b', 'c'):
        assert _lock(seed, 'acquire', name, '0').returncode == 0
        assert _lock(seed, 'hold', name, 'style_abort').returncode == 0
        assert 'us-' + day + ': 풀었다' in _resume(run, sha * 40, later).stdout
    assert _lock(seed, 'acquire', name, '0').returncode == 0
    assert _lock(seed, 'hold', name, 'style_abort').returncode == 0
    r = _resume(run, 'd' * 40, later)
    assert r.returncode == 0 and '3번 다 썼다' in r.stdout
    assert _subject(run, name).startswith('held ')
    assert _resume_refs(run, day) == ['a' * 12, 'b' * 12, 'c' * 12]


def test_a_hold_newer_than_the_push_stays(tmp_path):
    seed, run = _setup(tmp_path)
    rd = rf.rd
    earlier = datetime.now(timezone.utc) - timedelta(minutes=5)
    day = rd.us_late_sessions(earlier, rd._holidays('us'))[-1]
    assert _lock(seed, 'acquire', f'us-{day}', '120').returncode == 0
    assert _lock(seed, 'hold', f'us-{day}', 'style_abort').returncode == 0
    r = _resume(run, 'a' * 40, earlier)
    assert r.returncode == 0 and '이 push 뒤에 생겼다' in r.stdout
    assert _subject(run, f'us-{day}').startswith('held ')
    assert _resume_refs(run, day) == []


def test_unreadable_push_time_unholds_nothing(tmp_path):
    _, run = _setup(tmp_path)
    r = subprocess.run(['python3', str(CI / 'resume_on_fix.py'), '--sha', 'a' * 40, '--pushed-at', ''],
                       cwd=run, capture_output=True, text=True)
    assert r.returncode == 1 and '::error::' in r.stdout


# ── KR(2026-11-30, KR 설계 v1.2 §2.7-4) — 현재 세션만, ref resume/kr-<D>/… ─────────────────────────

def test_the_kr_window_is_the_current_session_only():
    fri = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)          # 21:00 KST 금 → 세션 11/27
    assert rf.sessions(fri, (), 'kr') == ['2026-11-27']
    assert rf.sessions(datetime(2026, 11, 28, 3, 0, tzinfo=timezone.utc), (), 'kr') == ['2026-11-27']   # 토 12시 KST


def test_a_fix_push_unholds_the_kr_session_and_leaves_us_alone(tmp_path):
    seed, run = _setup(tmp_path)
    rd = rf.rd
    later = datetime.now(timezone.utc) + timedelta(minutes=5)
    day = rd.kr_session(later, rd._holidays('kr'))
    us_day = rd.us_late_sessions(later, rd._holidays('us'))[-1]
    assert _lock(seed, 'acquire', f'kr-{day}', '120').returncode == 0
    assert _lock(seed, 'hold', f'kr-{day}', 'recovery_needed').returncode == 0
    assert _lock(seed, 'acquire', f'us-{us_day}', '120').returncode == 0
    assert _lock(seed, 'hold', f'us-{us_day}', 'recovery_needed').returncode == 0

    r = _resume(run, 'a' * 40, later, '--market', 'kr')
    assert r.returncode == 0, r.stdout + r.stderr
    assert f'kr-{day}: 풀었다' in r.stdout and 'us-' not in r.stdout
    assert _subject(run, f'kr-{day}').startswith('released ')
    assert _resume_refs(run, day, 'kr') == ['a' * 12]
    assert _subject(run, f'us-{us_day}').startswith('held ')          # US 세움은 US 실행의 몫이다
    assert _resume_refs(run, us_day) == []


# ── 일본 일간(2026-12-03, 일본 설계 v1.5 §2.7-5) — 현재 세션만, 시장 키 jp · 잠금 jpd-<S> · ref resume/jp-<S>/… ──────

def test_the_jp_window_is_the_current_session_only():
    eve = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)            # 19:00 JST 목 → 세션 12/03
    assert rf.sessions(eve, (), 'jp') == ['2026-12-03']
    assert rf.sessions(datetime(2026, 12, 3, 5, 0, tzinfo=timezone.utc), (), 'jp') == ['2026-12-02']   # 14:00 JST 마감 전
    assert rf.MARKETS['jp'][0] == ('japan/daily',) and rf.MARKETS['jp'][2] == 'jpd'
    assert rf.MARKETS['jp'][1]('2026-12-03') == ('japan/daily/2026-12-03.html',)


def test_a_fix_push_unholds_the_jp_daily_lock_and_leaves_kr_alone(tmp_path):
    """시장 키 jp 로 불러 잠금 jpd-<S> 를 읽고 푼다 — jp-<S> 라는 잠금은 없다(조회·해제 둘 다 접두사 표)."""
    seed, run = _setup(tmp_path)
    rd = rf.rd
    later = datetime.now(timezone.utc) + timedelta(minutes=5)
    day = rd.jp_session(later, rd._holidays('jp'))
    kr_day = rd.kr_session(later, rd._holidays('kr'))
    assert _lock(seed, 'acquire', f'jpd-{day}', '120').returncode == 0
    assert _lock(seed, 'hold', f'jpd-{day}', 'recovery_needed').returncode == 0
    assert _lock(seed, 'acquire', f'kr-{kr_day}', '120').returncode == 0
    assert _lock(seed, 'hold', f'kr-{kr_day}', 'recovery_needed').returncode == 0

    r = _resume(run, 'a' * 40, later, '--market', 'jp')
    assert r.returncode == 0, r.stdout + r.stderr
    assert f'jp-{day}: 풀었다' in r.stdout and 'kr-' not in r.stdout
    assert _subject(run, f'jpd-{day}').startswith('released ')
    assert _resume_refs(run, day, 'jp') == ['a' * 12]
    assert _subject(run, f'kr-{kr_day}').startswith('held ')           # KR 세움은 KR 실행의 몫이다


# ── 주간·일본 주간(2026-12-03, 주간 설계 v1.4 §2.7(2)) ────────────────────────────────────────

def test_the_weekly_window_is_the_current_key_and_the_late_weeks():
    tue = datetime(2026, 12, 8, 4, 37, tzinfo=timezone.utc)          # 화 13:37 KST — 주간 키 W50, 일본 키 W49
    assert rf.sessions(tue, (), 'weekly') == ['2026-W48', '2026-W49', '2026-W50']
    assert rf.sessions(tue, (), 'japan') == ['2026-W47', '2026-W48', '2026-W49']
    assert rf.MARKETS['weekly'][1]('2026-W49') == ('weekly/2026-W49.html', 'kr/weekly/2026-W49.html')
    assert rf.MARKETS['weekly'][2] == 'weekly' and rf.MARKETS['japan'][2] == 'japan'
    assert rf.MARKETS['japan'][1]('2026-W49') == ('japan/posts/2026-W49.html',)
    assert rf.CALENDAR['weekly'] == 'us' and rf.CALENDAR['japan'] == 'jp'


def test_a_fix_push_unholds_a_held_late_week(tmp_path):
    """지난 주(늦은 글 창)의 세운 주간 — 잠금 weekly-<KEY> 를 풀고 표시 ref 는 resume/weekly-<KEY>/<sha12>."""
    seed, run = _setup(tmp_path)
    rd = rf.rd
    later = datetime.now(timezone.utc) + timedelta(minutes=5)
    key = rd.late_keys(rd.week_of(later, rd._holidays('us')))[-1]
    assert _lock(seed, 'acquire', f'weekly-{key}', '240').returncode == 0
    assert _lock(seed, 'hold', f'weekly-{key}', 'recovery_needed').returncode == 0
    jkey = rd.japan_key(later)
    assert _lock(seed, 'acquire', f'japan-{jkey}', '240').returncode == 0
    assert _lock(seed, 'hold', f'japan-{jkey}', 'recovery_needed').returncode == 0

    r = _resume(run, 'a' * 40, later, '--market', 'weekly')
    assert r.returncode == 0, r.stdout + r.stderr
    assert f'weekly-{key}: 풀었다' in r.stdout and 'japan-' not in r.stdout
    assert _subject(run, f'weekly-{key}').startswith('released ')
    assert _resume_refs(run, key, 'weekly') == ['a' * 12]
    assert _subject(run, f'japan-{jkey}').startswith('held ')          # 일본 주간은 japan 실행의 몫

    r = _resume(run, 'a' * 40, later, '--market', 'japan')
    assert r.returncode == 0 and f'japan-{jkey}: 풀었다' in r.stdout, r.stdout + r.stderr
    assert _subject(run, f'japan-{jkey}').startswith('released ')

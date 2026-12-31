"""Dispatch due retries to the private Codex subscription worker.
The worker checks the trading session and lease again before doing any work.
Force only runs an isolated nonpublishing probe.
"""
import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, time, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import retry_release as release  # noqa: E402
import routine_due as rd  # noqa: E402

FIRE_URL = 'https://api.github.com/repos/fdo2a/review-runner/actions/workflows/astra-retry.yml/dispatches'
ROUTINES = ('us','kr','jp_daily','weekly','japan')

# UTC. 세션 경계 직전의 마지막 확인도 같은 잠금과 발행 여부 검사를 거친다.
BACKSTOPS = {
    'us': '5 20 * * 2-6',
    'kr': '7 6 * * 1-6',
    'jp_daily': '30 20 * * 1-5',
    'japan': '27 14 * * 1-5',
    'weekly': '30 20 * * 6',
}

SLOTS = {
    **{cron: (kind,) for kind, cron in BACKSTOPS.items()},
    '30 0,2,5,8,11,14,17 * * 2-6': ('us',),
    '7 0,3,12,15,18,21 * * 1-6': ('kr',),
    '17 12 * * 1-5': ('jp_daily',),
    '19 23 * * 0-6': ('jp_daily',),
    '7 4,7,10,13 * * 1-5': ('japan',),          # 13·16·19·22 KST — 13시는 MOF 게시일 본 런 자리
    '22 9,12,15,18,21 * * 6': ('weekly',),
    # 화-금 13:37 KST — 주간 늦은 글(2026-12-03, 주간 설계 v1.4 §2.7(3)). 보통 키가 넘어간 뒤라 현재 주는 WAIT(본 런 전 —
    # 조용하다)이고 지난 2주의 빠진 글만 LATE 로 쏜다. 고친 코드 push 가 더 없어도(풀린 뒤 한도로 죽은 런) 이 틱이 깨운다.
    '37 4 * * 2-5': ('weekly',),
}

GRACE = timedelta(hours=2)
BOUNDARY_MARGIN = timedelta(minutes=30)
TOKEN_PREFIX = 'COLLECT_DISPATCH_TOKEN'


def expand(field):
    """cron 의 시·요일 칸(숫자, 쉼표, a-b)만 — 시험이 슬롯 시각을 펼칠 때 쓴다."""
    out = set()
    for part in field.split(','):
        a, _, b = part.partition('-')
        out.update(range(int(a), int(b or a) + 1))
    return out


def _at(day, hh, mm, tz):
    return datetime.combine(date.fromisoformat(day) if isinstance(day, str) else day,
                            time(hh, mm), tzinfo=tz).astimezone(timezone.utc)


def not_before(kind, now, holidays):
    """그 시각 기대 세션의 본 런 시작 + 여유(UTC). 이보다 이르면 쏘지 않는다. holidays = {'us','kr','jp': (...)}."""
    if kind == 'us':
        return _at(rd.us_session(now, holidays['us']), 16, 50, rd.NY) + GRACE
    if kind == 'kr':
        return _at(rd.kr_session(now, holidays['kr']), 18, 0, rd.SEOUL) + GRACE
    if kind == 'jp_daily':
        return _at(rd.jp_session(now, holidays['jp']), 18, 20, rd.SEOUL) + GRACE
    if kind == 'weekly':
        s = date.fromisoformat(rd.us_session(now, holidays['us']))
        return _at(s + timedelta(days=(5 - s.weekday()) % 7), 15, 0, rd.SEOUL) + GRACE
    if kind == 'japan':
        post = rd.japan_post_day(rd.japan_key(now), holidays['jp'])
        return _at(post, 13, 0, rd.SEOUL)          # 이 게이트가 본 런 자리다 — 여유 없음
    raise ValueError(kind)


def session_key(kind, now, holidays):
    """routine_due 가 그 시각에 판정하는 세션·주 키. 판정 앞뒤로 같아야 쏜다(codex 구현 검토 #1)."""
    if kind == 'us':
        return rd.us_session(now, holidays['us'])
    if kind == 'kr':
        return rd.kr_session(now, holidays['kr'])
    if kind == 'jp_daily':
        return rd.jp_session(now, holidays['jp'])
    if kind == 'weekly':
        return rd.week_of(now, holidays['us'])
    if kind == 'japan':
        return rd.japan_key(now)
    raise ValueError(kind)


def action(kind, line, now, holidays, mode, *, immediate=False):
    """(행동, 이유). 행동: fire · would-fire · early · boundary · noop · held."""
    word = line.split(' ', 1)[0]
    # LATE(US 늦은 글, 2026-11-27) = 현재 세션은 이미 DONE·HOLD 이고 지난 세션 하나가 빠졌다 — DUE 처럼 쏘되
    # 본 런 창은 보지 않는다(본 런은 이미 끝났다). 경계 여유는 본다.
    late = word == 'LATE'
    due = word == 'DUE' or late
    if mode == 'force':
        return 'fire', 'force'
    # 주간이 본 런 창 뒤에도 WAIT 면 그 주는 묶였다(집계가 주 끝까지 못 옴·달력 끝). 재시도로는 풀리지 않고,
    # noop 으로 넘기면 주 키가 넘어갈 때까지 아무도 모른다 — 빨갛게 끝내 Actions 실패 메일로 알린다
    # (2026-11-19 사용자 결정). 주 중간·본 런 전의 WAIT 는 정상이라 조용히 둔다.
    if kind == 'weekly' and word == 'WAIT' and now >= not_before(kind, now, holidays):
        return 'held', '본 런 창이 지났는데 WAIT — 이번 주 주간이 묶였다'
    if not due:
        return 'noop', 'DUE 아님'
    # 경계 직전에 쏘면 루틴이 뜨는 사이 세션이 넘어가 루틴 Step 1 이 다음 세션 DUE 를 보고 본 런 전에 돈다(codex 구현 2회차 #3).
    if session_key(kind, now + BOUNDARY_MARGIN, holidays) != session_key(kind, now, holidays):
        return 'boundary', f'세션 경계 {int(BOUNDARY_MARGIN.total_seconds() // 60)}분 안 — 다음 틱·안전망이 본다'
    nb = not_before(kind, now, holidays)
    if immediate and kind != 'japan':
        nb -= GRACE
    if now < nb and not late:
        return 'early', f'본 런 전 — {nb.isoformat()} 부터'
    return ('would-fire' if mode == 'check' else 'fire'), word


def run_due(kind):
    """루틴 Step 1 과 같은 명령. 실패는 예외 — DONE 으로 읽지 않는다."""
    # 판정 자식에게는 발화 토큰을 넘기지 않는다(codex 구현 검토 #5).
    env = {k: v for k, v in os.environ.items() if not k.startswith(TOKEN_PREFIX)}
    r = subprocess.run([sys.executable, os.path.join(HERE, 'routine_due.py'), kind],
                       capture_output=True, text=True, timeout=300, env=env)
    line = (r.stdout.strip().split('\n') or [''])[0].strip()
    if r.returncode or not line:
        raise RuntimeError(f'routine_due {kind} exit {r.returncode}: {r.stderr.strip()[-300:]}')
    return line


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """3xx 를 따라가지 않는다 — urllib 는 리다이렉트에 Authorization 을 실어 다른 호스트로 GET 하고, 그 200 을
    「발화 성공」으로 읽게 된다(codex 구현 검토 #4). 3xx 는 HTTPError 로 올라와 실패가 된다."""

    def redirect_request(self, *a, **kw):
        return None


DEFAULT_OPENER = urllib.request.build_opener(_NoRedirect).open


def pending(kind, key, token, opener, now):
    since = (now - timedelta(hours=2)).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    url = FIRE_URL.rsplit('/', 1)[0] + '/runs?branch=main&event=workflow_dispatch&per_page=100&created=%3E%3D' + since
    req = urllib.request.Request(url, headers={'Authorization': f'Bearer {token}'})
    with opener(req, timeout=15) as resp:
        rows = json.load(resp)['workflow_runs']
    title = f'Astra retry {kind} {key} probe=false'
    return any(row['display_title'] == title and row['status'] != 'completed'
               and datetime.fromisoformat(row['created_at'].replace('Z', '+00:00')) > now - timedelta(hours=2)
               for row in rows)


def fire(kind, token, inputs, opener):
    req = urllib.request.Request(FIRE_URL, method='POST',
        data=json.dumps({'ref':'main','inputs':dict(inputs,kind=kind)}).encode(),
        headers={'Authorization':f'Bearer {token}', 'Content-Type':'application/json',
                 'Accept':'application/vnd.github+json'})
    try:
        with opener(req, timeout=30) as resp:
            if resp.status == 204 and not resp.read():
                return 204, 'dispatched'
            body = json.loads(resp.read() or b'{}')
            if (resp.status == 200 and isinstance(body,dict)
                    and type(body.get('workflow_run_id')) is int and body['workflow_run_id'] > 0):
                return 200, 'dispatched'
            return 0, 'Invalid dispatch receipt'
    except urllib.error.HTTPError as exc:
        return exc.code, 'GitHub request failed'


def load_holidays():
    return {m: rd._holidays(m) for m in ('us', 'kr', 'jp')}


def main(argv=None, env=None, run_due=run_due, opener=None, now=None,
         holidays=None, out=None, clock=None):
    env = os.environ if env is None else env
    out = out or sys.stdout
    p = argparse.ArgumentParser()
    p.add_argument('--schedule')
    p.add_argument('--kinds')
    p.add_argument('--mode', choices=('check', 'gate', 'force'))
    p.add_argument('--released', default='')
    a = p.parse_args(argv)

    def say(s):
        print(s, file=out, flush=True)

    if a.schedule:
        if a.schedule not in SLOTS:
            say(f'::error::모르는 예약 문자열: {a.schedule!r}')
            return 1
        kinds, mode = SLOTS[a.schedule], a.mode or 'gate'
    else:
        kinds = tuple(k.strip() for k in (a.kinds or '').split(',') if k.strip())
        mode = a.mode or 'check'
        bad = [k for k in kinds if k not in ROUTINES]
        if not kinds or bad:
            say(f'::error::종류를 모른다: {bad or "(없음)"} — {", ".join(ROUTINES)}')
            return 1
    if a.released and (a.schedule or len(kinds) != 1 or mode == 'force'):
        say('::error::invalid release request')
        return 1
    opener = opener or DEFAULT_OPENER
    clock = clock or ((lambda: now) if now else (lambda: datetime.now(timezone.utc)))
    fixed_holidays = holidays
    # 토큰은 지역 사전으로 옮기고 프로세스 환경에서 지운다 — 휴장 조회·판정의 git·python 자식이 상속하지 않게(codex 구현 2회차 #2).
    tokens = {k: v for k, v in env.items() if k.startswith(TOKEN_PREFIX)}
    for k in [k for k in os.environ if k.startswith(TOKEN_PREFIX)]:
        del os.environ[k]
    live = (env.get('RETRY_GATE_LIVE') or '').strip().lower() == 'true'
    failed = False
    for kind in dict.fromkeys(kinds):
        secret = TOKEN_PREFIX
        before = clock()
        try:
            line = run_due(kind)
            if a.released and not release.valid(kind, a.released, line):
                say(f'retry-gate {kind}: {line} → noop (해제된 대상과 불일치)')
                continue
        except Exception as e:                 # noqa: BLE001 — 판정 실패는 쏘지 않고 빨갛게
            say(f'::error::retry-gate {kind}: 판정 실패 — {e}')
            failed = True
            continue
        # 휴장 달력은 자식이 fetch 한 뒤의 판으로 읽는다 — 앞서 읽은 판과 자식의 판이 다르면 세션이 갈린다(codex 구현 2회차 #1).
        holidays = fixed_holidays if fixed_holidays is not None else load_holidays()
        # 시각은 휴장 조회 뒤, 발화 직전에 읽는다 — 조회가 늦으면 앞서 읽은 시각으로는 경계 여유를 잘못 잰다(3회차).
        after = clock()
        # 자식의 판정 시각은 before 와 after 사이다. 그 사이 세션이 넘어갔으면 판정이 어느 세션 것인지 모른다 —
        # 쏘지 않고 다음 틱에 맡긴다. 창은 after(발화 직전) 시각으로 본다.
        if mode != 'force' and session_key(kind, before, holidays) != session_key(kind, after, holidays):
            say(f'retry-gate {kind}: {line} → noop (판정 중 세션이 넘어감 — 다음 틱이 다시 본다)')
            continue
        act, why = action(kind, line, after, holidays, mode, immediate=bool(a.released))
        if act == 'held':
            say(f'::error::retry-gate {kind}: {line} → held ({why})')
            failed = True
            continue
        say(f'retry-gate {kind}: {line} → {act} ({why})')
        if act != 'fire':
            continue
        token = (tokens.get(secret) or '').strip()
        if not token:
            if live or mode == 'force':          # force = 토큰 시험 — 비밀값이 없으면 시험이 실패한 것이다
                say(f'::error::retry-gate {kind}: DUE 인데 비밀값 {secret} 이 없다 — 재시도가 뜨지 않았다')
                failed = True
            else:
                say(f'::warning::retry-gate {kind}: 비밀값 {secret} 없음 — 쏘지 않음(RETRY_GATE_LIVE 전)')
            continue
        try:
            words = line.split()
            key = words[1] if len(words)>1 and 'fetch 실패' not in line else ''
            inputs = dict(key=key, released=a.released, probe='true' if mode=='force' else 'false')
            if mode == 'gate' and not a.released and key:
                try:
                    if pending(kind, key, token, opener, after):
                        say(f'retry-gate {kind}: {key} already queued')
                        continue
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    say('::warning::Cannot check queue. Worker will check the lease.')
            status, kind_ = fire(kind, token, inputs, opener)
        except Exception as e:                 # noqa: BLE001 — 응답 모양 오류도 이 종류만 실패, 나머지는 마저 본다
            say(f'::error::retry-gate {kind}: 발화 실패 — {type(e).__name__}')
            failed = True
            continue
        if 200 <= status < 300:
            say(f'retry-gate {kind}: dispatched Codex (HTTP {status}, {kind_})')
        else:
            say(f'::error::retry-gate {kind}: 발화 거부 HTTP {status} {kind_}')
            failed = True
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())

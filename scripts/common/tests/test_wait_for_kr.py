"""wait_for_kr.sh — 일본 일간은 KR 브리프가 올라온 직후 시작한다 (2026-10-27)."""
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', '..', 'ci', 'wait_for_kr.sh')


def _run(tmp_path, lines, max_s='3'):
    # 호출마다 다음 줄을 내는 가짜 routine_due
    state = tmp_path / 'n'
    state.write_text('0')
    fake = tmp_path / 'due.sh'
    body = '\n'.join(f'  {i}) echo "{l}";;' for i, l in enumerate(lines))
    fake.write_text('#!/usr/bin/env bash\n'
                    f'n=$(cat {state}); echo $((n+1)) > {state}\n'
                    f'case $n in\n{body}\n  *) echo "{lines[-1]}";;\nesac\n')
    fake.chmod(0o755)
    env = dict(os.environ, ROUTINE_DUE=str(fake), WAIT_STEP='0.2')
    return subprocess.run(['bash', SCRIPT, max_s], capture_output=True, text=True, env=env, timeout=30)


def test_done_at_once(tmp_path):
    r = _run(tmp_path, ['DONE 2026-10-27 발행 완료'])
    assert r.returncode == 0 and r.stdout.startswith('DONE')


def test_waits_until_done(tmp_path):
    r = _run(tmp_path, ['DUE 2026-10-27 미발행', 'BUSY 작성 중', 'DONE 2026-10-27 발행 완료'])
    assert r.returncode == 0 and 'DONE' in r.stdout


def test_timeout_exit_2(tmp_path):
    r = _run(tmp_path, ['DUE 2026-10-27 미발행'], max_s='1')
    assert r.returncode == 2 and '미발행' in r.stdout


def test_a_held_kr_post_stops_the_wait(tmp_path):
    """KR 발행 전 검토가 세운 날(HOLD)은 사람·고친 push 가 풀기 전에는 KR 글이 오지 않는다 — 일본은 기다리지 않고
    시작한다(2026-12-03 일본 설계 v1.5 §2.7-3). 아니면 KR 이 선 날마다 72분을 다 기다린다."""
    r = _run(tmp_path, ['DUE 2026-12-03 미발행', 'HOLD 2026-12-03 발행 전 검사로 세움 — 사람이 unhold 해야 다시 쓴다'])
    assert r.returncode == 0 and r.stdout.startswith('HOLD')

#!/usr/bin/env python3
"""늦은 글의 작업 공간 — 그 세션의 마지막 수집 커밋 하나에서 `data/` 를 꺼낸다 (2026-11-27).

    python3 scripts/ci/late_workspace.py --date D --out <ws> [--ref HEAD]
      stdout 마지막 줄 = 기준 커밋 C (40자). exit 1 = 그날 수집 커밋 없음(이유는 stderr) — 아무것도 꺼내지 않는다.

`data/market_data.json` 의 `report_date == D` 인 **마지막** 커밋이 C 다. complete가 true인 판만 쓴다. 이력을 최신부터 거꾸로 보며 그 판의
report_date 를 읽고, D 보다 이른 판을 만나면 멈춘다. C 의 `data/` 를 접두어 없이 <ws> 에 푼다 — 작업 공간의
배치(`<ws>/market_data.json`·`<ws>/news/D.json`·`<ws>/telegram/D.json`)와 같다. `_collect_status.json` 도 그 커밋 것이다.

늦은 글 런은 입력을 C 하나에서만 꺼낸다(ORCHESTRATOR 「늦은 글」). 11/24 를 11/27 에 내면 main 의 `data/` 는
11/25 판이다(MU 등락률 67d749c2 -11.01% ↔ 558fb265 -4.53%). `routine_due.py us` 도 이 함수로 「꺼낼 수 있는가」를
보고, 없으면 그 세션을 LATE 로 내지 않는다.
설계: ../plans/attachments/2026-11-17-prepub-all/auto_resume_design_v2.md §2.2 (로컬)

주간 늦은 글(2026-12-03, 주간 설계 v1.4 §2.7(3) + 「받아」 (다)) — 일간처럼 통째로 갈아 끼우지 않는다(이름에 키·날짜가
있는 파일은 HEAD 판이 정본이다 — 집계를 고친 뒤 푼 주). **날짜 없이 덮어쓰는 파일만** 그 주 끝 커밋의 판으로 갈아 놓는다:

    python3 scripts/ci/late_workspace.py find --date END [--file kr/data/kr_market_data.json] [--ref origin/main]
      stdout = 그 날짜의 마지막 수집 커밋(40자). exit 1 = 없음.
    python3 scripts/ci/late_workspace.py pin --commit C --dir data [--dir kr/data]
      그 폴더 바로 아래 파일 가운데 이름에 날짜·주 키가 없고 C 와 HEAD 의 판이 다른 것을 C 판으로 되돌린다(작업 트리·
      인덱스). stdout = 되돌린 경로 한 줄씩 — 커밋 전에 `git checkout HEAD -- <그 경로들>` 로 되돌린다.
      하위 폴더(`history/`·`weekly/`·`news/` …)는 보지 않는다 — 원장은 날짜로 잘라 읽고 HEAD 가 정본이다.
"""
import argparse
import json
import os
import re
import subprocess
import sys

DATED = re.compile(r'\d{4}-(?:W\d{2}|\d{2}-\d{2})')     # 이름에 날짜·주 키 — HEAD 판이 정본


class LookupFailed(RuntimeError):
    """git 조회 자체가 실패했다 — 「수집 커밋 없음」과 다르다."""


def _git(*args):
    return subprocess.run(['git', *args], capture_output=True, text=True, timeout=120)


def find_commit(day, ref='HEAD', git=None, path='data/market_data.json'):
    """D 의 마지막 수집 커밋(40자) 또는 None. `path` = report_date 를 읽을 파일(KR 은 `kr/data/kr_market_data.json`)."""
    git = git or _git
    # 얕은 클론이면 「수집 커밋 없음」과 「이력이 거기까지 안 닿음」을 가를 수 없다 — 추측하지 않고 멈춘다
    if git('rev-parse', '--is-shallow-repository').stdout.strip() == 'true':
        raise LookupFailed('얕은 클론이다 — 이력 전체가 있어야 그날 수집 커밋을 찾는다(git fetch --unshallow)')
    out = git('log', '--format=%H', ref, '--', path)
    if out.returncode:
        raise LookupFailed(out.stderr.strip()[-200:])
    for sha in out.stdout.split():
        shown = git('show', f'{sha}:{path}')
        if shown.returncode:
            continue                      # 그 커밋에서 파일이 지워졌다
        try:
            snapshot = json.loads(shown.stdout)
            got = snapshot.get('report_date')
        except (ValueError, AttributeError):
            continue
        if snapshot.get('complete') is not True:
            continue
        if got == day:
            return sha
        if isinstance(got, str) and got < day:
            return None
    return None


def export(commit, out):
    """C 의 `data/` 를 접두어 없이 out 에 푼다."""
    os.makedirs(out, exist_ok=True)
    arch = subprocess.run(['git', 'archive', '--format=tar', f'{commit}:data'], capture_output=True, timeout=300)
    if arch.returncode:
        raise LookupFailed(arch.stderr.decode(errors='replace').strip()[-200:])
    tar = subprocess.run(['tar', '-xf', '-', '-C', out], input=arch.stdout, capture_output=True, timeout=300)
    if tar.returncode:
        raise LookupFailed(tar.stderr.decode(errors='replace').strip()[-200:])


def _top_blobs(commit, folder, git):
    out = git('ls-tree', '-z', commit, '--', folder.rstrip('/') + '/')
    if out.returncode:
        raise LookupFailed(out.stderr.strip()[-200:])
    got = {}
    for row in out.stdout.split('\0'):
        meta, _, path = row.partition('\t')
        parts = meta.split()
        if len(parts) == 3 and parts[1] == 'blob':
            got[path] = parts[2]
    return got


def pin(commit, folders, git=None):
    """주간 늦은 글 — 폴더 바로 아래의 날짜 없는 파일 가운데 C 와 HEAD 가 다른 것을 C 판으로. → 되돌린 경로 목록.
    C 에만 있거나 HEAD 에만 있는 파일은 건드리지 않는다(지우지도 만들지도 않는다)."""
    git = git or _git
    changed = []
    for folder in folders:
        theirs, mine = _top_blobs(commit, folder, git), _top_blobs('HEAD', folder, git)
        for path, sha in sorted(theirs.items()):
            if DATED.search(path.rsplit('/', 1)[-1]) or path not in mine or mine[path] == sha:
                continue
            changed.append(path)
    if changed:
        out = git('checkout', commit, '--', *changed)
        if out.returncode:
            raise LookupFailed(out.stderr.strip()[-200:])
    return changed


def _sub(argv):
    p = argparse.ArgumentParser(prog='late_workspace.py ' + argv[0])
    if argv[0] == 'find':
        p.add_argument('--date', required=True)
        p.add_argument('--file', default='data/market_data.json')
        p.add_argument('--ref', default='HEAD')
    else:
        p.add_argument('--commit', required=True)
        p.add_argument('--dir', action='append', required=True)
    a = p.parse_args(argv[1:])
    try:
        if argv[0] == 'find':
            commit = find_commit(a.date, a.ref, path=a.file)
            if not commit:
                print(f'late_workspace: {a.date} 의 수집 커밋({a.file})이 {a.ref} 이력에 없다', file=sys.stderr)
                return 1
            print(commit)
            return 0
        for path in pin(a.commit, a.dir):
            print(path)
        return 0
    except (LookupFailed, OSError, subprocess.TimeoutExpired) as exc:
        print(f'late_workspace: git 조회 실패 — {exc}', file=sys.stderr)
        return 2


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] in (['find'], ['pin']):
        return _sub(argv)
    p = argparse.ArgumentParser()
    p.add_argument('--date', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--ref', default='HEAD')
    a = p.parse_args(argv)
    try:
        commit = find_commit(a.date, a.ref)
        if not commit:
            print(f'late_workspace: {a.date} 의 수집 커밋이 {a.ref} 이력에 없다 — 늦은 글을 낼 수 없다', file=sys.stderr)
            return 1
        export(commit, a.out)
    except (LookupFailed, OSError, subprocess.TimeoutExpired) as exc:
        print(f'late_workspace: git 조회 실패 — {exc}', file=sys.stderr)
        return 2
    print(commit)
    return 0


if __name__ == '__main__':
    sys.exit(main())

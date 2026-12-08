#!/usr/bin/env python3
"""일본 일간 실행 격리 — 입력 고정과 다섯 게이트 래퍼(2026-11-19, 설계 20판 §6-2·§6-4·§6-4-1).

    D=_workspace/jpd/$RUN_ID                     # RUN_ID = jpd-<S>-<UTC 초>-<난수>
    python3 scripts/jp_daily_gates.py --pin --run-dir $D --session $S
        → HEAD 가 가리키는 커밋 SHA 를 한 번 읽고, 그 커밋의 수집 후보·뉴스·견해 파일을 `D/root/` 같은 상대 경로에 꺼내고 `D/inputs.json` 에 해시를 적는다.
          작업 폴더의 파일이 아니라 `git show HEAD:<경로>` 의 바이트다. HEAD 에 없으면 그 실행에서는 「없음」.
          D 가 이미 있으면 거부한다 — 입력은 실행마다 한 번만 고정된다.
    python3 scripts/jp_daily_gates.py --run-dir $D --session $S
        → `D/jpd_<S>.html`(조립본)에 조판 → 일간 게이트 → 뉴스 게이트 → 읽기 쉬움 → 문체, 전부 `D/root` 만 읽는다.
          **전부 통과했을 때만** `D/gates.json` 을 한 번에(임시 파일 → rename) 쓴다. 시작할 때 있던 것은 먼저 지운다.
          exit 0 통과 · 1 위반(목록을 찍고 `D/gates.log` 에 남긴다) · 2 사용 오류.
          입력 해시는 시작·조판 직후·검사 끝에 `inputs.json` 의 고정값과 직접 견준다.
    python3 scripts/jp_daily_gates.py --invalidate "<이유>" --run-dir $D --session $S
        → 통과 기록을 지우고 이유를 `D/gates.log` 에 쓴다(작성자에게 되돌릴 때). 조립(`build_japan_daily.py assemble
          --out $D/…`)도 시작할 때 같은 일을 하고, 실패하면 그 목록을 로그에 남긴다.

연구 원장(2026-12-04): `--pin` 이 고정 커밋의 `research/jp/` 를 `D/root/research/jp/` 에 꺼낸다(`files` 밖). 리서치 인계가
그 사본에만 덧붙이고, 래퍼는 게이트 전후 사본 바이트를 견주고 고정 커밋 원장이 사본의 앞머리·`validate` 통과일 때만
`gates.json` 에 `research_sha256`(사본 원장, 없으면 null)·`research_evidence`(새 evidence 이름)를 적는다.

`telegram_sha256` 은 게이트가 실제로 채택한 견해 바이트에만 붙는다(`build_japan_daily.telegram_problem` 이 유일한
스위치) — `usable: false`·깨진 파일은 `null` 이고 발행기는 그날 고정 파일을 만들지 않는다.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, REPO)


class GateError(Exception):
    pass


def inputs(session):
    # 넷째 = 기여 묶음 종목 근거(2026-12-02) — 없는 날이 보통이다(없음도 None 해시로 고정된다)
    return [f'japan/data/daily/candidate/{session}.json', f'japan/data/news/daily/{session}.json',
            f'japan/data/telegram/{session}.json', f'japan/data/news/daily/stocks/{session}.json']


def html_path(run_dir, session):
    # 일간 게이트는 파일 이름이 `<S>.html` 로 끝나는지 본다
    return os.path.join(run_dir, f'jpd_{session}.html')


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def _read(path):
    try:
        with open(path, 'rb') as fh:
            return fh.read()
    except FileNotFoundError:
        return None


def check_run_id(run_dir, session):
    run_id = os.path.basename(os.path.normpath(run_dir))
    if not re.fullmatch(rf'jpd-{re.escape(session)}-\d+-\d+', run_id):
        raise GateError(f'실행 폴더 이름 {run_id} 이 이 세션의 run_id(jpd-{session}-<UTC 초>-<난수>)가 아니다')
    return run_id


def _commit(root):
    r = subprocess.run(['git', '-C', root, 'rev-parse', '--verify', 'HEAD^{commit}'], capture_output=True, text=True)
    if r.returncode or not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', r.stdout.strip()):
        raise GateError('HEAD 를 읽지 못했다')
    return r.stdout.strip()


def _blob(root, commit, rel):
    """`<commit>:<rel>` 의 바이트 — HEAD 가 아니라 처음 읽은 SHA 에서(codex 구현 1회차 #4)."""
    r = subprocess.run(['git', '-C', root, 'cat-file', '-e', f'{commit}:{rel}'], capture_output=True)
    if r.returncode:
        return None
    r = subprocess.run(['git', '-C', root, 'show', f'{commit}:{rel}'], capture_output=True)
    if r.returncode:
        raise GateError(f'{commit[:10]}:{rel} 을 읽지 못했다: {r.stderr.decode("utf-8", "replace").strip()}')
    return r.stdout


def _previous_daily(root, commit, session):
    from build_japan_daily import previous_daily

    result = subprocess.run(['git', '-C', root, 'ls-tree', '--name-only', commit, 'japan/daily/'],
                            capture_output=True, text=True)
    if result.returncode:
        raise GateError(f'{commit[:10]} 의 일본 일간 목록을 읽지 못했다: {result.stderr.strip()}')
    return previous_daily(result.stdout.splitlines(), session)


BOJ = 'japan/data/boj'
BOJ_COVERED = f'{BOJ}/covered.json'


def boj_blobs(root, commit, session):
    """일본은행 칸 입력(2026-11-27) — 같은 커밋의 일정 파일(필수)·수집 결과·원문과, 같은 커밋의 일본 일간 발행본
    (파일 이름 날짜 < S)에서 뽑은 「이미 다룬 KEY」 장부 `covered.json`. 원문 파일 이름이 날마다 달라 `inputs()` 고정
    목록에 못 넣는다 — events.json 을 읽어 목록을 만든다."""
    from common import cb_events as CE
    out = {}
    sched = _blob(root, commit, f'{BOJ}/schedule.json')
    if sched is None:
        raise GateError(f'{commit[:10]}:{BOJ}/schedule.json 이 없다 — 일본은행 일정 파일 없이 입력을 고정하지 않는다')
    out[f'{BOJ}/schedule.json'] = sched
    for name in ('events.json', 'statements.json'):
        b = _blob(root, commit, f'{BOJ}/{name}')
        if b is not None:
            out[f'{BOJ}/{name}'] = b
    book = out.get(f'{BOJ}/events.json')
    if book is not None:
        try:
            events = json.loads(book.decode('utf-8')).get('events') or []
        except (ValueError, AttributeError) as e:
            raise GateError(f'{BOJ}/events.json 을 읽지 못했다: {e}')
        for e in events:
            key = (e or {}).get('key') if isinstance(e, dict) else None
            if key and re.fullmatch(r'[a-z0-9-]+', key):
                b = _blob(root, commit, f'{BOJ}/{key}.txt')
                if b is not None:
                    out[f'{BOJ}/{key}.txt'] = b
    try:
        keys = sorted(CE.covered_from_posts(root, 'japan/daily', session, rev=commit))
    except RuntimeError as e:
        raise GateError(f'발행본 장부를 읽지 못했다: {e}')
    out[BOJ_COVERED] = (json.dumps({'input_commit': commit, 'session': session, 'keys': keys}, ensure_ascii=False,
                                   indent=1) + '\n').encode('utf-8')
    return out


# ── 연구 원장(2026-12-04, 「시장 판단 및 전략」) ─────────────────────────────────────────
# 원장은 고정 입력이 아니라 **이 실행의 산출물**이다 — `--pin` 이 고정 커밋의 `research/jp/` 를 `D/root/research/jp/` 에
# 꺼내고(없으면 빈 원장), 리서치 인계가 그 사본에만 덧붙이고, 발행기가 그 바이트를 레포에 쓴다. 그래서 `inputs.json` 의
# `files`(`_moved` 대상)에 넣지 않고 따로 `research` 에 고정 커밋의 원장 해시·길이와 evidence 목록만 적는다.
RESEARCH = 'research/jp'
RESEARCH_LEDGER = f'{RESEARCH}/ledger.jsonl'
RESEARCH_EVIDENCE = f'{RESEARCH}/evidence/'


def research_blobs(root, commit):
    """고정 커밋의 `research/jp/` 파일 바이트(원장·evidence). 없으면 빈 dict."""
    r = subprocess.run(['git', '-C', root, 'ls-tree', '-r', '--name-only', '-z', commit, '--', RESEARCH],
                       capture_output=True)
    if r.returncode:
        raise GateError(f'{commit[:10]}:{RESEARCH} 를 읽지 못했다')
    return {rel: _blob(root, commit, rel) for rel in r.stdout.decode('utf-8').split('\0') if rel}


def research_copy(run_dir):
    """-> {상대 경로: 바이트} — `D/root/research/jp` 의 원장·evidence. 읽기 잠금 파일(`.lock`)만 뺀다.
    그 밖의 이름이 있으면 GateError(원장이 쓰지 않는 파일 — 멈추고 알린다)."""
    base = os.path.join(run_dir, 'root', RESEARCH)
    out = {}
    for dirpath, _, names in os.walk(base):
        for n in names:
            rel = os.path.relpath(os.path.join(dirpath, n), os.path.join(run_dir, 'root')).replace(os.sep, '/')
            if rel == f'{RESEARCH}/.lock':
                continue
            if rel != RESEARCH_LEDGER and not (rel.startswith(RESEARCH_EVIDENCE)
                                               and re.fullmatch(r'[0-9a-f]{64}', rel[len(RESEARCH_EVIDENCE):])):
                raise GateError(f'원장 사본에 원장이 쓰지 않는 파일이 있다: {rel}')
            out[rel] = _read(os.path.join(dirpath, n))
    return out


def research_record(blobs):
    """`inputs.json` 의 `research` — 고정 커밋 원장의 해시·길이와 evidence 이름."""
    led = blobs.get(RESEARCH_LEDGER)
    return {'ledger_sha256': sha256(led) if led is not None else None, 'ledger_bytes': len(led or b''),
            'evidence': sorted(rel[len(RESEARCH_EVIDENCE):] for rel in blobs if rel.startswith(RESEARCH_EVIDENCE))}


def research_problems(run_dir, rec):
    """-> (문제 목록, 사본 원장 해시|None, 새 evidence 이름 목록). 고정 커밋 원장이 사본의 앞머리이고, 고정 커밋의
    evidence 가 그대로 있고, evidence 이름 = 내용 해시이고, 원장 검증(`read_records`)이 통과해야 문제 없음."""
    pinned = rec.get('research') or {'ledger_sha256': None, 'ledger_bytes': 0, 'evidence': []}
    try:
        copy = research_copy(run_dir)
    except GateError as e:
        return [str(e)], None, []
    bad = []
    led = copy.get(RESEARCH_LEDGER)
    if pinned['ledger_sha256'] is not None and (
            led is None or sha256(led[:pinned['ledger_bytes']]) != pinned['ledger_sha256']):
        bad.append('고정 커밋의 원장이 사본 원장의 앞머리가 아니다 — 원장은 덧붙이기만 한다')
    ev = {rel[len(RESEARCH_EVIDENCE):]: b for rel, b in copy.items() if rel.startswith(RESEARCH_EVIDENCE)}
    for name in pinned['evidence']:
        if name not in ev:
            bad.append(f'고정 커밋의 evidence {name[:12]} 가 사본에서 사라졌다')
    for name, b in ev.items():
        if sha256(b) != name:
            bad.append(f'evidence {name[:12]} 의 내용 해시가 이름과 다르다')
    if led is not None and not bad:
        from scripts.common.research_ledger import read_records
        try:
            read_records(os.path.join(run_dir, 'root', RESEARCH))
        except ValueError as e:
            bad.append(f'사본 원장 검증 실패: {e}')
    new = sorted(set(ev) - set(pinned['evidence']))
    return bad, (sha256(led) if led is not None else None), new


def pin(root, run_dir, session, *, input_commit=None):
    """지정한 커밋 또는 HEAD 의 입력을 D/root 에 한 번 고정한다."""
    run_id = check_run_id(run_dir, session)
    if os.path.exists(run_dir):
        raise GateError(f'{run_dir} 이 이미 있다 — 실행마다 새 run_id 로 고정한다')
    commit = input_commit if input_commit is not None else _commit(root)
    blobs = {rel: _blob(root, commit, rel) for rel in inputs(session)}
    blobs.update(boj_blobs(root, commit, session))
    prev = _previous_daily(root, commit, session)
    if prev:
        blobs[prev] = _blob(root, commit, prev)
    os.makedirs(os.path.join(run_dir, 'root'))
    for rel, b in blobs.items():
        if b is None:
            continue
        p = os.path.join(run_dir, 'root', rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as fh:
            fh.write(b)
    research = research_blobs(root, commit)
    for rel, b in research.items():
        p = os.path.join(run_dir, 'root', rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as fh:
            fh.write(b)
    rec = {'run_id': run_id, 'session': session, 'input_commit': commit, 'previous_daily': prev,
           'files': {rel: (sha256(b) if b is not None else None) for rel, b in blobs.items()}}
    rec['research'] = research_record(research)
    _write_atomic(os.path.join(run_dir, 'inputs.json'), rec)
    return rec


def _write_atomic(path, obj):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    os.replace(tmp, path)


def gate_commands(run_dir, session, html, *, require_macro_view=False, approved_news=None):
    """다섯 게이트 — 오케스트레이터 STEP 3 의 순서 그대로, 입력은 D/root 사본만."""
    py, root = sys.executable, os.path.join(run_dir, 'root')
    sc = lambda name: os.path.join(HERE, name)  # noqa: E731
    macro = ['--require-macro-view'] if require_macro_view else []
    news = ['--approved-news', approved_news] if approved_news else []
    return [
        ('apply_readability', [py, sc('apply_readability.py'), html]),
        ('check_japan_daily', [py, sc('check_japan_daily.py'), *macro, *news, '--session', session, '--root', root, '--html', html]),
        ('check_news', [py, sc('check_news.py'), '--html', html, '--datadir', os.path.join(root, 'japan', 'data'),
                        '--market', 'jp-daily', '--date', session, *news]),
        ('check_readability', [py, sc('check_readability.py'), '--strict', html]),
        ('check_style', [py, sc('check_style.py'), html]),
    ]


def _input_hashes(run_dir, rels):
    return {rel: (sha256(b) if (b := _read(os.path.join(run_dir, 'root', rel))) is not None else None)
            for rel in rels}


def _moved(run_dir, session, rec):
    """D/root 의 입력 가운데 고정할 때 적은 해시(inputs.json)와 다른 것. 목록은 `inputs.json` 의 `files` 키 —
    일본은행 원문 파일은 실행마다 달라 `inputs(session)` 고정 목록으로는 못 본다(2026-11-27)."""
    rels = sorted(set(inputs(session)) | set(rec.get('files') or {}))
    now = _input_hashes(run_dir, rels)
    return [rel for rel in rels if now[rel] != (rec.get('files') or {}).get(rel)]


def invalidate(run_dir, reason, lines=()):
    """이 실행의 통과 기록을 지운다 — 작성자에게 되돌리는 순간과 새 판을 조립할 때(codex 구현 1회차 #1).
    로그는 지금 시도의 것으로 덮어쓴다(경보가 앞 판의 로그를 가리키지 않게)."""
    p = os.path.join(run_dir, 'gates.json')
    if os.path.exists(p):
        os.remove(p)
    with open(os.path.join(run_dir, 'gates.log'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join([f'검증 무효 — {reason}', *[f'  - {x}' for x in lines]]) + '\n')


def adopted_telegram(run_dir, session):
    """게이트가 채택한 견해 바이트의 해시, 채택하지 않았으면 None."""
    from build_japan_daily import telegram_problem
    b = _read(os.path.join(run_dir, 'root', 'japan', 'data', 'telegram', f'{session}.json'))
    if b is None:
        return None
    try:
        data = json.loads(b.decode('utf-8'))
    except ValueError:
        return None
    return None if telegram_problem(data, session) else sha256(b)


_TITLE = re.compile(r'<title>(.*?)</title>', re.S)
_DESC = re.compile(r'<meta name="description" content="([^"]*)">')


def title_summary(html_text):
    """조립이 넣은 `<title>`·meta description — 조립의 escape 를 정확히 되돌린다."""
    from scripts.common import post_shell as SH
    t, d = _TITLE.search(html_text), _DESC.search(html_text)
    return (SH.unescape(t.group(1)).strip() if t else ''), (SH.unescape(d.group(1)).strip() if d else '')


def run_gates(run_dir, session, commands=None, *, native=False):
    """-> (통과 여부, 로그 글). 통과했을 때만 gates.json."""
    out = os.path.join(run_dir, 'gates.json')
    if os.path.exists(out):
        os.remove(out)                     # 앞선 통과가 이번 실패 뒤에 남지 않게
    log = []

    def fail(msg):
        log.append(f'검증 실패 — {msg}')
        text = '\n'.join(log)
        with open(os.path.join(run_dir, 'gates.log'), 'w', encoding='utf-8') as fh:
            fh.write(text + '\n')
        return False, text

    try:
        run_id = check_run_id(run_dir, session)
        with open(os.path.join(run_dir, 'inputs.json'), encoding='utf-8') as fh:
            rec = json.load(fh)
    except (GateError, OSError, ValueError) as e:
        return fail(f'실행 폴더를 쓸 수 없다: {e}')
    if rec.get('run_id') != run_id or rec.get('session') != session:
        return fail(f'inputs.json 의 run_id·세션({rec.get("run_id")}, {rec.get("session")})이 이 실행과 다르다')
    diff = _moved(run_dir, session, rec)
    if diff:
        return fail('고정한 입력이 바뀌었다: ' + ', '.join(diff))
    pinned = {rel: rec['files'].get(rel) for rel in inputs(session)}
    html = html_path(run_dir, session)
    approved_news, native_result = None, None
    if native:
        from scripts.japan import native_handoff as H
        from pathlib import Path

        bundle = Path(run_dir) / H.STAGED
        try:
            pair, pages, news = H.verify(run_dir, session, bundle)
            approved_news = os.path.join(run_dir, H.APPROVED_NEWS)
            _write_atomic(approved_news, news)
            Path(html).write_bytes(pages["ko"])
            native_result = {"pair_sha256": sha256((bundle / "pair.json").read_bytes()),
                             "ja_sha256": sha256(pages["ja"]), "news_sha256": sha256(_read(approved_news))}
        except (OSError, KeyError, ValueError) as e:
            return fail(f'일본어 원본 발행 자료: {e}')
    if not os.path.exists(html):
        return fail(f'조립본 {html} 이 없다')
    bad, _, _ = research_problems(run_dir, rec)
    if bad:
        return fail('연구 원장 사본: ' + ' / '.join(bad))
    research_before = research_copy(run_dir)
    if commands is None:
        news_arg = {'approved_news': approved_news} if native else {}
        cmds = gate_commands(run_dir, session, html, require_macro_view='previous_daily' in rec,
                             **news_arg)
        if native:
            opts = [sys.executable, os.path.join(HERE, 'check_readability.py'), '--strict', str(bundle / 'ja.html')]
            cmds.append(('check_ja_readability', opts))
    else:
        cmds = commands(run_dir, session, html)
    results, before = [], None
    for i, (name, argv) in enumerate(cmds):
        r = subprocess.run(argv, capture_output=True, text=True, cwd=REPO)
        results.append({'name': name, 'exit': r.returncode})
        text = (r.stdout + r.stderr).strip()
        log.append(f'[{name}] exit {r.returncode}' + (f'\n{text}' if text else ''))
        if i == 0:
            if r.returncode:
                return fail('조판이 실패했다')
            # 조판이 글을 고쳐 쓴 뒤의 바이트가 검사받는 바이트다. 입력은 조판 직후에도 고정값과 직접 견준다
            moved = _moved(run_dir, session, rec)
            if moved:
                return fail('조판 중 고정한 입력이 바뀌었다: ' + ', '.join(moved))
            before = sha256(_read(html))
    if any(x['exit'] for x in results):
        return fail('게이트 위반: ' + ', '.join(x['name'] for x in results if x['exit']))
    page = _read(html)
    if native and (page != pages["ko"] or sha256((bundle / "ja.html").read_bytes()) != native_result["ja_sha256"]
                   or sha256(_read(approved_news)) != native_result["news_sha256"]
                   or sha256((bundle / "pair.json").read_bytes()) != native_result["pair_sha256"]):
        return fail('검수된 두 판 또는 뉴스 자료가 검사 중 바뀌었다')
    moved = _moved(run_dir, session, rec)
    if moved or sha256(page) != before:
        return fail('게이트를 도는 사이 조립본이나 입력이 바뀌었다' + (': ' + ', '.join(moved) if moved else ''))
    title, summary = title_summary(page.decode('utf-8'))
    if not title or not summary:
        return fail('조립본에 <title> 이나 meta description 이 없다')
    # 게이트는 원장을 읽기만 한다 — 전후 바이트가 같아야 하고, 그 바이트가 고정 커밋 원장 + 덧붙임일 때만 기록한다
    try:
        same = research_copy(run_dir) == research_before
    except GateError:
        same = False
    bad, research_sha, research_new = research_problems(run_dir, rec)
    if not same or bad:
        return fail('게이트를 도는 사이 원장 사본이 바뀌었거나 검증에 실패했다' + (': ' + ' / '.join(bad) if bad else ''))
    rel = inputs(session)
    _write_atomic(out, {
        'run_id': run_id, 'session': session, 'input_commit': rec.get('input_commit'),
        'html_sha256': sha256(page), 'snapshot_sha256': pinned[rel[0]], 'news_sha256': pinned[rel[1]],
        'telegram_sha256': adopted_telegram(run_dir, session), 'stock_news_sha256': pinned[rel[3]],
        'title': title, 'summary': summary,
        'research_sha256': research_sha, 'research_evidence': research_new,
        'gates': results, 'verdict': 'pass',
        **({'native': native_result} if native else {}),
        'finished_at': datetime.datetime.now(datetime.timezone.utc).isoformat()})
    log.append(f'{"양국어 발행 검사" if native else "다섯 게이트"} 통과 — {out}')
    text = '\n'.join(log)
    with open(os.path.join(run_dir, 'gates.log'), 'w', encoding='utf-8') as fh:
        fh.write(text + '\n')
    return True, text


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-dir', required=True)
    ap.add_argument('--session', required=True)
    ap.add_argument('--root', default='.')
    ap.add_argument('--pin', action='store_true', help='HEAD 의 입력을 실행 폴더에 고정한다(작성자를 부르기 전에 한 번)')
    ap.add_argument('--native', action='store_true', help='이 실행에 승인된 일본어 원본과 한국어판을 검사한다')
    ap.add_argument('--invalidate', metavar='REASON', help='통과 기록을 지운다(작성자에게 되돌릴 때)')
    args = ap.parse_args(argv)
    args.run_dir = os.path.abspath(args.run_dir)     # 게이트는 cwd=REPO 에서 돈다
    if args.invalidate is not None:
        try:
            check_run_id(args.run_dir, args.session)
        except GateError as e:
            print(e, file=sys.stderr)
            return 2
        invalidate(args.run_dir, args.invalidate)
        print(f'통과 기록 무효 — {args.invalidate}')
        return 0
    if args.pin:
        try:
            rec = pin(os.path.abspath(args.root), args.run_dir, args.session)
        except GateError as e:
            print(e, file=sys.stderr)
            return 2
        for rel, h in rec['files'].items():
            print(f'{rel}: {h[:12] if h else "없음"}')
        print(f'입력 고정 — HEAD {rec["input_commit"][:10]} → {os.path.join(args.run_dir, "root")}')
        return 0
    ok, text = run_gates(args.run_dir, args.session, native=args.native)
    print(text, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

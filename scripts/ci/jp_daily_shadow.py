#!/usr/bin/env python3
"""Write and check a private Japan daily draft from one committed input snapshot."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ''):
    sys.path.insert(0, str(ROOT))
from scripts import build_japan_daily, jp_daily_gates
from scripts.common import judgment, research_ledger
from scripts.research_ledger import template
from scripts.prepub import bundle

WRITER_SPEC = '.claude/agents/japan-daily-writer.md'
REFERENCES = (WRITER_SPEC, '.claude/DESK_REPORT.md', '.claude/agents/STYLE_EXEMPLARS.md',
              '.claude/agents/brief-report-writer.md', 'scripts/scan_translationese.py',
              'scripts/us/prose_swap.py', 'scripts/us/translationese.py',
              'scripts/common/research_gate.py')
ATTEMPTS = 4


class ShadowError(RuntimeError):
    pass


def output_names(session):
    return f'jpd_{session}.body.html', f'jpd_{session}.meta.json'


def _command(arguments, *, timeout=90):
    return subprocess.run([sys.executable, *arguments], cwd=ROOT,
                          capture_output=True, text=True, timeout=timeout)


def _object(path):
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise ShadowError(f'JSON 객체가 필요하다: {path.name}')
    return data


def prepare(source, session, input_commit, out):
    """Freeze the sources, and give the writer copies separate from the verifier."""
    if datetime.date.fromisoformat(session).isoformat() != session:
        raise ShadowError('거래일은 YYYY-MM-DD 형식으로 지정한다')
    out.mkdir(parents=True, mode=0o700)
    author = out / 'author'
    run_dir = out / f'jpd-{session}-{int(time.time())}-{secrets.randbelow(1000000000)}'
    jp_daily_gates.pin(str(source), str(run_dir), session, input_commit=input_commit)
    snapshot = build_japan_daily.snapshot_path(run_dir / 'root', session)
    prev = _object(snapshot).get('prev_session')
    if not isinstance(prev, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', prev):
        raise ShadowError('수집 자료에 직전 거래일이 없다')
    result = _command(['scripts/build_japan_daily.py', 'diag', '--session', session,
                       '--root', str(run_dir / 'root')])
    if result.returncode:
        raise ShadowError(f'수집 자료 확인 실패\n{result.stdout}{result.stderr}')
    shutil.copytree(run_dir / 'root', author / 'inputs')
    for rel in REFERENCES:
        dst = author / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dst)
    previous = jp_daily_gates._blob(str(source), input_commit, f'japan/daily/{prev}.html')
    if previous is not None:
        (out / 'previous.html').write_bytes(previous)
        (author / 'previous.html').write_bytes(previous)
    (author / 'diag.txt').write_text(result.stdout.replace(str(run_dir / 'root'), 'inputs'),
                                      encoding='utf-8')
    return run_dir, author


def codex_author(author, prompt, log, model, timeout, *, run=subprocess.run):
    env = {key: value for key, value in os.environ.items()
           if key in {'HOME', 'PATH', 'USER', 'LOGNAME', 'TMPDIR', 'LANG', 'LC_ALL', 'CODEX_HOME'}}
    pinned = Path.home() / '.codex-pinned/bin/codex'
    cli = os.environ.get('REPORT_CODEX_BIN') or (str(pinned) if pinned.is_file() else 'codex')
    args = [cli, 'exec', '--ignore-user-config', '--ignore-rules', '--sandbox', 'workspace-write',
            '--skip-git-repo-check', '--ephemeral', '--color', 'never', '--model', model,
            '-c', 'model_reasoning_effort="medium"', '-c', 'web_search="disabled"',
            '-c', 'sandbox_workspace_write.exclude_tmpdir_env_var=true',
            '-c', 'sandbox_workspace_write.exclude_slash_tmp=true', '-']
    with log.open('w', encoding='utf-8') as stream:
        result = run(args, input=prompt, cwd=author, env=env, text=True, stdout=stream,
                     stderr=subprocess.STDOUT, timeout=timeout)
    if result.returncode:
        raise ShadowError(f'Codex 작성 실패 (exit {result.returncode}). 기록: {log}')


def copy_output(session, author, run_dir):
    sources = [author / name for name in output_names(session)]
    for path in sources:
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            raise ShadowError(f'작성 결과가 없거나 일반 파일이 아니다: {path.name}')
    for path in sources:
        shutil.copyfile(path, run_dir / path.name)


def append_research(run_dir, session, records, *, now=None):
    cycle_id = f'jp-{session}-cycle'
    if (not isinstance(records, list) or not records or not all(isinstance(row, dict) for row in records)
            or records[-1].get('type') != 'cycle' or records[-1].get('id') != cycle_id
            or any(row.get('type') not in {'hypothesis', 'review'} for row in records[:-1])
            or sum(row.get('type') == 'hypothesis' for row in records) > 2):
        raise ShadowError(f'연구 인계는 가설 최대 2개, 복기, 마지막에 {cycle_id} cycle 한 개를 받는다')
    evidence_root = run_dir / 'root'
    path = f'japan/data/daily/candidate/{session}.json'
    snapshot = evidence_root / path
    observed = _object(snapshot).get('ran_at')
    if not isinstance(observed, str):
        raise ShadowError('연구 인계에 필요한 수집 시각이 없다')
    source = {'id': 'source1', 'path': str(snapshot), 'provenance': path,
              'published_at': observed, 'observed_at': observed}
    ledger = evidence_root / 'research/jp'
    with tempfile.TemporaryDirectory(prefix='jp-research-', dir=run_dir) as stage:
        target = Path(stage)
        if ledger.is_dir():
            shutil.copytree(ledger, target, dirs_exist_ok=True)
        for row in records:
            research_ledger.append_record(
                target, row | {'market': 'jp', 'report_date': session, 'data_cutoff': observed,
                               'sources': [source]},
                now=now,
            )
        validated = research_ledger.read_records(target)
        shutil.copytree(target, ledger, dirs_exist_ok=True)
    return validated


def research_handoff(run_dir, author, out, session, model, timeout):
    files = ('.claude/TRADER_LEARNING.md', '.claude/RESEARCH_WORKFLOW.md',
             '.claude/JAPAN_DAILY_ORCHESTRATOR.md', 'research/README.md')
    for rel in files:
        dst = author / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dst)
    shapes = []
    for kind in ('hypothesis', 'review', 'cycle'):
        shape = template(kind, 'jp')
        shapes.append({k: value for k, value in shape.items()
                       if k not in {'market', 'report_date', 'data_cutoff', 'sources'}})
    (author / 'research-templates.json').write_text(
        json.dumps(shapes, ensure_ascii=False, indent=2), encoding='utf-8')
    prompt = f"""일본 일간 {session}의 연구 인계만 한다. .claude/JAPAN_DAILY_ORCHESTRATOR.md STEP 1.5,
.claude/TRADER_LEARNING.md의 Research handoff, .claude/RESEARCH_WORKFLOW.md를 따른다.
inputs/의 당일 수집 후보와 기존 일본 연구 기록만 근거로 쓴다. 기존 기록은 고치지 않는다.
research-templates.json과 같은 형태로 research-records.json에 레코드 배열을 쓴다.
0-2개 가설, 판정 가능한 열린 가설의 복기, jp-{session}-cycle 순서다.
market/report_date/data_cutoff/sources는 호출자가 당일 후보로 채운다. 이 근거 id는 source1이다.
시장 기대를 모르면 unknown, 오늘 자료만으로 성과를 검증할 수 없으면 unavailable을 쓴다.
근거가 부족하면 억지로 가설을 만들지 않는다. 파일을 썼으면 종료한다.
"""
    path = author / 'research-records.json'
    for attempt in range(1, 3):
        path.unlink(missing_ok=True)
        codex_author(author, prompt, out / f'research-{attempt}.log', model, timeout)
        try:
            if not path.is_file() or path.is_symlink():
                raise ShadowError('작성자가 연구 인계 파일을 내지 않았다')
            records = append_research(run_dir, session, json.loads(path.read_bytes()))
        except (ValueError, OSError, ShadowError) as exc:
            if attempt == 2:
                raise
            prompt += f'\n이전 인계를 다시 작성한다. 검증 실패: {exc}'
        else:
            break
    ledger = run_dir / 'root/research/jp/ledger.jsonl'
    copy = author / 'inputs/research/jp/ledger.jsonl'
    copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ledger, copy)
    last = records[-1]
    return (f'연구 인계: {last["id"]}. 가설 id 전부는 작성한 research-records.json의 마지막 cycle과 '
            'inputs/research/jp/ledger.jsonl의 복기에서 확인한다. 수치 문턱을 본문에 옮기지 않는다.')


def _assemble(run_dir, session, html):
    body, meta = output_names(session)
    return _command([
        'scripts/build_japan_daily.py', 'assemble', '--session', session,
        '--root', str(run_dir / 'root'), '--body', str(run_dir / body),
        '--meta', str(run_dir / meta), '--out', str(html),
    ])


def _gates(run_dir, session):
    return _command(['scripts/jp_daily_gates.py', '--session', session,
                     '--run-dir', str(run_dir)])


def make_bundle(out, source, run_dir, session, input_commit, html):
    notes = out / 'previous.html'
    if judgment.required(session):
        research = (run_dir / 'root/research/jp/ledger.jsonl').read_text(encoding='utf-8')
        context = [json.loads(line) for line in research.splitlines()]
        same_session = [row for row in context if row['report_date'] == session]
        previous = notes.read_text(encoding='utf-8') if notes.is_file() else ''
        notes = out / 'jp-review-notes.md'
        notes.write_text(previous + '\n\n=== 당일 시장 판단의 검증된 기록 ===\n' +
                         json.dumps(same_session, ensure_ascii=False, indent=2), encoding='utf-8')
    folder = out / 'bundle'
    manifest = bundle.build(str(source), 'jp', session, str(html), str(folder),
                            notes_path=notes if notes.is_file() else None, data_commit=input_commit)
    if judgment.required(session):
        prompt = folder / 'prompt.txt'
        with prompt.open('a', encoding='utf-8') as stream:
            stream.write('\nresearch_notes.md 의 「당일 시장 판단의 검증된 기록」 아래는 전날 글과 별개다. '
                         '이 실행의 당일 근거와 대조해 연구 기록을 지면에 옮기며 뜻이 달라진 문장이 있는지 확인한다.\n')
        manifest['files']['prompt.txt'] = jp_daily_gates.sha256(prompt.read_bytes())
        (folder / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                                             encoding='utf-8')
    gate_result = _object(run_dir / 'gates.json')
    if gate_result.get('verdict') != 'pass' or gate_result.get('html_sha256') != manifest['source_html_sha256']:
        raise ShadowError('검사를 통과한 글과 검토할 초안의 해시가 다르다')
    return manifest


def draft(source, session, input_commit, out, model, timeout):
    run_dir, author = prepare(source, session, input_commit, out)
    body, meta = output_names(session)
    handoff = research_handoff(run_dir, author, out, session, model, timeout) if judgment.required(session) else ''
    html = Path(jp_daily_gates.html_path(str(run_dir), session))
    brief = f"""일본 시장 일간 마감브리프 세션 {session} 비공개 시험이다.
{WRITER_SPEC}와 그 지침이 요구하는 문체 자료, diag.txt를 읽는다.
고정 근거는 inputs/ 아래에 있고 previous.html은 흐름 참고용이다. 필요한 JSON 항목만 추려 읽는다.
기사 국문 요약을 쓰거나 뉴스로 고르기 전에 일본어 원제목과 같은 날 같은 사건의 제목을 대조한다.
「목표를 밑도는 추세」는 진행 중인 전망이다. 이미 미달했다고 쓰지 않는다. 수집 요약이 시점이나
종목 표기를 틀렸으면 그 자리표시는 빼고 정확한 근거를 쓴다. 근거가 없는 업종·금리의 인과는 만들지 않는다.
현재 디렉터리에 {body}와 {meta} 두 파일을 쓰고 작성자 마감 점검 뒤 종료한다. 조립과 정량 검사는 별도 프로세스가 맡는다.
"""
    prompt = brief = f"{brief}\n{handoff}"
    views_returned = False
    for attempt in range(1, ATTEMPTS + 1):
        codex_author(author, prompt, out / f'author-{attempt}.log', model, timeout)
        copy_output(session, author, run_dir)
        result = _assemble(run_dir, session, html)
        assembled = not result.returncode
        if assembled:
            result = _gates(run_dir, session)
        findings = result.stdout + result.stderr
        violations = (line for line in findings.splitlines() if line.startswith('  - '))
        views_failed = result.returncode and any(
            marker in line for line in violations for marker in
            ('data-tg', '견해·시장 의견', '텔레그램 요약과 겹친다'))
        if views_failed and (views_returned or attempt == ATTEMPTS):
            target = html if assembled else run_dir / body
            strip = _command(['scripts/tg_news.py', 'strip', '--html', str(target)])
            if strip.returncode:
                raise ShadowError('검사에 실패한 견해 절을 뺄 수 없다')
            result = _gates(run_dir, session) if assembled else _assemble(run_dir, session, html)
            if not assembled and not result.returncode:
                result = _gates(run_dir, session)
            findings = result.stdout + result.stderr
        views_returned = views_returned or views_failed
        (out / f'gates-{attempt}.log').write_text(findings, encoding='utf-8')
        if not result.returncode:
            manifest = make_bundle(out, source, run_dir, session, input_commit, html)
            print(f'Japan daily shadow: draft and gates ready for independent review ({manifest["request_id"]})')
            return out / 'bundle'
        prompt = f'{brief}\n이전 작성 파일을 아래 조립·검사 결과에 맞게 수정한다.\n{findings[-8000:]}'
    raise ShadowError(f'일본 일간 초안이 작성 {ATTEMPTS}회 안에 검사를 통과하지 못했다. 기록: {out}')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT)
    parser.add_argument('--session', required=True)
    parser.add_argument('--input-commit', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--model', default='gpt-6.2-sol')
    parser.add_argument('--timeout', type=int, default=420)
    args = parser.parse_args(argv)
    try:
        draft(args.source.resolve(), args.session, args.input_commit, args.out.resolve(),
              args.model, args.timeout)
    except (ShadowError, jp_daily_gates.GateError, bundle.BundleError, OSError, ValueError,
            subprocess.SubprocessError) as exc:
        print(f'Japan daily shadow: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

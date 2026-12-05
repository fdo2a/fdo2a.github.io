"""일본 일간 연구 원장 = 실행의 산출물 (2026-12-04, 설계 「일본 일간」 ①-⑥).

① `--pin` 이 고정 커밋의 `research/jp/` 를 `D/root/research/jp/` 에 꺼낸다(`inputs.json` 의 `files` 밖)
② 리서치 인계가 그 사본에만 덧붙인다(여기서는 `append_record` 로)
③ 래퍼가 게이트 전후 사본을 견주고, 고정 커밋 원장이 사본의 앞머리·검증 통과일 때만 `gates.json` 에 해시를 적는다
④ 발행기가 그 바이트를 `research/jp/` 에 쓰고 manifest·`written`·`verify-head` 에 넣는다
⑤ 시작 가드가 실패한 발행의 원장·evidence 를 `written` 으로 설명하고 되돌린다
git 동작은 전부 임시 저장소 + 가짜 origin(`jpd_git`)."""
import hashlib
import json
import sys

import jp_daily_gates as JG
import publish_japan_daily as PUB
from japan.tests import jpd_git as G
from japan.tests.jpd_git import S
from japan.tests.test_jpd_clean_start import guard
from japan.tests.test_jpd_publish_run import ALL_OK, CAND, NEWS, OK, TGF, cand, page, run_dir, stub, tgdata
from scripts.common import research_ledger as L

LED = 'research/jp/ledger.jsonl'
EV = 'research/jp/evidence/'
NOW = f'{S}T09:00:00+00:00'


def sha(b):
    return hashlib.sha256(b).hexdigest()


def _hyp(src, hid, day):
    return dict(id=hid, type='hypothesis', market='jp', report_date=day, data_cutoff=f'{day}T07:30:00+00:00',
                sources=[dict(id='s', path=str(src), provenance='snapshot', published_at=f'{day}T07:00:00+00:00',
                              observed_at=f'{day}T07:30:00+00:00')],
                stage='insight', title='t', question='q', expectation=dict(kind='unknown', description='없음'),
                observation='o', our_view='v', difference='d', mechanism='m', alternative='a', support='s',
                invalidation='i', test_start_at='2026-11-20T06:00:00+00:00', deadline='2026-11-25T06:00:00+00:00',
                execution_status='watch')


def _seed_ledger(tmp_path):
    """고정 커밋에 들어 있을 원장 — 11/17 가설 하나(레포 파일로 넘긴다)."""
    root = tmp_path / 'seedledger'
    src = tmp_path / 'ev1.txt'
    src.write_text('11/17 snapshot', encoding='utf-8')
    L.append_record(root, _hyp(src, 'jp-h-1117', '2026-11-17'), now='2026-11-17T09:00:00+00:00')
    files = {LED: (root / 'ledger.jsonl').read_text(encoding='utf-8')}
    for p in (root / 'evidence').iterdir():
        files[EV + p.name] = p.read_text(encoding='utf-8')
    return files


def _repo(tmp_path, ledger=True):
    files = {CAND: cand(), NEWS: '{"items": []}\n', TGF: tgdata(True)}
    if ledger:
        files.update(_seed_ledger(tmp_path))
    return G.setup(tmp_path, files=files)


def _handoff(tmp_path, d):
    """리서치 인계 — 사본 원장에 그날 가설 하나 + cycle(직전 가설은 unresolved)."""
    src = tmp_path / 'ev2.txt'
    src.write_text('11/18 snapshot', encoding='utf-8')
    root = d / 'root' / 'research' / 'jp'
    L.append_record(root, _hyp(src, 'jp-h-1118', S), now=NOW)
    L.append_record(root, dict(id=f'jp-{S}-cycle', type='cycle', market='jp', report_date=S,
                               data_cutoff=f'{S}T07:30:00+00:00', sources=[], central_questions=['q'],
                               candidate_ids=['jp-h-1118'], reviewed_ids=[],
                               unresolved=[{'hypothesis_id': 'jp-h-1117', 'reason': '기한 전'}]), now=NOW)
    return sha(src.read_bytes())


def _gate(d, commands=ALL_OK):
    (d / f'jpd_{S}.html').write_text(page(), encoding='utf-8')
    ok, log = JG.run_gates(str(d), S, commands=commands)
    if ok:
        G.prepub_record(d)                                 # 발행 전 검토를 끝낸 판(2026-12-03 jp-prepub)
    return ok, log


def test_pin_copies_the_ledger_outside_the_pinned_files(tmp_path):
    _, _, clone = _repo(tmp_path)
    d = run_dir(clone)
    JG.pin(str(clone), str(d), S)
    rec = json.loads((d / 'inputs.json').read_text())
    assert (d / 'root' / LED).read_bytes() == (clone / LED).read_bytes()
    assert LED not in rec['files']
    assert rec['research']['ledger_sha256'] == sha((clone / LED).read_bytes())
    assert len(rec['research']['evidence']) == 1


def test_appended_copy_is_recorded_published_and_verified(tmp_path):
    _, _, clone = _repo(tmp_path)
    d = run_dir(clone)
    JG.pin(str(clone), str(d), S)
    new_ev = _handoff(tmp_path, d)
    ok, log = _gate(d)
    assert ok, log
    g = json.loads((d / 'gates.json').read_text())
    copy = (d / 'root' / LED).read_bytes()
    assert g['research_sha256'] == sha(copy) and g['research_evidence'] == [new_ev]
    assert PUB.main(['--root', str(clone), '--run-dir', str(d), '--run-id', d.name]) == 0
    man = (d / 'manifest.txt').read_text().split()
    assert LED in man and EV + new_ev in man
    assert (clone / LED).read_bytes() == copy
    pub = json.loads((d / 'publish.json').read_text())
    assert pub['written'][LED] == sha(copy)
    # 발행 기록이 해시를 싣고, 발행 뒤 재검사(load_research)가 그 앞머리를 읽는다
    import check_japan_daily as CJ
    runs = json.loads((clone / 'japan' / 'data' / 'daily' / 'runs' / f'{S}.json').read_text())
    assert runs['research_sha256'] == sha(copy)
    assert [r['id'] for r in CJ.load_research(clone, S)['records']][-1] == f'jp-{S}-cycle'
    G.git(clone, 'add', '--', *man)
    assert PUB.main(['check-staged', '--root', str(clone), '--run-dir', str(d)]) == 0
    G.git(clone, 'commit', '-q', '-m', f'Add JP daily [{S}]')
    assert PUB.main(['verify-head', '--root', str(clone), '--run-dir', str(d)]) == 0
    assert L.read_records(clone / 'research' / 'jp')[-1]['id'] == f'jp-{S}-cycle'


def test_verify_head_refuses_a_ledger_not_matching_the_record(tmp_path):
    _, _, clone = _repo(tmp_path)
    d = run_dir(clone)
    JG.pin(str(clone), str(d), S)
    _handoff(tmp_path, d)
    assert _gate(d)[0]
    assert PUB.main(['--root', str(clone), '--run-dir', str(d), '--run-id', d.name]) == 0
    man = (d / 'manifest.txt').read_text().split()
    (clone / LED).write_bytes((clone / LED).read_bytes() + b'\n')
    G.git(clone, 'add', '--', *man)
    G.git(clone, 'commit', '-q', '-m', f'Add JP daily [{S}]')
    assert PUB.main(['verify-head', '--root', str(clone), '--run-dir', str(d)]) == 4


def test_session_without_any_ledger_records_null(tmp_path):
    _, _, clone = _repo(tmp_path, ledger=False)
    d = run_dir(clone)
    JG.pin(str(clone), str(d), S)
    assert _gate(d)[0]
    g = json.loads((d / 'gates.json').read_text())
    assert g['research_sha256'] is None and g['research_evidence'] == []
    assert PUB.main(['--root', str(clone), '--run-dir', str(d), '--run-id', d.name]) == 0
    assert not any(x.startswith('research/') for x in (d / 'manifest.txt').read_text().split())


def test_copy_that_rewrote_the_pinned_ledger_fails_the_wrapper(tmp_path):
    _, _, clone = _repo(tmp_path)
    d = run_dir(clone)
    JG.pin(str(clone), str(d), S)
    led = d / 'root' / LED
    led.write_bytes(led.read_bytes().replace(b'"title":"t"', b'"title":"x"'))
    ok, log = _gate(d)
    assert not ok and '앞머리가 아니다' in log and not (d / 'gates.json').exists()


def test_broken_copy_fails_validation(tmp_path):
    _, _, clone = _repo(tmp_path)
    d = run_dir(clone)
    JG.pin(str(clone), str(d), S)
    led = d / 'root' / LED
    led.write_bytes(led.read_bytes() + b'{"id": "junk"}\n')
    ok, log = _gate(d)
    assert not ok and '검증 실패' in log


def test_a_gate_that_writes_the_ledger_fails_the_wrapper(tmp_path):
    _, _, clone = _repo(tmp_path)
    d = run_dir(clone)
    JG.pin(str(clone), str(d), S)
    _handoff(tmp_path, d)
    touch = [sys.executable, '-c', f'open({str(d / "root" / LED)!r}, "ab").write(b"")\n'
             f'import os; os.makedirs({str(d / "root" / "research" / "jp" / "evidence")!r}, exist_ok=True)\n'
             f'open({str(d / "root" / EV) + "0" * 64!r}, "wb").write(b"x")']
    ok, log = _gate(d, commands=stub(OK, touch, OK, OK, OK))
    assert not ok and not (d / 'gates.json').exists()


def test_publisher_refuses_when_the_repo_ledger_moved_on(tmp_path):
    _, _, clone = _repo(tmp_path)
    d = run_dir(clone)
    JG.pin(str(clone), str(d), S)
    _handoff(tmp_path, d)
    assert _gate(d)[0]
    (clone / LED).write_bytes(b'{"other": 1}\n')
    assert PUB.main(['--root', str(clone), '--run-dir', str(d), '--run-id', d.name]) == 4


def test_clean_start_reverts_a_failed_publish_of_the_ledger(tmp_path):
    _, seed, clone = _repo(tmp_path)
    d = run_dir(clone)
    JG.pin(str(clone), str(d), S)
    new_ev = _handoff(tmp_path, d)
    assert _gate(d)[0]
    assert PUB.main(['--root', str(clone), '--run-dir', str(d), '--run-id', d.name]) == 0
    assert (clone / (EV + new_ev)).exists()
    G.acquire(clone)
    r = guard(clone)
    assert r.returncode == 0, r.stderr + r.stdout
    assert G.status(clone) == '' and G.head(clone) == G.head(seed)
    assert not (clone / (EV + new_ev)).exists()


def test_clean_start_refuses_a_hand_edited_ledger(tmp_path):
    _, _, clone = _repo(tmp_path)
    G.acquire(clone)
    (clone / LED).write_bytes((clone / LED).read_bytes() + b'{"hand": 1}\n')
    r = guard(clone)
    assert r.returncode == 3 and LED in r.stderr

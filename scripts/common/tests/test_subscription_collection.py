import json
from pathlib import Path

import pytest
from scripts.ci import subscription_collection as C

DAY = '2026-12-18'
REQ = dict(task='us', day=DAY, prev='', extra=None, refresh=False, base='1'*40, nonce='a'*32)
PATH = f'data/news/{DAY}.json'
DATA = dict(report_date=DAY, items=[dict(summary_ko='검증한 자료다.')])

def test_only_expected_dated_summary_files(tmp_path):
    assert C.validate(REQ, PATH, json.dumps(DATA).encode())
    for name in ('data/news/../news/'+DAY+'.json', PATH.replace('18','17'), 'kr/'+PATH,
                 '/'+PATH, 'scripts/ci/example.py', '_workspace/news/raw.txt'):
        with pytest.raises(ValueError):
            C.validate(REQ, name, json.dumps(DATA).encode())
    for bad in (dict(DATA, report_date='2026-12-17'), dict(DATA, items=[dict(body='raw')]),
                dict(DATA, items=[dict(summary_ko='가'*3000)]), {}):
        with pytest.raises(ValueError):
            C.validate(REQ, PATH, json.dumps(bad).encode())

def test_reply_bound_to_request_and_current_file(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    p = Path(PATH)
    p.parent.mkdir(parents=True)
    reply = C.bundle(REQ, 0, {PATH: (b'', json.dumps(DATA).encode())})
    with pytest.raises(ValueError):
        C.apply(dict(REQ, nonce='b'*32), reply)
    assert not p.exists()
    assert C.apply(REQ,reply)==0
    assert json.loads(p.read_bytes())==DATA
    p.write_text('newer')
    with pytest.raises(ValueError):
        C.apply(REQ,reply)
    assert p.read_text()=='newer'

def test_request_fields_are_not_commands():
    C.check(REQ)
    for bad in (dict(task='../../test'),dict(base='branch'),dict(day='--help'),dict(extra={'script':'x'}),
                dict(task='stocks',prev=DAY,extra=[['id','../../name','x']])):
        with pytest.raises(ValueError):
            C.check(dict(REQ, **bad))

def test_no_paid_model_credentials_in_collectors():
    root=Path(__file__).resolve().parents[3]
    for f in ('collect-market-data','collect-kr-data','collect-japan-news','collect-japan-daily','region-shadow'):
        y=(root/'.github/workflows'/f'{f}.yml').read_text()
        assert 'ANTHROPIC_' not in y and 'anthropic>=' not in y and 'id-token: write' not in y
        assert 'COLLECT_DISPATCH_TOKEN' in y and 'CODEX_REPORT_AUTH' not in y


def test_queued_daily_job_gets_its_own_execution_window(monkeypatch):
    clock = [0]
    monkeypatch.setattr(C.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(C.time, 'sleep', lambda seconds: clock.__setitem__(0, clock[0] + seconds))

    def api(path, body=None, binary=False):
        if path.endswith('/dispatches'):
            return {}
        if '/runs?' in path:
            return {'workflow_runs': [{'id': 1, 'display_title': 'collect-'+REQ['nonce']}]}
        assert path == 'runs/1'
        return {'status': 'pending' if clock[0] < 950 else 'in_progress'}

    monkeypatch.setattr(C, 'api', api)
    with pytest.raises(TimeoutError):
        C.dispatch(REQ)
    assert clock[0] == 950 + 840

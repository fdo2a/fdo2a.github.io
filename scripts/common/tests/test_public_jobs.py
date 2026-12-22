import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("name", ["ja-due", "jp-shadow-inputs"])
def test_public_job_scope(name):
    text = (ROOT/'.github/workflows'/f'{name}.yml').read_text()
    doc = yaml.safe_load(text)
    assert doc['permissions'] in ({}, {'contents':'read'})
    assert all(k not in text for k in ['CODEX_AUTH', 'DEPLOY_KEY', 'WRITER_PAT', 'upload-artifact', 'pull_request'])
    for job in doc['jobs'].values():
        assert job['runs-on'] == 'ubuntu-latest'
        if 'secrets.' in str(job):
            assert "github.ref == 'refs/heads/main'" in job['if']
        for step in job['steps']:
            if 'uses' in step:
                assert 'secrets.' not in str(step)
            assert '${{ inputs.' not in step.get('run', '')
    if name == 'jp-shadow-inputs':
        assert 'wait_for_kr.sh 4320' in text and 'routine_due.py jp-session' in text
        assert '.complete == true and .schema == 2 and .jgb_recollect == false' in text
    if name == 'ja-due':
        assert "steps.check.outcome != 'success' || steps.check.outputs.due != 'false'" in text
        assert doc[True]['schedule'] == [dict(cron='17 3,11,15,23 * * *')]


def test_public_collector_does_not_dispatch_frozen_items(tmp_path, monkeypatch):
    from scripts.ci import subscription_collection as c
    monkeypatch.chdir(tmp_path)
    day = '2026-12-21'
    path = Path('japan/data/daily')/(day+'.json')
    path.parent.mkdir(parents=True)
    path.write_text('{}')
    for task in ('jp', 'jp-tg'):
        assert not c.needs_worker(task, day, False)
    path.unlink()
    assert c.needs_worker('jp', day, False)
    p = Path('japan/data/telegram')/(day+'.json')
    p.parent.mkdir()
    p.write_text(json.dumps(dict(usable=True, report_date=day)))
    assert not c.needs_worker('jp-tg', day, False)
    assert c.needs_worker('jp-tg', '2026-12-22', False)
    assert c.needs_worker('weekly', day, True)
    for market in ('kr', 'us'):
        root = Path('kr/data' if market == 'kr' else 'data')
        (root/'telegram').mkdir(parents=True)
        file = root/'telegram'/f'{day}.json'
        file.write_text(json.dumps(dict(items=[{'summary_ko':'확인'}], channels={'A':{'status':'ok'}})))
        assert not c.needs_worker(market+'-tg', day, False)
        file.write_text('{}')
        assert c.needs_worker(market+'-tg', day, False)
    assert c.needs_worker('probe', '', False)


def test_translation_probe(tmp_path, monkeypatch):
    from scripts.ci import ja_due as j
    from types import SimpleNamespace
    path = 'posts/2026-12-20.html'
    monkeypatch.setattr(j.r, 'scope_tree', lambda root: {path:'x'})
    monkeypatch.setattr(j.r, 'load_config', lambda root: SimpleNamespace(enabled = True, executor = 'cloud', start = j.r.date(2026,12,1)))
    monkeypatch.setattr(j.r.native_owner, 'paths', lambda root: set())
    pages={}
    monkeypatch.setattr(j.r.state, 'load_ledger', lambda root: ({'pages':pages}, None))
    assert j.due(tmp_path)
    pages[path]={'status':'published'}
    out = tmp_path/'ja'/path
    out.parent.mkdir(parents=True)
    out.touch()
    monkeypatch.setattr(j.r, 'inputs', lambda *a, **kw: SimpleNamespace(source_blob = 'x', deps={}, text_hash = 't', renderer = 'r'))
    monkeypatch.setattr(j.r.state, 'classify', lambda *a: 'fresh')
    assert not j.due(tmp_path)
    monkeypatch.setattr(j.r.state, 'classify', lambda *a: 'reassemble')
    assert j.due(tmp_path)


def test_snapshot_and_news_checks(tmp_path, monkeypatch):
    from scripts.ci import subscription_collection as c
    from scripts import fetch_japan_news

    monkeypatch.chdir(tmp_path)
    day = '2026-12-21'
    stocks = Path('japan/data/news/daily/stocks') / f'{day}.json'
    assert c.needs_worker('stocks', day, False)
    stocks.parent.mkdir(parents=True)
    stocks.write_text('{}')
    assert not c.needs_worker('stocks', day, False)
    monkeypatch.setattr(fetch_japan_news, 'pending_dates', lambda *a: [])
    assert not c.needs_worker('weekly', '', False)
    assert c.needs_worker('weekly', '', True)
    path = Path('data/news') / f'{day}.json'
    path.parent.mkdir(parents=True)
    stamp = dict(status='ok', as_of=day, required_ok=True, missing=[], empty='has_data')
    doc = dict(report_date=day, items=[dict(summary_ko='회사는 신규 공장 가동으로 생산량이 늘었다고 밝혔다.')],
               collect=stamp)
    path.write_text(json.dumps(doc))
    assert not c.needs_worker('us', day, False)
    stamp['required_ok'] = False
    path.write_text(json.dumps(doc))
    assert c.needs_worker('us', day, False)


def test_translation_check_without_installed_packages():
    import subprocess
    import sys

    output = subprocess.check_output([sys.executable, '-S', '-m', 'scripts.ci.ja_due'],
                                     cwd=ROOT, text=True)
    assert output.strip() in ('due=true', 'due=false')

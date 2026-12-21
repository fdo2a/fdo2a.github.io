import json
from pathlib import Path
import shutil

import pytest

from scripts.ci import us_daily_delivery as delivery
from scripts.ci.report_handoff import Hold
from scripts.us import daily_research as live

DAY = '2026-12-15'


@pytest.fixture
def tree(tmp_path):
    for rel in ('config/us_research_close_proof.json', 'data/market_holidays.json',
                'data/history/market.jsonl', 'data/market_data.json', 'research/us/ledger.jsonl'):
        path = tmp_path/rel
        path.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(rel, path)
    rows = list(map(json.loads, (tmp_path/'data/history/market.jsonl').read_text().splitlines()))
    current = next(x for x in rows if x['report_date'] == DAY)
    market = dict(report_date=DAY, complete=True)
    for key in live.ASSETS:
        group, name = key.split('/', 1)
        market.setdefault(group, {})[name] = dict(last=current[group][name], date=DAY)
    (tmp_path/'data/market_data.json').write_text(json.dumps(market))
    return tmp_path


def test_real_stamped_comparison_and_history(tree):
    text = live.memo(tree, DAY)
    assert text == live.memo(tree, DAY)
    assert '엔비디아' in text and '전력설비' in text and '기술 업종' in text
    assert '20거래일' in text and '40거래일' in text and '60거래일' not in text
    assert '부호' in text and '판정' in text
    assert '우리 견해' not in text and 'rationale' not in text
    rows = live.prices(tree, DAY)
    assert not rows['2026-09-21']['dates']
    assert rows['2026-11-23']['dates']['memory']['Nvidia'] == '2026-11-23'
    assert max(rows) == DAY


def test_missing_or_changed_price_only_removes_affected_comparison(tree):
    f = tree/'data/market_data.json'
    x = json.loads(f.read_text())
    x['memory']['Nvidia']['date'] = '2026-12-14'
    f.write_text(json.dumps(x))
    text = live.memo(tree, DAY)
    assert '엔비디아' not in text and '전력설비' in text
    f = tree/'data/history/market.jsonl'
    rows = list(map(json.loads, f.read_text().splitlines()))
    next(x for x in rows if x['report_date']=='2026-11-23')['memory']['Nvidia'] += 1
    f.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    assert not live.prices(tree, DAY)['2026-11-23']['dates']


def test_new_case_and_inclusive_boundary(tree):
    h = next(r for r in map(json.loads, (tree/'research/us/ledger.jsonl').read_text().splitlines())
             if r['id']==live.NVDA_ID)
    assert not live.active(h, '2026-12-14')
    assert live.active(h, DAY) and live.active(h, '2026-12-18')
    assert not live.active(h, '2026-12-21')
    assert not live.active(dict(h, prospective=False), DAY)
    evidence = tree/'research/us/evidence'
    evidence.mkdir()
    h.update(id='next', sources=[{'id':'us_comparison_v1', 'sha256':'a'*64}])
    case = dict(target=['memory/Nvidia'], peer=['memory/Micron'], start='2026-12-14')
    for raw in ('{', json.dumps(dict(case, target=['other/text'])),json.dumps(dict(case,start=DAY))):
        name = delivery.digest(raw.encode())
        h['sources'][0]['sha256'] = name
        (evidence/name).write_text(raw)
        with pytest.raises(ValueError):
            live.cases(tree,h)
    raw = json.dumps(case)
    name = delivery.digest(raw.encode())
    h['sources'][0]['sha256'] = name
    (evidence/name).write_text(raw)
    assert live.cases(tree,h)[0]['target'] == case['target']


def test_notes_isolation_and_retry(tree, monkeypatch):
    original = 'unchanged input\n'
    combined = delivery.research_notes(tree, DAY, original, None)
    assert combined.startswith(original) and len(combined) > len(original)
    assert delivery.research_notes(tree, DAY, '', None) == ''
    parent = tree/'parent'
    parent.mkdir()
    (parent/'input.json').write_text(json.dumps(dict(notes=combined)))
    monkeypatch.setattr(live,'memo',lambda *args: 1/0)
    assert delivery.research_notes(tree, DAY, original, parent) == combined
    with pytest.raises(Hold):
        delivery.research_notes(tree, DAY, 'different', parent)
    assert delivery.research_notes(tree, DAY, original, None) == original
    monkeypatch.setattr(live,'memo',lambda *args: 'x'*50000)
    assert delivery.research_notes(tree, DAY, original, None) == original


def test_short_history_and_previously_closed_cases(tree):
    path = tree/'data/history/market.jsonl'
    rows = [r for r in map(json.loads, path.read_text().splitlines())
            if '2026-12-10' <= r['report_date'] <= DAY]
    path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    text = live.memo(tree, DAY)
    assert '엔비디아' in text and '거래일 시장 베타' not in text
    with (tree/'research/us/ledger.jsonl').open('a') as f:
        print(json.dumps(dict(type='review',status='closed',report_date='2026-12-14',
                              hypothesis_id=live.NVDA_ID)),file=f)
    assert '엔비디아' not in live.memo(tree, DAY)


def test_missing_proof_still_uses_dated_rows(tree):
    (tree/'config/us_research_close_proof.json').unlink()
    text = live.memo(tree, DAY)
    assert '엔비디아' in text and '거래일 시장 베타' not in text


def test_pre_registered_stock_pair_and_malformed_peer(tree):
    ledger = tree/'research/us/ledger.jsonl'
    h = next(r for r in map(json.loads, ledger.read_text().splitlines())
             if r['id']==live.NVDA_ID)
    case = dict(target=['memory/Seagate'],peer=['memory/Micron'],start='2026-12-14')
    evidence = tree/'research/us/evidence'
    evidence.mkdir()
    for idx, payload in enumerate((b'{', json.dumps(case).encode())):
        name = delivery.digest(payload)
        (evidence/name).write_bytes(payload)
        h.update(id=f'pair-{idx}', sources=[{'id':'us_comparison_v1', 'sha256':name}])
        with ledger.open('a') as f:
            print(json.dumps(h),file=f)
    text = live.memo(tree, DAY)
    assert text.count('시게이트의 수익률') == 1
    assert '마이크론 대비' in text
    assert '엔비디아' in text


def test_delivery_attaches_to_validated_packet(tree, tmp_path, monkeypatch):
    # Exercise the active start path without network, a lease, or a public write.
    d = delivery
    notes = tmp_path/'step1'
    notes.write_text('original')
    pin = 'a'*40
    monkeypatch.setattr(d.wire,'git',lambda *a:pin)
    monkeypatch.setattr(d.wire,'worker_version',lambda **kw:'b'*40)
    monkeypatch.setattr(d,'current',lambda req:None)
    monkeypatch.setattr(d.wire,'api',lambda *a:None)
    monkeypatch.setattr(d.submit,'upload',lambda *a:None)
    monkeypatch.setattr(d,'unpack',lambda root,c,dest:shutil.copytree(tree,dest,dirs_exist_ok=True))
    monkeypatch.setattr(d.daily,'build',lambda root,pin,day,cycle,text:
                        d.daily.encode(pin,day,cycle,'',{},text))
    checked = []
    monkeypatch.setattr(d.daily,'prepare',lambda dest,raw,checksum,*a: checked.append((raw,checksum)))
    folder = tmp_path/'first'
    d.start(folder, DAY, 'test', notes)
    raw = (folder/'input.json').read_bytes()
    assert checked == [(raw, d.digest(raw))]
    assert json.loads(raw)['notes'].startswith('original' + d.RESEARCH_MARKER)
    assert notes.read_text() == 'original'
    with monkeypatch.context() as limit:
        limit.setattr(d.daily,'MAX_PACKET_BYTES',len(raw)-1)
        d.start(tmp_path/'limited', DAY, 'test', notes)
        assert json.loads(checked.pop()[0])['notes'] == 'original'
    monkeypatch.setattr(d,'correction',lambda parent,review,day,pin,value:value)
    monkeypatch.setenv('US_DAILY_COMPARISON','off')
    d.start(tmp_path/'second',DAY,'test',notes,folder,tmp_path/'review')
    assert checked[0] == checked[1]
    assert d.research_notes(tree,DAY,'original',None) == 'original'


def test_no_use_of_close_outside_test_window(tree):
    h = next(r for r in map(json.loads, (tree/'research/us/ledger.jsonl').read_text().splitlines())
             if r['id']==live.NVDA_ID)
    assert not live.active(dict(h, deadline='2026-12-15T15:30:00-05:00'), DAY)
    assert not live.active(dict(h, test_start_at='2026-12-15T17:10:00-05:00'), DAY)


def test_cannot_inject_a_second_section(tree):
    with pytest.raises(Hold):
        delivery.research_notes(tree, DAY, 'test' + delivery.RESEARCH_MARKER, None)


def test_aliased_tree_and_malformed_hypothesis(tree):
    alias = tree.with_name(tree.name+'-alias')
    alias.symlink_to(tree, target_is_directory=True)
    h = next(r for r in map(json.loads, (tree/'research/us/ledger.jsonl').read_text().splitlines())
             if r['id']==live.NVDA_ID)
    raw = json.dumps(dict(start='2026-12-14', target=['memory/Micron'],peer=['memory/Seagate'])).encode()
    name = delivery.digest(raw)
    folder = tree/'research/us/evidence'
    folder.mkdir()
    (folder/name).write_bytes(raw)
    h.update(id='alias', sources=[{'id':'us_comparison_v1','sha256':name}])
    assert live.cases(alias,h)[0]['target']==['memory/Micron']
    with (tree/'research/us/ledger.jsonl').open('a') as f:
        print(json.dumps(dict(h, test_start_at='malformed')),file=f)
    assert '엔비디아' in live.memo(tree, DAY)


@pytest.mark.parametrize('enabled',[True,False])
def test_actual_revision_preserves_research(tmp_path, tree, monkeypatch, enabled):
    d = delivery
    if not enabled:
        monkeypatch.setenv('US_DAILY_COMPARISON','off')
    pin = 'a'*40
    notes = d.research_notes(tree,DAY,'input',None)
    parent = tmp_path/'mock-parent'
    parent.mkdir()
    raw = d.daily.encode(pin,DAY,'cycle','delta',{},notes)
    (parent/'input.json').write_bytes(raw)
    req = dict(key=DAY,pin=pin,kind='us',workflow='b'*40,deadline=d.time.time()+60)
    (parent/'request.json').write_text(json.dumps(req))
    draft = b'approved'
    approved = {'first.html':draft, 'draft.html':draft,
                'macro_next.json':json.dumps({'report_date':DAY}).encode()}
    status = dict(reviewer='codex', review_model="gpt-6.3-astra", section='us', date=DAY, state='reviewed', request_id='r',
                  draft_sha='hash',source_html_sha256=d.digest(draft))
    manifest = json.dumps(dict(data_commit=pin,request_id='r',source_html_sha256=d.digest(draft)))
    result = dict(status='reviewed',reviewer='codex', model="gpt-6.3-astra",request_id='r',draft_sha='hash',
                  manifest_sha256=d.digest(manifest.encode()),review='check')
    box = tmp_path/'review'
    (box/'bundle').mkdir(parents=True)
    for file, body in {'status.json':json.dumps(status), 'result.json':json.dumps(result),
                       'bundle/manifest.json':manifest, 'facts.md':'facts', 'review.md':'check',
                       'split.json':'{}','original.html':draft.decode()}.items():
        (box/file).write_text(body)
    monkeypatch.setattr(d,'current',lambda req:None)
    monkeypatch.setattr(d.wire,'lookup',lambda req:dict(id=42,status='completed'))
    monkeypatch.setattr(d.wire,'worker_version',lambda *a,**kw:None)
    monkeypatch.setattr(d.wire,'receive',lambda *a,**kw:{})
    monkeypatch.setattr(d,'candidate',lambda *a:(approved,{}))
    saved = d.research_notes(tree,DAY,'input',parent)
    rebuilt = d.daily.encode(pin,DAY,'cycle','delta',{},saved)
    revised = json.loads(d.correction(parent,box,DAY,pin,rebuilt))
    assert revised['notes']==notes
    assert d.daily.revision(revised)['parent_sha256']==d.digest(raw)

import json
from datetime import datetime
from pathlib import Path

from review import publish_watch as watch


def at():
    return datetime(2026, 12, 31, 20, 0, tzinfo=watch.KST)


def test_news_auth_is_one_fixed_event(monkeypatch):
    payloads = {
        'kr/data/kr_market_data.json': {'report_date': '2026-12-30'},
        'kr/data/news/2026-12-30.json': {'report_date': '2026-12-30', 'items': [
            {'title': 'private title', 'body_chars': 200, 'summary_note': '인증 실패 CodexUnavailable'}]},
    }
    monkeypatch.setattr(watch.V, '_git', lambda root, action, *args: b'' if action == 'ls-tree' else json.dumps(payloads[args[0].split(':', 1)[1]]).encode())
    state = watch.new_state('')
    watch.kr_news_auth_failure(state, '.', 'abc', at())
    watch.kr_news_auth_failure(state, '.', 'abc', at())
    events = state['events']
    assert len(events) == 1
    assert events[0]['kind'] == 'missing' and events[0]['key'] == 'kr-news:2026-12-30'
    assert 'private title' not in events[0]['text'] and 'CodexUnavailable' not in events[0]['text']


def test_news_auth_does_not_misread_normal_or_old_data(monkeypatch):
    market = {'report_date': '2026-12-30'}
    item = {'body_chars': 2, 'summary_note': '인증 실패 CodexUnavailable', 'summary_ko': 'valid'}
    payload = {'report_date': '2026-12-30', 'items': [item]}
    def show(root, action, *args):
        return b'' if action == 'ls-tree' else json.dumps(market if 'market_data' in args[0] else payload).encode()
    monkeypatch.setattr(watch.V, '_git', show)
    state = watch.new_state('')
    watch.kr_news_auth_failure(state, '.', 'abc', at())
    item.pop('summary_ko'); market['report_date'] = '2026-12-01';payload['report_date'] = '2026-12-01'
    watch.kr_news_auth_failure(state, '.', 'abc', at())
    market['report_date'] = '2026-12-30';payload['report_date'] = '2026-12-29'
    watch.kr_news_auth_failure(state, '.', 'abc', at())
    assert not state['events']


def test_news_auth_missing_or_invalid_input_is_ignored(monkeypatch):
    monkeypatch.setattr(watch.V, '_git', lambda *args: b'{invalid')
    state = watch.new_state('')
    watch.kr_news_auth_failure(state, '.', 'abc', at())
    assert not state['events']


def test_workflow_listens_to_kr_collection_without_changing_its_gate():
    root = Path(__file__).resolve().parents[3]
    watcher = (root / '.github/workflows/publish-watch.yml').read_text()
    gate = (root / '.github/workflows/retry-gate.yml').read_text()
    assert "workflows: ['Collect KR market data']" in watcher
    assert "branches: [main]" in watcher and "types: [completed]" in watcher
    assert "github.event.workflow_run.conclusion == 'success'" in gate


def test_step_integration_emits_even_at_baseline_and_deduplicates(tmp_path):
    from review.tests import prepub_fixture as fixture
    repo = fixture.init(tmp_path)
    fixture.write(repo, 'kr/data/kr_market_data.json', json.dumps({'report_date': '2026-12-30'}))
    fixture.write(repo, 'kr/data/news/2026-12-30.json', json.dumps({'report_date': '2026-12-30', 'items': [
        {'body_chars': 600, 'summary_note': '인증 실패 CodexUnavailable'}]}))
    fixture.commit(repo, 'failed summary data')
    state = watch.new_state('', baseline=True)
    for _ in range(2):
        watch.step(state, str(repo), at(), True, ref='HEAD')
    assert len([e for e in state['events'] if e['key'] == 'kr-news:2026-12-30']) == 1
    assert len([e for e in watch.build_outbox(state, at())['events'] if e['key'] == 'kr-news:2026-12-30']) == 1
    assert watch._key_label('kr-news:2026-12-30') == 'KR 뉴스 12/30 요약'


def test_bad_items_and_time_boundary(monkeypatch):
    market = {'report_date': '2026-12-28'}
    data = {'report_date': '2026-12-28', 'items': [None, {'body_chars': 0, 'summary_note': '인증 실패 test'},
                 {'body_chars': 1, 'summary_note': None}]}
    monkeypatch.setattr(watch.V, '_git', lambda root, action, *args: b'' if action == 'ls-tree' else json.dumps(
        market if 'market_data' in args[0] else data).encode())
    state = watch.new_state('')
    watch.kr_news_auth_failure(state, '.', 'abc', at())
    assert not state['events']
    data['items'].append({'body_chars': 1, 'summary_note': '인증 실패 test'})
    watch.kr_news_auth_failure(state, '.', 'abc', at())
    assert len(state['events']) == 1
    market['report_date'] = data['report_date'] = '2026-12-27'
    watch.kr_news_auth_failure(state, '.', 'abc', at())
    assert len(state['events']) == 1


def test_step_keeps_other_events_when_news_read_fails(tmp_path):
    from review.tests import prepub_fixture as fixture
    repo = fixture.init(tmp_path)
    fixture.write(repo, 'kr/data/kr_market_data.json', json.dumps({'report_date': '2026-12-30'}))
    fixture.write(repo, 'kr/data/news/2026-12-30.json', '[')
    fixture.publish(repo, 'us', '2026-12-30')
    state = watch.new_state('')
    watch.step(state, str(repo), at(), True, ref='HEAD')
    assert not [e for e in state['events'] if e['key'] == 'kr-news:2026-12-30']
    assert any(e['kind'] == 'publish' for e in state['events'])
    assert state['last_seen']


def test_recovered_news_is_not_alerted_as_still_missing(monkeypatch):
    market = {'report_date': '2026-12-30'}
    data = {'report_date': '2026-12-30', 'items': [{'body_chars': 5, 'summary_note': '인증 실패 test'}]}
    restored = b'kr/news/2026-12-30.html\nkr/data/news/recovery/2026-12-30-reference.json\n'
    monkeypatch.setattr(watch.V, '_git', lambda root, action, *args: restored if action == 'ls-tree' else json.dumps(market if 'market_data' in args[0] else data).encode())
    state = watch.new_state('')
    watch.kr_news_auth_failure(state, '.', 'abc', at())
    assert not state['events']


def test_only_one_recovery_marker_does_not_suppress_alert(monkeypatch):
    market = {'report_date': '2026-12-30'}
    data = {'report_date': '2026-12-30', 'items': [{'body_chars': 5, 'summary_note': '인증 실패 test'}]}
    monkeypatch.setattr(watch.V, '_git', lambda root, action, *args: b'kr/news/2026-12-30.html\n' if action == 'ls-tree' else json.dumps(market if 'market_data' in args[0] else data).encode())
    state = watch.new_state('')
    watch.kr_news_auth_failure(state, '.', 'abc', at())
    assert len(state['events']) == 1

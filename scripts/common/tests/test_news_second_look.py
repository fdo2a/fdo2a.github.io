import pytest
from common import region_filter as rf
from common import region_labels as labels
from scripts.ja import translate


def post(body, key, timeout):
    label = 'domestic' if body['state'].startswith('Local') else 'foreign'
    probs = {k: float(k == label) for k in labels.LABELS}
    return dict(model=labels.JEV_MODEL, answers={labels.QUESTION: dict(type='choice', choice=label,
                confidence=1., probabilities=probs)})


def rows():
    return [dict(title='Local chip export ban', guid='l', body='private')] + [
        dict(title=f'Foreign chip export ban {i}', guid=str(i), body='private') for i in range(5)]


def run(items, market='us'):
    return rf.guard(items, {'TYPESAFE_API_KEY': 'test', 'REPORT_ASTRA_SELECTION':'1'}, market, post=post)


@pytest.mark.parametrize('market', ['kr','us','japan'])
def test_only_anchored_original_rows_return(monkeypatch, market):
    items = rows()
    items.insert(2, dict(items[1], guid='copy'))
    def call(prompt, payload, schema, effort, **opts):
        assert opts['model'] == 'gpt-6.3-astra' and payload['market'] == market
        assert 'private' not in str(payload)
        return {'pairs':[0, 0, 1, 2, 3, -1, True, 500]}, {}
    monkeypatch.setattr(translate, 'call', call)
    kept, audit = run(items, market)
    assert [r['guid'] for r in kept] == ['l','0','1','2']
    assert [r['guid'] for r in audit['dropped']] == ['copy','3','4']
    assert all(x['anchor'] == 'l' for x in audit['astra']['restored'])
    assert audit['candidates'][1]['label'] == 'foreign'


def test_no_shared_channel_or_no_anchor_no_call(monkeypatch):
    monkeypatch.setattr(translate,'call',lambda *a,**k: pytest.fail())
    assert run(rows()[1:])[0] == []
    assert run([rows()[0], dict(guid='x',title='Foreign film wins award')])[0] == rows()[:1]


def test_fallback_is_jev(monkeypatch):
    def fail(*a, **k):
        raise translate.LimitReached('secret')
    monkeypatch.setattr(translate,'call',fail)
    kept, audit = run(rows())
    assert kept == rows()[:1] and audit['astra']['status'] == 'unavailable'
    assert len(audit['dropped']) == 5 and 'secret' not in str(audit)


def test_no_provider_keys_in_astra_child():
    env = translate.child_env({k: 'test' for k in ('TYPESAFE_API_KEY', 'NAVER_CLIENT_ID',
        'NAVER_CLIENT_SECRET', 'GITHUB_TOKEN', 'CODEX_AUTH_JSON_B64','OPENAI_API_KEY')})
    assert 'test' not in env.values()


def test_no_second_look_when_off_or_exempt(monkeypatch):
    monkeypatch.setattr(translate, 'call', lambda *a, **k: pytest.fail())
    env = {'TYPESAFE_API_KEY': 'test'}
    assert rf.guard(rows(), env, 'us', post=post)[0] == rows()[:1]
    env['REPORT_ASTRA_SELECTION'] = '1'
    assert rf.guard(rows(), env, 'us', post=post, exempt=set("01234"))[0] == rows()

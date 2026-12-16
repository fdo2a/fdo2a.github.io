import json
from pathlib import Path

import pytest

from scripts.fund.calendar import load, us_sessions
from scripts.us.research_review import audit, compare, event_changes

CAL = load(Path('data/market_holidays.json'))
DAYS = us_sessions('2026-09-01', '2026-12-15', CAL)
CASE = dict(target=['memory/Nvidia'], peer=['sectors/Technology'],
            start=DAYS[-2], end=DAYS[-1])


def sample():
    return {day: dict(memory={'Nvidia': 100+i}, indices={'S&P 500': 100+i*i},
                      sectors={'Technology': 50+i}) for i, day in enumerate(DAYS)}


def test_real_us_close_and_sensitivity():
    rows = {r['report_date']: r for r in map(json.loads, Path('data/history/market.jsonl').read_text().splitlines())}
    result = compare(rows, CAL, CASE)
    assert result['market_gap_pp'] == pytest.approx(-2.254706, abs=.00001)
    last = result['windows']['60']
    assert last['beta'] == pytest.approx(2.995525, abs=.00001)
    assert last['removed_day'] == '2026-11-23'
    assert last['adjusted_pp'] > 0 > last['without_largest_pp']
    assert result['sign_sensitive'] and last['undated_levels_days'] > 0
    assert result['history']['n'] == 60


def test_session_alignment_and_no_lookahead():
    rows = sample()
    assert '2026-11-26' not in DAYS
    original = compare(rows, CAL, CASE)
    rows[DAYS[-1]]['memory']['Nvidia'] *= 2
    assert compare(rows, CAL, CASE)['windows']['60']['beta'] == original['windows']['60']['beta']
    del rows[DAYS[-30]]
    result = compare(rows, CAL, CASE)
    assert 'beta' in result['windows']['20']
    assert 'beta' not in result['windows']['40']
    assert result['history']['n'] == 0
    assert 'error' in compare(rows, CAL, dict(CASE, start='2026-11-26'))
    assert 'error' in compare(rows, CAL, dict(CASE, end='2026-12-16'))


@pytest.mark.parametrize('bad', [0, None, float('inf'), -2, True])
def test_bad_price_or_missing_stamp(bad):
    rows = sample()
    rows[DAYS[-1]]['memory']['Nvidia'] = bad
    assert 'error' in compare(rows, CAL, CASE)
    rows = sample()
    rows[DAYS[-2]]['dates'] = {'memory': {'Nvidia': DAYS[-3]}}
    assert 'error' in compare(rows, CAL, CASE)


def test_peer_missing_does_not_substitute_market_and_no_flat_beta():
    rows = sample()
    for row in rows.values():
        row['indices']['S&P 500'] = 123
    del rows[DAYS[-1]]['sectors']
    result = compare(rows, CAL, CASE)
    assert 'peer_gap_pp' not in result
    assert 'beta' not in result['windows']['20']
    assert result['sign_sensitive'] is None
    result = compare(sample(), CAL, dict(CASE, start=DAYS[-8]))
    assert result['history']['n'] == 8 and 'mean_abs_pp' not in result['history']


def test_closed_once_and_bound_reasons():
    h = dict(type='hypothesis', id='q', prospective=True, expectation={'kind':'survey'}, report_date='2026-12-01', title='test')
    r = dict(type='review', hypothesis_id='q', status='closed', report_date='2026-12-03',
             direction='supported', mechanism='undecidable', id='r', hash='v1')
    rows = [h, dict(r, status='open', report_date='2026-12-02'), r]
    assert audit(rows, '2026-12-02', {})['open'] == ['q']
    assert audit(rows, '2026-12-02', {})['open_expectations'] == {'q': 'survey'}
    assert audit(rows, '2026-12-03', {})['closed'][0]['expectation'] == 'survey'
    assert audit(rows, '2026-12-03', {})['reasons'] == {'unclassified': 1}
    reason = dict(hash='v1', reason='confound', note='coincident')
    assert audit(rows, '2026-12-03', {'r':reason})['reasons'] == {'confound':1}
    with pytest.raises(ValueError):
        audit(rows, '2026-12-03', {'r':dict(reason, hash='stale')})


def test_event_exact_aware_points_only():
    event = dict(at='2026-12-15T08:30:00-05:00', source='release', unit='yield_pct',
                 quotes={'2026-12-15T13:25:00Z':4.5, '2026-12-15T13:35:00Z':4.53,
                         '2026-12-15T13:59:00Z':4.6}, quote_source='feed')
    result = event_changes(event, '2026-12-15')
    assert result['plus5'] == pytest.approx(3)
    assert result['plus30'] is None
    assert event_changes(event, '2026-12-14')['plus5'] is None
    with pytest.raises(ValueError):
        event_changes(dict(event, at='2026-12-15T08:30:00'), '2026-12-15')


def test_reproduction_outside_publishing(tmp_path):
    from scripts.us_research_review import run
    specs = tmp_path/'cases.json'
    specs.write_text(json.dumps({'comparisons': {'sample': dict(CASE, end='2026-12-18')}}))
    site = Path('.')
    paths = [site/p for p in ('research/us/ledger.jsonl', 'posts/2026-12-15.html',
                              'data/history/market.jsonl')]
    before = [p.read_bytes() for p in paths]
    out = run(site, DAYS[-1], specs)
    assert out == run(site, DAYS[-1], specs)
    assert [p.read_bytes() for p in paths] == before
    assert out['comparisons']['sample']['state'] == 'partial'
    assert out['availability']['stock_exposure'] == 'unavailable'
    assert run(site, DAYS[-2], specs)['comparisons']['sample']['state'] == 'waiting'
    assert 'error' in compare(sample(), CAL, dict(CASE, estimate_through=DAYS[-1]))


def test_invalid_cases_and_labels():
    h = dict(type='hypothesis', id='q', prospective=True, expectation={'kind':'survey'}, report_date=DAYS[0], title='test')
    r = dict(type='review', hypothesis_id='q', status='closed', report_date=DAYS[1],
             direction='supported', mechanism='undecidable', id='r', hash='v1')
    with pytest.raises(ValueError, match='duplicate'):
        audit([h, r, r], DAYS[-1], {})
    for label in ({}, 5, None, dict(hash='v1', reason='missing', note=0)):
        with pytest.raises(ValueError):
            audit([h, r], DAYS[0], {'r':label})
    with pytest.raises(ValueError):
        compare(sample(), CAL, dict(CASE, target=['indices/S&P 500']))


def test_component_failure_visible(tmp_path):
    from scripts.us_research_review import run
    specs = tmp_path/'cases.json'
    specs.write_text(json.dumps({'comparisons': {'bad': dict(CASE, peer=['memory/unknown'])}}))
    out = run(Path('.'), DAYS[-1], specs)
    assert out['comparisons']['bad']['state'] == 'degraded'


def test_unavailable_factors_do_not_block_price_analysis(tmp_path):
    from scripts.us_research_review import factor_status
    for name in ('fund_factors.json', 'fund_factors_inputs.json'):
        (tmp_path/name).write_text('{}')
    assert factor_status(tmp_path, DAYS[-1])['snapshot_status'] == 'invalid'

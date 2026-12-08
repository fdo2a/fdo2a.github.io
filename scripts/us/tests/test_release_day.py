import json

from us import release_day
from us import macro_table_gate
from us import survey_releases


def test_due_dates_survive_same_session_calendar_regeneration():
    old = {'events': [{'kind': 'release', 'key': 'release-cpi-20261210', 'date': '2026-12-10',
                       'time_et': '08:30'},
                      {'kind': 'release', 'key': 'release-claims-20261210', 'date': '2026-12-10',
                       'time_et': '17:00'},
                      {'kind': 'release', 'key': 'release-ppi-20261215', 'date': '2026-12-15'}]}
    assert release_day.due(old, '2026-12-09') == set()
    assert release_day.due(old, '2026-12-10') == {'cpi'}
    carry = release_day.retain(old, [], '2026-12-10')
    assert release_day.due({'collection_events': carry}, '2026-12-10') == {'cpi'}


def test_release_prose_editions_no_longer_require_the_dashboard():
    econ = [{'name': 'CPI MoM', 'axis': 'Inflation', 'actual': 0.3, 'previous': 0.2}]
    assert macro_table_gate.check_tables('', econ, None, '2026-12-07')
    assert macro_table_gate.check_tables('', econ, None, '2026-12-08') == []
    assert macro_table_gate.check_tables('<tr data-indicator="CPI MoM">', econ, None, '2026-12-08')


def test_series_history_is_reused_between_release_dates(tmp_path):
    def fetch(sid):
        calls.append(sid)
        return [('2026-11-01', len(calls))]

    calls = []
    groups = {'CPIAUCSL': 'cpi', 'PAYEMS': 'employment'}
    day = release_day.SeriesCache(tmp_path, '2026-12-09', set(), groups)
    assert day.series('CPIAUCSL', fetch)[0][1] == 1  # one-time bootstrap
    assert day.series('PAYEMS', fetch)[0][1] == 2
    day.save()
    day = release_day.SeriesCache(tmp_path, '2026-12-10', {'cpi'}, groups)
    assert day.series('CPIAUCSL', fetch)[0][1] == 3
    assert day.series('PAYEMS', fetch)[0][1] == 2
    day.save()
    retry = release_day.SeriesCache(tmp_path, '2026-12-10', {'cpi'}, groups)
    assert retry.series('CPIAUCSL', fetch)[0][1] == 3
    assert calls == ['CPIAUCSL', 'PAYEMS', 'CPIAUCSL']


def test_repeat_on_due_day_after_old_fred_observation(tmp_path):
    groups = {'CPIAUCSL': 'cpi'}
    first = release_day.SeriesCache(tmp_path, '2026-12-09', set(), groups)
    old = [('2026-10-01', 300.0)]
    first.series('CPIAUCSL', lambda _: old)
    first.save()
    opened = release_day.SeriesCache(tmp_path, '2026-12-10', {'cpi'}, groups)
    opened.series('CPIAUCSL', lambda _: old)
    opened.save()
    updated = old + [('2026-11-01', 301.0)]
    retry = release_day.SeriesCache(tmp_path, '2026-12-10', {'cpi'}, groups)
    assert retry.series('CPIAUCSL', lambda _: updated) == updated


def test_survey_has_no_request_on_quiet_day_and_compares_due_actuals(monkeypatch):
    calls = []
    events = [{'event': 'CB Consumer Confidence (Nov)', 'ccode': 'US',
               'ts': '2026-11-24T15:00:00+00:00', 'actual': '103.3', 'previous': '91.9'},
              {'event': 'CB Consumer Confidence (Oct)', 'ccode': 'US',
               'ts': '2026-10-27T14:00:00+00:00', 'actual': '91.7', 'previous': '84.2'}]

    def get(url):
        calls.append(url)
        return json.dumps({'data': events})

    monkeypatch.setattr(survey_releases, '_read_calendar', get)
    assert survey_releases.collect('2026-11-23', set()) == ({}, {})
    assert not calls
    rows, errs = survey_releases.collect('2026-11-24', {'cb_confidence'})
    assert rows['cb_confidence']['value'] == 103.3 and not errs
    assert len(calls) == 1 and 'from=2026-11-24' in calls[0]

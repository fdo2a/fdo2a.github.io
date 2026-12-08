import json
from types import SimpleNamespace

import pytest

from us import macro_lens
from us import survey_releases as surveys


def event(name, utc, actual, previous, country='US'):
    return {'event': name, 'ts': utc + ':00+00:00', 'actual': actual,
            'previous': previous, 'ccode': country}


NOVEMBER = [
    event('S&P Global Manufacturing PMI (Nov)', '2026-11-23T14:45', '54.5', '54.9'),
    event('S&P Global Services PMI (Nov)', '2026-11-23T14:45', '54.7', '56.1'),
    event('S&P Global Composite PMI (Nov)', '2026-11-23T14:45', '54.6', '55.9'),
    event('CB Consumer Confidence (Nov)', '2026-11-24T15:00', '103.3', '91.9'),
    event('S&P Global Manufacturing PMI (Nov)', '2026-12-01T14:45', '53.8', '54.9'),
    event('ISM Manufacturing PMI (Nov)', '2026-12-01T15:00', '55.4', '55.5'),
    event('S&P Global Services PMI (Nov)', '2026-12-03T14:45', '53.8', '56.1'),
    event('S&P Global Composite PMI (Nov)', '2026-12-03T14:45', '53.7', '55.9'),
    event('ISM Services PMI (Nov)', '2026-12-03T15:00', '55.8', '54.5'),
]


def test_flash_then_final_uses_report_session_and_prior_month():
    data = NOVEMBER + [
        event('S&P Global Services PMI (Dec)', '2026-12-16T14:45', None, '53.8'),
        event('S&P Global Services PMI (Dec)', '2026-12-16T14:45', '48.5', '49.1', 'JP'),
        event('S&P Global Services PMI (Dec)', '2026-12-16T22:00', '60.0', '53.8'),
    ]
    flash = surveys.latest(data, '2026-11-23')
    assert flash['sp_services']['stage'] == 'flash'
    assert flash['sp_services']['value'] == 54.7
    assert 'cb_confidence' not in flash

    dec1 = surveys.latest(data, '2026-12-01')
    assert dec1['sp_manufacturing']['stage'] == 'final'
    assert dec1['sp_manufacturing']['value'] == 53.8
    assert dec1['sp_manufacturing']['previous'] == 54.9
    assert dec1['sp_services']['value'] == 54.7
    assert dec1['sp_services']['stage'] == 'flash'

    dec16 = surveys.latest(data, '2026-12-16')
    assert dec16['sp_services']['value'] == 53.8
    assert dec16['sp_services']['released_at'] == '2026-12-03'
    assert dec16['cb_confidence']['previous'] == 91.9


def test_new_york_year_boundary_and_dst():
    rows = [
        event('ISM Manufacturing PMI (Dec)', '2027-01-04T15:00', '52.0', '55.4'),
        event('S&P Global Services PMI (Jul)', '2026-08-05T20:01', '53.6', '52.2'),
    ]
    assert surveys.latest(rows, '2027-01-04')['ism_manufacturing']['ref_month'] == '2026-12'
    assert surveys.latest(rows, '2026-08-05') == {}


def test_release_list_matches_exact_title_and_date():
    base = 'https://www.pmi.spglobal.com/Public/Home/PressRelease/'
    def item(name, day, char):
        return (f'<div class="listItem"><span class="releaseDate">December&nbsp;{day}&nbsp;2026 14:45 UTC</span>'
                f'<span class="releaseTitle">{name}</span><a href="{base}{char * 32}">View More</a></div>')

    page = (item('S&amp;P Global US Sector PMI', '03', 'a')
            + item('S&amp;P Global US Services PMI', '04', 'b')
            + item('S&amp;P Global US Services PMI', '03', 'c'))
    links = surveys.sp_pdf_links(page)
    rows = surveys.latest(NOVEMBER, '2026-12-03')
    assert links[rows['sp_composite']['release_doc'], '2026-12-03'] == base + 'c' * 32
    assert rows['sp_services']['release_doc'] == rows['sp_composite']['release_doc']


def test_release_index_retries_when_a_hostname_returns_an_interstitial(monkeypatch):
    from curl_cffi import requests

    url = 'https://www.pmi.spglobal.com/Public/Home/PressRelease/' + 'a' * 32
    page = (f'<div class="listItem"><span class="releaseDate">December 03 2026 14:45 UTC</span>'
            f'<span class="releaseTitle">S&amp;P Global US Services PMI</span><a href="{url}"></a></div>')
    responses = iter([SimpleNamespace(status_code=202), SimpleNamespace(status_code=200, content=page.encode())])
    monkeypatch.setattr(requests, 'get', lambda *args, **kwargs: next(responses))
    assert surveys._sp_links() == {('sp_services', '2026-12-03'): url}


def test_calendar_category_failure_leaves_other_category_available(monkeypatch):
    urls = []

    def get(url):
        urls.append(url)
        if 'Business+Confidence' in url:
            raise TimeoutError
        return json.dumps({'data': [NOVEMBER[3]]})

    monkeypatch.setattr(surveys, '_read_calendar', get)
    rows, errors = surveys.collect('2026-11-24', {'ism_services', 'cb_confidence'})
    assert len(urls) == 2
    assert rows['cb_confidence']['value'] == 103.3
    assert 'cb_confidence' not in errors
    assert 'ism_services' in errors


def test_growth_tables_show_phase_scope_and_date():
    rows = surveys.latest(NOVEMBER, '2026-12-01')
    lens = macro_lens.build({'surveys': rows}, '2026-12-01', as_of_kst='2026-12-02',
                            collected_at='2026-12-01T22:00:00Z')
    services = lens['rows']['sp_services']
    assert services['ref_period'] == '2026년 11월 속보치'
    assert services['released_at'] == '2026-11-23'
    assert services['benchmark'] == 50
    assert lens['rows']['cb_confidence']['benchmark'] is None
    assert lens['rows']['ism_services']['value'] is None
    html = macro_lens.render_tables(lens).split('<!--T:lens-growth-->')[1].split('<!--/T:lens-growth-->')[0]
    assert 'ml:rows.sp_services.value">54.7<' in html
    assert 'ml:rows.cb_confidence.prev">91.9<' in html
    assert '2026년 11월 확정치' in html
    assert '발표 11월 23일' in html


def test_daily_table_carries_last_verified_survey_and_keeps_release_date(tmp_path, monkeypatch):
    calls = []

    def collect(day, due):
        calls.append(day)
        if day == '2026-12-03':
            return surveys.latest(NOVEMBER, day), {}
        return {}, {'ism_services': '예정된 발표의 결과를 확인하지 못했다'} if due else {}

    monkeypatch.setattr(surveys, 'collect', collect)
    surveys.update_snapshot(tmp_path, '2026-12-03', {'ism_services'})
    quiet, errors = surveys.update_snapshot(tmp_path, '2026-12-07', set())
    assert not errors
    assert calls == ['2026-12-03']
    lens = macro_lens.build({'surveys': quiet}, '2026-12-07', as_of_kst='2026-12-08',
                            collected_at='2026-12-07T22:00:00Z')
    assert lens['rows']['ism_services']['value'] == 55.8
    assert lens['rows']['ism_services']['released_at'] == '2026-12-03'
    assert '발표 12월 3일' in macro_lens.render_tables(lens)

    failed, errors = surveys.update_snapshot(tmp_path, '2027-01-07', {'ism_services'})
    assert failed['ism_services']['value'] == 55.8
    assert 'ism_services' in errors

    past, _ = surveys.update_snapshot(tmp_path, '2026-12-01', set())
    assert 'ism_services' not in past
    assert past['ism_manufacturing']['value'] == 55.4


def test_corrupt_snapshot_is_left_in_place(tmp_path, monkeypatch):
    path = tmp_path / 'history' / 'macro_surveys.json'
    path.parent.mkdir()
    path.write_text('corrupt', encoding='utf-8')
    monkeypatch.setattr(surveys, 'collect', lambda *_: (surveys.latest(NOVEMBER, '2026-12-03'), {}))
    with pytest.raises(ValueError):
        surveys.update_snapshot(tmp_path, '2026-12-03', {'ism_services'})
    assert path.read_text(encoding='utf-8') == 'corrupt'

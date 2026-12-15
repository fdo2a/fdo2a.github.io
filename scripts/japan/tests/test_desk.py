import json
from pathlib import Path

import pytest

from scripts.japan import desk, native_daily as N, native_sources as S, native_handoff as H

DATA = Path(__file__).resolve().parents[3] / 'japan/data/daily'


def snapshot(day):
    return json.loads((DATA / f'2026-12-{day}.json').read_bytes())


def test_participation_concentration_recovery_and_missing():
    snap, prev = snapshot(14), snapshot(11)
    info = desk.build(snap, prev, [])
    f = info['facts']
    assert f['advances']['value'] == 181
    assert f['rest']['value'] == 543.45
    assert f['recovery']['value'] == 49.7
    assert f['recovery_6857']['value'] == 71.6
    assert f['recovery_8035']['value'] == 38.7
    assert 'recovery' not in desk.build(snap, snapshot(10), [])['facts']
    assert desk.build(snapshot('08'), None, [])['facts']['rest']['value'] == -92.41
    assert 'advances' not in desk.build(snap | {'contrib': {'ok': False}}, prev, [])['facts']
    snap['contrib']['stocks'].pop()
    assert 'advances' not in desk.build(snap, prev, [])['facts']


def test_intraday_samples_are_not_the_open_or_the_close():
    snap = snapshot(14)
    info = desk.build(snap, None, [('2026-12-11T09:00:00+09:00', 1),
                                    ('2026-12-14T00:00:00+00:00', 58449.22),
                                    ('2026-12-14T11:25:00+09:00', 58768.27),
                                    ('2026-12-14T12:30:00', 1), ('2026-12-14T15:25:00+09:00', 1)])
    assert info['facts']['am_first']['value'] == 58449.22
    assert info['facts']['am_last']['bar_end'] == '11:30'
    assert 'pm_first' not in info['facts']
    assert 'am_first' not in desk.build(snap, None, [])['facts']


def test_secondary_close_is_private_and_bound(monkeypatch):
    day = '2026-12-14'
    snap = snapshot(14) | {'desk': {}}
    url = 'https://finance.yahoo.co.jp/news/detail/'
    news = {'report_date': day, 'items': [
        {'url': url+'main', 'title': '景気動向一致指数、10月は前月比0.4ポイント上昇'},
        *[{'url': url+i, 'title': '日経平均は反発', 'category': 'market'} for i in ['am','pm']]]}

    def collect(spec, session, fetch):
        t = '11:35' if spec['news_url'].endswith('/am') else '16:17'
        return dict(spec, day=day, news_title='日経平均は反発', news_published=day+'T'+t+':00+09:00',
                    news_text='private', official_text='private')

    monkeypatch.setattr(S, 'collect', collect)
    packet = N.source_packet(S.collect_daily(news, snap, day), day)
    assert packet['closing']['news_url'] == url+'pm'
    meta = H.metadata(packet)
    assert 'private' not in json.dumps(meta)
    assert H.approved_news(day, news, meta, {'news_body': '본문'})
    with pytest.raises(N.Invalid):
        H.approved_news(day, dict(news, items=news['items'][:-1]), meta, {'news_body': '본문'})
    with pytest.raises(N.Invalid):
        N.source_packet(dict(packet, day=day, closing=packet['closing'] | {'news_published':day+'T16:31:00+09:00'}), day)


def test_extended_fields_and_old_snapshot():
    snap = snapshot(14)
    day = snap['session']
    src = json.loads((DATA / 'native' / f'{day}.json').read_bytes())['sources']
    source = dict(src, day=day, news_text='checked', official_text='checked')
    records = [json.loads(r) for r in (DATA.parents[2]/'research/jp/ledger.jsonl').read_text().splitlines()
               if json.loads(r)['report_date'] <= day]
    old = N.Daily(snap, source, records)
    assert 'today_breadth' not in old.keys
    new = N.Daily(dict(snap, desk=desk.build(snap, snapshot(11), [])), source, records)
    assert 'today_breadth' in new.keys and 'comment_strategy' in new.keys
    assert new.refs['advances'][1] == '181'
    assert 'comment_check' in new.keys
    new.previous = {'comment': ['前回の判断']}
    with pytest.raises(N.Invalid, match='前回'):
        new.render(dict.fromkeys(new.keys, '원고다.') | {'comment_review': 'OMIT'}, 'ko')
    ko = dict.fromkeys(new.keys, '시황이다.')
    ko['comment_other'] = 'OMIT'
    ko['today_breadth'] = '{{advances}}이 올랐다.'
    page = new.render(ko, 'ko')
    assert 'OMIT' not in page and '181</span>개' in page
    assert not N.daily_gate._check_refs([page], new.snapshot, day)
    with pytest.raises(N.Invalid):
        N.check_translation({'comment_other':'OMIT'}, {'comment_other':'추가했다.'})


def test_previous_view_keeps_dates_and_conditions_separate_from_macro(tmp_path):
    from scripts.japan import native_release as release
    rel = '2026-12-14.html'
    (tmp_path / rel).write_text(
        '<section data-section="comment"><p>관점</p><p>근거</p></section>'
        '<section data-section="macro"><p data-macro-view>경기</p></section>'
        '<section data-section="next"><p>조건</p></section>', encoding='utf-8')
    old = release.previous_korean_macro(tmp_path, rel)
    assert 'comment' not in old
    assert release.previous_korean_macro(tmp_path, rel, expanded=True) == dict(
        old, comment=['관점', '근거'], next=['조건'])


def test_desk_units_are_checked_and_prose_uses_bound_references():
    snap = snapshot(14)
    snap['desk'] = desk.build(snap, snapshot(11), [])
    refs = N.refs_for(snap)
    para = N.render_text('지수는 {{recovery}}를 만회했다. 나머지 종목의 몫은 {{rest}}였다.', 'ko', refs)
    assert not N.daily_gate._check_refs([para], snap, snap['session'], exact=True)
    assert not N.daily_gate._check_b_numbers(para, snap, None, None, ())
    assert N.daily_gate._check_refs([para.replace('49.7', '49.8')], snap, snap['session'], exact=True)
    assert N.daily_gate._check_refs([para.replace('포인트', '%')], snap, snap['session'])
    with pytest.raises(N.Invalid):
        N.check_prose({'today': 'OMIT'}, {'today'}, 'ja', refs)


def test_review_id_maps_to_hypothesis_and_unresolved_is_retained():
    snap = snapshot(14)
    snap['desk'] = desk.build(snap, None, [])
    day = snap['session']
    src = json.loads((DATA / 'native' / f'{day}.json').read_bytes())['sources']
    cycle = dict(type='cycle', id='c', market='jp', report_date=day, reviewed_ids=['review1'],
                 unresolved=[dict(hypothesis_id='open')])
    records = [dict(id='open', type='hypothesis'), dict(id='old', type='hypothesis'),
               dict(id='review1', type='review', hypothesis_id='old'), cycle]
    report = N.Daily(snap, dict(src, day=day, news_text='checked', official_text='checked'), records)
    assert report.hypotheses == ['old', 'open']
    assert {r['id'] for r in report.evidence()['research']} == {'open', 'old', 'review1'}


def test_duplicate_secondary_link_is_not_accepted(monkeypatch, capsys):
    day = '2026-12-14'
    snap = snapshot(14) | {'desk': {}}
    row = {'category': 'market', 'title': '日経平均は反発', 'url': 'https://finance.yahoo.co.jp/news/detail/x'}
    monkeypatch.setattr(S, '_primary', lambda *args: {'news_url': 'https://finance.yahoo.co.jp/news/detail/gdp'})
    packet = S.collect_daily({'report_date': day, 'items': [row, row]}, snap, day,
                             fetch=lambda *_: pytest.fail('duplicate'))
    assert 'closing' not in packet and 'JP_CLOSE_SOURCE absent' in capsys.readouterr().out


def test_intraday_korean_particles_do_not_split_observation_times_into_numbers():
    assert not N.daily_gate._figures_of('12:35의 관측값은 15:05에는 달라졌다.')
    assert '35' in N.daily_gate._figures_of('35개 종목')


def test_recheck_accepts_only_bound_new_figures():
    day = '2026-12-14'
    snap = snapshot(14)
    snap['desk'] = desk.build(snap, snapshot(11), [('2026-12-14T12:30:00+09:00', 58588.32)])
    html = (DATA.parents[1] / 'daily' / f'{day}.html').read_text()
    raw = json.loads((DATA.parent / 'news/daily' / f'{day}.json').read_bytes())
    owner = json.loads((DATA / 'native' / f'{day}.json').read_bytes())
    news = H.approved_news(day, raw, owner['sources'], owner)
    records = [json.loads(line) for line in (DATA.parents[2] / 'research/jp/ledger.jsonl').read_text().splitlines()]
    records = [row for row in records if row['report_date'] <= day]
    text = N.render_text('12:35에는 {{pm_first}}였다. {{advances}}이 올랐다. 직전 낙폭의 {{recovery}}를 만회했다.',
                         'ko', N.refs_for(snap))

    def check(fragment):
        page = html.replace('<h2>오늘의 장</h2>', f'<h2>오늘의 장</h2><p>{fragment}</p>')
        return N.daily_gate.check(page, snap, day, news=news, research={'records': records},
                                  boj={'due': []}, require_macro_view=True)

    assert not check(text)
    assert check(text.replace('58588.32', '58588.33'))
    assert check('12:35에는 58588.32포인트였다.')


def test_translated_word_sign_is_preserved():
    ja = {'news_body': '業況判断DIはプラス27だった。'}
    N.check_translation(ja, {'news_body': '업황판단지수는 플러스 27이었다.'})
    N.check_translation(ja, {'news_body': 'DI플러스 27이었다.'})
    for wrong in ('마이너스 27', '27', 'DI마이너스 27'):
        with pytest.raises(N.Invalid, match='sign'):
            N.check_translation(ja, {'news_body': f'업황판단지수는 {wrong}이었다.'})


def test_korean_endings_take_consonant_endings_before_review():
    from scripts.jp_native_daily import korean_endings
    raw = {'today_breadth': '{{advances}}였고 {{declines}}였다. {{unchanged}}이었다. {{rest}}였다. {{usd}}였다.'}
    assert korean_endings(raw) == {
        'today_breadth': '{{advances}}이었고 {{declines}}이었다. {{unchanged}}이었다. {{rest}}였다. {{usd}}이었다.'}

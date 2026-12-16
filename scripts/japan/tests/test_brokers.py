import json

import pytest

from scripts.japan import brokers as B, native_daily as N, native_handoff as H
from scripts.japan import broker_collect as C

DAY = '2026-12-16'
BODY = '需要が堅調なため企業の利益が伸びるとみる。' * 8
CASES = {
    'nomura': ('/wealthstyle/article/0988/index.html', '<article><h1 class="c_mod_h1">円相場</h1><div class="c_mod_para"><p class="txt">@</p></div></article>'),
    'daiwa': ('/market/report/weekly/', '<time class="article__date">2026.12.14</time><h1 class="c-heading-lv1__title">日本株</h1><div class="article__text"><p>@</p><p class="text-hidden">非公開</p></div>'),
    'dir': ('/report/research/economics/japan/20261214_026254.html', '<h1>短観</h1><p class="c-fvDetail-date">2026年12月14日</p><div id="main"><div class="mod-textarea"><p>@</p></div></div>'),
    'rakuten': ('/articles/-/54328', '<h1 class="article-head__title">日銀</h1><div class="article-body"><p>@</p></div>'),
    'monex': ('/articles/-/30721', '<h1 class="article-header__ttl">日本株</h1><div class="article-body"><p>@</p></div>'),
    'phillip': ('/research/reports/?p=8777', '<article><div class="article-meta">2026年08月17日 13:27</div><h1 class="heading">日本株</h1><div class="article-body"><ul class="list_disc"><li>@</li></ul><ul class="list_decimal"><li>免責事項</li></ul></div></article>'),
}


def article(firm):
    path, page = CASES[firm]
    if firm in ('nomura', 'monex', 'rakuten'):
        page += '<script type="application/ld+json">{"datePublished":"2026-12-16T16:24:00+09:00","dateModified":"2026-12-16T16:46:28+09:00"}</script>'
    if firm in ('monex', 'rakuten'):
        page = page.replace('>{"datePublished"', '>[{},{"@type":"NewsArticle","datePublished"').replace('}</script>', '}]</script>')
    return C.parse(firm, B.home(firm) + path, page.replace('@', BODY, 1))


@pytest.mark.parametrize('firm', CASES)
def test_discover_and_read_public_prose_only(firm):
    path, _ = CASES[firm]
    row = article(firm)
    assert row['url'] in C.links(firm, f'<a href="{path}">日本株と日銀</a>')
    assert row['text'] == BODY
    assert BODY not in json.dumps(B.metadata(row), ensure_ascii=False)
    assert row['title']
    if firm == 'phillip':
        assert not B.eligible(row, DAY)


def test_cutoff_and_date_only():
    m = article('monex')
    assert not B.eligible(m, DAY)
    assert B.eligible(m, '2026-12-17')
    assert B.eligible(dict(m, modified=m['published']), DAY)
    assert not B.eligible(article('dir'), '2026-12-14')
    assert B.eligible(article('dir'), '2026-12-15')
    assert not B.eligible(article('dir'), '2026-12-21')


def test_source_hash_and_translated_links():
    rows = {'broker_dir': B.metadata(article('dir')), 'broker_daiwa': B.metadata(article('daiwa'))}
    text = '{{broker_dir}}는 금리, {{broker_daiwa}}는 주식을 봤다.'
    N.check_prose({'comment': text}, ['comment'], 'ko', {}, rows)
    ko = N.render_text(text, 'ko', {}, brokers=rows)
    assert '다이와종합연구소(12월 14일)</a>는 금리' in ko
    assert '大和総研（12月14日）' in N.render_text('{{broker_dir}}', 'ja', {}, brokers=rows)
    assert B.expand(text, rows) == ko
    with pytest.raises(N.Invalid):
        N.check_translation({'comment':text}, {'comment':'{{broker_daiwa}}와 {{broker_dir}}'})
    with pytest.raises(N.Invalid):
        N.check_prose({'comment':'{{broker_x}}'}, ['comment'], 'ko', {}, rows)
    with pytest.raises(ValueError):
        B.expand('{{broker_x}}', rows)


def test_weekend_and_exclusion_of_next_week(tmp_path):
    row = B.metadata(article('dir')) | {'summary_ko':'기업의 수익 전망을 높였다.'}
    for day in ('2026-12-13', '2026-12-14'):
        (tmp_path / f'{day}.json').write_text(json.dumps([dict(row, published=day, modified=day)]))
    assert [v['published'] for v in B.week('2026-W50', tmp_path).values()] == ['2026-12-13']


def test_private_packet_and_public_handoff(monkeypatch):
    from scripts.japan import native_sources as S
    primary = dict(day=DAY, news_text="private", official_text="private", news_url="https://finance.yahoo.co.jp/example",
                   news_title="企業決算", news_published=DAY+"T12:00:00+09:00", official_title="決算短信",
                   official_published=DAY+"T11:00:00+09:00", official_url="https://www2.jpx.co.jp/example")
    row = article('dir')
    news = dict(report_date=DAY, items=[{'url':primary['news_url']}], brokers=B.keyed([B.metadata(row)]))
    monkeypatch.setattr(S, '_market_sources', lambda *args: primary.copy())
    def fetch(url, hosts):
        assert hosts == {'www.dir.co.jp'} and url == row['url']
        return CASES['dir'][1].replace('@', BODY).encode()
    packet = N.source_packet(S.collect_daily(news, {}, DAY, fetch), DAY)
    assert packet['brokers']['broker_dir_0']['text'] == BODY
    safe = H.metadata(packet)
    assert safe['brokers'] == news['brokers']
    assert BODY not in json.dumps(safe, ensure_ascii=False)
    assert H.approved_news(DAY, news, safe, {'news_body':'보도했다.'})['brokers'] == news['brokers']
    with pytest.raises(N.Invalid):
        H.approved_news(DAY, news | {'brokers':{}}, safe, {'news_body':'보도했다.'})
    changed = lambda *args: fetch(*args).replace(BODY.encode(), (BODY + '訂正').encode())
    assert 'brokers' not in S.collect_daily(news, {}, DAY, changed)


def test_daily_deferred_is_reopened_next_session(tmp_path):
    (tmp_path/'daily').mkdir()
    for day in (DAY, '2026-12-17'):
        (tmp_path/'daily'/f'{day}.json').write_text(json.dumps({'report_date':day,'items':[]}))
    row = article('monex')
    def fetch(url, hosts):
        return (CASES['monex'][1].replace('@', BODY) + '<script type="application/ld+json">' +
                json.dumps({'datePublished':row['published'], 'dateModified':row['modified']}) + '</script>').encode()
    C.daily(tmp_path, DAY, '2026-12-15', [row], fetch)
    assert 'brokers' not in json.loads((tmp_path/'daily'/f'{DAY}.json').read_bytes())
    C.daily(tmp_path, '2026-12-17', DAY, [], fetch)
    frozen = json.loads((tmp_path/'daily/2026-12-17.json').read_bytes())
    assert frozen['brokers']['broker_monex_0'] == B.metadata(row)


def test_weekly_summary_reused_but_new_issue_at_same_url_is_separate(tmp_path):
    from pathlib import Path
    calls = []
    def summarize(items, folder, system):
        assert (Path(folder)/items[0]['body_file']).read_text() == BODY
        assert '근거' in system
        calls.append(1)
        items[0]['summary_ko'] = '금리가 오를 수 있다고 전망했다.'
    row = article('daiwa')
    for day in ('2026-12-14', '2026-12-14', '2026-12-21'):
        C.weekly(tmp_path, '2026-12-22' if day.endswith('21') else DAY,
                 [dict(row, published=day, modified=day)], summarize)
    assert len(calls) == 2
    for week in ('2026-W51', '2026-W52'):
        notes = B.week(week, tmp_path/'brokers')
        assert len(notes) == 1 and BODY not in json.dumps(notes, ensure_ascii=False)


def test_daiwa_includes_japan_outlook_bullets():
    path, page = CASES['daiwa']
    page += '<section class="article"><li class="c-check-list__item">収益を支える</li></section>'
    assert '収益を支える' in C.parse('daiwa', B.home('daiwa') + path, page.replace('@',BODY))['text']


def test_weekly_diagnostic_and_assembly_are_offline_and_keep_news_separate(tmp_path, monkeypatch):
    from pathlib import Path
    from scripts import build_japan_weekly as W
    base = Path(__file__).resolve().parents[3]
    monkeypatch.chdir(tmp_path)
    for name in ('data/weekly_ext/2026-W50.json', 'japan/data/calendar.json'):
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((base / name).read_bytes())
    path = Path('japan/data/news/brokers/2026-12-13.json')
    path.parent.mkdir(parents=True)
    row = B.metadata(article('dir')) | dict(published='2026-12-13', modified='2026-12-13',
                                             summary_ko='기업 자금 사정을 근거로 추가 인상 여력이 있다고 봤다.')
    path.write_text(json.dumps([row]))
    assert W.main(['diag', '--key', '2026-W50']) == 0
    diag = json.loads(Path('japan/data/2026-W50.json').read_bytes())
    assert diag['brokers'] == {'broker_dir_0':row}
    assert not json.loads(Path('japan/data/2026-W50.news.json').read_bytes())
    body = '<section class="card headline-card"><h1>시험</h1></section>'
    for key in W.R.SECTIONS:
        tags = ''.join(f'<!--T:{name}-->' for name in W.R.PLACEHOLDERS.get(key, ()))
        text = '{{broker_dir_0}}는 추가 인상 여력이 있다고 봤다.' if key == 'scenario' else '시장 해석이다.'
        body += f'<section data-section="{key}"><h2>{key}</h2><p>{text}</p>{tags}</section>'
    Path('body').write_text(body)
    Path('meta').write_text(json.dumps(dict(title='일본 시장', summary='시장 해석이다.')))
    assert W.main(['assemble','--key','2026-W50','--body','body','--meta','meta','--out','result']) == 0
    assert B.citation(row, 'ko') in Path('result').read_text()

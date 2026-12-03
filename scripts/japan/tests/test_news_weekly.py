"""일본 뉴스 — 수집기(가짜 네트워크), 주간 후보, 「이번 주 뉴스」 게이트(2026-10-18)."""
import json
from pathlib import Path

import build_japan_weekly as B
import fetch_japan_news as F
from japan import gate as G
from japan import render as R
from japan.tests.test_gate import BOX, _diag
from japan.tests.test_news import ID1, ID2, ID3, _art, _detail, _list_page
from us.news_expand import caption, expand

ROOT = Path(__file__).resolve().parents[3]


# ── 수집기 ────────────────────────────────────────────────────────────
def _fake_fetch(pages, details=None):
    calls = []

    def fetch(url, ctx):
        calls.append(url)
        if url in (details or {}):
            return details[url]
        return pages.get(url, _list_page([]))
    fetch.calls = calls
    return fetch


def test_harvest_stops_at_the_oldest_day_and_marks_failures():
    url = lambda feed, p: F.N.LIST_URL.format(feed=feed, page=p)  # noqa: E731
    pages = {url('bus_all', 1): _list_page([_art(ID1, '日銀、利上げ継続', created='10/16')]),
             url('bus_all', 2): _list_page([_art(ID2, '長期金利が上昇', created='10/15')]),
             url('bus_all', 3): _list_page([_art(ID3, 'never read', created='10/14')])}
    fetch = _fake_fetch(pages)
    rows, notes, reach = F.harvest('2026-10-16', '2026-10-17', None, fetch=fetch, gap=0)
    assert [r['guid'] for r in rows] == [ID1, ID2] and F.complete_for('2026-10-16', reach)
    assert url('bus_all', 3) not in fetch.calls

    def broken(u, ctx):
        raise OSError('down')
    _, notes, reach = F.harvest('2026-10-16', '2026-10-17', None, fetch=broken, gap=0)
    assert not F.complete_for('2026-10-16', reach) and notes


def test_pending_dates_skips_frozen_complete_days(tmp_path):
    (tmp_path / 'news').mkdir()
    def write(day, complete):
        (tmp_path / 'news' / f'{day}.json').write_text(json.dumps(
            {'complete': complete, 'items': [{'summary_ko': '요약', 'body_chars': 500}]}))
    write('2026-10-16', True)
    write('2026-10-15', False)          # 목록 하나가 죽은 날 — 다시 받는다
    assert F.pending_dates(str(tmp_path), '2026-10-17') == \
        ['2026-10-12', '2026-10-13', '2026-10-14', '2026-10-15']
    assert '2026-10-16' in F.pending_dates(str(tmp_path), '2026-10-17', refresh=True)


def test_collect_day_end_to_end(tmp_path):
    rows = [dict(r, created='10/16') for r in F.N.parse_list(_list_page([
        _art(ID1, '日銀の植田総裁、利上げ継続を表明'),
        _art(ID2, '日銀の植田総裁、利上げ継続を表明', media='LIMO'),        # 허용 밖 매체
        _art(ID3, '日銀、物価見通し', paid=True)]), 'bus_all')]
    fetch = _fake_fetch({}, {f'https://finance.yahoo.co.jp/news/detail/{ID1}': _detail()})
    seen = {}

    def summarize(items, bodydir, system=None):
        for it in items:
            it['summary_ko'] = '요약이다.'
        seen['system'] = system
        return len(items)
    p = F.collect_day('2026-10-16', rows, [], '2026-10-17', str(tmp_path / 'b'), None, True, [],
                      fetch=fetch, summarize=summarize, datadir=str(tmp_path))
    assert [it['guid'] for it in p['items']] == [ID1]
    it = p['items'][0]
    assert it['category'] == 'macro' and it['published'].startswith('2026-10-16')
    assert it['summary_ko'] and seen['system'] == F.SYSTEM
    assert p['dropped'] == {'매체 LIMO': 1, '유료': 1} and p['complete']
    saved = json.loads((tmp_path / 'news' / '2026-10-16.json').read_text())
    assert saved['items'][0]['summary_ko'] == '요약이다.'
    assert F.done(str(tmp_path / 'news' / '2026-10-16.json'))


# ── 주간 후보 ─────────────────────────────────────────────────────────
def _write_day(base, day, items):
    base.mkdir(parents=True, exist_ok=True)
    (base / f'{day}.json').write_text(json.dumps({'report_date': day, 'items': items}, ensure_ascii=False))


def test_digest_rows_use_the_article_time_and_need_a_summary(tmp_path):
    base = tmp_path / 'jn'
    _write_day(base, '2026-10-16', [
        {'guid': ID1, 'title': '日銀', 'source': 'ロイター', 'category': 'macro',
         'published': '2026-10-16T23:00:00+09:00', 'summary_ko': '요약'},
        {'guid': ID2, 'title': 'x', 'source': 'ロイター', 'category': 'macro',
         'published': '2026-10-16T23:00:00+09:00'},                          # 요약 없음
        {'guid': ID3, 'title': 'y', 'source': 'ロイター', 'category': 'macro',
         'published': '2026-10-09T23:00:00+09:00', 'summary_ko': '요약'}])   # 지난주 기사
    got = B.digest_rows('2026-W42', str(base))
    assert [r['guid'] for r in got] == [ID1] and got[0]['digest'] is True


def test_us_kr_japan_rows_stay_evidence_only(tmp_path):
    us = tmp_path / 'us'
    _write_day(us, '2026-10-13', [{'guid': 'u1', 'region': 'japan', 'title': 't', 'category': 'global',
                                    'summary_ko': '요약'}])
    got = B.week_news('2026-W42', dirs=(str(us),), japan_dir=str(tmp_path / 'none'))
    assert got and 'digest' not in got[0] and 'category' not in got[0]


# ── 게이트 ────────────────────────────────────────────────────────────
SUMMARY = ('일본은행 총재가 16일 기조 물가 상승률이 2% 목표에 상당히 가까워졌다고 말했다. 그는 29일 시작하는 '
           '금융정책결정회의에서 목표 도달 여부를 정책위원들과 충분히 논의해 결론을 내겠다고 밝혔다. 시장은 '
           '이 발언을 추가 인상 쪽으로 읽었고 단기 금리 선물에 반영된 인상 확률도 높아졌다. 다만 총재는 경제가 '
           '전망대로 움직이고 있다고만 말했을 뿐 인상 시점을 직접 언급하지는 않았다. 엔화는 발언 뒤 소폭 강세를 '
           '보였고 은행주가 올랐다. 총재는 임금 인상이 서비스 물가로 번지는 흐름을 확인하고 있다고 덧붙였고, '
           '해외 경제의 하방 위험도 회의에서 함께 점검하겠다고 말했다.')


def _digest(n=1, cat='macro', summary=SUMMARY, titles=None):
    out = []
    for i in range(n):
        g = f'{i:040x}'
        out.append({'date': '2026-10-16', 'guid': g, 'title': (titles or [f'日銀総裁発言{i}号'] * n)[i],
                    'source': 'ロイター', 'url': f'https://finance.yahoo.co.jp/news/detail/{g}',
                    'published': '2026-10-16T21:50:32+09:00', 'category': cat,
                    'summary_ko': summary, 'digest': True})
    return out


def _html(news=None, extra_outside=''):
    base = {s: '해설이다.' for s in R.SECTIONS}
    base['scenario'] = '인상 지속 신호가 둘, 인상 중단 신호가 하나다.'
    base['next'] = '단칸이 가를 것이다.' + extra_outside
    base['yen'] = '2026-09-15 기준 엔 선물 포지션은 엔 매수 쪽이다.'
    secs = ''.join(f'<section data-section="{s}"><h2>{s}</h2><p>{base[s]}</p>'
                   f'{BOX if s in G.COMMENTARY_SECTIONS else ""}</section>' for s in R.SECTIONS)
    if news is not None:
        secs += f'<section data-section="news"><h2>{R.NEWS_TITLE}</h2>{news}</section>'
    return f'<body data-register="da"><section class="card headline-card"><h1>제목</h1></section>{secs}</body>'


def _blocks(rows):
    body = ''.join(f'<!--NEWS:{r["guid"]}|일본은행 총재 발언-->' for r in rows)
    out, errs = expand(body, {'items': rows})
    assert not errs
    return out


def _check(html, digest):
    texts = [r['summary_ko'] for r in digest] + [G.title_source(r['title']) for r in digest]
    return G.check(html, _diag(), texts, digest)


def test_expanded_news_section_passes():
    d = _digest()
    assert _check(_html(_blocks(d)), d) == []


def test_news_section_is_required_when_the_week_has_candidates():
    out = _check(_html(), _digest())
    assert any('news' in v for v in out)


def test_old_weeks_without_candidates_are_exempt():
    assert _check(_html(), []) == []


def test_published_w40_w41_still_pass_with_their_committed_data():
    for key in ('2026-W40', '2026-W41'):
        html = (ROOT / f'japan/posts/{key}.html').read_text(encoding='utf-8')
        diag = json.loads((ROOT / f'japan/data/{key}.json').read_text(encoding='utf-8'))
        news = json.loads((ROOT / f'japan/data/{key}.news.json').read_text(encoding='utf-8'))
        texts = [n.get('summary_ko') or '' for n in news]
        assert G.check(html, diag, texts, [n for n in news if n.get('digest')]) == [], key


def test_a_news_block_outside_the_news_section_is_blocked():
    d = _digest()
    out = _check(_html(_blocks(d), extra_outside=_blocks(d)), d)
    assert any('절 밖' in v for v in out)


def test_wrong_title_or_misplaced_section_is_blocked():
    d = _digest()
    html = _html(_blocks(d)).replace(f'<h2>{R.NEWS_TITLE}</h2>', '<h2>뉴스</h2>')
    assert any('제목' in v for v in _check(html, d))
    moved = _html(_blocks(d))
    sec = moved[moved.index('<section data-section="news"'):moved.index('</body>')]
    moved = moved.replace(sec, '').replace('<section data-section="core"', sec + '<section data-section="core"', 1)
    assert any('순서' in v for v in _check(moved, d))


def test_more_than_three_per_category_is_blocked():
    d = _digest(4, titles=['日銀総裁発言', '財務相の為替発言', '長期金利の上昇', '国債入札の結果'])
    assert any('갈래당' in v for v in _check(_html(_blocks(d)), d))


def test_same_event_twice_is_blocked():
    d = _digest(2, titles=['日銀総裁、利上げ継続を表明', '日銀総裁、利上げ継続を表明す'])
    assert any('같은 사건' in v for v in _check(_html(_blocks(d)), d))


def test_evidence_rows_cannot_be_published_in_the_news_section():
    d = _digest()
    evidence = [dict(d[0], digest=False)]
    html = _html(_blocks(d))
    out = G.check(html, _diag(), [SUMMARY], [])
    assert any('그날 수집분에 없다' in v or '절 밖' in v or '없다' in v for v in out) and evidence


def test_news_summary_flow_words_are_not_checked_against_the_weekly_flows():
    s = SUMMARY + ' 재무성 집계로 거주자는 지난주 해외채권을 순매수했다.'
    d = _digest(summary=s)
    assert not any('해외채권' in v for v in _check(_html(_blocks(d)), d))


def test_jo_amounts_in_a_summary_are_allowed():
    s = SUMMARY + ' 정부는 경제 대책 규모를 2조 엔으로 잡았다.'
    d = _digest(summary=s)
    assert not any('수치' in v for v in _check(_html(_blocks(d)), d))


def test_caption_uses_korean_media_names():
    assert caption({'source': 'ロイター', 'published': '2026-10-16T21:50:32+09:00', 'url': 'x'}) == '로이터 · 10월 16일'
    assert caption({'source': '時事通信', 'published': '2026-10-16T21:50:32+09:00', 'url': 'x'}) == '지지통신 · 10월 16일'


def test_validate_body_accepts_the_optional_news_section_once():
    body = _html('<!--NEWS:x|제목-->').split('<body data-register="da">')[1].replace('</body>', '')
    body = body.replace('<p>해설이다.</p>', '<p>해설이다.</p>')
    for ph in ('core', 'curve', 'yen', 'flows', 'equity', 'signals', 'next'):
        sec = {'signals': 'scenario'}.get(ph, ph)
        body = body.replace(f'<section data-section="{sec}"><h2>{sec}</h2>',
                            f'<section data-section="{sec}"><h2>{sec}</h2><!--T:{ph}-->', 1)
    assert R.validate_body(body) == []
    twice = body + '<section data-section="news"><h2>이번 주 뉴스</h2></section>'
    assert any('2번' in e for e in R.validate_body(twice))


def test_page_cap_and_official_failures_leave_the_day_incomplete():
    url = lambda feed, p: F.N.LIST_URL.format(feed=feed, page=p)  # noqa: E731
    pages = {url(f, 1): _list_page([_art(ID1, '日銀、利上げ継続', created='10/16')]) for f in F.N.FEEDS}
    _, notes, reach = F.harvest('2026-10-12', '2026-10-17', None, fetch=_fake_fetch(pages),
                                gap=0, max_pages=1)
    assert not F.complete_for('2026-10-12', reach) and any('닿지 못했다' in n for n in notes)

    def down(u, ctx):
        raise OSError('503')
    rows, notes, ok = F.harvest_official(None, 2026, fetch=down)
    assert rows == [] and not ok and notes


def test_today_or_later_is_refused(capsys):
    assert F.main(['--date', '2026-10-17', '--today', '2026-10-17', '--datadir', '/nonexistent']) == 2


def test_a_missing_boj_year_page_is_not_a_failure():
    import urllib.error

    def fetch(u, ctx):
        if 'boj.or.jp' in u:
            raise urllib.error.HTTPError(u, 404, 'nf', {}, None)
        return '<?xml version="1.0"?><rss><channel><item><title>金利の見通し</title>' \
               '<link>https://www.nli-research.co.jp/report/detail/id=1</link>' \
               '<pubDate>Fri, 16 Oct 2026 01:00:00 GMT</pubDate></item></channel></rss>'
    rows, notes, ok = F.harvest_official(None, 2027, fetch=fetch, month=1)
    assert ok and [r['category'] for r in rows] == ['insight']
    assert rows[0]['published'] == '2026-10-16T10:00:00+09:00'


def test_attribute_spelling_does_not_dodge_the_counts():
    d = _digest(4, titles=['日銀総裁発言', '財務相の為替発言', '長期金利の上昇', '国債入札の結果'])
    html = _html(_blocks(d))
    for g in [r['guid'] for r in d]:
        html = html.replace(f'data-news="{g}"', f"data-news='{g}'")
    assert any('갈래당' in v for v in _check(html, d))


def test_odd_spelling_outside_the_section_is_still_outside():
    d = _digest()
    stray = _blocks(d).replace('class="news-item" data-news=', 'class="item" DATA-NEWS=')
    assert any('절 밖' in v for v in _check(_html(_blocks(d), extra_outside=stray), d))


def test_hidden_news_title_does_not_count():
    d = _digest()
    html = _html(_blocks(d)).replace(f'<h2>{R.NEWS_TITLE}</h2>', f'<h2 hidden>{R.NEWS_TITLE}</h2>')
    assert any('제목' in v for v in _check(html, d))


def test_dates_in_japanese_titles_are_not_allowed_figures():
    d = _digest(titles=['日銀総裁、１０月２７日に講演'])
    html = _html(_blocks(d)).replace('단칸이 가를 것이다.', '단칸이 가를 것이다. 정책금리는 27%다.')
    assert any('27' in v for v in _check(html, d))


def test_a_block_cannot_claim_the_news_section_on_itself():
    d = _digest()
    stray = _blocks(d).replace('class="news-item"', 'class="news-item" data-section="news"')
    assert any('절 밖' in v for v in _check(_html(_blocks(d), extra_outside=stray), d))


def test_a_second_news_section_in_other_quotes_is_blocked():
    d = _digest()
    html = _html(_blocks(d)).replace('</body>', "<section data-section='news'><h2>이번 주 뉴스</h2></section></body>")
    assert any('news' in v for v in _check(html, d))


def test_title_hidden_in_a_child_does_not_count():
    d = _digest()
    html = _html(_blocks(d)).replace(f'<h2>{R.NEWS_TITLE}</h2>', f'<h2><span hidden>{R.NEWS_TITLE}</span></h2>')
    assert any('제목' in v for v in _check(html, d))


def test_date_ranges_in_japanese_titles_are_masked():
    assert '27' not in G.title_source('日銀会合、１０月２７～２８日に開催')
    assert '28' not in G.title_source('日銀会合、10月27〜28日に開催')


def test_boj_404_is_tolerated_only_in_january():
    import urllib.error

    def fetch(u, ctx):
        if 'boj.or.jp' in u:
            raise urllib.error.HTTPError(u, 404, 'nf', {}, None)
        return '<?xml version="1.0"?><rss><channel></channel></rss>'
    assert F.harvest_official(None, 2027, fetch=fetch, month=1)[2]
    assert not F.harvest_official(None, 2026, fetch=fetch, month=10)[2]


def test_completeness_is_judged_per_day():
    url = lambda feed, p: F.N.LIST_URL.format(feed=feed, page=p)  # noqa: E731
    pages = {url(f, 1): _list_page([_art(ID1, '日銀、利上げ継続', created='10/14'),
                                    _art(ID2, '長期金利が上昇', created='10/13')]) for f in F.N.FEEDS}
    pages[url('market', 1)] = _list_page([_art(ID3, '日経平均が続落', created='10/15'),
                                          _art(ID1, '日銀、利上げ継続', created='10/14')])  # 10/14 앞에 못 닿음
    rows, notes, reach = F.harvest('2026-10-12', '2026-10-17', None, fetch=_fake_fetch(pages),
                                   gap=0, max_pages=1)
    assert F.complete_for('2026-10-15', reach) and not F.complete_for('2026-10-14', reach)
    assert not F.complete_for('2026-10-12', reach)


def test_a_feed_that_ran_out_of_pages_counts_as_read_to_the_end():
    url = lambda feed, p: F.N.LIST_URL.format(feed=feed, page=p)  # noqa: E731
    pages = {url(f, 1): _list_page([_art(ID1, '日銀、利上げ継続', created='10/14')]) for f in F.N.FEEDS}
    _, _, reach = F.harvest('2026-10-12', '2026-10-17', None, fetch=_fake_fetch(pages), gap=0, max_pages=5)
    assert F.complete_for('2026-10-12', reach)          # 2쪽이 0건 = 목록 끝


def test_a_failed_feed_leaves_every_day_incomplete():
    def broken(u, ctx):
        raise OSError('down')
    _, _, reach = F.harvest('2026-10-12', '2026-10-17', None, fetch=broken, gap=0)
    assert not F.complete_for('2026-10-16', reach)


def test_digest_rows_skip_non_korean_summaries(tmp_path):
    base = tmp_path / 'jn'
    _write_day(base, '2026-10-16', [
        {'guid': ID1, 'title': '日銀', 'source': 'ロイター', 'category': 'macro',
         'published': '2026-10-16T23:00:00+09:00', 'summary_ko': '日銀の総裁は述べた。' * 20}])
    assert B.digest_rows('2026-W42', str(base)) == []


def test_undated_rows_leave_the_feed_unread():
    url = lambda feed, p: F.N.LIST_URL.format(feed=feed, page=p)  # noqa: E731
    pages = {url(f, 1): _list_page([_art(ID1, '日銀', created='10/14')]) for f in F.N.FEEDS}
    pages[url('bus_all', 1)] = _list_page([_art(ID2, '日銀', created='昨日'), _art(ID1, '日銀', created='10/14')])
    _, notes, reach = F.harvest('2026-10-15', '2026-10-17', None, fetch=_fake_fetch(pages), gap=0)
    assert not F.complete_for('2026-10-16', reach) and any('날짜' in n for n in notes)


def test_digest_rows_skip_kanji_fragments_and_self_corrections(tmp_path):
    base = tmp_path / 'jn'
    ok = '도쿄증권거래소 그로스 시장 지수가 15일 급락했다. ' * 8
    rows = [{'guid': g, 'title': '東証', 'source': 'ロイター', 'category': 'market',
             'published': '2026-10-15T15:00:00+09:00', 'summary_ko': s}
            for g, s in ((ID1, 'G20 財務相·中央銀行総裁会議가 15일 열렸다. ' + ok),
                         (ID2, '东证 성장시장... 아니, 다시 정리합니다.\n\n' + ok),
                         (ID3, ok))]
    _write_day(base, '2026-10-15', rows)
    assert [r['guid'] for r in B.digest_rows('2026-W42', str(base))] == [ID3]


BAD_SUMMARY = SUMMARY.replace('금융정책결정회의', '金融政策決定会合')


def test_a_digest_row_with_kanji_cannot_be_published_or_demand_the_section():
    d = _digest(summary=BAD_SUMMARY)
    # 실을 수 없는 후보뿐이면 절을 요구하지 않는다
    assert not [m for m in _check(_html(), d) if '절이 없다' in m]
    # 실으면 사유를 대고 막는다 — 4a1500c 이전 판정으로 만든 <KEY>.news.json 이 남은 경우
    out = _check(_html(_blocks(d)), d)
    assert any('실을 수 없다' in m and '金融政策決定会合' in m for m in out)


def test_numbers_of_unusable_summaries_are_not_number_sources():
    good = _digest(summary=SUMMARY)[0]
    bad = dict(good, guid='b' * 40, summary_ko='매출은 98765억 엔이다. 아니, 다시 정리합니다.\n\n' + SUMMARY)
    evidence = {'title': 't', 'summary_ko': '東証 54321'}
    texts = G.number_sources([good, bad, evidence])
    assert SUMMARY in texts and not any('98765' in t or '54321' in t for t in texts)
    assert G.title_source(good['title']) in texts


# ── 재수집은 합친다·정해진 날은 다시 넘기지 않는다(2026-11-19) ─────────────────
ID4, ID5 = 'd' * 40, 'e' * 40
SUM = '일본은행 총재가 금리 인상을 이어 가겠다고 밝혔다. ' * 4


def _day_rows(*arts):
    return [dict(r, created='10/16') for r in F.N.parse_list(_list_page(list(arts)), 'bus_all')]


def _summ(items, bodydir, system=None):
    n = 0
    for it in items:
        if it.get('body_file') and not it.get('summary_ko'):
            it['summary_ko'] = SUM
            n += 1
    return n


def _detail_url(i):
    return f'https://finance.yahoo.co.jp/news/detail/{i}'


def _first(tmp_path, arts, details):
    return F.collect_day('2026-10-16', _day_rows(*arts), [], '2026-10-17', str(tmp_path / 'b'), None, True, [],
                         fetch=_fake_fetch({}, details), summarize=_summ, datadir=str(tmp_path))


def test_a_rerun_with_a_shrunk_list_keeps_what_was_summarised(tmp_path):
    p1 = _first(tmp_path, [_art(ID1, '日銀の植田総裁、利上げ継続を表明'), _art(ID2, '長期金利が上昇、国債売り')],
                {_detail_url(ID1): _detail(), _detail_url(ID2): _detail()})
    assert {it['guid'] for it in p1['items']} == {ID1, ID2}
    before = json.loads((tmp_path / 'news' / '2026-10-16.json').read_text())
    # 다음 실행: ID1 은 50쪽 밖으로 밀려 목록에 없고 새 기사 ID3 이 보인다
    p2 = F.collect_day('2026-10-16', _day_rows(_art(ID2, '長期金利が上昇、国債売り'), _art(ID3, '円相場が下落、円安進む')),
                       [], '2026-10-17', str(tmp_path / 'b2'), None, False, [],
                       fetch=_fake_fetch({}, {_detail_url(ID3): _detail()}), summarize=_summ, datadir=str(tmp_path))
    assert {it['guid'] for it in p2['items']} == {ID1, ID2, ID3}
    old = {it['guid']: it for it in before['items']}
    new = {it['guid']: it for it in p2['items']}
    assert new[ID1] == old[ID1] and new[ID2] == old[ID2]          # 보관분은 글자 하나 안 바뀐다
    assert p2['harvested'] == p1['harvested'] == 2 and p2['complete']   # 다 읽었던 날은 그대로 완주


def test_kept_items_hold_their_slots(tmp_path):
    arts = [_art(ID1, '日銀、利上げ継続'), _art(ID2, '長期金利が上昇'), _art(ID3, '円相場が下落')]
    _first(tmp_path, arts, {_detail_url(i): _detail() for i in (ID1, ID2, ID3)})
    fetch = _fake_fetch({}, {_detail_url(ID4): _detail()})
    p = F.collect_day('2026-10-16', _day_rows(_art(ID4, '物価見通しを上方修正')), [], '2026-10-17',
                      str(tmp_path / 'b2'), None, False, [], fetch=fetch, summarize=_summ, datadir=str(tmp_path))
    assert [it['guid'] for it in p['items']] == [ID1, ID2, ID3]   # 매크로 세 자리가 찼다
    assert _detail_url(ID4) not in fetch.calls                    # 찬 갈래는 본문도 받지 않는다


def test_an_outage_rerun_leaves_the_day_alone(tmp_path):
    p1 = _first(tmp_path, [_art(ID1, '日銀の植田総裁、利上げ継続を表明')], {_detail_url(ID1): _detail()})

    def down(u, ctx):
        raise OSError('down')
    p2 = F.collect_day('2026-10-16', [], [], '2026-10-17', str(tmp_path / 'b2'), None, False, ['목록 실패'],
                       fetch=down, summarize=_summ, datadir=str(tmp_path))
    assert p2['items'] == p1['items'] and p2['harvested'] == p1['harvested'] and p2['dropped'] == p1['dropped']
    assert p2['complete']


def test_an_unsummarised_kept_item_is_refetched_under_a_fresh_name(tmp_path):
    path = tmp_path / 'news' / '2026-10-16.json'
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({'report_date': '2026-10-16', 'complete': False, 'items': [
        {'guid': ID1, 'url': _detail_url(ID1), 'title': '日銀の植田総裁、利上げ継続を表明', 'source': 'ロイター',
         'published': '2026-10-16T18:42:12+09:00', 'category': 'macro', 'feed': 'bus_all',
         'body_chars': 500, 'body_file': '07-macro.txt', 'summary_ko': '日銀の総裁は述べた。' * 20}]},
        ensure_ascii=False))
    seen = []

    def summ(items, bodydir, system=None):
        for it in items:
            if it.get('body_file') and not it.get('summary_ko'):
                seen.append(it['body_file'])
                it['summary_ko'] = SUM
        return len(seen)
    p = F.collect_day('2026-10-16', [], [], '2026-10-17', str(tmp_path / 'b'), None, False, [],
                      fetch=_fake_fetch({}, {_detail_url(ID1): _detail()}), summarize=summ,
                      datadir=str(tmp_path), lists_read=False)
    assert seen == ['01-macro.txt'] and p['items'][0]['summary_ko'] == SUM   # 일본어 요약을 지우고 다시


def test_a_failed_refetch_keeps_the_item_and_keeps_the_day_open(tmp_path):
    path = tmp_path / 'news' / '2026-10-16.json'
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({'report_date': '2026-10-16', 'complete': True, 'lists_settled': True,
                                'official_ok': True, 'attempts': 1, 'items': [
        {'guid': ID1, 'url': _detail_url(ID1), 'title': '日銀の植田総裁、利上げ継続を表明', 'source': 'ロイター',
         'published': '2026-10-16T18:42:12+09:00', 'category': 'macro', 'feed': 'bus_all',
         'body_chars': 500, 'body_file': '07-macro.txt'}]}, ensure_ascii=False))

    def down(u, ctx):
        raise OSError('503')
    p = F.collect_day('2026-10-16', [], [], '2026-10-17', str(tmp_path / 'b'), None, False, [],
                      fetch=down, summarize=_summ, datadir=str(tmp_path), lists_read=False)
    it = p['items'][0]
    assert it['guid'] == ID1 and it['body_chars'] > 0 and 'body_file' not in it
    assert not F.done(str(path))


def test_a_stored_item_is_dropped_only_by_current_rules(tmp_path):
    path = tmp_path / 'news' / '2026-10-16.json'
    path.parent.mkdir(parents=True)
    row = {'url': _detail_url(ID1), 'title': '日銀の植田総裁、利上げ継続を表明', 'source': 'ロイター',
           'published': '2026-10-16T18:42:12+09:00', 'category': 'macro', 'feed': 'bus_all', 'body_chars': 500,
           'summary_ko': SUM}
    path.write_text(json.dumps({'report_date': '2026-10-16', 'complete': True, 'items': [
        dict(row, guid=ID1), dict(row, guid=ID2, source='LIMO'),
        dict(row, guid=ID3, published='2026-10-15T09:00:00+09:00')]}, ensure_ascii=False))
    p = F.collect_day('2026-10-16', [], [], '2026-10-17', str(tmp_path / 'b'), None, False, [],
                      fetch=_fake_fetch({}), summarize=_summ, datadir=str(tmp_path), lists_read=False)
    assert [it['guid'] for it in p['items']] == [ID1]
    assert any('매체' in n for n in p['notes']) and any('날짜' in n for n in p['notes'])


def test_a_refetched_item_whose_page_moved_to_another_day_is_dropped(tmp_path):
    path = tmp_path / 'news' / '2026-10-17.json'
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({'report_date': '2026-10-17', 'complete': True, 'items': [
        {'guid': ID1, 'url': _detail_url(ID1), 'title': '日銀の植田総裁、利上げ継続を表明', 'source': 'ロイター',
         'published': '2026-10-17T08:00:00+09:00', 'category': 'macro', 'feed': 'bus_all', 'body_chars': 500}]},
        ensure_ascii=False))
    p = F.collect_day('2026-10-17', [], [], '2026-10-18', str(tmp_path / 'b'), None, False, [],
                      fetch=_fake_fetch({}, {_detail_url(ID1): _detail()}),   # 기사면은 10/16
                      summarize=_summ, datadir=str(tmp_path), lists_read=False)
    assert p['items'] == [] and any('기사면 날짜' in n for n in p['notes'])


def test_a_first_run_body_outage_is_retried_not_frozen_empty(tmp_path):
    def down(u, ctx):
        raise OSError('503')
    p = F.collect_day('2026-10-16', _day_rows(_art(ID1, '日銀、利上げ継続')), [], '2026-10-17',
                      str(tmp_path / 'b'), None, True, [], fetch=down, summarize=_summ, datadir=str(tmp_path))
    path = str(tmp_path / 'news' / '2026-10-16.json')
    assert p['items'] == [] and [r['guid'] for r in p['retry']] == [ID1] and not F.done(path)
    # 다음 실행은 목록 없이 retry 만 다시 받아 채운다
    p2 = F.collect_day('2026-10-16', [], [], '2026-10-17', str(tmp_path / 'b2'), None, False, [],
                       fetch=_fake_fetch({}, {_detail_url(ID1): _detail()}), summarize=_summ,
                       datadir=str(tmp_path), lists_read=False)
    assert [it['guid'] for it in p2['items']] == [ID1] and p2['retry'] == [] and F.done(path)


def _pages_capped(day_created='10/16'):
    url = lambda feed, p: F.N.LIST_URL.format(feed=feed, page=p)  # noqa: E731
    pages = {url(f, 1): _list_page([_art(ID1, '日銀、利上げ継続', created='10/15')]) for f in F.N.FEEDS}
    # stocks 는 1쪽 상한 안에 10/16 뒤 기사만 — 그날 앞에 못 닿는다
    pages[url('stocks', 1)] = _list_page([_art(ID2, '日経平均が続落', created='10/17')])
    return pages


def test_a_capped_list_settles_the_day_but_complete_stays_false(tmp_path):
    rows, notes, reach = F.harvest('2026-10-16', '2026-10-18', None, fetch=_fake_fetch(_pages_capped()),
                                   gap=0, max_pages=1)
    assert reach['stocks']['capped'] and F.settled_for('2026-10-16', reach)
    assert not F.complete_for('2026-10-16', reach)
    p = F.collect_day('2026-10-16', rows, [], '2026-10-18', str(tmp_path / 'b'), None, False, notes,
                      fetch=_fake_fetch({}), summarize=_summ, datadir=str(tmp_path), reach=reach, off_ok=True)
    assert not p['complete'] and p['lists_settled'] and 'stocks' in p['settled_why']
    assert F.done(str(tmp_path / 'news' / '2026-10-16.json'))      # 빈 날이라도 정해졌으면 끝


def test_a_transient_list_failure_is_retried_up_to_the_attempt_limit(tmp_path):
    def broken(u, ctx):
        raise OSError('down')
    path = str(tmp_path / 'news' / '2026-10-16.json')
    for n in range(1, F.MAX_ATTEMPTS + 1):
        rows, notes, reach = F.harvest('2026-10-16', '2026-10-18', None, fetch=broken, gap=0)
        assert not F.settled_for('2026-10-16', reach)
        p = F.collect_day('2026-10-16', rows, [], '2026-10-18', str(tmp_path / 'b'), None, False, notes,
                          fetch=broken, summarize=_summ, datadir=str(tmp_path), reach=reach, off_ok=True)
        assert p['attempts'] == n and F.done(path) == (n == F.MAX_ATTEMPTS)
    assert '4회' in p['settled_why']


def test_an_official_outage_does_not_freeze_until_the_limit(tmp_path):
    rows, notes, reach = F.harvest('2026-10-16', '2026-10-18', None, fetch=_fake_fetch(_pages_capped()),
                                   gap=0, max_pages=1)
    F.collect_day('2026-10-16', rows, [], '2026-10-18', str(tmp_path / 'b'), None, False, notes,
                  fetch=_fake_fetch({}), summarize=_summ, datadir=str(tmp_path), reach=reach, off_ok=False)
    path = str(tmp_path / 'news' / '2026-10-16.json')
    d = json.loads(Path(path).read_text())
    assert F.lists_ready(d) and not F.done(path)          # 목록은 정해졌다 — 다음 실행은 공식 출처만


def test_main_pages_lists_only_for_unsettled_days(tmp_path, monkeypatch):
    news = tmp_path / 'news'
    news.mkdir()
    settled = {'complete': False, 'lists_settled': True, 'official_ok': True, 'attempts': 1, 'retry': [],
               'items': [{'guid': ID1, 'url': _detail_url(ID1), 'title': '日銀の植田総裁、利上げ継続を表明',
                          'source': 'ロイター', 'published': '2026-10-16T18:42:12+09:00', 'category': 'macro',
                          'feed': 'bus_all', 'body_chars': 500}]}       # 요약만 빠졌다
    (news / '2026-10-16.json').write_text(json.dumps(dict(settled, report_date='2026-10-16'), ensure_ascii=False))
    for day in ('2026-10-12', '2026-10-13', '2026-10-14', '2026-10-15'):
        (news / f'{day}.json').write_text(json.dumps({'report_date': day, 'complete': True, 'lists_settled': True,
                                                      'official_ok': True, 'attempts': 1, 'items': []}))
    calls = []
    monkeypatch.setattr(F, 'harvest', lambda *a, **k: calls.append(a) or ([], [], {}))
    monkeypatch.setattr(F, 'harvest_official', lambda *a, **k: ([], [], True))
    monkeypatch.setattr(F, '_context', lambda: None)
    monkeypatch.setattr(F, 'get', _fake_fetch({}, {_detail_url(ID1): _detail()}))
    monkeypatch.setattr(F, 'summarize_chosen', lambda chosen, sub, summarize=None: _summ(chosen, sub))
    assert F.main(['--datadir', str(tmp_path), '--bodydir', str(tmp_path / 'b'), '--today', '2026-10-17']) == 0
    assert calls == []                                    # 목록은 한 쪽도 넘기지 않았다
    assert F.done(str(news / '2026-10-16.json'))
    assert F.main(['--datadir', str(tmp_path), '--bodydir', str(tmp_path / 'b'), '--today', '2026-10-17',
                   '--date', '2026-10-16', '--refresh']) == 1 and calls   # refresh 는 목록을 넘긴다(여기선 0행)


def test_finalize_with_kept_rows_fills_only_free_slots():
    keep = [{'guid': 'k1', 'category': 'macro', 'title': '日銀総裁、物価に言及', 'body_chars': 1,
             'published': '2026-10-16T10:00:00+09:00'}]
    rows = [{'guid': g, 'category': 'macro', 'title': t, 'body_chars': 500, 'published': '2026-10-16T10:00:00+09:00'}
            for g, t in (('n1', '日銀総裁、物価に言及す'), ('n2', '長期金利が上昇'), ('n3', '国債入札が不調'),
                         ('n4', '財務相、為替介入に言及'))]
    got = [r['guid'] for r in F.N.finalize(rows, '2026-10-16', keep=keep)]
    assert got == ['k1', 'n2', 'n3']                      # n1 은 보관분의 재탕, 자리는 셋


def _pending_store(tmp_path, day='2026-10-16', extra=()):
    path = tmp_path / 'news' / f'{day}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {'source': 'ロイター', 'published': f'{day}T18:42:12+09:00', 'category': 'macro', 'feed': 'bus_all'}
    items = [dict(row, guid=ID1, url=_detail_url(ID1), title='日銀の植田総裁、利上げ継続を表明',
                  body_chars=500, body_file='01-macro.txt')] + list(extra)
    path.write_text(json.dumps({'report_date': day, 'complete': True, 'lists_settled': True, 'official_ok': True,
                                'attempts': 1, 'items': items}, ensure_ascii=False))
    return str(path), row


def test_a_blank_refetch_page_does_not_drop_a_stored_item(tmp_path):
    path, _ = _pending_store(tmp_path)
    p = F.collect_day('2026-10-16', [], [], '2026-10-17', str(tmp_path / 'b'), None, False, [],
                      fetch=_fake_fetch({}, {_detail_url(ID1): '<html></html>'}), summarize=_summ,
                      datadir=str(tmp_path), lists_read=False)
    assert [it['guid'] for it in p['items']] == [ID1] and p['items'][0]['body_chars'] > 0
    assert 'body_file' not in p['items'][0] and not F.done(path)


def test_a_dropped_stored_item_frees_its_slot_for_a_fresh_candidate(tmp_path):
    sticky = [{'guid': g, 'url': _detail_url(g), 'title': t, 'source': 'ロイター', 'category': 'macro',
               'feed': 'bus_all', 'published': '2026-10-17T09:00:00+09:00', 'body_chars': 500,
               'body_file': f'0{n}-macro.txt', 'summary_ko': SUM}
              for n, g, t in ((2, ID2, '長期金利が上昇、国債売り'), (3, ID3, '円相場が下落、円安進む'))]
    path, _ = _pending_store(tmp_path, '2026-10-17', sticky)
    raw = json.loads(Path(path).read_text())
    raw['items'][0]['published'] = '2026-10-17T08:00:00+09:00'
    Path(path).write_text(json.dumps(raw, ensure_ascii=False))
    rows = [dict(r, created='10/17') for r in F.N.parse_list(_list_page([_art(ID4, '物価見通しを上方修正')]), 'bus_all')]
    detail4 = _detail().replace('2026-10-16T18:42:12', '2026-10-17T11:00:00')
    p = F.collect_day('2026-10-17', rows, [], '2026-10-18', str(tmp_path / 'b'), None, True, [],
                      fetch=_fake_fetch({}, {_detail_url(ID1): _detail(),          # 기사면은 10/16 으로 옮겨 갔다
                                             _detail_url(ID4): detail4}),
                      summarize=_summ, datadir=str(tmp_path))
    assert [it['guid'] for it in p['items']] == [ID2, ID3, ID4]
    names = [it.get('body_file') for it in p['items']]
    assert len(set(names)) == 3                              # 보관분 이름과 겹치지 않는다


def test_healthy_empty_lists_settle_the_day(tmp_path):
    rows, notes, reach = F.harvest('2026-10-16', '2026-10-18', None, fetch=_fake_fetch({}), gap=0)
    assert rows == [] and F.complete_for('2026-10-16', reach)
    p = F.collect_day('2026-10-16', rows, [], '2026-10-18', str(tmp_path / 'b'), None, True, notes,
                      fetch=_fake_fetch({}), summarize=_summ, datadir=str(tmp_path), reach=reach, off_ok=True)
    assert p['complete'] and p['lists_settled'] and p['attempts'] == 1
    assert F.done(str(tmp_path / 'news' / '2026-10-16.json'))


# ── codex 구현 2회차 지적(2026-11-19) ────────────────────────────────────────
def test_a_first_run_body_save_failure_is_retried_not_frozen(tmp_path):
    sub = tmp_path / 'b' / '2026-10-16'
    (sub / '01-macro.txt').mkdir(parents=True)             # 그 이름이 디렉터리 — 쓰기가 OSError 로 죽는다
    p = _first(tmp_path, [_art(ID1, '日銀の植田総裁、利上げ継続を表明')], {_detail_url(ID1): _detail()})
    path = str(tmp_path / 'news' / '2026-10-16.json')
    assert p['items'] == [] and [r['guid'] for r in p['retry']] == [ID1]
    assert not F.done(path)                                # 기사를 못 실은 채 굳지 않는다
    p2 = F.collect_day('2026-10-16', [], [], '2026-10-17', str(tmp_path / 'b2'), None, False, [],
                       fetch=_fake_fetch({}, {_detail_url(ID1): _detail()}), summarize=_summ,
                       datadir=str(tmp_path), lists_read=False)
    assert [it['guid'] for it in p2['items']] == [ID1] and p2['retry'] == [] and F.done(path)


def _queued(tmp_path):
    """첫 실행에서 본문이 503 — ID1 이 `retry` 에 든다."""
    def down(u, ctx):
        raise OSError('503')
    p = F.collect_day('2026-10-16', _day_rows(_art(ID1, '日銀の植田総裁、利上げ継続を表明')), [], '2026-10-17',
                      str(tmp_path / 'b'), None, True, [], fetch=down, summarize=_summ, datadir=str(tmp_path))
    assert [(r['guid'], r['category']) for r in p['retry']] == [(ID1, 'macro')]


def _rerun_queued(tmp_path):
    fetch = _fake_fetch({}, {_detail_url(ID1): _detail()})
    p = F.collect_day('2026-10-16', [], [], '2026-10-17', str(tmp_path / 'b2'), None, False, [],
                      fetch=fetch, summarize=_summ, datadir=str(tmp_path), lists_read=False)
    return p, fetch


def test_a_queued_retry_is_screened_by_the_current_media_rule(tmp_path, monkeypatch):
    _queued(tmp_path)
    monkeypatch.setattr(F.N, 'MEDIA_RANK', {k: v for k, v in F.N.MEDIA_RANK.items() if k != 'ロイター'})
    p, fetch = _rerun_queued(tmp_path)
    assert p['items'] == [] and p['retry'] == [] and fetch.calls == []     # 본문도 받지 않는다
    assert any('다시 받을 후보 뺌' in n and '매체' in n for n in p['notes'])
    assert F.done(str(tmp_path / 'news' / '2026-10-16.json'))


def test_a_queued_retry_is_screened_by_the_current_category_rule(tmp_path, monkeypatch):
    _queued(tmp_path)
    monkeypatch.setattr(F.N, 'classify', lambda title, feed=None: None)
    p, fetch = _rerun_queued(tmp_path)
    assert p['items'] == [] and p['retry'] == [] and fetch.calls == []
    assert any('다시 받을 후보 뺌' in n and '갈래' in n for n in p['notes'])


def test_a_queued_retry_takes_its_current_category(tmp_path, monkeypatch):
    _queued(tmp_path)
    monkeypatch.setattr(F.N, 'classify', lambda title, feed=None: 'policy')
    p, _ = _rerun_queued(tmp_path)
    assert [(it['guid'], it['category']) for it in p['items']] == [(ID1, 'policy')]
    assert p['items'][0]['body_file'].endswith('-policy.txt')


def test_a_refetched_stored_item_and_a_fresh_one_do_not_share_a_body_file(tmp_path):
    path, _ = _pending_store(tmp_path)                      # ID1: 본문은 받았고 요약이 없다(옛 이름 01-macro.txt)
    seen = {}

    def summ(items, bodydir, system=None):
        for it in items:
            if it.get('body_file') and not it.get('summary_ko'):
                seen[it['guid']] = Path(bodydir, it['body_file']).read_text(encoding='utf-8').splitlines()[0]
                it['summary_ko'] = SUM
        return len(seen)
    p = F.collect_day('2026-10-16', _day_rows(_art(ID4, '物価見通しを上方修正')), [], '2026-10-17',
                      str(tmp_path / 'b'), None, True, [],
                      fetch=_fake_fetch({}, {_detail_url(ID1): _detail(), _detail_url(ID4): _detail()}),
                      summarize=summ, datadir=str(tmp_path))
    assert [it['guid'] for it in p['items']] == [ID1, ID4]
    names = [it['body_file'] for it in p['items']]
    assert len(set(names)) == 2                             # 1단계(보관)와 2단계(새 기사)가 같은 번호·갈래다
    assert seen == {ID1: '# 日銀の植田総裁、利上げ継続を表明', ID4: '# 物価見通しを上方修正'}   # 요약기는 제 본문을 읽는다


def test_a_queued_official_row_is_checked_by_date_only():
    off = {'guid': 'o1', 'title': '研究員の眼', 'source': 'ニッセイ基礎研究所', 'category': 'insight', 'official': True,
           'published': '2026-10-16T09:00:00+09:00'}
    rows, notes = F._requeue([off, dict(off, guid='o2', published='2026-10-15T09:00:00+09:00')], '2026-10-16')
    assert [r['guid'] for r in rows] == ['o1'] and rows[0]['category'] == 'insight'   # 허용 목록·제목 분류 밖
    assert len(notes) == 1 and '날짜' in notes[0]


def test_a_late_japan_weekly_gets_the_late_line_and_still_passes_the_gate():
    """늦은 글(2026-12-03, 주간 설계 v1.4 §2.7(3)) — 일간과 같은 한 줄을 머리 카드 앞에 단다. 일본 게이트가 막지 않는다."""
    root = Path(__file__).resolve().parents[3]
    d = json.loads((root / 'japan/data/2026-W48.json').read_text(encoding='utf-8'))      # 실제 W48 진단
    body = _html().replace('<body data-register="da">', '').replace('</body>', '')
    html = R.assemble(body, {'title': '제목', 'summary': '요약', 'late': True, 'published': '2026-12-08'}, d)
    assert html.count('data-late="2026-12-08"') == 1
    assert html.index('늦게 올린 글 · 2026년 12월 8일') < html.index('<h1>')
    plain = R.assemble(body, {'title': '제목', 'summary': '요약'}, d)
    assert 'data-late=' not in plain
    assert G.check(html, d, [], []) == G.check(plain, d, [], [])

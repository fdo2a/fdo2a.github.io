"""뉴스 자리표시 확장과 그 우회 차단."""
from us import news_expand as X
from us import style
from us.news_gate import check as news_check

SUMMARY = ('연준이 기준금리 인상을 결정했다. 시장은 추가 인상을 반영했다. 채권 금리는 상승했다. '
           '주가는 하락했다. 달러는 강세였다.')
NEWS = {'report_date': '2026-09-25', 'items': [
    {'guid': 'g1', 'source': 'CNBC', 'category': 'macro', 'url': 'https://www.cnbc.com/x',
     'published': '2026-09-25T13:00:00+00:00', 'summary_ko': SUMMARY},
    {'guid': 'g2', 'source': 'Yahoo!ニュース', 'wire': '共同通信', 'region': 'japan',
     'url': 'https://news.yahoo.co.jp/a', 'published': '2026-09-25T01:00:00+00:00',
     'summary_ko': '일본은행이 금리를 동결했습니다.'},
    {'guid': 'g3', 'source': 'x', 'url': 'https://www.boj.or.jp/en/y.pdf',
     'published': '2026-09-18T01:00:00+00:00', 'summary_ko': '결정했다.'},
]}


def test_placeholder_becomes_the_standard_block_with_the_verbatim_summary():
    out, errs = X.expand('<!--NEWS:g1|연준 인상-->', NEWS)
    assert errs == []
    assert 'data-news="g1"' in out and '연준 인상' in out and 'CNBC · 9월 25일' in out
    assert f'<p data-summary="g1">{SUMMARY}</p>' in out


def test_link_sentence_is_appended():
    out, _ = X.expand('<!--NEWS:g1|연준 인상|같은 날 2년물이 올랐다.-->', NEWS)
    assert out.count('같은 날 2년물이 올랐다.') == 1


def test_polite_summary_is_refused_and_the_placeholder_left_in_place():
    out, errs = X.expand('<!--NEWS:g2|일본은행 동결-->', NEWS)
    assert errs and '습니다' in errs[0] and '<!--NEWS:g2' in out


def test_boj_url_gets_its_korean_name():
    assert X.caption(NEWS['items'][2]) == '일본은행 · 9월 18일'


def test_unknown_guid_is_an_error():
    _, errs = X.expand('<!--NEWS:zz|제목-->', NEWS)
    assert errs and '수집분에 없는' in errs[0]


def _runs(html):
    return [f for f in style.findings(html) if '이어졌다' in str(f)]


def test_summary_paragraph_is_exempt_from_the_ending_run_check():
    out, _ = X.expand('<!--NEWS:g1|연준 인상-->', NEWS)
    # 데스크 문서는 2026-11-06 부터 어미 반복을 세지 않는다 — 면제가 표시에 묶여 있는지는
    # 반복 검사가 아직 도는 선언 없는 문서로 본다(면제는 `_prose_html` 이라 문서 종류와 무관).
    wrap = '<body><section><h2>오늘의 뉴스</h2>{}</section></body>'
    assert not _runs(wrap.format(out))
    # 같은 문단을 작성자가 직접 쓰면(표시 없음) 「~다」 연속으로 걸린다 — 면제가 표시에 묶여 있다.
    assert _runs(wrap.format(out.replace(' data-summary="g1"', '')))


def test_prose_hidden_under_data_summary_is_blocked_by_the_news_gate():
    fake = ('<section><h2>오늘의 뉴스</h2><div class="news-item" data-news="g1">'
            '<p class="news-head">제목</p><p data-summary="g1">작성자가 지어낸 문장이다.</p></div></section>')
    assert any('data-summary' in v for v in news_check(fake, NEWS, '2026-09-25'))


def test_single_quoted_marker_is_neither_exempt_nor_unchecked():
    # codex #6: 작은따옴표 꼴로 표시하면 문체 면제는 받고 원문 대조는 피하던 길.
    fake = ('<section><h2>오늘의 뉴스</h2><div class="news-item" data-news="g1">'
            "<p class=\"news-head\">제목</p><p data-summary='g1'>지어낸 문장이다.</p></div></section>")
    assert any('data-summary' in v for v in news_check(fake, NEWS, '2026-09-25'))
    wrap = '<body>{}</body>'
    runs = ('<p data-summary=\'g1\'>연준이 결정했다. 시장이 반영했다. 금리는 상승했다. '
            '주가는 하락했다.</p>')
    assert _runs(wrap.format(runs))


def test_literal_entity_in_a_summary_survives_expansion_and_the_gate():
    # codex #7: 요약에 글자 그대로 &amp; 가 있으면 확장 뒤 게이트가 거절하던 길.
    news = {'report_date': '2026-09-25', 'items': [
        {'guid': 'e1', 'source': 'CNBC', 'published': '2026-09-25T00:00:00+00:00',
         'summary_ko': 'S&amp;P 지수와 R&D 투자가 늘었다.'}]}
    out, errs = X.expand('<!--NEWS:e1|제목-->', news)
    assert errs == [] and X.summary_violations(out, news) == []


def test_nli_url_gets_its_korean_name():
    """실제 도메인은 nli-research.co.jp 다 — nli-research.jp 로 찾으면 영영 안 맞는다."""
    item = {'url': 'http://www.nli-research.co.jp/report/detail/id=86896?site=nli',
            'source': 'ニッセイ基礎研究所', 'published': '2026-09-25T09:00:00+09:00'}
    assert X.caption(item) == '닛세이기초연구소 · 9월 25일'


def test_reuters_wire_names_the_carrier():
    """작성자 지시문: Investing.com 이 전재한 로이터 기사는 「로이터(Investing.com)」."""
    item = {'url': 'https://www.investing.com/news/economy-news/x', 'wire': 'Reuters',
            'source': 'Investing.com', 'published': '2026-09-25T10:00:00Z'}
    assert X.caption(item) == '로이터(Investing.com) · 9월 25일'


def test_other_wires_keep_their_own_name():
    item = {'url': 'https://news.yahoo.co.jp/articles/x', 'wire': '교도통신',
            'source': 'Yahoo!ニュース', 'published': '2026-09-25T10:00:00+09:00'}
    assert X.caption(item) == '교도통신 · 9월 25일'


# ── 연결 문장의 숫자(2026-11-29 「숫자는 코드가 채운다」 US 뉴스, 사고 fa1d090f) ─────────────────
import json as _json
import os as _os
import subprocess as _sp

import pytest as _pytest

_SITE = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))))


def _para(guid, summary, link):
    return f'<p data-summary="{guid}">{summary} {link}</p>'


def test_link_sentence_with_a_quantity_is_a_violation_when_on():
    html = _para('g1', SUMMARY, '이날 WTI는 85.70달러로 0.20% 올랐다.')
    v = X.summary_violations(html, NEWS, link_quantities=True)
    assert len(v) == 1 and '85.70달러' in v[0] and '0.20%' in v[0] and '산업 섹션' in v[0]


def test_link_quantities_are_off_by_default():
    html = _para('g1', SUMMARY, '이날 WTI는 85.70달러로 0.20% 올랐다.')
    assert X.summary_violations(html, NEWS) == []


def test_dates_identifiers_and_fixed_names_in_a_link_sentence_pass():
    for link in ('9월 29일 개장에 같은 재료가 다시 시험된다.', 'H100 공급이 같은 날 화제가 됐다.',
                 '10년물과 S&P 500 이 같은 방향이었다.', '3분기 실적 발표가 남았다.'):
        assert X.summary_violations(_para('g1', SUMMARY, link), NEWS, link_quantities=True) == [], link


def test_counted_days_in_a_link_sentence_are_quantities():
    v = X.summary_violations(_para('g1', SUMMARY, '3거래일 연속 같은 흐름이다.'), NEWS, link_quantities=True)
    assert len(v) == 1


def _git_show(spec):
    r = _sp.run(['git', 'show', spec], cwd=_SITE, capture_output=True, text=True)
    if r.returncode != 0:
        _pytest.skip(f'git 이력 없음: {spec}')
    return r.stdout


def test_the_11_17_incident_draft_is_caught():
    html = _git_show('fa1d090f^:news/2026-11-17.html')
    news = _json.loads(_git_show('fa1d090f^:data/news/2026-11-17.json'))
    v = X.summary_violations(html, news, link_quantities=True)
    assert any('85.70달러' in m and '0.20%' in m for m in v)
    assert len(v) == 3
    assert X.summary_violations(html, news) == []          # 꺼진 판 = 지금 판정


@_pytest.mark.parametrize('day', ['2026-11-23', '2026-11-24', '2026-11-25', '2026-11-27'])
def test_published_posts_since_11_23_have_no_link_quantities(day):
    html_p = _os.path.join(_SITE, 'news', f'{day}.html')
    news_p = _os.path.join(_SITE, 'data', 'news', f'{day}.json')
    if not (_os.path.exists(html_p) and _os.path.exists(news_p)):
        _pytest.skip('발행본 없음')
    html = open(html_p, encoding='utf-8').read()
    news = _json.load(open(news_p, encoding='utf-8'))
    assert X.summary_violations(html, news, link_quantities=True) == X.summary_violations(html, news)


def test_link_rule_switch_is_us_from_11_23_and_kr_news_from_11_19():
    on = X.link_quantities_on
    assert on('us', '2026-11-23') and on('us', '2026-12-01')
    assert not on('us', '2026-11-20') and not on('us', None) and not on('us', '')
    assert on('kr-news', '2026-11-19') and on('kr-news', '2026-11-30')
    assert not on('kr-news', '2026-11-18') and not on('kr-news', None)
    assert not on('kr', '2026-11-27') and not on('jp-daily', '2026-11-27')


# KR 뉴스 발행 커밋(글과 그때의 수집분) — 11/18 은 숫자 연결 문장이 있던 마지막 글, 11/19-30 은 0
KR_NEWS_PUBLISH = {'2026-11-18': '1342d472', '2026-11-19': '822ce1cc', '2026-11-20': '5f7e310d',
                   '2026-11-23': '79e82826', '2026-11-24': '7ad16971', '2026-11-25': 'da739404',
                   '2026-11-26': 'e0218828', '2026-11-27': 'e629e526', '2026-11-30': '337f49ab'}


def _kr_news(day):
    c = KR_NEWS_PUBLISH[day]
    try:
        return _git_show(f'{c}:kr/news/{day}.html'), _json.loads(_git_show(f'{c}:kr/data/news/{day}.json'))
    except Exception:
        _pytest.skip('발행 커밋 없음(얕은 클론)')


@_pytest.mark.parametrize('day', [d for d in KR_NEWS_PUBLISH if d >= '2026-11-19'])
def test_kr_news_posts_since_11_19_pass_the_link_rule(day):
    html, news = _kr_news(day)
    assert X.link_quantities_on('kr-news', day)
    assert X.summary_violations(html, news, link_quantities=True) == X.summary_violations(html, news)


def test_kr_news_11_18_had_a_numbered_link_and_stays_unchecked():
    html, news = _kr_news('2026-11-18')
    v = X.summary_violations(html, news, link_quantities=True)
    assert any('5,067.44' in m for m in v)
    assert not X.link_quantities_on('kr-news', '2026-11-18')


def test_check_news_cli_turns_the_rule_on_for_dated_us_posts(tmp_path):
    news = dict(NEWS, report_date='2026-11-24')
    (tmp_path / 'news').mkdir()
    (tmp_path / 'news' / '2026-11-24.json').write_text(_json.dumps(news), encoding='utf-8')
    page = tmp_path / 'p.html'
    page.write_text(_para('g1', SUMMARY, '이날 WTI는 85.70달러로 0.20% 올랐다.'), encoding='utf-8')
    cli = [__import__('sys').executable, _os.path.join(_SITE, 'scripts', 'check_news.py'), '--html', str(page),
           '--datadir', str(tmp_path)]
    dated = _sp.run(cli + ['--date', '2026-11-24'], capture_output=True, text=True)
    assert dated.returncode == 1 and '85.70달러' in dated.stderr
    undated = _sp.run(cli, capture_output=True, text=True)
    assert '85.70달러' not in undated.stderr

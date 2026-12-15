"""Post shell — writers author the body; the shell owns head, CSS, top bar and nav.

Design: docs/superpowers/specs/2026-09-24-post-shell.md
"""
import json
import re
from pathlib import Path

import pytest

from scripts.common import post_shell as S

ROOT = Path(__file__).resolve().parents[3]


def _split(path):
    """A published post → (meta, body) — the inverse of render, for round-trip tests."""
    html = (ROOT / path).read_text(encoding='utf-8')
    start = html.index('<div class="doc">') + len('<div class="doc">')
    end = html.rindex('</div>', 0, html.rindex('</body>'))
    title = re.search(r'<title>(.*?)</title>', html, re.S).group(1)
    summary = re.search(r'property="og:description" content="([^"]*)"', html).group(1)
    return {'title': S.unescape(title), 'summary': S.unescape(summary)}, html[start:end]


@pytest.mark.parametrize('market,date,path', [
    ('us', '2026-09-23', 'posts/2026-09-23.html'),
    ('kr', '2026-09-23', 'kr/posts/2026-09-23.html'),
])
def test_round_trip_keeps_the_body_and_fixes_the_head(market, date, path):
    meta, body = _split(path)
    out = S.render(market, date, meta, body)
    head = out[:out.index('<body')]
    # 손으로 쓴 head 는 description·canonical·og 를 두 번씩 실었다(2026-09-23 US).
    for tag in ('name="description"', 'rel="canonical"', 'property="og:title"',
                'property="og:url"', 'property="og:description"', '<title>',
                'application/ld+json', 'post-shell-v1'):
        assert head.count(tag) == 1, tag
    assert 'adsbygoogle' not in out  # 2026-11-05 광고 로더 제거
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>',
                              head, re.S).group(1))
    assert ld['@type'] == 'NewsArticle' and ld['inLanguage'] == 'ko'
    assert ld['mainEntityOfPage'].endswith(path)
    assert ld['headline'] == re.search(r'property="og:title" content="([^"]*)"', head).group(1)
    assert body in out                                   # 본문은 한 글자도 안 바뀐다
    assert out.count('<div class="doc">') == 1
    assert '전체 보고서' in out and 'class="topbar"' in out
    h1 = re.search(r'<h1>(.*?)</h1>', body, re.S).group(1)
    assert f'content="{S.escape(S.plain(h1))}. {date}' in head   # description 은 h1 에서


def test_css_comes_from_the_template_not_the_writer():
    meta, body = _split('kr/posts/2026-09-23.html')
    out = S.render('kr', '2026-09-23', meta, body)
    assert S.css('kr') in out


@pytest.mark.parametrize('body,needle', [
    ('<html><body><h1>x</h1></body></html>', '<html'),
    ('<h1>a</h1><h1>b</h1>', 'h1'),
    ('<p>no heading</p>', 'h1'),
    ('<div class="doc"><h1>a</h1></div>', 'doc'),
    ('<style>.card { padding:0 }</style><h1>a</h1>', '.card'),
])
def test_body_contract_violations_are_named(body, needle):
    errors = S.validate('us', '2026-09-23', {'title': '미국 증시 마감 시황 — x | 2026-09-23',
                                             'summary': '요약'}, body)
    assert errors and any(needle in e for e in errors), errors


def test_widget_styles_that_do_not_touch_the_template_are_allowed():
    body = '<h1>a</h1><style>.spf-grid{display:grid}</style>'
    assert S.validate('us', '2026-09-23', {'title': '미국 증시 마감 시황 — x | 2026-09-23',
                                           'summary': '요약'}, body) == []


@pytest.mark.parametrize('market,title', [
    ('us', 'US Market Brief — 2026-09-23'),
    ('us', '미국 증시 마감 시황 — x | 2026-09-22'),
    ('kr', '미국 증시 마감 시황 — x | 2026-09-23'),
])
def test_seo_title_format_is_enforced(market, title):
    errors = S.validate(market, '2026-09-23', {'title': title, 'summary': 's'}, '<h1>a</h1>')
    assert any('title' in e for e in errors)


def test_json_ld_cannot_be_closed_by_the_summary():
    out = S.render('us', '2026-09-23', {'title': '미국 증시 마감 시황 — x | 2026-09-23',
                                        'summary': 'a</script><script>alert(1)'}, '<h1>a</h1>')
    ld = re.search(r'<script type="application/ld\+json">(.*?)</script>', out, re.S).group(1)
    assert json.loads(ld)['description'].startswith('a</script>')


def test_daily_shell_declares_the_desk_register():
    """US·KR 일간은 PM 이 읽는 -다 문서다(2026-09-24). 선언이 있어야 check_style 이 데스크 검사를 한다."""
    import sys
    sys.path.insert(0, str(ROOT / 'scripts'))
    from us.style import is_desk_register
    for market, path in (('us', 'posts/2026-09-23.html'), ('kr', 'kr/posts/2026-09-23.html')):
        meta, body = _split(path)
        assert is_desk_register(S.render(market, '2026-09-23', meta, body)), market


# ── 뉴스·산업 브리프 (2026-09-26) ─────────────────────────────────────────
# 사용자 지시 「오늘의 뉴스, 메모리/DRAM, AI 인프라, MLCC…를 시황 레포트에서 제외시킨 뒤, 새로운
# 글을 하나 더 만드는 방향으로」 — US 루틴이 브리프와 함께 쓰는 둘째 글.
NEWS_META = {'title': '미국 뉴스·산업 브리프 — 엔저 경계와 HBM 증설 | 2026-09-25', 'summary': '요약'}


def test_news_post_lives_under_news_with_its_own_canonical():
    out = S.render('news', '2026-09-25', NEWS_META, '<h1>엔저 경계와 HBM 증설</h1>')
    assert 'href="https://fdo2a.github.io/news/2026-09-25.html"' in out
    assert S.validate('news', '2026-09-25', NEWS_META, '<h1>a</h1>') == []


def test_news_post_reuses_the_us_stylesheet():
    assert S.css('news') == S.css('us')


def test_news_post_links_back_to_the_same_day_brief():
    out = S.render('news', '2026-09-25', NEWS_META, '<h1>a</h1>')
    assert 'href="../posts/2026-09-25.html"' in out


def test_news_post_title_format_is_its_own():
    errors = S.validate('news', '2026-09-25', {'title': '미국 증시 마감 시황 — x | 2026-09-25',
                                               'summary': 's'}, '<h1>a</h1>')
    assert any('미국 뉴스·산업 브리프' in e for e in errors)


def test_news_post_is_a_desk_document():
    import sys
    sys.path.insert(0, str(ROOT / 'scripts'))
    from us.style import is_desk_register
    assert is_desk_register(S.render('news', '2026-09-25', NEWS_META, '<h1>a</h1>'))


# --- 표시 날짜 = 미국 거래일 (2026-10-04 사용자 지시) ------------------------------
# 10-01 에 한국 발행일(키 + 1일)로 바꿨다가 되돌렸다. 화면에 보이는 날짜는 모두 키(거래일)다.
# JSON-LD datePublished 만 발행 메타데이터라 키 + published_offset 그대로다.

_META = {'us': '미국 증시 마감 시황 — 테스트 | {d}', 'news': '미국 뉴스·산업 브리프 — 테스트 | {d}',
         'kr': '코스피 마감 시황 — 테스트 | {d}'}
_BODY = '<section><h1>헤드라인</h1><p>본문 9월 30일 마감.</p></section>'


def _head(market, date):
    out = S.render(market, date, {'title': _META[market].format(d=date), 'summary': '요약.'}, _BODY)
    return out[:out.index('<div class="doc">')], out


@pytest.mark.parametrize('market,date,published', [
    ('us', '2026-09-29', '2026-09-30'),
    ('us', '2026-09-30', '2026-10-01'),                 # 월말
    ('us', '2026-10-02', '2026-10-03'),                 # 금요일 세션, 토요일 발행
    ('news', '2026-10-01', '2026-10-02'),
    ('kr', '2026-09-30', '2026-09-30'),
])
def test_every_shown_date_is_the_session_date(market, date, published):
    head, out = _head(market, date)
    d = S._date.fromisoformat(date)
    assert f'| {date}</title>' in head
    assert S._long_date(d) in re.search(r'property="og:title" content="([^"]*)"', head).group(1)
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>',
                              head, re.S).group(1))
    assert ld['headline'].endswith(S._long_date(d))
    assert ld['datePublished'] == ld['dateModified'] == published
    if market != 'kr':
        assert f'. {date} ' in re.search(r'name="description" content="([^"]*)"', head).group(1)
    topbar = re.search(r'<div class="topbar">(.*?)</div>', out).group(1)
    assert f'{d.month}월 {d.day}일' in topbar and '미국' not in topbar
    assert f'/{date}.html' in head
    assert _BODY in out


# --- KR 뉴스(2026-11-05) — 「한국 레포트 칸에도 미국처럼 뉴스탭」 ------------------------------
KR_NEWS_META = {'title': '한국 시장 뉴스 — 미래대응기금 공방 | 2026-11-05', 'summary': '요약'}


def test_kr_news_post_lives_under_kr_news_and_links_back_to_the_brief():
    out = S.render('kr-news', '2026-11-05', KR_NEWS_META, '<h1>미래대응기금 공방</h1>')
    assert 'href="https://fdo2a.github.io/kr/news/2026-11-05.html"' in out
    assert 'href="../posts/2026-11-05.html"' in out                  # 같은 날 마감브리프
    assert 'href="../index.html?span=news"' in out
    assert 'data-index="../news.json"' in out                         # 이전·다음 글은 kr/news.json
    assert S.validate('kr-news', '2026-11-05', KR_NEWS_META, '<h1>a</h1>') == []


def test_kr_news_post_reuses_the_kr_stylesheet_and_is_a_desk_document():
    import sys
    sys.path.insert(0, str(ROOT / 'scripts'))
    from us.style import is_desk_register
    assert S.css('kr-news') == S.css('kr')
    assert is_desk_register(S.render('kr-news', '2026-11-05', KR_NEWS_META, '<h1>a</h1>'))


def test_kr_brief_footer_points_at_the_same_day_news():
    foot = S.footer('kr', '2026-11-05')
    assert 'data-news-index="../news.json"' in foot and '같은 날 뉴스 →' in foot
    assert '뉴스·산업' in S.footer('us', '2026-11-05')
    assert 'data-news-index=' not in S.footer('kr-news', '2026-11-05')


# --- 늦은 글(2026-11-27) — 지난 세션을 그날 자료로 나중에 낸 글 ------------------------------------
_LATE = {'summary': '요약.', 'late': True, 'published': '2026-11-28'}


@pytest.mark.parametrize('market', ['us', 'news'])
def test_a_late_post_says_so_once_at_the_top_of_the_body(market):
    meta = dict(_LATE, title=_META[market].format(d='2026-11-24'))
    assert S.validate(market, '2026-11-24', meta, _BODY) == []
    out = S.render(market, '2026-11-24', meta, _BODY)
    doc = out.index('<div class="doc">') + len('<div class="doc">')
    assert out[doc:].startswith(
        '<p class="caption late-note" data-late="2026-11-28">늦게 올린 글 · 2026년 11월 28일</p>')
    assert out.count('늦게 올린 글') == 1 and _BODY in out
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', out, re.S).group(1))
    assert ld['datePublished'] == ld['dateModified'] == '2026-11-28'


def test_a_normal_post_is_byte_identical_with_or_without_late_false():
    meta = {'title': _META['us'].format(d='2026-11-24'), 'summary': '요약.'}
    out = S.render('us', '2026-11-24', meta, _BODY)
    assert out == S.render('us', '2026-11-24', dict(meta, late=False), _BODY)
    assert '늦게 올린 글' not in out and 'data-late' not in out


@pytest.mark.parametrize('bad', [{'late': True}, {'late': True, 'published': '11/28'},
                                 {'late': True, 'published': '2026-11-24'},
                                 {'late': 'yes', 'published': '2026-11-28'}])
def test_a_late_post_needs_a_later_publish_date(bad):
    meta = dict({'title': _META['us'].format(d='2026-11-24'), 'summary': '요약.'}, **bad)
    assert any('late' in e for e in S.validate('us', '2026-11-24', meta, _BODY))


def test_us_daily_blank_lines_are_spaced_only_inside_prose():
    body = ('<h1>시황</h1><p>주식<br/><br/>채권<br/>금리</p><table><tr><td>가<br><br>나</td></tr></table>'
            '<!--<p>가<br><br>나</p>-->')
    spaced = S._space_paragraphs(body)
    assert spaced == body.replace('<br/><br/>', '<span class="prose-break"><br/><br/></span>')
    assert S._space_paragraphs(spaced) == spaced
    meta = {'title': '시장', 'summary': '시황'}
    assert spaced in S.render('us', '2026-12-15', meta, body)
    for market in ('news', 'kr'):
        assert body in S.render(market, '2026-12-15', meta, body)

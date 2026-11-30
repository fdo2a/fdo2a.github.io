"""기사 숫자 목록(2026-11-20) — 숫자만 커밋, 기사별 대조, 요약 ⊂ 본문 섀도."""
import json
import os

from common import article_numbers as AN
from common import numsrc as S


def q(text):
    out = [x for x in S.quantities(text) if not x.code]
    assert len(out) == 1, out
    return out[0]


def test_english_money_scale_and_korean_compound_match():
    nums = AN._norm_list(AN.english_numbers('The company raised $282 million and shares rose 6.5% to 803,000 won.'))
    assert [282000000.0, 'money', 'USD'] in nums
    assert [6.5, 'pct', None] in nums
    assert AN.in_list(q('2억8200만달러'), nums)
    assert AN.in_list(q('6.5%'), nums)
    assert AN.in_list(q('80만 3000원'), nums)


def test_rounding_uses_printed_digits_only_one_way():
    nums = [[2.9, 'pct', None]]
    assert AN.in_list(q('2.9%'), nums)
    assert not AN.in_list(q('2.89%'), nums)          # 글이 기사보다 정밀하면 기사에서 온 숫자가 아니다
    assert AN.in_list(q('3%'), [[2.9, 'pct', None]])  # 반올림은 글의 자리로
    assert not AN.in_list(q('2.9%p'), nums)           # 갈래가 다르다
    assert not AN.in_list(q('2.9달러'), [[2.9, 'money', 'JPY']])   # 통화가 다르다


def test_basis_points_and_percentage_points():
    nums = AN._norm_list(AN.english_numbers('a 25 basis point hike, up 0.3 percentage point, 2x leverage'))
    assert AN.in_list(q('25bp'), nums)
    assert AN.in_list(q('0.3%p'), nums)
    assert AN.in_list(q('2배'), nums)


def test_summary_subset_of_body_check():
    it = AN.build_item('g1', '매출은 6.5% 늘어 2억8200만달러다. 이익은 9.9% 늘었다.', 'Title', 'Sales rose 6.5% to $282 million.')
    assert it['summary_check']['status'] == 'mismatch'
    assert it['summary_check']['missing'] == ['9.9%']
    ok = AN.build_item('g2', '매출은 6.5% 늘었다.', 'T', 'Sales rose 6.5%.')
    assert ok['summary_check'] == {'status': 'ok', 'missing': []}
    nb = AN.build_item('g3', '6.5% 늘었다.', 'Up 6.5%', None)
    assert nb['summary_check']['status'] == 'no_body' and nb['body_numbers'] == []
    assert [6.5, 'pct', None] in nb['title_numbers']


def test_serialized_file_carries_no_article_words(tmp_path):
    body = ('ZZSECRETWORD Plutonium revenue jumped 12.5% to $3.2 billion according to people familiar, '
            'XQWERTY quote "we are thrilled" said the chief.')
    path = tmp_path / 'news' / 'numbers' / '2026-11-20.json'
    n, off = AN.write_day(str(path), '2026-11-20', [('guid-1', '매출이 12.5% 늘었다.', 'Plutonium Corp beats', body)])
    raw = path.read_text(encoding='utf-8')
    for word in ('ZZSECRETWORD', 'Plutonium', 'XQWERTY', 'thrilled', 'familiar', 'chief'):
        assert word not in raw
    d = json.loads(raw)
    assert set(d) == {'report_date', 'extractor', 'items'}
    assert set(d['items'][0]) == set(AN.ITEM_KEYS)
    for e in d['items'][0]['body_numbers']:
        assert isinstance(e[0], float) and e[1] in AN.KINDS and (e[2] is None or e[2] in AN.CURRENCIES)


def test_serialize_drops_foreign_keys_and_free_text():
    bad = {'guid': 'g', 'summary_sha': 'a' * 64, 'title_numbers': [[1.0, 'num', None], [2.0, 'body word', None]],
           'body_numbers': [[3.0, 'pct', 'secret']], 'n': 9, 'body': 'leak', 'summary_check': {'status': 'ok', 'missing': []}}
    out = AN.serialize('2026-11-20', [bad])
    assert 'body' not in out['items'][0]
    assert out['items'][0]['title_numbers'] == [[1.0, 'num', None]]
    assert out['items'][0]['body_numbers'] == [] and out['items'][0]['n'] == 0


def test_lists_for_refuses_mismatched_or_duplicate(tmp_path):
    summ = {'g1': '6.5% 늘었다.', 'g2': '3% 줄었다.', 'g3': '1% 늘었다.'}
    items = [AN.build_item('g1', summ['g1'], '', 'up 6.5%'), AN.build_item('g2', '옛 요약 3% 줄었다', '', 'down 3%'),
             AN.build_item('g3', summ['g3'], '', 'up 1%'), AN.build_item('g3', summ['g3'], '', 'up 1%')]
    got = AN.lists_for(AN.serialize('2026-11-20', items), summ)
    assert got['g1'] and got['g2'] is None and got['g3'] is None
    assert AN.lists_for(None, summ) == {g: None for g in summ}


def test_carry_previous_item_when_body_missing(tmp_path):
    path = str(tmp_path / 'n.json')
    AN.write_day(path, '2026-11-20', [('g1', '6.5% 늘었다.', '', 'up 6.5%')])
    prev = AN.load_prev(path)
    AN.write_day(path, '2026-11-20', [('g1', '6.5% 늘었다.', '', None)], prev)
    d = json.load(open(path))
    assert d['items'][0]['body_numbers'] == [[6.5, 'pct', None]]
    # 요약이 바뀌면 옮기지 않는다
    AN.write_day(path, '2026-11-20', [('g1', '7% 늘었다.', '', None)], AN.load_prev(path))
    assert json.load(open(path))['items'][0]['summary_check']['status'] == 'no_body'


def test_fetch_news_hook_writes_numbers_subdir(tmp_path):
    import fetch_news
    bd = tmp_path / 'bodies'
    bd.mkdir()
    (bd / '01.txt').write_text('Revenue rose 4.4% to $1.2 billion.', encoding='utf-8')
    chosen = [{'guid': 'g1', 'title': 'Revenue up', 'summary_ko': '매출이 4.4% 늘어 12억 달러다.', 'body_file': '01.txt'}]
    fetch_news.write_numbers(str(tmp_path), '2026-11-20', chosen, str(bd))
    p = tmp_path / 'news' / 'numbers' / '2026-11-20.json'
    d = json.loads(p.read_text())
    assert d['items'][0]['summary_check']['status'] == 'ok'
    assert not os.path.exists(tmp_path / 'news' / '2026-11-20.numbers.json')


# ── 시각 문자열·주소 빼기(2026-11-29, 「숫자는 코드가 채운다」 US 뉴스 ③) ───────────────────────

def test_timestamps_and_urls_do_not_become_numbers_but_their_neighbours_stay():
    body = ('Shares rose 5% on 2026-11-27T17:30:00Z after the report (https://www.cnbc.com/2026/11/27/abc-123456.html) '
            'to $7 billion, updated 2026-11-27T09:05+00:00 when 12 analysts www.example.com/p/98765 cut 3.5%.')
    it = AN.build_item('g', '주가가 5% 올랐다.', 'Title 2026-11-27T17:30Z', body)
    vals = {tuple(e) for e in it['body_numbers']}
    assert (5.0, 'pct', None) in vals and (7e9, 'money', 'USD') in vals
    assert (12.0, 'num', None) in vals and (3.5, 'pct', None) in vals
    assert not any(e[0] == 27e12 for e in vals) and not any(e[0] == 123456.0 for e in vals)
    assert it['title_numbers'] == []


def test_plain_dates_and_times_outside_timestamps_are_kept_as_before():
    body = 'On Nov. 27, 2026 at 4:30 p.m. the index fell 1.2%.'
    assert AN.build_item('g', 'x', '', body)['body_numbers'] == \
        AN._norm_list(AN.english_numbers(body) + AN.korean_numbers(body))


# ── 요약 자릿수 의심(2026-11-29, 사고 2de0b94a) ───────────────────────────────────────────────

IPO_BODY = ('The company sold 980 million shares at $83 each, raising $81.3 billion in the largest listing on record. '
            'Trading opens on Thursday.')


def test_the_11_19_shape_is_a_suspect():
    sus = AN.scale_suspects('회사는 주당 83달러에 980만 주를 팔아 813억 달러를 모았다.', 'IPO', IPO_BODY)
    assert [raw for raw, _ in sus] == ['980만 주']
    assert [980000000.0, 'num', None] in sus[0][1]
    assert '9.8억' in [AN.ko_amount(e) for e in sus[0][1]]


def test_the_right_notation_is_not_a_suspect():
    assert AN.scale_suspects('회사는 주당 83달러에 9억 8천만 주를 팔아 813억 달러를 모았다.', 'IPO', IPO_BODY) == []


def test_one_significant_digit_and_other_kinds_or_currencies_are_not_suspects():
    body = 'Revenue was $5 billion, up 30% from 3 years ago; it holds 7,500 yen.'
    assert AN.scale_suspects('매출은 50억 달러였다. 5천만 달러 규모다.', '', body) == []    # 5 = 유효숫자 하나
    assert AN.scale_suspects('3%가 올랐다.', '', body) == []                               # 갈래 다름(num 3 ↔ pct)
    assert AN.scale_suspects('75만 달러를 들고 있다.', '', body) == []                     # 통화 다름(JPY ↔ USD)
    assert AN.scale_suspects('요약', '', None) == []                                     # 본문 없음


def test_the_mufg_false_hit_is_flagged_as_designed():
    # 11/23 MUFG(실제 목록) — 요약은 맞다(대출 잔액 30조8000억 엔). 목록에 같은 유효숫자의 다른 수량 308억 엔이 있다.
    # 목록만으로는 사고와 가를 수 없어 다시 요약하고 알리기만 한다(기사를 빼지 않는다).
    import json, os
    site = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    npath = os.path.join(site, 'data', 'news', 'numbers', '2026-11-23.json')
    spath = os.path.join(site, 'data', 'news', '2026-11-23.json')
    if not (os.path.exists(npath) and os.path.exists(spath)):
        import pytest
        pytest.skip('11/23 수집 파일 없음')
    nums = {it['guid']: it for it in json.load(open(npath, encoding='utf-8'))['items']}
    flagged = []
    for it in json.load(open(spath, encoding='utf-8'))['items']:
        row = nums.get(it.get('guid'))
        if row and it.get('summary_ko') and row['summary_check']['status'] != 'no_body':
            for raw, hits in AN.suspects_in(it['summary_ko'], row['body_numbers'] + row['title_numbers']):
                flagged.append((raw, [AN.ko_amount(e) for e in hits]))
    assert flagged == [('30조8000억 엔', ['308억 엔'])]


def test_scale_note_is_one_fixed_shape_line():
    c = {'status': 'kept', 'before': '980만 주', 'after': '980만 주', 'list': '9.8억'}
    assert AN.scale_note('The Guardian', c) == \
        '요약 숫자 자릿수 확인: The Guardian 기사 — 요약 980만 주, 본문 목록 9.8억 (다시 요약해도 그대로 — 원문 확인 필요)'
    c2 = dict(c, status='changed', after='9억 8천만 주')
    assert AN.scale_note('CBS', c2, day='2026-11-19') == \
        ('요약 숫자 자릿수 확인: US 뉴스 11/19 CBS 기사 — 요약 980만 주 → 9억 8천만 주, 본문 목록 9.8억 '
         '(다시 요약해 바뀜 — 바뀐 숫자가 맞는지 확인)')
    assert AN.scale_note('/Users/x <b>', c).startswith('요약 숫자 자릿수 확인: Usersx b 기사')
    assert AN.scale_check_ok(c) and not AN.scale_check_ok({'status': 'other'})


def test_a_url_glued_to_japanese_text_does_not_swallow_the_following_numbers():
    body = '詳細はhttps://www3.nhk.or.jp/news/html/20261127/k1001.html売上高は1兆6308億円、前年比26.1%増だった。'
    vals = {tuple(e) for e in AN.build_item('g', 'x', '', body)['body_numbers']}
    assert (26.1, 'pct', None) in vals
    assert not any(e[0] in (20261127.0, 1001.0) for e in vals)

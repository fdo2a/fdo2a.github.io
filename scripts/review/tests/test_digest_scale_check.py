"""US 뉴스 요약 숫자 자릿수 확인 줄 — 아침 알림에 고정 문구로 실린다(2026-11-29). 「기타 안내」로 뭉개지지 않는다."""
from common import article_numbers as AN
from review import digest as D

KEPT = {'status': 'kept', 'before': '30조8000억 엔', 'after': '30조8000억 엔', 'list': '308억 엔'}
CHANGED = {'status': 'changed', 'before': '980만 주', 'after': '9억 8천만 주', 'list': '980·9.8억'}


def test_lines_come_from_items_with_a_valid_record():
    doc = {'items': [{'source': 'Yahoo!ニュース', 'scale_check': KEPT},
                     {'source': 'The Guardian', 'scale_check': CHANGED},
                     {'source': 'x', 'scale_check': {'status': 'weird'}}, {'source': 'y'}, 'junk']}
    lines, keys = D.scale_check_notes(doc, '2026-11-23')
    assert [k for k, _ in keys] == ['scale|2026-11-23|None|kept', 'scale|2026-11-23|None|changed']
    assert lines == [AN.scale_note('Yahoo!ニュース', KEPT, day='2026-11-23'),
                     AN.scale_note('The Guardian', CHANGED, day='2026-11-23')]
    assert lines[0] == ('요약 숫자 자릿수 확인: US 뉴스 11/23 Yahoo!ニュース 기사 — 요약 30조8000억 엔, 본문 목록 308억 엔 '
                        '(다시 요약해도 그대로 — 원문 확인 필요)')


def test_lines_pass_the_fixed_phrase_filter_as_trimmable_lines():
    lines, _ = D.scale_check_notes({'items': [{'source': 'CBS', 'scale_check': CHANGED},
                                              {'source': 'NPR', 'scale_check': KEPT}]}, '2026-11-24')
    assert D._classified_notes(lines + [D.SCALE_UNREAD]) == [(x, 'kr') for x in lines] + [(D.SCALE_UNREAD, 'must')]


def test_a_free_sentence_is_still_folded_into_other():
    assert D.safe_notes(['요약 숫자 자릿수 확인: 아무 말이나 /Users/x']) == ['기타 안내 1건 — 맥에서 확인']


def test_missing_or_broken_file_gives_no_lines():
    assert D.scale_check_notes(None, '2026-11-24') == ([], [])
    assert D.scale_check_notes({'items': None}, '2026-11-24') == ([], [])


def test_a_line_already_accepted_is_not_sent_again_and_survival_is_by_rendered_text():
    doc = {'items': [{'guid': 'g1', 'source': 'CBS', 'scale_check': KEPT}]}
    lines, keys = D.scale_check_notes(doc, '2026-11-24')
    assert D.surviving_kr_keys(keys, '머리\n⚠ ' + lines[0]) == ['scale|2026-11-24|g1|kept']
    state = {}
    D.remember_kr_checks(state, {'kr_checks': ['scale|2026-11-24|g1|kept'], 'date': '2026-11-25'},
                         __import__('datetime').datetime(2026, 11, 25, 9))
    assert D.scale_check_notes(doc, '2026-11-24', seen=state['kr_checks_seen']) == ([], [])


def test_news_exists_tells_a_missing_day_from_a_git_failure(tmp_path):
    import subprocess
    import pytest
    root = str(tmp_path)
    subprocess.run(['git', 'init', '-q', root], check=True)
    (tmp_path / 'data' / 'news').mkdir(parents=True)
    (tmp_path / 'data' / 'news' / '2026-11-27.json').write_text('{}')
    subprocess.run(['git', '-C', root, 'add', '.'], check=True)
    subprocess.run(['git', '-C', root, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'x'], check=True)
    assert D.news_exists(root, '2026-11-27', rev='HEAD') is True
    assert D.news_exists(root, '2026-11-29', rev='HEAD') is False      # 주말 — 조용
    with pytest.raises(RuntimeError):                                    # 읽기 실패는 「없음」이 아니다
        D.news_exists(root, '2026-11-27', rev='no-such-rev')


def test_kr_lines_name_the_market_and_key_it_apart_from_us():
    doc = {'items': [{'guid': '001-1', 'source': '연합뉴스', 'scale_check': CHANGED}]}
    us_lines, us_keys = D.scale_check_notes(doc, '2026-11-30')
    kr_lines, kr_keys = D.scale_check_notes(doc, '2026-11-30', market='KR')
    assert kr_lines[0].startswith('요약 숫자 자릿수 확인: KR 뉴스 11/30 연합뉴스 기사')
    assert [k for k, _ in kr_keys] == ['scale|kr|2026-11-30|001-1|changed']
    assert [k for k, _ in us_keys] == ['scale|2026-11-30|001-1|changed']       # US 키는 그대로
    assert D._classified_notes(kr_lines + [D.SCALE_UNREAD_KR]) == [(kr_lines[0], 'kr'), (D.SCALE_UNREAD_KR, 'must')]


def test_news_exists_reads_the_kr_folder(tmp_path):
    import subprocess
    root = str(tmp_path)
    subprocess.run(['git', 'init', '-q', root], check=True)
    (tmp_path / 'kr' / 'data' / 'news').mkdir(parents=True)
    (tmp_path / 'kr' / 'data' / 'news' / '2026-11-30.json').write_text('{"items": []}')
    subprocess.run(['git', '-C', root, 'add', '.'], check=True)
    subprocess.run(['git', '-C', root, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'x'], check=True)
    assert D.news_exists(root, '2026-11-30', rev='HEAD', base='kr/data/news') is True
    assert D.news_exists(root, '2026-11-30', rev='HEAD') is False
    assert D.news_file(root, '2026-11-30', rev='HEAD', base='kr/data/news') == {'items': []}

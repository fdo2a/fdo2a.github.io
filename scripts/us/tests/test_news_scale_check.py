"""요약 숫자 자릿수 확인 — 수집 단계에서 다시 요약하고 알린다(2026-11-29, 사고 2de0b94a 「980만 주」)."""
import types

import fetch_news as FN
from common import article_numbers as AN
from us import news_summary as NS

BODY = ('The company sold 980 million shares at $83 each, raising $81.3 billion in the largest listing on record. '
        'Trading opens on Thursday.')
PAD = ' 이번 상장은 기록상 가장 큰 규모로, 거래는 목요일에 시작된다. 시장은 공모 가격이 보수적으로 정해졌다고 본다.' * 5
WRONG = '회사는 주당 83달러에 980만 주를 팔아 813억 달러를 모았다.' + PAD
RIGHT = '회사는 주당 83달러에 9억 8천만 주를 팔아 813억 달러를 모았다.' + PAD


class Client:
    def __init__(self, texts):
        self.texts, self.calls = list(texts), []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        t = self.texts.pop(0)
        if isinstance(t, Exception):
            raise t
        return types.SimpleNamespace(stop_reason='end_turn', content=[types.SimpleNamespace(type='text', text=t)])


def _item(tmp_path, summary, **kw):
    (tmp_path / 'b.txt').write_text(BODY, encoding='utf-8')
    return dict({'guid': 'g', 'source': 'The Guardian', 'title': 'IPO', 'body_file': 'b.txt', 'body_chars': len(BODY),
                 'summary_ko': summary, 'summary_model': 'claude-haiku-5-5', 'category': 'markets'}, **kw)


def test_fixture_summaries_are_in_band():
    assert NS.in_band(WRONG) and NS.in_band(RIGHT) and NS.usable_summary(RIGHT)


def test_a_suspect_is_resummarized_and_replaced_and_noted(tmp_path):
    it, notes, c = _item(tmp_path, WRONG), [], Client([RIGHT])
    assert FN.scale_checks([it], str(tmp_path), [it], notes, client=c, log=lambda *_: None) == 1
    assert it['summary_ko'] == RIGHT
    assert it['scale_check'] == {'status': 'changed', 'before': '980만 주', 'after': '9억 8천만 주', 'list': '980·9.8억'}
    assert notes == [AN.scale_note('The Guardian', it['scale_check'])]
    ask = c.calls[0]['messages'][-1]['content']
    assert '980만 주' in ask and '9.8억' in ask and c.calls[0]['messages'][1]['content'] == WRONG


def test_same_answer_keeps_the_summary_and_still_alerts(tmp_path):
    it, notes = _item(tmp_path, WRONG), []
    FN.scale_checks([it], str(tmp_path), [it], notes, client=Client([WRONG]), log=lambda *_: None)
    assert it['summary_ko'] == WRONG and it['scale_check']['status'] == 'kept'
    assert notes and '원문 확인 필요' in notes[0]


def test_an_unusable_rewrite_is_not_taken(tmp_path):
    for bad in ('짧다.', RIGHT + ' 아니, 다시 정리합니다. ' + RIGHT, RuntimeError('boom')):
        it, notes = _item(tmp_path, WRONG), []
        FN.scale_checks([it], str(tmp_path), [it], notes, client=Client([bad]), log=lambda *_: None)
        assert it['summary_ko'] == WRONG and it['scale_check']['status'] == 'kept', bad


def test_no_suspect_no_call_no_record(tmp_path):
    it, notes, c = _item(tmp_path, RIGHT), [], Client([])
    assert FN.scale_checks([it], str(tmp_path), [it], notes, client=c, log=lambda *_: None) == 0
    assert c.calls == [] and 'scale_check' not in it and notes == []


def test_only_fresh_summaries_are_checked(tmp_path):
    it, notes, c = _item(tmp_path, WRONG), [], Client([])
    FN.scale_checks([it], str(tmp_path), [], notes, client=c, log=lambda *_: None)
    assert c.calls == [] and it['summary_ko'] == WRONG


def test_carry_summaries_moves_the_record_too(tmp_path):
    import json
    p = tmp_path / 'd.json'
    sc = {'status': 'kept', 'before': '980만 주', 'after': '980만 주', 'list': '9.8억'}
    p.write_text(json.dumps({'items': [{'guid': 'g', 'summary_ko': RIGHT, 'scale_check': sc}]}), encoding='utf-8')
    it = {'guid': 'g'}
    assert FN.carry_summaries(str(p), [it]) == 1 and it['scale_check'] == sc


def test_a_failed_connection_still_records_and_alerts(tmp_path, monkeypatch):
    def boom():
        raise RuntimeError('no creds')
    monkeypatch.setattr(NS, 'make_client', boom)
    it, notes = _item(tmp_path, WRONG), []
    FN.scale_checks([it], str(tmp_path), [it], notes, log=lambda *_: None)
    assert it['summary_ko'] == WRONG and it['scale_check']['status'] == 'kept' and len(notes) == 1


def test_reworded_but_same_number_is_kept_and_the_old_summary_stays(tmp_path):
    reworded = WRONG.replace('모았다.', '조달했다.', 1)
    assert reworded != WRONG and NS.in_band(reworded)
    it, notes = _item(tmp_path, WRONG), []
    FN.scale_checks([it], str(tmp_path), [it], notes, client=Client([reworded]), log=lambda *_: None)
    assert it['summary_ko'] == WRONG and it['scale_check']['status'] == 'kept' and '원문 확인 필요' in notes[0]


def test_a_number_dropped_in_the_rewrite_reads_as_dropped(tmp_path):
    dropped = WRONG.replace('980만 주를 팔아 ', '주식을 팔아 ', 1)
    it, notes = _item(tmp_path, WRONG), []
    FN.scale_checks([it], str(tmp_path), [it], notes, client=Client([dropped]), log=lambda *_: None)
    assert it['scale_check']['status'] == 'changed' and it['scale_check']['after'] == '빠짐'


def test_kr_passes_its_own_instructions_and_market_name(tmp_path):
    from us.news_summary import SYSTEM_KO_SOURCE
    it, notes, c = _item(tmp_path, WRONG, category='macro'), [], Client([RIGHT])
    FN.scale_checks([it], str(tmp_path), [it], notes, client=c, log=lambda *_: None,
                    system=SYSTEM_KO_SOURCE, market='KR')
    assert c.calls[0]['system'] == SYSTEM_KO_SOURCE
    assert AN.scale_note('연합뉴스', it['scale_check'], day='2026-11-30', market='KR').startswith(
        '요약 숫자 자릿수 확인: KR 뉴스 11/30 연합뉴스 기사')


def test_us_call_is_unchanged_by_the_new_parameters(tmp_path):
    it, notes, c = _item(tmp_path, WRONG), [], Client([RIGHT])
    FN.scale_checks([it], str(tmp_path), [it], notes, client=c, log=lambda *_: None)
    assert c.calls[0].get('system') != __import__('us.news_summary', fromlist=['x']).SYSTEM_KO_SOURCE
    assert AN.scale_note('CBS', it['scale_check'], day='2026-11-19').startswith('요약 숫자 자릿수 확인: US 뉴스 11/19')

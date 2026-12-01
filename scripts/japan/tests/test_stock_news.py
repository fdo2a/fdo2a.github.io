"""종목 근거 기사 — 설명문에 코드가 박힌 기사만, 시간 창, 묶음 기사의 가격 머리, 거절에서 멈춤(12/1 실제 꼴)."""
import json

import fetch_japan_stock_news as F
from japan import stock_news as SN

S, P = '2026-12-01', '2026-11-30'


def _list_html(items):
    body = ','.join(json.dumps({'headline': h, 'link': l, 'mediaName': m, 'thumbnail': '$undefined',
                                'createTime': t, 'isPaidArticle': paid, 'isNewerArticle': False},
                               ensure_ascii=False, separators=(',', ':')) for h, l, m, t, paid in items)
    payload = ('{"articles":[' + body + ']}').replace('"', '\\"')
    return f'<html><script>self.__next_f.push([1,"{payload}"])</script></html>'


def _detail_html(published, description):
    return (f'<html><head><meta name="description" content="{description}"/></head>'
            f'<script>self.__next_f.push([1,"{{\\"datePublished\\":\\"{published}\\"}}"])</script></html>')


ROUNDUP = ('*イビデン&lt;4062&gt; 6145 +545\\n積極的な増産対応をポジティブ評価へ。\\n\\n'
           '*任天堂&lt;7974&gt; 8643 -343\\nゲーム株の一角にも売りが優勢となる。')
SINGLE = '　村田製作所 &lt;6981&gt; が４日続伸した。１１月３０日に開いた事業説明会において、ＭＬＣＣの大規模増産と価格転嫁を検討すると説明した。株価は'
RANKING = '・15時35分現在の東証プライム市場における業種別の騰落率ランキング'


def test_parse_list_real_shape():
    h = _list_html([('村田製が４日続伸、ＭＬＣＣ大規模増産で価格転嫁を検討と', '/news/detail/aa11', 'ウエルスアドバイザー', '14:54', True)])
    assert SN.parse_list(h) == [{'headline': '村田製が４日続伸、ＭＬＣＣ大規模増産で価格転嫁を検討と',
                                 'link': '/news/detail/aa11', 'media': 'ウエルスアドバイザー',
                                 'create_time': '14:54', 'paid': True}]


def test_evidence_roundup_drops_intraday_price():
    d = SN.parse_detail(_detail_html('2026-12-01T14:11:01+09:00', ROUNDUP))
    kind, text = SN.evidence(d['description'], '7974')
    assert kind == 'roundup' and text == '任天堂: ゲーム株の一角にも売りが優勢となる。'
    assert '8643' not in text and '343' not in text


def test_evidence_kabutan_line_drops_price_tokens():
    desc = '■イビデン <4062> 　6,145円　 +545 円 (+9.7％)　　11:30現在　 東証プライム 上昇率トップ。積極増産を評価。'
    kind, text = SN.evidence(desc, '4062')
    assert kind == 'roundup' and text == 'イビデン: 上昇率トップ。積極増産を評価。'


def test_evidence_single_article():
    d = SN.parse_detail(_detail_html('2026-12-01T14:54:26+09:00', SINGLE))
    kind, text = SN.evidence(d['description'], '6981')
    assert kind == 'single' and text.startswith('村田製作所 <6981> が4日続伸した。') and '価格転嫁' in text


def test_evidence_needs_own_code():
    assert SN.evidence(SINGLE.replace('&lt;', '<').replace('&gt;', '>'), '6758') is None
    assert SN.evidence(RANKING, '9984') is None


def test_window_and_routine_titles():
    assert SN.in_window('2026-12-01T16:30:00+09:00', S, P) and not SN.in_window('2026-12-01T22:46:55+09:00', S, P)
    assert SN.in_window('2026-11-30T18:59:58+09:00', S, P) and not SN.in_window('2026-11-30T16:29:00+09:00', S, P)
    item = {'headline': '本日の【業種】騰落ランキング ＝ 大引け', 'media': '株探ニュース', 'create_time': '15:50'}
    assert not SN.worth_opening(item, S, P)
    assert SN.worth_opening(dict(item, headline='話題株ピックアップ【昼刊】：イビデン、ＳＢＧ'), S, P)
    assert not SN.worth_opening(dict(item, headline='話題株', media='gamebiz'), S, P)
    assert not SN.worth_opening(dict(item, headline='話題株', create_time='11/27'), S, P)


class FakeYahoo:
    def __init__(self, pages, refuse_after=None):
        self.pages, self.calls, self.refuse_after = pages, [], refuse_after

    def get(self, path):
        self.calls.append(path)
        if self.refuse_after is not None and len(self.calls) > self.refuse_after:
            raise F.Refused(f'{path} — HTTPError 500')
        return self.pages[path]


SNAP = {'movers': {'basis': 'contrib', 'groups': [
    {'id': 'g1', 'members': [{'code': '6981', 'name': '무라타제작소'}]},
    {'id': 'g2', 'members': [{'code': '7974', 'name': '닌텐도'}]}]}}


def _pages():
    return {
        '/quote/6981.T/news': _list_html([
            ('村田製が４日続伸、ＭＬＣＣ大規模増産で価格転嫁を検討と', '/news/detail/m1', 'ウエルスアドバイザー', '14:54', True),
            ('【アナリスト予想】村田製作所、27年3月期経常予想', '/news/detail/m2', 'アイフィス株予報', '22:46', False)]),
        '/news/detail/m1': _detail_html('2026-12-01T14:54:26+09:00', SINGLE),
        '/quote/7974.T/news': _list_html([
            ('動いた株・出来た株（前場）part3：任天堂、ネクソンなど15社', '/news/detail/n1', 'フィスコ', '14:11', False),
            ('〔ブル＆ベア〕4日続伸', '/news/detail/n2', '時事通信', '15:40', True)]),
        '/news/detail/n1': _detail_html('2026-12-01T14:11:01+09:00', ROUNDUP),
        '/news/detail/n2': _detail_html('2026-12-01T15:40:00+09:00', 'AI株のリバウンド継続、配当再投資も支えに'),
    }


def test_collect_rows_only_with_code(tmp_path):
    fake = FakeYahoo(_pages())
    rows, notes, complete = F.collect(SNAP, S, P, fake, str(tmp_path), log=lambda *_: None)
    assert complete and not notes
    assert [(r['code'], r['kind']) for r in rows] == [('6981', 'single'), ('7974', 'roundup')]
    assert '/news/detail/m2' not in fake.calls            # 경상 예상치 — 순위·점수 기사로 열지 않는다
    body = (tmp_path / rows[1]['body_file']).read_text(encoding='utf-8')
    assert '8643' not in body and 'ゲーム株' in body


def test_collect_stops_at_first_refusal(tmp_path):
    fake = FakeYahoo(_pages(), refuse_after=2)
    rows, notes, complete = F.collect(SNAP, S, P, fake, str(tmp_path), log=lambda *_: None)
    assert not complete and '거절에서 멈춤' in notes[0] and len(fake.calls) == 3
    assert [r['code'] for r in rows] == ['6981']


def test_finish_keeps_usable_reason_only(tmp_path):
    rows = [{'guid': 'a', 'code': '6981', 'body_file': 'x', 'body_chars': 1},
            {'guid': 'b', 'code': '7974', 'body_file': 'y', 'body_chars': 1}]

    def summarize(items, bodydir, system=None):
        assert system == SN.SYSTEM_REASON
        items[0]['summary_ko'] = '무라타제작소가 사업설명회에서 적층세라믹콘덴서 대규모 증산과 가격 전가를 검토한다고 밝혔다.'
        items[1]['summary_ko'] = '대목에 이유가 적혀 있지 않다.'
    kept = F.finish(rows, summarize, str(tmp_path))
    assert [r['guid'] for r in kept] == ['a'] and 'body_file' not in kept[0]


def test_members_only_on_contrib_days():
    assert F.members({'movers': {'groups': [{'id': 'g1', 'members': [{'code': '1', 'name': 'x'}]}]}}) == []
    assert F.members(SNAP) == [('g1', '6981', '무라타제작소'), ('g2', '7974', '닌텐도')]


def test_evidence_keeps_month_after_price_line():
    # 12/1 실제 「動いた株」 넥슨 줄 — 「8月」 의 8 을 가격으로 떼면 뜻이 바뀐다
    desc = '*任天堂<7974> 8643 -343\nゲーム株の一角にも売りが優勢となる。\n\n*ネクソン<3659> 3227 -117\n8月高値更新で達成感も。'
    assert SN.evidence(desc, '3659') == ('roundup', 'ネクソン: 8月高値更新で達成感も。')

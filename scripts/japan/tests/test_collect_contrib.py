"""수집기 — 12/1 실제 비중·종가 응답이면 기여도 묶음, 하나라도 빠지면 43종목 표본으로 돌아간다."""
import json
import os
import shutil
from datetime import datetime, timezone

import collect_japan_daily as C
from japan.tests.test_collect_daily import CAL
from japan.tests.test_collect_daily_v2 import Fake2
import copy

from japan import daily_contrib as CB
from japan.tests.test_daily_contrib import I_NOW, I_PREV, rolled_change, weights_csv

FX = os.path.join(os.path.dirname(__file__), 'fixtures', 'contrib_1201')
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
S, P = '2026-12-01', '2026-11-30'
LATE = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
NK = (f'Date of Data,Close,Open,High,Low\r\n"2026/11/30","{I_PREV:.2f}","1","1","1"\r\n'
      f'"2026/12/01","{I_NOW:.2f}","1","1","1"\r\n')


class FakeC(Fake2):
    def __init__(self, spark=None, weights=None, listing_error=True, **over):
        over.setdefault('nikkei_csv', NK)
        over.setdefault('quote', {'^N225': {'last': I_NOW, 'bar_date': S}})
        super().__init__(**over)
        self._w = weights if weights is not None else weights_csv()
        with open(os.path.join(FX, 'spark.json'), encoding='utf-8') as fh:
            self._spark = spark if spark is not None else json.load(fh)
        self.listing_calls = 0
        self.listing_error = listing_error
        self.chart_items = {}               # code → spark 결과 항목(chart 로 다시 받은 것)
        self.chart_calls = []

    def nikkei_weights(self):
        return self._w

    def spark(self, codes):
        assert len(codes) == 225
        return self._spark

    def chart(self, codes):
        self.chart_calls.append(list(codes))
        return [{'spark': {'result': [self.chart_items[c]]}} for c in codes if c in self.chart_items]

    def jpx_listing(self):
        self.listing_calls += 1
        raise RuntimeError('JPX 목록은 이 시험에서 받지 않는다')


def _root(tmp_path):
    d = tmp_path / 'japan' / 'data' / 'daily'
    d.mkdir(parents=True)
    shutil.copy(os.path.join(ROOT, 'japan', 'data', 'daily', 'jpx_sector17.json'), d / 'jpx_sector17.json')
    return str(tmp_path)


def _run(tmp_path, fake):
    return C.collect(S, P, fake, LATE, root=_root(tmp_path), calendar=CAL, holidays=())


def test_contrib_day_uses_225_contribution_groups(tmp_path):
    fake = FakeC()
    snap = _run(tmp_path, fake)
    facts = snap['desk']['facts']
    assert sum(facts[k]['value'] for k in ('advances', 'declines', 'unchanged')) == 225
    c = snap['contrib']
    assert c['ok'] and abs(c['sum'] - c['index_change']) <= 0.01 and snap['fetch_status']['contrib'] == 'ok'
    assert snap['movers']['basis'] == 'contrib' and snap['movers']['universe'] == '닛케이 225'
    lead = snap['movers']['groups'][0]['members'][0]
    assert (lead['name'], lead['code']) == ('소프트뱅크그룹', '9984') and lead['contrib'] == round(c['stocks'][0]['contrib'], 2)
    assert fake.listing_calls == 0          # 커밋된 업종표에 225 종목이 다 있다


def test_missing_price_falls_back_to_sample_movers(tmp_path):
    with open(os.path.join(FX, 'spark.json'), encoding='utf-8') as fh:
        raw = json.load(fh)
    raw[0]['spark']['result'].pop(0)
    snap = _run(tmp_path, FakeC(spark=raw))
    assert snap['contrib']['ok'] is False and '종가 없음' in snap['contrib']['why']
    assert snap['movers'].get('basis') is None and snap['movers']['universe'] == '일본 대형주 고정 표본'
    assert snap['complete']                 # 기여도 실패는 발행을 막지 않는다


def test_weights_fetch_error_is_recorded(tmp_path):
    class Bad(FakeC):
        def nikkei_weights(self):
            raise OSError('403')
    snap = _run(tmp_path, Bad())
    assert snap['contrib']['ok'] is False and '비중 CSV' in snap['fetch_status']['contrib']


def test_unknown_code_refetches_listing_and_records(tmp_path):
    root = _root(tmp_path)
    p = os.path.join(root, 'japan', 'data', 'daily', 'jpx_sector17.json')
    with open(p, encoding='utf-8') as fh:
        book = json.load(fh)
    book['codes'].pop('9984')
    with open(p, 'w', encoding='utf-8') as fh:
        json.dump(book, fh)
    fake = FakeC()
    snap = C.collect(S, P, fake, LATE, root=root, calendar=CAL, holidays=())
    assert fake.listing_calls == 1 and '업종을 모르는' in snap['contrib']['why']
    assert 'JPX 목록은' in snap['fetch_status']['contrib_sectors']


# ── 월말 비중 굴리기·빠진 일봉 다시 받기 (12/03 실측) ─────────────────────────────────────────────

def _fixture():
    with open(os.path.join(FX, 'spark.json'), encoding='utf-8') as fh:
        return json.load(fh)


def _item(raw, code):
    return next(it for r in raw for it in r['spark']['result'] if it['symbol'] == f'{code}.T')


def _with_bar(item, day, close):
    """고정 자료 항목에 `day` 일봉을 끼운다 — chart 가 spark 의 빈칸을 채워 돌려준 모양."""
    it = copy.deepcopy(item)
    r = it['response'][0]
    from japan.daily_contrib import JST
    ts = int(datetime.fromisoformat(f'{day}T15:00:00').replace(tzinfo=JST).timestamp())
    pairs = sorted(list(zip(r['timestamp'], r['indicators']['quote'][0]['close'])) + [(ts, close)])
    r['timestamp'] = [a for a, _ in pairs]
    r['indicators']['quote'][0]['close'] = [b for _, b in pairs]
    return it


def _rolled_fake(day, i_m, closes, **over):
    i_now = round(I_PREV + rolled_change(day, i_m, closes), 2)
    nk = (f'Date of Data,Close,Open,High,Low\r\n"{day.replace("-", "/")}","{i_m:.2f}","1","1","1"\r\n'
          f'"2026/11/30","{I_PREV:.2f}","1","1","1"\r\n"2026/12/01","{i_now:.2f}","1","1","1"\r\n')
    return FakeC(weights=weights_csv(day), nikkei_csv=nk, quote={'^N225': {'last': i_now, 'bar_date': S}}, **over)


def test_month_end_weights_rolled_in_collector(tmp_path):
    day = '2026-11-25'
    fake = _rolled_fake(day, 58000.0, CB.base_closes(_fixture(), day)[0])
    snap = _run(tmp_path, fake)
    c = snap['contrib']
    assert c['ok'] and c['weights_rolled'] and c['weights_date'] == day, snap['fetch_status'].get('contrib')
    assert abs(c['sum'] - c['index_change']) <= 0.01 and snap['movers']['basis'] == 'contrib'
    assert fake.chart_calls == []           # 빠진 일봉이 없으면 다시 받지 않는다


def test_base_bar_gap_refilled_from_chart(tmp_path):
    """고정 자료의 실제 빈칸 — 11/27 9434 일봉이 spark 에 없다. chart 가 채우면 굴린다."""
    day, raw = '2026-11-27', _fixture()
    fixed = _with_bar(_item(raw, '9434'), day, 230.0)
    closes = dict(CB.base_closes(raw, day)[0], **{'9434': 230.0})
    fake = _rolled_fake(day, 58000.0, closes)
    fake.chart_items = {'9434': fixed}
    snap = _run(tmp_path, fake)
    assert fake.chart_calls == [['9434']]
    assert snap['contrib']['ok'] and snap['contrib']['weights_rolled'], snap['fetch_status'].get('contrib')
    assert '9434' in snap['fetch_status']['contrib_refill']


def test_base_bar_gap_not_refilled_fails_with_reason(tmp_path):
    day, raw = '2026-11-27', _fixture()
    fake = _rolled_fake(day, 58000.0, dict(CB.base_closes(raw, day)[0], **{'9434': 230.0}))
    snap = _run(tmp_path, fake)                  # chart 가 아무것도 돌려주지 않았다
    assert fake.chart_calls == [['9434']]
    assert not snap['contrib']['ok'] and '9434' in snap['contrib']['why'] and '종가 없음' in snap['contrib']['why']


def test_missing_stock_refilled_from_chart(tmp_path):
    raw = _fixture()
    popped = raw[0]['spark']['result'].pop(0)
    fake = FakeC(spark=raw)
    fake.chart_items = {popped['symbol'][:-2]: popped}
    snap = _run(tmp_path, fake)
    assert fake.chart_calls == [[popped['symbol'][:-2]]]
    assert snap['contrib']['ok'] and not snap['contrib']['weights_rolled']


def test_too_many_missing_not_refilled(tmp_path):
    raw = _fixture()
    for _ in range(C.REFILL_MAX + 1):
        raw[0]['spark']['result'].pop(0) if raw[0]['spark']['result'] else raw[1]['spark']['result'].pop(0)
    fake = FakeC(spark=raw)
    snap = _run(tmp_path, fake)
    assert fake.chart_calls == [] and '넘어' in snap['fetch_status']['contrib_refill']
    assert not snap['contrib']['ok'] and '종가 없음' in snap['contrib']['why']

"""수집기 — 12/1 실제 비중·종가 응답이면 기여도 묶음, 하나라도 빠지면 43종목 표본으로 돌아간다."""
import json
import os
import shutil
from datetime import datetime, timezone

import collect_japan_daily as C
from japan.tests.test_collect_daily import CAL
from japan.tests.test_collect_daily_v2 import Fake2
from japan.tests.test_daily_contrib import I_NOW, I_PREV, weights_csv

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

    def nikkei_weights(self):
        return self._w

    def spark(self, codes):
        assert len(codes) == 225
        return self._spark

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

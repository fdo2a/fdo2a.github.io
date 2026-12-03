"""닛케이 기여도 — 12/1 실제 종가 응답(spark 묶음 12번)과 **지어낸 비중**으로 합계 = 공식 등락이 나오는가.

닛케이 비중 CSV 는 「무단 복제·재배포 금지」 라 커밋하지 않는다(종가 CSV 와 같은 규칙). 실제 비중으로 잰 12/1 합계
285.10엔 = 공식은 docs/superpowers/specs/2026-12-02-japan-daily-contrib.md 에 남겼다. 여기 비중은 소프트뱅크그룹 12%,
도쿄일렉트론 9%, 나머지 균등 — 실제 날처럼 1위 기여가 소프트뱅크그룹, 꼴찌가 도쿄일렉트론이 되게."""
import copy
import io
import json
import os
import zipfile

import pytest

from common import movers as CM
from japan import daily_contrib as C

FX = os.path.join(os.path.dirname(__file__), 'fixtures', 'contrib_1201')
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
S, P = '2026-12-01', '2026-11-30'
I_PREV = 60070.75
BIG = {'9984': 12.0, '8035': 9.0}


def _spark():
    with open(os.path.join(FX, 'spark.json'), encoding='utf-8') as fh:
        return json.load(fh)


def weights_csv(day=P):
    """실제 CSV 와 같은 꼴(CP932, 머리줄, 꼬리 저작권 줄) — 값만 지어낸 것. `day` = CSV 의 날짜 열."""
    codes = [it['symbol'][:-2] for o in _spark() for it in o['spark']['result']]
    rest = (100.0 - sum(BIG.values())) / (len(codes) - len(BIG))
    lines = ['日付,コード,社名,業種,セクター,ウエート']
    for c in codes:
        lines.append(f'"{day.replace("-", "/")}","{c}","社名{c}","業種","セクター","{BIG.get(c, rest):.4f}%"')
    lines.append('"本資料は日経の著作物であり"')
    return ('\r\n'.join(lines) + '\r\n').encode('cp932')


def _weights():
    return C.parse_weights(weights_csv())


def expected_change():
    got, _ = C.parse_spark(_spark(), S, P)
    return sum(I_PREV * r['weight'] * (got[r['code']][1] / got[r['code']][0] - 1) for r in _weights()['rows'])


I_NOW = round(I_PREV + expected_change(), 2)
NIKKEI = {'value': I_NOW, 'ok': True, 'denom': {'date': P, 'value': I_PREV, 'source': 'nikkei_official'}}


def _sectors():
    with open(os.path.join(ROOT, 'japan', 'data', 'daily', 'jpx_sector17.json'), encoding='utf-8') as fh:
        return json.load(fh)['codes']


def _build(**over):
    args = dict(weights=_weights(), prices=C.parse_spark(_spark(), S, P), nikkei=NIKKEI, sectors17=_sectors())
    args.update(over)
    return C.build(S, P, **args)


def test_weights_parse_csv_shape():
    w = _weights()
    assert w['date'] == P and len(w['rows']) == 225          # 꼬리 저작권 줄은 건너뛴다
    assert abs(sum(r['weight'] for r in w['rows']) - 1) < 1e-4


def test_weights_header_change_raises():
    with pytest.raises(ValueError):
        C.parse_weights('日付,コード,社名\n')


def test_spark_reads_1530_close_and_prev_bar():
    got, bad = C.parse_spark(_spark(), S, P)
    assert len(got) == 225 and not bad
    assert got['6857'] == (28180.0, 28060.0)          # 어드밴테스트 — 일본 야후 기간별 시세와 같다


def test_spark_wrong_session_time_is_refused():
    raw = _spark()
    raw[0]['spark']['result'][0]['response'][0]['meta']['regularMarketTime'] -= 600   # 15:20
    got, bad = C.parse_spark(raw, S, P)
    code = raw[0]['spark']['result'][0]['symbol'][:-2]
    assert code not in got and '15:30' in bad[code]


def test_sum_equals_official_change():
    c = _build()
    assert c['ok'] and abs(c['sum'] - c['index_change']) <= 0.01 and c['index_change'] == round(I_NOW - I_PREV, 2)
    top, bottom = c['stocks'][0], c['stocks'][-1]
    assert (top['code'], top['chg_pct']) == ('9984', 4.73) and bottom['code'] == '8035'
    assert C.sector_name(c['sectors'][0]['sector17']) == '정보통신·서비스' and not c['names_missing']
    assert abs(sum(b['contrib'] for b in c['sectors']) - c['sum']) < 0.01
    assert sum(b['n'] for b in c['sectors']) == 225


def test_weights_not_prev_session_fails():
    w = _weights()
    w['date'] = '2026-11-27'
    c = _build(weights=w)
    assert not c['ok'] and '비중 CSV 날짜' in c['why']


def test_one_missing_price_fails_all():
    got, bad = C.parse_spark(_spark(), S, P)
    got = dict(got)
    got.pop('9983')
    c = _build(prices=(got, bad))
    assert not c['ok'] and '1종목' in c['why'] and '9983' in c['why']


def test_sum_mismatch_fails():
    nk = copy.deepcopy(NIKKEI)
    nk['value'] += 1.0
    c = _build(nikkei=nk)
    assert not c['ok'] and '기여 합계' in c['why']


def test_unknown_sector_fails():
    sec = dict(_sectors())
    sec.pop('9984')
    c = _build(sectors17=sec)
    assert not c['ok'] and '업종을 모르는' in c['why']


def test_movers_shape_and_common_check():
    c = _build()
    mv = C.movers(S, c)
    names = [m['name'] for g in mv['groups'] for m in g['members']]
    assert names[0] == '소프트뱅크그룹' and '도쿄일렉트론' in names
    for g in mv['groups']:
        for m in g['members']:
            assert m['code'] and isinstance(m['contrib'], float)
    html = ''.join(f'<p data-mover="{g["id"]}">{g["members"][0]["name"]}({g["members"][0]["change_pct"]}%)</p>'
                   for g in mv['groups'])
    assert CM.check(html, mv, S) == []


def test_jpx_listing_parse_by_column_letter():
    shared = ['日付', 'コード', '銘柄名', '17業種コード', '20261031', '9984', 'SBG', '10', '1306', 'ETF', '-']
    si = ''.join(f'<si><t>{s}</t></si>' for s in shared)

    def c(ref, i):
        return f'<c r="{ref}" t="s"><v>{i}</v></c>'
    rows = (f'<row r="1">{c("A1", 0)}{c("B1", 1)}{c("C1", 2)}{c("G1", 3)}</row>'
            f'<row r="2">{c("A2", 4)}{c("B2", 5)}{c("C2", 6)}{c("G2", 7)}</row>'
            f'<row r="3">{c("A3", 4)}{c("B3", 8)}{c("C3", 9)}{c("G3", 10)}</row>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('xl/sharedStrings.xml', f'<sst>{si}</sst>')
        z.writestr('xl/worksheets/sheet1.xml', f'<worksheet><sheetData>{rows}</sheetData></worksheet>')
    out = C.parse_jpx_listing(buf.getvalue())
    assert out == {'as_of': '2026-10-31', 'codes': {'9984': 10}}


def test_is_on():
    assert C.is_on({'contrib': {'ok': True}}) and not C.is_on({'contrib': {'ok': False}}) and not C.is_on({})


# ── 월말 비중 굴리기 (12/03 실측: 공식 CSV 는 11/30 날짜로 12/1 에 올라와 12/3 까지 그대로) ─────────────

M, I_M = '2026-11-25', 58000.0          # 고정 자료에서 225 종목 일봉이 다 있는 날


def rolled_change(day, index, closes):
    """굴린 식의 합계 — f_i/D = w_i·I(m)/p_i(m), 기여_i = (p_i − p_i,prev)·f_i/D."""
    got, _ = C.parse_spark(_spark(), S, P)
    return sum(r['weight'] * index * (got[r['code']][1] - got[r['code']][0]) / closes[r['code']]
               for r in C.parse_weights(weights_csv(day))['rows'])


def _rolled(day=M, index=I_M):
    w = C.parse_weights(weights_csv(day))
    base = {'index': index, 'closes': C.base_closes(_spark(), day)}
    nk = dict(NIKKEI, value=round(I_PREV + rolled_change(M, I_M, C.base_closes(_spark(), M)[0]), 2))
    return w, base, nk


def test_rolled_month_end_weights_sum_matches():
    w, base, nk = _rolled()
    c = _build(weights=w, base=base, nikkei=nk)
    assert c['ok'] and c['weights_rolled'] and c['weights_date'] == M
    assert abs(c['sum'] - c['index_change']) <= 0.01
    # 같은 비중을 직전 세션 것으로 보고 옛 식(I_prev·w·r)에 넣으면 합계가 어긋난다 — 굴리기가 실제로 값을 바꾼다
    old = _build(weights=dict(w, date=P), nikkei=nk)
    assert not old['ok'] and '기여 합계' in old['why']
    assert _build()['weights_rolled'] is False


def test_rolled_needs_base_and_earlier_date():
    w, base, nk = _rolled()
    assert '비중 CSV 날짜' in _build(weights=w, nikkei=nk)['why']                       # 굴릴 재료가 없다
    later = dict(w, date='2026-12-02')
    assert '비중 CSV 날짜' in _build(weights=later, base=base, nikkei=nk)['why']        # 비중이 직전 세션보다 늦다
    assert '공식 종가가 없다' in _build(weights=w, base=dict(base, index=None), nikkei=nk)['why']


def test_rolled_base_bar_gap_fails_with_code():
    """고정 자료의 실제 빈칸 — 11/27 에 9434 일봉이 없다(spark 가 하루씩 빠뜨린다, 12/03 실측)."""
    w, base, nk = _rolled(day='2026-11-27')
    c = _build(weights=w, base=base, nikkei=nk)
    assert not c['ok'] and '종가 없음 1종목' in c['why'] and '9434' in c['why']

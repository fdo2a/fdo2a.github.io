"""매크로 렌즈 칸(`ml:rows.<key>.<field>`) — 표가 찍는 꼴이 채우기를 그대로 통과하고, 상태 규칙이 칸을 무효로 한다(2026-12-03)."""
import copy
import json
import os

import pytest

from us import facts as F
from us import fill as FL
from us import zones as Z

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
D = '2026-12-02'


def row(kind, freq='monthly', obs='2026-10-01', **v):
    base = {'label_ko': 'x', 'ring': 'labor', 'asset': None, 'kind': kind, 'value': None, 'prev': None,
            'benchmark': None, 'gap': None, 'chg_1w': None, 'chg_1m': None, 'pctile': None, 'freq': freq,
            'observed_at': obs, 'ref_period': '2026년 10월', 'released_at': None, 'source_ko': 'BLS(FRED)',
            'note_ko': None}
    base.update(v)
    return base


ML = {'report_date': D, 'collected_at': '2026-12-02T22:00:00Z', 'collect': {'status': 'ok'},
      'fomc': {'as_of_kst': '2026-12-03', 'meetings': []},
      'missing': [{'key': 'real_ahe_yoy', 'series': 'CPIAUCSL', 'why': '2025-10 CPI 미발표'}],
      'rows': {'unrate': row('pct', value=4.4, prev=4.3, benchmark=4.2, gap=0.2),
               'policy_vs_rstar': row('pp', freq='daily', obs=D, value=0.83),
               'ccc_oas': row('bp', freq='daily', obs=D, value=812.0, chg_1w=-14.0),
               'payroll_3m': row('persons_k', value=187.0),
               'permits': row('k_units', value=1297.0),
               'nfci': row('index', freq='weekly', obs='2026-11-28', value=-0.52),
               'real_ahe_index': row('index', value=11.234),
               'vu_ratio': row('ratio', value=0.98),
               'reserves': row('usd_b', freq='weekly', obs='2026-11-26', value=2854.3),
               'on_rrp': row('usd_b', freq='daily', obs=D, value=31.2),
               'wti_m1_m6': row('usd', freq='daily', obs=D, value=-1.35),
               'vix': row('index', freq='daily', obs=D, value=16.2, pctile=38.0),
               'real_ahe_yoy': row('pct', value=1.1),
               'future': row('pct', freq='quarterly', obs='2036-10-01', value=4.1),
               'oddfreq': row('pct', freq='hourly', value=1.0),
               'sloos_ci_large': row('pct', freq='quarterly', value=1.7, prev=0.0),
               'real_ahe_null': row('pct')}}
ML['missing'].append({'key': 'real_ahe_null', 'series': 'CPIAUCSL', 'why': '2025-10 CPI 미발표'})


@pytest.fixture()
def wd(tmp_path):
    d = tmp_path / 'w'
    d.mkdir()
    (d / 'macro_lens.json').write_text(json.dumps(ML), encoding='utf-8')
    return d


def page(body):
    return (f'<html><head><link rel="canonical" href="https://fdo2a.github.io/posts/{D}.html">'
            f'<title>미국 증시 마감 시황 — 제목 | D</title></head><body data-register="da"><main>'
            f'<section><h2>매크로</h2>{body}</section></main></body></html>')


def span(ref, text):
    return f'<span data-ref="{ref}">{text}</span>'


@pytest.mark.parametrize('ref,text', [
    ('ml:rows.unrate.value', '4.40%'),
    ('ml:rows.unrate.prev', '4.30%'),
    ('ml:rows.unrate.gap', '+0.20%p'),
    ('ml:rows.unrate.gap', '+20bp'),                # %p 칸은 bp 로도
    ('ml:rows.policy_vs_rstar.value', '+0.83%p'),
    ('ml:rows.ccc_oas.value', '812bp'),
    ('ml:rows.ccc_oas.chg_1w', '-14bp'),
    ('ml:rows.ccc_oas.chg_1w', '-0.14%p'),          # bp 칸은 %p 로도(12/02 ff_gap_3m 55bp = +0.55%p)
    ('ml:rows.payroll_3m.value', '+187K'),
    ('ml:rows.permits.value', '1,297K'),
    ('ml:rows.nfci.value', '-0.52'),
    ('ml:rows.real_ahe_index.value', '11.234'),
    ('ml:rows.vu_ratio.value', '0.98배'),
    ('ml:rows.reserves.value', '2.85조 달러'),
    ('ml:rows.on_rrp.value', '312억 달러'),
    ('ml:rows.wti_m1_m6.value', '-1.35달러'),
    ('ml:rows.vix.pctile', '38%'),
])
def test_table_print_forms_fill_clean(wd, ref, text):
    new, rep = FL.fill(page(f'<p>값은 {span(ref, text)}였다.</p>'), str(wd), D, REPO, ledger=[])
    assert rep['problems'] == [], (ref, text, rep['problems'])
    assert f'>{text}</span>' in new


@pytest.mark.parametrize('ref,text', [
    ('ml:rows.unrate.value', '4.50%'),
    ('ml:rows.ccc_oas.chg_1w', '-15bp'),
    ('ml:rows.payroll_3m.value', '+178K'),
])
def test_wrong_number_is_reported_not_overwritten(wd, ref, text):
    new, rep = FL.fill(page(f'<p>값은 {span(ref, text)}였다.</p>'), str(wd), D, REPO, ledger=[])
    assert [p['problem'] for p in rep['problems']] == ['자료와 다름']
    assert f'>{text}</span>' in new


def _status(wd, ref, date=D):
    return F.Book(str(wd), date, []).resolve(ref)


def test_daily_row_dates_from_observed_at_others_from_report_date(wd):
    assert _status(wd, 'ml:rows.ccc_oas.value').date == D
    assert _status(wd, 'ml:rows.nfci.value').date == D           # 주간 행도 파일 판 날짜(지면에 관측일 안 찍음)
    assert _status(wd, 'ml:rows.unrate.value').status == 'current'


@pytest.mark.parametrize('ref,why', [
    ('ml:rows.real_ahe_yoy.value', 'missing'),
    ('ml:rows.future.value', '관측일'),
    ('ml:rows.oddfreq.value', 'freq'),
])
def test_status_rules_invalidate(wd, ref, why):
    f = _status(wd, ref)
    assert f.status == 'invalid' and why in f.why


def test_other_day_file_is_invalid(wd):
    f = _status(wd, 'ml:rows.unrate.value', date='2026-12-03')
    assert f.status == 'invalid' and '글 날짜' in f.why


def test_null_value_and_unknown_field_are_not_slots(wd):
    with pytest.raises(F.Miss):
        _status(wd, 'ml:rows.payroll_3m.prev')                      # null
    with pytest.raises(F.Miss):
        _status(wd, 'ml:rows.unrate.label_ko')


def test_unknown_kind_is_not_a_slot(tmp_path):
    d = tmp_path / 'k'
    d.mkdir()
    ml = copy.deepcopy(ML)
    ml['rows']['unrate']['kind'] = 'weird'
    (d / 'macro_lens.json').write_text(json.dumps(ml), encoding='utf-8')
    with pytest.raises(F.Miss):
        F.Book(str(d), D, []).resolve('ml:rows.unrate.value')


def test_missing_row_with_null_value_is_invalid_not_absent(wd):
    """실제 12/02 real_ahe_yoy 꼴 — missing 에 있고 값이 null. 「칸 없음」(warn 구역에서 안 막힘)이 아니라 「칸 무효」."""
    with pytest.raises(F.Miss) as e:
        _status(wd, 'ml:rows.real_ahe_null.value')
    assert e.value.kind == '칸 무효' and 'missing' in e.value.msg
    new, rep = FL.fill(page(f'<p>값은 {span("ml:rows.real_ahe_null.value", "1.10%")}였다.</p>'), str(wd), D, REPO,
                       ledger=[])
    assert [p['problem'] for p in rep['problems']] == ['칸 무효']
    assert '>1.10%</span>' in new


def test_exact_zero_prints_and_fills_clean(wd):
    new, rep = FL.fill(page(f'<p>값은 {span("ml:rows.sloos_ci_large.prev", "0.00%")}였다.</p>'), str(wd), D, REPO,
                       ledger=[])
    assert rep['problems'] == [] and '>0.00%</span>' in new

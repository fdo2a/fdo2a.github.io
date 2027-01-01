"""숫자는 코드가 채운다 — US 주간 인사이트(2026-12-01, 설계 v5). 스위치 `numsrc.WEEKLY_FILL_EFFECTIVE` 는 꺼진 채 올린다.

자료는 발행 커밋의 것을 git 에서 꺼낸다(글·집계·진단·원장이 같은 판). 시험이 증명하는 것:
- 끈 판: 기간 게이트(period_gate)의 판정이 6c0c521d 판과 같다(W37-W48 발행본·HEAD, KR 주간 포함), CLI 둘이 모든 실제
  주간 글에서 exit 0 이고 글을 바꾸지 않는다, 조립기 일별 기록 표는 W49 부터만 바뀐다.
- C(날짜·요일)는 스위치와 무관하게 W37 `19a8316c` 를 잡고 W39-W48·HEAD 에서 0.
- 켠 판(시험만 켠다): A 칸 값과 다름, B 바스켓 일부 종목(W46 잡고 W40·W41 정상 통과), D 연속 거래일(W46 3 → 칸 값 2),
  E 날짜 하루 등락(W41 1.33% 잡고 W45 「판단(10월 29일)」은 강제 없음), 삭제 추적(W46 정정 fa1d090f 의 문장 고쳐 씀).
- check_period: 칸 0개 글은 그대로, `wl:` 칸 값은 허용 집합에 든다, 못 푼 칸은 말한다.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys

import pytest

from common import numsrc as S
from us import number_sources as U
from us import period_gate as PG
from us import weekly_facts as WF
from us import weekly_rules as WR

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(SCRIPTS)
BASE = '6c0c521d'
PUB = {37: '19a8316c', 38: '391ef4fd', 39: '57ca5fc7', 40: '82a250f1', 41: 'fb9ec2d1', 42: '2900809e',
       43: 'ce357d51', 44: '85f8a287', 45: 'ca807654', 46: 'fc624579', 47: '350ac3d6', 48: '516bbdd0'}
INSIGHT_WEEKS = range(39, 49)


def show(commit, path):
    r = subprocess.run(['git', '-C', REPO, 'show', f'{commit}:{path}'], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


pytestmark = pytest.mark.skipif(show(BASE, 'scripts/us/period_gate.py') is None or show(PUB[37], 'weekly/2026-W37.html') is None,
                                reason='기준 커밋·발행 커밋을 읽지 못했다(얕은 clone)')


_DIRS = {}


@pytest.fixture(scope='module')
def tmp_root(tmp_path_factory):
    return tmp_path_factory.mktemp('weekly')


def datadir(root, commit, key):
    """발행 커밋의 집계·진단·원장을 레포 `data` 꼴로."""
    if (commit, key) in _DIRS:
        return _DIRS[(commit, key)]
    d = os.path.join(str(root), f'{commit}-{key}')
    for sub, path in (('weekly', f'data/weekly/{key}.json'), ('weekly_ext', f'data/weekly_ext/{key}.insight.json'),
                      ('history', 'data/history/market.jsonl')):
        os.makedirs(os.path.join(d, sub), exist_ok=True)
        text = show(commit, path)
        if text is not None:
            with open(os.path.join(d, sub, os.path.basename(path)), 'w', encoding='utf-8') as fh:
                fh.write(text)
    _DIRS[(commit, key)] = d
    return d


def load(d, key):
    with open(os.path.join(d, 'weekly', f'{key}.json'), encoding='utf-8') as fh:
        agg = json.load(fh)
    p = os.path.join(d, 'weekly_ext', f'{key}.insight.json')
    ins = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else None
    return agg, ins


def inputs(d, key, on=False):
    agg, _ = load(d, key)
    return U.Inputs('us-weekly', agg['end_date'], d, REPO, ledger=[], key=key,
                    fill_effective=agg['end_date'] if on else None)


def result(root, w, html=None, on=False, first=None, removed=(), commit=None):
    key = f'2026-W{w}'
    d = datadir(root, commit or PUB[w], key)
    html = html if html is not None else show(commit or PUB[w], f'weekly/{key}.html')
    return U.result(inputs(d, key, on), html, first if first is not None else (html if on else None), removed)


# ── 스위치 ──

def test_switch_is_off_and_named():
    assert S.fill_effective('us-weekly') == S.WEEKLY_FILL_EFFECTIVE == '2099-12-31'


# ── (1) 끈 판 동일성 ──

def _old_module(name, path):
    spec = importlib.util.spec_from_loader(name, loader=None)
    mod = importlib.util.module_from_spec(spec)
    exec(compile(show(BASE, path), path, 'exec'), mod.__dict__)
    return mod


def _gate_inputs(commit, key, html, kr=False):
    from common.research_gate import frozen_summary_body
    agg = json.loads(show(commit, f'{"kr/" if kr else ""}data/weekly/{key}.json'))
    ins_t = None if kr else show(commit, f'data/weekly_ext/{key}.insight.json')
    sc_t = show(commit, 'data/period_scorecard.json')
    body = frozen_summary_body(html, html) if 'data-research-summary' in html else html
    recap = {'key': key, 'posts': []}
    return body, agg, (json.loads(sc_t) if sc_t else None), recap, (json.loads(ins_t) if ins_t else None)


@pytest.mark.parametrize('w', sorted(PUB))
@pytest.mark.parametrize('where', ['pub', 'head'])
def test_period_gate_verdict_unchanged_on_published_weeks(w, where):
    key = f'2026-W{w}'
    commit = PUB[w]
    html = show(commit if where == 'pub' else 'HEAD', f'weekly/{key}.html')
    old = _old_module('old_period_gate', 'scripts/us/period_gate.py')
    body, agg, sc, recap, ins = _gate_inputs(commit, key, html)
    got = PG.check(body, agg, sc, recap, 'weekly', insight=ins, slots=None)
    want = old.check(body, agg, sc, recap, 'weekly', insight=ins)
    assert got == want


def test_kr_weekly_verdict_unchanged():
    old = _old_module('old_period_gate_kr', 'scripts/us/period_gate.py')
    for key in ('2026-W46', '2026-W48'):
        html = show('HEAD', f'kr/weekly/{key}.html')
        body, agg, sc, recap, _ = _gate_inputs('HEAD', key, html, kr=True)
        assert PG.check(body, agg, sc, recap, 'weekly') == old.check(body, agg, sc, recap, 'weekly')


@pytest.mark.parametrize('w', INSIGHT_WEEKS)
def test_assembler_tables_unchanged_before_w49(w, tmp_root):
    """반올림 고침은 W49 부터 — 옛 주를 다시 그리면 발행 때와 같은 표(period_gate 의 글자 대조가 그대로 떼어 낸다)."""
    from us import weekly_insight as WI
    old = _old_module('old_weekly_insight', 'scripts/us/weekly_insight.py')
    d = datadir(tmp_root, PUB[w], f'2026-W{w}')
    agg, ins = load(d, f'2026-W{w}')
    assert WI.render_tables(ins, agg) == old.render_tables(ins, agg)


def test_daily_record_rounds_once_from_w49():
    """W46 달러지수 101.675003 — 옛 꼴은 3자리로 한 번, 표에서 또 한 번 반올림해 「101.67」. 새 꼴은 원값에서 한 번 「101.68」."""
    from us import weekly_insight as WI
    agg = json.loads(show(PUB[46], 'data/weekly/2026-W46.json'))
    ins = json.loads(show(PUB[46], 'data/weekly_ext/2026-W46.insight.json'))
    assert '101.67' in WI._t_daily(ins, agg) and '101.68' not in WI._t_daily(ins, agg)
    agg49 = dict(agg, key='2026-W49')
    assert '101.68' in WI._t_daily(ins, agg49) and '101.67' not in WI._t_daily(ins, agg49)


@pytest.mark.parametrize('w', INSIGHT_WEEKS)
def test_clis_are_a_no_op_while_off(w, tmp_path):
    """STEP 4 배선이 오늘은 아무 일도 하지 않는다 — 채우기는 글을 바꾸지 않고 0, 숫자 출처는 보고만 하고 0."""
    key = f'2026-W{w}'
    for src in (PUB[w], 'HEAD'):
        html = show(src, f'weekly/{key}.html')
        p = tmp_path / f'{src}-{key}.html'
        p.write_text(html, encoding='utf-8')
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'fill_numbers.py'), '--market', 'us-weekly',
                            '--key', key, '--html', str(p), '--repo', REPO], capture_output=True, text=True, cwd=REPO)
        assert r.returncode == 0, r.stderr
        assert p.read_text(encoding='utf-8') == html
        for eff in (None, '2026-01-01'):
            argv = [sys.executable, os.path.join(SCRIPTS, 'check_number_sources.py'), '--market', 'us-weekly', '--key', key,
                    '--html', str(p), '--repo', REPO, '--first', str(p)] + (['--effective', eff] if eff else [])
            r = subprocess.run(argv, capture_output=True, text=True, cwd=REPO)
            assert r.returncode == 0, r.stdout + r.stderr
            assert '위반:' not in r.stdout


@pytest.mark.parametrize('w', INSIGHT_WEEKS)
def test_classifier_holds_its_sums_on_every_real_post_both_modes(w, tmp_root):
    for on in (False, True):
        res = result(tmp_root, w, on=on)
        assert res['counts']['total'] == sum(res['counts'][k] for k in S.CLASSES)


def test_assembler_tables_and_captions_are_code_tables(tmp_root):
    res = result(tmp_root, 46)
    assert res['counts']['table'] > 200                     # 이례·관계·포지션·선물·다음 주·성과·일별 기록 표와 캡션
    assert not any('3.88' == u['n'] for u in res['unknown_all'] if u['t'])      # 실효금리 캡션은 코드 표


# ── (2) C 날짜·요일 ──

def test_c_catches_w37_weekday():
    from us.post_check import body_text
    got = WR.weekday_mismatches(body_text(show(PUB[37], 'weekly/2026-W37.html')), '2026-09-11')
    assert got == [('월요일인 2026-09-08', '월', '화')]
    assert WR.weekday_mismatches(body_text(show('HEAD', 'weekly/2026-W37.html')), '2026-09-11') == []


@pytest.mark.parametrize('w', INSIGHT_WEEKS)
def test_c_is_zero_on_published_and_head(w):
    from us.post_check import body_text
    agg = json.loads(show(PUB[w], f'data/weekly/2026-W{w}.json'))
    for src in (PUB[w], 'HEAD'):
        assert WR.weekday_mismatches(body_text(show(src, f'weekly/2026-W{w}.html')), agg['end_date']) == []


def test_c_runs_in_the_weekly_gate_with_the_switch_off():
    html = show(PUB[46], 'weekly/2026-W46.html').replace('11월 3일 화요일', '11월 3일 수요일', 1)
    body, agg, sc, recap, ins = _gate_inputs(PUB[46], '2026-W46', html)
    got = PG.check(body, agg, sc, recap, 'weekly', insight=ins)
    assert any('11월 3일 수요일' in v and '화요일' in v for v in got)


def test_c_year_for_dates_without_a_year_follows_the_post():
    assert WR.weekday_mismatches('12월 28일 월요일', '2027-01-01') == []         # 2026-12-28 은 월요일
    assert WR.weekday_mismatches('1월 4일 월요일', '2026-12-31') == []           # 다음 주 일정 — 2027-01-04


# ── (3) 켠 판 ──

def viols(res, kind):
    return [v for v in res['violations'] if v.startswith(kind)]


def test_d_catches_w46_streak_and_passes_the_corrected_slotted_text(tmp_root):
    pub = show(PUB[46], 'weekly/2026-W46.html')
    res = result(tmp_root, 46, on=True)
    assert [v for v in viols(res, '칸 없는 연속 거래일') if '3거래일' in v]
    slot = '<span data-ref="dv:streak(wl:indices.S&amp;P 500,down,2026-11-13)">{}</span> 연속 내려'
    fixed = pub.replace('3거래일 연속 내려', slot.format('2거래일'), 1)
    res = result(tmp_root, 46, html=fixed, on=True, first=fixed)
    assert not viols(res, '칸 없는 연속 거래일')
    assert not [v for v in res['violations'] if '2거래일' in v]
    wrong = pub.replace('3거래일 연속 내려', slot.format('3거래일'), 1)
    res = result(tmp_root, 46, html=wrong, on=True, first=wrong)
    assert [v for v in viols(res, '자료와 다름') if '3거래일' in v]         # A — 칸 값 2


def test_streak_value_and_ledger_edge(tmp_root):
    d = datadir(tmp_root, PUB[46], '2026-W46')
    b = WF.Book(d, '2026-W46')
    assert b.resolve('dv:streak(wl:indices.S&P 500,down,2026-11-13)').value == 2
    with pytest.raises(WF.Miss):
        b.resolve('dv:streak(wl:indices.S&P 500,up,2026-07-13)')          # 원장 첫 행 — 그 앞을 모른다


def test_e_catches_w41_usdkrw_and_the_slot_shows_the_ledger_value(tmp_root):
    pub = show(PUB[41], 'weekly/2026-W41.html')
    res = result(tmp_root, 41, on=True)
    assert [v for v in viols(res, '칸 없는 날짜 하루 등락') if '1.33%' in v and '2026-10-05' in v]
    slotted = pub.replace('10월 5일 하루 1.33% 내린',
                          '10월 5일 하루 <span data-ref="wl:fx.USD/KRW.pct@2026-10-05">1.33%</span> 내린', 1)
    res = result(tmp_root, 41, html=slotted, on=True, first=slotted)
    assert not [v for v in viols(res, '칸 없는 날짜 하루 등락') if '1.33%' in v]
    assert [v for v in viols(res, '자료와 다름') if '1.33%' in v]           # 원장은 +0.0037%
    d = datadir(tmp_root, PUB[41], '2026-W41')
    assert abs(WF.Book(d, '2026-W41').resolve('wl:fx.USD/KRW.pct@2026-10-05').value - 0.0037) < 1e-3


def test_e_makes_no_unslottable_demand_on_w45_multi_day_returns(tmp_root):
    res = result(tmp_root, 45, on=True)
    e = viols(res, '칸 없는 날짜 하루 등락')
    assert not [v for v in e if '7.141%' in v or '4.523%' in v or '3.124%' in v or '22.448%' in v]
    assert len(e) == 2                                        # 11월 5일 기술 8.00%·에너지 2.98% — 둘 다 원장 하루 등락 그대로


def test_e_slot_with_another_date_is_still_demanded(tmp_root):
    pub = show(PUB[41], 'weekly/2026-W41.html')
    other = pub.replace('10월 5일 하루 1.33% 내린',
                        '10월 5일 하루 <span data-ref="wl:fx.USD/KRW.pct@2026-10-06">1.33%</span> 내린', 1)
    res = result(tmp_root, 41, html=other, on=True, first=other)
    assert [v for v in viols(res, '칸 없는 날짜 하루 등락') if '1.33%' in v]


W46_BASKET = '마이크론·웨스턴디지털·시게이트 바스켓이 7.22%'


def test_b_catches_the_w46_basket_on_three_names(tmp_root):
    pub = show(PUB[46], 'weekly/2026-W46.html')
    slotted = pub.replace(W46_BASKET, '마이크론·웨스턴디지털·시게이트 바스켓이 '
                          '<span data-ref="wa:memory.basket_pct">7.22%</span>', 1)
    assert slotted != pub
    res = result(tmp_root, 46, html=slotted, on=True, first=slotted)
    b = viols(res, '바스켓 값을 일부 종목에')
    assert len(b) == 1 and '7.22%' in b[0] and 'Micron' in b[0]
    assert not viols(res, '자료와 다름')                       # 값은 바스켓 값 그대로(7.2203) — 막는 것은 B


def test_b_unslotted_basket_value_is_only_a_warning(tmp_root):
    res = result(tmp_root, 46, on=True)
    assert not viols(res, '바스켓 값을 일부 종목에')
    assert [w for w in res['weekly']['warnings'] if w.startswith('바스켓 값 칸 없음') and '7.22%' in w]


@pytest.mark.parametrize('w,old,new', [
    (40, '메모리 바스켓은 2.95% 내렸는데 대부분 스토리지에서 나왔다(웨스턴디지털 -9.09%, 시게이트 -7.40%)',
     '메모리 바스켓은 <span data-ref="wa:memory.basket_pct|abs">2.95%</span> 내렸는데 대부분 스토리지에서 나왔다(웨스턴디지털 '
     '<span data-ref="wa:memory.Western Digital.pct">-9.09%</span>, 시게이트 <span data-ref="wa:memory.Seagate.pct">'
     '-7.40%</span>)'),
    (41, '메모리 바스켓은 5.36% 내려 지수 대비로는 6.51%p 뒤졌고, 낙폭은 저장장치와 한국 메모리에서 컸다(시게이트 -7.77%, '
         'SK하이닉스 -8.69%)',
     '메모리 바스켓은 <span data-ref="wa:memory.basket_pct|abs">5.36%</span> 내려 지수 대비로는 6.51%p 뒤졌고, 낙폭은 '
     '저장장치와 한국 메모리에서 컸다(시게이트 <span data-ref="wa:memory.Seagate.pct">-7.77%</span>, SK하이닉스 '
     '<span data-ref="wa:memory.SK hynix.pct">-8.69%</span>)'),
])
def test_b_passes_w40_w41_line_204(w, old, new, tmp_root):
    pub = show(PUB[w], f'weekly/2026-W{w}.html')
    assert old in pub
    slotted = pub.replace(old, new, 1)
    res = result(tmp_root, w, html=slotted, on=True, first=slotted)
    assert not viols(res, '바스켓 값을 일부 종목에')
    assert not viols(res, '자료와 다름') and not viols(res, '칸 무효') and not viols(res, '표식 오류')


def test_a_wrong_weekly_value_is_a_mismatch(tmp_root):
    pub = show(PUB[46], 'weekly/2026-W46.html')
    wrong = pub.replace('S&amp;P 500은 2.51% 올랐고', 'S&amp;P 500은 <span data-ref="wa:indices.S&amp;P 500.pct">'
                        '2.61%</span> 올랐고', 1)
    assert wrong != pub
    res = result(tmp_root, 46, html=wrong, on=True, first=wrong)
    assert [v for v in viols(res, '자료와 다름') if '2.61%' in v]
    right = wrong.replace('>2.61%<', '>2.51%<')
    res = result(tmp_root, 46, html=right, on=True, first=right)
    assert not viols(res, '자료와 다름')


def test_off_reports_would_block_but_blocks_nothing(tmp_root):
    res = result(tmp_root, 46)
    assert not res.get('blocking') and not res.get('violations')
    assert [v for v in res['weekly']['would_block'] if '3거래일' in v]


def test_removed_contract_follows_sentence_keys_w46_correction(tmp_root):
    """W46 정정(fa1d090f) — 숫자를 둔 채 문장을 고쳐도 문장 열쇠가 바뀌어 남은 숫자도 removed 에 「문장 고쳐 씀」."""
    first = show(PUB[46], 'weekly/2026-W46.html')
    final = show('fa1d090f', 'weekly/2026-W46.html')
    res = result(tmp_root, 46, html=final, on=True, first=first)
    wanted = {w['number'] for w in res['removal']['wanted']}
    assert {'12.75%', '9.84%'} <= wanted
    removed = [{'number': w['number'], 'sentence': w['sentence'], 'reason': '문장 고쳐 씀'} for w in res['removal']['wanted']]
    res = result(tmp_root, 46, html=final, on=True, first=first, removed=removed)
    assert not [v for v in res['violations'] if v.startswith('적지 않은 삭제')]


def test_first_draft_must_be_this_week(tmp_root):
    pub = show(PUB[46], 'weekly/2026-W46.html')
    other = pub.replace('/weekly/2026-W46.html', '/weekly/2026-W45.html')
    res = result(tmp_root, 46, on=True, first=other)
    assert any(v.startswith('첫 판 확인 불가') for v in res['violations'])
    kr = pub.replace('/weekly/2026-W46.html', '/kr/weekly/2026-W46.html')
    res = result(tmp_root, 46, on=True, first=kr)
    assert any(v.startswith('첫 판 확인 불가') for v in res['violations'])


def test_fill_writes_the_streak_slot_value_back(tmp_root, tmp_path):
    from us import fill as FL
    pub = show(PUB[46], 'weekly/2026-W46.html')
    html = pub.replace('3거래일 연속 내려', '<span data-ref="dv:streak(wl:indices.S&amp;P 500,down,2026-11-13)">'
                       '3거래일</span> 연속 내려', 1)
    d = datadir(tmp_root, PUB[46], '2026-W46')
    new, rep = FL.fill(html, d, '2026-11-13', REPO, market='us-weekly', key='2026-W46', ledger=[])
    assert rep['counts']['blocking'] == 1 and rep['problems'][0]['problem'] == '자료와 다름'
    assert rep['problems'][0]['filled'] == '2거래일'
    assert 'data-asof' not in new                               # 주간 칸은 기준일을 찍지 않는다


# ── 알림 ──

def test_set_claim_alerts_on_published_w41(tmp_root):
    res = result(tmp_root, 41)
    got = [w for w in res['weekly']['warnings'] if w.startswith('집합 주장')]
    assert len(got) == 1 and '소형주뿐' in got[0] and '기술 -0.52%' in got[0]


def test_set_claim_skips_dated_sentences(tmp_root):
    res = result(tmp_root, 42)
    assert not [w for w in res['weekly']['warnings'] if 'WTI만' in w]          # 「10월 15일에는 … WTI만」은 그날의 주장


def test_weekly_value_in_a_single_dated_sentence_is_an_alert(tmp_root):
    pub = show(PUB[46], 'weekly/2026-W46.html')
    html = pub.replace('브렌트가 5.27% 내리자', '브렌트가 <span data-ref="wa:commodities.Brent.pct|abs">5.27%</span> 내리자', 1)
    res = result(tmp_root, 46, html=html)
    assert [w for w in res['weekly']['warnings'] if w.startswith('주간 값을 하루 문장에') and '2026-11-09' in w]


# ── (5) check_period 의 칸 ──

def _check_period(html, commit, key, root):
    import check_period as CP
    body, agg, sc, recap, ins = _gate_inputs(commit, key, html)
    d = datadir(root, commit, key)
    slots = CP.weekly_slots(body, agg, ins, os.path.join(d, 'weekly', f'{key}.json'))
    return slots, PG.check(body, agg, sc, recap, 'weekly', insight=ins, slots=slots)


def test_check_period_zero_slots_is_unchanged(tmp_root):
    pub = show(PUB[46], 'weekly/2026-W46.html')
    slots, got = _check_period(pub, PUB[46], '2026-W46', tmp_root)
    assert slots is None
    body, agg, sc, recap, ins = _gate_inputs(PUB[46], '2026-W46', pub)
    assert got == PG.check(body, agg, sc, recap, 'weekly', insight=ins)


def test_check_period_allows_a_wl_slot_value(tmp_root):
    pub = show(PUB[46], 'weekly/2026-W46.html')
    _, bare = _check_period(pub, PUB[46], '2026-W46', tmp_root)
    assert [v for v in bare if '5.27' in v]                     # 하루 등락은 집계·진단에 없다(회수 발행본 없이)
    html = pub.replace('브렌트가 5.27% 내리자', '브렌트가 <span data-ref="wl:commodities.Brent.pct@2026-11-09|abs">'
                       '5.27%</span> 내리자', 1)
    slots, got = _check_period(html, PUB[46], '2026-W46', tmp_root)
    assert slots['errors'] == [] and len(slots['values']) == 1
    assert not [v for v in got if '5.27' in v]
    bad = pub.replace('브렌트가 5.27% 내리자', '브렌트가 <span data-ref="wl:commodities.Brent.pct@2026-11-08">5.27%</span> 내리자', 1)
    slots, got = _check_period(bad, PUB[46], '2026-W46', tmp_root)
    assert [v for v in got if '풀지 못했다' in v] and [v for v in got if '5.27' in v and '원본에도 없는' in v]


# ── 풀이기 ──

def test_resolver_status_follows_the_aggregate(tmp_root, tmp_path):
    d = datadir(tmp_root, PUB[46], '2026-W46')
    b = WF.Book(d, '2026-W46')
    f = b.resolve('wa:memory.basket_pct')
    assert abs(f.value - 7.2203) < 1e-9 and f.status == 'current' and f.date == '2026-11-13'
    assert b.resolve('wi:fed.contracts[2026-12].chg_1w_bp').value == 6.0
    assert b.resolve('dv:count(wa:sectors,pct,>0)').value == 11 - sum(
        1 for v in load(d, '2026-W46')[0]['sectors'].values() if v['pct'] <= 0)
    bad = tmp_path / 'data'
    shutil.copytree(d, bad)
    agg = json.load(open(bad / 'weekly' / '2026-W46.json'))
    agg['complete'] = False
    (bad / 'weekly' / '2026-W46.json').write_text(json.dumps(agg), encoding='utf-8')
    with pytest.raises(WF.Miss) as e:
        WF.Book(str(bad), '2026-W46').resolve('wa:memory.basket_pct')
    assert e.value.kind == '칸 무효'
    with pytest.raises(WF.Miss) as e:
        b.resolve('wl:fx.USD/KRW.pct@2026-11-20')                 # 주 끝 뒤
    assert e.value.kind == '칸 무효'


# ── 측정 고정·끈 판 = 켠 판 ──

def _e_lines(res):
    return [v for v in res['weekly']['would_block'] if v.startswith('칸 없는 날짜 하루 등락')]


def test_e_counts_match_the_design_measurement(tmp_root):
    """설계 v5 실측 18건에서 W40 「브렌트 12월물 4.4%」를 뺀 17건(만기월물은 원장 근월물 +4.92% 와 다른 상품 — 칸을 달아도
    맞출 수 없는 강제였다, 12/01 본체 확인). W41 정정(924c0115) 판 16건(1.33% 문장이 빠졌다). 맨 「S&P」도 별칭이다."""
    pub = sum(len(_e_lines(result(tmp_root, w))) for w in INSIGHT_WEEKS)
    assert pub == 17
    w41 = show('924c0115', 'weekly/2026-W41.html')
    after = pub - len(_e_lines(result(tmp_root, 41))) + len(_e_lines(result(tmp_root, 41, html=w41)))
    assert after == 16
    assert [v for v in _e_lines(result(tmp_root, 46)) if '2.35%' in v and '2026-11-09' in v]


def test_undated_one_day_moves_are_alerts_not_blocks(tmp_root):
    got = [w for x in INSIGHT_WEEKS for w in result(tmp_root, x)['weekly']['warnings'] if w.startswith('하루 등락(날짜 없음)')]
    assert len(got) == 5 and any('3.77%' in w for w in got)


@pytest.mark.parametrize('w', INSIGHT_WEEKS)
def test_off_would_block_equals_on_blocks(w, tmp_root):
    """끈 판의 「켜면 막을 것」이 켠 판의 B·D·E 위반과 같다 — 켠 판에만 세는 한글 개수가 D 를 새로 걸지 않는다."""
    off = result(tmp_root, w)['weekly']['would_block']
    on = result(tmp_root, w, on=True)
    assert on['weekly']['would_block'] == off
    assert [v for v in on['violations'] if v in off] == off


def test_korean_numeral_streak_is_only_an_alert(tmp_root):
    pub = show(PUB[46], 'weekly/2026-W46.html').replace('3거래일 연속 내려', '두 거래일 연속 내려', 1)
    for on in (False, True):
        res = result(tmp_root, 46, html=pub, on=on, first=pub if on else None)
        assert not [v for v in res['weekly']['would_block'] if '연속 거래일' in v]
    assert [w for w in res['weekly']['warnings'] if w.startswith('연속 거래일(한글 수사)')]


def test_forced_on_fill_is_byte_identical_without_slots_and_idempotent_with_one(tmp_root):
    from us import fill as FL
    d = datadir(tmp_root, PUB[46], '2026-W46')
    pub = show(PUB[46], 'weekly/2026-W46.html')
    new, rep = FL.fill(pub, d, '2026-11-13', REPO, market='us-weekly', key='2026-W46', ledger=[])
    assert new == pub and rep['counts']['slots'] == 0
    span = '<span data-ref="wl:commodities.Brent.pct@2026-11-09|abs">5.27%</span>'
    one = pub.replace('브렌트가 5.27% 내리자', f'브렌트가 {span} 내리자', 1)
    new, rep = FL.fill(one, d, '2026-11-13', REPO, market='us-weekly', key='2026-W46', ledger=[])
    assert new == one and rep['counts'] == {**rep['counts'], 'slots': 1, 'filled': 1, 'blocking': 0}
    off = one.replace('>5.27%<', '>5.3%<')
    new, rep = FL.fill(off, d, '2026-11-13', REPO, market='us-weekly', key='2026-W46', ledger=[])
    assert new == one.replace('>5.27%<', '>5.3%<') and rep['counts']['blocking'] == 0      # 쓴 자리로 찍으면 5.3
    again, _ = FL.fill(new, d, '2026-11-13', REPO, market='us-weekly', key='2026-W46', ledger=[])
    assert again == new


def test_e_skips_a_contract_month_future(tmp_root):
    """W40 「브렌트 12월물도 … 4.4% 올랐다」 — 만기월물이라 원장 브렌트(+4.92%)로 칸을 만들 수 없다. E 가 요구하지 않는다."""
    e = viols(result(tmp_root, 40, on=True), '칸 없는 날짜 하루 등락')
    assert not [v for v in e if '4.4%' in v]


def test_w52_price_slot_uses_same_precise_return_as_table(tmp_path):
    agg = {'key': '2026-W52', 'complete': True, 'end_date': '2026-12-24',
           'indices': {'S&P 500': {'start': 7301.330078125,
                                  'end': 7430.93017578125, 'pct': 1.775}}}
    fact = WF.Book(str(tmp_path), '2026-W52', agg=agg).resolve('wa:indices.S&P 500.pct')
    assert round(fact.value, 2) == 1.78


def test_daily_rate_caption_identifies_yield_observation_time():
    from us import weekly_insight as WI
    import json
    agg = json.loads(show(PUB[46], 'data/weekly/2026-W46.json'))
    ins = json.loads(show(PUB[46], 'data/weekly_ext/2026-W46.insight.json'))
    old = WI._t_daily(ins, agg)
    assert '그날 발행본에 실린 종가 기준' in old
    new = WI._t_daily(ins, dict(agg, key='2026-W52', yields_basis='cut_1600_et'))
    assert '미 동부시간 16시 무렵' in new and '조기 폐장일' in new
    assert '<th>관측값</th>' in new
    assert '그날 발행본에 실린 종가 기준' in WI._t_daily(ins, dict(agg, key=None))
    assert '<th>관측값</th>' in WI._t_daily(ins, dict(agg, key='2026-W52'))

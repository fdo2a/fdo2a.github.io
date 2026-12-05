"""숫자는 코드가 채운다 — KR 주간 정리(2026-12-03, 설계 v1.1). 스위치 `numsrc.KR_WEEKLY_FILL_EFFECTIVE` 는 꺼진 채 올린다.

자료는 발행 커밋의 것을 git 에서 꺼낸다(글·집계·지수 원장·kr_flows.json 이 같은 판). 시험이 증명하는 것:
- 끈 판: check_period --market kr 의 판정이 7b6bf7e9 판 check_period 와 같다(W37·W39-W48 발행본·HEAD) — 단 지금부터 켜는
  집계↔원장 주간 등락 검산 줄만 더해지고 그 줄은 W42 발행 커밋(2900809e)에서만 나온다. CLI 둘(fill·숫자 출처)은 모든 실제
  KR 주간 글에서 exit 0 이고 글을 바꾸지 않는다.
- 집계 검산: W42 발행 커밋 두 지수를 잡고 그 밖·HEAD 는 0, `--refinalize` 가 W42 발행 커밋 `_sessions` + 고친 원장으로 HEAD 집계를
  바이트까지 다시 만들고 HEAD W37-W48 은 다시 만들어도 같다.
- 켠 판(시험만 켠다): K 가 W44 발행본 h1 「매수는 2거래일로 끝났다」·본문·설명 「2거래일 외국인 매수」를 잡는다(칸 값 3). K 전수표가
  발행본·HEAD 의 모든 K 꼴을 칸 하나씩에 묶고, 칸 값이 쓴 수와 다른 것은 W44 발행본 넷(h1·본문·description·og:description)뿐.
- A: 틀린 칸 값은 「자료와 다름」. 끈 판 would_block == 켠 판 K 위반.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

from common import numsrc as S
from kr import period as KP
from kr import weekly_facts as KW
from kr import weekly_rules as KR
from us import number_sources as U
from us.facts import Miss

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(SCRIPTS)
BASE = '7b6bf7e9'
# 「HEAD」 판 — 움직이는 HEAD 가 아니라 고정 커밋(W42·W39 정정 3c082ebf·64aaea2e 를 담은 구현 기준). 옛 KR 주간을 또 정정해도
# KR 수집 워크플로(scripts/kr/tests 를 먼저 돈다)가 빨개지지 않게
HEAD = BASE
PUB = {37: '19a8316c', 39: '6054cb55', 40: '82a250f1', 41: 'fb9ec2d1', 42: '2900809e', 43: 'ce357d51',
       44: '85f8a287', 45: 'ca807654', 46: 'fc624579', 47: '350ac3d6', 48: '516bbdd0'}


def show(commit, path):
    r = subprocess.run(['git', '-C', REPO, 'show', f'{commit}:{path}'], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


pytestmark = pytest.mark.skipif(show(BASE, 'scripts/check_period.py') is None
                                or show(PUB[44], 'kr/weekly/2026-W44.html') is None,
                                reason='기준 커밋·발행 커밋을 읽지 못했다(얕은 clone)')

_DIRS = {}


@pytest.fixture(scope='module')
def root(tmp_path_factory):
    return tmp_path_factory.mktemp('krweekly')


def datadir(root, commit, key):
    """그 커밋의 KR 주간 집계·지수 원장·kr_flows.json 을 레포 `kr/data` 꼴로."""
    if (commit, key) in _DIRS:
        return _DIRS[(commit, key)]
    d = os.path.join(str(root), f'{commit}-{key}', 'kr', 'data')
    for sub, path in (('weekly', f'kr/data/weekly/{key}.json'), ('history', 'kr/data/history/kr_market.jsonl'),
                      ('', 'kr/data/kr_flows.json')):
        os.makedirs(os.path.join(d, sub), exist_ok=True)
        text = show(commit, path)
        if text is not None:
            with open(os.path.join(d, sub, os.path.basename(path)), 'w', encoding='utf-8') as fh:
                fh.write(text)
    _DIRS[(commit, key)] = d
    return d


def post(src, w):
    return show(PUB[w] if src == 'pub' else HEAD, f'kr/weekly/2026-W{w}.html')


def result(root, w, html=None, on=False, first=None, removed=(), src='pub'):
    key = f'2026-W{w}'
    d = datadir(root, PUB[w], key)            # 칸 값은 늘 그 주 발행 커밋 자료로(끝 날 잠정 수급이 그 커밋에만 있다)
    html = html if html is not None else post(src, w)
    end = KW.end_date(d, key)
    inp = U.Inputs('kr-weekly', end, d, REPO, key=key, fill_effective=end if on else None)
    return U.result(inp, html, first if first is not None else (html if on else None), removed)


def viols(res, kind):
    return [v for v in res['violations'] if v.startswith(kind)]


# ── 스위치 ──

def test_switch_is_off_and_named():
    assert S.fill_effective('kr-weekly') == S.KR_WEEKLY_FILL_EFFECTIVE == '2099-12-31'
    assert S.FILL_SWITCH['kr-weekly'] == 'KR_WEEKLY_FILL_EFFECTIVE'


# ── (1) 끈 판 동일성 — check_period 전체(옛 판 CLI 와 줄 단위로) ──

AGG_LINE = '집계 주간 등락이 원장과 다르다'
_VERDICTS = {}


def _check_period(script_src, html_path, agg_path, scorecard, recap):
    """check_period 를 CLI 그대로 — `script_src` 가 None 이면 지금 파일, 아니면 그 글(옛 커밋 판)을 같은 자리 이름으로."""
    argv = ['check_period.py', '--html', html_path, '--agg', agg_path, '--recap', recap, '--span', 'weekly',
            '--market', 'kr', '--research-frozen', html_path] + (['--scorecard', scorecard] if scorecard else [])
    if script_src is None:
        cmd = [sys.executable, os.path.join(SCRIPTS, 'check_period.py')] + argv[1:]
    else:
        boot = ('import sys; sys.argv = %r; src = sys.stdin.read(); '
                'g = {"__name__": "__main__", "__file__": %r}; exec(compile(src, %r, "exec"), g)'
                % (argv, os.path.join(SCRIPTS, 'check_period.py'), 'check_period.py'))
        cmd = [sys.executable, '-c', boot]
    p = subprocess.run(cmd, input=script_src, capture_output=True, text=True, cwd=REPO)
    lines = [ln.strip()[2:] for ln in p.stdout.splitlines() if ln.startswith('  - ')]
    return p.returncode, lines, p.stdout + p.stderr


_RECAPS = {}


def _recap(root, key, d):
    """그 주 KR 발행본 회수(`build_recap_source.py`, 지금 레포의 kr/posts) — 옛 판·새 판이 같은 회수를 받는다."""
    if key not in _RECAPS:
        agg = json.load(open(os.path.join(d, 'weekly', f'{key}.json'), encoding='utf-8'))
        out = os.path.join(str(root), f'recap-{key}.json')
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'build_recap_source.py'), '--posts-dir', 'kr/posts',
                            '--listing', 'kr/posts.json', '--start', agg['start_date'], '--end', agg['end_date'],
                            '--span', 'weekly', '--key', key, '--out', out], capture_output=True, text=True, cwd=REPO)
        assert r.returncode == 0, r.stdout + r.stderr
        _RECAPS[key] = out
    return _RECAPS[key]


@pytest.mark.parametrize('w', sorted(PUB))
@pytest.mark.parametrize('src', ['pub', 'head'])
def test_check_period_verdict_unchanged_except_the_index_check(w, src, root, tmp_path):
    key = f'2026-W{w}'
    commit = PUB[w] if src == 'pub' else HEAD
    d = datadir(root, commit, key)
    html = tmp_path / f'{key}.html'
    html.write_text(post(src, w), encoding='utf-8')
    recap = _recap(root, key, d)
    sc_t = show(commit, 'data/period_scorecard.json')
    sc = None
    if sc_t:
        sc = tmp_path / 'sc.json'
        sc.write_text(sc_t, encoding='utf-8')
    agg = os.path.join(d, 'weekly', f'{key}.json')
    old_code, old, old_out = _check_period(show(BASE, 'scripts/check_period.py'), str(html), agg, sc and str(sc),
                                           str(recap))
    new_code, new, new_out = _check_period(None, str(html), agg, sc and str(sc), str(recap))
    assert 'Traceback' not in old_out and 'Traceback' not in new_out, new_out
    _VERDICTS[(w, src)] = (old_code, len(old), new_code, len(new))
    added = [x for x in new if x.startswith(AGG_LINE)]
    assert [x for x in new if not x.startswith(AGG_LINE)] == old
    if (w, src) == (42, 'pub'):
        assert len(added) == 2 and new_code == 1
        assert any('KOSPI 집계 -11.2181 · 원장 재계산 -14.4565' in x for x in added)
        assert any('KOSDAQ 집계 -6.4073 · 원장 재계산 -10.9261' in x for x in added)
        assert all('python3 scripts/kr/period.py --refinalize 2026-W42' in x for x in added)
    else:
        assert added == [] and new_code == old_code


@pytest.mark.parametrize('w', sorted(PUB))
@pytest.mark.parametrize('src', ['pub', 'head'])
def test_clis_are_a_no_op_while_off(w, src, root, tmp_path):
    """STEP 5 배선이 오늘은 아무 일도 하지 않는다 — 채우기는 글을 바꾸지 않고 0, 숫자 출처는 보고만 하고 0.
    `--effective 2026-01-01` — 숫자 출처 검사의 옛 적용일(2026-11-23) 앞 주도 실제로 돌게."""
    key = f'2026-W{w}'
    d = datadir(root, PUB[w] if src == 'pub' else HEAD, key)
    html = post(src, w)
    p = tmp_path / f'{key}.html'
    p.write_text(html, encoding='utf-8')
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'fill_numbers.py'), '--market', 'kr-weekly', '--key', key,
                        '--html', str(p), '--repo', REPO, '--datadir', d, '--report', str(tmp_path / 'r.json')],
                       capture_output=True, text=True, cwd=REPO)
    assert r.returncode == 0, r.stderr
    assert p.read_text(encoding='utf-8') == html
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'check_number_sources.py'), '--market', 'kr-weekly',
                        '--key', key, '--html', str(p), '--repo', REPO, '--datadir', d, '--first', str(p),
                        '--removed', str(tmp_path / 'removed.json'), '--effective', '2026-01-01'],
                       capture_output=True, text=True, cwd=REPO)
    assert r.returncode == 0, r.stdout + r.stderr
    assert '위반:' not in r.stdout and 'number sources: 숫자' in r.stdout


def test_cli_needs_a_key_only():
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'check_number_sources.py'), '--market', 'kr-weekly',
                        '--date', '2026-11-27', '--html', 'x.html'], capture_output=True, text=True, cwd=REPO)
    assert r.returncode == 2 and '--key 만' in r.stderr


@pytest.mark.parametrize('w', sorted(PUB))
def test_classifier_holds_its_sums_both_modes(w, root):
    for on in (False, True):
        res = result(root, w, on=on)
        assert res['counts']['total'] == sum(res['counts'][k] for k in S.CLASSES)


# ── (2) 집계 검산·다시 마무리 ──

@pytest.mark.parametrize('w', sorted(PUB))
def test_index_check_catches_only_w42_at_its_publish_commit(w, root):
    import check_period as CP
    key = f'2026-W{w}'
    for commit in (PUB[w], HEAD):
        d = datadir(root, commit, key)
        path = os.path.join(d, 'weekly', f'{key}.json')
        got = CP.kr_index_check(json.load(open(path, encoding='utf-8')), path)
        if (w, commit) == (42, PUB[42]):
            assert [x.split(':')[1].split()[0] for x in got] == ['KOSDAQ', 'KOSPI']
        else:
            assert got == [], (w, commit)


def test_index_check_stops_without_a_ledger(tmp_path):
    import check_period as CP
    (tmp_path / 'weekly').mkdir()
    path = tmp_path / 'weekly' / '2026-W48.json'
    path.write_text(show(HEAD, 'kr/data/weekly/2026-W48.json'), encoding='utf-8')
    got = CP.kr_index_check(json.load(open(path, encoding='utf-8')), str(path))
    assert len(got) == 1 and '검산하지 못했다' in got[0]


def test_refinalize_rebuilds_w42_from_its_sessions_and_the_fixed_ledger(tmp_path):
    d = tmp_path / 'kr' / 'data'
    (d / 'weekly').mkdir(parents=True)
    (d / 'history').mkdir()
    (d / 'weekly' / '2026-W42.json').write_text(show(PUB[42], 'kr/data/weekly/2026-W42.json'), encoding='utf-8')
    (d / 'history' / 'kr_market.jsonl').write_text(show(HEAD, 'kr/data/history/kr_market.jsonl'), encoding='utf-8')
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'kr', 'period.py'), '--refinalize', '2026-W42',
                        '--datadir', str(d)], capture_output=True, text=True, cwd=REPO)
    assert r.returncode == 0, r.stdout + r.stderr
    assert 'KOSPI -14.4565%' in r.stdout and 'KOSDAQ -10.9261%' in r.stdout
    assert _old_tv_shape(json.loads((d / 'weekly' / '2026-W42.json').read_text(encoding='utf-8'))) == \
        json.loads(show(HEAD, 'kr/data/weekly/2026-W42.json'))


def _old_tv_shape(agg):
    """2026-12-05 부터 거래대금 행에 든 날 수(`sessions`·`full`·묶음이면 `bundle`)와 `top_value_days` 가 붙고 순서가 「모든 날 든 이름
    먼저」로 바뀌었다. 그 밖의 칸은 그대로여야 한다 — 새 칸을 걷고 옛 순서(금액 순)로 되돌려 옛 파일과 맞춘다."""
    out = dict(agg)
    out.pop('top_value_days', None)
    out['top_value'] = sorted(({'name': r['name'], 'value': r['value']} for r in agg['top_value']),
                              key=lambda r: -r['value'])
    return out


@pytest.mark.parametrize('w', sorted(PUB))
def test_refinalize_is_byte_identical_on_head_weeks(w, tmp_path):
    key = f'2026-W{w}'
    path = tmp_path / f'{key}.json'
    path.write_text(show(HEAD, f'kr/data/weekly/{key}.json'), encoding='utf-8')
    led = tmp_path / 'kr_market.jsonl'
    led.write_text(show(HEAD, 'kr/data/history/kr_market.jsonl'), encoding='utf-8')
    got = KP.refinalize(str(path), str(led))
    assert _old_tv_shape(got) == json.loads(show(HEAD, f'kr/data/weekly/{key}.json'))
    assert all(r['full'] == (r['sessions'] == got['sessions'] and not r.get('bundle')) for r in got['top_value'])


def test_refinalize_refuses_a_held_week(tmp_path):
    agg = json.loads(show(HEAD, 'kr/data/weekly/2026-W48.json'))
    agg['missing'] = agg.get('missing', []) + ['held: 발행된 날의 지수 누락 — 원자료 확인·글 정정 뒤 versions.py promote']
    path = tmp_path / 'w.json'
    path.write_text(json.dumps(agg), encoding='utf-8')
    led = tmp_path / 'l.jsonl'
    led.write_text(show(HEAD, 'kr/data/history/kr_market.jsonl'), encoding='utf-8')
    with pytest.raises(ValueError):
        KP.refinalize(str(path), str(led))


# ── 풀이기 ──

def test_resolver_paths_and_invalid_states(root):
    d = datadir(root, PUB[48], '2026-W48')
    b = KW.Book(d, '2026-W48')
    assert b.resolve('ka:indices.KOSPI.pct').value == 0.9388
    assert b.resolve('ka:indices.KOSDAQ.end').value == 708.99
    f = b.resolve('ka:flows.KOSPI.foreign')
    assert f.value == -13503 and f.scale == 1e8 and f.date == '2026-11-27' and f.status == 'current'
    assert b.resolve('ka:flows_sessions_by_market.KOSPI').value == 4
    assert b.resolve('ka:sessions').value == 5
    assert b.resolve('ks:flows.KOSPI.foreign@2026-11-24').value == 8130       # 다음 날 다시 받은 확정치(extra_flows)
    p = b.resolve('ks:flows.KOSPI.foreign@2026-11-27')                       # 끝 날 — 발행 커밋 kr_flows.json 당일 잠정
    assert p.note == '당일 잠정'
    rows = b.rows()
    i = next(k for k, r in enumerate(rows) if r['report_date'] == '2026-11-27')
    assert b.resolve('kl:KOSPI.close@2026-11-27').value == rows[i]['indices']['KOSPI']
    assert abs(b.resolve('kl:KOSPI.pct@2026-11-27').value
               - (rows[i]['indices']['KOSPI'] / rows[i - 1]['indices']['KOSPI'] - 1) * 100) < 1e-12
    with pytest.raises(Miss) as e:
        b.resolve('ks:flows.KOSPI.foreign@2026-11-30')
    assert e.value.kind == '칸 무효'                                          # 주 끝 뒤
    with pytest.raises(Miss) as e:
        b.resolve('wa:indices.KOSPI.pct')
    assert e.value.kind == '칸 없음'
    # W42 발행 커밋 — 집계 주간 등락이 원장과 달라 칸 무효, 끝값은 그대로 칸
    b42 = KW.Book(datadir(root, PUB[42], '2026-W42'), '2026-W42')
    with pytest.raises(Miss) as e:
        b42.resolve('ka:indices.KOSPI.pct')
    assert e.value.kind == '칸 무효' and '--refinalize 2026-W42' in e.value.msg
    assert b42.resolve('ka:indices.KOSPI.end').value == 5668.05
    # W39 — 가정용품 9/23 +162.28 이 평균에 들었다: 집계 업종 칸·그날 세션 칸 무효, 다른 업종은 칸
    b39 = KW.Book(datadir(root, PUB[39], '2026-W39'), '2026-W39')
    with pytest.raises(Miss) as e:
        b39.resolve('ka:industry.가정용품.pct')
    assert e.value.kind == '칸 무효'
    with pytest.raises(Miss) as e:
        b39.resolve('ks:industry.가정용품@2026-09-23')
    assert e.value.kind == '칸 무효'
    assert b39.resolve('ka:industry.반도체와반도체장비.pct').status == 'current'


def test_end_day_provisional_needs_the_publish_commit_flows(root):
    """HEAD 의 kr_flows.json 은 다음 주로 넘어가 있다 — W48 끝 날(11/27) 수급 칸은 풀 수 없다(칸 없음, 지어내지 않는다)."""
    d = datadir(root, HEAD, '2026-W48')
    with pytest.raises(Miss) as e:
        KW.Book(d, '2026-W48').resolve('ks:flows.KOSPI.foreign@2026-11-27')
    assert e.value.kind == '칸 없음'


def test_streak_reaching_unknown_days_is_not_a_slot(root):
    b = KW.Book(datadir(root, PUB[48], '2026-W48'), '2026-W48')
    with pytest.raises(Miss):
        b.resolve('dv:streak(ks:flows.KOSDAQ.foreign,sell,2026-11-23)')       # 12거래일 넘게 — 창 앞을 모른다


def test_index_streak_slot(root):
    b = KW.Book(datadir(root, PUB[42], '2026-W42'), '2026-W42')
    assert b.resolve('dv:streak(kl:KOSPI,down,2026-10-15)').value == 7         # W42 「7거래일 연속 하락을 멈췄고」
    assert b.resolve('dv:streak(kl:KOSPI,up,2026-10-16)').value == 1


# ── (3) K 전수표 ──
# (주, 자리, 쓴 수, 칸) — 자리 body·h1·title·meta(description·og:description). 칸은 그 문장이 말하는 연속(시장·주체·방향·날짜)
# 을 문장에서 읽어 정했다. 발행본·HEAD 가 같은 자리에 같은 꼴을 쓴다(HEAD 는 W44 만 3 으로 고쳤다 — 016b1f14).
_F = 'dv:streak(ks:flows.{},{},{})'
K_TABLE = [
    (43, 'body', 6, _F.format('KOSDAQ.foreign', 'sell', '2026-10-23')),       # 코스닥에서 외국인은 10월 23일까지 6거래일 연속
    (43, 'body', 3, _F.format('KOSPI.institution', 'sell', '2026-10-22')),    # 기관은 … 20일부터 22일까지 3거래일 연속 판
    (44, 'h1', 2, _F.format('KOSPI.foreign', 'buy', '2026-10-29')),           # 외국인 매수는 2거래일로 끝났다
    (44, 'body', 2, _F.format('KOSPI.foreign', 'buy', '2026-10-29')),         # 외국인 매수는 2거래일 이어졌다가
    (44, 'meta', 2, _F.format('KOSPI.foreign', 'buy', '2026-10-29')),         # description 「2거래일 외국인 매수」
    (44, 'meta', 2, _F.format('KOSPI.foreign', 'buy', '2026-10-29')),         # og:description
    (45, 'h1', 6, _F.format('KOSPI.foreign', 'sell', '2026-11-06')),
    (45, 'body', 6, _F.format('KOSPI.foreign', 'sell', '2026-11-06')),        # 10월 30일부터 6거래일 연속
    (45, 'body', 6, _F.format('KOSPI.foreign', 'sell', '2026-11-06')),        # 6거래일째 팔았고(당일 잠정 — 끝 날)
    (45, 'title', 6, _F.format('KOSPI.foreign', 'sell', '2026-11-06')),
    (45, 'meta', 6, _F.format('KOSPI.foreign', 'sell', '2026-11-06')),
    (45, 'meta', 6, _F.format('KOSPI.foreign', 'sell', '2026-11-06')),
    (46, 'h1', 3, _F.format('KOSPI.foreign', 'buy', '2026-11-12')),           # 매도는 3거래일 멈췄다가 = 3거래일 순매수
    (46, 'body', 7, _F.format('KOSPI.foreign', 'sell', '2026-11-09')),        # 월요일까지 7거래일 이어진 … 순매도
    (46, 'body', 3, _F.format('KOSPI.foreign', 'buy', '2026-11-12')),         # 그날부터 3거래일 연속 순매수
    (46, 'body', 7, _F.format('KOSPI.foreign', 'sell', '2026-11-09')),        # 11월 9일까지 7거래일 연속
    (46, 'body', 3, _F.format('KOSPI.foreign', 'buy', '2026-11-12')),         # 3거래일 연속 순매수했지만
    (46, 'body', 7, _F.format('KOSPI.foreign', 'sell', '2026-11-09')),        # 앞선 7거래일 순매도 12조원
    (46, 'body', 3, _F.format('KOSPI.foreign', 'buy', '2026-11-12')),         # 3거래일 순매수가 작다
    (46, 'body', 7, _F.format('KOSPI.foreign', 'sell', '2026-11-09')),        # (11월 9일) 7거래일째 팔았고
    (46, 'body', 5, _F.format('KOSDAQ.foreign', 'sell', '2026-11-11')),       # (11월 11일) 코스닥 외국인 5거래일째 파는
    (46, 'body', 4, _F.format('KOSDAQ.institution', 'buy', '2026-11-11')),    # 기관이 4거래일째 샀다
    (46, 'body', 3, _F.format('KOSPI.foreign', 'buy', '2026-11-12')),         # (11월 12일) 3거래일째 순매수
    (46, 'meta', 7, _F.format('KOSPI.foreign', 'sell', '2026-11-09')),
    (46, 'meta', 3, _F.format('KOSPI.foreign', 'buy', '2026-11-12')),
    (46, 'meta', 7, _F.format('KOSPI.foreign', 'sell', '2026-11-09')),
    (46, 'meta', 3, _F.format('KOSPI.foreign', 'buy', '2026-11-12')),
    (47, 'h1', 6, _F.format('KOSPI.foreign', 'sell', '2026-11-20')),
    (47, 'body', 6, _F.format('KOSPI.foreign', 'sell', '2026-11-20')),        # 11월 13일부터 6거래일 연속(끝 날 당일 잠정)
    (47, 'title', 6, _F.format('KOSPI.foreign', 'sell', '2026-11-20')),
    (47, 'meta', 6, _F.format('KOSPI.foreign', 'sell', '2026-11-20')),
    (47, 'meta', 6, _F.format('KOSPI.foreign', 'sell', '2026-11-20')),
    (48, 'body', 7, _F.format('KOSPI.foreign', 'sell', '2026-11-23')),        # (11월 24일 순매수해) 7거래일 연속 매도를 끝냈다
]


def _hits(root, src):
    out = []
    for w in sorted(PUB):
        out += [(w, h['where'], h['n']) for h in result(root, w, src=src)['weekly']['k']]
    return out


@pytest.mark.parametrize('src', ['pub', 'head'])
def test_k_table_is_every_hit(src, root):
    """K 꼴 전수 — 발행 커밋 33(본문 17 + h1 4 + 제목 2 + description 5 + og:description 5). 설계 실측 「34 = 본문 21 +
    머리 13」은 측정 스크립트(shape2)가 지수 주어 W42 「7거래일 연속 하락을 멈췄고」와 「다음 주에 볼 것」 W47 「7거래일째로
    이어지는지」(둘 다 설계가 빼는 것)를 넣고 W46 「앞선 7거래일 순매도」를 같은 문장의 「7거래일」로 접은 수다(34 − 2 + 1)."""
    want = [(w, where, n if not (src == 'head' and w == 44) else 3) for w, where, n, _ in K_TABLE]
    assert sorted(_hits(root, src)) == sorted(want)
    assert len(want) == 33
    assert sum(1 for x in want if x[1] in ('body', 'h1')) == 21


def test_k_table_slots_resolve_and_only_w44_publish_is_wrong(root):
    """칸 못 만드는 강제 0 — 모든 K 꼴이 그 주 자료로 풀리는 칸 하나에 묶이고, 칸 값이 쓴 수와 다른 것은 W44 발행본 넷뿐."""
    wrong = []
    for w, where, n, ref in K_TABLE:
        b = KW.Book(datadir(root, PUB[w], f'2026-W{w}'), f'2026-W{w}')
        v = int(b.resolve(ref).value)
        if v != n:
            wrong.append((w, where, n, v))
    assert wrong == [(44, 'h1', 2, 3), (44, 'body', 2, 3), (44, 'meta', 2, 3), (44, 'meta', 2, 3)]


@pytest.mark.parametrize('ref,value', [
    (_F.format('KOSDAQ.foreign', 'sell', '2026-10-23'), 6), (_F.format('KOSPI.foreign', 'buy', '2026-10-29'), 3),
    (_F.format('KOSPI.foreign', 'sell', '2026-11-06'), 6), (_F.format('KOSPI.foreign', 'sell', '2026-11-09'), 7),
    (_F.format('KOSPI.foreign', 'buy', '2026-11-12'), 3), (_F.format('KOSPI.foreign', 'sell', '2026-11-20'), 6),
    (_F.format('KOSPI.foreign', 'sell', '2026-11-23'), 7),
])
def test_streak_values_w43_to_w48(ref, value, root):
    d = ref.rsplit(',', 1)[1].rstrip(')')
    w = next(x for x in sorted(PUB) if KW.end_date(datadir(root, PUB[x], f'2026-W{x}'), f'2026-W{x}') >= d
             and KW.Book(datadir(root, PUB[x], f'2026-W{x}'), f'2026-W{x}').agg()['start_date'] <= d)
    b = KW.Book(datadir(root, PUB[w], f'2026-W{w}'), f'2026-W{w}')
    assert b.resolve(ref).value == value


def test_end_day_streaks_use_the_provisional_row(root):
    """W45 11/6·W47 11/20 은 끝 날이라 확정치가 세션 원장에 없다 — 발행 커밋 kr_flows.json 의 당일 잠정 행으로 센다."""
    for w, d in ((45, '2026-11-06'), (47, '2026-11-20')):
        b = KW.Book(datadir(root, PUB[w], f'2026-W{w}'), f'2026-W{w}')
        assert not (b.sessions()[d].get('flows') or {}).get('KOSPI')
        assert b.flow('KOSPI', 'foreign', d)[1] == '당일 잠정'


# ── 켠 판(시험만 켠다) ──

W44_BODY = '외국인 매수는 2거래일 이어졌다가'
W44_SLOT = '외국인 매수는 <span data-ref="dv:streak(ks:flows.KOSPI.foreign,buy,2026-10-29)">{}</span> 이어졌다가'


def test_k_catches_w44_publish_h1_body_and_description(root):
    res = result(root, 44, on=True)
    k = viols(res, '칸 없는 수급 연속 거래일')
    assert len(k) == 4
    assert any('(h1)' in v and '2거래일로 끝났다' in v for v in k)
    assert any(W44_BODY in v for v in k)
    assert sum(1 for v in k if '(제목·설명)' in v and '2거래일 외국인 매수' in v) == 2


def test_w44_slotted_body_with_the_wrong_value_is_a_mismatch(root):
    html = post('pub', 44).replace(W44_BODY, W44_SLOT.format('2거래일'), 1)
    res = result(root, 44, html=html, on=True)
    assert [v for v in viols(res, '자료와 다름') if '2거래일' in v]          # A — 칸 값 3
    assert not [v for v in viols(res, '칸 없는 수급 연속 거래일 ') if W44_BODY[:8] in v]


def test_w44_right_body_slot_still_blocks_the_wrong_head(root):
    html = post('pub', 44).replace(W44_BODY, W44_SLOT.format('3거래일'), 1)
    res = result(root, 44, html=html, on=True)
    assert not viols(res, '자료와 다름')
    k = viols(res, '칸 없는 수급 연속 거래일')
    assert len(k) == 3 and all('2거래일' in v for v in k)                   # h1 + 설명 둘 — 본문 칸은 3


def test_head_w44_with_its_body_slot_passes(root):
    html = post('head', 44).replace('외국인 매수는 3거래일 이어졌다가', W44_SLOT.format('3거래일'), 1)
    assert html != post('head', 44)
    res = result(root, 44, html=html, on=True)
    assert res['violations'] == []


def test_fill_writes_the_streak_value_back(root):
    from us import fill as FL
    html = post('pub', 44).replace(W44_BODY, W44_SLOT.format('2거래일'), 1)
    d = datadir(root, PUB[44], '2026-W44')
    new, rep = FL.fill(html, d, '2026-10-30', REPO, market='kr-weekly', key='2026-W44', ledger=[])
    assert rep['counts']['blocking'] == 1 and rep['problems'][0]['problem'] == '자료와 다름'
    assert rep['problems'][0]['filled'] == '3거래일'
    assert 'data-asof' not in new and 'data-note' not in new                # 연속 칸에는 기준일·잠정 표지가 없다


def test_fill_is_byte_identical_without_slots(root):
    from us import fill as FL
    html = post('pub', 46)
    new, rep = FL.fill(html, datadir(root, PUB[46], '2026-W46'), '2026-11-13', REPO, market='kr-weekly',
                       key='2026-W46', ledger=[])
    assert new == html and rep['counts']['slots'] == 0


def test_a_wrong_weekly_value_is_a_mismatch(root):
    html = post('head', 48)
    i = html.index('9.81%', html.index('</h1>'))
    wrong = html[:i] + '<span data-ref="ka:indices.KOSDAQ.pct">9.91%</span>' + html[i + 5:]
    res = result(root, 48, html=wrong, on=True)
    assert [v for v in viols(res, '자료와 다름') if '9.91%' in v]
    right = wrong.replace('>9.91%<', '>9.81%<')
    res = result(root, 48, html=right, on=True)
    assert not viols(res, '자료와 다름')


def test_first_draft_must_be_this_kr_week(root):
    html = post('pub', 46)
    other = html.replace('/kr/weekly/2026-W46.html', '/kr/weekly/2026-W45.html')
    res = result(root, 46, on=True, first=other)
    assert any(v.startswith('첫 판 확인 불가') for v in res['violations'])
    us = html.replace('/kr/weekly/2026-W46.html', '/weekly/2026-W46.html')
    res = result(root, 46, on=True, first=us)
    assert any(v.startswith('첫 판 확인 불가') for v in res['violations'])


def test_check_period_resolves_kr_slots(root):
    import check_period as CP
    from us import period_gate as PG
    html = post('head', 44).replace('외국인 매수는 3거래일 이어졌다가', W44_SLOT.format('3거래일'), 1)
    d = datadir(root, HEAD, '2026-W44')
    path = os.path.join(d, 'weekly', '2026-W44.json')
    agg = json.load(open(path, encoding='utf-8'))
    # HEAD 의 kr_flows.json 은 다음 주 판이라 10/29 는 세션 원장(확정치)으로 풀린다
    slots = CP.weekly_slots(html, agg, None, path, market='kr')
    assert slots == {'values': [3.0], 'errors': []}
    bad = html.replace('2026-10-29)', '2026-11-29)')
    slots = CP.weekly_slots(bad, agg, None, path, market='kr')
    assert slots['values'] == [] and '풀지 못했다' in slots['errors'][0]
    assert CP.weekly_slots(post('head', 44), agg, None, path, market='kr') is None
    from common.research_gate import frozen_summary_body
    recap = {'key': '2026-W44', 'posts': []}
    body = frozen_summary_body(bad, bad)
    assert [v for v in PG.check(body, agg, None, recap, 'weekly', slots=slots) if '풀지 못했다' in v]


# ── (5) 끈 판 = 켠 판 ──

@pytest.mark.parametrize('w', sorted(PUB))
@pytest.mark.parametrize('src', ['pub', 'head'])
def test_off_would_block_equals_on_blocks(w, src, root):
    off = result(root, w, src=src)
    assert not off.get('blocking') and not off.get('violations')
    on = result(root, w, on=True, src=src)
    assert on['weekly']['would_block'] == off['weekly']['would_block']
    assert [v for v in on['violations'] if v.startswith('칸 없는 수급 연속 거래일')] == off['weekly']['would_block']


def test_off_would_block_counts(root):
    pub = sum(len(result(root, w)['weekly']['would_block']) for w in PUB)
    head = sum(len(result(root, w, src='head')['weekly']['would_block']) for w in PUB)
    assert pub == head == 33                                                  # 칸이 아직 하나도 없다 — K 꼴 전부


# ── 빼는 것 ──

def test_index_subject_and_next_week_zone_are_not_k(root):
    k42 = result(root, 42)['weekly']['k']
    assert not [h for h in k42 if h['n'] == 7]                                # 코스피는 … 7거래일 연속 하락을 멈췄고
    k47 = result(root, 47)['weekly']['k']
    assert not [h for h in k47 if h['n'] == 7]                                # 다음 주에 볼 것 — 7거래일째로 이어지는지
    assert KR.k_hits('외국인은 4거래일 만에 5천억원 넘게 순매도했고') == []
    assert KR.k_hits('리포트는 외국인이 2거래일 동안 1조원 넘게 팔았고') == []


# ── 알림(막지 않는다) ──

def _warns(root, src, kind):
    return [(w, x) for w in sorted(PUB) for x in result(root, w, src=src)['weekly']['warnings'] if x.startswith(kind)]


def test_alerts_on_known_incidents(root):
    recv = _warns(root, 'pub', '받은 몫 절반 미만')
    assert [w for w, _ in recv] == [47] and '46%' in recv[0][1]                # W47 「나눠 받았다」(2de0b94a)
    assert _warns(root, 'head', '받은 몫 절반 미만') == []                    # 고친 문장 「받은 몫은 절반에 못 미쳤다」
    claims = _warns(root, 'pub', '집합 주장')
    assert any(w == 44 and '금융만' in x for w, x in claims)                  # W44 「금융만」
    assert any(w == 39 and '반도체(+2.79%)뿐' in x for w, x in claims)        # W39 「반도체(+2.79%)뿐」(726dc015)
    assert len(claims) == 9 and len(_warns(root, 'head', '집합 주장')) == 8
    out = _warns(root, 'pub', '세션 업종 이상값')
    assert out == [(39, out[0][1])] and '가정용품 +162.28%' in out[0][1]
    days = _warns(root, 'pub', '거래대금 상위 자료가 있는 날')
    assert [w for w, _ in days] == [37] and '3/5' in days[0][1]               # W37 「주간 거래대금」이 3일 합계(7a8ffb60)
    idx = _warns(root, 'pub', '지수 연속 거래일')
    assert [w for w, _ in idx] == [42]
    ko = _warns(root, 'pub', '수급 연속 거래일(한글 수사)')
    assert [w for w, _ in ko] == [41] and '나흘 연속' in ko[0][1]


def test_korean_numeral_streak_is_only_an_alert(root):
    html = post('pub', 48).replace('7거래일 연속 매도를 끝냈다', '일곱 거래일 연속 매도를 끝냈다', 1)
    assert html != post('pub', 48)
    for on in (False, True):
        res = result(root, 48, html=html, on=on)
        assert not res['weekly']['would_block']
    assert [x for x in res['weekly']['warnings'] if x.startswith('수급 연속 거래일(한글 수사)')]

"""숫자는 코드가 채운다 — US 뉴스·산업 글(2026-11-29, 3번째 보고서): 산업 세 섹션의 팩터 분해 칸·시세 표 대조·구역.

스위치(`numsrc.NEWS_FILL_EFFECTIVE`)를 끈 채 올린다. 끈 판에서는 팩터 분해 칸이 「칸 없음」, 시세 표가 「코드 블록(표식 없음)」
그대로다(11/23-27 네 편 재연에서 옛 코드와 결과 바이트가 같았다). 켠 판(시험은 `fill_effective` 로 켠다)에서만 칸·표를 대조한다.
"""
import json
import os
import subprocess
import sys

from common import numsrc as S
from us import number_sources as U

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(SCRIPTS)
D = '2026-11-27'

MD = {'report_date': D, 'complete': True, 'missing': [],
      'memory': {'Micron': {'last': 610.0, 'chg': 43.1, 'pct': 7.6012, 'date': D},
                 'Seagate': {'last': 500.0, 'chg': 36.6, 'pct': 7.8991, 'date': D}},
      'price_context': {'factor_decomposition': {'memory': {
          'excess_pct': -21.268, 'specific_pct': -2.871,
          'factors': {'semis': {'label_ko': '반도체', 'beta': 1.1, 'contribution': -17.519}}}}}}


def page(body):
    return (f'<html><head><link rel="canonical" href="https://fdo2a.github.io/news/{D}.html">'
            f'<title>제목</title></head><body data-register="da"><main>{body}</main></body></html>')


MEMORY = ('<section id="read-3"><h2>메모리/DRAM</h2><div class="card">'
          '<p>시게이트(<span data-ref="md:memory.Seagate.pct">+7.90%</span>)·마이크론'
          '(<span data-ref="md:memory.Micron.pct">+7.60%</span>)이 7%대로 뛰었다.</p>'
          '<div class="tbl-scroll"><table><thead><tr><th>종목</th><th>등락률</th></tr></thead><tbody>'
          '<tr><td data-label="종목">시게이트</td><td data-label="등락률" class="sc-up">+7.90%</td></tr>'
          '<tr><td data-label="종목">마이크론</td><td data-label="등락률" class="sc-up">{micron}</td></tr>'
          '</tbody></table></div>'
          '<p>묶음은 S&amp;P 500보다 <span data-ref="md:price_context.factor_decomposition.memory.excess_pct|abs">'
          '21.27%p</span> 뒤처졌고 반도체 축이 '
          '<span data-ref="md:price_context.factor_decomposition.memory.factors.semis.contribution">-17.52%p</span>,'
          ' 고유 몫은 <span data-ref="md:price_context.factor_decomposition.memory.specific_pct">-2.87%p</span>다.</p>'
          '</div></section>')
NEWS = ('<section id="read-1"><h2>오늘의 뉴스</h2><div class="card"><p>매출이 12% 늘었다.</p></div></section>')


def wd(tmp_path):
    d = tmp_path / 'w'
    d.mkdir()
    (d / 'market_data.json').write_text(json.dumps(MD), encoding='utf-8')
    return d


def run(tmp_path, micron='+7.60%', on=False):
    inp = U.Inputs('us-news', D, str(wd(tmp_path)), REPO, ledger=[], fill_effective=D if on else '2099-12-31')
    html = page(NEWS + MEMORY.replace('{micron}', micron))
    c, items = U.classify(inp, html)
    return inp, html, [(i.q.raw, i.cls, i.why) for i in items if i.where == 'body' and not i.q.code]


def test_switch_is_off_and_named():
    assert S.fill_effective('us-news') == S.NEWS_FILL_EFFECTIVE == '2099-12-31'


def test_off_keeps_todays_verdicts(tmp_path):
    inp, _, got = run(tmp_path)
    assert not inp.blocking
    assert ('21.27%p', 'unknown', '칸 없음') in got and ('-17.52%p', 'unknown', '칸 없음') in got
    assert ('+7.90%', 'unknown', '코드 블록(표식 없음)') in got      # 표 칸
    assert ('+7.60%', 'data', 'md:memory.Micron.pct') in got        # 본문 칸은 지금도 대조


def test_on_resolves_factor_slots_and_table_cells(tmp_path):
    inp, _, got = run(tmp_path, on=True)
    assert inp.blocking
    assert ('21.27%p', 'data', 'md:price_context.factor_decomposition.memory.excess_pct') in got
    assert ('-17.52%p', 'data', 'md:price_context.factor_decomposition.memory.factors.semis.contribution') in got
    assert ('-2.87%p', 'data', 'md:price_context.factor_decomposition.memory.specific_pct') in got
    assert got.count(('+7.90%', 'data', 'md:memory.Seagate.pct')) == 2          # 본문 칸 + 표 칸
    assert got.count(('+7.60%', 'data', 'md:memory.Micron.pct')) == 2


def test_on_a_wrong_table_value_and_an_untagged_figure_block_publishing(tmp_path):
    inp, html, _ = run(tmp_path, micron='+7.70%', on=True)
    res = U.result(inp, html, html)
    v = res['violations']
    assert any(x.startswith('자료와 다름 [메모리/DRAM] +7.70%') for x in v)
    assert any(x.startswith('표식 없음 [메모리/DRAM] 7%') for x in v)          # 11/27 메모리 문단의 그 「7%」 꼴
    assert not any('[오늘의 뉴스]' in x for x in v)                             # warn 구역은 막지 않는다


def test_unknown_names_and_columns_stay_code_blocks(tmp_path):
    inp = U.Inputs('us-news', D, str(wd(tmp_path)), REPO, ledger=[], fill_effective=D)
    body = MEMORY.replace('{micron}', '+7.60%').replace('>마이크론</td>', '>모르는회사</td>')
    got = [(i.q.raw, i.cls, i.why) for i in U.classify(inp, page(body))[1] if i.where == 'body' and not i.q.code]
    assert ('+7.60%', 'unknown', '코드 블록(표식 없음)') in got


def test_fill_numbers_accepts_us_news_and_waits_for_the_switch(tmp_path):
    h = tmp_path / 'p.html'
    h.write_text(page(MEMORY.replace('{micron}', '+7.60%')), encoding='utf-8')
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'fill_numbers.py'), '--market', 'us-news', '--date', D,
                        '--html', str(h), '--datadir', str(wd(tmp_path)), '--repo', REPO],
                       capture_output=True, text=True)
    assert r.returncode == 0 and '적용일(2099-12-31) 전' in r.stdout


def test_fill_resolves_factor_slots_and_hands_back_a_wrong_one(tmp_path):
    from us import fill as FL
    body = MEMORY.replace('{micron}', '+7.60%').replace('>-2.87%p<', '>-2.80%p<')
    new, rep = FL.fill(page(body), str(wd(tmp_path)), D, REPO, ledger=[], market='us-news')
    refs = {p['ref'].split('|')[0] for p in rep['problems'] if p.get('blocking')}
    assert refs == {'md:price_context.factor_decomposition.memory.specific_pct'}       # 쓴 값 ≠ 칸 값 — 작성자에게
    assert rep['counts']['filled'] >= 4                                                # 팩터 두 칸·시세 두 칸


# 스위치를 끈 판 = 발행 때 판정(2026-11-29). 발행 커밋 자료로 다시 돌려 실제 발행 기록(verification/us-news)과 맞댄다.
# 텔레그램 목록은 작업 공간 파일이라 레포에 없다 — 「목록 없음」(텔레그램 몫)만 빼고 본다.
import pytest  # noqa: E402

PUBLISHED = {'2026-11-23': 'b85c694f73994c3b5a6627f296b44c489fa4173c',
             '2026-11-25': '532755185002267a577e1a1cf002690a1ba4106b',
             '2026-11-27': '00cc6a42d16a97e21a78a2c34294dfeb2e36a055'}


@pytest.mark.parametrize('day', sorted(PUBLISHED))
def test_off_switch_reproduces_the_published_record(day, tmp_path):
    c = PUBLISHED[day]
    rec_p = os.path.join(REPO, 'verification', 'us-news', f'{day}.json')
    arch = subprocess.run(['git', '-C', REPO, 'archive', c, 'data', f'news/{day}.html'], capture_output=True)
    if arch.returncode != 0 or not os.path.exists(rec_p):
        pytest.skip('발행 커밋·기록 없음(얕은 클론)')
    subprocess.run(['tar', '-x', '-C', str(tmp_path)], input=arch.stdout, check=True)
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'check_number_sources.py'), '--market', 'us-news',
                        '--date', day, '--html', str(tmp_path / 'news' / f'{day}.html'), '--datadir',
                        str(tmp_path / 'data'), '--repo', REPO, '--json'], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)['sources']
    rec = [g for g in json.load(open(rec_p, encoding='utf-8'))['gates'] if g['name'] == 'check_number_sources'][0]
    want = rec['sources']
    for k in ('article', 'data', 'excluded', 'total'):
        assert got['counts'][k] == want['counts'][k], k
    assert {k: v for k, v in got['unknown_by'].items() if k != '목록 없음'} == want['unknown_by']

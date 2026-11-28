"""숫자는 코드가 채운다 — KR 마감브리프 1차(2026-11-28): KR 칸 풀이기·채우기·막는 검사·수집 도장.

실제 사고를 그대로 재현한 시험(발행 커밋 자료를 fixtures/codefill 에 옮겼다):
- 22d906e2 — 11/18 「12개 섹터 가운데 9개가 올랐고」. 그날 `kr_sector.html` 1D 열은 12개 중 8개가 양수.
- 54a862a2 — 11/16 글의 아시아 이웃 지수가 11/13 값(행별 `asia_peers.dates`).
- 11/26(발행 커밋 851cc7fa) — `kr_session` partial(ES·NQ 창 미완결), 기준금리는 월값(2026-10), 수급은 당일 잠정.
  수급 문장의 「1조645억원」「1조8,193억원」「1조3,449억원」(억 부분 쉼표가 섞인 꼴).
설계: docs/superpowers/specs/2026-11-20-number-sources.md §16
"""
import json
import os
import re
import shutil

import pytest

from common import collect_status as C
from common import numsrc as S
from kr import facts as KF
from kr import sectors as SEC
from us import fill as FL
from us import number_sources as U

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(SCRIPTS)
FIX = os.path.join(HERE, 'fixtures', 'codefill')
WRITER = os.path.join(REPO, '.claude', 'agents', 'kr-report-writer.md')
ON = '2026-11-01'          # 막는 판을 켠 날(시험용 — 운영 값은 numsrc.KR_FILL_EFFECTIVE, 지금 꺼져 있다)
D26 = '2026-11-26'


def page(body, date, title='제목'):
    return (f'<html><head><link rel="canonical" href="https://fdo2a.github.io/kr/posts/{date}.html">'
            f'<title>{title}</title></head><body data-register="da"><main>{body}</main></body></html>')


def sec(title, inner):
    return f'<section><div class="card"><h2>{title}</h2>{inner}</div></section>'


def parse_sector_html(html):
    """`kr_sector.html` 막대 → [{name, ret{기간: 값}}] (수집기가 막대를 그린 값 — 둘째 자리 반올림)."""
    rows = {}
    for col in re.finditer(r'<div class="spf-col"><h4>(\w+)</h4>(.*?)</div>(?=<div class="spf-col">|</div>$)', html, re.S):
        h = col.group(1)
        for m in re.finditer(r'<span class="spf-name">([^<]+)</span>.*?<span class="spf-val"[^>]*>([+-]\d+\.\d+)%</span>',
                             col.group(2), re.S):
            rows.setdefault(m.group(1), {})[h] = float(m.group(2))
    return [{'name': n, 'ret': r} for n, r in rows.items()]


def _sha(path):
    import hashlib
    with open(path, 'rb') as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def stamped(tmp_path, fixture='kr1126'):
    """고정 자료를 작업 폴더로 옮기고, 도장이 생기기 전 날의 자료에 지금 수집기가 찍는 도장을 단다 —
    목록형 셋(kr_industry·kr_stock_moves·kr_technical)은 곁 기록(해시 포함), 섹터 막대는 kr_sector.json."""
    import collect_kr_data as CK
    d = tmp_path / fixture
    shutil.copytree(os.path.join(FIX, fixture), d)
    md = json.loads((d / 'kr_market_data.json').read_text(encoding='utf-8'))
    rd = md['report_date']
    if (d / 'kr_sector.html').exists():
        rows = parse_sector_html((d / 'kr_sector.html').read_text(encoding='utf-8'))
        (d / 'kr_sector.json').write_text(json.dumps(SEC.sector_json(rd, rows), ensure_ascii=False), encoding='utf-8')
    for rel, col in (('kr_industry.json', lambda x: CK.list_collect(rd, 'Naver 업종 등락·폭', x, None)),
                     ('kr_stock_moves.json', lambda x: CK.list_collect(rd, 'Naver + yfinance', x, None)),
                     ('kr_technical.json', lambda x: CK.technical_collect(rd, x))):
        p = d / rel
        if not p.exists():
            continue
        e = C.record_sidecar(str(d), rel, col(json.loads(p.read_text(encoding='utf-8'))))
        book = C.load_status(str(d))
        book['files'][rel] = dict(e, sha256=_sha(p), bytes=p.stat().st_size)
        C.write_status(str(d), book)
    return d, rd


def fill(d, date, body):
    return FL.fill(page(body, date), str(d), date, REPO, ledger=[], market='kr')


def result(d, date, html, first='same', removed=(), correction=False, on=True):
    inp = U.Inputs('kr', date, str(d), REPO, ledger=[], fill_effective=ON if on else None)
    return U.result(inp, html, html if first == 'same' else first, list(removed), correction=correction)


def kinds(res):
    return sorted(v.split(' [')[0] for v in res.get('violations') or [])


# ── 수집 도장 ──

def test_collector_stamps_for_list_files():
    import collect_kr_data as CK
    assert CK.list_collect(D26, 's', [{'name': 'a'}], None)['status'] == 'ok'
    assert CK.list_collect(D26, 's', [], None)['status'] == 'failed'
    assert CK.list_collect(D26, 's', [{'name': 'a'}], 'HTTPError: 500')['status'] == 'failed'
    tech = {n: {'as_of': D26} for n, _ in CK.TECH_SPECS}
    assert CK.technical_collect(D26, tech)['status'] == 'ok'
    tech['코스닥'] = {'as_of': '2026-11-25'}
    tech['삼성전자'] = {'error': 'boom'}
    got = CK.technical_collect(D26, tech)
    assert got['status'] == 'partial' and got['missing'] == ['stale:코스닥:2026-11-25', '삼성전자']


def test_sector_json_marks_a_missing_sector():
    rows = [{'name': n, 'ret': {'1D': 1.0}} for n in list(SEC.SECTOR_ETFS)[:-1]]
    got = SEC.sector_json(D26, rows)
    assert got['collect']['status'] == 'partial' and got['collect']['missing'] == [list(SEC.SECTOR_ETFS)[-1]]
    full = SEC.sector_json(D26, rows + [{'name': list(SEC.SECTOR_ETFS)[-1], 'ret': {'1D': -1.0, '1W': None}}])
    assert full['collect']['status'] == 'ok' and full['sectors'][list(SEC.SECTOR_ETFS)[-1]] == {'1D': -1.0}
    assert SEC.sector_json(D26, [], 'boom')['collect']['status'] == 'failed'


def test_list_slots_need_the_stamp(tmp_path):
    """도장이 없던 날(11/26 원본 — collect_in none)의 목록형 칸은 무효, 도장을 달면 풀린다. 해시가 다르면 다시 무효."""
    raw = KF.Book(os.path.join(FIX, 'kr1126'), D26)
    assert raw.resolve('kn:[반도체와반도체장비].change_pct').status == 'invalid'
    d, _ = stamped(tmp_path)
    b = KF.Book(str(d), D26)
    assert b.resolve('kn:[반도체와반도체장비].change_pct').value == 1.57
    assert b.resolve('kq:[SK하이닉스].change_pct').value == 2.23
    assert b.resolve('kte:코스피.ichimoku.tenkan').status == 'current'
    p = d / 'kr_industry.json'
    p.write_text(p.read_text(encoding='utf-8').replace('1.57', '1.58'), encoding='utf-8')
    assert KF.Book(str(d), D26).resolve('kn:[반도체와반도체장비].change_pct').status == 'invalid'


# ── ① 22d906e2 — 센 값 ──

def _d1118(tmp_path):
    d = tmp_path / 'kr1118'
    shutil.copytree(os.path.join(FIX, 'kr1118'), d)
    rows = parse_sector_html((d / 'kr_sector.html').read_text(encoding='utf-8'))
    (d / 'kr_sector.json').write_text(json.dumps(SEC.sector_json('2026-11-18', rows), ensure_ascii=False),
                                      encoding='utf-8')
    return d


def test_22d906e2_sector_count_is_eight(tmp_path):
    d = _d1118(tmp_path)
    b = KF.Book(str(d), '2026-11-18')
    assert b.resolve('dv:count(ksec:sectors)').value == 12
    assert b.resolve('dv:count(ksec:1D,>0)').value == 8
    assert b.resolve('dv:count(ksec:sectors,1D,>0)').value == 8          # 긴 꼴과 같다
    body = sec('업종·섹터 멀티기간 수익률',
               '<p><span data-ref="dv:count(ksec:sectors)">12개</span> 섹터 가운데 '
               '<span data-ref="dv:count(ksec:1D,>0)">9개</span>가 올랐고, 로봇이 가장 많이 올랐다.</p>')
    new, rep = fill(d, '2026-11-18', body)
    (p,) = rep['problems']
    assert (p['problem'], p['written'], p['filled'], p['blocking']) == ('자료와 다름', '9개', '8개', True)
    assert '>9개<' in new                               # 되돌린 칸은 덮지 않는다
    fixed, rep2 = fill(d, '2026-11-18', body.replace('>9개<', '>8개<'))
    assert rep2['problems'] == [] and rep2['counts']['filled'] == 2


# ── ② 54a862a2 — 묵은 행의 기준일 ──

def test_54a862a2_stale_asia_row_gets_its_date(tmp_path):
    d = tmp_path / 'kr1116'
    shutil.copytree(os.path.join(FIX, 'kr1116'), d)
    ks = json.loads((d / 'kr_session.json').read_text(encoding='utf-8'))
    # 11/16 판은 수집 도장(2026-11-17 도입) 전이다 — 지금 수집기가 같은 자료에 찍는 도장을 단다
    ks['collect'] = C.build('ok', '2026-11-16', 'yfinance + data/market_data.json', empty='has_data')
    (d / 'kr_session.json').write_text(json.dumps(ks, ensure_ascii=False), encoding='utf-8')
    new, rep = fill(d, '2026-11-16', sec('오늘의 장', '<p>닛케이는 <span data-ref="ks:asia_peers.rows.닛케이">0.53%</span> '
                                                     '올랐다.</p>'))
    assert rep['problems'] == []
    assert '0.53%</span><span data-asof="2026-11-13">(11월 13일 기준)</span> 올랐다' in new
    again, _ = FL.fill(new, str(d), '2026-11-16', REPO, ledger=[], market='kr')
    assert again == new                                  # 두 번 돌려도 같다


# ── ③ 11/26 — 무효 칸·월값·당일 잠정 ──

def test_1126_es_future_slot_is_invalid():
    new, rep = fill(os.path.join(FIX, 'kr1126'), D26, sec('오늘의 장', '<p>S&amp;P 500 선물은 '
                                                         '<span data-ref="ks:us_futures_during_kr.ES.pct">0.27%</span> '
                                                         '올랐다.</p>'))
    (p,) = rep['problems']
    assert p['problem'] == '칸 무효' and p['blocking'] and 'ES' in p['why']


def test_1126_policy_rate_is_month_stamped():
    body = sec('환율·금리', '<p>기준금리는 <span data-ref="ke:series[한국은행 기준금리].value">3.00%</span>였다.</p>')
    new, rep = fill(os.path.join(FIX, 'kr1126'), D26, body)
    assert rep['problems'] == []
    assert '3.00%</span><span data-asof="2026-10">(10월 기준)</span>였다' in new
    res = result(os.path.join(FIX, 'kr1126'), D26, new)
    assert not any('기준일 없음' in v for v in res['violations'])
    bare = result(os.path.join(FIX, 'kr1126'), D26, page(body, D26))
    assert '기준일 없음' in kinds(bare)


FLOWS_P = ('<p>외국인은 코스피를 <span data-ref="kf:KOSPI[2026-11-26].foreign|abs">973억원</span> 순매도했고, 기관은 '
           '<span data-ref="kf:KOSPI[2026-11-26].institution">7,542억원</span>을 순매수했다.</p>'
           '<p>코스닥에서는 개인이 <span data-ref="kf:KOSDAQ[2026-11-26].individual|abs">1,399억원</span>을 팔았다.</p>')


def test_1126_provisional_note_once_per_paragraph_and_idempotent():
    new, rep = fill(os.path.join(FIX, 'kr1126'), D26, sec('수급', FLOWS_P))
    assert rep['problems'] == [] and rep['counts']['note_stamped'] == 2
    span = FL.note_span('당일 잠정')
    assert new.count(span) == 2
    assert '973억원</span>' + span + ' 순매도했고' in new
    assert '7,542억원</span>을' in new                    # 같은 문단 둘째 칸에는 찍지 않는다
    assert '1,399억원</span>' + span + '을' in new
    again, rep2 = FL.fill(new, os.path.join(FIX, 'kr1126'), D26, REPO, ledger=[], market='kr')
    assert again == new and rep2['counts']['note_stamped'] == 2
    # 작성자가 손으로 쓴 「(당일 잠정)」은 코드가 맡는다 — 겹쳐 찍지 않는다
    hand = FLOWS_P.replace('973억원</span>', '973억원</span>(당일 잠정)')
    once, _ = fill(os.path.join(FIX, 'kr1126'), D26, sec('수급', hand))
    assert once.count('(당일 잠정)') == 2
    # 최종 검사 — 표지가 있으면 통과, 지우면 「당일 잠정 표지 없음」
    assert not any('표지 없음' in v for v in result(os.path.join(FIX, 'kr1126'), D26, new)['violations'])
    stripped = new.replace(span, '')
    got = kinds(result(os.path.join(FIX, 'kr1126'), D26, stripped))
    assert got.count('당일 잠정 표지 없음') == 3


def test_previous_day_flow_is_dated_not_provisional():
    body = sec('수급', '<p>전날 외국인은 <span data-ref="kf:KOSPI[2026-11-25].foreign|abs">1조8,193억원</span>을 '
                     '팔았다.</p>')
    new, rep = fill(os.path.join(FIX, 'kr1126'), D26, body)
    assert rep['problems'] == [] and rep['counts']['note_stamped'] == 0
    assert '1조8,193억원</span><span data-asof="2026-11-25">(11월 25일 기준)</span>을' in new


# ── ④ 11/26 수급 문장 — 조·억 섞인 금액이 바이트 그대로 ──

PUBLISHED_FLOWS = ('외국인은 코스피를 973억원 순매도했다(전일 1조8,193억원 순매도, 당일 잠정). 기관은 7,542억원을 순매수해'
                   '(전일 39억원 순매수) 전날보다 매수를 크게 늘렸고, 개인은 1조645억원을 순매도해(전일 1조3,449억원 순매수) '
                   '하루 만에 파는 쪽으로 돌아섰다.')
SLOTTED_FLOWS = ('<p>외국인은 코스피를 <span data-ref="kf:KOSPI[2026-11-26].foreign|abs">973억원</span> 순매도했다(전일 '
                 '<span data-ref="kf:KOSPI[2026-11-25].foreign|abs">1조8,193억원</span> 순매도). 기관은 '
                 '<span data-ref="kf:KOSPI[2026-11-26].institution">7,542억원</span>을 순매수해(전일 '
                 '<span data-ref="kf:KOSPI[2026-11-25].institution">39억원</span> 순매수) 전날보다 매수를 크게 늘렸고, 개인은 '
                 '<span data-ref="kf:KOSPI[2026-11-26].individual|abs">1조645억원</span>을 순매도해(전일 '
                 '<span data-ref="kf:KOSPI[2026-11-25].individual">1조3,449억원</span> 순매수) 하루 만에 파는 쪽으로 '
                 '돌아섰다.</p>')


def test_1126_flows_sentence_fills_byte_identical():
    with open(os.path.join(FIX, 'kr1126', 'published_post.txt'), encoding='utf-8') as fh:
        assert PUBLISHED_FLOWS in fh.read()           # 발행본 문장 그대로
    new, rep = fill(os.path.join(FIX, 'kr1126'), D26, sec('수급', SLOTTED_FLOWS))
    assert rep['problems'] == [] and rep['counts']['slots'] == 6
    assert all(s['filled'] == s['written'] for s in rep['slots'])          # 숫자 글자는 한 자도 바뀌지 않는다
    assert {s['written'] for s in rep['slots']} >= {'1조645억원', '1조8,193억원', '1조3,449억원'}
    # 코드 표지를 걷어낸 숫자 목록이 발행본 문장의 숫자 목록과 같다
    text = re.sub(r'<[^>]+>', '', re.sub(r'<span data-(?:asof|note)="[^"]*">[^<]*</span>', '', new))
    nums = lambda s: re.findall(r'\d[\d,]*(?:조\d[\d,]*)?억원', s)       # noqa: E731
    assert nums(text) == nums(PUBLISHED_FLOWS)
    assert new.count(FL.note_span('당일 잠정')) == 1
    res = result(os.path.join(FIX, 'kr1126'), D26, new, first=page(sec('수급', SLOTTED_FLOWS), D26))
    assert res['violations'] == [] and res['counts']['data'] == 6


def test_jo_eok_mismatch_bounces():
    body = sec('수급', '<p>개인은 <span data-ref="kf:KOSPI[2026-11-26].individual|abs">1조654억원</span>을 팔았다.</p>')
    _, rep = fill(os.path.join(FIX, 'kr1126'), D26, body)
    (p,) = rep['problems']
    assert p['problem'] == '자료와 다름' and p['filled'] == '1조645억원'
    assert '자료와 다름' in kinds(result(os.path.join(FIX, 'kr1126'), D26, page(body, D26)))


# ── ⑤ 스위치 ──

def _cli_files(tmp_path, body):
    h = tmp_path / 'kr_brief.html'
    h.write_text(page(body, D26), encoding='utf-8')
    return h


def test_switch_off_is_a_no_op(tmp_path, capsys):
    import check_number_sources as CNS
    import fill_numbers as FN
    assert S.fill_effective('kr') == S.KR_FILL_EFFECTIVE > '2026-12-31'            # 꺼져 있다
    body = sec('오늘의 장', '<p>코스피는 <span data-ref="km:indices.KOSPI.change_pct">0.30%</span> 올랐다. 0.29%.</p>')
    h = _cli_files(tmp_path, body)
    before = h.read_text(encoding='utf-8')
    data = os.path.join(FIX, 'kr1126')
    assert FN.main(['--market', 'kr', '--date', D26, '--html', str(h), '--datadir', data, '--repo', REPO,
                    '--report', str(tmp_path / 'r.json')]) == 0
    assert h.read_text(encoding='utf-8') == before and not (tmp_path / 'r.json').exists()
    capsys.readouterr()
    assert CNS.main(['--market', 'kr', '--date', D26, '--html', str(h), '--datadir', data, '--repo', REPO,
                     '--json']) == 0
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out['violations'] == [] and 'blocking' not in out['sources']
    # 켜면(시험용 숨은 인자) — 칸 값과 다른 숫자·칸 없는 숫자·첫 판 없음이 위반
    assert CNS.main(['--market', 'kr', '--date', D26, '--html', str(h), '--datadir', data, '--repo', REPO,
                     '--fill-effective', ON, '--json']) == 1
    v = json.loads(capsys.readouterr().out.strip().splitlines()[-1])['violations']
    assert sorted(x.split(' [')[0].split(' — ')[0] for x in v) == ['자료와 다름', '첫 판 확인 불가', '표식 없음']
    # 무인 정정 재검사에는 첫 판이 없다 — 그 위반만 빠진다
    assert CNS.main(['--market', 'kr', '--date', D26, '--html', str(h), '--datadir', data, '--repo', REPO,
                     '--fill-effective', ON, '--correction', '--json']) == 1
    v = json.loads(capsys.readouterr().out.strip().splitlines()[-1])['violations']
    assert sorted(x.split(' [')[0] for x in v) == ['자료와 다름', '표식 없음']
    # 켠 판의 채우기 — 칸 값으로 되돌림 목록을 낸다(exit 1)
    assert FN.main(['--market', 'kr', '--date', D26, '--html', str(h), '--datadir', data, '--repo', REPO,
                    '--report', str(tmp_path / 'r.json'), '--effective', ON]) == 1
    assert json.loads((tmp_path / 'r.json').read_text(encoding='utf-8'))['problems'][0]['filled'] == '0.29%'


def test_removed_list_comes_from_the_workspace(tmp_path, capsys):
    import check_number_sources as CNS
    data = os.path.join(FIX, 'kr1126')
    first = tmp_path / 'numsrc_first.html'
    first.write_text(page(sec('전략 코멘트', '<p>코스피는 0.29% 올랐다.</p>'), D26), encoding='utf-8')
    h = _cli_files(tmp_path, sec('전략 코멘트', '<p>코스피는 올랐다.</p>'))
    args = ['--market', 'kr', '--date', D26, '--html', str(h), '--datadir', data, '--repo', REPO,
            '--fill-effective', ON, '--first', str(first), '--json']
    assert CNS.main(args) == 1
    assert '적지 않은 삭제' in capsys.readouterr().out
    rm = tmp_path / 'removed.json'
    rm.write_text(json.dumps([{'number': '0.29%', 'sentence': '코스피는 0.29% 올랐다.', 'reason': '출처 없음'}],
                             ensure_ascii=False), encoding='utf-8')
    assert CNS.main(args + ['--removed', str(rm)]) == 0


def test_first_draft_of_another_market_is_not_accepted(tmp_path):
    body = sec('전략 코멘트', '<p>올랐다.</p>')
    us_first = page(body, D26).replace('/kr/posts/', '/posts/')
    res = result(os.path.join(FIX, 'kr1126'), D26, page(body, D26), first=us_first)
    assert any(v.startswith('첫 판 확인 불가') for v in res['violations'])


# ── 실제 11/26 발행본(칸이 아직 없는 글) ──

def test_published_1126_post_runs_clean_both_ways(tmp_path):
    with open(os.path.join(FIX, 'kr1126', 'published_post.txt'), encoding='utf-8') as fh:
        html = fh.read()
    d, _ = stamped(tmp_path)
    off = result(str(d), D26, html, on=False)
    assert 'violations' not in off and off['counts']['table'] > 150          # 표 네 개는 표 대조(T)
    on = result(str(d), D26, html)
    got = set(kinds(on))
    # 칸이 없는 글 — 「표식 없음」 꼴만 나오고, 거짓 「자료와 다름」·「칸 무효」는 없다
    assert got <= {'표식 없음', '코드 블록(표식 없음)'}, got
    # 붙여 넣은 섹터 막대는 그날 파일 그대로라 생성 블록(표 대조)
    assert on['zones']['업종·섹터']['total'] - on['zones']['업종·섹터']['unknown'] > 60


# ── 작성 지시문 예시 칸이 실제 자료로 풀린다 ──

def test_writer_examples_resolve(tmp_path):
    with open(WRITER, encoding='utf-8') as fh:
        doc = fh.read()
    refs = sorted(set(r for r in re.findall(r'data-ref="([^"]+)"', doc) if not r.startswith('별칭:')))
    assert len(refs) >= 15
    d, _ = stamped(tmp_path)
    b = KF.Book(str(d), D26)
    bad = {}
    for r in refs:
        name = r.split('|')[0]
        try:
            f = b.resolve(name)
        except KF.Miss as e:
            bad[r] = e.msg
            continue
        if f.status == 'invalid' and 'ES' not in name and 'NQ' not in name:
            bad[r] = f.why
    assert bad == {}
    # 예시 문장(data-ref 를 단 span 전체)도 모양 규칙대로 채워진다
    spans = [x for x in re.findall(r'(<span data-ref="[^"]+">[^<]+</span>)', doc) if '"별칭:' not in x]
    assert len(spans) >= 15
    body = sec('전략 코멘트', ''.join(f'<p>{s} 이다.</p>' for s in spans if 'ES' not in s and 'NQ' not in s))
    _, rep = fill(d, D26, body)
    assert rep['problems'] == [], rep['problems']


# ── 작성자 문턱·게이트 인자 ──

def test_set_threshold_only_in_kr_condition_places():
    """KR 의 조건 자리는 무효화 문단(`data-lede="invalidation"`)·열린 가설 표의 행(`data-hypothesis`)이다 — 그 밖은 선언 무효."""
    inv = sec('전략 코멘트', '<p data-lede="invalidation">코스피가 <span data-nx="set">4,600</span>을 밑돌면 판단을 거둔다.</p>')
    hyp = sec('시장 판단과 복기', '<div class="tbl-scroll"><table><tbody><tr data-hypothesis="kr-x"><td>3년물이 '
                              '<span data-nx="set">3.72%</span>를 넘으면</td></tr></tbody></table></div>')
    tech = sec('기술적 분석 &amp; 트레이딩 전략', '<p>코스피가 <span data-nx="set">4,957</span>을 넘겨 마감하면 매수.</p>')
    res = result(os.path.join(FIX, 'kr1126'), D26, page(inv + hyp + tech, D26))
    assert res['declared_set'] == ['4,600', '3.72%']
    assert [v.split(' — ')[0] for v in res['violations']] == ['선언 무효 [기술적 분석] 4,957']


def test_kr_gate_argv_takes_the_workspace_removed_list():
    """`config/prepub_gates.json` kr 의 숫자 출처 검사 — 첫 판·removed.json 은 run_gates 의 --first-html·--workspace 에서."""
    from verification import record as R
    cfg = json.load(open(os.path.join(REPO, 'config', 'prepub_gates.json'), encoding='utf-8'))
    (spec,) = [g for g in cfg['markets']['kr']['gates'] if g['name'] == 'check_number_sources']
    assert spec['required'] and spec['inputs'] == [] and spec['result'] == 'sources'
    ctx = {'html': '/w/kr_brief.html', 'datadir': '/r/kr/data', 'repo': '/r', 'date': D26, 'tg': '/w/tg.json',
           'cycle': 'c', 'first_html': '/w/numsrc_first.html', 'workspace': '/w'}
    argv, missing = R._argv(spec, ctx)
    assert missing == []
    assert argv[argv.index('--market') + 1] == 'kr' and argv[argv.index('--datadir') + 1] == '/r/kr/data'
    assert argv[argv.index('--first') + 1] == '/w/numsrc_first.html'
    assert argv[argv.index('--removed') + 1] == '/w/removed.json'
    argv, missing = R._argv(spec, dict(ctx, workspace=None, first_html=None))
    assert missing == [] and '--removed' not in argv and '--first' not in argv          # 없으면 그 플래그째 뺀다

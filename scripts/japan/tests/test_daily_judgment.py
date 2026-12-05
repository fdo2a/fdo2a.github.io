"""일본 일간 「시장 판단 및 전략」과 연구 원장 jp (2026-12-04).

설계: plans/2026-12-04-일간-시장판단-전략-합치기.md 「일본 일간」 절(레포 밖). 실제 12/03 발행본·발행 스냅샷(B 날)에
comment 절을 새 꼴로 바꿔 넣고, 적용일을 12/01 로 당겨(monkeypatch) 새 계약으로 검사한다. 옛 글·옛 세션은 그대로다.
"""
import json
import os
import re
import shutil

import pytest

import build_japan_daily as BJ
import check_japan_daily as CJ
from build_japan_daily import load_telegram, news_path, snapshot_path
from japan import daily_gate as G
from japan import daily_render as R
from japan.tests import test_daily_v2_gate as V
from japan.tests.test_daily_facts import S as VS
from scripts.common import research_ledger as L
from us import readability as RD

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
S = '2026-12-03'
OLD_OPEN = '<section id="read-1" class="card" data-section="comment"><h2>전략 코멘트</h2>'
CYC = 'jp-2026-12-03-cycle'
HYP = ('<h3>판단 점검</h3>'
       '<p data-hypothesis="jp-2026-12-03-yen-exporters">엔 약세가 수출주를 받친다는 판단은 이날 밤 재무장관 회담 뒤로 '
       '판정을 미룬다. 엔이 되돌려지는데 수출주가 버티면 이 판단은 약해진다.</p>'
       '<p data-hypothesis="jp-2026-12-02-ai-breadth">AI 주력주에만 쏠린 상승이 넓어질지는 11월 27일 종가 위에서 '
       '마감하는 날이 이어지는지로 본다. 판정은 12월 10일까지 보류한다.</p>')


@pytest.fixture
def new_contract(monkeypatch):
    monkeypatch.setattr(R.J, 'REQUIRED_FROM', '2026-12-01')


def _real():
    with open(snapshot_path(ROOT, S), encoding='utf-8') as fh:
        snap = json.load(fh)
    with open(os.path.join(ROOT, 'japan', 'daily', f'{S}.html'), encoding='utf-8') as fh:
        html = fh.read()
    with open(news_path(ROOT, S), encoding='utf-8') as fh:
        news = json.load(fh)
    tg, _ = load_telegram(ROOT, S)
    return html, snap, news, tg


def _new_page(html, hyp=HYP, title='시장 판단 및 전략', cycle=CYC):
    assert html.count(OLD_OPEN) == 1
    attr = f' data-research-cycle="{cycle}"' if cycle else ''
    html = html.replace(OLD_OPEN, f'<section id="read-1" class="card" data-section="comment"{attr}><h2>{title}</h2>')
    start = html.index('data-section="comment"')
    end = html.index('</section>', start)
    return RD.enhance_html(html[:end] + hyp + html[end:])


def _ledger(tmp_path, root=None):
    """실제 원장 꼴의 jp 기록 셋 — 12/02 가설, 12/03 가설, 12/03 cycle(12/02 가설은 unresolved)."""
    root = root or tmp_path / 'research' / 'jp'
    src = tmp_path / 'snap.json'
    shutil.copyfile(snapshot_path(ROOT, S), src)

    def hyp(hid, day, cutoff, start, deadline):
        return dict(id=hid, type='hypothesis', market='jp', report_date=day, data_cutoff=cutoff,
                    sources=[dict(id='snap', path=str(src), provenance='japan/data/daily snapshot',
                                  published_at=cutoff, observed_at=cutoff)],
                    stage='insight', title='시험 가설', question='q', expectation=dict(kind='unknown', description='없음'),
                    observation='o', our_view='v', difference='d', mechanism='m', alternative='a', support='s',
                    invalidation='i', test_start_at=start, deadline=deadline, execution_status='watch')
    L.append_record(root, hyp('jp-2026-12-02-ai-breadth', '2026-12-02', '2026-12-02T07:30:00+00:00',
                              '2026-12-03T06:00:00+00:00', '2026-12-10T06:30:00+00:00'), now='2026-12-02T09:00:00+00:00')
    L.append_record(root, hyp('jp-2026-12-03-yen-exporters', S, '2026-12-03T07:30:00+00:00',
                              '2026-12-04T06:00:00+00:00', '2026-12-05T06:30:00+00:00'), now='2026-12-03T09:00:00+00:00')
    L.append_record(root, dict(id=CYC, type='cycle', market='jp', report_date=S, data_cutoff='2026-12-03T07:30:00+00:00',
                               sources=[], central_questions=['엔과 수출주가 같이 가나'],
                               candidate_ids=['jp-2026-12-03-yen-exporters'], reviewed_ids=[],
                               unresolved=[{'hypothesis_id': 'jp-2026-12-02-ai-breadth', 'reason': '판정 기한 전'}]),
                    now='2026-12-03T09:10:00+00:00')
    return root


def _check(html, snap, news, tg, research):
    return G.check(html, snap, S, filename=f'{S}.html', news=news, tg=tg, pairs=[], research=research)


# ── 날짜 분기 ──────────────────────────────────────────────────────────────

def test_titles_switch_on_the_required_date():
    assert R.titles('2026-12-04')['comment'] == '전략 코멘트' and R.titles('2026-12-04') is R.TITLES
    assert R.titles('2026-12-07')['comment'] == '시장 판단 및 전략'
    assert {k: v for k, v in R.titles('2026-12-07').items() if k != 'comment'} == \
        {k: v for k, v in R.TITLES.items() if k != 'comment'}


def test_old_published_post_is_untouched_by_the_new_contract():
    html, snap, news, tg = _real()
    assert R.judgment_layout(html, S) == 'old'
    assert _check(html, snap, news, tg, None) == []


# ── 게이트: 실제 12/03 글을 새 꼴로 ─────────────────────────────────────────

def test_new_comment_passes_every_daily_check(tmp_path, new_contract):
    html, snap, news, tg = _real()
    page = _new_page(html)
    research = {'records': L.read_records(_ledger(tmp_path))}
    assert _check(page, snap, news, tg, research) == []


def test_required_session_with_the_old_title_is_blocked(new_contract):
    html, snap, news, tg = _real()
    v = _check(html, snap, news, tg, None)
    assert any('「시장 판단 및 전략」 섹션이 없다' in x for x in v)


def test_missing_and_foreign_hypotheses_are_blocked(tmp_path, new_contract):
    html, snap, news, tg = _real()
    research = {'records': L.read_records(_ledger(tmp_path))}
    one = HYP.split('<p data-hypothesis="jp-2026-12-02')[0]
    assert any('omits hypotheses: jp-2026-12-02-ai-breadth' in x for x in _check(_new_page(html, one), snap, news, tg, research))
    extra = HYP + '<p data-hypothesis="jp-other">다른 판단은 다음 주에 본다.</p>'
    assert any('outside the cycle' in x for x in _check(_new_page(html, extra), snap, news, tg, research))


def test_hypothesis_outside_comment_is_blocked(tmp_path, new_contract):
    html, snap, news, tg = _real()
    page = _new_page(html)
    research = {'records': L.read_records(_ledger(tmp_path))}
    assert _check(page, snap, news, tg, research) == []
    m = re.search(r'(<section\b[^>]*data-section="today"[^>]*>.*?)<p>', page, re.S)
    page = page[:m.end() - 3] + '<p data-hypothesis="jp-x">' + page[m.end():]
    assert any('comment 절 밖' in x for x in _check(page, snap, news, tg, research))


def test_no_ledger_or_no_cycle_mark_is_a_violation(tmp_path, new_contract):
    html, snap, news, tg = _real()
    assert any('연구 원장을 읽지 못해' in x for x in _check(_new_page(html), snap, news, tg, None))
    assert any('원장이 깨졌다' in x for x in _check(_new_page(html), snap, news, tg, {'error': '원장이 깨졌다'}))
    research = {'records': L.read_records(_ledger(tmp_path))}
    assert any('data-research-cycle' in x for x in _check(_new_page(html, cycle=None), snap, news, tg, research))


def test_stale_cycle_is_blocked(tmp_path, new_contract):
    html, snap, news, tg = _real()
    root = _ledger(tmp_path)
    L.append_record(root, dict(id='jp-2026-12-03-cycle-2', type='cycle', market='jp', report_date=S,
                               data_cutoff='2026-12-03T07:30:00+00:00', sources=[], central_questions=['다시'],
                               candidate_ids=['jp-2026-12-03-yen-exporters'], reviewed_ids=[],
                               unresolved=[{'hypothesis_id': 'jp-2026-12-02-ai-breadth', 'reason': 'x'}]),
                    now='2026-12-03T09:20:00+00:00')
    assert any('stale' in x for x in _check(_new_page(html), snap, news, tg, {'records': L.read_records(root)}))


@pytest.mark.parametrize('sentence', [
    '콜금리가 1.227% 에 머무는 동안 이 판단은 유지된다.',                 # 핵심 값을 data-ref 없이 — 지금처럼 막힌다
    '2년 국채 금리는 5거래일 동안 12.2bp 올랐다.',                       # B 날 기간 변화 — 지금처럼 막힌다
])
def test_numbers_in_hypothesis_paragraphs_get_the_same_gates(tmp_path, new_contract, sentence):
    html, snap, news, tg = _real()
    hyp = HYP.replace('판정은 12월 10일까지 보류한다.', sentence)
    research = {'records': L.read_records(_ledger(tmp_path))}
    v = _check(_new_page(html, hyp), snap, news, tg, research)
    assert v and not any('연구 원장' in x for x in v)


# ── 조립 ──────────────────────────────────────────────────────────────────

def test_assemble_marks_comment_with_the_cycle_and_keeps_old_bytes():
    d = V.v2()
    b = V.body()
    plain = R.assemble(b, {'title': '제목', 'summary': '요약'}, d)
    marked = R.assemble(b, {'title': '제목', 'summary': '요약'}, d, cycle='jp-x-cycle')
    assert plain == R.assemble(b, {'title': '제목', 'summary': '요약'}, d, cycle=None)
    assert marked == plain.replace('data-section="comment">', 'data-section="comment" data-research-cycle="jp-x-cycle">', 1)
    assert R.section_tag_re('comment').fullmatch('<section id="read-1" class="card" data-section="comment" '
                                                 'data-research-cycle="jp-x-cycle">')
    with pytest.raises(ValueError):
        R.assemble(b, {'title': '제목', 'summary': '요약'}, d, cycle='x" onload="y')


def test_writer_cannot_write_the_cycle_mark_itself():
    b = V.body().replace('data-section="comment">', 'data-section="comment" data-research-cycle="jp-x">', 1)
    assert any('절 여는 태그' in e for e in R.validate_body(b, R.SECTIONS, schema=2))


def _build_root(tmp_path):
    d = tmp_path / 'root'
    (d / 'japan' / 'data' / 'daily' / 'candidate').mkdir(parents=True)
    snap = dict(V.v2(), complete=True, jgb_recollect=False)
    (d / 'japan' / 'data' / 'daily' / 'candidate' / f'{VS}.json').write_text(json.dumps(snap, ensure_ascii=False))
    (d / 'japan' / 'data' / 'news' / 'daily').mkdir(parents=True)
    (d / 'japan' / 'data' / 'news' / 'daily' / f'{VS}.json').write_text(json.dumps(V.NEWS, ensure_ascii=False))
    (tmp_path / 'body.html').write_text(V.body({'comment': V.PROSE['comment']}).replace(
        '<h2>전략 코멘트</h2>', '<h2>시장 판단 및 전략</h2>'), encoding='utf-8')
    (tmp_path / 'meta.json').write_text('{"title": "제목", "summary": "요약"}')
    return d


def _assemble(tmp_path, d):
    return BJ.main(['assemble', '--session', VS, '--root', str(d), '--body', str(tmp_path / 'body.html'),
                    '--meta', str(tmp_path / 'meta.json'), '--out', str(tmp_path / 'out.html')])


def test_build_assemble_needs_the_session_cycle(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(R.J, 'REQUIRED_FROM', VS)
    d = _build_root(tmp_path)
    assert _assemble(tmp_path, d) == 1
    assert f'세션 {VS} 의 cycle 이 없다' in capsys.readouterr().out
    L.append_record(BJ.research_root(d), dict(
        id=f'jp-{VS}-cycle', type='cycle', market='jp', report_date=VS, data_cutoff=f'{VS}T07:30:00+00:00',
        sources=[], central_questions=['첫 세션'], candidate_ids=[], reviewed_ids=[], unresolved=[],
        no_candidate_reason='첫 세션 — 직전 판단 없음(bootstrap)'), now=f'{VS}T09:00:00+00:00')
    assert _assemble(tmp_path, d) == 0
    out = (tmp_path / 'out.html').read_text(encoding='utf-8')
    assert f'data-section="comment" data-research-cycle="jp-{VS}-cycle">' in out


def test_build_assemble_old_session_ignores_the_ledger(tmp_path):
    d = _build_root(tmp_path)
    (tmp_path / 'body.html').write_text(V.body(), encoding='utf-8')
    assert _assemble(tmp_path, d) == 0
    assert 'data-research-cycle' not in (tmp_path / 'out.html').read_text(encoding='utf-8')


def test_diag_names_the_new_title_only_from_the_required_date(tmp_path, capsys, monkeypatch):
    d = _build_root(tmp_path)
    BJ.main(['diag', '--session', VS, '--root', str(d)])
    assert '판단 절' not in capsys.readouterr().out
    monkeypatch.setattr(R.J, 'REQUIRED_FROM', VS)
    BJ.main(['diag', '--session', VS, '--root', str(d)])
    assert '「시장 판단 및 전략」' in capsys.readouterr().out


# ── 발행 뒤 재검사: 발행 기록의 원장 해시 앞머리까지만 ────────────────────────────

def test_recheck_reads_the_ledger_only_up_to_the_published_hash(tmp_path):
    root = tmp_path
    rr = _ledger(tmp_path, BJ.research_root(root))
    import hashlib
    sha = hashlib.sha256((rr / 'ledger.jsonl').read_bytes()).hexdigest()
    L.append_record(rr, dict(id='jp-2026-12-04-cycle', type='cycle', market='jp', report_date='2026-12-04',
                             data_cutoff='2026-12-04T07:30:00+00:00', sources=[], central_questions=['다음 날'],
                             candidate_ids=[], reviewed_ids=[], no_candidate_reason='없음',
                             unresolved=[{'hypothesis_id': 'jp-2026-12-02-ai-breadth', 'reason': 'x'},
                                         {'hypothesis_id': 'jp-2026-12-03-yen-exporters', 'reason': 'x'}]),
                    now='2026-12-04T09:00:00+00:00')
    assert CJ.load_research(str(root), S)['records'][-1]['id'] == 'jp-2026-12-04-cycle'     # 발행 전: 전체
    runs = root / 'japan' / 'data' / 'daily' / 'runs'
    runs.mkdir(parents=True)
    (runs / f'{S}.json').write_text(json.dumps({'research_sha256': sha}))
    assert CJ.load_research(str(root), S)['records'][-1]['id'] == CYC
    (runs / f'{S}.json').write_text(json.dumps({'html_sha256': 'x'}))
    assert 'research_sha256 이 없다' in CJ.load_research(str(root), S)['error']


def test_post_publish_recheck_from_a_later_correction_commit(tmp_path, new_contract, capsys):
    """발행 커밋 뒤 정정 커밋에 다음 세션 기록이 붙어도, 근거 꺼내기(`_period_evidence`·`snapshot`)와 재검사는
    발행 기록의 원장 해시 앞머리로 통과한다. evidence(확장자 없음)도 검토자 스냅샷에 들어간다."""
    import collections
    import hashlib
    import subprocess

    import review_gate
    from review import kinds

    html, snap, news, tg = _real()
    repo = tmp_path / 'repo'
    rr = _ledger(tmp_path, repo / 'research' / 'jp')
    (rr / '.lock').unlink()
    sha = hashlib.sha256((rr / 'ledger.jsonl').read_bytes()).hexdigest()
    files = {f'japan/daily/{S}.html': _new_page(html), f'japan/data/news/daily/{S}.json': json.dumps(news),
             f'japan/data/daily/runs/{S}.json': json.dumps({'research_sha256': sha})}
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding='utf-8')
    shutil.copyfile(snapshot_path(ROOT, S), repo / f'japan/data/daily/{S}.json')
    pin = f'japan/data/telegram/published/{S}.json'
    if os.path.exists(os.path.join(ROOT, pin)):
        (repo / pin).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(os.path.join(ROOT, pin), repo / pin)

    def git(*a):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *a], cwd=repo,
                              check=True, capture_output=True, text=True)
    git('init', '-q')
    git('add', '-A')
    git('commit', '-qm', f'Add JP daily [{S}]')
    L.append_record(rr, dict(id='jp-2026-12-04-cycle', type='cycle', market='jp', report_date='2026-12-04',
                             data_cutoff='2026-12-04T07:30:00+00:00', sources=[], central_questions=['다음 날'],
                             candidate_ids=[], reviewed_ids=[], no_candidate_reason='없음',
                             unresolved=[{'hypothesis_id': 'jp-2026-12-02-ai-breadth', 'reason': 'x'},
                                         {'hypothesis_id': 'jp-2026-12-03-yen-exporters', 'reason': 'x'}]),
                    now='2026-12-04T09:00:00+00:00')
    (rr / '.lock').unlink()
    git('add', '-A')
    git('commit', '-qm', 'Add JP daily [2026-12-04]')
    item = collections.namedtuple('Item', 'section path')('japan/daily', f'japan/daily/{S}.html')
    have = review_gate._period_evidence(str(repo), 'HEAD', item)
    assert 'research/jp' in have and f'japan/data/daily/runs/{S}.json' in have
    ev = tmp_path / 'ev'
    ev.mkdir()
    assert review_gate.snapshot(str(repo), 'HEAD', (item.path, *have), str(ev))        # 검토자 스냅샷(필터 있음)
    assert list((ev / 'research' / 'jp' / 'evidence').iterdir())
    research = CJ.load_research(str(ev), S)
    assert [r['id'] for r in research['records']][-1] == CYC
    assert _check((ev / item.path).read_text(encoding='utf-8'), snap, news, tg, research) == []
    # 발행 기록이 없다고 보면(원장 전체) 뒤 세션 cycle 때문에 stale 로 막힌다 — 앞머리 읽기가 필요한 까닭
    full = {'records': L.read_records(ev / 'research' / 'jp')}
    assert any('stale' in x for x in _check(_new_page(html), snap, news, tg, full))
    assert kinds.optional_evidence('japan/daily', S)[1:] == ('research/jp', f'japan/data/daily/runs/{S}.json')

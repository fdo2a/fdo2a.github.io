"""연구 원장의 일본 시장 `jp` (2026-12-04, 일본 일간 「시장 판단 및 전략」).

us·kr 와 같은 원장 계약 그대로 — 시간대는 Asia/Tokyo, 늦은 글 cycle(`late-cycle`)은 일본에 없다(보충 발행 없음).
발행 뒤 재검사는 발행 기록의 `research_sha256` 과 해시가 같은 앞머리까지만 읽는다(`read_records_prefix`).
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.common import research_ledger as m

SCRIPTS = Path(__file__).resolve().parents[2]
NOW = '2026-12-07T09:00:00+00:00'          # 도쿄 18:00 — 그날 세션 기록


def hyp(tmp_path, **kw):
    src = tmp_path / 'src.txt'
    src.write_text('JGB 2Y close and yen at 16:30 JST', encoding='utf-8')
    p = dict(id='jp-h1', type='hypothesis', market='jp', report_date='2026-12-07',
             data_cutoff='2026-12-07T07:30:00+00:00',
             sources=[dict(id='s1', path=str(src), provenance='collector snapshot',
                           published_at='2026-12-07T07:00:00+00:00', observed_at='2026-12-07T07:30:00+00:00')],
             stage='insight', title='엔 약세와 수출주', question='엔 약세가 수출주를 받치나',
             expectation=dict(kind='unknown', description='측정한 기대 없음'),
             observation='엔이 약했고 수출주가 올랐다', our_view='엔이 주가를 받쳤다', difference='측정 안 됨',
             mechanism='환산 이익', alternative='AI 주력주 되돌림', support='다음 세션 엔과 수출주가 같이 가면',
             invalidation='엔이 약한데 수출주가 빠지면', test_start_at='2026-12-08T06:00:00+00:00',
             deadline='2026-12-10T06:30:00+00:00', execution_status='watch')
    p.update(kw)
    return p


def cycle(**kw):
    c = dict(id='jp-2026-12-07-cycle', type='cycle', market='jp', report_date='2026-12-07',
             data_cutoff='2026-12-07T07:30:00+00:00', sources=[], central_questions=['엔과 수출주가 같이 가나'],
             candidate_ids=['jp-h1'], reviewed_ids=[], unresolved=[])
    c.update(kw)
    return c


def test_jp_records_append_and_validate(tmp_path):
    root = tmp_path / 'jp'
    m.append_record(root, hyp(tmp_path), now=NOW)
    m.append_record(root, cycle(), now=NOW)
    assert [r['market'] for r in m.read_records(root)] == ['jp', 'jp']


def test_jp_report_date_uses_tokyo_calendar(tmp_path):
    # 2026-12-06 16:00 UTC = 도쿄 12월 7일 01:00 — 뉴욕·서울 기준이 아니라 도쿄 날짜로 본다
    m.append_record(tmp_path / 'a', hyp(tmp_path, data_cutoff='2026-12-06T15:30:00+00:00',
                                        sources=[dict(hyp(tmp_path)['sources'][0],
                                                      published_at='2026-12-06T15:00:00+00:00',
                                                      observed_at='2026-12-06T15:10:00+00:00')]),
                    now='2026-12-06T16:00:00+00:00')
    with pytest.raises(ValueError, match='Future report date'):
        m.append_record(tmp_path / 'b', hyp(tmp_path, data_cutoff='2026-12-06T13:30:00+00:00',
                                            sources=[dict(hyp(tmp_path)['sources'][0],
                                                          published_at='2026-12-06T13:00:00+00:00',
                                                          observed_at='2026-12-06T13:10:00+00:00')]),
                        now='2026-12-06T14:00:00+00:00')          # 도쿄 23:00 — 아직 12월 6일


def test_jp_review_cannot_cite_us_hypothesis(tmp_path):
    root = tmp_path / 'mixed'
    m.append_record(root, hyp(tmp_path, market='us', id='us-h1'), now=NOW)
    r = {k: hyp(tmp_path)[k] for k in ('market', 'report_date', 'data_cutoff', 'sources')}
    r.update(id='jp-r1', type='review', hypothesis_id='us-h1', direction='undecidable', mechanism='undecidable',
             status='open', rationale='x', performance={'status': 'unavailable', 'reason': 'x'})
    with pytest.raises(ValueError, match='cross-market'):
        m.append_record(root, r, now=NOW)


def test_late_cycle_refuses_japan():
    with pytest.raises(ValueError, match='일본'):
        m.late_cycle([], 'jp', '2026-12-07')


def test_cli_accepts_jp_except_late_cycle(tmp_path):
    cli = [sys.executable, str(SCRIPTS / 'research_ledger.py')]
    r = subprocess.run(cli + ['template', '--kind', 'cycle', '--market', 'jp'], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)['market'] == 'jp'
    r = subprocess.run(cli + ['late-cycle', '--root', str(tmp_path), '--market', 'jp', '--date', '2026-12-07'],
                       capture_output=True, text=True)
    assert r.returncode == 2 and 'invalid choice' in r.stderr
    r = subprocess.run([sys.executable, str(SCRIPTS / 'check_research.py'), 'check', '--root', str(tmp_path),
                        '--market', 'jp', '--span', 'daily', '--html', str(tmp_path / 'none.html'),
                        '--date', '2026-12-07', '--cycle', 'x'], capture_output=True, text=True)
    assert 'invalid choice' not in r.stderr


def test_prefix_reads_only_up_to_the_published_hash(tmp_path):
    root = tmp_path / 'jp'
    m.append_record(root, hyp(tmp_path), now=NOW)
    m.append_record(root, cycle(), now=NOW)
    published = hashlib.sha256((root / 'ledger.jsonl').read_bytes()).hexdigest()
    # 뒤 세션 기록이 붙은 원장(정정 커밋에서 꺼낸 것)
    m.append_record(root, cycle(id='jp-2026-12-08-cycle', report_date='2026-12-08', candidate_ids=[],
                                no_candidate_reason='새 가설 없음',
                                unresolved=[{'hypothesis_id': 'jp-h1', 'reason': '판정 기한 전'}]),
                    now='2026-12-08T09:00:00+00:00')
    assert [r['id'] for r in m.read_records(root)][-1] == 'jp-2026-12-08-cycle'
    assert [r['id'] for r in m.read_records_prefix(root, published)] == ['jp-h1', 'jp-2026-12-07-cycle']


def test_prefix_without_a_matching_boundary_is_an_error(tmp_path):
    root = tmp_path / 'jp'
    m.append_record(root, hyp(tmp_path), now=NOW)
    with pytest.raises(ValueError, match='앞머리'):
        m.read_records_prefix(root, '0' * 64)
    with pytest.raises(ValueError, match='앞머리'):
        m.read_records_prefix(tmp_path / 'absent', '0' * 64)


def test_us_kr_zones_unchanged():
    assert m.ZONES['us'] == 'America/New_York' and m.ZONES['kr'] == 'Asia/Seoul' and m.ZONES['jp'] == 'Asia/Tokyo'

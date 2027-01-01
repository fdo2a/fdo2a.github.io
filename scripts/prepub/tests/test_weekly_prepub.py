"""주간 3종(`us-weekly`·`kr-weekly`·`jp-weekly`) 발행 전 검토(2026-12-03, 주간 설계 v1.4 + 「받아」 — 로컬
`../plans/attachments/2026-11-17-prepub-all/weekly_prepub_design_v1.md`).

막을 것: 검토기가 작성자가 읽은 것과 다른 자료와 맞대는 길(작업 공간 판을 싣는다, head 칸은 HEAD 와 같아야 한다),
STEP 5 가 다시 만든 KR 집계가 「HEAD 와 다르다」로 서는 길((가)), 작성자가 쓴 진단의 `next_events` 가 근거로 실리는 길((나)),
날짜 칸이 금요일이 아닌 길(기록·요청 ID·글 경로가 어긋난다).
"""
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

import prepub_review as cli
from prepub import bundle

WD, KEY, PK = '2026-11-27', '2026-W48', '2026-W47'


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def write(repo, files):
    for rel, text in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')


def commit(repo):
    git(repo, 'add', '-A')
    git(repo, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '-m', 'x')


AGG = json.dumps({'start_date': '2026-11-23', 'end_date': '2026-11-27', 'indices': {}})


def us_repo(tmp_path, prev=True):
    """HEAD = 발행 커밋 직전의 꼴 — 집계·원장·일간 글은 있고, 이 런이 만드는 넷은 작업 공간에만 있다."""
    r = tmp_path / 'repo'
    r.mkdir()
    git(tmp_path, 'init', '-q', str(r))
    head = {f'data/weekly/{KEY}.json': AGG, 'data/history/market.jsonl': '{"date": "2026-11-27"}\n',
            'data/history/macro.jsonl': '{}\n', 'data/history/releases.jsonl': '{}\n',
            'posts/2026-11-23.html': '<p>월</p>', 'posts/2026-11-24.html': '<p>화</p>',
            'posts/2026-11-25.html': '<p>수</p>'}
    if prev:
        head[f'data/weekly/{PK}.json'] = '{"start_date": "2026-11-16"}'
    write(r, head)
    commit(r)
    write(r, {'recap_us.json': '{"week": "W48"}',
              f'data/weekly_ext/{KEY}.insight.json': json.dumps(
                  {'positioning': [{'lev_net_chg': -1200}], 'next_week': [{'name': 'CPI'}],
                   'next_events': [{'name': '작성자가 더한 일정'}]}, ensure_ascii=False, indent=1),
              'data/period_scorecard.json': '{"rollup": {}}', 'data/history/period_scorecard.jsonl': '{}\n'})
    return r


def kr_repo(tmp_path):
    r = tmp_path / 'repo'
    r.mkdir()
    git(tmp_path, 'init', '-q', str(r))
    write(r, {f'kr/data/weekly/{KEY}.json': AGG, 'kr/data/history/kr_market.jsonl': '{}\n',
              'data/history/macro.jsonl': '{}\n', 'kr/data/kr_flows.json': '{"latest_date": "2026-11-27"}',
              **{f'kr/posts/2026-11-2{d}.html': f'<p>{d}</p>' for d in range(3, 8)}})
    commit(r)
    write(r, {'recap_kr.json': '{}', 'data/period_scorecard.json': '{"rollup": {}}'})
    return r


def draft(tmp_path, body='<p>S&amp;P 500이 올랐다.</p>'):
    p = tmp_path / 'draft.html'
    p.write_text(f'<html><body>{body}</body></html>', encoding='utf-8')
    return p


def build(tmp_path, repo, section, date=WD):
    man = bundle.build(str(repo), section, date, draft(tmp_path), tmp_path / 'b')
    return man, (tmp_path / 'b/prompt.txt').read_text(encoding='utf-8')


def shipped(tmp_path, man):
    return {rel: (tmp_path / 'b' / name).read_bytes() for name, rel in man['evidence']}


def test_the_weekly_sections_titles_and_request_ids():
    for sec, title in (('us-weekly', 'US weekly'), ('kr-weekly', 'KR weekly'), ('jp-weekly', 'JP weekly')):
        assert sec in cli.SECTIONS and cli.HOLD_TITLE[sec] == title
        rid = bundle.request_id(sec, WD)
        assert rid.startswith(f'{sec}-{WD}-') and cli.RID_RE.fullmatch(rid)
    assert bundle.post_path('us-weekly', WD) == f'weekly/{KEY}.html'
    assert bundle.post_path('kr-weekly', WD) == f'kr/weekly/{KEY}.html'
    assert bundle.post_path('jp-weekly', WD) == f'japan/posts/{KEY}.html'


def test_a_us_weekly_bundle_ships_the_workspace_files_and_the_week_daily_posts(tmp_path):
    repo = us_repo(tmp_path)
    man, text = build(tmp_path, repo, 'us-weekly')
    assert man['post_path'] == f'weekly/{KEY}.html' and man['data_commit'] == git(repo, 'rev-parse', 'HEAD')
    ev = shipped(tmp_path, man)
    assert set(ev) == {'recap_us.json', f'data/weekly_ext/{KEY}.insight.json', 'data/period_scorecard.json',
                       'data/history/period_scorecard.jsonl', f'data/weekly/{KEY}.json', 'data/history/market.jsonl',
                       'data/history/macro.jsonl', 'data/history/releases.jsonl', f'data/weekly/{PK}.json',
                       'posts/2026-11-23.html', 'posts/2026-11-24.html', 'posts/2026-11-25.html'}
    assert [n for n, _ in man['evidence']] == [f'ev{i:02d}' for i in range(1, 13)]
    for name, _ in man['evidence']:                                  # 해시는 다른 파일과 같이 files 에
        assert man['files'][name] == hashlib.sha256((tmp_path / 'b' / name).read_bytes()).hexdigest()
    assert '`data/history/close_check.jsonl`' not in text            # 없는 파일은 프롬프트에도 없다
    assert '`posts/` 의 3편(2026-11-23, 2026-11-24, 2026-11-25)' in text
    assert f'`data/weekly/{PK}.json` (지난주 집계)' in text and '=== 문체 지적 ===' in text
    assert '「집계·코드」' in text


def test_the_writer_next_events_are_not_shipped_as_evidence(tmp_path):
    """(나) 516bbdd0 — 진단의 next_events 는 조립이 작성자 meta.json 에서 옮겨 적은 것이다."""
    repo = us_repo(tmp_path)
    man, text = build(tmp_path, repo, 'us-weekly')
    ins = json.loads(shipped(tmp_path, man)[f'data/weekly_ext/{KEY}.insight.json'])
    assert 'next_events' not in ins and ins['next_week'] == [{'name': 'CPI'}]
    assert ins['positioning'] == [{'lev_net_chg': -1200}]
    assert '작성자가 쓴 것이라 묶음 판에서 뺐다' in text
    on_disk = json.loads((repo / f'data/weekly_ext/{KEY}.insight.json').read_text(encoding='utf-8'))
    assert 'next_events' in on_disk                                  # 작업 공간 파일은 그대로


def test_no_previous_week_aggregate_says_so(tmp_path):
    repo = us_repo(tmp_path, prev=False)
    man, text = build(tmp_path, repo, 'us-weekly')
    assert f'data/weekly/{PK}.json' not in shipped(tmp_path, man) and '지난주 집계 없음' in text


def test_a_hand_edited_ledger_is_refused(tmp_path):
    repo = us_repo(tmp_path)
    (repo / 'data/history/market.jsonl').write_text('{"date": "손댄 행"}\n', encoding='utf-8')
    with pytest.raises(bundle.BundleError, match='HEAD'):
        build(tmp_path, repo, 'us-weekly')


def test_a_missing_writer_input_is_refused(tmp_path):
    repo = us_repo(tmp_path)
    (repo / 'recap_us.json').unlink()
    with pytest.raises(bundle.BundleError, match='recap_us.json'):
        build(tmp_path, repo, 'us-weekly')


def test_a_kr_aggregate_refinalized_by_step5_is_accepted_and_shipped(tmp_path):
    """(가) 63c7662c — STEP 5 의 `kr/period.py --refinalize` 가 다시 만든 집계는 HEAD 와 다르다. 그 판을 싣는다."""
    repo = kr_repo(tmp_path)
    fixed = json.dumps({'start_date': '2026-11-23', 'end_date': '2026-11-27', 'indices': {'KOSPI': 1.0}})
    (repo / f'kr/data/weekly/{KEY}.json').write_text(fixed, encoding='utf-8')
    man, text = build(tmp_path, repo, 'kr-weekly')
    ev = shipped(tmp_path, man)
    assert ev[f'kr/data/weekly/{KEY}.json'] == fixed.encode('utf-8')
    assert 'kr/data/kr_flows.json' in ev and len([r for r in ev if r.startswith('kr/posts/')]) == 5
    assert '`kr/posts/` 의 5편' in text and '지난주 집계 없음' in text and 'flows_provisional' in text


def test_the_date_field_must_be_the_iso_friday(tmp_path):
    repo = us_repo(tmp_path)
    with pytest.raises(bundle.BundleError, match='금요일'):
        build(tmp_path, repo, 'us-weekly', date='2026-11-28')
    with pytest.raises(bundle.BundleError, match='받지 않는다'):
        bundle.build(str(repo), 'us-weekly', WD, draft(tmp_path), tmp_path / 'b', notes_path='x')


def test_a_jp_weekly_bundle_ships_this_week_and_last_week_when_published(tmp_path):
    r = tmp_path / 'repo'
    r.mkdir()
    git(tmp_path, 'init', '-q', str(r))
    write(r, {f'japan/data/{PK}.json': '{"week": "W47"}', f'japan/posts/{PK}.html': '<p>지난주</p>'})
    commit(r)
    write(r, {f'japan/data/{KEY}.json': '{"positioning": {}}', f'japan/data/{KEY}.news.json': '{"items": []}'})
    man, text = build(tmp_path, r, 'jp-weekly')
    assert man['post_path'] == f'japan/posts/{KEY}.html'
    assert set(shipped(tmp_path, man)) == {f'japan/data/{KEY}.json', f'japan/data/{KEY}.news.json',
                                           f'japan/data/{PK}.json', f'japan/posts/{PK}.html'}
    assert 'lev_net_chg_4w' in text
    assert 'prev_date' in text and 'four_back_date' in text and '화요일 기준' not in text


def test_us_weekly_separates_supplemental_evidence(tmp_path, monkeypatch):
    repo = us_repo(tmp_path, prev=False)
    extra = {f'weekly/{PK}.html': '목표', f'data/weekly_ext/{KEY}.json': '{"generated":"2026-11-27"}',
             'posts/2026-11-30.html': '월', 'posts/2026-12-04.html': '금'}
    write(repo, {**extra, 'posts/2026-12-05.html': '토', 'posts/2026-12-07.html': '다다음 주'})
    commit(repo)
    man, text = build(tmp_path, repo, 'us-weekly')
    files = shipped(tmp_path, man)
    for rel, data in extra.items():
        assert files[rel] == data.encode()
    assert 'posts/2026-12-05.html' not in files and 'posts/2026-12-07.html' not in files
    after = next(line for line in text.splitlines() if '사후 확인 전용' in line)
    assert 'posts/2026-11-30.html, posts/2026-12-04.html' in after
    assert '2026-11-23' not in after and '그 주 일간 발행본' in text
    assert f'data/weekly/{PK}.json' not in text
    monkeypatch.setattr(bundle, 'EVIDENCE_MAX', len(files) - 1)
    with pytest.raises(bundle.BundleError, match='근거 파일'):
        build(tmp_path, repo, 'us-weekly')


@pytest.mark.parametrize('rel', [f'weekly/{PK}.html', f'data/weekly_ext/{KEY}.json', 'posts/2026-11-30.html'])
def test_us_weekly_extra_evidence_must_match_head(tmp_path, rel):
    repo = us_repo(tmp_path)
    write(repo, {rel: 'published'})
    commit(repo)
    write(repo, {rel: 'changed'})
    with pytest.raises(bundle.BundleError, match='HEAD'):
        build(tmp_path, repo, 'us-weekly')


def test_full_us_week_and_five_followups_fit_runner_limit(tmp_path):
    import datetime as dt
    repo = us_repo(tmp_path)
    days = [dt.date(2026, 11, 23) + dt.timedelta(days=i) for i in range(12)]
    write(repo, {f'data/weekly/{KEY}.json': AGG.replace('11-27', '11-29'),
                 f'data/weekly_ext/{KEY}.json': '{}', f'weekly/{PK}.html': '목표',
                 'data/history/close_check.jsonl': '{}',
                 **{f'posts/{day}.html': str(day) for day in days}})
    commit(repo)
    man, _ = build(tmp_path, repo, 'us-weekly')
    assert len(man['evidence']) == bundle.EVIDENCE_MAX == 24


def test_kr_weekly_does_not_get_us_supplements(tmp_path):
    repo = kr_repo(tmp_path)
    write(repo, {'kr/posts/2026-11-30.html': '월', f'weekly/{PK}.html': '미국',
                 f'data/weekly_ext/{KEY}.json': '{}'})
    commit(repo)
    man, text = build(tmp_path, repo, 'kr-weekly')
    assert '사후 확인 전용' not in text and 'kr/posts/2026-11-30.html' not in shipped(tmp_path, man)

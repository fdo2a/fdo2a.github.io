"""늦은 글의 작업 공간 — D 의 마지막 수집 커밋 하나에서 `data/` 를 꺼낸다 (2026-11-27).

11/24 를 지금 내면 main 의 `data/` 는 11/25 판이다(MU 등락률 67d749c2 -11.01% ↔ main -4.53%). 입력은 그날의
수집 커밋 하나에서만 온다.
"""
import importlib.util
import json
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', '..', 'ci', 'late_workspace.py')
spec = importlib.util.spec_from_file_location('late_workspace', SCRIPT)
lw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lw)


def _git(cwd, *args):
    return subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def _commit(repo, day, extra=None, msg=None):
    data = repo / 'data'
    data.mkdir(exist_ok=True)
    # 수집마다 시장 데이터가 바뀐다(같은 날 재수집도)
    (data / 'market_data.json').write_text(json.dumps({'report_date': day, 'complete': True, 'run': msg or day}))
    for path, text in (extra or {}).items():
        (data / path).parent.mkdir(parents=True, exist_ok=True)
        (data / path).write_text(text)
    _git(repo, 'add', '-A')
    _git(repo, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', msg or f'data {day}')
    return _git(repo, 'rev-parse', 'HEAD')


def _repo(tmp_path):
    repo = tmp_path / 'r'
    repo.mkdir()
    _git(repo, 'init', '-q')
    a = _commit(repo, '2026-11-23')
    b1 = _commit(repo, '2026-11-24', {'news/2026-11-24.json': '{"n": 1}'})
    b2 = _commit(repo, '2026-11-24', {'telegram/2026-11-24.json': '{"t": 1}'}, 'data 2026-11-24 again')
    # D 뒤의 커밋 — 시장 데이터가 아닌 파일만 바꾼 것과 다음 날 수집
    (repo / 'posts').mkdir()
    (repo / 'posts' / 'x.html').write_text('x')
    _git(repo, 'add', '-A')
    _git(repo, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'post')
    c = _commit(repo, '2026-11-25', {'news/2026-11-24.json': '{"n": 2}'})
    return repo, a, b1, b2, c


def test_the_last_collection_commit_of_that_day_wins(tmp_path):
    repo, a, b1, b2, c = _repo(tmp_path)
    git = lambda *args: subprocess.run(['git', *args], cwd=repo, capture_output=True, text=True)
    assert lw.find_commit('2026-11-24', 'HEAD', git) == b2
    assert lw.find_commit('2026-11-23', 'HEAD', git) == a
    assert lw.find_commit('2026-11-25', 'HEAD', git) == c
    assert lw.find_commit('2026-11-20', 'HEAD', git) is None


def test_cli_exports_that_commits_data_without_the_prefix(tmp_path):
    repo, _, _, b2, _ = _repo(tmp_path)
    out = tmp_path / 'ws'
    r = subprocess.run(['python3', SCRIPT, '--date', '2026-11-24', '--out', str(out)],
                       cwd=repo, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().split('\n')[-1] == b2
    assert json.loads((out / 'market_data.json').read_text())['report_date'] == '2026-11-24'
    assert json.loads((out / 'news' / '2026-11-24.json').read_text()) == {'n': 1}     # 뒤의 수정본이 아니다
    assert (out / 'telegram' / '2026-11-24.json').exists()


def test_a_shallow_clone_stops_instead_of_saying_no_commit(tmp_path):
    repo, *_ = _repo(tmp_path)
    shallow = tmp_path / 'shallow'
    subprocess.run(['git', 'clone', '-q', '--depth', '1', f'file://{repo}', str(shallow)], check=True,
                   capture_output=True)
    r = subprocess.run(['python3', SCRIPT, '--date', '2026-11-24', '--out', str(tmp_path / 'ws')],
                       cwd=shallow, capture_output=True, text=True)
    assert r.returncode == 2 and '얕은 클론' in r.stderr


def test_cli_without_a_collection_commit_says_why(tmp_path):
    repo, *_ = _repo(tmp_path)
    r = subprocess.run(['python3', SCRIPT, '--date', '2026-11-20', '--out', str(tmp_path / 'ws')],
                       cwd=repo, capture_output=True, text=True)
    assert r.returncode == 1 and r.stdout == '' and '2026-11-20' in r.stderr
    assert not (tmp_path / 'ws' / 'market_data.json').exists()


# ── 주간 늦은 글 — 날짜 없는 파일만 그 주 끝 판으로(2026-12-03, 주간 설계 v1.4 + 「받아」 (다)) ──────────

def _weekly_repo(tmp_path):
    """C = 11/27 수집(kr_flows·calendar 가 그 주 판). 그 뒤 12/03 수집이 날짜 없는 파일을 덮어썼다."""
    repo = tmp_path / 'w'
    repo.mkdir()
    _git(repo, 'init', '-q')

    def put(files, msg):
        for rel, text in files.items():
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text(text)
        _git(repo, 'add', '-A')
        _git(repo, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', msg)
        return _git(repo, 'rev-parse', 'HEAD')
    c = put({'data/market_data.json': '{"report_date": "2026-11-27", "complete": true}', 'data/calendar.json': '{"week": "W48"}',
             'kr/data/kr_market_data.json': '{"report_date": "2026-11-27", "complete": true}',
             'kr/data/kr_flows.json': '{"latest_date": "2026-11-27"}', 'kr/data/kr_econ.json': '{"same": 1}',
             'kr/data/weekly/2026-W48.json': '{"v": "고치기 전"}', 'data/history/market.jsonl': '{"d": 1}\n'},
            'data 2026-11-27')
    put({'data/market_data.json': '{"report_date": "2026-12-03", "complete": true}', 'data/calendar.json': '{"week": "W49"}',
         'kr/data/kr_market_data.json': '{"report_date": "2026-12-03", "complete": true}',
         'kr/data/kr_flows.json': '{"latest_date": "2026-12-03"}', 'kr/data/weekly/2026-W48.json': '{"v": "고친 집계"}',
         'data/history/market.jsonl': '{"d": 1}\n{"d": 2}\n', 'kr/data/new_since.json': '{}'}, 'data 2026-12-03')
    return repo, c


def test_pin_restores_only_the_dateless_files_that_changed_since_the_week_end(tmp_path):
    repo, c = _weekly_repo(tmp_path)
    git = lambda *args: subprocess.run(['git', *args], cwd=repo, capture_output=True, text=True)
    got = lw.pin(c, ['data', 'kr/data'], git)
    assert got == ['data/calendar.json', 'data/market_data.json', 'kr/data/kr_flows.json',
                   'kr/data/kr_market_data.json']
    assert json.loads((repo / 'kr/data/kr_flows.json').read_text()) == {'latest_date': '2026-11-27'}
    assert json.loads((repo / 'data/calendar.json').read_text()) == {'week': 'W48'}
    # 키 이름 파일·하위 폴더(원장)는 HEAD 판 그대로 — 고친 집계로 나간다
    assert json.loads((repo / 'kr/data/weekly/2026-W48.json').read_text()) == {'v': '고친 집계'}
    assert (repo / 'data/history/market.jsonl').read_text().count('\n') == 2
    assert (repo / 'kr/data/new_since.json').exists()               # C 에 없는 파일은 지우지 않는다
    _git(repo, 'checkout', 'HEAD', '--', *got)                       # 커밋 전 되돌리기
    assert _git(repo, 'status', '--porcelain') == ''


def test_find_reads_the_kr_report_date_for_the_kr_week_end(tmp_path):
    repo, c = _weekly_repo(tmp_path)
    git = lambda *args: subprocess.run(['git', *args], cwd=repo, capture_output=True, text=True)
    assert lw.find_commit('2026-11-27', 'HEAD', git, path='kr/data/kr_market_data.json') == c
    assert lw.find_commit('2026-11-26', 'HEAD', git, path='kr/data/kr_market_data.json') is None


def test_cli_find_and_pin(tmp_path, monkeypatch, capsys):
    repo, c = _weekly_repo(tmp_path)
    monkeypatch.chdir(repo)
    assert lw.main(['find', '--date', '2026-11-27', '--file', 'kr/data/kr_market_data.json']) == 0
    assert capsys.readouterr().out.strip() == c
    assert lw.main(['find', '--date', '2026-11-20']) == 1
    capsys.readouterr()
    assert lw.main(['pin', '--commit', c, '--dir', 'kr/data']) == 0
    assert capsys.readouterr().out.split() == ['kr/data/kr_flows.json', 'kr/data/kr_market_data.json']


def test_incomplete_us_recollection_does_not_replace_valid_session(tmp_path):
    repo, _, _, valid, _ = _repo(tmp_path)
    git = lambda *args: subprocess.run(['git', *args], cwd=repo, capture_output=True, text=True)
    for day in ('2026-11-24', '2026-11-26'):
        _commit(repo, day, {'market_data.json': json.dumps({'report_date': day, 'complete': False})})
    for extra in ({}, {'complete': None}, {'complete': 'false'}):
        _commit(repo, '2026-11-24', {'market_data.json': json.dumps({'report_date': '2026-11-24', **extra})})
    _commit(repo, '2026-11-23', {'market_data.json': json.dumps({'report_date': '2026-11-23', 'complete': False})})
    assert lw.find_commit('2026-11-24', git=git) == valid
    assert lw.find_commit('2026-11-26', git=git) is None


def test_incomplete_kr_recollection_preserves_the_completed_week_end(tmp_path):
    repo, valid = _weekly_repo(tmp_path)
    path = 'kr/data/kr_market_data.json'
    (repo / path).write_text(json.dumps({'report_date': '2026-11-27', 'complete': False}))
    _git(repo, 'add', path)
    _git(repo, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'incomplete KR')
    git = lambda *args: subprocess.run(['git', *args], cwd=repo, capture_output=True, text=True)
    assert lw.find_commit('2026-11-27', git=git, path=path) == valid

"""발행 전 검토로 덮인 US 일간은 발행 뒤 검토가 다시 읽지 않는다(2026-12-04).

임시 레포에서 실제 git 으로 — 기록은 커밋한 판에서, 글 바이트는 blob 에서(없으면 같은 blob 인 디스크 파일에서) 읽는다.
"""
import hashlib
import json
import os
import subprocess

import pytest

from review import prepub_cover as PC
from review.queue import Pending

POST = 'posts/2026-12-02.html'


def git(repo, *args):
    out = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def write(repo, rel, data):
    full = os.path.join(repo, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, 'wb') as fh:
        fh.write(data)


def record(final, state='reviewed', facts_done=True):
    return json.dumps({'section': 'us', 'date': '2026-12-02', 'state': state, 'facts_done': facts_done,
                       'final_sha256': final}).encode()


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, 'init', '-q')
    git(tmp_path, 'config', 'user.email', 't@t')
    git(tmp_path, 'config', 'user.name', 't')
    return tmp_path


def commit(repo, files):
    for rel, data in files.items():
        write(repo, rel, data)
    git(repo, 'add', '-A')
    git(repo, 'commit', '-qm', 'x')


def item(repo, path=POST):
    return Pending(path=path, section='us', sha=git(repo, 'hash-object', path), reason='신규')


BODY = '<p>발행 전 검토를 마친 판</p>'.encode()


def test_the_reviewed_version_is_covered(repo):
    commit(repo, {POST: BODY, 'reviews/prepublish/us/2026-12-02.json': record(hashlib.sha256(BODY).hexdigest())})
    assert PC.is_covered(str(repo), 'HEAD', item(repo))


def test_a_later_edit_is_not_covered(repo):
    """발행 뒤 사람이 고친 판은 발행 전 검토가 읽지 않았다 — 다시 대기열로(11/27·11/30 정정 판이 그렇다)."""
    commit(repo, {POST: BODY, 'reviews/prepublish/us/2026-12-02.json': record(hashlib.sha256(BODY).hexdigest())})
    commit(repo, {POST: BODY + b'<p>edited</p>'})
    assert not PC.is_covered(str(repo), 'HEAD', item(repo))


@pytest.mark.parametrize('rec', [
    record('0' * 64),                                         # 다른 판의 기록
    record(hashlib.sha256(BODY).hexdigest(), state='limit'),  # 검토를 못 돌린 기록
    record(hashlib.sha256(BODY).hexdigest(), facts_done=False),
    record(None),                                              # 11/23 전 기록 — 지문이 없다
])
def test_records_that_do_not_vouch_for_this_version(repo, rec):
    commit(repo, {POST: BODY, 'reviews/prepublish/us/2026-12-02.json': rec})
    assert not PC.is_covered(str(repo), 'HEAD', item(repo))


def test_no_record_is_not_covered(repo):
    commit(repo, {POST: BODY})
    assert not PC.is_covered(str(repo), 'HEAD', item(repo))


def test_only_the_us_daily_is_covered(repo):
    rel = 'kr/posts/2026-12-02.html'
    commit(repo, {rel: BODY, 'reviews/prepublish/kr/2026-12-02.json': record(hashlib.sha256(BODY).hexdigest())})
    assert not PC.is_covered(str(repo), 'HEAD', item(repo, rel))


def test_an_uncommitted_working_copy_is_read_from_disk(repo):
    """작업 폴더 판의 blob 은 object DB 에 없다 — 디스크 파일이 같은 blob 이면 그 바이트로 잰다."""
    commit(repo, {POST: b'old', 'reviews/prepublish/us/2026-12-02.json': record(hashlib.sha256(BODY).hexdigest())})
    write(repo, POST, BODY)
    sha = hashlib.sha1(b'blob %d\0' % len(BODY) + BODY).hexdigest()
    assert PC.is_covered(str(repo), 'HEAD', Pending(path=POST, section='us', sha=sha, reason='수정됨'))


def test_drop_covered_reports_what_it_dropped(repo):
    commit(repo, {POST: BODY, 'reviews/prepublish/us/2026-12-02.json': record(hashlib.sha256(BODY).hexdigest()),
                  'posts/2026-12-01.html': b'other'})
    keep, drop = item(repo), item(repo, 'posts/2026-12-01.html')
    out = []
    assert PC.drop_covered(str(repo), 'HEAD', [keep, drop], out) == [drop]
    assert [p.path for p in out] == [POST]

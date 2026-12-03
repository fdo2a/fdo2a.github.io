"""발행 전 검토로 덮인 글 — 발행 뒤 codex 검토가 다시 읽지 않는다(2026-12-04 사용자 「미국 일간부터 빨리 진행해」).

발행 전 검토 기록(`reviews/prepublish/<섹션>/<D>.json`)이 `reviewed`·`facts_done` 이고, 그 기록의 `final_sha256` 이
지금 판 글의 바이트와 같을 때만 덮였다고 본다. 바이트가 하나라도 다르면(사람이 고쳤거나 조판이 다시 돌았다) 덮이지
않는다 — 발행 전 검토가 읽지 않은 판이다. 기록을 못 읽거나 글 바이트를 못 구하면 덮이지 않는다(미검토로 남는 쪽).

섹션은 `COVERED` 에 적은 것만 — 끄는 것은 섹션별 사용자 결정이다. 근거와 끄기 전 확인:
`../plans/2026-11-17-발행-전-검토를-모든-글에-한-번-제대로.md` 12/04 절(로컬).
"""
import hashlib
import json
import os
import re
import subprocess

# 글 경로 → 발행 전 기록 섹션. 2026-12-04 US 일간. 다른 섹션은 각자 끄기 조건을 확인한 뒤 더한다.
COVERED = {re.compile(r'^posts/(\d{4}-\d{2}-\d{2})\.html$'): 'us'}


def _git_bytes(root, *args):
    out = subprocess.run(['git', '-C', root, *args], capture_output=True)
    return out.stdout if out.returncode == 0 else None


def _record(root, ref, section, date):
    raw = _git_bytes(root, 'show', f'{ref}:reviews/prepublish/{section}/{date}.json')
    if raw is None:
        return None
    try:
        rec = json.loads(raw)
    except ValueError:
        return None
    return rec if isinstance(rec, dict) else None


def _post_bytes(root, path, sha):
    """그 판의 글 바이트 — object DB 에 없으면(커밋 전 작업 폴더 파일) 디스크 파일이 같은 blob 일 때만."""
    raw = _git_bytes(root, 'cat-file', 'blob', sha)
    if raw is not None:
        return raw
    try:
        with open(os.path.join(root, path), 'rb') as fh:
            data = fh.read()
    except OSError:
        return None
    # 읽은 그 바이트의 blob 이름을 잰다 — 따로 hash-object 를 부르면 그 사이 파일이 바뀔 수 있다
    blob = hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()
    return data if blob == sha else None


def covering_section(path):
    for pat, section in COVERED.items():
        m = pat.match(path)
        if m:
            return section, m.group(1)
    return None


def is_covered(root, ref, item):
    hit = covering_section(item.path)
    if not hit:
        return False
    section, date = hit
    rec = _record(root, ref, section, date)
    if not rec or rec.get('state') != 'reviewed' or rec.get('facts_done') is not True:
        return False
    want = rec.get('final_sha256')
    if not isinstance(want, str) or len(want) != 64:
        return False
    data = _post_bytes(root, item.path, item.sha)
    return data is not None and hashlib.sha256(data).hexdigest() == want


def drop_covered(root, ref, items, covered_out=None):
    """덮인 것을 뺀 목록. 뺀 것은 `covered_out`(list)에 덧붙인다 — 훅이 「세지 않았다」고 말할 수 있게."""
    kept = []
    for item in items:
        if is_covered(root, ref, item):
            if covered_out is not None and all(c.path != item.path for c in covered_out):
                covered_out.append(item)
        else:
            kept.append(item)
    return kept

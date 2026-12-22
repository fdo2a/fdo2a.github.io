from datetime import datetime, timezone
from hashlib import sha256

from scripts.ci import retry_callbacks as cb


def test_only_missing_matching_callbacks():
    now = datetime(2026,12,22,10,30,tzinfo=timezone.utc)
    tag = 'a'*32
    repo = dict(full_name='fdo2a/review-runner')
    child = dict(id=42, event='workflow_dispatch', run_attempt=1, head_branch='main', head_repository=repo,
                 actor=dict(login='github-actions[bot]'), status='completed', created_at='2026-12-22T10:00:00Z',
                 updated_at='2026-12-22T10:25:00Z', path='.github/workflows/codex-report-replay.yml',
                 display_title='Weekly jp-weekly 2026-W51 '+tag)
    art = dict(name='retry-'+sha256(tag.encode()).hexdigest(), expired=False)
    def matches(label):
        assert label == art['name']
        return [art]
    assert cb.missing([child], matches, now) == [42]
    for bad in (dict(run_attempt=2), dict(head_branch='other'), dict(actor={'login':'someone'}),
                dict(event='pull_request'), dict(head_repository={'full_name':'fork/abc'}),
                dict(created_at='2026-12-22T07:00:00Z'), dict(path='unknown'), dict(status='in_progress')):
        assert not cb.missing([child|bad], matches, now)
    assert not cb.missing([child], lambda label: [art|dict(expired=True)], now)
    assert not cb.missing([child], lambda label: [], now)
    resume = dict(path='.github/workflows/astra-retry.yml',display_title='Astra resume 42')
    assert not cb.missing([child,resume], matches, now)

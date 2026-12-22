import hashlib
import json
from zipfile import ZipFile
import pytest
from scripts.ci import codex_report_replay as replay


@pytest.mark.parametrize('changed', [None,'inputs','input_commit','harness_commit','draft_sha256','review_sha256','review'])
def test_seed_only_same_rejected_source(tmp_path, changed):
    proof = dict(kind='jp-weekly', key='2026-W51', input_commit='a'*40, harness_commit='b'*40,
                 mode='weekly', inputs={'calendar':'sha'}, published=False)
    draft = b'old draft'
    review = b'{"verdict":"changes_required","findings":["fix date"]}'
    old = dict(proof, attempt=2, review='changes_required', writer={'body.html':'body','meta.json':'{}'},
               draft_sha256=hashlib.sha256(draft).hexdigest(),review_sha256=hashlib.sha256(review).hexdigest())
    if changed:
        old[changed] = 'changed'
    archive = tmp_path / 'prior.zip'
    with ZipFile(archive,'w') as z:
        z.writestr('replay.json', json.dumps(old))
        z.writestr('attempt-2/draft.html',draft)
        z.writestr('attempt-2/review.json',review)
    assert bool(replay.seed_revision(archive, proof, tmp_path)) == (changed is None)
    if not changed:
        assert (tmp_path/'body.html').read_text() == 'body'
        assert 'fix date' in (tmp_path/'prior-review.json').read_text()
    else:
        assert not (tmp_path/'body.html').exists()


def test_only_detached_retry_sends_private_directory(tmp_path,monkeypatch):
    from scripts.prepub import retry_channel as channel
    sent=[]
    monkeypatch.setattr(channel, 'request', sent.append)
    (tmp_path/'request.json').write_text('{}')
    channel.suspend(tmp_path)
    assert not sent
    monkeypatch.setenv('REPORT_RETRY_DETACH','1')
    with pytest.raises(RuntimeError):
        channel.suspend(tmp_path)
    assert sent == [{'suspend': {'request.json':'e30='}}]
    (tmp_path/'link').symlink_to(__file__)
    with pytest.raises(ValueError):
        channel.suspend(tmp_path)


def test_prior_failure_skips_current_and_newer(monkeypatch):
    from scripts.ci import report_recovery as r
    row = dict(event='workflow_dispatch', head_branch='main', path='.github/workflows/codex-report-replay.yml',
               display_title='Weekly jp-weekly 2026-W51 '+'a'*32, run_attempt=1, conclusion='failure')
    monkeypatch.setattr(r,'api',lambda *a:dict(workflow_runs=[dict(row,id=i) for i in range(1,5)]))
    monkeypatch.setattr(r,'private_replay',lambda run,deadline:run)
    assert r.previous_failure('jp-weekly','2026-W51',3)==2
    row['conclusion']='success'
    assert r.previous_failure('jp-weekly','2026-W51',3) is None

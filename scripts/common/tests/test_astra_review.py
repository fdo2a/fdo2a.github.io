import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from scripts.ci import astra_review
from scripts.ja import review

def test_separate_evidence_reader(tmp_path, monkeypatch):
    for key in ('OPENAI_API_KEY','GH_TOKEN','CLAUDE_CODE_OAUTH_TOKEN'):
        monkeypatch.setenv(key,'do-not-forward')
    def run(args,**kw):
        assert kw['cwd']==tmp_path and '--ephemeral' in args
        assert args[args.index('--model')+1]=='gpt-6.3-astra'
        assert 'forced_login_method="chatgpt"' in args
        assert not any('do-not-forward'==x for x in kw['env'].values())
        assert not any('="write"' in x for x in args)
        Path(args[args.index('-o')+1]).write_text('{"approved":false}')
        return SimpleNamespace(returncode=0,stdout='{"type":"turn.completed"}')
    assert astra_review.review(tmp_path,'test',schema={},run=run)=={'approved':False}

def test_reject_partial_turn(tmp_path):
    def run(args,**kw):
        Path(args[args.index('-o')+1]).write_text('{"approved":true}')
        return SimpleNamespace(returncode=0,stdout='{"type":"error","message":"limit"}')
    with pytest.raises(astra_review.ReviewError):
        astra_review.review(tmp_path,'test',schema={},run=run)

def test_pair_review_uses_astra_without_tools(monkeypatch):
    def fake(prompt,payload,schema,effort,**kw):
        assert kw['model']=='gpt-6.3-astra' and kw['purpose']=='review'
        return {'reviewed_ids':[1],'findings':[]},{}
    monkeypatch.setattr(review._T,'call',fake)
    assert review.review([{'id':1,'ko':'예','ja':'はい'}],[1]).reviewed=={1}

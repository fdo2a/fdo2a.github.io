import json
import subprocess

import pytest

from scripts.ci.claude_review import ReviewError, review


def test_reviewer_can_only_read_the_requested_tree(tmp_path, monkeypatch):
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'not-for-review')
    monkeypatch.setenv('CLAUDE_CODE_OAUTH_TOKEN', 'not-for-local-review')
    monkeypatch.setenv('GH_TOKEN', 'not-for-review')
    monkeypatch.setenv('CLAUDECODE', 'outer-session')

    def run(command, **options):
        assert command[command.index('--tools') + 1] == 'Read,Glob,Grep'
        assert command[command.index('--allowedTools') + 1] == 'Read,Glob,Grep'
        assert command[command.index('--permission-mode') + 1] == 'dontAsk'
        assert command[command.index('--setting-sources') + 1] == ''
        assert '--strict-mcp-config' in command
        settings = json.loads(command[command.index('--settings') + 1])
        assert settings['permissions']['blockReadsOutsideWorkingDirectories'] is True
        assert options['cwd'] == tmp_path
        assert options['input'] == 'check the implementation'
        assert not {'ANTHROPIC_API_KEY', 'CLAUDE_CODE_OAUTH_TOKEN', 'GH_TOKEN',
                    'CLAUDECODE'}.intersection(options['env'])
        return subprocess.CompletedProcess(command, 0, json.dumps({
            'subtype': 'success', 'is_error': False, 'result': 'OK'}), '')

    assert review(tmp_path, 'check the implementation', run=run) == 'OK'


@pytest.mark.parametrize('code,stdout', [
    (1, '{"subtype":"success","result":"OK"}'),
    (0, '{"subtype":"error","is_error":true,"result":"OK"}'),
    (0, '{"subtype":"success","is_error":false,"result":""}'),
    (0, 'not a JSON response'),
])
def test_failed_or_empty_response_is_not_review(tmp_path, code, stdout):
    def run(command, **options):
        return subprocess.CompletedProcess(command, code, stdout, 'private diagnostics')

    with pytest.raises(ReviewError, match='검토'):
        review(tmp_path, 'check the implementation', run=run)


def test_structured_review_uses_only_the_explicit_subscription_token(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "outer-session")
    schema = {"type": "object"}
    def run(command, **options):
        assert json.loads(command[command.index("--json-schema") + 1]) == schema
        assert options["env"]["CLAUDE_CODE_OAUTH_TOKEN"] == "private-review"
        assert "GH_TOKEN" not in options["env"]
        return subprocess.CompletedProcess(command, 0, json.dumps({
            "subtype": "success", "is_error": False, "permission_denials": [],
            "structured_output": {"verdict": "approved", "findings": []},
        }), "")

    assert review(tmp_path, "check the draft", schema=schema,
                  subscription_token="private-review", run=run)["verdict"] == "approved"


def test_denied_evidence_is_not_a_completed_plain_review(tmp_path):
    def run(command, **options):
        return subprocess.CompletedProcess(command, 0, json.dumps({
            'subtype': 'success', 'is_error': False, 'result': '지적 없음',
            'permission_denials': [{'tool_name': 'Read'}]}), '')

    with pytest.raises(ReviewError, match='접근'):
        review(tmp_path, 'check the draft', run=run)


@pytest.mark.parametrize("denials,read_only", [
    ([{"tool_name": "Read"}, {"tool_name": "Glob"}, {"tool_name": "Grep"}], True),
    ([{"tool_name": "Read"}, {"tool_name": "Bash"}], False),
    ([{}], False), ([None], False), ("unknown", False),
])
def test_denial_discards_structured_approval_and_redacts_inputs(tmp_path, denials, read_only):
    from scripts.ci import claude_review
    def run(command, **options):
        return subprocess.CompletedProcess(command, 0, json.dumps({
            "subtype": "success", "is_error": False, "structured_output": {"verdict": "approved"},
            "permission_denials": denials, "result": "private diagnostic"}), "")
    with pytest.raises(ReviewError) as caught:
        review(tmp_path, "draft", schema={}, run=run)
    assert isinstance(caught.value, claude_review.ReadDenied) is read_only
    assert "private diagnostic" not in str(caught.value)

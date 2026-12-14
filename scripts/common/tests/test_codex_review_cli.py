import json
from pathlib import Path
import subprocess

import pytest

from scripts.ci.codex_review import ReviewError, review


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.com",
                    "commit", "--allow-empty", "-qm", "base"], cwd=root, check=True)
    (root / "source.py").write_text("value = 1\n")
    return root


def test_review_only_uses_the_scoped_packet(checkout, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "not-for-review")

    def run(command, **options):
        data = json.loads(options["input"].split("\n\n", 1)[1])
        assert command[command.index("--sandbox") + 1] == "read-only"
        assert "shell_tool" in command and "--ignore-user-config" in command
        assert data["files"] == {"source.py": "value = 1\n"}
        assert "GH_TOKEN" not in options["env"]
        Path(command[command.index("-o") + 1]).write_text('{"review":"OK"}')
        return subprocess.CompletedProcess(command, 0, '{"type":"turn.completed"}', "")

    assert review(checkout, "check the change", files=[Path("source.py")], run=run) == "OK"


def test_rejects_files_outside_checkout(checkout):
    with pytest.raises(ReviewError, match="범위"):
        review(checkout, "check the change", files=[Path("../outside")])


@pytest.mark.parametrize("code,output", [(1, '{"review":"OK"}'), (0, '{"review":""}'), (0, 'unstructured')])
def test_failed_or_empty_response_is_not_review(checkout, code, output):
    def run(command, **options):
        Path(command[command.index("-o") + 1]).write_text(output)
        return subprocess.CompletedProcess(command, code, '{"type":"turn.completed"}', "")

    with pytest.raises(ReviewError, match="검토"):
        review(checkout, "check the change", run=run)

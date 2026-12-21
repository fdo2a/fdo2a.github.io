"""One independent Codex subscription session per frozen report review."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from scripts.common.codex_sandbox import permission_args
from scripts.ja import translate

MODEL = "gpt-6.3-astra"


class ReviewError(RuntimeError):
    pass


class ReadDenied(ReviewError):
    pass


def review(root, prompt, *, schema, timeout=420, run=subprocess.run):
    # The author uses a wrapper that rejects model arguments. Pin the installed
    # executable directly here and start without its session, config or memory.
    cli = os.environ.get("REPORT_CODEX_CLI") or translate.cli_path()
    env = translate.child_env()
    translate.check_env(env)
    with TemporaryDirectory() as out:
        spec, answer = Path(out)/"schema.json", Path(out)/"answer.json"
        spec.write_text(json.dumps(schema))
        args = [cli, "exec", "--model", MODEL, "--ephemeral", "--json",
                "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
                "--disable", "plugins", "--disable", "hooks", "-c", 'forced_login_method="chatgpt"',
                "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
                "-c", 'model_reasoning_effort="high"', *permission_args(root, False, cli=cli),
                "--output-schema", str(spec), "-o", str(answer), "-"]
        try:
            p = run(args, cwd=root, input=prompt, text=True, capture_output=True,
                    env=env, timeout=timeout)
            done, _, errors = translate._events(p.stdout)
            if p.returncode or not done or errors:
                raise ReviewError("Incomplete Codex review")
            for line in p.stdout.splitlines():
                event = json.loads(line)
                if event.get("type") == "turn.failed":
                    raise ReviewError("Failed Codex turn")
                item = event.get("item") or {}
                if (item.get("type") == "command_execution" and item.get("exit_code")
                        and any(s in (item.get("aggregated_output") or "").lower()
                                for s in ("permission denied", "operation not permitted"))):
                    raise ReadDenied("Cannot read review evidence")
            result = json.loads(answer.read_bytes())
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            raise ReviewError("Missing or unreadable Codex review") from exc
        if not isinstance(result, dict):
            raise ReviewError("Invalid Codex review")
        return result

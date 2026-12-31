"""Restricted Codex shell sessions for report writing and verification."""
import json
from pathlib import Path
import sys


def permission_args(work, writable, *, cli=None, read=()):
    """Limit shell commands to the run directory, Python and explicit evidence."""
    paths = {":minimal": "read", str(Path(work).resolve()): "write" if writable else "read"}
    # A shell inherits the runner's Python install. Do not grant its home directory.
    interpreter = Path(sys.executable).resolve().parent.parent
    if interpreter not in {Path.home(), Path("/"), Path("/usr")}:
        paths[str(interpreter)] = "read"
    # Restricted macOS writers and reviewers leave browser checks to the publisher.
    runtimes = [Path("/Library/Developer/CommandLineTools")]
    if sys.platform != "darwin":
        runtimes.append(Path.home() / ".cache/ms-playwright")
    paths.update({str(path.resolve()): "read" for path in runtimes if path.is_dir()})
    standalone = Path.home() / ".codex/packages/standalone/current/bin/codex"
    if standalone.is_file():
        paths[str(standalone.parents[2].resolve())] = "read"
    if cli:
        executable = Path(cli).resolve()
        paths[str(executable)] = "read"
        package = executable.parent.parent
        if package.name == "codex" and package.parent.name == "@openai":
            paths[str(package)] = "read"
            paths.update({str(entry.resolve()): "read" for entry in package.parent.glob("codex-*")})
    paths.update({str(Path(path).resolve()): "read" for path in read})
    for name in (".git", ".claude", "scripts", "config"):
        path = Path(work) / name
        if path.exists():
            paths[str(path.resolve())] = "read"
    profile = "report-task"
    filesystem = ", ".join(f"{json.dumps(path)}={json.dumps(mode)}" for path, mode in paths.items())
    return [
        "-c", f"default_permissions={json.dumps(profile)}",
        "-c", f"permissions.{profile}.filesystem={{{filesystem}}}",
        "-c", f"permissions.{profile}.network.enabled=false",
        "-c", 'shell_environment_policy.inherit="core"',
        "-c", 'shell_environment_policy.set.GIT_CONFIG_GLOBAL="/dev/null"',
        "-c", 'shell_environment_policy.set.GIT_CONFIG_NOSYSTEM="1"',
        "-c", f"shell_environment_policy.set.TMPDIR={json.dumps(str(Path(work).resolve()))}",
    ]

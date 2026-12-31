"""Playwright browsers for report layout and navigation checks."""
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


def obscura_path():
    # Scheduled jobs may have a shorter PATH than the login shell.
    local = Path.home() / '.local/bin/obscura'
    return shutil.which('obscura') or (str(local) if local.is_file() else None)


@contextmanager
def _obscura(p, executable, local_files):
    with TemporaryDirectory() as tmp:
        ready = Path(tmp) / 'ready.json'
        token = secrets.token_urlsafe()
        args = [executable, 'serve', '--host', '127.0.0.1', '--port', '0',
                '--ready-file', str(ready), '--quiet']
        if local_files:
            args.append('--allow-file-access')
        proc = subprocess.Popen(args, env=dict(os.environ, OBSCURA_CDP_TOKEN=token))
        try:
            deadline = time.monotonic() + 5
            while not ready.exists():
                if proc.poll() is not None or time.monotonic() >= deadline:
                    raise OSError('Obscura did not start')
                time.sleep(0.05)
            port = int(json.loads(ready.read_text())['port'])
            with p.chromium.connect_over_cdp(
                    f'http://127.0.0.1:{port}', timeout=5000,
                    headers={'Authorization': f'Bearer {token}'}) as browser:
                yield browser
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


@contextmanager
def report_browser(p, *, local_files=False, chromium_only=False):
    if sys.platform == 'darwin' and os.environ.get('CODEX_SANDBOX') == 'seatbelt':
        raise RuntimeError('제한된 macOS 세션에서는 화면 검사를 일반 터미널에서 실행하세요.')
    executable = None if chromium_only else obscura_path()
    if executable:
        from playwright.sync_api import Error
        with ExitStack() as stack:
            try:
                browser = stack.enter_context(_obscura(p, executable, local_files))
            except (OSError, Error, KeyError, TypeError, ValueError) as exc:
                print(f'Obscura 연결 실패. Chromium으로 검사합니다. {exc}', file=sys.stderr)
            else:
                yield browser
                return
    with p.chromium.launch() as browser:
        yield browser

"""Credential-free IPC for the isolated retry checkout. No arbitrary shell commands."""
import base64
import json
import os
from pathlib import Path
import secrets
import time


def request(packet, timeout=90):
    folder = Path(os.environ['REPORT_RETRY_CHANNEL'])
    stem = secrets.token_hex(16)
    tmp = folder / (stem + '.part')
    tmp.write_text(json.dumps(packet))
    tmp.rename(folder / (stem + '.ask'))
    reply = folder / (stem + '.reply')
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if reply.is_file():
            result = json.loads(reply.read_bytes())
            reply.unlink()
            return result
        time.sleep(.25)
    (folder / (stem + '.ask')).unlink(missing_ok=True)
    return [124, '', 'Retry channel timeout']


def upload(files, branch):
    data = {key: base64.b64encode(Path(value).read_bytes()).decode() for key, value in files.items()}
    return request(dict(files=data, branch=branch), 180)


def suspend(folder):
    """Hand off only the request directory. The private broker stops this isolated session."""
    if os.environ.get('REPORT_RETRY_DETACH') != '1':
        return
    root = Path(folder)
    files = {}
    total = 0
    for path in root.rglob('*'):
        if path.is_symlink():
            raise ValueError('Unexpected link in request directory')
        if path.is_file():
            total += path.stat().st_size
            if total > 24_000_000 or len(files) >= 1500:
                raise ValueError('Oversize private request directory')
            files[str(path.relative_to(root))] = base64.b64encode(path.read_bytes()).decode()
    request(dict(suspend=files))
    raise RuntimeError('Retry handoff did not stop the session')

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

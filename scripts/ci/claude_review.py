#!/usr/bin/env python3
"""Run Claude Code for a scoped read-only review. Read the brief from stdin."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

READ_TOOLS = 'Read,Glob,Grep'
SETTINGS = {
    'permissions': {'blockReadsOutsideWorkingDirectories': True},
    'autoMemoryEnabled': False,
    'disableAllHooks': True,
}
TIMEOUT = 1500


class ReviewError(RuntimeError):
    """Keep private diagnostics out of logs. Only classify failed calls."""

    def __init__(self, message, *, failure='', timed_out=False):
        super().__init__(message)
        self.failure = failure
        self.timed_out = timed_out


class ReadDenied(ReviewError):
    """Only sandboxed read tools were denied. Never accept this response."""


def review(root, prompt, *, model='sonnet', cli=None, timeout=TIMEOUT,
           run=subprocess.run, schema=None, subscription_token=None):
    """Return a nonempty Claude answer or raise. Log in with Claude Code first."""
    env = {
        key: value for key, value in os.environ.items()
        if not key.startswith(('ANTHROPIC_', 'CLAUDE_CODE_USE_'))
        and key not in {'CLAUDE_CODE_OAUTH_TOKEN', 'CLAUDECODE', 'GH_TOKEN', 'GITHUB_TOKEN'}
    }
    if subscription_token:
        env['CLAUDE_CODE_OAUTH_TOKEN'] = subscription_token
    cli = cli or env.get('CLAUDE_BIN') or str(Path.home() / '.local/bin/claude')
    command = [
        cli, '-p', '--model', model, '--permission-mode', 'dontAsk',
        '--tools', READ_TOOLS, '--allowedTools', READ_TOOLS,
        '--setting-sources', '', '--settings', json.dumps(SETTINGS),
        '--strict-mcp-config', '--no-session-persistence', '--output-format', 'json',
    ]
    if schema is not None:
        command += ['--json-schema', json.dumps(schema)]
    try:
        completed = run(command, cwd=root, input=prompt, env=env, text=True,
                        capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise ReviewError(f'Claude 검토가 {timeout}초 안에 끝나지 않았다', timed_out=True) from exc
    except OSError as exc:
        raise ReviewError('Claude 검토 명령을 실행하지 못했다') from exc
    if subscription_token and subscription_token in completed.stdout:
        raise ReviewError('Claude 검토 응답에 인증 정보가 포함됐다')
    try:
        response = json.loads(completed.stdout)
    except ValueError:
        response = None
    if not isinstance(response, dict):
        response = {}
    if completed.returncode or response.get('is_error') is True:
        reason = response.get('result') if response.get('is_error') is True else None
        detail = reason if isinstance(reason, str) and reason else completed.stderr or ''
        raise ReviewError(f'Claude 검토 실패 (종료 코드 {completed.returncode})',
                          failure='' if subscription_token else detail)
    if response.get('subtype') == 'success' and response.get('is_error') is False:
        denials = response.get('permission_denials')
        if denials:
            if isinstance(denials, list) and all(
                    isinstance(item, dict) and item.get('tool_name') in READ_TOOLS.split(',')
                    for item in denials):
                tools = ','.join(sorted({item['tool_name'] for item in denials}))
                raise ReadDenied(f'Claude가 검토 파일에 접근하지 못했다 ({tools})')
            raise ReviewError('Claude가 검토 파일에 접근하지 못했다')
        if schema is not None:
            result = response.get('structured_output')
            if isinstance(result, dict):
                return result
        else:
            output = response.get('result')
            if isinstance(output, str) and output.strip():
                return output.strip()
    raise ReviewError('Claude 검토 답변이 비어 있거나 형식이 잘못됐다')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--model', default='sonnet')
    parser.add_argument('--timeout', type=int, default=TIMEOUT)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args(argv)
    brief = sys.stdin.read()
    if not brief.strip():
        parser.error('검토 요청을 표준 입력으로 넘겨야 한다')
    try:
        result = review(args.root.resolve(), brief, model=args.model, timeout=args.timeout)
    except ReviewError as exc:
        print(exc, file=sys.stderr)
        return 1
    if args.out:
        args.out.write_text(result + '\n', encoding='utf-8')
    else:
        print(result)
    return 0


if __name__ == '__main__':
    sys.exit(main())

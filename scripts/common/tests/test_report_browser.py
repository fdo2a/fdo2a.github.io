from unittest.mock import MagicMock

import pytest

from scripts.common import report_browser as rb

pytest.importorskip('playwright.sync_api')


def test_obscura_first_and_no_retry_on_a_finding(monkeypatch):
    p = MagicMock()
    server = MagicMock()
    monkeypatch.setattr(rb, '_obscura', server)
    monkeypatch.setattr(rb, 'obscura_path', lambda: '/bin/obscura')
    with pytest.raises(OSError, match='reading page'):
        with rb.report_browser(p) as browser:
            assert browser is server.return_value.__enter__.return_value
            raise OSError('reading page')
    p.chromium.launch.assert_not_called()
    server.return_value.__exit__.assert_called_once()


@pytest.mark.parametrize('installed', [True, False])
def test_missing_or_broken_obscura_uses_chromium_once(monkeypatch, installed):
    p = MagicMock()
    monkeypatch.setattr(rb, 'obscura_path', lambda: '/bin/obscura' if installed else None)
    server = MagicMock()
    server.return_value.__enter__.side_effect = TimeoutError()
    monkeypatch.setattr(rb, '_obscura', server)
    with rb.report_browser(p) as browser:
        assert browser is p.chromium.launch.return_value.__enter__.return_value
    p.chromium.launch.assert_called_once()
    p.chromium.launch.return_value.__exit__.assert_called_once()


def test_restricted_mac_does_not_start_a_browser(monkeypatch):
    monkeypatch.setattr(rb.sys, 'platform', 'darwin')
    monkeypatch.setenv('CODEX_SANDBOX', 'seatbelt')
    p = MagicMock()
    with pytest.raises(RuntimeError, match='macOS'):
        with rb.report_browser(p):
            pytest.fail('restricted session')
    p.chromium.launch.assert_not_called()


def test_layout_detects_mobile_overflow_without_chromium(tmp_path, monkeypatch):
    if not rb.obscura_path():
        pytest.skip('Obscura is not installed')
    from playwright.sync_api import BrowserType
    from scripts.verify_post import layout_findings

    monkeypatch.setattr(BrowserType, 'launch', lambda *a: pytest.fail('unexpected Chromium'))
    post = tmp_path / '너비 검사.html'
    post.write_text('<!doctype html><div style="width:900px">wide</div>', encoding='utf-8')
    issues = layout_findings(post)
    assert len(issues) == 1 and '390px' in issues[0]
    post.write_text('<!doctype html><div style="width:1500px">wide</div>', encoding='utf-8')
    assert [s.split('px')[0] for s in layout_findings(post)] == ['390', '1280']


def test_incomplete_layout_is_not_a_post_finding(tmp_path, monkeypatch):
    from scripts import verify_post

    post = tmp_path / 'post.html'
    post.write_text('<!doctype html><p>test</p>')
    monkeypatch.setattr(verify_post, 'layout_findings', MagicMock(side_effect=RuntimeError('offline')))
    monkeypatch.setattr(rb.sys, 'argv', ['verify_post.py', str(post), '--before', str(post)])
    assert verify_post.main() == 2

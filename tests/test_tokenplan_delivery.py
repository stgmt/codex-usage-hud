"""The Windows HUD ships only as part of the Tokenplan plugin."""

from __future__ import annotations

from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from codex_usage_hud.cli_app import build_parser
from codex_usage_hud import daemon_runtime, loading_feedback
from codex_usage_hud.renderer_runtime import production_runtime_services
from codex_usage_hud.runtime_commands import handle_general_command


@pytest.mark.parametrize("argv", [[], ["--daemon"], ["--no-startup-prompt"]])
def test_tokenplan_windows_never_opens_a_loading_or_restart_window(monkeypatch, argv):
    monkeypatch.setattr(sys, "platform", "win32")
    args = build_parser().parse_args(argv)
    assert args.no_startup_prompt
    spawn = Mock()
    monkeypatch.setattr(loading_feedback.subprocess, "Popen", spawn)
    card = loading_feedback._create_loading_feedback(args, title="Codex", message="Waiting")
    card.start()
    assert not card.offer_codex_restart(title="Codex", message="Restart")
    spawn.assert_not_called()


@pytest.mark.parametrize('flag', ['--update', '--check-update'])
def test_standalone_update_is_not_a_cli_command(flag):
    parser = build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args([flag])
    assert exc.value.code == 2
    assert parser.parse_args(['--stop']).stop


@pytest.mark.parametrize('action', ['checkUpdate', 'installUpdate', 'updateAction'])
def test_old_renderer_cannot_check_download_or_launch_an_installer(action):
    ports = Mock()
    result = handle_general_command({'action': action}, ports)
    assert not ports.mock_calls
    assert result['kind'] == 'error'
    assert 'Tokenplan' in result['message']


def test_production_session_has_no_standalone_hud_updater():
    assert production_runtime_services().update_manager_factory() is None


def test_cancelled_launch_never_reaches_tray_providers_or_codex(monkeypatch, tmp_path):
    from contextlib import nullcontext
    from types import SimpleNamespace

    monkeypatch.setenv('CODEX_HOME', str(tmp_path))
    monkeypatch.setenv('TOKENPLAN_HUD_LAUNCH', 'a' * 32)
    services = Mock()
    services.lock_factory.return_value = nullcontext()
    services.create_tray.side_effect = AssertionError('cancelled launch reached tray')
    services.startup_decision.side_effect = AssertionError('cancelled launch reached Codex')
    assert daemon_runtime.run_daemon(SimpleNamespace(daemon_poll_ms=1000), services=services) != 0
    services.activate_providers.assert_not_called()
    services.create_tray.assert_not_called()
    services.startup_decision.assert_not_called()


def test_launch_permission_is_single_use(monkeypatch, tmp_path):
    ticket = 'b' * 32
    monkeypatch.setenv('CODEX_HOME', str(tmp_path))
    monkeypatch.setenv('TOKENPLAN_HUD_LAUNCH', ticket)
    pending = tmp_path / 'tokenplan' / 'hud' / (ticket + '.pending')
    pending.parent.mkdir(parents=True)
    pending.touch()
    assert daemon_runtime.claim_plugin_launch()
    assert not pending.exists() and pending.with_suffix('.claimed').exists()
    monkeypatch.setenv('TOKENPLAN_HUD_LAUNCH', ticket)
    assert not daemon_runtime.claim_plugin_launch()

@pytest.mark.skipif(sys.platform != "win32", reason="Windows packaged runtime")
def test_only_installed_hud_can_request_a_signed_plugin_update(tmp_path, monkeypatch):
    from codex_usage_hud import tokenplan_auth as auth
    from threading import Event

    home = tmp_path / "home"
    root = tmp_path / "Programs" / "TokenplanCodex"
    hud = home / "tokenplan" / "hud" / "codex-hud.exe"
    cli = root / "plugins" / "codex-desktop-tokenplan" / "dist" / "cli.js"
    node = root / "runtime" / "node.exe"
    for file in (node, cli, hud):
        file.parent.mkdir(parents=True)
        file.touch()
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("NODE_OPTIONS", "do-not-inherit")
    monkeypatch.setenv("TOKENPLAN_API_KEY", "do-not-inherit")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(hud))
    done = Event()
    # РИСК: подменён запуск CLI, загрузку выпуска проверяет комплект Windows.
    child = Mock(side_effect=lambda *a, **k: done.set())
    monkeypatch.setattr(auth.subprocess, "run", child)
    monkeypatch.setenv("TOKENPLAN_NO_UPDATE_CHECK", "1")
    auth.start_release_check()
    child.assert_not_called()
    monkeypatch.delenv("TOKENPLAN_NO_UPDATE_CHECK")
    auth.start_release_check()
    assert done.wait(3)
    args = child.call_args
    assert args.args[0] == [str(node), str(cli), "auto-update"]
    assert args.kwargs["shell"] is False
    assert "do-not-inherit" not in args.kwargs["env"].values()
    assert args.kwargs["env"]["CODEX_HOME"] == str(home)
    monkeypatch.setattr(sys, "executable", str(cli))
    auth._check_release()
    child.assert_called_once()

"""Tokenplan account controls from the renderer binding to the CLI boundary."""

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
from threading import Event
import time
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from codex_usage_hud import tokenplan_auth as auth, tokenplan_usage as usage
from codex_usage_hud.core.parser import ParsedSession
from codex_usage_hud.core.runtime_events import RuntimeEventBus
from codex_usage_hud.renderer_bridge import RendererBridgeCallbacks
from codex_usage_hud.renderer_cdp import bindings
from codex_usage_hud.renderer_client import RendererHudClient, SETTINGS_COMMAND_BINDING_NAME
from codex_usage_hud.renderer_event_loop import RendererLoopState
from codex_usage_hud.renderer_event_reduction import reduce_events
from codex_usage_hud.renderer_payload_builder import payload_from_snapshot
from codex_usage_hud.runtime_policies import RendererRuntimeSignals


@pytest.fixture
def account(tmp_path, monkeypatch):
    home = tmp_path / "codex home"
    credential = home / "tokenplan" / "credential.json"
    credential.parent.mkdir(parents=True)
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(usage, "_cache", {})
    monkeypatch.setattr(auth, "session", auth.TokenplanSession())
    # РИСК: граница шлюза подменена. Профиль, кэш и payload собирает реальный HUD.
    monkeypatch.setattr(usage, "_fetch", lambda c: {
        "available": True, "monthly": {"usedPercent": c["test_percent"]},
        "weekly": {"usedPercent": 1, "limitPercent": 50},
    })
    return credential


def _login(path: Path, percent: int = 20):
    path.write_text(json.dumps({
        "api_key": "test-not-for-renderer", "gateway_base": "https://gateway.invalid/v1",
        "token_id": "example-device", "test_percent": percent,
    }), encoding="utf-8")


def _status():
    return payload_from_snapshot(ParsedSession()).to_json()["tokenplan"]


def _command(action, status, request_id="tp-1-abc"):
    return {"action": action, "id": request_id, "createdAt": time.time_ns() // 1_000_000,
            "sessionKey": status["sessionKey"]}


def _bridge():
    events = RuntimeEventBus()
    signals = RendererRuntimeSignals()
    events.subscribe(signals.wake_for_runtime_event)
    callbacks = RendererBridgeCallbacks(
        signals=signals, active_session_tracker=None, attachment_estimator=None,
        connection_health=None, request_connection_health_light=lambda: None,
        request_active_session_refresh=signals.request_active_session_refresh,
        publish_event=events.publish,
    )
    client = RendererHudClient(enabled=False)
    callbacks.install(client)
    return callbacks, client._settings_command_binding, signals, events


def _drive_cdp(monkeypatch, binding, messages, url="app://-/index.html"):
    # РИСК: тестовый поток событий CDP вместо Electron. Вызов обрабатывает
    # тот же listener, включая проверку источника, фрейма и контекста.
    stream = iter([
        {"id": 1}, {"id": 2}, {"id": 3},
        {"id": 4, "result": {"frameTree": {"frame": {"id": "main", "url": url}}}},
        *messages,
    ])
    monkeypatch.setattr(binding, "_connect", lambda _: Mock())
    send = Mock()
    monkeypatch.setattr(binding, "_send_command", send)
    monkeypatch.setattr(bindings, "receive_message", lambda _: json.dumps(next(stream)))
    binding._run("ws://local.invalid")
    assert any(call.args[2] == "Page.getFrameTree" for call in send.call_args_list)


def _context(number, frame="main", origin="app://-", default=True):
    return {"method": "Runtime.executionContextCreated", "params": {"context": {
        "id": number, "origin": origin, "auxData": {"frameId": frame, "isDefault": default},
    }}}


def _called(number, command):
    return {"method": "Runtime.bindingCalled", "params": {
        "name": SETTINGS_COMMAND_BINDING_NAME, "executionContextId": number,
        "payload": json.dumps(command),
    }}


def test_only_main_desktop_world_can_send_account_actions(account, monkeypatch):
    bridge, binding, signals, _ = _bridge()
    submit = Mock()
    monkeypatch.setattr(auth.session, "submit", submit)
    request = _command("tokenplanLogin", _status())
    bridge.enqueue_command(request)
    _drive_cdp(monkeypatch, binding, [_context(1), _called(1, request)], "https://other.invalid/")
    _drive_cdp(monkeypatch, binding, [
        _called(1, request), _context(1, frame="child"), _called(1, request),
        _context(2, origin="https://other.invalid"), _called(2, request),
        _context(3, default=False), _called(3, request),
        _context(4), {"method": "Runtime.executionContextDestroyed", "params": {"executionContextId": 4}},
        _called(4, request), _context(5), {"method": "Runtime.executionContextsCleared"}, _called(5, request),
    ])
    submit.assert_not_called()
    assert signals.take_command() is None
    _drive_cdp(monkeypatch, binding, [_context(6), _called(6, request)])
    submit.assert_called_once_with(request, bridge._refresh_auth)


@pytest.mark.skipif(os.name != "nt", reason="Windows packaged runtime")
def test_login_uses_only_installed_runtime_and_wakes_renderer_without_key(account, monkeypatch):
    _, binding, signals, events = _bridge()
    root = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "TokenplanCodex"
    node = root / "runtime" / "node.exe"
    cli = root / "plugins" / "codex-desktop-tokenplan" / "dist" / "cli.js"
    for path in [node, cli]:
        path.parent.mkdir(parents=True)
        path.touch()
    for name in ("NODE_OPTIONS", "NODE_PATH", "TOKENPLAN_API_KEY", "TOKENPLAN_API_BASE", "TOKENPLAN_NO_BROWSER"):
        monkeypatch.setenv(name, "untrusted")
    ready, finish = Event(), Event()

    def login(args, **options):
        ready.set()
        if not finish.wait(5):
            return SimpleNamespace(returncode=1)
        _login(account)
        return SimpleNamespace(returncode=0)

    # РИСК: дочерняя CLI не запускается. Проверяем команду и итог после смены файла.
    child = Mock(side_effect=login)
    monkeypatch.setattr(auth.subprocess, "run", child)
    before = _status()
    assert before["authState"] == "signedOut" and not before["canLogout"]
    assert usage.tokenplan_refresh_at() is None
    request = _command("tokenplanLogin", before)
    try:
        _drive_cdp(monkeypatch, binding, [_context(10), _called(10, request)])
        assert ready.wait(2)
        assert _status()["authState"] == "busy"
        assert signals.command_refresh.is_set()
        events.drain()
        signals.command_refresh.clear()
        _drive_cdp(monkeypatch, binding, [_context(11), _called(11, request)])
    finally:
        finish.set()
    assert signals.command_refresh.wait(2)
    assert signals.take_command() is None
    updates = events.drain()
    assert [event.type for event in updates] == ["tokenplan_auth_changed"]
    assert reduce_events(RendererLoopState(), updates)[1].domains == {"currentSession"}
    after = _status()
    assert after["authState"] == "signedIn" and after["canLogout"]
    assert after["monthly"]["usedPercent"] == 20
    assert after["sessionKey"] != before["sessionKey"]
    assert hashlib.sha256(account.read_bytes()).hexdigest() not in json.dumps(after)
    assert "test-not-for-renderer" not in json.dumps(after)
    child.assert_called_once()
    args, options = child.call_args
    assert args[0] == [str(node), str(cli), "login", "--codex-home", str(account.parent.parent)]
    assert options["cwd"] == root and options["shell"] is False
    assert options["stdin"] == options["stderr"] == options["stdout"] == subprocess.DEVNULL
    assert options["env"]["TOKENPLAN_EXPECT_CREDENTIAL_SHA256"] == "none"
    assert "untrusted" not in options["env"].values()


def _wait_for(command):
    updates = []
    done = Event()

    def refresh():
        updates.append(_status())
        if len(updates) == 2:
            done.set()

    auth.session.submit(command, refresh)
    assert done.wait(3)
    assert updates[0]["authState"] == "busy"
    return updates[-1]


def test_logout_native_cancel_replay_and_account_changed_during_prompt(account, monkeypatch):
    _login(account)
    child = Mock()
    monkeypatch.setattr(auth, "_run_cli", child)
    monkeypatch.setattr(auth, "_codex_owner", lambda: 412)
    prompt = Mock(return_value=7)
    monkeypatch.setattr(auth, "ctypes", SimpleNamespace(windll=SimpleNamespace(user32=SimpleNamespace(MessageBoxW=prompt))))
    old = _status()
    request = _command("tokenplanLogout", old)
    newer = _wait_for(request)
    assert newer["canLogout"] and newer["sessionKey"] != old["sessionKey"]
    assert prompt.call_args.args[0] == 412  # Bound to Codex, never a hidden ownerless dialog.
    assert prompt.call_args.args[3] & 0x100  # «Нет» — ответ по умолчанию.
    # A previous nonce is stale even with a fresh ID. Reusing an accepted ID
    # with a fresh nonce must also be ignored.
    for bad in [
        {**request, "id": "fresh"}, {**request, "sessionKey": newer["sessionKey"]},
        {**_command("tokenplanLogout", newer, "late"), "createdAt": 1},
        {**_command("tokenplanLogout", newer, "other"), "cli": "injected"},
        _command("tokenplanLogin", newer, "wrong-action"),
    ]:
        auth.session.submit(bad, Mock())
    assert prompt.call_count == 1

    def switch_user(*_):
        _login(account, 77)
        return 6

    prompt.side_effect = switch_user
    current = _wait_for(_command("tokenplanLogout", newer, "changed"))
    assert current["monthly"]["usedPercent"] == 77
    assert current["sessionKey"] != newer["sessionKey"]
    child.assert_not_called()


@pytest.mark.parametrize("exit_code", [0, 5])
def test_logout_invalidates_usage_and_keeps_cli_result_private(account, monkeypatch, exit_code):
    _login(account)
    expected = hashlib.sha256(account.read_bytes()).hexdigest()
    monkeypatch.setattr(auth, "_confirm_logout", lambda: True)

    def cli(action, identity):
        assert action == "tokenplanLogout" and identity.digest == expected
        account.unlink()
        return exit_code

    monkeypatch.setattr(auth, "_run_cli", cli)
    previous = _status()
    status = _wait_for(_command("tokenplanLogout", previous))
    assert not status["canLogout"] and status["sessionKey"] != previous["sessionKey"]
    assert "monthly" not in status and "weekly" not in status
    assert usage.tokenplan_refresh_at() is None
    if exit_code == 5:
        assert "Отзыв" in status["authMessage"]
    else:
        assert status["authState"] == "signedOut"


def test_credential_change_during_read_refreshes_new_account_without_waiting_for_a_timer(account, monkeypatch):
    _login(account)

    def delayed(credential):
        if credential["test_percent"] == 20:
            _login(account, 77)
        return {"available": True, "monthly": {"usedPercent": credential["test_percent"]}}

    monkeypatch.setattr(usage, "_fetch", delayed)
    status = _status()
    assert status["authState"] == "signedIn" and status["sessionKey"]
    assert status["monthly"]["usedPercent"] == 77


def test_revoke_unavailable_and_inactive_are_distinct(account, monkeypatch):
    _login(account)
    monkeypatch.setattr(usage, "_fetch", lambda _: {"available": False, "error": "Нет подписки"})
    status = _status()
    assert status["authState"] == "signedIn" and status["canLogout"]
    usage.invalidate_usage()
    monkeypatch.setattr(usage, "_fetch", Mock(side_effect=TimeoutError("secret")))
    status = _status()
    assert status["authState"] == "error" and status["canLogout"]
    assert "secret" not in json.dumps(status)
    usage.invalidate_usage()
    denial = HTTPError("https://gateway.invalid", 401, "", {"Content-Type": "application/json"},
                       io.BytesIO(b'{"error":{"type":"new_api_error","message":"secret","code":""}}'))
    monkeypatch.setattr(usage, "_fetch", Mock(side_effect=denial))
    status = _status()
    assert status["authState"] == "signedOut" and not status["canLogout"]
    assert "secret" not in json.dumps(status)


@pytest.mark.parametrize("error", [1, 2, 3, 4, OSError("private-path")])
def test_cli_failures_are_safe_and_allow_retry(account, monkeypatch, error):
    monkeypatch.setattr(auth, "_run_cli", Mock(side_effect=error) if isinstance(error, Exception) else Mock(return_value=error))
    first = _status()
    result = _wait_for(_command("tokenplanLogin", first))
    assert result["authState"] == "error" and not result["canLogout"]
    assert result["authMessage"] and "private-path" not in json.dumps(result)
    assert first["sessionKey"] != result["sessionKey"]


@pytest.mark.parametrize(("exit_code", "hint"), [
    (1, "подтвердить выход"), (7, "временно недоступен"), (8, "файлы"),
])
def test_logout_specific_failures_are_reported_without_repeating_the_command(
    account, monkeypatch, caplog, exit_code, hint,
):
    _login(account)
    monkeypatch.setattr(auth, "_confirm_logout", lambda: True)
    child = Mock(return_value=exit_code)
    monkeypatch.setattr(auth, "_run_cli", child)
    status = _wait_for(_command("tokenplanLogout", _status()))
    child.assert_called_once()
    assert status["canLogout"] and hint in status["authMessage"]
    assert f"exit={exit_code}" in caplog.text
    for private in [str(account), "test-not-for-renderer", hashlib.sha256(account.read_bytes()).hexdigest()]:
        assert private not in caplog.text


@pytest.mark.parametrize("second_result", [0, 6])
def test_logout_retries_a_transport_failure_once_with_the_same_identity(account, monkeypatch, second_result):
    _login(account)
    identity = auth._Identity.read()
    confirm = Mock(return_value=True)
    monkeypatch.setattr(auth, "_confirm_logout", confirm)
    attempts = []

    # РИСК: вместо потери соединения реальной CLI воспроизводим только её код возврата.
    def run(action, current):
        attempts.append((action, current))
        if len(attempts) == 1:
            return 6
        if not second_result:
            account.unlink()
        return second_result

    monkeypatch.setattr(auth, "_run_cli", run)
    status = _wait_for(_command("tokenplanLogout", _status()))
    confirm.assert_called_once()
    assert attempts == [("tokenplanLogout", identity)] * 2
    if second_result:
        assert status["canLogout"] and "соединение" in status["authMessage"]
    else:
        assert status["authState"] == "signedOut" and not status["canLogout"]


@pytest.mark.parametrize("replacement", ["new-account", "signed-out", "no-key", "login"])
def test_transport_failure_never_repeats_a_login_or_logout_without_the_same_key(
    account, monkeypatch, replacement,
):
    action = "tokenplanLogin" if replacement == "login" else "tokenplanLogout"
    if action == "tokenplanLogout":
        _login(account)
        if replacement == "no-key":
            data = json.loads(account.read_bytes())
            account.write_text(json.dumps({**data, "api_key": "  "}), encoding="utf-8")
    monkeypatch.setattr(auth, "_confirm_logout", lambda: True)

    def run(*_):
        if replacement == "new-account":
            _login(account, 90)
        elif replacement == "signed-out":
            account.unlink()
        return 6

    child = Mock(side_effect=run)
    monkeypatch.setattr(auth, "_run_cli", child)
    status = _wait_for(_command(action, _status()))
    child.assert_called_once()
    if replacement == "new-account":
        assert status["authState"] == "signedIn" and status["monthly"]["usedPercent"] == 90
    if replacement == "signed-out":
        assert status["authState"] == "signedOut"


@pytest.mark.parametrize(("stage", "hint"), [
    ("confirmation", "подтверждение"), ("installation", "запустить"), ("timeout", "время"),
])
def test_confirm_launch_and_timeout_failures_are_safe_and_distinct(account, monkeypatch, caplog, stage, hint):
    _login(account)
    monkeypatch.setattr(auth, "_codex_owner", Mock(side_effect=OSError("private-path")))
    if stage != "confirmation":
        monkeypatch.setattr(auth, "_confirm_logout", lambda: True)
    if stage == "timeout":
        monkeypatch.setattr(auth, "_run_cli", Mock(side_effect=subprocess.TimeoutExpired("private-path", 600)))
    status = _wait_for(_command("tokenplanLogout", _status()))
    assert status["canLogout"] and hint in status["authMessage"].lower()
    assert "private-path" not in json.dumps(status) + caplog.text


def test_renderer_refresh_failure_and_slow_confirmation_do_not_prevent_logout(account, monkeypatch, caplog):
    _login(account)
    request = _command("tokenplanLogout", _status())
    done = Event()

    def confirm():
        # The age limit applies on receipt, never while Windows is waiting for Yes.
        monkeypatch.setattr(auth, "time", SimpleNamespace(time_ns=lambda: (request["createdAt"] + 65_000) * 1_000_000))
        return True

    def refresh():
        if not account.exists():
            done.set()
        raise RuntimeError("private-path")

    def logout(*_):
        account.unlink()
        return 0

    monkeypatch.setattr(auth, "_confirm_logout", confirm)
    monkeypatch.setattr(auth, "_run_cli", logout)
    auth.session.submit(request, refresh)
    assert done.wait(3)
    assert _status()["authState"] == "signedOut"
    assert "private-path" not in caplog.text

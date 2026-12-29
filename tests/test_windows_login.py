"""Shortcut vs. background launch, including the Windows login task."""

from contextlib import nullcontext
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock, call

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from codex_usage_hud import daemon_runtime as daemon, windows_login as login
from codex_usage_hud.cli_app import build_parser
from codex_usage_hud.daemon import ProcessSnapshot


def test_installer_ticket_never_requests_shortcut_handover(monkeypatch, tmp_path):
    directory = tmp_path / "tokenplan" / "hud"
    directory.mkdir(parents=True)
    ticket = "b" * 32
    (directory / (ticket + ".pending")).touch()
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setenv("TOKENPLAN_HUD_LAUNCH", ticket)
    args = build_parser().parse_args(["--daemon", "--open-desktop"])
    services = Mock()
    services.lock_factory.return_value = nullcontext()
    services.startup_decision.return_value = daemon.DaemonStartupDecision(daemon.DEFAULT_DAEMON_STARTUP_CANCEL)
    assert daemon.run_daemon(args, services=services) == 0
    assert not services.startup_decision.call_args.args[0].open_desktop
    assert (directory / (ticket + ".claimed")).is_file()
    services.launch.assert_not_called()


@pytest.mark.parametrize("shortcut,before,after,requested,launch,activate", [
    (True, (95,), (), True, True, False),
    (True, (95,), (95,), True, False, True),
    (True, (95,), (96,), True, False, True),
    (True, (95,), (95,), False, False, True),
    (True, (91, 95), (91, 95), False, False, True),
    (False, (95,), (95,), False, False, False),
    (True, (), (), False, True, False),
])
def test_shortcut_rechecks_desktop(monkeypatch, shortcut, before, after, requested, launch, activate):
    monkeypatch.setattr(sys, "platform", "win32")
    args = build_parser().parse_args(["--daemon"] + (["--open-desktop"] if shortcut else []))
    manager = Mock()
    manager.snapshot.side_effect = [ProcessSnapshot(bool(pids), pids) for pids in [before, after]]
    release, show = Mock(return_value=requested), Mock()
    monkeypatch.setattr(daemon, "release_login_instance", release)
    monkeypatch.setattr(daemon, "launch_codex_app", show)
    monkeypatch.setattr(daemon, "append_renderer_diagnostic", Mock())
    decision = daemon.daemon_startup_decision(args, manager)
    assert decision.launch_codex is launch
    assert decision.codex_was_running is (not launch)
    assert release.call_args_list == ([call(95)] if shortcut and before == (95,) else [])
    assert show.call_args_list == ([call(debugger=False)] if activate else [])


@pytest.mark.parametrize("accepted", [False, True])
def test_retry_after_second_scan_never_requests_another_exit(monkeypatch, accepted):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delenv("TOKENPLAN_HUD_LAUNCH", raising=False)
    args = build_parser().parse_args(["--daemon", "--open-desktop"])
    services = Mock()
    services.lock_factory.return_value = nullcontext()
    manager = services.manager_factory.return_value
    same = ProcessSnapshot(True, (95,))
    manager.snapshot.side_effect = [same, daemon.ProcessListenerError("scan"), same]
    services.startup_decision = daemon.daemon_startup_decision
    request, activate = Mock(return_value=accepted), Mock()
    monkeypatch.setattr(daemon, "release_login_instance", request)
    monkeypatch.setattr(daemon, "launch_codex_app", activate)
    monkeypatch.setattr(daemon, "append_renderer_diagnostic", Mock())
    manager.wait_for_codex.side_effect = KeyboardInterrupt
    assert daemon.run_daemon(args, services=services) == 130
    request.assert_called_once_with(95)
    activate.assert_called_once_with(debugger=False)
    services.launch.assert_not_called()


@pytest.mark.parametrize("stamp", [None, 0, OSError(), subprocess.TimeoutExpired("audit", 10)])
def test_missing_identity_never_requests_exit(monkeypatch, stamp):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(login, "_login_stamp", Mock(side_effect=[stamp]))
    exit_request = Mock()
    monkeypatch.setattr(login, "_request_exit", exit_request)
    assert not login.release_login_instance(95)
    exit_request.assert_not_called()


@pytest.mark.parametrize("register,windowless,status,ok", [
    (5, True, 0, False),
    (0, False, 0, False),
    (0, True, 0, True),
    (0, True, 350, False),
])
def test_restart_manager_bound_to_one_exact_instance(monkeypatch, register, windowless, status, ok):
    rm = Mock()
    rm.RmStartSession.return_value = 0
    rm.RmRegisterResources.return_value = register
    rm.RmShutdown.return_value = status
    monkeypatch.setattr(login.ctypes, "WinDLL", Mock(return_value=rm), raising=False)
    monkeypatch.setattr(login, "_windowless", Mock(return_value=windowless))
    stamp = 134456712389123457
    assert login._request_exit(95, stamp) is ok
    session, files, paths, count, ref, services, names = rm.RmRegisterResources.call_args.args
    assert (files, paths, count, services, names) == (0, None, 1, 0, None)
    app = ref._obj
    assert app.pid == 95
    assert app.created.dwHighDateTime << 32 | app.created.dwLowDateTime == stamp
    if register == 0 and windowless:
        rm.RmShutdown.assert_called_once_with(session, 0, None)
    else:
        rm.RmShutdown.assert_not_called()
    rm.RmEndSession.assert_called_once_with(session)


@pytest.mark.skipif(sys.platform != "win32", reason="Uses Windows PowerShell")
def test_only_hidden_store_login_returns_identity():
    # Exercise the actual PowerShell conditions against inert process records.
    # No Restart Manager or real Desktop is called here.
    cases = r"""
    $env:TOKENPLAN_DESKTOP_PID = '95'
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $path = 'C:\Store\app\ChatGPT.exe'
    $root = @{ Path=$path; MainWindowHandle=0; StartTime=[datetime]::Now.AddSeconds(-10); SessionId=1 }
    $shell = @{ Path="$env:SystemRoot\System32\sihost.exe"; StartTime=[datetime]::Now.AddSeconds(-15); SessionId=1 }
    $rowData = @{ ParentProcessId=22; ExecutablePath=$path; CommandLine=('"' + $path + '" ') }
    function Get-AppxPackage { @{PackageFamilyName='OpenAI.Codex_2p2nqsd0c76g0';InstallLocation='C:\Store'} }
    $log = @{CreationTimeUtc=[datetime]::UtcNow;Length=100;FullName='fixture';Name='codex-desktop-start-95-t0-i1-131411-0.log';Attributes=0}
    $events = 'rendererWindowVisible=false rendererWindowFocused=false'
    function Get-ChildItem { $log }
    function Get-Content { $events }
    function Get-ItemProperty { @{State=$state} }
    function Get-CimInstance { $rowData }
    function Invoke-CimMethod { @{ReturnValue=0;Sid=$sid} }
    function Get-Process($Id) { if($Id -eq 22){$shell} elseif($Id -eq 95){$root} else {@{SessionId=1}} }
    $state=2
    """
    for change in (
        "", "$state=1", "$root.MainWindowHandle=1", "$root.SessionId=2", "$sid='foreign'",
        "$rowData.CommandLine+='--type=renderer'", "$rowData.CommandLine+='--remote-debugging-port=1'",
        r"$root.Path='C:\fake\ChatGPT.exe'", "$shell.Path='other.exe'",
        "$shell.StartTime=[datetime]::Now.AddMinutes(-4)",
        "$root.StartTime=[datetime]::Now.AddMinutes(-6); $shell.StartTime=$root.StartTime",
        "$events='rendererWindowVisible=true ' + $events", "$events+=' windowFocused=true'",
        "$events=''", "$log.Name='rolled-1.log'", "$log=@($log,$log)",
        "$log.CreationTimeUtc=[datetime]::UtcNow.AddDays(-1)",
    ):
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", cases + change + login._LOGIN],
            capture_output=True, timeout=15,
        )
        assert result.returncode == int(bool(change)), (change, result.stderr)
        assert not result.stderr, (change, result.stderr)
        assert result.stdout.strip().isdigit() is (not change), change

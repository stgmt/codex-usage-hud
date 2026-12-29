"""Ordinary Windows launch, panel commands and available composer space."""
from contextlib import nullcontext
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from codex_usage_hud import daemon_runtime, native_panel as panel
from codex_usage_hud.cli_app import build_parser
from codex_usage_hud.daemon import ProcessSnapshot
from codex_usage_hud.instance_lock import HudMutexBusyError


@pytest.mark.parametrize("used,limit,remaining", [
    (0, 50, "100%"), (10.01, 50, "79%"), (49.8, 50, "<1%"), (57, 50, "0%"),
    (-1, 50, "—"), (0, 0, "—"), (None, 50, "—"), (True, 50, "—"),
])
def test_weekly_remaining(used, limit, remaining):
    assert panel.remaining({"usedPercent":used, "limitPercent":limit}) == remaining


def test_status_is_bound_to_account_and_has_no_profile_data():
    snapshot = dict(authState="signedIn", sessionKey="not-for-ui", canLogout=True, available=True,
                    plan="private", weekly=dict(usedPercent=13, limitPercent=50),
                    monthly=dict(usedPercent=39, limitPercent=100))
    fields = panel.presentation(snapshot)
    assert fields[:3] == ("нед. 74%  ·  мес. 61%", "-", "logout")
    assert "private" not in repr(fields) and "not-for-ui" not in repr(fields)
    assert panel.presentation(dict(snapshot, available=False, error="Не удалось"))[1] == "-"
    assert panel.presentation(dict(snapshot, authState="busy"))[1:3] == ("-", "-")


@pytest.mark.parametrize("logged_in", [False, True])
def test_activation_dispatches_only_the_current_action(logged_in):
    state = dict(authState="signedIn" if logged_in else "signedOut",
                 sessionKey="current", canLogout=logged_in,
                 error="Нет подписки" if logged_in else "Вход отозван")
    assert panel.presentation(state)[:2] == ("Активировать Токенплан", "billing" if logged_in else "login")
    session, refresh = Mock(), Mock()
    with patch.object(os, "startfile", create=True) as open_plan:
        for request in ("old login", "old billing", "old logout", "new -", "new arbitrary",
                        "new login" if logged_in else "new billing"):
            panel.dispatch(request, "new", state, session, refresh)
        assert not session.mock_calls and not open_plan.mock_calls
        if logged_in:
            panel.dispatch("new billing", "new", state, session, refresh)
            open_plan.assert_called_once_with("https://tokenplan.aipomogator.ru/#plans")
            assert not session.mock_calls
            open_plan.side_effect = OSError("private")
            failure = panel.dispatch("new billing", "new", state, session, refresh)
            assert "Не удалось открыть тарифы" in failure and "private" not in failure
        action = "logout" if logged_in else "login"
        panel.dispatch("new "+action, "new", state, session, refresh)
        args, callback = session.submit.call_args.args
        assert args["sessionKey"] == "current" and callback == refresh
        assert args["action"] == ("tokenplanLogout" if logged_in else "tokenplanLogin")


@pytest.mark.parametrize("found,expected", [(True, False), (False, True)])
def test_setup_activates_once_without_owning_any_future_session(monkeypatch, tmp_path, found, expected):
    pending = tmp_path / "tokenplan/hud" / ("a"*32 + ".pending")
    pending.parent.mkdir(parents=True)
    pending.touch()
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setenv("TOKENPLAN_HUD_LAUNCH", "a"*32)
    monkeypatch.setenv("TOKENPLAN_DESKTOP_OWNER", "91:8123456789")
    services = Mock()
    services.manager_factory.return_value.snapshot.return_value = ProcessSnapshot(found)
    services.launch.return_value = True
    args = build_parser().parse_args(["--daemon", "--native-panel"])
    with patch.object(panel, "_present") as show:
        assert daemon_runtime.run_daemon(args, services=services) == 0
        assert pending.with_suffix(".claimed").exists()
        services.lock_factory.assert_not_called()
        show.assert_not_called()
    if expected:
        services.launch.assert_called_once_with(debugger=False)
    else:
        services.launch.assert_not_called()


@pytest.mark.parametrize("identity", ["", "95", "0:1", "95:0", "-1:45", "9999999999:10"])
def test_worker_without_matching_instance_cannot_acquire_a_session(monkeypatch, identity):
    monkeypatch.setenv("TOKENPLAN_DESKTOP_OWNER", identity)
    services = Mock()
    assert panel.watch_desktop(Mock(), Mock(), services, installer=False) == 2
    services.lock_factory.assert_not_called()
    services.launch.assert_not_called()


@pytest.mark.parametrize("exited", [True, False])
def test_fast_profile_switch_only_the_new_worker_acquires_its_target(monkeypatch, exited):
    monkeypatch.delenv("TOKENPLAN_HUD_LAUNCH", raising=False)
    monkeypatch.setenv("TOKENPLAN_DESKTOP_OWNER", "93:8123456789")
    services = Mock()
    services.lock_factory.side_effect = [HudMutexBusyError("previous"), nullcontext()]
    alive = True
    def matches(pid, stamp):
        assert (pid, stamp) == (93, 8123456789)
        return alive
    def wait(delay):
        nonlocal alive
        if exited:
            alive = False
        return False
    def present(pid, stamp, shutdown, session):
        nonlocal alive
        assert matches(pid, stamp)
        alive = False
    monkeypatch.setattr(panel, "_same_process", matches)
    monkeypatch.setattr(panel.tokenplan_auth, "start_release_check", Mock())
    show = Mock(side_effect=present)
    monkeypatch.setattr(panel, "_present", show)
    args = build_parser().parse_args(["--daemon", "--native-panel"])
    with patch.object(daemon_runtime, "ShutdownCoordinator") as ctor:
        ctor.return_value.wait.side_effect = wait
        ctor.return_value.is_requested.return_value = False
        assert daemon_runtime.run_daemon(args, services=services) == 0
    assert show.call_count == int(not exited)
    assert services.lock_factory.call_count == (1 if exited else 2)
    services.launch.assert_not_called()
    services.manager_factory.return_value.snapshot.assert_not_called()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows process creation time")
def test_live_process_creation_time(tmp_path):
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    stamp = int(subprocess.check_output([str(powershell), "-NoProfile", "-NonInteractive",
        "-Command", f"(Get-Process -Id {os.getpid()}).StartTime.ToFileTimeUtc()"], timeout=10))
    assert panel._same_process(os.getpid(), stamp)
    assert not panel._same_process(os.getpid(), stamp+1)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop control")
def test_real_windows_control_geometry(tmp_path):
    framework = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319"
    check = tmp_path / "Check.cs"
    target = tmp_path / "Check.exe"
    check.write_text("""
using System;
using System.Drawing;
class Check {
    static int Main() {
        var box = new Rectangle(165,550,262,32);
        // A restored tray window can cover its own visible, correctly sized panel.
        // A different app, a menu, or an already exposed panel must keep its order.
        var host = (IntPtr)31;
        var panel = (IntPtr)41;
        var other = (IntPtr)59;
        if (!ComposerPanel.ShouldRestoreOrder(host, host, host, false) ||
             ComposerPanel.ShouldRestoreOrder(host, host, panel, false) ||
             ComposerPanel.ShouldRestoreOrder(host, other, host, false) ||
             ComposerPanel.ShouldRestoreOrder(host, host, other, false) ||
             ComposerPanel.ShouldRestoreOrder(host, host, host, true) ||
             ComposerPanel.ShouldRestoreOrder(host, host, IntPtr.Zero, false)) return 5;
        var press = new ComposerPanel.ClickIntent("n1", "login", (IntPtr)1, box);
        if (press.Matches("n2", (IntPtr)1, box) || press.Matches("n1", (IntPtr)2, box) ||
            press.Matches("n1", (IntPtr)1, Rectangle.Empty) ||
            !press.Matches("n1", (IntPtr)1, box) || press.ActionName != "login") return 4;
        foreach (var size in new[]{24,32,40,48,64}) {
            for (int space = 0; space <= 800; space++) {
                var model = new Rectangle(420,420,210,size);
                var rect = ComposerPanel.Gap(420-space,model);
                if (rect.IsEmpty) {
                    if (space >= 2*size) return 1;
                } else if (rect.IntersectsWith(model) || rect.Left < 420-space ||
                           rect.Top != model.Top || rect.Height != size || rect.Width < size) return 2;
            }
        }
        return ComposerPanel.Gap(int.MinValue,new Rectangle(0,0,133,30)).IsEmpty ? 0 : 3;
    }
}
""")
    source = Path(panel.__file__).with_name("ComposerPanel.cs")
    subprocess.run([str(framework / "csc.exe"), "/nologo", "/main:Check", "/codepage:65001",
                    "/out:"+str(target), "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll",
                    *["/r:"+str(framework / "WPF" / (name+".dll"))
                      for name in ("UIAutomationClient", "UIAutomationTypes", "WindowsBase")],
                    str(source), str(check)], check=True)
    subprocess.run([str(target)], check=True, timeout=15)
    helper = tmp_path / "ComposerPanel.exe"
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    from build_exe import build_composer_panel
    build_composer_panel(helper)
    for pid in (os.getpid(), 2147483647):
        subprocess.run([str(helper), str(pid), "1"], check=True, timeout=10)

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
from codex_usage_hud.daemon import ProcessListenerError, ProcessSnapshot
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


@pytest.mark.parametrize("installer,initial,expected", [
    (True, (), True), (False, (), False), (True, (98,), False), (False, (98,), False),
    (False, (98, 99), False),
])
def test_only_setup_can_open_an_absent_desktop(monkeypatch, installer, initial, expected):
    services, manager, shutdown = Mock(), Mock(), Mock()
    manager.snapshot.side_effect = [
        ProcessListenerError("scan"), ProcessSnapshot(bool(initial), initial),
        ProcessSnapshot(True, (98,)), ProcessSnapshot(True, (99,)),
    ]
    shutdown.is_requested.return_value = False
    shutdown.wait.side_effect = [False, False, False, True]
    show, update = Mock(), Mock()
    monkeypatch.setattr(panel, "_present", show)
    monkeypatch.setattr(panel.tokenplan_auth, "start_release_check", update)
    assert panel.watch_desktop(manager, shutdown, services, installer=installer) == 0
    if expected:
        services.launch.assert_called_once_with(debugger=False)
    else:
        services.launch.assert_not_called()
    services.restart_codex.assert_not_called()
    expected_pids = [98, 98] if initial == (98,) else [98] if installer else []
    assert [c.args[0] for c in show.call_args_list] == expected_pids
    assert update.call_count == int(bool(expected_pids))


def test_desktop_exit_releases_the_observer_before_another_profile(monkeypatch):
    manager, shutdown, services = Mock(), Mock(), Mock()
    manager.snapshot.side_effect = [
        ProcessSnapshot(True, (91,)), ProcessSnapshot(False), ProcessSnapshot(True, (93,))]
    shutdown.is_requested.return_value = False
    shutdown.wait.return_value = False
    show = Mock()
    monkeypatch.setattr(panel, "_present", show)
    monkeypatch.setattr(panel.tokenplan_auth, "start_release_check", Mock())
    assert panel.watch_desktop(manager, shutdown, services, installer=False) == 0
    assert [c.args[0] for c in show.call_args_list] == [91]
    services.launch.assert_not_called()


@pytest.mark.parametrize("ticket", [True, False])
def test_worker_and_installer_share_one_daemon(monkeypatch, tmp_path, ticket):
    args = build_parser().parse_args(["--daemon", "--native-panel"])
    monkeypatch.delenv("TOKENPLAN_HUD_LAUNCH", raising=False)
    if ticket:
        pending = tmp_path / "tokenplan/hud" / ("a"*32 + ".pending")
        pending.parent.mkdir(parents=True)
        pending.touch()
        monkeypatch.setenv("CODEX_HOME", str(tmp_path))
        monkeypatch.setenv("TOKENPLAN_HUD_LAUNCH", "a"*32)
    services = Mock()
    services.lock_factory.return_value = nullcontext()
    with patch.object(panel, "watch_desktop", return_value=0) as watch:
        assert daemon_runtime.run_daemon(args, services=services) == 0
        assert watch.call_args.kwargs["installer"] == ticket
        if ticket:
            assert pending.with_suffix(".claimed").exists()
        services.lock_factory.side_effect = HudMutexBusyError("occupied")
        assert daemon_runtime.run_daemon(args, services=services) == 0
        assert watch.call_count == 1
        services.launch.assert_not_called()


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
        subprocess.run([str(helper), str(pid)], check=True, timeout=10)

"""Handle Windows starting the Store app in the tray before the user's shortcut."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys


# The package has a login task with no arguments. A manual launch, a helper,
# another login session, or a Desktop already using CDP is not this task.
_LOGIN = r"""
$ErrorActionPreference = 'Stop'
$id = [int]$env:TOKENPLAN_DESKTOP_PID
$pkg = Get-AppxPackage OpenAI.Codex
if ($pkg.PackageFamilyName -ne 'OpenAI.Codex_2p2nqsd0c76g0') {exit 1}
$key = 'HKCU:\Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\SystemAppData\' + $pkg.PackageFamilyName + '\App'
if ((Get-ItemProperty $key).State -ne 2) {exit 1}
$app = Get-Process -Id $id
$stamp = $app.StartTime.ToFileTimeUtc()
# Do not mistake a session sent back to the tray later in the day for login.
if (([DateTime]::UtcNow - $app.StartTime.ToUniversalTime()).TotalSeconds -gt 300) {exit 1}
$session = (Get-Process -Id $PID).SessionId
$dir = $pkg.InstallLocation + '\app\'
if ($session -le 0 -or $app.SessionId -ne $session -or $app.MainWindowHandle -ne 0 -or
    $app.Path -notin @(($dir+'ChatGPT.exe'), ($dir+'Codex.exe'))) {exit 1}
$row = Get-CimInstance Win32_Process -Filter "ProcessId=$id"
if ($row.ExecutablePath -ne $app.Path -or $row.CommandLine.Trim().Trim('"') -ne $app.Path) {exit 1}
$owner = Invoke-CimMethod -InputObject $row -MethodName GetOwnerSid
if ($owner.ReturnValue -ne 0 -or $owner.Sid -ne [Security.Principal.WindowsIdentity]::GetCurrent().User.Value) {exit 1}
$shell = Get-Process -Id $row.ParentProcessId
$delta = ($app.StartTime.ToUniversalTime() - $shell.StartTime.ToUniversalTime()).TotalSeconds
if ($shell.SessionId -ne $session -or $shell.Path -ne "$env:SystemRoot\System32\sihost.exe" -or
    $delta -lt 0 -or $delta -gt 90) {exit 1}
# A session the user sent back to the tray can have the same PID and no
# visible windows. Require Desktop's own hidden renderer observations since
# launch. Never return log contents. Missing, rolled or ambiguous logs veto.
$folder = Join-Path $env:LOCALAPPDATA ('Packages\' + $pkg.PackageFamilyName + '\LocalCache\Local\Codex\Logs\' + $app.StartTime.ToString('yyyy\\MM\\dd'))
$files = @(Get-ChildItem -LiteralPath $folder -File -Filter "codex-desktop-*-$id-t0-*.log" |
    Where-Object { $_.CreationTimeUtc -ge $app.StartTime.ToUniversalTime() })
if ($files.Count -ne 1 -or $files[0].Name -notmatch '-t0-i1-\d{6}-0\.log$' -or
    $files[0].Length -gt 4194304 -or ($files[0].Attributes -band [IO.FileAttributes]::ReparsePoint)) {exit 1}
$history = Get-Content -LiteralPath $files[0].FullName -Raw
if ($history -notmatch '\brendererWindowVisible=false\b' -or
    $history -notmatch '\brendererWindowFocused=false\b' -or
    $history -match '\b(rendererWindowVisible|rendererWindowFocused|windowFocused)=(?!false\b)') {exit 1}
$app = Get-Process -Id $id
if ($app.StartTime.ToFileTimeUtc() -ne $stamp -or $app.MainWindowHandle -ne 0) {exit 1}
$stamp
"""


def _login_stamp(pid: int) -> int | None:
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run(
        [str(shell), "-NoProfile", "-NonInteractive", "-Command", _LOGIN],
        env={**os.environ, "TOKENPLAN_DESKTOP_PID": str(pid)},
        capture_output=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    stamp = result.stdout.strip()
    if result.returncode or not stamp.isdigit() or len(stamp) > 18:
        return None
    return int(stamp) or None


def _windowless(pid: int) -> bool:
    # MainWindowHandle may be cached. Recheck all top-level windows immediately
    # before the request. Minimized windows still belong to the user.
    user = ctypes.WinDLL("user32", winmode=0x800)
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback
    def check(hwnd, _):
        owner = wintypes.DWORD()
        handle = wintypes.HWND(hwnd)
        if not user.GetWindowThreadProcessId(handle, ctypes.byref(owner)):
            return False
        return owner.value != pid or not (user.IsWindowVisible(handle) or user.IsIconic(handle))

    return bool(user.EnumWindows(check, 0))


class _App(ctypes.Structure):
    _fields_ = [("pid", wintypes.DWORD), ("created", wintypes.FILETIME)]


def _request_exit(pid: int, stamp: int) -> bool:
    # As in the installer, bind the request to one PID and its creation time.
    # No force flag, process termination or retry if the application refuses.
    rm = ctypes.WinDLL("rstrtmgr", winmode=0x800)
    session = wintypes.DWORD()
    process = _App(pid, wintypes.FILETIME(stamp & 0xFFFFFFFF, stamp >> 32))
    if rm.RmStartSession(ctypes.byref(session), 0, ctypes.create_unicode_buffer(33)):
        return False
    try:
        if rm.RmRegisterResources(session, 0, None, 1, ctypes.byref(process), 0, None):
            return False
        return _windowless(pid) and rm.RmShutdown(session, 0, None) == 0
    finally:
        rm.RmEndSession(session)


def release_login_instance(pid: int) -> bool:
    """A successful request still requires a new process scan before launch."""
    if sys.platform != "win32" or not 0 < pid <= 0x7FFFFFFF:
        return False
    try:
        stamp = _login_stamp(pid)
        return bool(stamp and _request_exit(pid, stamp))
    except (KeyError, OSError, subprocess.SubprocessError):
        return False

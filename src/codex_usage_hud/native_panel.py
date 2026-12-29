"""Windows host for a normal Desktop launch, including a login to the tray."""

from __future__ import annotations

import base64
import ctypes
import math
import os
from pathlib import Path
import queue
import re
import secrets
import subprocess
import threading
import time

from . import tokenplan_auth
from .daemon import ProcessListenerError
from .instance_lock import HudAlreadyRunningError

_PLANS = "https://tokenplan.aipomogator.ru/#plans"
_ACTIVATE = "Активировать Токенплан"


def remaining(window, limit=None):
    if not isinstance(window, dict):
        return "—"
    used = window.get("usedPercent")
    if limit is None:
        limit = window.get("limitPercent")
    if (type(used) not in (int, float) or not math.isfinite(used) or used < 0
            or type(limit) not in (int, float) or not math.isfinite(limit) or limit <= 0):
        return "—"
    left = max(0, 100 - 100 * used / limit)
    return "<1%" if 0 < left < 1 else f"{math.floor(left)}%"


def presentation(snapshot):
    """Send only the strings and actions required for this frame."""
    state = snapshot.get("authState")
    hint = str(snapshot.get("authMessage", ""))
    account = "logout" if snapshot.get("canLogout") else "login"
    if state == "busy" or not snapshot.get("sessionKey"):
        return "Подождите…", "-", "-", hint
    if state == "signedOut" or account == "login":
        return _ACTIVATE, "login", "login", hint
    if snapshot.get("error") == "Нет подписки":
        return _ACTIVATE, "billing", account, hint
    if not snapshot.get("available"):
        return "Токенплан", "-", account, hint
    week = remaining(snapshot.get("weekly"))
    month = remaining(snapshot.get("monthly"), 100)
    return (f"нед. {week}  ·  мес. {month}", "-", account,
            hint or f"Осталось на неделю {week}, на месяц {month}")


def dispatch(request, nonce, snapshot, session, refresh):
    parts = request.split()
    if len(parts) != 2 or parts[0] != nonce or parts[1] == "-":
        return
    action = parts[1]
    if action not in presentation(snapshot)[1:3]:
        return
    if action == "billing":
        try:
            os.startfile(_PLANS)
            return ""
        except OSError:
            return "Не удалось открыть тарифы. Повторите попытку."
    session.submit({
        "action": "tokenplanLogout" if action == "logout" else "tokenplanLogin",
        "sessionKey": snapshot["sessionKey"],
        "id": secrets.token_hex(16),
        "createdAt": time.time_ns() // 1_000_000,
    }, refresh)


def _events(stream, events):
    try:
        for line in stream:
            events.put(line.strip())
    finally:
        events.put(None)


def _present(pid, stamp, shutdown, session):
    executable = Path(__file__).with_name("ComposerPanel.exe")
    events = queue.Queue()
    pending = threading.Event()
    with subprocess.Popen(
        [str(executable), str(pid), str(stamp)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, encoding="ascii",
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as child:
        threading.Thread(target=_events, args=(child.stdout, events), daemon=True).start()
        previous, deadline, billing_after = None, 0.0, 0.0
        error, error_until = "", 0.0
        try:
            while not shutdown.is_requested() and child.poll() is None:
                if pending.is_set() or time.monotonic() >= deadline:
                    pending.clear()
                    snapshot = session.snapshot()
                    fields = presentation(snapshot)
                    if error and time.monotonic() < error_until and fields[1] == "billing":
                        fields = ("Открыть тарифы ещё раз", fields[1], fields[2], error)
                    revision = snapshot.get("sessionKey"), fields
                    if revision != previous:
                        nonce = secrets.token_hex(16)
                        payload = "\t".join((nonce, *fields)).encode("utf-8")
                        child.stdin.write(base64.b64encode(payload).decode("ascii") + "\n")
                        child.stdin.flush()
                        previous = revision
                    deadline = time.monotonic() + 1
                try:
                    request = events.get(timeout=0.25)
                except queue.Empty:
                    continue
                if request is None:
                    break
                if request == nonce + " billing" and time.monotonic() < billing_after:
                    continue
                result = dispatch(request, nonce, snapshot, session, pending.set)
                if result is not None:
                    billing_after = time.monotonic() + 1.5
                    error, error_until = result, time.monotonic() + 15
                    pending.set()
        finally:
            try:
                child.stdin.close()
                child.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                # Only this disposable control is ours. Never terminate Codex.
                child.terminate()


def _same_process(pid, stamp):
    """Match the Windows creation FILETIME acquired by the installed adapter."""
    api = ctypes.WinDLL("kernel32", winmode=0x800)
    api.OpenProcess.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(api.OpenProcess(0x1000, False, pid))
    if not handle:
        return False
    try:
        times = [ctypes.c_ulonglong() for _ in range(4)]
        ok = api.GetProcessTimes(handle, *(ctypes.byref(t) for t in times))
        status = ctypes.c_uint()
        return bool(ok and times[0].value == stamp and api.GetExitCodeProcess(
            handle, ctypes.byref(status)) and status.value == 259)
    finally:
        api.CloseHandle(handle)


def watch_desktop(manager, shutdown, services, *, installer):
    """Setup opens the app. Only the registered adapter can attach a profile."""
    if installer:
        try:
            if manager.snapshot().found:
                return 0
            return 0 if services.launch(debugger=False) else 2
        except (OSError, ProcessListenerError):
            return 2
    target = os.environ.get("TOKENPLAN_DESKTOP_OWNER", "")
    if not re.fullmatch(r"[1-9]\d{0,9}:[1-9]\d{0,17}", target):
        return 2
    pid, stamp = map(int, target.split(":"))
    if pid > 0x7fffffff:
        return 2
    # The preceding observer may still be waiting for its last usage read.
    # A new worker retries the mutex only for its own original instance.
    until = time.monotonic() + 16
    while _same_process(pid, stamp) and not shutdown.is_requested():
        try:
            with services.lock_factory():
                if not _same_process(pid, stamp):
                    return 0
                session = tokenplan_auth.TokenplanSession()
                tokenplan_auth.start_release_check()
                services.append_diagnostic("desktop_panel_observed", primary_pid=pid)
                delay = 0.25
                while _same_process(pid, stamp) and not shutdown.is_requested():
                    try:
                        _present(pid, stamp, shutdown, session)
                    except OSError:
                        services.append_diagnostic("desktop_panel_unavailable")
                    if not _same_process(pid, stamp) or shutdown.wait(delay):
                        break
                    delay = min(3, 2 * delay)
                return 0
        except HudAlreadyRunningError:
            if time.monotonic() >= until or shutdown.wait(0.25):
                break
    return 0

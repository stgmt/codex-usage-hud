"""Local Tokenplan sign-in/out for the installed Windows HUD."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
import ctypes
from dataclasses import dataclass
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import threading
import time

from . import tokenplan_usage


COMMANDS = {"tokenplanLogin": "login", "tokenplanLogout": "logout"}
_FIELDS = {"action", "id", "createdAt", "sessionKey"}
_logger = logging.getLogger("codex_usage_hud.daemon.tokenplan_auth")
_LAUNCH_FAILED = "Не удалось запустить плагин. Проверьте установку Токенплана."
_TRANSPORT_ERROR = 6
_MESSAGES = {
    2: "Обновите плагин Tokenplan.",
    3: "Данные входа изменились или заняты.",
    4: "Вход отменён или время ожидания истекло.",
    5: "Выполнен выход на этом компьютере. Отзыв ключа не подтверждён.",
    _TRANSPORT_ERROR: "Нет ответа от Токенплана. Проверьте соединение и повторите попытку.",
    7: "Токенплан временно недоступен. Повторите попытку позже.",
    8: "Не удалось изменить файлы профиля. Проверьте права доступа и повторите попытку.",
}


@dataclass(frozen=True)
class _Identity:
    home: Path
    digest: str

    @classmethod
    def read(cls, *, require_key: bool = False) -> _Identity:
        path = tokenplan_usage._credential_path().absolute()
        try:
            raw = path.read_bytes()
            if require_key:
                data = json.loads(raw)
                key = data.get("api_key") if isinstance(data, dict) else None
                if not isinstance(key, str) or not key.strip():
                    return cls(path.parent.parent, "")
            digest = hashlib.sha256(raw).hexdigest()
        except FileNotFoundError:
            digest = "" if require_key else "none"
        except (OSError, ValueError):
            digest = ""
        return cls(path.parent.parent, digest)


def _codex_owner():
    from .platforms.windows import WindowsPlatform

    window = WindowsPlatform()._find_codex_window()
    if not window:
        raise OSError("Codex window unavailable")
    return ctypes.c_void_p(window)


def _confirm_logout() -> bool:
    # MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2 | MB_SETFOREGROUND.
    # Closing the dialog, the default answer and a failed prompt all cancel.
    answer = ctypes.windll.user32.MessageBoxW(
        _codex_owner(),
        "Выйти из Tokenplan на этом компьютере?\nПодписка и вход на других устройствах сохранятся.",
        "Tokenplan",
        0x00010124,
    )
    if not answer:
        raise OSError("Confirmation unavailable")
    return answer == 6


def _installed_cli(home: Path) -> tuple[Path, Path, Path, dict[str, str]]:
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    if os.name != "nt" or not local.is_absolute() or local.drive.startswith("\\\\"):
        raise OSError("Windows installation required")
    root = local.resolve(strict=True) / "Programs" / "TokenplanCodex"
    node = root / "runtime" / "node.exe"
    cli = root / "plugins" / "codex-desktop-tokenplan" / "dist" / "cli.js"
    for path in (node, cli):
        if not path.is_file() or path.resolve(strict=True) != path:
            raise OSError("Invalid installation")
    # Do not inherit Node preload options, CLI overrides or test endpoints.
    env = {name: os.environ[name] for name in (
        "SystemRoot", "SystemDrive", "WINDIR", "USERPROFILE", "APPDATA",
        "LOCALAPPDATA", "TEMP", "TMP", "COMPUTERNAME", "USERNAME",
    ) if name in os.environ}
    system32 = Path(os.environ["SystemRoot"]) / "System32"
    env.update({
        "PATH": os.pathsep.join(map(str, (system32, system32 / "WindowsPowerShell" / "v1.0"))),
        "CODEX_HOME": str(home),
    })
    return root, node, cli, env


def _check_release() -> None:
    try:
        home = tokenplan_usage._credential_path().absolute().parent.parent
        if not Path(sys.executable).samefile(home / "tokenplan" / "hud" / "codex-hud.exe"):
            return
        root, node, cli, env = _installed_cli(home)
        subprocess.run(
            [str(node), str(cli), "auto-update"],
            cwd=root, env=env, shell=False, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        # Offline, incomplete or removed installations must not block chat.
        return


def start_release_check() -> None:
    if os.name != "nt" or not getattr(sys, "frozen", False) or os.environ.get("TOKENPLAN_NO_UPDATE_CHECK") == "1":
        return
    try:
        threading.Thread(target=_check_release, name="tokenplan-release", daemon=True).start()
    except RuntimeError:
        return


def _run_cli(action: str, identity: _Identity) -> int:
    root, node, cli, env = _installed_cli(identity.home)
    env["TOKENPLAN_EXPECT_CREDENTIAL_SHA256"] = identity.digest
    result = subprocess.run(
        [str(node), str(cli), COMMANDS[action], "--codex-home", str(identity.home)],
        cwd=root, env=env, shell=False, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        timeout=600, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return result.returncode


def _notify(refresh: Callable[[], None]) -> None:
    try:
        refresh()
    except Exception:
        # The renderer may reconnect while Windows is asking for confirmation.
        # Its next snapshot reads the result even if the notification was lost.
        _logger.warning("Tokenplan auth: renderer refresh failed")


def _change_session(action: str, identity: _Identity) -> str:
    logout = action == "tokenplanLogout"
    if logout:
        try:
            if not _confirm_logout():
                return ""
        except OSError:
            _logger.warning("Tokenplan logout: confirmation unavailable")
            return "Не удалось открыть подтверждение выхода. Повторите попытку в окне Codex."
    # The CLI also checks this fingerprint inside its write lock. Only repeat
    # a failed transport during revocation, never a login or a changed profile.
    for attempt in (1, 2):
        if _Identity.read(require_key=attempt == 2) != identity:
            return ""
        code = _run_cli(action, identity)
        if not code:
            return ""
        _logger.warning("Tokenplan %s: attempt=%d exit=%d", COMMANDS[action], attempt, code)
        if not logout or code != _TRANSPORT_ERROR:
            break
    return _MESSAGES.get(code, (
        "Не удалось подтвердить выход. Повторите попытку." if logout
        else "Не удалось войти. Повторите попытку."
    ))


class TokenplanSession:
    """A renderer receives an opaque generation, never a credential fingerprint."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._generation = ""
        self._identity: _Identity | None = None
        self._can_logout = False
        self._busy = ""
        self._message = ""
        self._seen: deque[str] = deque(maxlen=64)

    def _bind(self, identity: _Identity) -> None:
        self._generation = secrets.token_urlsafe(24)
        self._identity = identity
        self._can_logout = False
        self._message = ""

    def _busy_status(self) -> dict[str, object]:
        return {
            "available": False, "authState": "busy", "canLogout": False,
            "sessionKey": self._generation,
            "authMessage": ("Завершите вход в браузере." if self._busy == "tokenplanLogin"
                            else "Подтвердите выход в окне Windows."),
        }

    def snapshot(self) -> dict[str, object]:
        # A credential replacement cancels the previous refresh deadline.
        # Read the new profile immediately, with one retry for a racing login.
        for _ in range(2):
            status = self._read_status()
            if status is not None:
                return status
        return {"available": False, "authState": "error", "canLogout": False, "sessionKey": ""}

    def _read_status(self) -> dict[str, object] | None:
        with self._lock:
            if self._busy:
                return self._busy_status()
            identity = _Identity.read()
            if identity != self._identity:
                self._bind(identity)
            generation = self._generation
        usage = tokenplan_usage.tokenplan_snapshot()
        with self._lock:
            if self._busy:
                return self._busy_status()
            current = _Identity.read()
            if current != self._identity:
                self._bind(current)
            if generation != self._generation:
                # A delayed response must not authorize actions or restore old usage.
                return None
            revoked = bool(usage.get("requiresLogin"))
            self._can_logout = bool(identity.digest and identity.digest != "none" and not revoked)
            message = self._message
            if message:
                state = "error"
            elif revoked or identity.digest == "none":
                state = "signedOut"
                if revoked:
                    message = "Вход отозван. Войдите снова."
            elif usage.get("available") or usage.get("error") == "Нет подписки":
                state = "signedIn"
            else:
                state = "error"
                message = "Данные входа или расхода недоступны."
            return {
                **usage, "authState": state, "canLogout": self._can_logout,
                "sessionKey": self._generation,
                **({"authMessage": message} if message else {}),
            }

    def submit(self, command: dict[str, object], refresh: Callable[[], None]) -> None:
        action = command.get("action")
        request_id = command.get("id")
        created = command.get("createdAt")
        if (set(command) != _FIELDS or not isinstance(action, str) or action not in COMMANDS
                or not isinstance(request_id, str) or not re.fullmatch(r"[a-zA-Z0-9._:-]{1,128}", request_id)
                or type(created) is not int or not -5_000 <= time.time_ns() // 1_000_000 - created <= 60_000):
            return
        with self._lock:
            if (self._busy or request_id in self._seen or not self._generation
                    or command["sessionKey"] != self._generation
                    or self._can_logout != (action == "tokenplanLogout")):
                return
            identity = _Identity.read()
            if self._identity != identity or not identity.digest:
                self._bind(identity)
                start = False
            else:
                self._seen.append(request_id)
                self._busy = action
                start = True
        if not start:
            _notify(refresh)
            return
        tokenplan_usage.invalidate_usage()
        try:
            threading.Thread(
                target=self._execute, args=(action, identity, refresh),
                name="tokenplan-auth", daemon=True,
            ).start()
        except RuntimeError:
            _logger.warning("Tokenplan auth: worker unavailable")
            self._finish(_LAUNCH_FAILED, refresh)

    def _execute(self, action: str, identity: _Identity, refresh: Callable[[], None]) -> None:
        _notify(refresh)
        try:
            message = _change_session(action, identity)
        except subprocess.TimeoutExpired:
            _logger.warning("Tokenplan %s: command timed out", COMMANDS[action])
            message = "Истекло время ожидания ответа плагина. Повторите попытку."
        except Exception:
            # Paths, child output and raw errors never enter a renderer payload or log.
            _logger.warning("Tokenplan %s: command could not start", COMMANDS[action])
            message = _LAUNCH_FAILED
        self._finish(message, refresh)

    def _finish(self, message: str, refresh: Callable[[], None]) -> None:
        tokenplan_usage.invalidate_usage()
        with self._lock:
            self._bind(_Identity.read())
            self._message = message
            self._busy = ""
        _notify(refresh)


session = TokenplanSession()

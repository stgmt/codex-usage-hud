"""Tokenplan subscription usage collector for the HUD pill.

Reads the Tokenplan Codex plugin credential file and fetches subscription
usage from the gateway (`GET /api/client/usage`). The API key is used only
server-side here and is never placed into the renderer payload.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

_CACHE_TTL_SECONDS = 60.0
_cache: dict[str, Any] = {"at": 0.0, "value": None}
_cache_lock = Lock()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_gateway = urllib.request.build_opener(_NoRedirect())


def _credential_path() -> Path:
    home = os.environ.get("CODEX_HOME") or str(Path.home() / ".codex")
    return Path(home) / "tokenplan" / "credential.json"


def _window(raw: dict[str, Any], key: str) -> dict[str, Any]:
    value = raw.get(key)
    window = value if isinstance(value, dict) else {}
    used = window.get("used_percent")
    if type(used) not in (int, float) or not math.isfinite(used) or used < 0:
        raise ValueError("Invalid usage percentage")
    return {
        "usedPercent": window.get("used_percent"),
        "limitPercent": window.get("limit_percent"),
        "resetsAt": window.get("resets_at"),
    }


def _fetch(credential: dict[str, Any]) -> dict[str, Any]:
    api_key = str(credential.get("api_key") or "")
    base = str(credential.get("gateway_base") or "").rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]
    if not api_key or not base:
        raise ValueError("Пустой ключ Tokenplan в файле учёта плагина")
    target = urlsplit(base)
    local = target.scheme == 'http' and target.hostname in ('localhost', '127.0.0.1', '::1')
    if (not target.hostname or target.username is not None or target.query or target.fragment
            or (target.scheme != 'https' and not local)):
        return _error('Tokenplan: недопустимый адрес шлюза')
    request = urllib.request.Request(
        base + "/api/client/usage",
        headers={
            "Accept": "application/json",
            "X-Tokenplan-Usage-View": "remaining",
            "User-Agent": "codex-usage-hud-tokenplan/1.0",
        },
    )
    request.add_unredirected_header('Authorization', f'Bearer {api_key}')
    with _gateway.open(request, timeout=8) as response:
        raw = json.loads(response.read().decode("utf-8"))
    account = raw.get("account") if isinstance(raw.get("account"), dict) else {}
    if account.get("has_active_subscription") is False:
        units = account.get("wallet_units")
        if (account.get("billing_source") == "wallet" and type(units) in (float, int)
                and math.isfinite(units) and units >= 0):
            return {"available": True, "billingSource": "wallet", "walletUnits": units}
        return _error("Нет активной подписки")
    return {
        "available": True,
        "plan": account.get("plan"),
        "periodEnd": account.get("period_end"),
        "weekly": _window(raw, "weekly"),
        "monthly": _window(raw, "monthly"),
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }


def _error(message: str) -> dict[str, Any]:
    return {"available": False, "error": message}


def _key_rejected(response: urllib.error.HTTPError) -> bool:
    # A proxy can answer 401 with HTML. Only the gateway can reject a key.
    if response.code != 401 or response.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
        return False
    try:
        body = json.loads(response.read(8192))
    except (OSError, ValueError):
        return False
    error = body.get("error") if isinstance(body, dict) else None
    return (isinstance(error, dict) and error.get("type") == "new_api_error" and error.get("code") == ""
            and isinstance(error.get("message"), str) and bool(error["message"].strip()))


def tokenplan_refresh_at() -> float | None:
    """Monotonic expiry for the last connected profile, without file or network I/O."""
    with _cache_lock:
        return _cache.get("refresh_at")


def tokenplan_snapshot() -> dict[str, Any]:
    """Return cached Tokenplan usage; never raises, never leaks the key."""
    with _cache_lock:
        try:
            path = _credential_path()
            source = path.read_bytes()
        except FileNotFoundError:
            _cache.clear()
            return _error("Нет входа в Tokenplan. Восстановите подключение с поддержкой Tokenplan.")
        except (OSError, ValueError):
            _cache.clear()
            return _error("Tokenplan: не удалось прочитать данные входа")
        identity = (path, hashlib.sha256(source).digest())
        if _cache.get("identity") != identity:
            _cache.clear()
        if (_cache.get("value") is not None
                and time.monotonic() - _cache["at"] < _CACHE_TTL_SECONDS):
            return dict(_cache["value"])
        # A newer request, including a denial for the same key, supersedes
        # this one. Do not hold the lock while waiting for the gateway.
        request = object()
        _cache.update(identity=identity, request=request)
    refreshable = False
    try:
        credential = json.loads(source)
        refreshable = bool(isinstance(credential, dict) and credential.get("api_key") and credential.get("gateway_base"))
        try:
            value = _fetch(credential)
        except ValueError:
            value = _error("Tokenplan: некорректный ответ шлюза")
    except urllib.error.HTTPError as error:
        try:
            denied = _key_rejected(error)
        finally:
            error.close()
        if denied:
            refreshable = False
        if denied and credential.get("token_id"):
            value = _error("Tokenplan: ключ отклонён (401)")
        elif denied:
            value = _error("Нет входа в Tokenplan. Проверьте ключ с поддержкой Tokenplan.")
        elif error.code == 401:
            value = _error("Tokenplan: не удалось подтвердить вход")
        else:
            value = _error(f"Tokenplan: шлюз ответил {error.code}")
    except (urllib.error.URLError, TimeoutError, OSError):
        value = _error("Tokenplan: шлюз недоступен")
    except (ValueError, json.JSONDecodeError):
        value = _error("Tokenplan: повреждён файл учёта плагина")
    except Exception:
        value = _error("Tokenplan: не удалось получить usage")
    with _cache_lock:
        if _cache.get("request") is not request:
            return _error("Tokenplan: запрос устарел")
        try:
            same_login = _credential_path() == path and path.read_bytes() == source
        except (OSError, ValueError):
            same_login = False
        if not same_login:
            _cache.clear()
            return _error("Tokenplan: вход изменился")
        at = time.monotonic()
        _cache.update(at=at, value=value, refresh_at=at + _CACHE_TTL_SECONDS if refreshable else None)
        return dict(value)

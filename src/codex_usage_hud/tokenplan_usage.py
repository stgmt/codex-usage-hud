"""Tokenplan subscription usage collector for the HUD pill.

Reads the Tokenplan Codex plugin credential file and fetches subscription
usage from the gateway (`GET /api/client/usage`). The API key is used only
server-side here and is never placed into the renderer payload.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_CACHE_TTL_SECONDS = 60.0
_cache: dict[str, Any] = {"at": 0.0, "value": None}


def _credential_path() -> Path:
    home = os.environ.get("CODEX_HOME") or str(Path.home() / ".codex")
    return Path(home) / "tokenplan" / "credential.json"


def _window(raw: dict[str, Any], key: str) -> dict[str, Any]:
    value = raw.get(key)
    window = value if isinstance(value, dict) else {}
    return {
        "usedPercent": window.get("used_percent"),
        "limitPercent": window.get("limit_percent"),
        "resetsAt": window.get("resets_at"),
    }


def _fetch() -> dict[str, Any]:
    credential = json.loads(_credential_path().read_text(encoding="utf-8"))
    api_key = str(credential.get("api_key") or "")
    base = str(credential.get("gateway_base") or "").rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]
    if not api_key or not base:
        raise ValueError("Пустой ключ Tokenplan в файле учёта плагина")
    request = urllib.request.Request(
        base + "/api/client/usage",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "User-Agent": "codex-usage-hud-tokenplan/1.0",
        },
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        raw = json.loads(response.read().decode("utf-8"))
    account = raw.get("account") if isinstance(raw.get("account"), dict) else {}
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


def tokenplan_snapshot() -> dict[str, Any]:
    """Return cached Tokenplan usage; never raises, never leaks the key."""
    now = time.monotonic()
    cached = _cache.get("value")
    if cached is not None and now - float(_cache.get("at") or 0.0) < _CACHE_TTL_SECONDS:
        return dict(cached)
    try:
        value = _fetch()
    except FileNotFoundError:
        value = _error("Нет входа Tokenplan: выполните install плагина")
    except urllib.error.HTTPError as error:
        if error.code == 401:
            value = _error("Tokenplan: ключ отклонён (401)")
        else:
            value = _error(f"Tokenplan: шлюз ответил {error.code}")
    except (urllib.error.URLError, TimeoutError, OSError):
        value = _error("Tokenplan: шлюз недоступен")
    except (ValueError, json.JSONDecodeError):
        value = _error("Tokenplan: повреждён файл учёта плагина")
    except Exception:
        value = _error("Tokenplan: не удалось получить usage")
    _cache["at"] = now
    _cache["value"] = value
    return dict(value)

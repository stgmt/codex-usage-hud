"""Tokenplan fork stub: gateway auth passthrough (gateway disabled)."""

from __future__ import annotations

GATEWAY_AUTH_HEADER = "x-codex-hud-gateway-token"
GATEWAY_PATH_ID = "codex_hud"


def gateway_authorized(*args, **kwargs) -> bool:
    return False


def with_gateway_auth(text, *args, **kwargs):
    return text

"""Tokenplan fork stub: gateway settings are permanently off."""

from __future__ import annotations


def save_fast_request_settings(*args, **kwargs) -> dict:
    return {"requiresConfigReload": False, "gateway": False}


def set_gateway_enabled(*args, **kwargs) -> dict:
    return {"enabled": False, "gateway": False}

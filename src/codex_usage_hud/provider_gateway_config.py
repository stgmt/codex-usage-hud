"""Tokenplan fork stub: gateway config passthrough (gateway disabled)."""

from __future__ import annotations


def gateway_http_transport(section, *args, **kwargs):
    return section


def clear_provider_subtables(*args, **kwargs) -> None:
    return None


def copy_provider_settings(*args, **kwargs) -> None:
    return None


def with_websocket_setting(table, *args, **kwargs):
    return table

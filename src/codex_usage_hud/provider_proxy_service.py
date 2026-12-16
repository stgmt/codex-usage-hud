"""Tokenplan fork stub: detached provider proxy service is disabled."""

from __future__ import annotations

_CREATE_BREAKAWAY_FROM_JOB = 0
FAST_REQUESTS_PROTOCOL_VERSION = "tokenplan-off"


def _read_state(*args, **kwargs):
    return None


class ProviderProxyServiceClient:
    def __init__(self, *args, **kwargs) -> None:
        pass

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


def main(*args, **kwargs) -> int:
    return 0

"""Tokenplan fork stub: proxy hot-reload disabled."""

from __future__ import annotations


def bootstrap_digest(*args, **kwargs) -> str:
    return ""


class ProxyReloadManager:
    def __init__(self, *args, **kwargs) -> None:
        pass

    def __getattr__(self, name):
        return lambda *args, **kwargs: None

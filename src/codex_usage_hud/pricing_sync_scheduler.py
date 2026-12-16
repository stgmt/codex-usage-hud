"""Tokenplan fork stub: pricing sync scheduler disabled."""

from __future__ import annotations


class PricingSyncScheduler:
    def __init__(self, *args, **kwargs) -> None:
        pass

    def __getattr__(self, name):
        return lambda *args, **kwargs: None

    def start(self, *args, **kwargs) -> None:
        return None

    def stop(self, *args, **kwargs) -> None:
        return None

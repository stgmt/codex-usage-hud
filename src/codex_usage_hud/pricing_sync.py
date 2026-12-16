"""Tokenplan fork stub: OpenAI pricing sync disabled.

DEFAULT model prices still come from pricing.py; no network snapshot sync.
"""

from __future__ import annotations

OPENAI_MODELS_URL = ""


class OfficialPrice:
    def __init__(self, *args, **kwargs) -> None:
        self.kwargs = kwargs

    def to_dict(self) -> dict:
        return dict(self.kwargs)


def parse_openai_models_html(html: str = "") -> dict:
    return {}


def source_hash(*args, **kwargs) -> str:
    return ""


def classify_price_changes(*args, **kwargs) -> list:
    return []


def fetch_pricing_snapshot(*args, **kwargs) -> dict:
    return {}


def merge_pricing_rows(*args, **kwargs) -> list:
    return []


def normalize_local_price_scope(scope=None, *args, **kwargs):
    return scope

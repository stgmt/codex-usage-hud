"""Tokenplan fork stub: provider gateway is permanently disabled.

The upstream gateway rewrites Codex provider config to a local proxy and
conflicts with the Tokenplan plugin provider/shim/uninstall restore. All
entry points degrade to passthrough/inactive semantics; config loading also
forces provider_gateway_enabled=False.
"""

from __future__ import annotations

PROVIDER_ID = "codex_hud"


def gateway_info(*args, **kwargs) -> dict:
    return {}


def gateway_metadata(*args, **kwargs) -> dict:
    return {}


def validate_gateway_upstream(*args, **kwargs) -> None:
    return None


def select_provider(*args, **kwargs) -> dict:
    provider = args[0] if args else kwargs.get("provider", "")
    return {"providerId": provider, "gateway": False}


def session_provider(session_id: str = "", provider: str = "", **kwargs) -> str:
    """Preserve the provider from the rollout without consulting a local proxy."""
    return provider


def fast_request_preferences() -> dict:
    return {}


def image_sessions(*args, **kwargs) -> dict:
    return {}


def canonical_thread_id(*args, **kwargs):
    return args[0] if args else kwargs.get("thread_id", "")


def prepare_exit(provider: str = "") -> dict:
    return {"ok": True}


def validate_exit(*args, **kwargs) -> dict:
    return {"ok": True}


def activate_gateway(*args, **kwargs) -> dict:
    return {}


def prepare_request_body(body, *args, **kwargs):
    return body


def apply_request_service_tier(body, *args, **kwargs):
    return body


def bind_image_draft(*args, **kwargs) -> None:
    return None


def resolve_route(*args, **kwargs) -> dict:
    return {}


def set_fast_request(session_id: str = "", enabled=None) -> dict:
    return {"ok": True}


def set_image_draft(enabled=None, model: str = "", token: str = "") -> dict:
    return {"ok": True}


def image_generation_context(session_id: str = "") -> dict:
    return {}


def set_image_generation(session_id: str = "", enabled=None, model: str = "") -> dict:
    return {"ok": True}

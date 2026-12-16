"""Tokenplan fork stub: provider proxy relay passthrough.

route/config_base_url return the configured base_url unchanged (no local
proxy hop); lifecycle hooks are no-ops. The legacy HTTP-proxy routing for
provider editor fetch/test commands is unreachable from the pill UI.
"""

from __future__ import annotations


class _ProviderProxyRelayStub:
    def route(self, metadata=None, path=None) -> str:
        if isinstance(metadata, dict):
            return str(metadata.get("base_url") or "")
        return str(metadata or "")

    def config_base_url(self, metadata=None, path=None) -> str:
        return self.route(metadata, path)

    def restore_legacy_routes(self, path=None) -> None:
        return None

    def activate(self, path=None) -> None:
        return None

    def close(self) -> None:
        return None

    def add_source_evidence_listener(self, callback) -> str:
        return ""

    def remove_source_evidence_listener(self, token) -> None:
        return None


provider_proxy_relay = _ProviderProxyRelayStub()
ProviderProxyRelay = _ProviderProxyRelayStub


def proxy_metadata(section_text: str = "") -> dict:
    return {}


def updated_proxy_metadata(existing=None, base_url=None, **kwargs) -> dict:
    resolved = base_url
    if resolved is None and isinstance(existing, dict):
        resolved = existing.get("base_url")
    return {"base_url": resolved} if resolved else {}


def with_proxy_metadata(body, metadata=None, newline: str = "\n"):
    return body


def _validated_proxy_upstream(value, *args, **kwargs):
    return value


class LoopbackHTTPServer:
    pass

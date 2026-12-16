import io
import json
import os
import urllib.request
from unittest.mock import patch

import pytest

from codex_usage_hud import tokenplan_usage


@pytest.fixture()
def credential_home(tmp_path, monkeypatch):
    home = tmp_path / "codex-home"
    (home / "tokenplan").mkdir(parents=True)
    (home / "tokenplan" / "credential.json").write_text(
        json.dumps(
            {
                "version": 1,
                "api_key": "tp-secret-test",
                "token_id": "1",
                "device_label": None,
                "gateway_base": "https://gateway.example/v1",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("CODEX_HOME", str(home))
    tokenplan_usage._cache["at"] = 0.0
    tokenplan_usage._cache["value"] = None
    return home


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_snapshot_parses_gateway_usage_without_leaking_key(credential_home):
    payload = {
        "account": {"plan": "Pro", "period_end": "2027-01-15T00:00:00Z"},
        "weekly": {"used_percent": 20, "limit_percent": 50, "resets_at": "2026-12-23T00:00:00Z"},
        "monthly": {"used_percent": 40, "limit_percent": 100, "resets_at": "2027-01-15T00:00:00Z"},
    }

    def fake_urlopen(request, timeout=0):
        assert request.full_url == "https://gateway.example/api/client/usage"
        assert request.get_header("Authorization") == "Bearer tp-secret-test"
        return _FakeResponse(json.dumps(payload).encode("utf-8"))

    with patch.object(urllib.request, "urlopen", fake_urlopen):
        snap = tokenplan_usage.tokenplan_snapshot()
    assert snap["available"] is True
    assert snap["plan"] == "Pro"
    assert snap["weekly"] == {
        "usedPercent": 20,
        "limitPercent": 50,
        "resetsAt": "2026-12-23T00:00:00Z",
    }
    assert snap["monthly"]["usedPercent"] == 40
    assert "tp-secret-test" not in json.dumps(snap)


def test_snapshot_missing_credential_is_short_error(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    tokenplan_usage._cache["at"] = 0.0
    tokenplan_usage._cache["value"] = None
    snap = tokenplan_usage.tokenplan_snapshot()
    assert snap["available"] is False
    assert "Tokenplan" in snap["error"]
    assert "tp-secret" not in snap["error"]

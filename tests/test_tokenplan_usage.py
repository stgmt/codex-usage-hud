import io
import json
import os
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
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


def _device_denial():
    body = {"error": {"type": "new_api_error", "code": "", "message": "invalid"}}
    return urllib.error.HTTPError("https://gateway.example", 401, "", {"Content-Type": "application/json"},
                                  io.BytesIO(json.dumps(body).encode()))


@pytest.mark.parametrize("body", [b"<html>auth</html>", b"{}", b'{"error":"unknown"}'])
def test_unrecognized_401_does_not_instruct_reinstall(credential_home, body):
    error = urllib.error.HTTPError("https://gateway.example", 401, "", {"Content-Type": "application/json"}, io.BytesIO(body))
    with patch.object(tokenplan_usage, "_fetch", side_effect=error):
        assert tokenplan_usage.tokenplan_snapshot() == {"available": False, "error": "Tokenplan: не удалось подтвердить вход"}


def test_late_response_cannot_restore_revoked_usage(credential_home):
    # Complete another read inside the first one to control the response order.
    def delayed(_credential):
        error = _device_denial()
        with patch.object(tokenplan_usage, "_fetch", side_effect=error):
            assert "401" in tokenplan_usage.tokenplan_snapshot()["error"]
        return {"available": True, "plan": "Old"}

    with patch.object(tokenplan_usage, "_fetch", delayed):
        assert not tokenplan_usage.tokenplan_snapshot()["available"]
        assert "401" in tokenplan_usage.tokenplan_snapshot()["error"]


def test_late_response_checks_home_even_when_key_is_unchanged(credential_home, monkeypatch):
    def change_home(_credential):
        monkeypatch.setenv("CODEX_HOME", str(credential_home.parent / "other"))
        return {"available": True, "plan": "Old"}

    with patch.object(tokenplan_usage, "_fetch", change_home):
        snapshot = tokenplan_usage.tokenplan_snapshot()
    assert not snapshot["available"] and "plan" not in snapshot


def test_no_active_subscription_hides_placeholder_dates_and_usage(credential_home):
    response = _FakeResponse(json.dumps({
        "account": {"plan": "Tokenplan", "period_end": "2027-01-30", "has_active_subscription": False},
        "weekly": {"used_percent": 0}, "monthly": {"used_percent": 0},
    }).encode())
    with patch.object(tokenplan_usage._gateway, "open", return_value=response):
        snapshot = tokenplan_usage.tokenplan_snapshot()
    assert snapshot == {"available": False, "error": "Нет активной подписки"}


def test_snapshot_parses_gateway_usage_without_leaking_key(credential_home):
    payload = {
        "account": {"plan": "Pro", "period_end": "2027-01-15T00:00:00Z"},
        "weekly": {"used_percent": 20, "limit_percent": 50, "resets_at": "2026-12-23T00:00:00Z"},
        "monthly": {"used_percent": 40, "limit_percent": 100, "resets_at": "2027-01-15T00:00:00Z"},
    }

    def fake_urlopen(request, timeout=0):
        assert request.get_header("X-tokenplan-usage-view") == "remaining"
        assert request.full_url == "https://gateway.example/api/client/usage"
        assert request.get_header("Authorization") == "Bearer tp-secret-test"
        return _FakeResponse(json.dumps(payload).encode("utf-8"))

    with patch.object(tokenplan_usage._gateway, "open", fake_urlopen):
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


def test_new_login_and_logout_invalidate_usage_immediately(credential_home):
    path = credential_home / "tokenplan" / "credential.json"
    ok = _FakeResponse(b'{"account":{"plan":"Previous"},"weekly":{"used_percent":17},"monthly":{"used_percent":41}}')
    denied = _device_denial()
    with patch.object(tokenplan_usage._gateway, "open", side_effect=[ok, denied]) as request:
        assert tokenplan_usage.tokenplan_snapshot()["plan"] == "Previous"
        assert tokenplan_usage.tokenplan_snapshot()["plan"] == "Previous"
        path.write_text(path.read_text().replace("tp-secret-test", "tp-secret-next"))
        snap = tokenplan_usage.tokenplan_snapshot()
        assert not snap["available"] and "401" in snap["error"]
        assert "Previous" not in json.dumps(snap) and "weekly" not in snap
        path.unlink()
        assert "Нет входа" in tokenplan_usage.tokenplan_snapshot()["error"]
        assert request.call_count == 2


@pytest.mark.parametrize("bad", [None, "8", True, -1, float("nan"), float("inf")])
def test_invalid_percentage_is_not_reported_as_real_usage(credential_home, bad):
    response = _FakeResponse(json.dumps({"weekly":{"used_percent":bad},"monthly":{"used_percent":0}}).encode())
    with patch.object(tokenplan_usage._gateway, "open", return_value=response):
        assert tokenplan_usage.tokenplan_snapshot()["available"] is False


@pytest.mark.parametrize('address', ['http://gateway.example', 'https://user@gateway.example', 'file:///local', 'http://localhost.example'])
def test_usage_rejects_unsafe_gateway_before_request(credential_home, address):
    path = credential_home / 'tokenplan' / 'credential.json'
    path.write_text(json.dumps({'gateway_base':address,'api_key':'test-only'}))
    with patch.object(tokenplan_usage._gateway, 'open') as request:
        assert not tokenplan_usage.tokenplan_snapshot()['available']
        request.assert_not_called()


def test_usage_never_follows_a_redirect(credential_home, monkeypatch):
    monkeypatch.setenv('NO_PROXY', '127.0.0.1')
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append((self.path, bool(self.headers.get('Authorization'))))
            if self.path == '/api/client/usage':
                self.send_response(302)
                self.send_header('Location', f'http://127.0.0.1:{other.server_port}/elsewhere')
            else:
                self.send_response(401)
            self.end_headers()

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as other, ThreadingHTTPServer(('127.0.0.1', 0), Handler) as api:
        threads = [Thread(target=s.serve_forever, daemon=True) for s in (other, api)]
        for thread in threads:
            thread.start()
        try:
            path = credential_home / 'tokenplan' / 'credential.json'
            path.write_text(json.dumps({'gateway_base':f'http://127.0.0.1:{api.server_port}/v1','api_key':'test-only'}))
            assert not tokenplan_usage.tokenplan_snapshot()['available']
            assert received == [('/api/client/usage', True)]
        finally:
            api.shutdown()
            other.shutdown()
            for thread in threads:
                thread.join()


def test_wallet_only_when_confirmed_for_this_device(credential_home):
    for source, units, accepted in [
        ("wallet", 0, True), ("wallet", 199.969028, True),
        ("subscription", 1, False), (None, 42, False), ("wallet", True, False),
        ("wallet", -1, False), ("wallet", "123", False), ("wallet", None, False),
    ]:
        response = _FakeResponse(json.dumps({"account": {"has_active_subscription": False,
            "billing_source": source, "wallet_units": units}}).encode())
        tokenplan_usage._cache.clear()
        with patch.object(tokenplan_usage._gateway, "open", return_value=response):
            snapshot = tokenplan_usage.tokenplan_snapshot()
        if accepted:
            assert snapshot == {"available": True, "billingSource": "wallet", "walletUnits": units}
        else:
            assert not snapshot["available"] and "walletUnits" not in snapshot

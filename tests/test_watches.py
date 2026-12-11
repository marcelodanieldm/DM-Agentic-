"""Pruebas de /v1/watches (specs/19-watches.spec.md)."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import httpx
import respx

from src import watches
from tests import helpers
from tests.test_agent_trust import AGENT_ID, ETH_RPC, Chain, http, mock_agent_site, registration, trust_app  # noqa: F401
from tests.test_pre_trade import mock_goplus_base

ROUTE = "/v1/watches"
HOOK = "https://hooks.example.com/dm"
KEY = {"X-API-Key": helpers.API_KEY}
TOKEN_BODY = {"kind": "token", "target": {"network": "base", "token_address": helpers.BASE_TOKEN},
              "webhook_url": HOOK, "label": "BRETT"}
AGENT_BODY = {"kind": "agent", "target": {"chain": "ethereum", "agent_id": AGENT_ID}, "webhook_url": HOOK}


def later(hours: float) -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=hours)


async def test_ac01_create_charges_100_and_returns_secret(
    http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    helpers.set_credits(db_path, 250)
    mock_goplus_base(upstream)
    response = await http.post(ROUTE, json=TOKEN_BODY, headers=KEY)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "active" and body["current"]["verdict"] == "SAFE"
    assert len(body["secret"]) == 48 and body["credits_charged"] == 100 and body["credits_left"] == 150
    assert helpers.credits_of(db_path) == 150
    listed = (await http.get(ROUTE, headers=KEY)).json()
    assert [w["id"] for w in listed["watches"]] == [body["id"]] and "secret" not in listed["watches"][0]


async def test_ac02_change_triggers_signed_webhook(
    http: httpx.AsyncClient, upstream: respx.MockRouter, trust_app, api_key: str, db_path: str
) -> None:
    helpers.set_credits(db_path, 200)
    upstream.post(ETH_RPC).mock(side_effect=Chain())
    mock_agent_site(upstream)
    created = (await http.post(ROUTE, json=AGENT_BODY, headers=KEY)).json()
    hook = upstream.post(HOOK).mock(return_value=httpx.Response(200))

    assert await watches.run_due(trust_app.state, later(1)) == 0  # todavía no toca
    await watches.run_due(trust_app.state, later(7))
    assert hook.call_count == 0  # nada cambió

    mock_agent_site(upstream, body=registration(active=False))
    await watches.run_due(trust_app.state, later(14))
    assert hook.call_count == 1
    request = hook.calls.last.request
    payload = json.loads(request.content)
    assert payload["watch_id"] == created["id"] and "verdict" in payload["changed"]
    assert payload["current"]["score"] <= 40 and payload["previous"]["score"] == 100
    expected = "sha256=" + hmac.new(created["secret"].encode(), request.content, hashlib.sha256).hexdigest()
    assert request.headers["X-DMA-Signature"] == expected
    view = (await http.get(ROUTE, headers=KEY)).json()["watches"][0]
    assert view["alerts_sent"] == 1


async def test_ac03_renewal_and_expiry(
    http: httpx.AsyncClient, upstream: respx.MockRouter, trust_app, api_key: str, db_path: str
) -> None:
    helpers.set_credits(db_path, 200)
    mock_goplus_base(upstream)
    await http.post(ROUTE, json=TOKEN_BODY, headers=KEY)
    await watches.run_due(trust_app.state, later(24 * 31))
    assert helpers.credits_of(db_path) == 0  # renovó
    await watches.run_due(trust_app.state, later(24 * 61))
    view = (await http.get(ROUTE, headers=KEY)).json()["watches"][0]
    assert view["status"] == "expired"


async def test_ac04_limits_and_errors(http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str) -> None:
    assert (await http.post(ROUTE, json=TOKEN_BODY)).status_code == 401
    helpers.set_credits(db_path, 50)
    assert (await http.post(ROUTE, json=TOKEN_BODY, headers=KEY)).status_code == 402
    bad = dict(TOKEN_BODY, webhook_url="http://hooks.example.com/x")
    assert (await http.post(ROUTE, json=bad, headers=KEY)).status_code == 422
    mixed = dict(TOKEN_BODY, target={"network": "base", "agent_id": 3})
    assert (await http.post(ROUTE, json=mixed, headers=KEY)).status_code == 422
    helpers.set_credits(db_path, 2000)
    mock_goplus_base(upstream)
    for _ in range(watches.MAX_ACTIVE_WATCHES):
        assert (await http.post(ROUTE, json=TOKEN_BODY, headers=KEY)).status_code == 201
    over = await http.post(ROUTE, json=TOKEN_BODY, headers=KEY)
    assert over.status_code == 409 and over.json()["error"] == "too_many_watches"


async def test_ac05_cancel_and_private_webhook_not_called(
    http: httpx.AsyncClient, upstream: respx.MockRouter, trust_app, api_key: str, db_path: str
) -> None:
    helpers.set_credits(db_path, 300)
    upstream.post(ETH_RPC).mock(side_effect=Chain())
    mock_agent_site(upstream)
    private = dict(AGENT_BODY, webhook_url="https://internal.example.com/hook")
    created = (await http.post(ROUTE, json=private, headers=KEY)).json()
    internal = upstream.post("https://internal.example.com/hook").mock(return_value=httpx.Response(200))
    mock_agent_site(upstream, body=registration(active=False))
    await watches.run_due(trust_app.state, later(7))
    assert internal.call_count == 0  # host privado: no se llama

    cancelled = await http.delete(f"{ROUTE}/{created['id']}", headers=KEY)
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    assert (await http.delete(f"{ROUTE}/w_nope", headers=KEY)).status_code == 404

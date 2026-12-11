"""Pruebas de /v1/kya (specs/18-kya.spec.md)."""

from __future__ import annotations

from typing import Any

import httpx
import respx

from tests import helpers
from tests.test_agent_trust import AGENT_ID, ETH_RPC, Chain, http, mock_agent_site, registration, trust_app  # noqa: F401

ROUTE = "/v1/kya"
KEY = {"X-API-Key": helpers.API_KEY}


async def kya(http: httpx.AsyncClient, **body: Any) -> httpx.Response:
    return await http.post(ROUTE, json={"chain": "ethereum", "agent_id": AGENT_ID, **body}, headers=KEY)


async def test_ac01_trusted_agent_is_allowed(
    http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    upstream.post(ETH_RPC).mock(side_effect=Chain())
    mock_agent_site(upstream)
    response = await kya(http, amount_usd=20)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["decision"] == "ALLOW" and body["reasons"] == [] and body["registered"] is True
    assert body["trust"]["score"] == 100 and body["policy"]["max_unreviewed_usd"] == 50
    assert helpers.credits_of(db_path) == 8


async def test_ac02_unregistered_agent_is_blocked_and_charged(
    http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    upstream.post(ETH_RPC).mock(side_effect=Chain(exists=False))
    body = (await kya(http)).json()
    assert body["decision"] == "BLOCK" and body["reasons"] == ["not_registered"]
    assert body["trust"] is None and body["registered"] is False
    assert helpers.credits_of(db_path) == 8


async def test_ac03_inactive_or_low_trust_is_blocked(http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str) -> None:
    upstream.post(ETH_RPC).mock(side_effect=Chain())
    mock_agent_site(upstream, body=registration(active=False))
    body = (await kya(http)).json()
    assert body["decision"] == "BLOCK" and "inactive" in body["reasons"]


async def test_ac04_policy_and_amount_send_to_review(
    http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    upstream.post(ETH_RPC).mock(side_effect=Chain(clients=3))  # 5 puntos de reputación en vez de 15
    mock_agent_site(upstream)
    body = (await kya(http, amount_usd=500, policy={"min_score_allow": 95})).json()
    assert body["trust"]["score"] == 90
    assert body["decision"] == "REVIEW" and body["reasons"] == ["trust_below_policy"]
    body = (await kya(http, amount_usd=500)).json()
    assert body["decision"] == "ALLOW"  # 90 alcanza para montos altos
    upstream.post(ETH_RPC).mock(side_effect=Chain(clients=0))
    body = (await kya(http, amount_usd=500)).json()
    assert body["trust"]["score"] == 85 and body["decision"] == "REVIEW"
    assert body["reasons"] == ["amount_above_review_limit"]


async def test_ac05_bad_policy_is_422_and_price_in_402(http: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    response = await kya(http, policy={"min_score_allow": 120})
    assert response.status_code == 422 and helpers.credits_of(db_path) == 10
    unpaid = await http.post(ROUTE, json={"chain": "base", "agent_id": 1})
    assert unpaid.status_code == 402 and unpaid.json()["amount_usdc"] == "0.08"
    tools = (await http.get("/mcp/tools")).json()["tools"]
    assert any(t["name"] == "know_your_agent" and t["credits"] == 2 for t in tools)

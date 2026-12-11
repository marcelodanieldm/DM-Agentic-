"""Pruebas de /v1/spend (specs/22-spend-limits.spec.md)."""

from __future__ import annotations

from typing import Any

import httpx

from src.modules.spend import decide
from src.schemas.spend import SpendCheckRequest
from src.services.spend_store import Totals
from tests import helpers

ROUTE = "/v1/spend/check"
KEY = {"X-API-Key": helpers.API_KEY}


async def check(client: httpx.AsyncClient, **body: Any) -> dict[str, Any]:
    base = {"agent_id": "buyer-01", "amount_usd": 40, "merchant": "shop.example.com", "category": "supplies"}
    response = await client.post(ROUTE, json={**base, **body}, headers=KEY)
    assert response.status_code == 200, response.text
    return response.json()


async def test_ac01_approved_and_recorded(client: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    body = await check(client)
    assert body["decision"] == "APPROVE" and body["recorded"] is True and body["stateful"] is True
    assert body["spent_month_usd"] == 0 and len(body["decision_id"]) == 64
    assert helpers.credits_of(db_path) == 9
    summary = (await client.get("/v1/spend/summary", headers=KEY)).json()
    assert summary["total_month_usd"] == 40
    assert summary["agents"][0]["agent_id"] == "buyer-01" and summary["agents"][0]["top_merchants"] == ["shop.example.com"]


async def test_ac02_monthly_limit_blocks_even_with_human(client: httpx.AsyncClient, api_key: str) -> None:
    policy = {"monthly_limit_usd": 100, "auto_approve_up_to_usd": 100}
    first = await check(client, amount_usd=60, policy=policy)
    assert first["decision"] == "APPROVE" and first["remaining_month_usd"] == 40
    second = await check(client, amount_usd=60, policy=policy, human_approved=True)
    assert second["decision"] == "BLOCK" and second["reasons"] == ["over_monthly_limit"]
    assert second["spent_month_usd"] == 60 and second["recorded"] is False


async def test_ac03_ask_then_human_approves(client: httpx.AsyncClient, api_key: str) -> None:
    ask = await check(client, amount_usd=120, summary_language="es")
    assert ask["decision"] == "ASK_HUMAN" and ask["reasons"] == ["above_auto_approve"] and ask["recorded"] is False
    assert "Responde SÍ" in ask["approval_message"]
    ok = await check(client, amount_usd=120, human_approved=True)
    assert ok["decision"] == "APPROVE" and ok["recorded"] is True
    blocked = await check(client, amount_usd=5000, human_approved=True)
    assert blocked["reasons"] == ["above_hard_limit"]


async def test_ac04_idempotent_ref_category_and_team(client: httpx.AsyncClient, api_key: str) -> None:
    one = await check(client, payment_ref="inv-1")
    two = await check(client, payment_ref="inv-1")
    assert two["already_recorded"] is True and two["decision_id"] == one["decision_id"]
    summary = (await client.get("/v1/spend/summary", headers=KEY)).json()
    assert summary["agents"][0]["payments_month"] == 1
    cat = await check(client, amount_usd=30, category="ads", policy={"category_monthly_limits_usd": {"ads": 20}})
    assert cat["reasons"] == ["over_category_limit"]
    team = await check(client, agent_id="buyer-02", amount_usd=30, policy={"team_monthly_limit_usd": 50})
    assert team["reasons"] == ["over_team_limit"]
    new = await check(client, merchant="other.example.com", policy={"ask_on_new_merchant": True})
    assert new["reasons"] == ["new_merchant"]


async def test_ac05_stateless_price_mcp_and_summary_auth(client: httpx.AsyncClient) -> None:
    unpaid = await client.post(ROUTE, json={"agent_id": "a", "amount_usd": 1, "merchant": "a.com"})
    assert unpaid.status_code == 402 and unpaid.json()["amount_usdc"] == "0.01"
    tools = (await client.get("/mcp/tools")).json()["tools"]
    assert next(t for t in tools if t["name"] == "check_spend")["credits"] == 1
    assert (await client.get("/v1/spend/summary")).status_code == 401
    bad = await client.post(ROUTE, json={"agent_id": "a", "amount_usd": 1, "merchant": "nope"}, headers=KEY)
    assert bad.status_code in (401, 422)


def test_stateless_rules() -> None:
    payload = SpendCheckRequest(agent_id="a", amount_usd=30, merchant="a.com", spent_month_usd=90,
                                policy={"monthly_limit_usd": 100, "team_monthly_limit_usd": 1})
    totals = Totals(today=0, month=90, category_month=0, team_month=0, merchant_seen=True)
    assert decide(payload, totals, stateful=False) == ("BLOCK", ["over_monthly_limit"])
    payload = SpendCheckRequest(agent_id="a", amount_usd=5, merchant="a.com", category="ads",
                                policy={"allowed_categories": ["travel"], "allowed_merchants": ["b.com"]})
    totals = Totals(today=0, month=0, category_month=0, team_month=0, merchant_seen=True)
    assert decide(payload, totals, stateful=False) == ("ASK_HUMAN", ["merchant_not_allowed", "category_not_allowed"])

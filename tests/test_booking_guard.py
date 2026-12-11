"""Pruebas de /v1/travel/booking-guard (specs/20-booking-guard.spec.md)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import httpx

from tests import helpers

ROUTE = "/v1/travel/booking-guard"
KEY = {"X-API-Key": helpers.API_KEY}


def day(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


async def guard(client: httpx.AsyncClient, **body: Any) -> httpx.Response:
    base = {"kind": "hotel", "merchant": "example-hotel.com", "amount_usd": 240, "check_in": day(30),
            "check_out": day(33), "refundable": True}
    return await client.post(ROUTE, json={**base, **body}, headers=KEY)


async def test_ac01_refundable_hotel_is_approved(client: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    response = await guard(client)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["decision"] == "APPROVE" and body["reasons"] == []
    assert body["nights"] == 3 and body["per_night_usd"] == 80
    assert len(body["decision_id"]) == 64 and body["approval_message"].startswith("OK to pay")
    assert helpers.credits_of(db_path) == 9


async def test_ac02_needs_a_person_with_spanish_message(client: httpx.AsyncClient, api_key: str) -> None:
    body = (await guard(client, amount_usd=420, merchant="WWW.Other-Hotel.com", summary_language="es",
                        policy={"allowed_merchants": ["example-hotel.com"]})).json()
    assert body["decision"] == "ASK_HUMAN"
    assert body["reasons"] == ["above_auto_approve", "merchant_not_allowed"]
    assert body["merchant"] == "other-hotel.com"
    assert "Responde SÍ" in body["approval_message"] and "420.00 USD" in body["approval_message"]


async def test_ac03_blocks(client: httpx.AsyncClient, api_key: str) -> None:
    past = (await guard(client, check_in=day(-1), check_out=day(2))).json()
    assert past["decision"] == "BLOCK" and past["reasons"] == ["date_in_past"]
    dates = (await guard(client, check_out=day(30))).json()
    assert dates["reasons"] == ["bad_dates"]
    both = (await guard(client, amount_usd=5000, policy={"blocked_merchants": ["example-hotel.com"]})).json()
    assert both["decision"] == "BLOCK" and both["reasons"] == ["merchant_blocked", "above_hard_limit"]
    budget = (await guard(client, policy={"remaining_budget_usd": 100})).json()
    assert budget["reasons"] == ["over_budget"]


async def test_ac04_refund_rules_and_soon(client: httpx.AsyncClient, api_key: str) -> None:
    no_refund = (await guard(client, refundable=False)).json()
    assert no_refund["decision"] == "ASK_HUMAN" and no_refund["reasons"] == ["non_refundable"]
    unknown = (await guard(client, refundable=None, summary_language="pt")).json()
    assert unknown["reasons"] == ["refund_unknown"] and "Responda SIM" in unknown["approval_message"]
    allowed = (await guard(client, refundable=False, policy={"allow_non_refundable": True})).json()
    assert allowed["decision"] == "APPROVE"
    expired = (await guard(client, refundable=None, free_cancellation_until="2020-01-01T00:00:00Z")).json()
    assert expired["reasons"] == ["non_refundable"]
    soon = (await guard(client, kind="tour", check_in=day(1), check_out=None)).json()
    assert soon["reasons"] == ["starts_within_48h"] and soon["nights"] is None
    night = (await guard(client, policy={"max_per_night_usd": 50})).json()
    assert night["reasons"] == ["per_night_above_limit"]


async def test_ac05_errors_price_and_mcp(client: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    bad = await guard(client, merchant="not a domain")
    assert bad.status_code == 422 and helpers.credits_of(db_path) == 10
    unpaid = await client.post(ROUTE, json={"kind": "hotel", "merchant": "a.com", "amount_usd": 1,
                                            "check_in": day(10)})
    assert unpaid.status_code == 402 and unpaid.json()["amount_usdc"] == "0.03"
    tools = (await client.get("/mcp/tools")).json()["tools"]
    tool = next(t for t in tools if t["name"] == "check_travel_booking")
    assert tool["credits"] == 1

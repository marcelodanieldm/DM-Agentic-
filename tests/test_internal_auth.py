"""Autorización interna para trabajos de Virtuals ACP (specs/11-acp-seller.spec.md, sección 4)."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import respx
from fastapi import FastAPI

from tests import helpers
from tests.conftest import make_client

TOKEN = "itok_" + "a" * 40
BODY = {"network": "base", "token_address": helpers.BASE_TOKEN}


def mock_goplus(upstream: respx.MockRouter) -> respx.Route:
    payload = helpers.goplus_ok(helpers.BASE_TOKEN, helpers.safe_base_token())
    return upstream.get(helpers.GOPLUS + helpers.GOPLUS_BASE_PATH).mock(return_value=httpx.Response(200, json=payload))


async def test_ac01_internal_token_authorizes_without_charge(
    app_factory: Callable[..., FastAPI], upstream: respx.MockRouter, db_path: str
) -> None:
    mock_goplus(upstream)
    async with make_client(app_factory(internal_api_token=TOKEN)) as http:
        response = await http.post("/v1/pre-trade", json=BODY, headers={"X-Internal-Token": TOKEN})

    assert response.status_code == 200, response.text
    assert response.json()["billing"] == {"method": "acp_escrow", "amount_usdc": "0", "credits_charged": 0}
    assert helpers.charges(db_path) == []


async def test_ac02_wrong_or_disabled_token_is_401(
    app_factory: Callable[..., FastAPI], upstream: respx.MockRouter
) -> None:
    goplus = mock_goplus(upstream)
    async with make_client(app_factory(internal_api_token=TOKEN)) as http:
        wrong = await http.post("/v1/pre-trade", json=BODY, headers={"X-Internal-Token": "nope"})
    async with make_client(app_factory()) as http:
        disabled = await http.post("/v1/pre-trade", json=BODY, headers={"X-Internal-Token": TOKEN})

    assert (wrong.status_code, disabled.status_code) == (401, 401)
    assert wrong.json()["error"] == "invalid_api_key"
    assert not goplus.called


async def test_ac02b_free_route_ignores_header(app_factory: Callable[..., FastAPI]) -> None:
    async with make_client(app_factory()) as http:
        response = await http.post(
            "/v1/travel-bridge", json={"destination": "Patagonia"}, headers={"X-Internal-Token": "x"}
        )

    assert response.status_code == 200


async def test_ac03_header_hidden_from_openapi(client: httpx.AsyncClient) -> None:
    assert "X-Internal-Token" not in (await client.get("/openapi.json")).text

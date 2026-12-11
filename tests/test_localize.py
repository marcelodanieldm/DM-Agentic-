"""Pruebas de /v1/localize (specs/21-localize.spec.md)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI

from src.services.localize_service import check_integrity
from tests import helpers
from tests.conftest import make_client

ROUTE = "/v1/localize"
KEY = {"X-API-Key": helpers.API_KEY}
ITEM = {"id": "sku-1", "kind": "title", "text": "Iguazu Falls day tour - 89 USD. Book at https://example.com/iguazu"}


@pytest.fixture
async def gemini_client(app_factory: Callable[..., FastAPI], db_path: str) -> AsyncIterator[httpx.AsyncClient]:
    application = app_factory(gemini_api_key="gk_test_valor_secreto_0123456789")
    helpers.seed_api_key(db_path, credits=10)
    async with make_client(application) as http:
        yield http


def mock(upstream: respx.MockRouter, items: list[dict[str, Any]], status: int = 200) -> respx.Route:
    return upstream.post(helpers.GEMINI_URL).mock(
        return_value=httpx.Response(status, json=helpers.gemini_json({"items": items}))
    )


async def localize(client: httpx.AsyncClient, **body: Any) -> httpx.Response:
    return await client.post(ROUTE, json={"target": "es", "items": [ITEM], "glossary": ["Iguazu"], **body},
                             headers=KEY)


async def test_ac01_faithful_translation(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    mock(upstream, [{"id": "sku-1", "text": "Excursión de un día a las Cataratas del Iguazu - 89 USD. "
                                            "Reserva en https://example.com/iguazu"}])
    response = await localize(gemini_client)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["locale"] == "es-419" and body["all_ok"] is True
    assert body["items"][0]["integrity_ok"] is True and body["items"][0]["issues"] == []
    assert helpers.credits_of(db_path) == 9


async def test_ac02_changed_price_is_flagged_and_charged(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    mock(upstream, [{"id": "sku-1", "text": "Excursión a las Cataratas - 98 EUR. Reserva en https://example.com"}])
    body = (await localize(gemini_client)).json()
    assert body["all_ok"] is False
    assert body["items"][0]["issues"] == ["number_changed", "currency_changed", "url_changed",
                                          "glossary_term_missing"]
    assert helpers.credits_of(db_path) == 9


@pytest.mark.parametrize("items", [[{"id": "other", "text": "x"}], []])
async def test_ac03_bad_model_answer_is_503_not_charged(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str, items: list[dict[str, Any]]
) -> None:
    mock(upstream, items)
    assert (await localize(gemini_client)).status_code == 503
    assert helpers.credits_of(db_path) == 10


@pytest.mark.parametrize("body", [
    {"items": [{"id": "a", "text": "x" * 2000}, {"id": "b", "text": "y" * 1001}]},
    {"items": [{"id": "a", "text": "x"}, {"id": "a", "text": "y"}]},
    {"locale": "pt-BR"},
])
async def test_ac04_invalid_input_is_422(gemini_client: httpx.AsyncClient, db_path: str, body: dict) -> None:
    assert (await localize(gemini_client, **body)).status_code == 422
    assert helpers.credits_of(db_path) == 10


async def test_ac05_price_and_mcp(client: httpx.AsyncClient) -> None:
    unpaid = await client.post(ROUTE, json={"target": "pt", "items": [ITEM]})
    assert unpaid.status_code == 402 and unpaid.json()["amount_usdc"] == "0.03"
    tools = (await client.get("/mcp/tools")).json()["tools"]
    assert next(t for t in tools if t["name"] == "localize_for_agents")["credits"] == 1


def test_integrity_rules() -> None:
    assert check_integrity("Price 1,500.00 USD", "Precio 1,500.00 USD", []) == []
    assert check_integrity("Write to info@example.com", "Escribe a otro@example.com", []) == ["email_changed"]
    assert check_integrity("hola", "   ", []) == ["empty"]

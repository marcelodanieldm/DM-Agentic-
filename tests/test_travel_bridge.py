"""Pruebas de Travel Bridge (specs/04-travel-bridge.spec.md)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI

from tests import helpers
from tests.conftest import make_client

ROUTE = "/v1/travel-bridge"
NOTE = "Indicative catalog: prices and slots are not live availability, and there is no online booking."
TITLES_ZH = ["阿根廷巴塔哥尼亚冰川私人定制摄影之旅 (4天3晚)", "肯尼亚马赛马拉奢华帐篷野生动物观察之旅"]
TITLES_ES = ["Expedición Privada Glaciares Patagonia (4D/3N)", "Safari Fotográfico Privado Masái Mara"]
TITLES_EN = ["Private Patagonia Glacier Expedition (4D/3N)", "Private Photo Safari in the Maasai Mara"]


def catalog(titles: list[str]) -> list[dict[str, Any]]:
    return [
        {
            "package_id": "PAT-GLACIER-VIP-01",
            "destination": "El Calafate & Ushuaia (Patagonia)",
            "localized_title": titles[0],
            "net_price_usd": 1420.0,
            "platform_fee_pct": 15.0,
            "payment_methods": ["Alipay", "WeChat Pay", "USDC", "Stripe"],
            "available_slots": 4,
        },
        {
            "package_id": "AFR-SAFARI-LUX-02",
            "destination": "Maasai Mara (Kenya) - Europe connection",
            "localized_title": titles[1],
            "net_price_usd": 2150.0,
            "platform_fee_pct": 14.0,
            "payment_methods": ["Alipay", "WeChat Pay", "USDC"],
            "available_slots": 2,
        },
    ]


async def test_tb01_happy_path_without_payment(client: httpx.AsyncClient, db_path: str) -> None:
    body = {"destination": "Patagonia", "output_language": "zh-CN", "passengers": 3, "budget_usd": 2000.5}

    response = await client.post(ROUTE, json=body)

    assert response.status_code == 200
    assert response.headers["X-Request-ID"]
    assert response.json() == {"query": body, "results": catalog(TITLES_ZH), "settlement_note": NOTE}
    assert helpers.charges(db_path) == []


async def test_tb02_defaults_are_echoed(client: httpx.AsyncClient) -> None:
    response = await client.post(ROUTE, json={"destination": "  Tokyo  "})

    assert response.status_code == 200
    assert response.json()["query"] == {
        "destination": "Tokyo",
        "output_language": "zh-CN",
        "passengers": 2,
        "budget_usd": 1500.0,
    }
    assert response.json()["results"] == catalog(TITLES_ZH)


@pytest.mark.parametrize(("language", "titles"), [("es", TITLES_ES), ("en", TITLES_EN)])
async def test_tb03_titles_follow_the_output_language(
    client: httpx.AsyncClient, language: str, titles: list[str]
) -> None:
    response = await client.post(ROUTE, json={"destination": "Kenya", "output_language": language})

    assert response.status_code == 200
    assert response.json()["query"]["output_language"] == language
    assert response.json()["results"] == catalog(titles)


@pytest.mark.parametrize(
    "body",
    [
        {"destination": "Marte", "passengers": 20, "budget_usd": 1},
        {"destination": "Patagonia", "passengers": 1, "budget_usd": 999999},
        {"destination": "x"},
    ],
)
async def test_tb04_search_fields_do_not_filter_results(client: httpx.AsyncClient, body: dict[str, Any]) -> None:
    response = await client.post(ROUTE, json=body)

    assert response.status_code == 200
    assert response.json()["results"] == catalog(TITLES_ZH)


async def test_tb05_payment_headers_are_ignored(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    base_rpc = upstream.post(helpers.BASE_RPC).mock(return_value=httpx.Response(200, json=helpers.base_receipt()))
    body = {"destination": "Patagonia"}

    with_key = await client.post(ROUTE, json=body, headers={"X-API-Key": api_key})
    fake_key = await client.post(ROUTE, json=body, headers={"X-API-Key": "sk_inventada"})
    with_proof = await client.post(ROUTE, json=body, headers={"X-Payment-Tx": f"base:{helpers.BASE_TX}"})
    bad_proof = await client.post(ROUTE, json=body, headers={"X-Payment-Tx": "cualquier-cosa"})

    assert [r.status_code for r in (with_key, fake_key, with_proof, bad_proof)] == [200, 200, 200, 200]
    assert not base_rpc.called
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"output_language": "es"},
        {"destination": ""},
        {"destination": "   "},
        {"destination": "d" * 121},
        {"destination": "Patagonia", "output_language": "fr"},
        {"destination": "Patagonia", "output_language": "ZH-CN"},
        {"destination": "Patagonia", "passengers": 0},
        {"destination": "Patagonia", "passengers": 21},
        {"destination": "Patagonia", "passengers": 2.5},
        {"destination": "Patagonia", "passengers": "dos"},
        {"destination": "Patagonia", "budget_usd": 0},
        {"destination": "Patagonia", "budget_usd": -100},
        {"destination": "Patagonia", "budget_usd": "mucho"},
        {"destination": "Patagonia", "extra": "campo"},
        {"destination": 123},
        {"destination": None},
        ["Patagonia"],
        {"destino": "Patagonia"},
        {"destination": "Patagonia", "idioma_salida": "es"},
    ],
)
async def test_tb06_tb10_invalid_payload_returns_422(client: httpx.AsyncClient, body: Any) -> None:
    response = await client.post(ROUTE, json=body)

    assert response.status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        {"destination": "Patagonia", "passengers": 1},
        {"destination": "Patagonia", "passengers": 20},
        {"destination": "d" * 120},
        {"destination": "Patagonia", "budget_usd": 0.01},
    ],
)
async def test_tb07_boundary_values_are_accepted(client: httpx.AsyncClient, body: dict[str, Any]) -> None:
    response = await client.post(ROUTE, json=body)

    assert response.status_code == 200


async def test_tb08_free_route_is_rate_limited(app_factory: Callable[..., FastAPI]) -> None:
    application = app_factory(rate_limit_per_minute=2)

    async with make_client(application) as http:
        responses = [await http.post(ROUTE, json={"destination": "Patagonia"}) for _ in range(3)]

    assert [r.status_code for r in responses] == [200, 200, 429]
    assert responses[2].json()["error"] == "rate_limit_exceeded"
    assert int(responses[2].headers["Retry-After"]) >= 1


async def test_tb09_discovery(client: httpx.AsyncClient) -> None:
    tools = {tool["name"]: tool for tool in (await client.get("/mcp/tools")).json()["tools"]}
    tool = tools["search_china_ready_travel"]
    assert tool["description"] == (
        "Returns a fixed catalog of travel packages with titles in Mandarin, English or Spanish and the "
        "payment methods each accepts, including Alipay and WeChat Pay. Free to call."
    )
    assert tool["method"] == "POST"
    assert tool["endpoint"] == ROUTE
    assert tool["price_usdc"] == "0"
    assert tool["credits"] == 0
    assert tool["networks"] == []
    schema = tool["inputSchema"]
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["destination"]
    assert set(schema["properties"]) == {"destination", "output_language", "passengers", "budget_usd"}
    assert schema["properties"]["output_language"]["enum"] == ["zh-CN", "en", "es"]
    assert (schema["properties"]["passengers"]["minimum"], schema["properties"]["passengers"]["maximum"]) == (1, 20)

    text = (await client.get("/llms.txt")).text
    for fragment in ("POST /v1/travel-bridge", "Free", "search_china_ready_travel", '"destination"'):
        assert fragment in text, fragment

    health = (await client.get("/")).json()
    assert {"path": ROUTE, "price_usdc": "0", "credits": 0} in health["endpoints"]

    operation = (await client.get("/openapi.json")).json()["paths"][ROUTE]["post"]
    assert {"200", "422", "429"} <= set(operation["responses"])
    assert "402" not in operation["responses"]

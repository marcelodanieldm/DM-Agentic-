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
NOTE = "Reserva instantánea vía webhook con retención automática de comisión."
TITLES_ZH = ["阿根廷巴塔哥尼亚冰川私人定制摄影之旅 (4天3晚)", "肯尼亚马赛马拉奢华帐篷野生动物观察之旅"]
TITLES_ES = ["Expedición Privada Glaciares Patagonia (4D/3N)", "Safari Fotográfico Privado Masái Mara"]


def catalog(titles: list[str]) -> list[dict[str, Any]]:
    return [
        {
            "id_paquete": "PAT-GLACIER-VIP-01",
            "destino": "El Calafate & Ushuaia (Patagonia)",
            "titulo_localizado": titles[0],
            "precio_neto_usd": 1420.0,
            "comision_plataforma_pct": 15.0,
            "metodos_pago_habilitados": ["Alipay", "WeChat Pay", "USDC", "Stripe"],
            "cupos_disponibles": 4,
        },
        {
            "id_paquete": "AFR-SAFARI-LUX-02",
            "destino": "Masái Mara (Kenia) - Conexión Europa",
            "titulo_localizado": titles[1],
            "precio_neto_usd": 2150.0,
            "comision_plataforma_pct": 14.0,
            "metodos_pago_habilitados": ["Alipay", "WeChat Pay", "USDC"],
            "cupos_disponibles": 2,
        },
    ]


async def test_tb01_happy_path_without_payment(client: httpx.AsyncClient, db_path: str) -> None:
    body = {"destino": "Patagonia", "idioma_salida": "zh-CN", "pasajeros": 3, "presupuesto_usd": 2000.5}

    response = await client.post(ROUTE, json=body)

    assert response.status_code == 200
    assert response.headers["X-Request-ID"]
    assert response.json() == {"consulta": body, "resultados": catalog(TITLES_ZH), "nota_liquidacion": NOTE}
    assert helpers.charges(db_path) == []


async def test_tb02_defaults_are_echoed(client: httpx.AsyncClient) -> None:
    response = await client.post(ROUTE, json={"destino": "  Tokyo  "})

    assert response.status_code == 200
    assert response.json()["consulta"] == {
        "destino": "Tokyo",
        "idioma_salida": "zh-CN",
        "pasajeros": 2,
        "presupuesto_usd": 1500.0,
    }
    assert response.json()["resultados"] == catalog(TITLES_ZH)


@pytest.mark.parametrize("language", ["es", "en"])
async def test_tb03_other_languages_get_spanish_titles(client: httpx.AsyncClient, language: str) -> None:
    response = await client.post(ROUTE, json={"destino": "Kenia", "idioma_salida": language})

    assert response.status_code == 200
    assert response.json()["consulta"]["idioma_salida"] == language
    assert response.json()["resultados"] == catalog(TITLES_ES)


@pytest.mark.parametrize(
    "body",
    [
        {"destino": "Marte", "pasajeros": 20, "presupuesto_usd": 1},
        {"destino": "Patagonia", "pasajeros": 1, "presupuesto_usd": 999999},
        {"destino": "x"},
    ],
)
async def test_tb04_search_fields_do_not_filter_results(client: httpx.AsyncClient, body: dict[str, Any]) -> None:
    response = await client.post(ROUTE, json=body)

    assert response.status_code == 200
    assert response.json()["resultados"] == catalog(TITLES_ZH)


async def test_tb05_payment_headers_are_ignored(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    base_rpc = upstream.post(helpers.BASE_RPC).mock(return_value=httpx.Response(200, json=helpers.base_receipt()))
    body = {"destino": "Patagonia"}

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
        {"idioma_salida": "es"},
        {"destino": ""},
        {"destino": "   "},
        {"destino": "d" * 121},
        {"destino": "Patagonia", "idioma_salida": "fr"},
        {"destino": "Patagonia", "idioma_salida": "ZH-CN"},
        {"destino": "Patagonia", "pasajeros": 0},
        {"destino": "Patagonia", "pasajeros": 21},
        {"destino": "Patagonia", "pasajeros": 2.5},
        {"destino": "Patagonia", "pasajeros": "dos"},
        {"destino": "Patagonia", "presupuesto_usd": 0},
        {"destino": "Patagonia", "presupuesto_usd": -100},
        {"destino": "Patagonia", "presupuesto_usd": "mucho"},
        {"destino": "Patagonia", "extra": "campo"},
        {"destino": 123},
        {"destino": None},
        ["Patagonia"],
    ],
)
async def test_tb06_invalid_payload_returns_422(client: httpx.AsyncClient, body: Any) -> None:
    response = await client.post(ROUTE, json=body)

    assert response.status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        {"destino": "Patagonia", "pasajeros": 1},
        {"destino": "Patagonia", "pasajeros": 20},
        {"destino": "d" * 120},
        {"destino": "Patagonia", "presupuesto_usd": 0.01},
    ],
)
async def test_tb07_boundary_values_are_accepted(client: httpx.AsyncClient, body: dict[str, Any]) -> None:
    response = await client.post(ROUTE, json=body)

    assert response.status_code == 200


async def test_tb08_free_route_is_rate_limited(app_factory: Callable[..., FastAPI]) -> None:
    application = app_factory(rate_limit_per_minute=2)

    async with make_client(application) as http:
        responses = [await http.post(ROUTE, json={"destino": "Patagonia"}) for _ in range(3)]

    assert [r.status_code for r in responses] == [200, 200, 429]
    assert responses[2].json()["error"] == "rate_limit_exceeded"
    assert int(responses[2].headers["Retry-After"]) >= 1


async def test_tb09_discovery(client: httpx.AsyncClient) -> None:
    tools = {tool["name"]: tool for tool in (await client.get("/mcp/tools")).json()["tools"]}
    tool = tools["search_china_ready_travel"]
    assert tool["description"] == (
        "Devuelve un catálogo fijo de paquetes turísticos con título en mandarín o español y medios de pago "
        "Alipay y WeChat Pay. Consulta gratuita."
    )
    assert tool["method"] == "POST"
    assert tool["endpoint"] == ROUTE
    assert tool["price_usdc"] == "0"
    assert tool["credits"] == 0
    assert tool["networks"] == []
    schema = tool["inputSchema"]
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["destino"]
    assert set(schema["properties"]) == {"destino", "idioma_salida", "pasajeros", "presupuesto_usd"}
    assert schema["properties"]["idioma_salida"]["enum"] == ["zh-CN", "en", "es"]
    assert (schema["properties"]["pasajeros"]["minimum"], schema["properties"]["pasajeros"]["maximum"]) == (1, 20)

    text = (await client.get("/llms.txt")).text
    for fragment in ("POST /v1/travel-bridge", "Gratis", "search_china_ready_travel", '"destino"'):
        assert fragment in text, fragment

    health = (await client.get("/")).json()
    assert {"path": ROUTE, "price_usdc": "0", "credits": 0} in health["endpoints"]

    operation = (await client.get("/openapi.json")).json()["paths"][ROUTE]["post"]
    assert {"200", "422", "429"} <= set(operation["responses"])
    assert "402" not in operation["responses"]

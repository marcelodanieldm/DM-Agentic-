"""Pruebas del Oráculo Cambiario LatAm (specs/03-oracle-latam.spec.md)."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
import respx

from tests import helpers

ROUTE = "/v1/oracle-latam"
PRICE_UNITS = 250_000
LIVE_PRICES = ["1764.79", "1764.89", "1764.90", "1765.00", "1765.30", "1765.37", "1765.38", "1765.40", "1765.70", "1765.99"]
SOURCES = [helpers.DOLAR_OFICIAL_URL, helpers.DOLAR_BLUE_URL, helpers.BINANCE]


@dataclass
class Sources:
    oficial: respx.Route
    blue: respx.Route
    binance: respx.Route

    @property
    def any_called(self) -> bool:
        return self.oficial.called or self.blue.called or self.binance.called


def mock_sources(
    upstream: respx.MockRouter,
    *,
    oficial: Any = 1000,
    blue: Any = 1000,
    p2p: list[Any] | None = None,
) -> Sources:
    prices = ["1000"] if p2p is None else p2p
    return Sources(
        oficial=upstream.get(helpers.DOLAR_OFICIAL_URL).mock(
            return_value=httpx.Response(200, json=helpers.dolar_quote(oficial))
        ),
        blue=upstream.get(helpers.DOLAR_BLUE_URL).mock(return_value=httpx.Response(200, json=helpers.dolar_quote(blue))),
        binance=upstream.post(helpers.BINANCE_P2P_URL).mock(
            return_value=httpx.Response(200, json=helpers.binance_ads(prices))
        ),
    )


async def query(client: httpx.AsyncClient, api_key: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    response = await client.post(ROUTE, json={} if body is None else body, headers={"X-API-Key": api_key})
    assert response.status_code == 200, response.text
    return response.json()


# --------------------------------------------------------------------------- caminos felices


async def test_ol01_happy_path_with_api_key(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    mock_sources(upstream, oficial=1645, blue=1660, p2p=LIVE_PRICES)
    before = datetime.now(timezone.utc) - timedelta(seconds=1)

    response = await client.post(
        ROUTE, json={"pais": "AR", "indicador": "fx_arbitrage"}, headers={"X-API-Key": api_key}
    )

    assert response.status_code == 200
    body = response.json()
    timestamp = datetime.fromisoformat(body.pop("timestamp_utc"))
    assert timestamp.utcoffset() == timedelta(0)
    assert before <= timestamp <= datetime.now(timezone.utc) + timedelta(seconds=1)
    assert body == {
        "request_id": response.headers["X-Request-ID"],
        "pais": "AR",
        "indicador": "fx_arbitrage",
        "data": {
            "fx_oficial": 1645.0,
            "fx_blue": 1660.0,
            "usdt_p2p_promedio": 1765.27,
            "brecha_blue_porcentual": 0.91,
            "brecha_p2p_porcentual": 7.31,
            "ventana_arbitraje_detectada": True,
            "fuentes": SOURCES,
        },
        "billing": {"method": "api_key_credits", "amount_usdc": "0", "credits_charged": 1},
    }
    assert helpers.credits_of(db_path) == 9
    assert helpers.charges(db_path) == [
        {
            "route": ROUTE,
            "method": "api_key_credits",
            "client": helpers.API_KEY_CLIENT,
            "amount_usd": 0.25,
            "tx_ref": None,
        }
    ]


async def test_ol02_each_source_is_queried_once(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    sources = mock_sources(upstream)

    await query(client, api_key)

    assert (sources.oficial.call_count, sources.blue.call_count, sources.binance.call_count) == (1, 1, 1)
    assert json.loads(sources.binance.calls.last.request.content) == {
        "asset": "USDT",
        "fiat": "ARS",
        "tradeType": "BUY",
        "page": 1,
        "rows": 10,
    }


async def test_ol03_x402_payment_charges_twenty_five_cents(
    client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    mock_sources(upstream)
    rpc = upstream.post(helpers.SOLANA_RPC)
    headers = {"X-Payment-Tx": f"solana:{helpers.SOLANA_SIG}"}

    rpc.mock(return_value=httpx.Response(200, json=helpers.solana_transaction(pre=0, post=PRICE_UNITS - 1)))
    short = await client.post(ROUTE, json={}, headers=headers)
    rpc.mock(return_value=httpx.Response(200, json=helpers.solana_transaction(pre=0, post=PRICE_UNITS)))
    paid = await client.post(ROUTE, json={}, headers=headers)

    assert short.status_code == 402 and short.json()["error"] == "payment_not_confirmed"
    assert paid.status_code == 200
    assert paid.json()["billing"] == {"method": "x402_usdc", "amount_usdc": "0.25", "credits_charged": 0}
    assert helpers.charges(db_path) == [
        {"route": ROUTE, "method": "x402_usdc", "client": None, "amount_usd": 0.25, "tx_ref": helpers.SOLANA_SIG}
    ]


async def test_ol04_missing_payment_returns_402_with_exact_amount(
    client: httpx.AsyncClient, upstream: respx.MockRouter
) -> None:
    sources = mock_sources(upstream)

    response = await client.post(ROUTE, json={})

    assert response.status_code == 402
    body = response.json()
    assert body["error"] == "payment_required"
    assert body["amount_usdc"] == "0.25"
    assert body["credits_required"] == 1
    offers = {item["network"]: item for item in body["accepts"]}
    assert offers["base"]["pay_to"] == helpers.BASE_WALLET
    assert offers["solana"]["pay_to"] == helpers.SOLANA_WALLET
    assert all(item["amount_usdc"] == "0.25" for item in body["accepts"])
    assert not sources.any_called


@pytest.mark.parametrize(
    ("body", "country", "indicator"),
    [
        ({}, "AR", "fx_arbitrage"),
        ({"pais": "ar"}, "AR", "fx_arbitrage"),
        ({"pais": " Ar "}, "AR", "fx_arbitrage"),
        ({"indicador": "p2p_spread"}, "AR", "p2p_spread"),
    ],
)
async def test_ol05_defaults_and_normalization(
    client: httpx.AsyncClient,
    upstream: respx.MockRouter,
    api_key: str,
    body: dict[str, Any],
    country: str,
    indicator: str,
) -> None:
    mock_sources(upstream, blue=1100)

    payload = await query(client, api_key, body)

    assert payload["pais"] == country
    assert payload["indicador"] == indicator
    assert payload["data"]["brecha_blue_porcentual"] == 10.0


@pytest.mark.parametrize(
    "body",
    [
        {"pais": "BR"},
        {"pais": "MX"},
        {"pais": ""},
        {"pais": "ARG"},
        {"pais": None},
        {"pais": 54},
        {"indicador": "regulatory_alert"},
        {"indicador": "FX_ARBITRAGE"},
        {"indicador": "otro"},
        {"indicador": ""},
        {"indicador": None},
        {"pais": "AR", "extra": "campo"},
        ["AR"],
    ],
)
async def test_ol06_invalid_payload_returns_422_without_charging(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str, body: Any
) -> None:
    sources = mock_sources(upstream)

    response = await client.post(ROUTE, json=body, headers={"X-API-Key": api_key})

    assert response.status_code == 422
    assert not sources.any_called
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []


# --------------------------------------------------------------------------- reglas de decisión


@pytest.mark.parametrize(
    ("blue", "p2p", "window", "blue_gap", "p2p_gap"),
    [
        (1030, "1000", True, 3.0, 0.0),
        ("1029.99", "1000", False, 3.0, 0.0),
        (1000, "1030", True, 0.0, 3.0),
        (1000, "1029.99", False, 0.0, 3.0),
        (1029, "1029", False, 2.9, 2.9),
        (1500, "900", True, 50.0, -10.0),
        ("1000.05", "1000", False, 0.01, 0.0),
        ("1000.04", "1000", False, 0.0, 0.0),
    ],
    ids=[
        "blue_en_umbral",
        "blue_bajo_umbral",
        "p2p_en_umbral",
        "p2p_bajo_umbral",
        "ambas_bajo",
        "solo_blue",
        "redondeo_mitad_arriba",
        "redondeo_abajo",
    ],
)
async def test_ol07_arbitrage_window_threshold(
    client: httpx.AsyncClient,
    upstream: respx.MockRouter,
    api_key: str,
    blue: Any,
    p2p: str,
    window: bool,
    blue_gap: float,
    p2p_gap: float,
) -> None:
    mock_sources(upstream, oficial=1000, blue=blue, p2p=[p2p])

    data = (await query(client, api_key))["data"]

    assert data["ventana_arbitraje_detectada"] is window
    assert data["brecha_blue_porcentual"] == blue_gap
    assert data["brecha_p2p_porcentual"] == p2p_gap


async def test_ol08_negative_gaps_keep_their_sign(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    mock_sources(upstream, oficial=1000, blue=950, p2p=["900", "880"])

    data = (await query(client, api_key))["data"]

    assert data["usdt_p2p_promedio"] == 890.0
    assert data["brecha_blue_porcentual"] == -5.0
    assert data["brecha_p2p_porcentual"] == -11.0
    assert data["ventana_arbitraje_detectada"] is False


# --------------------------------------------------------------------------- fallos de fuentes


@pytest.mark.parametrize(
    "make_outcome",
    [
        lambda: httpx.ConnectTimeout("timeout"),
        lambda: httpx.ReadTimeout("timeout"),
        lambda: httpx.ConnectError("sin red"),
        lambda: httpx.Response(500, text="error"),
        lambda: httpx.Response(404, text="<html>404</html>"),
        lambda: httpx.Response(200, text="<html>no es json</html>"),
        lambda: httpx.Response(200, json=["lista"]),
        lambda: httpx.Response(200, json="texto"),
    ],
    ids=["connect_timeout", "read_timeout", "sin_red", "http_500", "http_404", "no_json", "lista", "texto"],
)
@pytest.mark.parametrize("source", ["oficial", "blue", "binance"])
async def test_ol09_any_source_failure_returns_503_without_charging(
    client: httpx.AsyncClient,
    upstream: respx.MockRouter,
    api_key: str,
    db_path: str,
    make_outcome: Callable[[], Any],
    source: str,
) -> None:
    sources = mock_sources(upstream)
    outcome = make_outcome()
    route: respx.Route = getattr(sources, source)
    if isinstance(outcome, Exception):
        route.mock(side_effect=outcome)
    else:
        route.mock(return_value=outcome)

    response = await client.post(ROUTE, json={}, headers={"X-API-Key": api_key})

    assert response.status_code == 503
    payload = response.json()
    assert payload["error"] == "upstream_unavailable"
    assert payload["request_id"] == response.headers["X-Request-ID"]
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []


@pytest.mark.parametrize(
    "quote",
    [
        {"moneda": "USD", "compra": 1000},
        helpers.dolar_quote(0),
        helpers.dolar_quote(-5),
        helpers.dolar_quote("abc"),
        helpers.dolar_quote(""),
        helpers.dolar_quote(True),
        helpers.dolar_quote(None),
        helpers.dolar_quote("NaN"),
        helpers.dolar_quote("Infinity"),
        helpers.dolar_quote([1000]),
        helpers.dolar_quote("1e999999999"),
        helpers.dolar_quote("1e-999999999"),
        helpers.dolar_quote("1e12"),
        helpers.dolar_quote("0.0000000001"),
    ],
    ids=[
        "ausente",
        "cero",
        "negativo",
        "texto",
        "vacio",
        "booleano",
        "nulo",
        "nan",
        "infinito",
        "lista",
        "exponente_enorme",
        "exponente_minimo",
        "sobre_el_maximo",
        "bajo_el_minimo",
    ],
)
@pytest.mark.parametrize("source", ["oficial", "blue"])
async def test_ol10_invalid_quote_returns_503_without_charging(
    client: httpx.AsyncClient,
    upstream: respx.MockRouter,
    api_key: str,
    db_path: str,
    quote: dict[str, Any],
    source: str,
) -> None:
    sources = mock_sources(upstream)
    getattr(sources, source).mock(return_value=httpx.Response(200, json=quote))

    response = await client.post(ROUTE, json={}, headers={"X-API-Key": api_key})

    assert response.status_code == 503
    assert response.json()["error"] == "upstream_unavailable"
    assert helpers.credits_of(db_path) == 10


@pytest.mark.parametrize(
    "payload",
    [
        helpers.binance_ads([]),
        {"code": "000002", "success": False, "data": None},
        {"code": "000000", "success": True},
        {"code": "000000", "success": True, "data": {"adv": {"price": "1000"}}},
        helpers.binance_ads(["abc", "", "0", "-3", True, None, "NaN"]),
        {"data": ["texto", 5, None, {}, {"adv": "texto"}, {"adv": {}}]},
    ],
    ids=["sin_avisos", "data_nulo", "sin_data", "data_no_lista", "precios_invalidos", "avisos_malformados"],
)
async def test_ol11_binance_without_valid_prices_returns_503(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str, payload: dict[str, Any]
) -> None:
    sources = mock_sources(upstream)
    sources.binance.mock(return_value=httpx.Response(200, json=payload))

    response = await client.post(ROUTE, json={}, headers={"X-API-Key": api_key})

    assert response.status_code == 503
    assert response.json()["error"] == "upstream_unavailable"
    assert helpers.credits_of(db_path) == 10


async def test_ol11b_invalid_ads_are_skipped(client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str) -> None:
    sources = mock_sources(upstream, oficial=1000)
    sources.binance.mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    {"adv": {"price": "1100"}},
                    {"adv": {"price": "abc"}},
                    "texto",
                    {"adv": {"price": "0"}},
                    {"adv": {"price": "1300"}},
                    {},
                ]
            },
        )
    )

    data = (await query(client, api_key))["data"]

    assert data["usdt_p2p_promedio"] == 1200.0
    assert data["brecha_p2p_porcentual"] == 20.0


async def test_ol12_numbers_and_numeric_strings_are_accepted(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    mock_sources(upstream, oficial="1000", blue=1050.5, p2p=[1100, "1100.50", 1101.0])

    data = (await query(client, api_key))["data"]

    assert data["fx_oficial"] == 1000.0
    assert data["fx_blue"] == 1050.5
    assert data["usdt_p2p_promedio"] == 1100.5
    assert data["brecha_blue_porcentual"] == 5.05
    assert data["brecha_p2p_porcentual"] == 10.05


async def test_ol13_x402_proof_survives_source_outage(
    client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    sources = mock_sources(upstream)
    upstream.post(helpers.BASE_RPC).mock(
        return_value=httpx.Response(200, json=helpers.base_receipt(amount=PRICE_UNITS))
    )
    headers = {"X-Payment-Tx": f"base:{helpers.BASE_TX}"}

    sources.binance.mock(side_effect=httpx.ReadTimeout("timeout"))
    failed = await client.post(ROUTE, json={}, headers=headers)
    after_failure = helpers.charges(db_path)
    sources.binance.mock(side_effect=None, return_value=httpx.Response(200, json=helpers.binance_ads(["1000"])))
    retried = await client.post(ROUTE, json={}, headers=headers)
    reused = await client.post(ROUTE, json={}, headers=headers)

    assert failed.status_code == 503
    assert after_failure == []
    assert retried.status_code == 200
    assert reused.status_code == 402 and reused.json()["error"] == "payment_already_used"
    assert [c["tx_ref"] for c in helpers.charges(db_path)] == [helpers.BASE_TX]


async def test_ol14_request_id_matches_header(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    mock_sources(upstream)

    first = await client.post(ROUTE, json={}, headers={"X-API-Key": api_key})
    second = await client.post(ROUTE, json={}, headers={"X-API-Key": api_key})

    assert first.json()["request_id"] == first.headers["X-Request-ID"]
    assert second.json()["request_id"] == second.headers["X-Request-ID"]
    assert first.json()["request_id"] != second.json()["request_id"]


async def test_ol15_discovery(client: httpx.AsyncClient) -> None:
    tools = {tool["name"]: tool for tool in (await client.get("/mcp/tools")).json()["tools"]}
    tool = tools["get_latam_fx_oracle"]
    assert tool["description"] == (
        "Devuelve la brecha cambiaria de Argentina entre el dólar oficial, el dólar blue y el precio P2P "
        "de USDT, e indica si hay ventana de arbitraje."
    )
    assert tool["method"] == "POST"
    assert tool["endpoint"] == ROUTE
    assert tool["price_usdc"] == "0.25"
    assert tool["credits"] == 1
    assert tool["networks"] == ["base", "solana"]
    schema = tool["inputSchema"]
    assert schema["additionalProperties"] is False
    assert schema.get("required", []) == []
    assert set(schema["properties"]) == {"pais", "indicador"}
    assert schema["properties"]["indicador"]["enum"] == ["fx_arbitrage", "p2p_spread"]

    text = (await client.get("/llms.txt")).text
    for fragment in ("POST /v1/oracle-latam", "0.25 USDC", "get_latam_fx_oracle", "usdt_p2p_promedio", '"pais"'):
        assert fragment in text, fragment

    operation = (await client.get("/openapi.json")).json()["paths"][ROUTE]["post"]
    assert {"200", "401", "402", "422", "429", "503"} <= set(operation["responses"])

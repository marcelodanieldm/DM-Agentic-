"""Pruebas del Oráculo LatAm (specs/03-module-oracle-latam.spec.md)."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
import respx

from src.services import oracle_latam_service
from tests import helpers

ROUTE = "/v1/oracle-latam"
PRICE_UNITS = 150_000
KEY_HEADER = {"X-API-Key": helpers.API_KEY}

OFFICIAL_URLS = {
    "AR": f"{helpers.DOLARAPI_AR}/v1/dolares/oficial",
    "BR": f"{helpers.DOLARAPI_BR}/v1/cotacoes/usd",
    "MX": f"{helpers.DOLARAPI_MX}/v1/cotizaciones/usd",
}
OFFICIAL_FIELDS = {"AR": "venta", "BR": "venda", "MX": "venta"}
TICKER_SYMBOLS = {"BR": "USDTBRL", "MX": "USDTMXN"}


@dataclass
class Sources:
    official: respx.Route
    crypto: respx.Route

    @property
    def calls(self) -> tuple[int, int]:
        return self.official.call_count, self.crypto.call_count


def mock_sources(upstream: respx.MockRouter, country: str = "AR", official: Any = 1000, crypto: Any = 1100) -> Sources:
    official_route = upstream.get(OFFICIAL_URLS[country]).mock(
        return_value=httpx.Response(200, json={"moneda": "USD", "compra": 1, OFFICIAL_FIELDS[country]: official})
    )
    if country == "AR":
        crypto_route = upstream.get(f"{helpers.DOLARAPI_AR}/v1/dolares/cripto").mock(
            return_value=httpx.Response(200, json={"moneda": "USD", "casa": "cripto", "venta": crypto})
        )
    else:
        symbol = TICKER_SYMBOLS[country]
        crypto_route = upstream.get(helpers.BINANCE_TICKER_URL, params={"symbol": symbol}).mock(
            return_value=httpx.Response(200, json={"symbol": symbol, "price": crypto})
        )
    return Sources(official=official_route, crypto=crypto_route)


async def quote(client: httpx.AsyncClient, country: str | None = None) -> dict[str, Any]:
    params = {} if country is None else {"country": country}
    response = await client.get(ROUTE, params=params, headers=KEY_HEADER)
    assert response.status_code == 200, response.text
    return response.json()


def expected_hash(body: dict[str, Any]) -> str:
    """Recalcula el hash como lo haría un cliente, a partir de la respuesta (spec 03, 6.4)."""
    canonical = json.dumps(
        {
            "arbitrage_signal": body["arbitrage_signal"],
            "country": body["country"],
            "official_rate_usd": f"{body['official_rate_usd']:.4f}",
            "parallel_or_crypto_rate_usd": f"{body['parallel_or_crypto_rate_usd']:.4f}",
            "spread_percentage": f"{body['spread_percentage']:.2f}",
            "timestamp_utc": body["timestamp_utc"],
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- caminos felices


async def test_or01_argentina_happy_path_with_api_key(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    sources = mock_sources(upstream, "AR", official=1645, crypto=1744.69)
    before = datetime.now(timezone.utc) - timedelta(seconds=2)

    response = await client.get(ROUTE, params={"country": "AR"}, headers=KEY_HEADER)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "country",
        "timestamp_utc",
        "official_rate_usd",
        "parallel_or_crypto_rate_usd",
        "spread_percentage",
        "arbitrage_signal",
        "data_signature_hash",
    }
    assert body["country"] == "AR"
    assert body["official_rate_usd"] == 1645.0
    assert body["parallel_or_crypto_rate_usd"] == 1744.69
    assert body["spread_percentage"] == 6.06
    assert body["arbitrage_signal"] == "NEUTRAL"
    assert body["timestamp_utc"].endswith("Z") and len(body["timestamp_utc"]) == 20
    timestamp = datetime.fromisoformat(body["timestamp_utc"])
    assert before <= timestamp <= datetime.now(timezone.utc) + timedelta(seconds=1)
    assert body["data_signature_hash"] == expected_hash(body)
    assert sources.calls == (1, 1)
    assert helpers.credits_of(db_path) == 7
    assert helpers.charges(db_path) == [
        {
            "route": ROUTE,
            "method": "api_key_credits",
            "client": helpers.API_KEY_CLIENT,
            "amount_usd": 0.15,
            "tx_ref": None,
        }
    ]


async def test_or02_default_country_is_argentina_and_timeout_is_three_seconds(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    sources = mock_sources(upstream, "AR")

    body = await quote(client)

    assert body["country"] == "AR"
    assert sources.calls == (1, 1)
    for route in (sources.official, sources.crypto):
        sent = route.calls.last.request
        assert sent.method == "GET"
        assert sent.extensions["timeout"]["read"] == 3.0


@pytest.mark.parametrize(
    ("country", "official", "crypto", "spread", "signal"),
    [
        ("BR", 5.7006, "5.74840000", 0.84, "COMPRESSED"),
        ("MX", 19.75, "20.03200000", 1.43, "COMPRESSED"),
    ],
)
async def test_or03_brazil_and_mexico_use_binance_spot(
    client: httpx.AsyncClient,
    upstream: respx.MockRouter,
    api_key: str,
    country: str,
    official: float,
    crypto: str,
    spread: float,
    signal: str,
) -> None:
    sources = mock_sources(upstream, country, official=official, crypto=crypto)

    body = await quote(client, country)

    assert body["country"] == country
    assert body["official_rate_usd"] == official
    assert body["parallel_or_crypto_rate_usd"] == float(crypto)
    assert body["spread_percentage"] == spread
    assert body["arbitrage_signal"] == signal
    assert body["data_signature_hash"] == expected_hash(body)
    assert sources.calls == (1, 1)
    assert dict(sources.crypto.calls.last.request.url.params) == {"symbol": TICKER_SYMBOLS[country]}


async def test_or04_x402_payment_charges_fifteen_cents(
    client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    mock_sources(upstream)
    rpc = upstream.post(helpers.SOLANA_RPC)
    headers = {"X-Payment-Tx": f"solana:{helpers.SOLANA_SIG}"}

    rpc.mock(return_value=httpx.Response(200, json=helpers.solana_transaction(pre=0, post=PRICE_UNITS - 1)))
    short = await client.get(ROUTE, headers=headers)
    rpc.mock(return_value=httpx.Response(200, json=helpers.solana_transaction(pre=0, post=PRICE_UNITS)))
    paid = await client.get(ROUTE, headers=headers)

    assert short.status_code == 402 and short.json()["error"] == "payment_not_confirmed"
    assert paid.status_code == 200
    assert helpers.charges(db_path) == [
        {"route": ROUTE, "method": "x402_usdc", "client": None, "amount_usd": 0.15, "tx_ref": helpers.SOLANA_SIG}
    ]


# --------------------------------------------------------------------------- cobro y validación


async def test_or05_missing_payment_returns_402_with_exact_amount(
    client: httpx.AsyncClient, upstream: respx.MockRouter
) -> None:
    sources = mock_sources(upstream)

    response = await client.get(ROUTE, params={"country": "AR"})

    assert response.status_code == 402
    body = response.json()
    assert body["error"] == "payment_required"
    assert body["amount_usdc"] == "0.15"
    assert body["credits_required"] == 3
    offers = {item["network"]: item for item in body["accepts"]}
    assert offers["base"]["pay_to"] == helpers.BASE_WALLET
    assert offers["solana"]["pay_to"] == helpers.SOLANA_WALLET
    assert all(item["amount_usdc"] == "0.15" for item in body["accepts"])
    assert sources.calls == (0, 0)


async def test_or06_two_credits_are_not_enough(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    sources = mock_sources(upstream)
    helpers.set_credits(db_path, 2)

    response = await client.get(ROUTE, headers=KEY_HEADER)

    assert response.status_code == 402
    assert response.json()["error"] == "insufficient_credits"
    assert response.json()["credits_required"] == 3
    assert helpers.credits_of(db_path) == 2
    assert sources.calls == (0, 0)


@pytest.mark.parametrize(
    "params",
    [
        {"country": "ZZ"},
        {"country": "ar"},
        {"country": ""},
        {"country": "ARG"},
        {"country": "AR", "extra": "1"},
        {"pais": "AR"},
        {"indicador": "fx_arbitrage"},
    ],
    ids=["desconocido", "minusculas", "vacio", "tres_letras", "parametro_adicional", "nombre_anterior", "indicador"],
)
async def test_or07_invalid_query_returns_422_without_charging(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str, params: dict[str, str]
) -> None:
    sources = mock_sources(upstream)

    response = await client.get(ROUTE, params=params, headers=KEY_HEADER)

    assert response.status_code == 422
    assert sources.calls == (0, 0)
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []


async def test_or07b_post_is_no_longer_accepted(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    sources = mock_sources(upstream)

    response = await client.post(ROUTE, json={"pais": "AR"}, headers=KEY_HEADER)

    assert response.status_code == 405
    assert sources.calls == (0, 0)
    assert helpers.credits_of(db_path) == 10


# --------------------------------------------------------------------------- cálculo


@pytest.mark.parametrize(
    ("crypto", "spread", "signal"),
    [
        ("1150", 15.0, "NEUTRAL"),
        ("1150.01", 15.0, "HIGH_SPREAD"),
        ("1200", 20.0, "HIGH_SPREAD"),
        ("1030", 3.0, "NEUTRAL"),
        ("1029.99", 3.0, "COMPRESSED"),
        ("1090", 9.0, "NEUTRAL"),
        ("1000", 0.0, "COMPRESSED"),
        ("900", -10.0, "COMPRESSED"),
        ("1000.05", 0.01, "COMPRESSED"),
        ("1000.04", 0.0, "COMPRESSED"),
    ],
    ids=[
        "15_exacto",
        "sobre_15",
        "20",
        "3_exacto",
        "bajo_3",
        "9",
        "cero",
        "negativo",
        "redondeo_mitad_arriba",
        "redondeo_abajo",
    ],
)
async def test_or08_spread_and_signal_are_exact(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, crypto: str, spread: float, signal: str
) -> None:
    mock_sources(upstream, "AR", official=1000, crypto=crypto)

    body = await quote(client, "AR")

    assert body["spread_percentage"] == spread
    assert body["arbitrage_signal"] == signal
    assert body["data_signature_hash"] == expected_hash(body)


async def test_or09_rates_are_rounded_to_four_decimals_and_accept_text(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    mock_sources(upstream, "AR", official="1645.123456", crypto=1700.00005)

    body = await quote(client, "AR")

    assert body["official_rate_usd"] == 1645.1235
    assert body["parallel_or_crypto_rate_usd"] == 1700.0001
    assert body["spread_percentage"] == 3.34


def test_or10_signature_hash_matches_the_documented_example() -> None:
    canonical = (
        '{"arbitrage_signal":"NEUTRAL","country":"AR","official_rate_usd":"1645.0000",'
        '"parallel_or_crypto_rate_usd":"1744.6900","spread_percentage":"6.06",'
        '"timestamp_utc":"2026-12-05T05:30:00Z"}'
    )
    quote_model = oracle_latam_service.build_quote(
        "AR",
        oracle_latam_service.Fraction(1645),
        oracle_latam_service.Fraction("1744.69"),
        datetime(2026, 12, 5, 5, 30, 0, 987654, tzinfo=timezone.utc),
    )

    assert quote_model.data_signature_hash == hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert quote_model.timestamp_utc == datetime(2026, 12, 5, 5, 30, 0, tzinfo=timezone.utc)


# --------------------------------------------------------------------------- caché


async def test_or11_second_call_within_60s_uses_the_cache(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    sources = mock_sources(upstream, "AR")

    first = await quote(client, "AR")
    second = await quote(client, "AR")

    assert sources.calls == (1, 1)
    assert second == first
    assert helpers.credits_of(db_path) == 4
    assert len(helpers.charges(db_path)) == 2


async def test_or11b_cache_is_per_country(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    helpers.set_credits(db_path, 20)
    argentina = mock_sources(upstream, "AR")
    brazil = mock_sources(upstream, "BR", official=5, crypto="5.5")

    first_ar = await quote(client, "AR")
    first_br = await quote(client, "BR")
    await quote(client, "AR")
    await quote(client, "BR")

    assert argentina.calls == (1, 1)
    assert brazil.calls == (1, 1)
    assert first_ar["country"] == "AR" and first_br["country"] == "BR"
    assert first_br["spread_percentage"] == 10.0


async def test_or11c_cache_expires_after_60_seconds(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = {"value": 1000.0}
    monkeypatch.setattr(oracle_latam_service, "_clock", lambda: now["value"])
    sources = mock_sources(upstream, "AR")

    await quote(client, "AR")
    now["value"] += 59.9
    await quote(client, "AR")
    calls_before_expiry = sources.calls
    now["value"] += 0.2
    await quote(client, "AR")

    assert calls_before_expiry == (1, 1)
    assert sources.calls == (2, 2)


async def test_or11d_concurrent_requests_share_one_fetch(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    sources = mock_sources(upstream, "AR")

    results = await asyncio.gather(*(quote(client, "AR") for _ in range(3)))

    assert sources.calls == (1, 1)
    assert all(result == results[0] for result in results)


async def test_or11e_failures_are_not_cached(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    sources = mock_sources(upstream, "AR")
    sources.crypto.mock(side_effect=httpx.ReadTimeout("timeout"))

    failed = await client.get(ROUTE, headers=KEY_HEADER)
    sources.crypto.mock(side_effect=None, return_value=httpx.Response(200, json={"venta": 1100}))
    recovered = await client.get(ROUTE, headers=KEY_HEADER)

    assert failed.status_code == 503
    assert recovered.status_code == 200
    assert helpers.credits_of(db_path) == 7


# --------------------------------------------------------------------------- fallos de fuentes


@pytest.mark.parametrize(
    "make_outcome",
    [
        lambda: httpx.ConnectTimeout("timeout"),
        lambda: httpx.ReadTimeout("timeout"),
        lambda: httpx.ConnectError("sin red"),
        lambda: httpx.Response(500, text="error"),
        lambda: httpx.Response(404, text="<html>404</html>"),
        lambda: httpx.Response(400, json={"code": -1121, "msg": "Invalid symbol."}),
        lambda: httpx.Response(200, text="<html>no es json</html>"),
        lambda: httpx.Response(200, json=["lista"]),
        lambda: httpx.Response(200, json="texto"),
        lambda: httpx.Response(200, json={"moneda": "USD", "compra": 1000}),
    ],
    ids=[
        "connect_timeout",
        "read_timeout",
        "sin_red",
        "http_500",
        "http_404",
        "http_400",
        "no_json",
        "lista",
        "texto",
        "sin_tasa",
    ],
)
@pytest.mark.parametrize(("country", "source"), [("AR", "official"), ("AR", "crypto"), ("BR", "official"), ("MX", "crypto")])
async def test_or12_any_source_failure_returns_503_without_charging(
    client: httpx.AsyncClient,
    upstream: respx.MockRouter,
    api_key: str,
    db_path: str,
    make_outcome: Callable[[], Any],
    country: str,
    source: str,
) -> None:
    sources = mock_sources(upstream, country)
    outcome = make_outcome()
    route: respx.Route = getattr(sources, source)
    if isinstance(outcome, Exception):
        route.mock(side_effect=outcome)
    else:
        route.mock(return_value=outcome)

    response = await client.get(ROUTE, params={"country": country}, headers=KEY_HEADER)

    assert response.status_code == 503
    payload = response.json()
    assert payload["error"] == "upstream_unavailable"
    assert payload["request_id"] == response.headers["X-Request-ID"]
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []


@pytest.mark.parametrize(
    "value",
    [0, -5, "abc", "", True, None, "NaN", "Infinity", [1000], "1e999999999", "1e-999999999", "1e12", "0.0000000001"],
    ids=[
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
@pytest.mark.parametrize("source", ["official", "crypto"])
async def test_or13_invalid_rate_returns_503_without_charging(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str, value: Any, source: str
) -> None:
    kwargs = {"official": value} if source == "official" else {"crypto": value}
    mock_sources(upstream, "AR", **kwargs)

    response = await client.get(ROUTE, headers=KEY_HEADER)

    assert response.status_code == 503
    assert response.json()["error"] == "upstream_unavailable"
    assert helpers.credits_of(db_path) == 10


async def test_or14_x402_proof_survives_source_outage(
    client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    sources = mock_sources(upstream, "AR")
    upstream.post(helpers.BASE_RPC).mock(
        return_value=httpx.Response(200, json=helpers.base_receipt(amount=PRICE_UNITS))
    )
    headers = {"X-Payment-Tx": f"base:{helpers.BASE_TX}"}

    sources.official.mock(side_effect=httpx.ReadTimeout("timeout"))
    failed = await client.get(ROUTE, headers=headers)
    after_failure = helpers.charges(db_path)
    sources.official.mock(side_effect=None, return_value=httpx.Response(200, json={"venta": 1000}))
    retried = await client.get(ROUTE, headers=headers)
    reused = await client.get(ROUTE, headers=headers)

    assert failed.status_code == 503
    assert after_failure == []
    assert retried.status_code == 200
    assert reused.status_code == 402 and reused.json()["error"] == "payment_already_used"
    assert [c["tx_ref"] for c in helpers.charges(db_path)] == [helpers.BASE_TX]


# --------------------------------------------------------------------------- descubrimiento


async def test_or15_discovery(client: httpx.AsyncClient) -> None:
    tools = {tool["name"]: tool for tool in (await client.get("/mcp/tools")).json()["tools"]}
    tool = tools["get_latam_fx_oracle"]
    assert tool["method"] == "GET"
    assert tool["endpoint"] == ROUTE
    assert tool["price_usdc"] == "0.15"
    assert tool["credits"] == 3
    assert tool["networks"] == ["base", "solana"]
    schema = tool["inputSchema"]
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert schema.get("required", []) == []
    assert set(schema["properties"]) == {"country"}
    assert schema["properties"]["country"]["enum"] == ["AR", "BR", "MX"]
    assert schema["properties"]["country"]["default"] == "AR"

    text = (await client.get("/llms.txt")).text
    for fragment in (
        "GET /v1/oracle-latam",
        "0.15 USDC",
        "3 créditos",
        "get_latam_fx_oracle",
        "country=",
        "data_signature_hash",
    ):
        assert fragment in text, fragment

    path = (await client.get("/openapi.json")).json()["paths"][ROUTE]
    assert set(path) == {"get"}
    assert {"200", "401", "402", "422", "429", "503"} <= set(path["get"]["responses"])
    assert [parameter["name"] for parameter in path["get"]["parameters"] if parameter["in"] == "query"] == ["country"]

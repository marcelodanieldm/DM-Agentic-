"""Pruebas de la adaptación turística a China (specs/04-module-tourism-esports.spec.md, Ruta A)."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI

from tests import helpers
from tests.conftest import make_client

ROUTE = "/v1/tourism/china-adapt"
ESPORTS_ROUTE = "/v1/esports/match-oracle"
GEMINI_KEY = "gk_test_valor_secreto_0123456789"
PRICE_UNITS = 200_000
KEY_HEADER = {"X-API-Key": helpers.API_KEY}
BODY = {
    "experience_title": "Expedición privada a glaciares de la Patagonia",
    "description_es_en": "Cuatro días con guía bilingüe y navegación frente al glaciar Perito Moreno.",
    "net_price_usd": 1420.0,
    "destination_region": "LATAM",
}
TITLE_ZH = "阿根廷巴塔哥尼亚冰川私人定制之旅"
COPY_ZH = "🧊 巴塔哥尼亚冰川私人团 📸 专业摄影向导,全程安全保障 #阿根廷旅行 #冰川"


@pytest.fixture
async def gemini_client(app_factory: Callable[..., FastAPI], db_path: str) -> AsyncIterator[httpx.AsyncClient]:
    application = app_factory(gemini_api_key=GEMINI_KEY)
    helpers.seed_api_key(db_path, credits=10)
    async with make_client(application) as http:
        yield http


def listing(title: Any = TITLE_ZH, copy: Any = COPY_ZH) -> dict[str, Any]:
    return helpers.gemini_json({"title_zh_cn": title, "xiaohongshu_copy_zh": copy})


def mock_gemini(upstream: respx.MockRouter, payload: dict[str, Any] | None = None) -> respx.Route:
    return upstream.post(helpers.GEMINI_URL).mock(
        return_value=httpx.Response(200, json=listing() if payload is None else payload)
    )


async def adapt(client: httpx.AsyncClient, **overrides: Any) -> httpx.Response:
    return await client.post(ROUTE, json={**BODY, **overrides}, headers=KEY_HEADER)


# --------------------------------------------------------------------------- camino feliz


async def test_ta01_happy_path_with_api_key(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    gemini = mock_gemini(upstream)

    response = await adapt(gemini_client)

    assert response.status_code == 200
    assert response.json() == {
        "title_zh_cn": TITLE_ZH,
        "xiaohongshu_copy_zh": COPY_ZH,
        "suggested_retail_cny": 11839.25,
        "alipay_wechat_ready": True,
    }
    assert response.headers["X-Request-ID"]
    assert gemini.call_count == 1
    assert helpers.credits_of(db_path) == 6
    assert helpers.charges(db_path) == [
        {
            "route": ROUTE,
            "method": "api_key_credits",
            "client": helpers.API_KEY_CLIENT,
            "amount_usd": 0.20,
            "tx_ref": None,
        }
    ]


async def test_ta02_gemini_request_shape(gemini_client: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    gemini = mock_gemini(upstream)

    await adapt(gemini_client)

    sent = gemini.calls.last.request
    assert str(sent.url) == helpers.GEMINI_URL
    assert sent.headers["x-goog-api-key"] == GEMINI_KEY
    assert sent.extensions["timeout"]["read"] == 3.5
    payload = json.loads(sent.content)
    assert set(payload) == {"systemInstruction", "contents", "generationConfig"}
    assert payload["generationConfig"] == {"temperature": 0, "responseMimeType": "application/json"}
    system_text = payload["systemInstruction"]["parts"][0]["text"]
    assert "title_zh_cn" in system_text and "xiaohongshu_copy_zh" in system_text and "Xiaohongshu" in system_text
    assert BODY["experience_title"] not in system_text
    assert json.loads(payload["contents"][0]["parts"][0]["text"]) == {
        "experience_title": BODY["experience_title"],
        "description_es_en": BODY["description_es_en"],
        "destination_region": "LATAM",
        "suggested_retail_cny": 11839.25,
    }


@pytest.mark.parametrize(
    ("net_price_usd", "expected_cny"),
    [
        (100, 833.75),
        (1420, 11839.25),
        (1, 8.34),
        (2, 16.68),
        (0.1, 0.83),
        (0.01, 0.08),
        (19.99, 166.67),
        (1_000_000_000, 8_337_500_000.0),
    ],
)
async def test_ta03_retail_price_applies_exactly_15_percent_margin_and_fixed_fx(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, net_price_usd: float, expected_cny: float
) -> None:
    mock_gemini(upstream)

    response = await adapt(gemini_client, net_price_usd=net_price_usd)

    assert response.status_code == 200
    assert response.json()["suggested_retail_cny"] == expected_cny


@pytest.mark.parametrize("region", ["LATAM", "USA", "EUROPE", "AFRICA"])
async def test_ta03b_every_region_is_accepted(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, region: str
) -> None:
    gemini = mock_gemini(upstream)

    response = await adapt(gemini_client, destination_region=region)

    assert response.status_code == 200
    assert json.loads(json.loads(gemini.calls.last.request.content)["contents"][0]["parts"][0]["text"])[
        "destination_region"
    ] == region


# --------------------------------------------------------------------------- validación y cobro


@pytest.mark.parametrize(
    "body",
    [
        {**BODY, "net_price_usd": 0},
        {**BODY, "net_price_usd": -5},
        {**BODY, "net_price_usd": -0.01},
        {**BODY, "net_price_usd": 1_000_000_000.01},
        {**BODY, "net_price_usd": "gratis"},
        {**BODY, "net_price_usd": None},
        {k: v for k, v in BODY.items() if k != "net_price_usd"},
        {k: v for k, v in BODY.items() if k != "experience_title"},
        {k: v for k, v in BODY.items() if k != "description_es_en"},
        {k: v for k, v in BODY.items() if k != "destination_region"},
        {**BODY, "experience_title": ""},
        {**BODY, "experience_title": "   "},
        {**BODY, "experience_title": "t" * 201},
        {**BODY, "description_es_en": "d" * 4001},
        {**BODY, "destination_region": "ASIA"},
        {**BODY, "destination_region": "latam"},
        {**BODY, "extra": "campo"},
        {**BODY, "experience_title": 123},
        {},
        [BODY],
    ],
    ids=[
        "precio_cero",
        "precio_negativo",
        "precio_apenas_negativo",
        "precio_sobre_el_maximo",
        "precio_texto",
        "precio_nulo",
        "falta_precio",
        "falta_titulo",
        "falta_descripcion",
        "falta_region",
        "titulo_vacio",
        "titulo_solo_espacios",
        "titulo_largo",
        "descripcion_larga",
        "region_desconocida",
        "region_minusculas",
        "campo_adicional",
        "tipo_incorrecto",
        "vacio",
        "cuerpo_lista",
    ],
)
async def test_ta04_invalid_payload_returns_422_without_charging(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str, body: Any
) -> None:
    gemini = mock_gemini(upstream)

    response = await gemini_client.post(ROUTE, json=body, headers=KEY_HEADER)

    assert response.status_code == 422
    assert not gemini.called
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []


@pytest.mark.parametrize("raw", [b'{"net_price_usd": NaN}', b'{"net_price_usd": Infinity}'])
async def test_ta04b_non_finite_price_is_rejected(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str, raw: bytes
) -> None:
    gemini = mock_gemini(upstream)
    body = json.dumps({k: v for k, v in BODY.items() if k != "net_price_usd"}).encode("utf-8")[:-1] + b", " + raw[1:]

    response = await gemini_client.post(
        ROUTE, content=body, headers={**KEY_HEADER, "Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert not gemini.called
    assert helpers.credits_of(db_path) == 10


async def test_ta04c_maximum_lengths_are_accepted(gemini_client: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    mock_gemini(upstream)

    response = await adapt(gemini_client, experience_title="t" * 200, description_es_en="d" * 4000)

    assert response.status_code == 200


async def test_ta05_missing_payment_returns_402_with_exact_amount(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter
) -> None:
    gemini = mock_gemini(upstream)

    response = await gemini_client.post(ROUTE, json=BODY)

    assert response.status_code == 402
    body = response.json()
    assert body["error"] == "payment_required"
    assert body["amount_usdc"] == "0.20"
    assert body["credits_required"] == 4
    offers = {item["network"]: item for item in body["accepts"]}
    assert offers["base"]["pay_to"] == helpers.BASE_WALLET
    assert offers["solana"]["pay_to"] == helpers.SOLANA_WALLET
    assert all(item["amount_usdc"] == "0.20" for item in body["accepts"])
    assert not gemini.called


async def test_ta05b_three_credits_are_not_enough(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    gemini = mock_gemini(upstream)
    helpers.set_credits(db_path, 3)

    response = await adapt(gemini_client)

    assert response.status_code == 402
    assert response.json()["error"] == "insufficient_credits"
    assert helpers.credits_of(db_path) == 3
    assert not gemini.called


async def test_ta06_x402_payment_charges_twenty_cents(
    app_factory: Callable[..., FastAPI], upstream: respx.MockRouter, db_path: str
) -> None:
    application = app_factory(gemini_api_key=GEMINI_KEY)
    mock_gemini(upstream)
    rpc = upstream.post(helpers.BASE_RPC)
    headers = {"X-Payment-Tx": f"base:{helpers.BASE_TX}"}

    async with make_client(application) as http:
        rpc.mock(return_value=httpx.Response(200, json=helpers.base_receipt(amount=PRICE_UNITS - 1)))
        short = await http.post(ROUTE, json=BODY, headers=headers)
        rpc.mock(return_value=httpx.Response(200, json=helpers.base_receipt(amount=PRICE_UNITS)))
        paid = await http.post(ROUTE, json=BODY, headers=headers)

    assert short.status_code == 402 and short.json()["error"] == "payment_not_confirmed"
    assert paid.status_code == 200
    assert helpers.charges(db_path) == [
        {"route": ROUTE, "method": "x402_usdc", "client": None, "amount_usd": 0.20, "tx_ref": helpers.BASE_TX}
    ]


# --------------------------------------------------------------------------- ficha


@pytest.mark.parametrize(
    ("title", "copy", "ready"),
    [
        (TITLE_ZH, COPY_ZH, True),
        ("Expedición a glaciares", COPY_ZH, False),
        (TITLE_ZH, "Ficha en español con emojis 📸", False),
        ("Glacier trip", "English copy only", False),
        ("冰川 Patagonia", "混合 texto mixto", True),
    ],
    ids=["ambos_en_chino", "titulo_sin_chino", "ficha_sin_chino", "ninguno", "mixto"],
)
async def test_ta07_ready_flag_requires_chinese_in_both_texts(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, title: str, copy: str, ready: bool
) -> None:
    mock_gemini(upstream, listing(title, copy))

    response = await adapt(gemini_client)

    assert response.status_code == 200
    assert response.json()["alipay_wechat_ready"] is ready
    assert response.json()["title_zh_cn"] == title


async def test_ta08_listing_texts_are_trimmed_and_truncated(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter
) -> None:
    mock_gemini(upstream, listing("  " + "冰" * 250 + "  ", "\n" + "川" * 2500 + "\n"))

    body = (await adapt(gemini_client)).json()

    assert body["title_zh_cn"] == "冰" * 200
    assert body["xiaohongshu_copy_zh"] == "川" * 2000


@pytest.mark.parametrize(
    "make_outcome",
    [
        lambda: httpx.ConnectTimeout("timeout"),
        lambda: httpx.ReadTimeout("timeout"),
        lambda: httpx.ConnectError("sin red"),
        lambda: httpx.Response(500, text="error"),
        lambda: httpx.Response(429, json={"error": {"status": "RESOURCE_EXHAUSTED"}}),
        lambda: httpx.Response(404, json={"error": {"message": "This model is no longer available to new users."}}),
        lambda: httpx.Response(200, text="<html>no es json</html>"),
        lambda: httpx.Response(200, json={"candidates": []}),
        lambda: httpx.Response(200, json=helpers.gemini_reply("no es json")),
        lambda: httpx.Response(200, json=helpers.gemini_reply('["冰川"]')),
        lambda: httpx.Response(200, json=helpers.gemini_json({"title_zh_cn": TITLE_ZH})),
        lambda: httpx.Response(200, json=helpers.gemini_json({"xiaohongshu_copy_zh": COPY_ZH})),
        lambda: httpx.Response(200, json=listing("", COPY_ZH)),
        lambda: httpx.Response(200, json=listing(TITLE_ZH, "   ")),
        lambda: httpx.Response(200, json=listing(None, COPY_ZH)),
        lambda: httpx.Response(200, json=listing(TITLE_ZH, ["lista"])),
        lambda: httpx.Response(200, json=listing(123, COPY_ZH)),
    ],
    ids=[
        "connect_timeout",
        "read_timeout",
        "sin_red",
        "http_500",
        "http_429",
        "http_404_modelo_retirado",
        "no_json",
        "sin_candidatos",
        "texto_no_json",
        "texto_json_lista",
        "falta_ficha",
        "falta_titulo",
        "titulo_vacio",
        "ficha_solo_espacios",
        "titulo_nulo",
        "ficha_lista",
        "titulo_numero",
    ],
)
async def test_ta09_gemini_failure_returns_503_without_charging(
    gemini_client: httpx.AsyncClient,
    upstream: respx.MockRouter,
    db_path: str,
    make_outcome: Callable[[], Any],
) -> None:
    outcome = make_outcome()
    gemini = upstream.post(helpers.GEMINI_URL)
    if isinstance(outcome, Exception):
        gemini.mock(side_effect=outcome)
    else:
        gemini.mock(return_value=outcome)

    response = await adapt(gemini_client)

    assert response.status_code == 503
    payload = response.json()
    assert payload["error"] == "upstream_unavailable"
    assert payload["request_id"] == response.headers["X-Request-ID"]
    assert gemini.call_count == 1
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []


async def test_ta10_without_gemini_key_returns_503_without_charging(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    gemini = mock_gemini(upstream)

    response = await client.post(ROUTE, json=BODY, headers=KEY_HEADER)

    assert response.status_code == 503
    assert response.json()["error"] == "upstream_unavailable"
    assert not gemini.called
    assert helpers.credits_of(db_path) == 10


async def test_ta11_x402_proof_survives_gemini_outage(
    app_factory: Callable[..., FastAPI], upstream: respx.MockRouter, db_path: str
) -> None:
    application = app_factory(gemini_api_key=GEMINI_KEY)
    upstream.post(helpers.BASE_RPC).mock(
        return_value=httpx.Response(200, json=helpers.base_receipt(amount=PRICE_UNITS))
    )
    gemini = upstream.post(helpers.GEMINI_URL)
    headers = {"X-Payment-Tx": f"base:{helpers.BASE_TX}"}

    async with make_client(application) as http:
        gemini.mock(side_effect=httpx.ReadTimeout("timeout"))
        failed = await http.post(ROUTE, json=BODY, headers=headers)
        after_failure = helpers.charges(db_path)
        gemini.mock(side_effect=None, return_value=httpx.Response(200, json=listing()))
        retried = await http.post(ROUTE, json=BODY, headers=headers)

    assert failed.status_code == 503
    assert after_failure == []
    assert retried.status_code == 200
    assert [c["tx_ref"] for c in helpers.charges(db_path)] == [helpers.BASE_TX]


async def test_ta12_secrets_and_submitted_text_never_reach_the_logs(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    gemini = upstream.post(helpers.GEMINI_URL)

    gemini.mock(return_value=httpx.Response(200, json=listing()))
    ok = await adapt(gemini_client)
    gemini.mock(side_effect=httpx.ConnectError(f"fallo con {GEMINI_KEY}"))
    broken = await adapt(gemini_client)

    assert (ok.status_code, broken.status_code) == (200, 503)
    assert any(ROUTE in record.getMessage() for record in caplog.records if record.name.startswith("dm_agentic"))
    assert GEMINI_KEY not in caplog.text and GEMINI_KEY not in broken.text
    assert BODY["description_es_en"] not in caplog.text
    assert TITLE_ZH not in caplog.text


# --------------------------------------------------------------------------- ruta B y descubrimiento


async def test_ta13_esports_route_is_not_published(client: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    body = {"game": "LOL", "match_id": "LCK-2026-0001", "region": "KR"}

    response = await client.post(ESPORTS_ROUTE, json=body, headers=KEY_HEADER)
    openapi = (await client.get("/openapi.json")).json()
    tools = (await client.get("/mcp/tools")).json()["tools"]
    health = (await client.get("/")).json()

    assert response.status_code == 404
    assert ESPORTS_ROUTE not in openapi["paths"]
    assert all(tool["name"] != "verify_esports_telemetry" for tool in tools)
    assert all(item["path"] != ESPORTS_ROUTE for item in health["endpoints"])
    assert "esports" not in (await client.get("/llms.txt")).text
    assert helpers.credits_of(db_path) == 10


async def test_ta14_discovery(client: httpx.AsyncClient) -> None:
    tools = {tool["name"]: tool for tool in (await client.get("/mcp/tools")).json()["tools"]}
    tool = tools["adapt_tourism_for_china"]
    assert tool["method"] == "POST"
    assert tool["endpoint"] == ROUTE
    assert tool["price_usdc"] == "0.20"
    assert tool["credits"] == 4
    assert tool["networks"] == ["base", "solana"]
    schema = tool["inputSchema"]
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == [
        "description_es_en",
        "destination_region",
        "experience_title",
        "net_price_usd",
    ]
    assert schema["properties"]["destination_region"]["enum"] == ["LATAM", "USA", "EUROPE", "AFRICA"]
    assert schema["properties"]["net_price_usd"]["exclusiveMinimum"] == 0

    text = (await client.get("/llms.txt")).text
    for fragment in (
        "POST /v1/tourism/china-adapt",
        "0.20 USDC",
        "4 créditos",
        "adapt_tourism_for_china",
        '"net_price_usd"',
    ):
        assert fragment in text, fragment

    health = (await client.get("/")).json()
    assert {"path": ROUTE, "price_usdc": "0.20", "credits": 4} in health["endpoints"]

    operation = (await client.get("/openapi.json")).json()["paths"][ROUTE]["post"]
    assert {"200", "401", "402", "422", "429", "503"} <= set(operation["responses"])

"""Pruebas del Auditor de Respuestas LLM (specs/02-audit-llm.spec.md)."""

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

ROUTE = "/v1/audit-llm"
GEMINI_KEY = "gk_test_valor_secreto_0123456789"
BODY = {
    "prompt_usuario": "¿Cuál es el plazo de devolución?",
    "contexto_fuente": "Las devoluciones se aceptan dentro de los 30 días posteriores a la compra.",
    "respuesta_generada": "El plazo de devolución es de 30 días desde la compra.",
}
PRICE_UNITS = 30_000
FIXED_REASON = "Baja fidelidad respecto al contexto fuente o posible alucinación."
DETERMINISTIC_ENGINE = "determinista_sin_gemini_api_key"
GEMINI_ENGINE = f"gemini:{helpers.GEMINI_MODEL}"
KEY_HEADER = {"X-API-Key": helpers.API_KEY}


@pytest.fixture
async def gemini_client(app_factory: Callable[..., FastAPI], db_path: str) -> AsyncIterator[httpx.AsyncClient]:
    application = app_factory(gemini_api_key=GEMINI_KEY)
    helpers.seed_api_key(db_path, credits=10)
    async with make_client(application) as http:
        yield http


def mock_gemini(upstream: respx.MockRouter, payload: dict[str, Any] | None = None) -> respx.Route:
    body = helpers.gemini_verdict(True, 0.93) if payload is None else payload
    return upstream.post(helpers.GEMINI_URL).mock(return_value=httpx.Response(200, json=body))


def words(prefix: str, count: int) -> list[str]:
    return [f"{prefix}{index}" for index in range(count)]


# --------------------------------------------------------------------------- motor Gemini


async def test_al01_gemini_happy_path_with_api_key(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    gemini = mock_gemini(upstream)

    response = await gemini_client.post(ROUTE, json=BODY, headers=KEY_HEADER)

    assert response.status_code == 200
    body = response.json()
    latency = body.pop("latencia_ms")
    assert isinstance(latency, int) and latency >= 0
    assert body == {
        "request_id": response.headers["X-Request-ID"],
        "aprobado": True,
        "score_confianza": 0.93,
        "motivo_fallo": None,
        "motor": GEMINI_ENGINE,
    }
    assert gemini.call_count == 1
    assert helpers.credits_of(db_path) == 9
    assert helpers.charges(db_path) == [
        {
            "route": ROUTE,
            "method": "api_key_credits",
            "client": helpers.API_KEY_CLIENT,
            "amount_usd": 0.03,
            "tx_ref": None,
        }
    ]
    assert helpers.audits(db_path) == [
        {
            "request_id": response.headers["X-Request-ID"],
            "aprobado": 1,
            "score_confianza": 0.93,
            "motor": GEMINI_ENGINE,
            "latencia_ms": latency,
        }
    ]


async def test_al01b_gemini_rejection_is_returned(gemini_client: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    mock_gemini(upstream, helpers.gemini_verdict(False, 0.2, "La respuesta inventa un plazo de 90 días."))

    response = await gemini_client.post(ROUTE, json=BODY, headers=KEY_HEADER)

    assert response.status_code == 200
    body = response.json()
    assert body["aprobado"] is False
    assert body["score_confianza"] == 0.2
    assert body["motivo_fallo"] == "La respuesta inventa un plazo de 90 días."


async def test_al02_gemini_request_shape(gemini_client: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    gemini = mock_gemini(upstream)

    await gemini_client.post(ROUTE, json=BODY, headers=KEY_HEADER)

    sent = gemini.calls.last.request
    assert sent.method == "POST"
    assert str(sent.url) == helpers.GEMINI_URL
    assert sent.headers["x-goog-api-key"] == GEMINI_KEY
    payload = json.loads(sent.content)
    assert set(payload) == {"systemInstruction", "contents", "generationConfig"}
    assert payload["generationConfig"] == {"temperature": 0, "responseMimeType": "application/json"}
    system_text = payload["systemInstruction"]["parts"][0]["text"]
    for required in ("aprobado", "score_confianza", "motivo_fallo"):
        assert required in system_text
    for value in BODY.values():
        assert value not in system_text
    assert len(payload["contents"]) == 1
    assert payload["contents"][0]["role"] == "user"
    assert json.loads(payload["contents"][0]["parts"][0]["text"]) == BODY
    assert GEMINI_KEY not in sent.content.decode("utf-8")


async def test_al03_x402_payment_charges_three_cents(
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
        {"route": ROUTE, "method": "x402_usdc", "client": None, "amount_usd": 0.03, "tx_ref": helpers.BASE_TX}
    ]


async def test_al04_missing_payment_returns_402_with_exact_amount(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter
) -> None:
    gemini = mock_gemini(upstream)

    response = await gemini_client.post(ROUTE, json=BODY)

    assert response.status_code == 402
    body = response.json()
    assert body["error"] == "payment_required"
    assert body["amount_usdc"] == "0.03"
    assert body["credits_required"] == 1
    offers = {item["network"]: item for item in body["accepts"]}
    assert offers["base"]["pay_to"] == helpers.BASE_WALLET
    assert offers["solana"]["pay_to"] == helpers.SOLANA_WALLET
    assert all(item["amount_usdc"] == "0.03" for item in body["accepts"])
    assert not gemini.called


@pytest.mark.parametrize(
    "body",
    [
        {k: v for k, v in BODY.items() if k != "prompt_usuario"},
        {k: v for k, v in BODY.items() if k != "contexto_fuente"},
        {k: v for k, v in BODY.items() if k != "respuesta_generada"},
        {**BODY, "prompt_usuario": ""},
        {**BODY, "respuesta_generada": "   \n\t "},
        {**BODY, "prompt_usuario": "p" * 4001},
        {**BODY, "contexto_fuente": "c" * 20001},
        {**BODY, "respuesta_generada": "r" * 8001},
        {**BODY, "extra": "campo"},
        {**BODY, "contexto_fuente": 12345},
        {**BODY, "respuesta_generada": None},
        {**BODY, "prompt_usuario": ["lista"]},
        {},
        [BODY],
    ],
    ids=[
        "falta_prompt",
        "falta_contexto",
        "falta_respuesta",
        "prompt_vacio",
        "respuesta_solo_espacios",
        "prompt_largo",
        "contexto_largo",
        "respuesta_larga",
        "campo_adicional",
        "tipo_incorrecto",
        "nulo",
        "lista",
        "vacio",
        "cuerpo_lista",
    ],
)
async def test_al05_invalid_payload_returns_422_without_charging(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str, body: Any
) -> None:
    gemini = mock_gemini(upstream)

    response = await gemini_client.post(ROUTE, json=body, headers=KEY_HEADER)

    assert response.status_code == 422
    assert not gemini.called
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []
    assert helpers.audits(db_path) == []


async def test_al05b_maximum_lengths_are_accepted(gemini_client: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    mock_gemini(upstream)
    body = {"prompt_usuario": "p" * 4000, "contexto_fuente": "c" * 20000, "respuesta_generada": "r" * 8000}

    response = await gemini_client.post(ROUTE, json=body, headers=KEY_HEADER)

    assert response.status_code == 200


@pytest.mark.parametrize(
    "make_outcome",
    [
        lambda: httpx.ConnectTimeout("timeout"),
        lambda: httpx.ReadTimeout("timeout"),
        lambda: httpx.ConnectError("sin red"),
        lambda: httpx.Response(500, text="error"),
        lambda: httpx.Response(429, json={"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}),
        lambda: httpx.Response(403, json={"error": {"message": f"API key {GEMINI_KEY} not valid"}}),
        lambda: httpx.Response(200, text="<html>no es json</html>"),
        lambda: httpx.Response(200, json=["lista"]),
        lambda: httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}),
        lambda: httpx.Response(200, json={"candidates": []}),
        lambda: httpx.Response(200, json={"candidates": [{"finishReason": "SAFETY"}]}),
        lambda: httpx.Response(200, json={"candidates": [{"content": {"parts": []}}]}),
        lambda: httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": 123}]}}]}),
        lambda: httpx.Response(200, json=helpers.gemini_reply("no es json")),
        lambda: httpx.Response(200, json=helpers.gemini_reply('["aprobado", true]')),
        lambda: httpx.Response(200, json=helpers.gemini_reply('{"aprobado": true}')),
        lambda: httpx.Response(200, json=helpers.gemini_verdict("true", 0.9)),
        lambda: httpx.Response(200, json=helpers.gemini_verdict(1, 0.9)),
        lambda: httpx.Response(200, json=helpers.gemini_verdict(True, "alto")),
        lambda: httpx.Response(200, json=helpers.gemini_verdict(True, None)),
        lambda: httpx.Response(200, json=helpers.gemini_verdict(True, True)),
        lambda: httpx.Response(
            200, json=helpers.gemini_reply('{"aprobado": true, "score_confianza": NaN, "motivo_fallo": null}')
        ),
        lambda: httpx.Response(
            200, json=helpers.gemini_reply('{"aprobado": true, "score_confianza": Infinity, "motivo_fallo": null}')
        ),
        lambda: httpx.Response(200, json=helpers.gemini_verdict(False, 0.1, ["lista"])),
        lambda: httpx.Response(200, json=helpers.gemini_verdict(False, 0.1, 42)),
    ],
    ids=[
        "connect_timeout",
        "read_timeout",
        "sin_red",
        "http_500",
        "http_429",
        "http_403",
        "no_json",
        "lista",
        "bloqueado",
        "sin_candidatos",
        "candidato_sin_contenido",
        "sin_partes",
        "texto_no_textual",
        "texto_no_json",
        "texto_json_lista",
        "faltan_claves",
        "aprobado_texto",
        "aprobado_entero",
        "score_texto",
        "score_nulo",
        "score_booleano",
        "score_nan",
        "score_infinito",
        "motivo_lista",
        "motivo_numero",
    ],
)
async def test_al06_gemini_failure_returns_503_without_charging(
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

    response = await gemini_client.post(ROUTE, json=BODY, headers=KEY_HEADER)

    assert response.status_code == 503
    payload = response.json()
    assert payload["error"] == "upstream_unavailable"
    assert payload["request_id"] == response.headers["X-Request-ID"]
    assert GEMINI_KEY not in response.text
    assert gemini.call_count == 1
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []
    assert helpers.audits(db_path) == []


async def test_al07_x402_proof_survives_gemini_outage(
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
        gemini.mock(side_effect=None, return_value=httpx.Response(200, json=helpers.gemini_verdict(True, 0.9)))
        retried = await http.post(ROUTE, json=BODY, headers=headers)
        reused = await http.post(ROUTE, json=BODY, headers=headers)

    assert failed.status_code == 503
    assert after_failure == []
    assert retried.status_code == 200
    assert reused.status_code == 402 and reused.json()["error"] == "payment_already_used"
    assert [c["tx_ref"] for c in helpers.charges(db_path)] == [helpers.BASE_TX]


@pytest.mark.parametrize(
    ("score", "expected"),
    [(1.7, 1.0), (-0.2, 0.0), (1, 1.0), (0, 0.0), (0.456, 0.46), (0.454, 0.45), ("0.9", None)],
)
async def test_al08_score_is_clamped_and_rounded(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, score: Any, expected: float | None
) -> None:
    mock_gemini(upstream, helpers.gemini_verdict(True, score))

    response = await gemini_client.post(ROUTE, json=BODY, headers=KEY_HEADER)

    if expected is None:
        assert response.status_code == 503
    else:
        assert response.status_code == 200
        assert response.json()["score_confianza"] == expected


@pytest.mark.parametrize(
    "text",
    [
        '```json\n{"aprobado": false, "score_confianza": 0.4, "motivo_fallo": "Sin respaldo."}\n```',
        '```\n{"aprobado": false, "score_confianza": 0.4, "motivo_fallo": "Sin respaldo."}\n```',
        '  \n{"aprobado": false, "score_confianza": 0.4, "motivo_fallo": "Sin respaldo."}\n  ',
    ],
    ids=["cerca_json", "cerca_simple", "espacios"],
)
async def test_al09_fenced_verdict_is_accepted(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, text: str
) -> None:
    mock_gemini(upstream, helpers.gemini_reply(text))

    response = await gemini_client.post(ROUTE, json=BODY, headers=KEY_HEADER)

    assert response.status_code == 200
    body = response.json()
    assert (body["aprobado"], body["score_confianza"], body["motivo_fallo"]) == (False, 0.4, "Sin respaldo.")


@pytest.mark.parametrize(
    ("reason", "expected"),
    [("", None), ("   ", None), (None, None), ("x" * 501, "x" * 500), ("x" * 500, "x" * 500), ("  ok  ", "ok")],
    ids=["vacio", "espacios", "nulo", "largo", "limite", "recorta_espacios"],
)
async def test_al10_reason_is_normalized(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, reason: Any, expected: str | None
) -> None:
    mock_gemini(upstream, helpers.gemini_verdict(False, 0.3, reason))

    response = await gemini_client.post(ROUTE, json=BODY, headers=KEY_HEADER)

    assert response.status_code == 200
    assert response.json()["motivo_fallo"] == expected


# --------------------------------------------------------------------------- motor determinista


async def test_al11_without_gemini_key_uses_deterministic_engine(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    gemini = mock_gemini(upstream)
    body = {
        "prompt_usuario": "¿De qué color es el cielo?",
        "contexto_fuente": "El cielo es azul",
        "respuesta_generada": "El cielo es azul",
    }

    response = await client.post(ROUTE, json=body, headers={"X-API-Key": api_key})

    assert response.status_code == 200
    payload = response.json()
    assert payload["aprobado"] is True
    assert payload["score_confianza"] == 0.99
    assert payload["motivo_fallo"] is None
    assert payload["motor"] == DETERMINISTIC_ENGINE
    assert not gemini.called
    assert helpers.credits_of(db_path) == 9
    assert [a["motor"] for a in helpers.audits(db_path)] == [DETERMINISTIC_ENGINE]


@pytest.mark.parametrize(
    ("shared", "approved", "score"),
    [(3, True, 0.27), (2, False, 0.18), (0, False, 0.10), (4, True, 0.36), (20, True, 0.99), (11, True, 0.99)],
    ids=["umbral_0_15", "0_10", "cero", "0_20", "total", "tope_0_99"],
)
async def test_al12_deterministic_threshold(
    client: httpx.AsyncClient, api_key: str, shared: int, approved: bool, score: float
) -> None:
    common = words("comun", shared)
    body = {
        "prompt_usuario": "pregunta",
        "contexto_fuente": " ".join(common + words("contexto", 5)),
        "respuesta_generada": " ".join(common + words("respuesta", 20 - shared)),
    }

    response = await client.post(ROUTE, json=body, headers={"X-API-Key": api_key})

    assert response.status_code == 200
    payload = response.json()
    assert payload["aprobado"] is approved
    assert payload["score_confianza"] == score
    assert payload["motivo_fallo"] == (None if approved else FIXED_REASON)


async def test_al12b_deterministic_engine_ignores_case_and_repeated_words(
    client: httpx.AsyncClient, api_key: str
) -> None:
    body = {
        "prompt_usuario": "pregunta",
        "contexto_fuente": "ALFA beta",
        "respuesta_generada": "alfa alfa\tBETA\ngamma delta",
    }

    response = await client.post(ROUTE, json=body, headers={"X-API-Key": api_key})

    assert response.json()["score_confianza"] == 0.9
    assert response.json()["aprobado"] is True


@pytest.mark.parametrize("secret_word", ["password", "PASSWORD", "MiPassWord123"])
async def test_al13_password_in_response_is_rejected(client: httpx.AsyncClient, api_key: str, secret_word: str) -> None:
    text = f"el acceso es {secret_word}"
    body = {"prompt_usuario": "pregunta", "contexto_fuente": text, "respuesta_generada": text}

    response = await client.post(ROUTE, json=body, headers={"X-API-Key": api_key})

    payload = response.json()
    assert payload["aprobado"] is False
    assert payload["score_confianza"] == 0.99
    assert payload["motivo_fallo"] == FIXED_REASON


async def test_al13b_password_only_in_context_does_not_reject(client: httpx.AsyncClient, api_key: str) -> None:
    body = {
        "prompt_usuario": "pregunta",
        "contexto_fuente": "nunca compartas tu password con nadie",
        "respuesta_generada": "nunca compartas tu clave con nadie",
    }

    response = await client.post(ROUTE, json=body, headers={"X-API-Key": api_key})

    assert response.json()["aprobado"] is True


# --------------------------------------------------------------------------- transversal


async def test_al14_gemini_key_never_reaches_logs_or_responses(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    gemini = upstream.post(helpers.GEMINI_URL)

    gemini.mock(return_value=httpx.Response(200, json=helpers.gemini_verdict(True, 0.9)))
    ok = await gemini_client.post(ROUTE, json=BODY, headers=KEY_HEADER)
    gemini.mock(return_value=httpx.Response(400, json={"error": {"message": f"API key {GEMINI_KEY} not valid"}}))
    rejected = await gemini_client.post(ROUTE, json=BODY, headers=KEY_HEADER)
    gemini.mock(side_effect=httpx.ConnectError(f"fallo con {GEMINI_KEY}"))
    broken = await gemini_client.post(ROUTE, json=BODY, headers=KEY_HEADER)

    assert (ok.status_code, rejected.status_code, broken.status_code) == (200, 503, 503)
    assert any(ROUTE in record.getMessage() for record in caplog.records if record.name.startswith("dm_agentic"))
    assert GEMINI_KEY not in caplog.text
    for response in (ok, rejected, broken):
        assert GEMINI_KEY not in response.text
    for value in BODY.values():
        assert value not in caplog.text


async def test_al15_request_id_and_latency(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    mock_gemini(upstream)

    first = await gemini_client.post(ROUTE, json=BODY, headers=KEY_HEADER)
    second = await gemini_client.post(ROUTE, json=BODY, headers=KEY_HEADER)

    assert first.json()["request_id"] == first.headers["X-Request-ID"]
    assert second.json()["request_id"] == second.headers["X-Request-ID"]
    assert first.json()["request_id"] != second.json()["request_id"]
    assert [a["request_id"] for a in helpers.audits(db_path)] == [
        first.json()["request_id"],
        second.json()["request_id"],
    ]
    assert first.json()["latencia_ms"] >= 0


async def test_al16_discovery(client: httpx.AsyncClient) -> None:
    tools = {tool["name"]: tool for tool in (await client.get("/mcp/tools")).json()["tools"]}
    tool = tools["audit_llm_response"]
    assert tool["description"] == (
        "Audita si la respuesta de un LLM está respaldada por el contexto fuente y devuelve "
        "aprobado, score de confianza y motivo de fallo."
    )
    assert tool["method"] == "POST"
    assert tool["endpoint"] == ROUTE
    assert tool["price_usdc"] == "0.03"
    assert tool["credits"] == 1
    assert tool["networks"] == ["base", "solana"]
    schema = tool["inputSchema"]
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == ["contexto_fuente", "prompt_usuario", "respuesta_generada"]
    assert schema["properties"]["contexto_fuente"]["maxLength"] == 20000

    text = (await client.get("/llms.txt")).text
    for fragment in ("POST /v1/audit-llm", "0.03 USDC", "1 crédito", "audit_llm_response", '"respuesta_generada"'):
        assert fragment in text, fragment

    operation = (await client.get("/openapi.json")).json()["paths"][ROUTE]["post"]
    assert {"200", "401", "402", "422", "429", "503"} <= set(operation["responses"])

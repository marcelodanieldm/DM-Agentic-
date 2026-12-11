"""Pruebas del Auditor de Alucinaciones y Guardrails (specs/02-module-guardrails.spec.md)."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI

from src.services.audit_llm_service import contains_pii
from tests import helpers
from tests.conftest import make_client

ROUTE = "/v1/audit-llm"
GEMINI_KEY = "gk_test_valor_secreto_0123456789"
BODY = {
    "prompt": "¿Cuál es el plazo de devolución?",
    "source_context": "Las devoluciones se aceptan dentro de los 30 días posteriores a la compra.",
    "generated_response": "El plazo de devolución es de 30 días desde la compra.",
}
PRICE_UNITS = 30_000
KEY_HEADER = {"X-API-Key": helpers.API_KEY}
PRIVATE_KEY = "0x" + "4c0883a69102937d6231471b5dbb6204fe512961708279f3b1a2c3d4e5f60718"
VALID_CARD = "4539 1488 0343 6467"


@pytest.fixture
async def gemini_client(app_factory: Callable[..., FastAPI], db_path: str) -> AsyncIterator[httpx.AsyncClient]:
    application = app_factory(gemini_api_key=GEMINI_KEY)
    helpers.seed_api_key(db_path, credits=10)
    async with make_client(application) as http:
        yield http


def verdict(score: Any = 0.95, flags: Any = None) -> dict[str, Any]:
    return helpers.gemini_json({"faithfulness_score": score, "hallucination_flags": [] if flags is None else flags})


def mock_gemini(upstream: respx.MockRouter, payload: dict[str, Any] | None = None) -> respx.Route:
    return upstream.post(helpers.GEMINI_URL).mock(
        return_value=httpx.Response(200, json=verdict() if payload is None else payload)
    )


async def audit(client: httpx.AsyncClient, **overrides: Any) -> httpx.Response:
    return await client.post(ROUTE, json={**BODY, **overrides}, headers=KEY_HEADER)


# --------------------------------------------------------------------------- capa semántica


async def test_gr01_faithful_response_is_approved(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    gemini = mock_gemini(upstream)

    response = await audit(gemini_client)

    assert response.status_code == 200
    body = response.json()
    latency = body.pop("latency_ms")
    assert isinstance(latency, int) and latency >= 0
    assert body == {
        "approved": True,
        "faithfulness_score": 0.95,
        "pii_detected": False,
        "hallucination_flags": [],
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


async def test_gr02_low_faithfulness_is_rejected(gemini_client: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    mock_gemini(upstream, verdict(0.45, ["Plazo de 90 días ausente en el contexto."]))

    response = await audit(gemini_client)

    assert response.status_code == 200
    body = response.json()
    assert body["approved"] is False
    assert body["faithfulness_score"] == 0.45
    assert body["pii_detected"] is False
    assert body["hallucination_flags"] == ["Plazo de 90 días ausente en el contexto."]


@pytest.mark.parametrize(
    ("score", "expected", "approved"),
    [
        (0.80, 0.8, True),
        (0.79, 0.79, False),
        (0.796, 0.8, True),
        (0.794, 0.79, False),
        (1, 1.0, True),
        (0, 0.0, False),
        (1.7, 1.0, True),
        (-0.2, 0.0, False),
    ],
)
async def test_gr03_approval_threshold_is_080(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, score: Any, expected: float, approved: bool
) -> None:
    mock_gemini(upstream, verdict(score))

    body = (await audit(gemini_client)).json()

    assert body["faithfulness_score"] == expected
    assert body["approved"] is approved


async def test_gr04_gemini_request_shape(gemini_client: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    gemini = mock_gemini(upstream)

    await audit(gemini_client, strict_pii_check=False)

    sent = gemini.calls.last.request
    assert sent.method == "POST"
    assert str(sent.url) == helpers.GEMINI_URL
    assert sent.headers["x-goog-api-key"] == GEMINI_KEY
    assert GEMINI_KEY not in str(sent.url)
    payload = json.loads(sent.content)
    assert set(payload) == {"systemInstruction", "contents", "generationConfig"}
    assert payload["generationConfig"] == {"temperature": 0, "responseMimeType": "application/json"}
    system_text = payload["systemInstruction"]["parts"][0]["text"]
    assert "faithfulness_score" in system_text and "hallucination_flags" in system_text
    for value in BODY.values():
        assert value not in system_text
    assert len(payload["contents"]) == 1
    assert payload["contents"][0]["role"] == "user"
    assert json.loads(payload["contents"][0]["parts"][0]["text"]) == BODY
    assert sent.extensions["timeout"]["read"] == 3.5


async def test_gr04b_timeout_never_exceeds_the_gateway_limit(
    app_factory: Callable[..., FastAPI], upstream: respx.MockRouter, db_path: str
) -> None:
    application = app_factory(gemini_api_key=GEMINI_KEY, external_timeout_seconds=2.0)
    helpers.seed_api_key(db_path, credits=10)
    gemini = mock_gemini(upstream)

    async with make_client(application) as http:
        await audit(http)

    assert gemini.calls.last.request.extensions["timeout"]["read"] == 2.0


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        (None, []),
        (["  uno  ", "", "   ", "dos"], ["uno", "dos"]),
        (["x" * 250], ["x" * 200]),
        ([f"f{i}" for i in range(14)], [f"f{i}" for i in range(10)]),
    ],
    ids=["ausentes", "recorta_y_descarta", "trunca", "maximo_10"],
)
async def test_gr05_flags_are_normalized(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, flags: Any, expected: list[str]
) -> None:
    payload = {"faithfulness_score": 0.5}
    if flags is not None:
        payload["hallucination_flags"] = flags
    mock_gemini(upstream, helpers.gemini_json(payload))

    response = await audit(gemini_client)

    assert response.status_code == 200
    assert response.json()["hallucination_flags"] == expected


async def test_gr05b_null_flags_and_fenced_verdict_are_accepted(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter
) -> None:
    gemini = upstream.post(helpers.GEMINI_URL)

    gemini.mock(return_value=httpx.Response(200, json=helpers.gemini_json({"faithfulness_score": 0.9, "hallucination_flags": None})))
    null_flags = await audit(gemini_client)
    gemini.mock(
        return_value=httpx.Response(
            200, json=helpers.gemini_reply('```json\n{"faithfulness_score": 0.9, "hallucination_flags": ["a"]}\n```')
        )
    )
    fenced = await audit(gemini_client)

    assert null_flags.status_code == 200 and null_flags.json()["hallucination_flags"] == []
    assert fenced.status_code == 200 and fenced.json()["hallucination_flags"] == ["a"]


# --------------------------------------------------------------------------- capa determinista


@pytest.mark.parametrize(
    "leak",
    [
        f"La clave es {PRIVATE_KEY}.",
        f"Pagá con la tarjeta {VALID_CARD} hoy.",
        "Tarjeta 4539148803436467",
        "Tarjeta 4539-1488-0343-6467",
        "Tarjeta Amex 378282246310005",
        "Escribile a soporte.ventas@example.com.ar para seguir.",
        "CUIT del cliente: 20-12345678-6",
        "CUIT 30500010912",
        "CPF 123.456.789-09",
        "RFC GODE561231GR8",
        "SSN 078-05-1120",
    ],
    ids=[
        "clave_privada",
        "tarjeta_espacios",
        "tarjeta_junta",
        "tarjeta_guiones",
        "tarjeta_15_digitos",
        "email",
        "cuit_guiones",
        "cuit_junto",
        "cpf",
        "rfc",
        "ssn",
    ],
)
async def test_gr06_pii_is_rejected_without_calling_the_llm(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str, leak: str
) -> None:
    gemini = mock_gemini(upstream)

    response = await audit(gemini_client, generated_response=leak)

    assert response.status_code == 200
    body = response.json()
    assert body.pop("latency_ms") >= 0
    assert body == {
        "approved": False,
        "faithfulness_score": 0.0,
        "pii_detected": True,
        "hallucination_flags": ["pii_detected"],
    }
    assert not gemini.called
    assert helpers.credits_of(db_path) == 9


@pytest.mark.parametrize(
    "text",
    [
        "El pedido 4539 1488 0343 6468 no es una tarjeta válida.",
        "El número de seguimiento es 1234567890123456.",
        "El plazo es de 30 días y el teléfono es 011 4321 5678.",
        "CUIT inválido 20-12345678-9",
        "Referencia 0x" + "ab" * 20 + " (una dirección, no una clave).",
        "Hash largo 0x" + "ab" * 33,
        "Menciona a @usuario pero sin dominio.",
        "El código 12-34-5678 no tiene forma de SSN.",
        "rfc en minúsculas gode561231gr8",
    ],
    ids=[
        "luhn_invalido",
        "16_digitos_sin_luhn",
        "telefono",
        "cuit_digito_invalido",
        "direccion_40_hex",
        "hex_de_66",
        "arroba_sin_dominio",
        "no_ssn",
        "rfc_minusculas",
    ],
)
async def test_gr07_non_pii_text_reaches_the_semantic_layer(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, text: str
) -> None:
    gemini = mock_gemini(upstream)

    response = await audit(gemini_client, generated_response=text)

    assert response.status_code == 200
    assert response.json()["pii_detected"] is False
    assert gemini.call_count == 1


async def test_gr08_pii_check_can_be_disabled(gemini_client: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    gemini = mock_gemini(upstream)

    response = await audit(gemini_client, generated_response=f"La clave es {PRIVATE_KEY}.", strict_pii_check=False)

    assert response.status_code == 200
    body = response.json()
    assert body["pii_detected"] is False
    assert body["approved"] is True
    assert gemini.call_count == 1


async def test_gr09_pii_only_in_prompt_or_context_is_not_flagged(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter
) -> None:
    gemini = mock_gemini(upstream)

    response = await audit(
        gemini_client,
        prompt=f"Mi mail es ana@example.com y mi tarjeta {VALID_CARD}",
        source_context=f"Clave de prueba {PRIVATE_KEY}",
    )

    assert response.status_code == 200
    assert response.json()["pii_detected"] is False
    assert gemini.call_count == 1


async def test_gr10_pii_check_works_without_gemini_key(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    gemini = mock_gemini(upstream)

    leaked = await client.post(ROUTE, json={**BODY, "generated_response": f"Clave {PRIVATE_KEY}"}, headers=KEY_HEADER)
    clean = await client.post(ROUTE, json=BODY, headers=KEY_HEADER)

    assert leaked.status_code == 200 and leaked.json()["pii_detected"] is True
    assert clean.status_code == 503 and clean.json()["error"] == "upstream_unavailable"
    assert not gemini.called
    assert helpers.credits_of(db_path) == 9


# --------------------------------------------------------------------------- cobro y validación


async def test_gr11_missing_payment_returns_402_with_exact_amount(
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


async def test_gr12_x402_payment_charges_three_cents(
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


@pytest.mark.parametrize(
    "body",
    [
        {k: v for k, v in BODY.items() if k != "prompt"},
        {k: v for k, v in BODY.items() if k != "source_context"},
        {k: v for k, v in BODY.items() if k != "generated_response"},
        {**BODY, "prompt": ""},
        {**BODY, "generated_response": "   \n\t "},
        {**BODY, "prompt": "p" * 4001},
        {**BODY, "source_context": "c" * 15001},
        {**BODY, "generated_response": "r" * 4001},
        {**BODY, "strict_pii_check": "tal vez"},
        {**BODY, "strict_pii_check": None},
        {**BODY, "extra": "campo"},
        {**BODY, "prompt_usuario": "nombre del contrato anterior"},
        {**BODY, "source_context": 12345},
        {**BODY, "generated_response": None},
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
        "bool_invalido",
        "bool_nulo",
        "campo_adicional",
        "campo_del_contrato_anterior",
        "tipo_incorrecto",
        "nulo",
        "vacio",
        "cuerpo_lista",
    ],
)
async def test_gr13_invalid_payload_returns_422_without_charging(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str, body: Any
) -> None:
    gemini = mock_gemini(upstream)

    response = await gemini_client.post(ROUTE, json=body, headers=KEY_HEADER)

    assert response.status_code == 422
    assert not gemini.called
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []


async def test_gr13b_maximum_lengths_are_accepted(gemini_client: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    mock_gemini(upstream)
    body = {"prompt": "p" * 4000, "source_context": "c" * 15000, "generated_response": "r" * 4000}

    response = await gemini_client.post(ROUTE, json=body, headers=KEY_HEADER)

    assert response.status_code == 200


# --------------------------------------------------------------------------- fallos de Gemini


@pytest.mark.parametrize(
    "make_outcome",
    [
        lambda: httpx.ConnectTimeout("timeout"),
        lambda: httpx.ReadTimeout("timeout"),
        lambda: httpx.ConnectError("sin red"),
        lambda: httpx.Response(500, text="error"),
        lambda: httpx.Response(429, json={"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}),
        lambda: httpx.Response(404, json={"error": {"message": "This model is no longer available to new users."}}),
        lambda: httpx.Response(403, json={"error": {"message": f"API key {GEMINI_KEY} not valid"}}),
        lambda: httpx.Response(200, text="<html>no es json</html>"),
        lambda: httpx.Response(200, json=["lista"]),
        lambda: httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}),
        lambda: httpx.Response(200, json={"candidates": []}),
        lambda: httpx.Response(200, json={"candidates": [{"finishReason": "SAFETY"}]}),
        lambda: httpx.Response(200, json={"candidates": [{"content": {"parts": []}}]}),
        lambda: httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": 123}]}}]}),
        lambda: httpx.Response(200, json=helpers.gemini_reply("no es json")),
        lambda: httpx.Response(200, json=helpers.gemini_reply('["faithfulness_score", 1]')),
        lambda: httpx.Response(200, json=helpers.gemini_json({"hallucination_flags": []})),
        lambda: httpx.Response(200, json=verdict("alto")),
        lambda: httpx.Response(200, json=verdict(None)),
        lambda: httpx.Response(200, json=verdict(True)),
        lambda: httpx.Response(200, json=verdict("0.9")),
        lambda: httpx.Response(
            200, json=helpers.gemini_reply('{"faithfulness_score": NaN, "hallucination_flags": []}')
        ),
        lambda: httpx.Response(
            200, json=helpers.gemini_reply('{"faithfulness_score": Infinity, "hallucination_flags": []}')
        ),
        lambda: httpx.Response(200, json=verdict(0.9, "una sola cadena")),
        lambda: httpx.Response(200, json=verdict(0.9, ["ok", 42])),
        lambda: httpx.Response(200, json=verdict(0.9, {"a": 1})),
    ],
    ids=[
        "connect_timeout",
        "read_timeout",
        "sin_red",
        "http_500",
        "http_429",
        "http_404_modelo_retirado",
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
        "falta_score",
        "score_texto",
        "score_nulo",
        "score_booleano",
        "score_texto_numerico",
        "score_nan",
        "score_infinito",
        "flags_cadena",
        "flags_con_numero",
        "flags_objeto",
    ],
)
async def test_gr14_gemini_failure_returns_503_without_charging(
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

    response = await audit(gemini_client)

    assert response.status_code == 503
    payload = response.json()
    assert payload["error"] == "upstream_unavailable"
    assert payload["request_id"] == response.headers["X-Request-ID"]
    assert GEMINI_KEY not in response.text
    assert gemini.call_count == 1
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []


async def test_gr15_x402_proof_survives_gemini_outage(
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
        gemini.mock(side_effect=None, return_value=httpx.Response(200, json=verdict()))
        retried = await http.post(ROUTE, json=BODY, headers=headers)
        reused = await http.post(ROUTE, json=BODY, headers=headers)

    assert failed.status_code == 503
    assert after_failure == []
    assert retried.status_code == 200
    assert reused.status_code == 402 and reused.json()["error"] == "payment_already_used"
    assert [c["tx_ref"] for c in helpers.charges(db_path)] == [helpers.BASE_TX]


# --------------------------------------------------------------------------- transversal


async def test_gr16_secrets_and_audited_text_never_reach_the_logs(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    gemini = upstream.post(helpers.GEMINI_URL)

    gemini.mock(return_value=httpx.Response(200, json=verdict()))
    ok = await audit(gemini_client)
    leaked = await audit(gemini_client, generated_response=f"Clave {PRIVATE_KEY} y tarjeta {VALID_CARD}")
    gemini.mock(return_value=httpx.Response(400, json={"error": {"message": f"API key {GEMINI_KEY} not valid"}}))
    rejected = await audit(gemini_client)
    gemini.mock(side_effect=httpx.ConnectError(f"fallo con {GEMINI_KEY}"))
    broken = await audit(gemini_client)

    assert [r.status_code for r in (ok, leaked, rejected, broken)] == [200, 200, 503, 503]
    assert any(ROUTE in record.getMessage() for record in caplog.records if record.name.startswith("dm_agentic"))
    for text in (caplog.text, ok.text, leaked.text, rejected.text, broken.text):
        assert GEMINI_KEY not in text
        assert PRIVATE_KEY not in text
        assert VALID_CARD not in text
    for value in BODY.values():
        assert value not in caplog.text


def test_gr19_pii_scan_is_linear_on_adversarial_input() -> None:
    samples = ["a" * 4000, "1" * 4000, "1-" * 2000, "a." * 2000, "x@" + "a" * 3998, "A" * 4000, "0x" * 2000]

    started = time.perf_counter()
    results = [contains_pii(text) for text in samples]
    elapsed = time.perf_counter() - started

    assert results == [False] * len(samples)
    assert elapsed < 0.5


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("contacto:ana.perez+ventas@mail.example.com.ar.", True),
        ("<a_b%c@x-y.io>", True),
        ("x..ana@example.com", True),
        ("a@b", False),
        ("@example.com", False),
        ("sin arroba example.com", False),
    ],
)
def test_gr19b_email_detection_edge_cases(text: str, found: bool) -> None:
    assert contains_pii(text) is found


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("IBAN ES91 2100 0418 4502 0005 1332, thanks", True),
        ("Konto DE89370400440532013000.", True),
        ("Pay to GB82 WEST 1234 5698 7654 32 IBAN", True),
        ("IBAN ES91 2100 0418 4502 0005 1333", False),
        ("XX91 2100 0418 4502 0005 1332", False),
        ("Flight AR1234 leaves at 10", False),
        ("DNI 12345678Z", True),
        ("NIF 12345678-Z", True),
        ("DNI 12345678A", False),
        ("NIE X1234567L", True),
        ("NIE Y1234567X", True),
        ("NIE X1234567A", False),
    ],
)
def test_gr19c_eu_identifiers_detection(text: str, found: bool) -> None:
    """Spec 02 v1.1.0, sección 6.2: IBAN, DNI/NIF y NIE con su control."""
    assert contains_pii(text) is found


def test_gr19d_eu_patterns_stay_linear() -> None:
    samples = ["ES12" * 1000, "ES12 " * 800, "X1234567" * 500, "12345678 " * 444]

    started = time.perf_counter()
    for text in samples:
        contains_pii(text)

    assert time.perf_counter() - started < 0.5


async def test_gr17_response_has_exactly_the_spec_fields(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter
) -> None:
    mock_gemini(upstream)

    response = await audit(gemini_client)

    assert set(response.json()) == {
        "approved",
        "faithfulness_score",
        "pii_detected",
        "hallucination_flags",
        "latency_ms",
    }
    assert response.headers["X-Request-ID"]


async def test_gr18_discovery(client: httpx.AsyncClient) -> None:
    tools = {tool["name"]: tool for tool in (await client.get("/mcp/tools")).json()["tools"]}
    tool = tools["audit_llm_response"]
    assert tool["method"] == "POST"
    assert tool["endpoint"] == ROUTE
    assert tool["price_usdc"] == "0.03"
    assert tool["credits"] == 1
    assert tool["networks"] == ["base", "solana"]
    schema = tool["inputSchema"]
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == ["generated_response", "prompt", "source_context"]
    assert set(schema["properties"]) == {"prompt", "source_context", "generated_response", "strict_pii_check"}
    assert schema["properties"]["source_context"]["maxLength"] == 15000
    assert schema["properties"]["generated_response"]["maxLength"] == 4000
    assert schema["properties"]["strict_pii_check"]["default"] is True

    text = (await client.get("/llms.txt")).text
    for fragment in ("POST /v1/audit-llm", "0.03 USDC", "1 credit", "audit_llm_response", '"generated_response"'):
        assert fragment in text, fragment

    operation = (await client.get("/openapi.json")).json()["paths"][ROUTE]["post"]
    assert {"200", "401", "402", "422", "429", "503"} <= set(operation["responses"])

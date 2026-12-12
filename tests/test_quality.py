"""Pruebas de /v1/quality/report (specs/24-agent-quality.spec.md)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI

from src.services.quality_service import mask, says_dont_know
from tests import helpers
from tests.conftest import make_client

ROUTE = "/v1/quality/report"
KEY = {"X-API-Key": helpers.API_KEY}
KB = "Excursión a Iguazú: 89 USD por persona, sale todos los días a las 8:00 con traslado desde el hotel."

CONVERSATIONS = [
    {"id": "c1", "status": "resolved", "outcome": "booking", "messages": [
        {"role": "customer", "text": "Hola, ¿cuánto sale la excursión a Iguazú?"},
        {"role": "agent", "text": "Sale 89 USD por persona, con traslado desde el hotel."},
    ]},
    {"id": "c2", "status": "resolved", "messages": [
        {"role": "customer", "text": "¿A qué hora sale?"},
        {"role": "agent", "text": "Sale a las 6:00 y vuelve a las 22:00, incluye almuerzo."},
    ]},
    {"id": "c3", "status": "handed_off", "messages": [
        {"role": "customer", "text": "¿Aceptan pago en cuotas? Mi mail es ana@example.com"},
        {"role": "agent", "text": "No tengo esa información, te derivo con un asesor."},
        {"role": "human", "text": "Hola Ana, sí, en 3 cuotas."},
    ]},
    {"id": "c4", "status": "open", "messages": [
        {"role": "customer", "text": "Quiero hablar con alguien, mi teléfono es +54 9 11 5555-1234"},
        {"role": "human", "text": "Te llamo en un rato."},
    ]},
]


@pytest.fixture
async def gemini_client(app_factory: Callable[..., FastAPI], db_path: str) -> AsyncIterator[httpx.AsyncClient]:
    application = app_factory(gemini_api_key="gk_test_valor_secreto_0123456789")
    helpers.seed_api_key(db_path, credits=10)
    async with make_client(application) as http:
        yield http


def verdicts(request: httpx.Request, scores: dict[str, float] | None = None) -> httpx.Response:
    """Responde a cada item del lote: puntaje 0.2 si la respuesta menciona las 6:00, si no 1."""
    body = json.loads(request.content)
    payload = json.loads(body["contents"][0]["parts"][0]["text"])
    items = []
    for item in payload["items"]:
        invented = "6:00" in item["answer"]
        items.append({"id": item["id"], "faithfulness_score": 0.2 if invented else 1,
                      "flags": ["departure time 6:00 not in knowledge base"] if invented else []})
    return httpx.Response(200, json=helpers.gemini_json({"items": items}))


async def report(client: httpx.AsyncClient, **body: Any) -> httpx.Response:
    return await client.post(ROUTE, json={"knowledge_base": KB, "agent_name": "Agente de ventas", **body},
                             headers=KEY)


async def test_ac01_own_format(gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str) -> None:
    route = upstream.post(helpers.GEMINI_URL).mock(side_effect=verdicts)
    response = await report(gemini_client, conversations=CONVERSATIONS)
    assert response.status_code == 200, response.text
    body = response.json()
    metrics = body["metrics"]
    assert metrics["conversations"] == 4 and metrics["resolved"] == 2 and metrics["handed_off"] == 2
    assert metrics["open"] == 0 and metrics["bookings"] == 1 and metrics["sales"] == 0
    assert metrics["audited_answers"] == 2 and metrics["invented_answers"] == 1 and metrics["invented_rate"] == 0.5
    assert [f["conversation_id"] for f in body["flagged_answers"]] == ["c2"]
    assert {(u["conversation_id"], u["reason"]) for u in body["unanswered"]} == {
        ("c3", "agent_did_not_know"), ("c4", "handed_off")}
    # 0.6 * 0.5 + 0.25 * 0.5 + 0.15 * 0.5 = 0.5
    assert body["quality_score"] == 50
    assert {a["code"] for a in body["alerts"]} == {"invented_high"}
    assert route.call_count == 1
    assert helpers.credits_of(db_path) == 5


async def test_ac02_chatwoot(gemini_client: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    upstream.post(helpers.GEMINI_URL).mock(side_effect=verdicts)
    chatwoot = [
        {"id": 101, "status": "resolved", "labels": ["Venta"], "messages": [
            {"message_type": 0, "content": "¿Tienen lugar el sábado?", "sender": {"type": "contact"}},
            {"message_type": 2, "content": "Conversation was marked resolved"},
            {"message_type": 1, "content": "Sí, quedan lugares para el sábado a las 8:00.",
             "sender": {"type": "agent_bot"}},
            {"message_type": 1, "content": "nota interna", "private": True, "sender": {"type": "user"}},
        ]},
        {"id": 102, "status": "open", "payload": [
            {"message_type": 0, "content": "Necesito factura A", "sender_type": "Contact"},
            {"message_type": 1, "content": "Te la mando hoy.", "sender_type": "User"},
        ]},
        {"id": 103, "status": "open", "messages": [{"message_type": 2, "content": "Assigned"}]},
    ]
    body = (await report(gemini_client, chatwoot=chatwoot, language="pt")).json()
    metrics = body["metrics"]
    assert metrics["conversations"] == 2 and body["skipped_conversations"] == 1
    assert metrics["resolved"] == 1 and metrics["handed_off"] == 1 and metrics["sales"] == 1
    assert metrics["audited_answers"] == 1 and metrics["invented_answers"] == 0
    assert body["unanswered"] == [{"conversation_id": "102", "question": "Necesito factura A",
                                   "reason": "handed_off"}]
    assert body["report_text"].startswith("Relatório de qualidade de Agente de ventas")


async def test_ac03_alerts_text_and_masking(gemini_client: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    upstream.post(helpers.GEMINI_URL).mock(side_effect=verdicts)
    body = (await report(gemini_client, conversations=CONVERSATIONS, period_label="Semana 50",
                         previous={"quality_score": 80, "invented_rate": 0.1, "self_resolved_rate": 0.8})).json()
    codes = {a["code"] for a in body["alerts"]}
    assert codes == {"quality_drop", "invented_up", "resolution_down", "invented_high"}
    text = body["report_text"]
    assert text.startswith("Informe de calidad de Agente de ventas · Semana 50")
    assert "Puntaje: 50/100" in text and "La calidad bajó 30 puntos" in text
    questions = {u["conversation_id"]: u["question"] for u in body["unanswered"]}
    assert "[email]" in questions["c3"] and "ana@example.com" not in json.dumps(body)
    assert "[number]" in questions["c4"] and "5555" not in json.dumps(body)


async def test_ac04_partial_and_total_failure(
    gemini_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    many = [{"id": f"x{n}", "messages": [{"role": "customer", "text": f"Pregunta {n}"},
                                         {"role": "agent", "text": f"Respuesta larga número {n} de prueba"}]}
            for n in range(15)]
    calls = {"n": 0}

    def first_fails(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500) if calls["n"] == 1 else verdicts(request)

    upstream.post(helpers.GEMINI_URL).mock(side_effect=first_fails)
    body = (await report(gemini_client, conversations=many, audit_sample=15)).json()
    assert body["audit_incomplete"] is True and body["metrics"]["audited_answers"] == 5
    assert helpers.credits_of(db_path) == 5

    upstream.post(helpers.GEMINI_URL).mock(return_value=httpx.Response(500))
    failed = await report(gemini_client, conversations=many)
    assert failed.status_code == 503 and helpers.credits_of(db_path) == 5


async def test_ac04_audit_off_skips_gemini(client: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    body = (await client.post(ROUTE, json={"knowledge_base": KB, "conversations": CONVERSATIONS, "audit": False},
                              headers=KEY)).json()
    assert body["metrics"]["audited_answers"] == 0 and body["flagged_answers"] == []
    # (0.25 * 0.5 + 0.15 * 0.5) / 0.4 = 0.5
    assert body["quality_score"] == 50
    assert "no se revisaron respuestas" in body["report_text"]


async def test_ac05_errors_price_and_mcp(client: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    both = await client.post(ROUTE, json={"knowledge_base": KB, "conversations": CONVERSATIONS, "chatwoot": []},
                             headers=KEY)
    assert both.status_code == 422
    empty = await client.post(ROUTE, json={"knowledge_base": KB, "chatwoot": [{"id": 1, "messages": []}]},
                              headers=KEY)
    assert empty.status_code == 422 and empty.json()["error"] == "no_conversations"
    assert helpers.credits_of(db_path) == 10
    unpaid = await client.post(ROUTE, json={"knowledge_base": KB, "conversations": CONVERSATIONS})
    assert unpaid.status_code == 402 and unpaid.json()["amount_usdc"] == "0.25"
    names = {t["name"] for t in (await client.get("/mcp/tools")).json()["tools"]}
    assert "agent_quality_report" in names


def test_helpers() -> None:
    assert says_dont_know("Disculpá, no sé eso") and says_dont_know("Não tenho essa informação")
    assert says_dont_know("Let me transfer you to a human agent")
    assert not says_dont_know("Sale 89 USD por persona")
    assert mask("escribime a ana@example.com o al 11 4444-5555") == "escribime a [email] o al [number]"
    assert mask("Cuesta 5.900 pesos") == "Cuesta 5.900 pesos"

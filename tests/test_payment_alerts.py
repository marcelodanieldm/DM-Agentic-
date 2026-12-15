"""Avisos de cobro por email (specs/25-payment-alerts.spec.md)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import sqlite3
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx
import pytest
import respx
from fastapi import APIRouter, Depends, FastAPI
from pydantic import BaseModel

from src.gateway import PRICING, RoutePrice, verify_payment_or_credits
from src.schemas.gateway import PaymentContext
from src.services.payment_alerts import PaymentNotice, alert_subject, format_amount
from tests import helpers
from tests.conftest import make_client

RESEND = "https://api.resend.com/emails"
MP_API = "https://mp.test"
ALERT_TO = "avisos@example.com"
INTERNAL_TOKEN = "token-interno-de-prueba-1234567890"
POLAR_KEY = b"polar-test-key-0123456789abcdef"
POLAR_SECRET = "whsec_" + base64.b64encode(POLAR_KEY).decode("ascii")
MP_SECRET = "mp-secreto-de-prueba"
PAID_ROUTE = "/test/alert-paid"

ALERT_SETTINGS: dict[str, Any] = {
    "payment_alert_email": ALERT_TO,
    "resend_api_key": "re_test_key",
    "polar_webhook_secret": POLAR_SECRET,
    "mercadopago_webhook_secret": MP_SECRET,
    "mercadopago_access_token": "APP_USR-test",
    "mercadopago_api_base_url": MP_API,
    "internal_api_token": INTERNAL_TOKEN,
}


def income_rows(db_path: str) -> list[tuple[str, str, str, str, str]]:
    with sqlite3.connect(db_path) as db:
        return db.execute("SELECT fuente, referencia, monto, moneda, concepto FROM ingresos ORDER BY id").fetchall()


def sent_emails(route: respx.Route) -> list[dict[str, Any]]:
    return [json.loads(call.request.content) for call in route.calls]


def polar_sign(body: bytes, *, key: bytes = POLAR_KEY, timestamp: int | None = None, msg_id: str = "msg_1") -> dict[str, str]:
    ts = str(int(time.time()) if timestamp is None else timestamp)
    digest = base64.b64encode(hmac.new(key, f"{msg_id}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return {"webhook-id": msg_id, "webhook-timestamp": ts, "webhook-signature": f"v1,{digest}"}


def polar_order(event: str = "order.paid", total: int = 2900) -> dict[str, Any]:
    return {
        "type": event,
        "data": {
            "id": "ord_123",
            "total_amount": total,
            "currency": "usd",
            "customer": {"email": "cliente@example.com"},
            "product": {"name": "DM Agentic Credits (1,000)"},
        },
    }


def mp_sign(data_id: str, request_id: str = "req-1", ts: str = "1700000000", secret: str = MP_SECRET) -> dict[str, str]:
    manifest = f"id:{data_id};request-id:{request_id};ts:{ts};"
    v1 = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    return {"x-signature": f"ts={ts},v1={v1}", "x-request-id": request_id}


@pytest.fixture
def resend(upstream: respx.MockRouter) -> respx.Route:
    return upstream.post(RESEND).mock(return_value=httpx.Response(200, json={"id": "email_1"}))


@pytest.fixture
def alerts_app(app_factory: Callable[..., FastAPI]) -> FastAPI:
    return app_factory(**ALERT_SETTINGS)


# --------------------------------------------------------------------------- formato


def test_pa01_amount_format_keeps_micropayments_and_two_decimals() -> None:
    assert format_amount(Decimal("29")) == "29.00"
    assert format_amount(Decimal("0.01")) == "0.01"
    assert format_amount(Decimal("0.025")) == "0.025"
    assert format_amount(Decimal("1500.5")) == "1500.50"


def test_pa02_subject_names_amount_source_and_concept() -> None:
    notice = PaymentNotice("polar", "ord_1", Decimal("29"), "USD", "DM Agentic Credits")
    assert alert_subject(notice) == "Cobro recibido: 29.00 USD · Polar · DM Agentic Credits"


# --------------------------------------------------------------------------- Polar


async def test_pa03_polar_order_paid_sends_alert_and_records_income(
    alerts_app: FastAPI, resend: respx.Route, db_path: str
) -> None:
    body = json.dumps(polar_order()).encode()
    async with make_client(alerts_app) as http:
        response = await http.post("/webhooks/polar", content=body, headers=polar_sign(body))

    assert response.status_code == 200
    assert response.json() == {"recibido": True, "procesado": True, "event": "order.paid"}
    [email] = sent_emails(resend)
    assert email["to"] == [ALERT_TO]
    assert email["subject"] == "Cobro recibido: 29.00 USD · Polar · DM Agentic Credits (1,000)"
    assert "cliente@example.com" in email["text"]
    assert resend.calls.last.request.headers["Idempotency-Key"] == "cobro:polar:ord_123"
    assert income_rows(db_path) == [("polar", "ord_123", "29", "USD", "DM Agentic Credits (1,000)")]


async def test_pa04_polar_retry_does_not_alert_twice(alerts_app: FastAPI, resend: respx.Route, db_path: str) -> None:
    body = json.dumps(polar_order()).encode()
    async with make_client(alerts_app) as http:
        await http.post("/webhooks/polar", content=body, headers=polar_sign(body))
        again = await http.post("/webhooks/polar", content=body, headers=polar_sign(body, msg_id="msg_2"))

    assert again.json()["procesado"] is False
    assert len(resend.calls) == 1
    assert len(income_rows(db_path)) == 1


async def test_pa05_polar_legacy_secret_bytes_are_accepted(alerts_app: FastAPI, resend: respx.Route) -> None:
    body = json.dumps(polar_order()).encode()
    async with make_client(alerts_app) as http:
        response = await http.post("/webhooks/polar", content=body, headers=polar_sign(body, key=POLAR_SECRET.encode()))
    assert response.status_code == 200


@pytest.mark.parametrize(
    "mutate",
    [
        lambda h: h.update({"webhook-signature": "v1,AAAA"}),
        lambda h: h.pop("webhook-id"),
        lambda h: h.update({"webhook-timestamp": str(int(time.time()) - 301)}),
        lambda h: h.update({"webhook-timestamp": "ayer"}),
    ],
)
async def test_pa06_polar_bad_signature_is_401_and_sends_nothing(
    alerts_app: FastAPI, resend: respx.Route, db_path: str, mutate: Callable[[dict[str, str]], Any]
) -> None:
    body = json.dumps(polar_order()).encode()
    headers = polar_sign(body)
    mutate(headers)
    async with make_client(alerts_app) as http:
        response = await http.post("/webhooks/polar", content=body, headers=headers)

    assert response.status_code == 401
    assert resend.calls.call_count == 0
    assert income_rows(db_path) == []


async def test_pa07_polar_other_events_are_ignored(alerts_app: FastAPI, resend: respx.Route, db_path: str) -> None:
    body = json.dumps(polar_order("order.created")).encode()
    async with make_client(alerts_app) as http:
        response = await http.post("/webhooks/polar", content=body, headers=polar_sign(body))

    assert response.json() == {"recibido": True, "procesado": False, "event": "order.created"}
    assert resend.calls.call_count == 0
    assert income_rows(db_path) == []


async def test_pa08_polar_without_secret_is_503(app_factory: Callable[..., FastAPI]) -> None:
    application = app_factory(**{**ALERT_SETTINGS, "polar_webhook_secret": ""})
    body = json.dumps(polar_order()).encode()
    async with make_client(application) as http:
        response = await http.post("/webhooks/polar", content=body, headers=polar_sign(body))
    assert response.status_code == 503
    assert response.json()["error"] == "webhook_not_configured"


async def test_pa09_resend_failure_is_503_so_polar_retries(
    alerts_app: FastAPI, upstream: respx.MockRouter, db_path: str
) -> None:
    upstream.post(RESEND).mock(return_value=httpx.Response(500))
    body = json.dumps(polar_order()).encode()
    async with make_client(alerts_app) as http:
        response = await http.post("/webhooks/polar", content=body, headers=polar_sign(body))

    assert response.status_code == 503
    assert income_rows(db_path) == []


async def test_pa10_without_alert_email_income_is_still_recorded(
    app_factory: Callable[..., FastAPI], upstream: respx.MockRouter, db_path: str
) -> None:
    resend = upstream.post(RESEND).mock(return_value=httpx.Response(200))
    application = app_factory(**{**ALERT_SETTINGS, "payment_alert_email": ""})
    body = json.dumps(polar_order()).encode()
    async with make_client(application) as http:
        response = await http.post("/webhooks/polar", content=body, headers=polar_sign(body))

    assert response.json()["procesado"] is True
    assert resend.calls.call_count == 0
    assert len(income_rows(db_path)) == 1


# --------------------------------------------------------------------------- Mercado Pago


def mp_payment(status: str = "approved") -> dict[str, Any]:
    return {
        "id": 123456789,
        "status": status,
        "transaction_amount": 64900,
        "currency_id": "ARS",
        "description": "Agente de voz · Voz Web",
        "payer": {"email": "laura@example.com"},
    }


async def test_pa11_mercadopago_approved_payment_sends_alert(
    alerts_app: FastAPI, resend: respx.Route, upstream: respx.MockRouter, db_path: str
) -> None:
    api = upstream.get(f"{MP_API}/v1/payments/123456789").mock(return_value=httpx.Response(200, json=mp_payment()))
    body = json.dumps({"type": "payment", "action": "payment.created", "data": {"id": "123456789"}}).encode()
    async with make_client(alerts_app) as http:
        response = await http.post(
            "/webhooks/mercadopago?data.id=123456789&type=payment", content=body, headers=mp_sign("123456789")
        )

    assert response.status_code == 200
    assert response.json()["procesado"] is True
    assert api.calls.last.request.headers["Authorization"] == "Bearer APP_USR-test"
    [email] = sent_emails(resend)
    assert email["subject"] == "Cobro recibido: 64900.00 ARS · Mercado Pago · Agente de voz · Voz Web"
    assert income_rows(db_path) == [("mercadopago", "123456789", "64900", "ARS", "Agente de voz · Voz Web")]


async def test_pa12_mercadopago_pending_payment_is_not_alerted(
    alerts_app: FastAPI, resend: respx.Route, upstream: respx.MockRouter, db_path: str
) -> None:
    upstream.get(f"{MP_API}/v1/payments/123456789").mock(return_value=httpx.Response(200, json=mp_payment("pending")))
    body = json.dumps({"type": "payment", "data": {"id": "123456789"}}).encode()
    async with make_client(alerts_app) as http:
        response = await http.post("/webhooks/mercadopago", content=body, headers=mp_sign("123456789"))

    assert response.json()["procesado"] is False
    assert resend.calls.call_count == 0
    assert income_rows(db_path) == []


async def test_pa13_mercadopago_bad_signature_is_401(alerts_app: FastAPI, upstream: respx.MockRouter) -> None:
    body = json.dumps({"type": "payment", "data": {"id": "123456789"}}).encode()
    async with make_client(alerts_app) as http:
        response = await http.post("/webhooks/mercadopago", content=body, headers=mp_sign("123456789", secret="otro"))
    assert response.status_code == 401


async def test_pa14_mercadopago_api_down_is_503(alerts_app: FastAPI, upstream: respx.MockRouter) -> None:
    upstream.get(f"{MP_API}/v1/payments/123456789").mock(return_value=httpx.Response(500))
    body = json.dumps({"type": "payment", "data": {"id": "123456789"}}).encode()
    async with make_client(alerts_app) as http:
        response = await http.post("/webhooks/mercadopago", content=body, headers=mp_sign("123456789"))
    assert response.status_code == 503


async def test_pa15_mercadopago_other_topics_are_ignored(alerts_app: FastAPI, resend: respx.Route) -> None:
    body = json.dumps({"type": "plan", "data": {"id": "77"}}).encode()
    async with make_client(alerts_app) as http:
        response = await http.post("/webhooks/mercadopago", content=body, headers=mp_sign("77"))
    assert response.json() == {"recibido": True, "procesado": False, "event": "plan"}
    assert resend.calls.call_count == 0


# --------------------------------------------------------------------------- Virtuals ACP


async def test_pa16_internal_notice_from_acp_seller_alerts(
    alerts_app: FastAPI, resend: respx.Route, db_path: str
) -> None:
    payload = {"reference": "8453:42", "amount_usdc": "0.10", "concept": "Virtuals ACP pre_trade_scan"}
    async with make_client(alerts_app) as http:
        response = await http.post("/internal/payment-notice", json=payload, headers={"X-Internal-Token": INTERNAL_TOKEN})
        again = await http.post("/internal/payment-notice", json=payload, headers={"X-Internal-Token": INTERNAL_TOKEN})

    assert response.json()["procesado"] is True
    assert again.json()["procesado"] is False
    assert sent_emails(resend)[0]["subject"] == "Cobro recibido: 0.10 USDC · Virtuals ACP · Virtuals ACP pre_trade_scan"
    assert income_rows(db_path) == [("virtuals_acp", "8453:42", "0.10", "USDC", "Virtuals ACP pre_trade_scan")]


async def test_pa17_internal_notice_needs_the_token(alerts_app: FastAPI, resend: respx.Route, db_path: str) -> None:
    payload = {"reference": "8453:42", "amount_usdc": "0.10", "concept": "x"}
    async with make_client(alerts_app) as http:
        missing = await http.post("/internal/payment-notice", json=payload)
        wrong = await http.post("/internal/payment-notice", json=payload, headers={"X-Internal-Token": "otro"})

    assert missing.status_code == 401 and wrong.status_code == 401
    assert resend.calls.call_count == 0
    assert income_rows(db_path) == []


# --------------------------------------------------------------------------- x402


class Echo(BaseModel):
    value: int


@pytest.fixture
def x402_app(app_factory: Callable[..., FastAPI], monkeypatch: pytest.MonkeyPatch) -> Callable[..., FastAPI]:
    monkeypatch.setitem(PRICING, PAID_ROUTE, RoutePrice(usdc=Decimal("0.10"), credits=2))
    router = APIRouter()

    @router.post(PAID_ROUTE)
    async def paid_endpoint(payload: Echo, payment: PaymentContext = Depends(verify_payment_or_credits)) -> dict[str, int]:
        return {"value": payload.value}

    def build(**overrides: Any) -> FastAPI:
        application = app_factory(**{**ALERT_SETTINGS, **overrides})
        application.include_router(router)
        return application

    return build


async def _drain(application: FastAPI) -> None:
    tasks = list(application.state.background_tasks)
    if tasks:
        await asyncio.gather(*tasks)


async def test_pa18_settled_x402_payment_sends_alert(
    x402_app: Callable[..., FastAPI], resend: respx.Route, upstream: respx.MockRouter, db_path: str
) -> None:
    upstream.post(helpers.BASE_RPC).mock(return_value=httpx.Response(200, json=helpers.base_receipt(amount=100_000)))
    application = x402_app()
    async with make_client(application) as http:
        response = await http.post(PAID_ROUTE, json={"value": 1}, headers={"X-Payment-Tx": f"base:{helpers.BASE_TX}"})
    await _drain(application)

    assert response.status_code == 200
    [email] = sent_emails(resend)
    assert email["subject"] == f"Cobro recibido: 0.10 USDC · x402 (USDC) · DM Agentic Hub {PAID_ROUTE}"
    assert income_rows(db_path) == [("x402_usdc", f"base:{helpers.BASE_TX}", "0.10", "USDC", f"DM Agentic Hub {PAID_ROUTE}")]


async def test_pa19_credit_calls_are_not_new_income(
    x402_app: Callable[..., FastAPI], resend: respx.Route, db_path: str
) -> None:
    application = x402_app()
    helpers.seed_api_key(db_path, credits=10)
    async with make_client(application) as http:
        response = await http.post(PAID_ROUTE, json={"value": 1}, headers={"X-API-Key": helpers.API_KEY})
    await _drain(application)

    assert response.status_code == 200
    assert resend.calls.call_count == 0
    assert income_rows(db_path) == []


async def test_pa20_usdc_threshold_skips_email_but_keeps_record(
    x402_app: Callable[..., FastAPI], resend: respx.Route, upstream: respx.MockRouter, db_path: str
) -> None:
    upstream.post(helpers.BASE_RPC).mock(return_value=httpx.Response(200, json=helpers.base_receipt(amount=100_000)))
    application = x402_app(payment_alert_min_usdc="1")
    async with make_client(application) as http:
        await http.post(PAID_ROUTE, json={"value": 1}, headers={"X-Payment-Tx": f"base:{helpers.BASE_TX}"})
    await _drain(application)

    assert resend.calls.call_count == 0
    assert len(income_rows(db_path)) == 1


async def test_pa21_resend_down_never_breaks_a_paid_x402_call(
    x402_app: Callable[..., FastAPI], upstream: respx.MockRouter, db_path: str
) -> None:
    upstream.post(RESEND).mock(side_effect=httpx.ConnectError("caído"))
    upstream.post(helpers.BASE_RPC).mock(return_value=httpx.Response(200, json=helpers.base_receipt(amount=100_000)))
    application = x402_app()
    async with make_client(application) as http:
        response = await http.post(PAID_ROUTE, json={"value": 1}, headers={"X-Payment-Tx": f"base:{helpers.BASE_TX}"})
    await _drain(application)

    assert response.status_code == 200
    assert len(income_rows(db_path)) == 1

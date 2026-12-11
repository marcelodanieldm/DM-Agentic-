"""Webhook de Crossmint firmado con Svix (specs/05-fiat-webhook.spec.md, sección Crossmint)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sqlite3
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

import httpx
import pytest
import respx
from fastapi import FastAPI

from tests import helpers
from tests.conftest import make_client

ROUTE = "/webhooks/payment"
CROSSMINT_KEY = b"crossmint-test-key-0123456789abcdef"
CROSSMINT_SECRET = "whsec_" + base64.b64encode(CROSSMINT_KEY).decode("ascii")
LS_SECRET = "whsec_test_valor_secreto_abcdef"
MSG_ID = "msg_2abc123def456"


def svix_sign(body: bytes, *, msg_id: str = MSG_ID, timestamp: int | None = None, key: bytes = CROSSMINT_KEY) -> dict[str, str]:
    ts = str(int(time.time()) if timestamp is None else timestamp)
    signed = f"{msg_id}.{ts}.".encode("utf-8") + body
    digest = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode("ascii")
    return {"svix-id": msg_id, "svix-timestamp": ts, "svix-signature": f"v1,{digest}"}


def crossmint_event(event_type: str = "payment.succeeded") -> dict[str, object]:
    return {"type": event_type, "data": {"id": "ep_3N1uvJ27MHqCd8PiWxHikd6r2Mz"}}


@dataclass
class CrossmintHook:
    http: httpx.AsyncClient
    db_path: str

    async def send(self, body: bytes, headers: dict[str, str]) -> httpx.Response:
        return await self.http.post(ROUTE, content=body, headers={"content-type": "application/json", **headers})


@pytest.fixture
async def hook(app_factory: Callable[..., FastAPI], db_path: str) -> AsyncIterator[CrossmintHook]:
    application = app_factory(lemon_squeezy_webhook_secret=LS_SECRET, crossmint_webhook_secret=CROSSMINT_SECRET)
    async with make_client(application) as http:
        yield CrossmintHook(http=http, db_path=db_path)


async def test_cm01_valid_signature_is_acknowledged_without_issuing_keys(hook: CrossmintHook) -> None:
    body = json.dumps(crossmint_event()).encode("utf-8")

    response = await hook.send(body, svix_sign(body))

    assert response.status_code == 200
    assert response.json() == {
        "recibido": True,
        "procesado": False,
        "event": "payment.succeeded",
        "creditos": None,
        "entrega": None,
    }
    assert helpers.api_key_rows(hook.db_path) == []


async def test_cm02_signature_from_another_key_returns_401(hook: CrossmintHook) -> None:
    body = json.dumps(crossmint_event()).encode("utf-8")
    other = b"otra-clave-que-no-es-la-de-crossmint"

    response = await hook.send(body, svix_sign(body, key=other))

    assert response.status_code == 401
    assert response.json()["error"] == "invalid_signature"
    assert helpers.api_key_rows(hook.db_path) == []


async def test_cm03_altered_body_after_signing_returns_401(hook: CrossmintHook) -> None:
    signed_body = json.dumps(crossmint_event("payment.succeeded")).encode("utf-8")
    tampered = json.dumps(crossmint_event("payment.failed")).encode("utf-8")

    response = await hook.send(tampered, svix_sign(signed_body))

    assert response.status_code == 401


async def test_cm04_stale_timestamp_returns_401(hook: CrossmintHook) -> None:
    body = json.dumps(crossmint_event()).encode("utf-8")
    old = int(time.time()) - 301

    response = await hook.send(body, svix_sign(body, timestamp=old))

    assert response.status_code == 401


async def test_cm04b_timestamp_inside_tolerance_is_accepted(hook: CrossmintHook) -> None:
    body = json.dumps(crossmint_event()).encode("utf-8")
    recent = int(time.time()) - 120

    response = await hook.send(body, svix_sign(body, timestamp=recent))

    assert response.status_code == 200


async def test_cm05_non_numeric_timestamp_returns_401(hook: CrossmintHook) -> None:
    body = json.dumps(crossmint_event()).encode("utf-8")
    headers = svix_sign(body)
    headers["svix-timestamp"] = "ayer"

    response = await hook.send(body, headers)

    assert response.status_code == 401


async def test_cm06_rotated_secret_accepts_any_valid_signature(hook: CrossmintHook) -> None:
    body = json.dumps(crossmint_event()).encode("utf-8")
    headers = svix_sign(body)
    stale = svix_sign(body, key=b"clave-vieja-rotada")["svix-signature"].split(",", 1)[1]
    headers["svix-signature"] = f"v1,{stale} {headers['svix-signature']}"

    response = await hook.send(body, headers)

    assert response.status_code == 200


async def test_cm07_missing_svix_id_returns_401(hook: CrossmintHook) -> None:
    body = json.dumps(crossmint_event()).encode("utf-8")
    headers = svix_sign(body)
    del headers["svix-id"]

    response = await hook.send(body, headers)

    assert response.status_code == 401


async def test_cm08_signed_non_json_body_returns_400(hook: CrossmintHook) -> None:
    body = b"no es json"

    response = await hook.send(body, svix_sign(body))

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_payload"


async def test_cm09_unconfigured_crossmint_secret_returns_503(app_factory: Callable[..., FastAPI], db_path: str) -> None:
    application = app_factory(lemon_squeezy_webhook_secret=LS_SECRET)
    body = json.dumps(crossmint_event()).encode("utf-8")
    async with make_client(application) as http:
        response = await http.post(ROUTE, content=body, headers={"content-type": "application/json", **svix_sign(body)})

    assert response.status_code == 503
    assert response.json()["error"] == "webhook_not_configured"
    assert helpers.api_key_rows(db_path) == []


RESEND_URL = "https://api.resend.com/emails"
RESEND_KEY = "re_test_0123456789abcdef"
BUYER_EMAIL = "comprador@example.com"
ORDER_ID = "ord_01HZX3CM"


def order_event(
    *,
    event_type: str = "orders.payment.succeeded",
    order_id: str = ORDER_ID,
    status: str = "completed",
    email: str | None = BUYER_EMAIL,
) -> dict[str, object]:
    payment: dict[str, object] = {"status": status, "received": {"amount": "19.00", "currency": "USD"}}
    if email is not None:
        payment["receiptEmail"] = email
    return {"type": event_type, "data": {"orderId": order_id, "phase": "payment", "payment": payment}}


@dataclass
class OrderHook:
    http: httpx.AsyncClient
    db_path: str

    async def send(self, event: dict[str, object]) -> httpx.Response:
        body = json.dumps(event).encode("utf-8")
        return await self.http.post(ROUTE, content=body, headers={"content-type": "application/json", **svix_sign(body)})


@pytest.fixture
async def order_hook(app_factory: Callable[..., FastAPI], db_path: str, upstream: respx.MockRouter) -> AsyncIterator[OrderHook]:
    application = app_factory(
        lemon_squeezy_webhook_secret=LS_SECRET,
        crossmint_webhook_secret=CROSSMINT_SECRET,
        resend_api_key=RESEND_KEY,
    )
    async with make_client(application) as http:
        yield OrderHook(http=http, db_path=db_path)


def mock_resend(upstream: respx.MockRouter, *, status: int = 200) -> respx.Route:
    return upstream.post(RESEND_URL).mock(return_value=httpx.Response(status, json={"id": "email_1"}))


def fiat_order_rows(db_path: str) -> list[tuple[str, str]]:
    with sqlite3.connect(db_path) as db:
        return db.execute("SELECT order_id, key_hash FROM fiat_orders").fetchall()


async def test_cm11_completed_payment_emails_key_and_credits_1000(order_hook: OrderHook, upstream: respx.MockRouter) -> None:
    route = mock_resend(upstream)

    response = await order_hook.send(order_event())

    assert response.status_code == 200
    assert response.json() == {
        "recibido": True,
        "procesado": True,
        "event": "orders.payment.succeeded",
        "creditos": 1000,
        "entrega": "Clave enviada por email al comprador.",
    }
    rows = helpers.api_key_rows(order_hook.db_path)
    assert len(rows) == 1
    assert rows[0]["credits"] == 1000
    assert rows[0]["client"] == BUYER_EMAIL
    assert rows[0]["provider"] == "crossmint"

    assert route.call_count == 1
    sent = route.calls.last.request
    assert sent.headers["authorization"] == f"Bearer {RESEND_KEY}"
    assert sent.headers["idempotency-key"] == ORDER_ID
    email = json.loads(sent.content)
    assert email["to"] == [BUYER_EMAIL]
    key = next(token for token in email["text"].split() if token.startswith("sk_live_"))
    assert hashlib.sha256(key.encode("utf-8")).hexdigest() == rows[0]["key_hash"]
    # Spec 06, L-05: inglés primero, español debajo.
    assert email["subject"] == "Your DM Agentic API key"
    assert email["text"].index("Your API key:") < email["text"].index("Tu API key:")
    assert "Credits included: 1000" in email["text"]
    assert fiat_order_rows(order_hook.db_path) == [(ORDER_ID, rows[0]["key_hash"])]


async def test_cm12_resend_server_error_returns_503_and_writes_nothing(order_hook: OrderHook, upstream: respx.MockRouter) -> None:
    mock_resend(upstream, status=500)

    response = await order_hook.send(order_event())

    assert response.status_code == 503
    assert response.json()["error"] == "upstream_unavailable"
    assert helpers.api_key_rows(order_hook.db_path) == []
    assert fiat_order_rows(order_hook.db_path) == []


async def test_cm13_resend_timeout_returns_503_and_writes_nothing(order_hook: OrderHook, upstream: respx.MockRouter) -> None:
    upstream.post(RESEND_URL).mock(side_effect=httpx.ReadTimeout("sin respuesta"))

    response = await order_hook.send(order_event())

    assert response.status_code == 503
    assert response.json()["error"] == "upstream_unavailable"
    assert helpers.api_key_rows(order_hook.db_path) == []
    assert fiat_order_rows(order_hook.db_path) == []


async def test_cm14_retry_of_same_order_does_not_credit_twice(order_hook: OrderHook, upstream: respx.MockRouter) -> None:
    route = mock_resend(upstream)

    first = await order_hook.send(order_event())
    second = await order_hook.send(order_event())

    assert first.json()["procesado"] is True
    assert second.status_code == 200
    assert second.json()["procesado"] is False
    assert len(helpers.api_key_rows(order_hook.db_path)) == 1
    assert helpers.api_key_rows(order_hook.db_path)[0]["credits"] == 1000
    assert route.call_count == 1


async def test_cm15_pending_payment_is_ignored(order_hook: OrderHook, upstream: respx.MockRouter) -> None:
    route = mock_resend(upstream)

    response = await order_hook.send(order_event(status="pending"))

    assert response.status_code == 200
    assert response.json()["procesado"] is False
    assert route.call_count == 0
    assert helpers.api_key_rows(order_hook.db_path) == []


async def test_cm16_payment_failed_event_is_ignored(order_hook: OrderHook, upstream: respx.MockRouter) -> None:
    route = mock_resend(upstream)

    response = await order_hook.send(order_event(event_type="orders.payment.failed"))

    assert response.json()["procesado"] is False
    assert route.call_count == 0
    assert helpers.api_key_rows(order_hook.db_path) == []


async def test_cm17_missing_receipt_email_is_ignored_without_credits(order_hook: OrderHook, upstream: respx.MockRouter) -> None:
    route = mock_resend(upstream)

    response = await order_hook.send(order_event(email=None))

    assert response.status_code == 200
    assert response.json()["procesado"] is False
    assert route.call_count == 0
    assert helpers.api_key_rows(order_hook.db_path) == []


async def test_cm18_response_never_exposes_email_or_key(order_hook: OrderHook, upstream: respx.MockRouter) -> None:
    mock_resend(upstream)

    response = await order_hook.send(order_event())

    assert BUYER_EMAIL not in response.text
    assert "sk_live_" not in response.text


async def test_cm19_missing_resend_key_returns_503_without_charging(app_factory: Callable[..., FastAPI], db_path: str, upstream: respx.MockRouter) -> None:
    application = app_factory(crossmint_webhook_secret=CROSSMINT_SECRET, resend_api_key="")
    route = mock_resend(upstream)

    async with make_client(application) as http:
        body = json.dumps(order_event()).encode("utf-8")
        response = await http.post(ROUTE, content=body, headers={"content-type": "application/json", **svix_sign(body)})

    assert response.status_code == 503
    assert response.json()["error"] == "webhook_not_configured"
    assert route.call_count == 0
    assert helpers.api_key_rows(db_path) == []


async def test_cm10_lemonsqueezy_signature_still_routes_to_lemonsqueezy(hook: CrossmintHook) -> None:
    body = json.dumps({"meta": {"event_name": "order_created"}, "data": {}}).encode("utf-8")

    response = await hook.http.post(
        ROUTE,
        content=body,
        headers={"content-type": "application/json", "X-Signature": helpers.sign(body, LS_SECRET)},
    )

    assert response.status_code == 200
    assert response.json()["event"] == "order_created"

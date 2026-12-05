"""Webhook de Crossmint firmado con Svix (specs/05-fiat-webhook.spec.md, sección Crossmint)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

import httpx
import pytest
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


async def test_cm10_lemonsqueezy_signature_still_routes_to_lemonsqueezy(hook: CrossmintHook) -> None:
    body = json.dumps({"meta": {"event_name": "order_created"}, "data": {}}).encode("utf-8")

    response = await hook.http.post(
        ROUTE,
        content=body,
        headers={"content-type": "application/json", "X-Signature": helpers.sign(body, LS_SECRET)},
    )

    assert response.status_code == 200
    assert response.json()["event"] == "order_created"

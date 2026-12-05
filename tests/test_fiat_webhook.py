"""Pruebas del Webhook de Pagos Fiat (specs/05-fiat-webhook.spec.md)."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI

from tests import helpers
from tests.conftest import make_client

ROUTE = "/webhooks/payment"
SECRET = "whsec_test_valor_secreto_abcdef"
EMAIL = "compradora@example.com"
DELIVERY_NOTE = "Pendiente de proveedor de email."


@dataclass
class Hook:
    app: FastAPI
    http: httpx.AsyncClient
    db_path: str

    async def send(
        self,
        payload: Any = None,
        *,
        raw: bytes | None = None,
        signature: str | bytes | None = None,
        sign_with: str = SECRET,
    ) -> httpx.Response:
        body = raw if raw is not None else json.dumps(payload).encode("utf-8")
        value = helpers.sign(body, sign_with) if signature is None else signature
        headers: list[tuple[bytes, bytes]] = [(b"content-type", b"application/json")]
        if value != "":
            headers.append((b"x-signature", value if isinstance(value, bytes) else value.encode("ascii")))
        return await self.http.post(ROUTE, content=body, headers=headers)


@pytest.fixture
async def hook(app_factory: Callable[..., FastAPI], db_path: str) -> AsyncIterator[Hook]:
    application = app_factory(lemon_squeezy_webhook_secret=SECRET)
    async with make_client(application) as http:
        yield Hook(app=application, http=http, db_path=db_path)


def order(event: Any = "order_created", email: Any = EMAIL, **attributes: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "meta": {"event_name": event, "test_mode": True},
        "data": {"type": "orders", "id": "1", "attributes": {"total": 4900, **attributes}},
    }
    if email is not None:
        payload["data"]["attributes"]["user_email"] = email
    return payload


async def test_fw01_order_created_issues_an_api_key(hook: Hook) -> None:
    response = await hook.send(order())

    assert response.status_code == 200
    assert response.json() == {
        "recibido": True,
        "procesado": True,
        "event": "order_created",
        "creditos": 1000,
        "entrega": DELIVERY_NOTE,
    }
    rows = helpers.api_key_rows(hook.db_path)
    assert len(rows) == 1
    row = rows[0]
    assert row["client"] == EMAIL
    assert row["credits"] == 1000
    assert row["provider"] == "lemon_squeezy"
    assert re.fullmatch(r"sk_live_[0-9a-f]{4}", row["key_prefix"])
    assert re.fullmatch(r"[0-9a-f]{64}", row["key_hash"])


async def test_fw02_subscription_created_issues_an_api_key(hook: Hook) -> None:
    response = await hook.send(order("subscription_created"))

    assert response.status_code == 200
    assert response.json()["procesado"] is True
    assert response.json()["event"] == "subscription_created"
    assert len(helpers.api_key_rows(hook.db_path)) == 1


async def test_fw03_uppercase_signature_is_accepted(hook: Hook) -> None:
    body = json.dumps(order()).encode("utf-8")

    response = await hook.send(raw=body, signature=helpers.sign(body, SECRET).upper())

    assert response.status_code == 200
    assert response.json()["procesado"] is True


@pytest.mark.parametrize(
    "signature",
    ["", "0" * 64, "no-es-hex", helpers.sign(json.dumps(order()).encode("utf-8"), "otro-secreto"), "firma-ñ".encode("utf-8")],
    ids=["ausente", "incorrecta", "no_hex", "otro_secreto", "no_ascii"],
)
async def test_fw04_invalid_signature_returns_401(hook: Hook, signature: str | bytes) -> None:
    response = await hook.send(order(), signature=signature)

    assert response.status_code == 401
    body = response.json()
    assert body["error"] == "invalid_signature"
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert helpers.api_key_rows(hook.db_path) == []


async def test_fw04b_body_altered_after_signing_returns_401(hook: Hook) -> None:
    signed = json.dumps(order()).encode("utf-8")
    tampered = json.dumps(order(email="atacante@example.com")).encode("utf-8")

    response = await hook.send(raw=tampered, signature=helpers.sign(signed, SECRET))

    assert response.status_code == 401
    assert helpers.api_key_rows(hook.db_path) == []


async def test_fw05_unconfigured_secret_returns_503(client: httpx.AsyncClient, db_path: str) -> None:
    body = json.dumps(order()).encode("utf-8")

    response = await client.post(ROUTE, content=body, headers={"X-Signature": helpers.sign(body, "")})

    assert response.status_code == 503
    assert response.json()["error"] == "webhook_not_configured"
    assert helpers.api_key_rows(db_path) == []


@pytest.mark.parametrize(
    ("payload", "event"),
    [
        (order("order_refunded"), "order_refunded"),
        (order("subscription_payment_success"), "subscription_payment_success"),
        (order("ORDER_CREATED"), "ORDER_CREATED"),
        ({"data": {"attributes": {"user_email": EMAIL}}}, ""),
        ({"meta": "texto", "data": {}}, ""),
        ({"meta": {"event_name": 123}}, ""),
        ({"meta": {"event_name": ["order_created"]}}, ""),
        ({}, ""),
    ],
    ids=["reembolso", "renovacion", "mayusculas", "sin_meta", "meta_texto", "evento_numero", "evento_lista", "vacio"],
)
async def test_fw06_other_events_are_acknowledged_without_issuing_keys(
    hook: Hook, payload: dict[str, Any], event: str
) -> None:
    response = await hook.send(payload)

    assert response.status_code == 200
    assert response.json() == {
        "recibido": True,
        "procesado": False,
        "event": event,
        "creditos": None,
        "entrega": None,
    }
    assert helpers.api_key_rows(hook.db_path) == []


@pytest.mark.parametrize(
    "raw",
    [b"no es json", b"", b'["order_created"]', b'"order_created"', b"null", b"\xff\xfe"],
    ids=["texto", "vacio", "lista", "cadena", "nulo", "bytes_invalidos"],
)
async def test_fw07_signed_non_object_body_returns_400(hook: Hook, raw: bytes) -> None:
    response = await hook.send(raw=raw)

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_payload"
    assert helpers.api_key_rows(hook.db_path) == []


@pytest.mark.parametrize(
    ("payload", "client_name"),
    [
        (order(email=None, first_order_item={"user_email": "item@example.com"}), "item@example.com"),
        (order(email="", first_order_item={"user_email": "item@example.com"}), "item@example.com"),
        (order(email="  principal@example.com  "), "principal@example.com"),
        (order(email=None), "Fiat_Customer"),
        (order(email=12345), "Fiat_Customer"),
        (order(email=None, first_order_item="texto"), "Fiat_Customer"),
        (order(email=None, first_order_item={"user_email": None}), "Fiat_Customer"),
        ({"meta": {"event_name": "order_created"}}, "Fiat_Customer"),
        ({"meta": {"event_name": "order_created"}, "data": "texto"}, "Fiat_Customer"),
        ({"meta": {"event_name": "order_created"}, "data": {"attributes": ["lista"]}}, "Fiat_Customer"),
        (order(email="a" * 300 + "@example.com"), ("a" * 300 + "@example.com")[:254]),
    ],
    ids=[
        "email_del_item",
        "principal_vacio",
        "recorta_espacios",
        "sin_email",
        "email_numero",
        "item_texto",
        "item_nulo",
        "sin_data",
        "data_texto",
        "attributes_lista",
        "email_largo",
    ],
)
async def test_fw08_client_name_resolution(hook: Hook, payload: dict[str, Any], client_name: str) -> None:
    response = await hook.send(payload)

    assert response.status_code == 200
    assert response.json()["procesado"] is True
    assert [row["client"] for row in helpers.api_key_rows(hook.db_path)] == [client_name]


async def test_fw09_each_delivery_creates_a_distinct_key(hook: Hook) -> None:
    first = await hook.send(order())
    second = await hook.send(order())

    assert (first.status_code, second.status_code) == (200, 200)
    rows = helpers.api_key_rows(hook.db_path)
    assert len(rows) == 2
    assert rows[0]["key_hash"] != rows[1]["key_hash"]


async def test_fw10_no_secret_material_in_responses_or_logs(hook: Hook, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)

    accepted = await hook.send(order())
    ignored = await hook.send(order("order_refunded"))
    rejected = await hook.send(order(), signature="0" * 64)

    assert any(ROUTE in record.getMessage() for record in caplog.records if record.name.startswith("dm_agentic"))
    for text in (accepted.text, ignored.text, rejected.text, caplog.text):
        assert EMAIL not in text
        assert SECRET not in text
        assert "sk_live_" not in text


async def test_fw11_route_is_hidden_from_discovery(hook: Hook) -> None:
    openapi = (await hook.http.get("/openapi.json")).json()
    tools = (await hook.http.get("/mcp/tools")).json()["tools"]
    llms = (await hook.http.get("/llms.txt")).text
    response = await hook.send(order("order_refunded"))

    assert ROUTE not in openapi["paths"]
    assert all(ROUTE != tool["endpoint"] for tool in tools)
    assert "webhooks" not in llms
    assert response.headers["X-Request-ID"]


async def test_fw11b_webhook_is_not_rate_limited(app_factory: Callable[..., FastAPI]) -> None:
    application = app_factory(lemon_squeezy_webhook_secret=SECRET, rate_limit_per_minute=1)
    body = json.dumps(order("order_refunded")).encode("utf-8")
    headers = {"X-Signature": helpers.sign(body, SECRET)}

    async with make_client(application) as http:
        responses = [await http.post(ROUTE, content=body, headers=headers) for _ in range(3)]

    assert [r.status_code for r in responses] == [200, 200, 200]


async def test_fw12_issued_key_pays_for_a_monetized_route(hook: Hook, upstream: respx.MockRouter) -> None:
    upstream.get(helpers.GOPLUS + helpers.GOPLUS_BASE_PATH).mock(
        return_value=httpx.Response(200, json=helpers.goplus_ok(helpers.BASE_TOKEN, helpers.safe_base_token()))
    )
    api_key = hook.app.state.ledger.create_api_key(client="Cliente_Fiat", credits=1000, provider="lemon_squeezy")

    response = await hook.http.post(
        "/v1/pre-trade",
        json={"network": "base", "token_address": helpers.BASE_TOKEN},
        headers={"X-API-Key": api_key},
    )

    assert re.fullmatch(r"sk_live_[0-9a-f]{32}", api_key)
    assert response.status_code == 200
    assert response.json()["billing"] == {"method": "api_key_credits", "amount_usdc": "0", "credits_charged": 2}
    assert helpers.credits_of(hook.db_path, api_key) == 998
    assert [c["client"] for c in helpers.charges(hook.db_path)] == ["Cliente_Fiat"]

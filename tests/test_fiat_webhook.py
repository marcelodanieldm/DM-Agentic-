"""Pruebas del Webhook de Pagos Fiat (specs/05-fiat-webhook.spec.md)."""

from __future__ import annotations

import hashlib
import json
import logging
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
LICENSE_KEY = "38b1460a-5104-4067-a91d-77b872934d51"
OTHER_LICENSE_KEY = "9f2c7d10-aaaa-4bbb-8ccc-0123456789ab"
DELIVERY_NOTE = "La API key es la license key que Lemon Squeezy entrega al comprador."
PRE_TRADE_BODY = {"network": "base", "token_address": helpers.BASE_TOKEN}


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


_MISSING = object()


def license_event(
    event: Any = "license_key_created",
    key: Any = LICENSE_KEY,
    email: Any = EMAIL,
    **attributes: Any,
) -> dict[str, Any]:
    attrs: dict[str, Any] = {"store_id": 1, "order_id": 2, "status": "inactive", "disabled": False, **attributes}
    if key is not _MISSING:
        attrs["key"] = key
    if email is not _MISSING:
        attrs["user_email"] = email
    return {"meta": {"event_name": event, "test_mode": False}, "data": {"type": "license-keys", "id": "1", "attributes": attrs}}


def not_processed(event: str) -> dict[str, Any]:
    return {"recibido": True, "procesado": False, "event": event, "creditos": None, "entrega": None}


def mock_goplus(upstream: respx.MockRouter) -> respx.Route:
    return upstream.get(helpers.GOPLUS + helpers.GOPLUS_BASE_PATH).mock(
        return_value=httpx.Response(200, json=helpers.goplus_ok(helpers.BASE_TOKEN, helpers.safe_base_token()))
    )


async def test_fw01_license_key_created_registers_the_key(hook: Hook) -> None:
    response = await hook.send(license_event())

    assert response.status_code == 200
    assert response.json() == {
        "recibido": True,
        "procesado": True,
        "event": "license_key_created",
        "creditos": 1000,
        "entrega": DELIVERY_NOTE,
    }
    assert helpers.api_key_rows(hook.db_path) == [
        {
            "key_hash": hashlib.sha256(LICENSE_KEY.encode("utf-8")).hexdigest(),
            "key_prefix": LICENSE_KEY[:8],
            "client": EMAIL,
            "credits": 1000,
            "provider": "lemon_squeezy",
        }
    ]


async def test_fw01b_lemonsqueezy_alias_registers_the_key(hook: Hook) -> None:
    body = json.dumps(license_event()).encode("utf-8")
    response = await hook.http.post(
        "/webhooks/lemonsqueezy",
        content=body,
        headers={"content-type": "application/json", "X-Signature": helpers.sign(body, SECRET)},
    )

    assert response.status_code == 200
    assert response.json()["creditos"] == 1000
    assert len(helpers.api_key_rows(hook.db_path)) == 1


async def test_fw02_license_key_pays_for_a_monetized_route_end_to_end(hook: Hook, upstream: respx.MockRouter) -> None:
    mock_goplus(upstream)
    headers = {"X-API-Key": LICENSE_KEY}

    before = await hook.http.post("/v1/pre-trade", json=PRE_TRADE_BODY, headers=headers)
    issued = await hook.send(license_event())
    after = await hook.http.post("/v1/pre-trade", json=PRE_TRADE_BODY, headers=headers)
    wrong_case = await hook.http.post("/v1/pre-trade", json=PRE_TRADE_BODY, headers={"X-API-Key": LICENSE_KEY.upper()})

    assert before.status_code == 401 and before.json()["error"] == "invalid_api_key"
    assert issued.json()["procesado"] is True
    assert after.status_code == 200
    assert after.json()["billing"] == {"method": "api_key_credits", "amount_usdc": "0", "credits_charged": 2}
    assert wrong_case.status_code == 401
    assert helpers.credits_of(hook.db_path, LICENSE_KEY) == 998
    assert [c["client"] for c in helpers.charges(hook.db_path)] == [EMAIL]


async def test_fw03_uppercase_signature_is_accepted(hook: Hook) -> None:
    body = json.dumps(license_event()).encode("utf-8")

    response = await hook.send(raw=body, signature=helpers.sign(body, SECRET).upper())

    assert response.status_code == 200
    assert response.json()["procesado"] is True


@pytest.mark.parametrize(
    "signature",
    [
        "",
        "0" * 64,
        "no-es-hex",
        helpers.sign(json.dumps(license_event()).encode("utf-8"), "otro-secreto"),
        "firma-ñ".encode("utf-8"),
    ],
    ids=["ausente", "incorrecta", "no_hex", "otro_secreto", "no_ascii"],
)
async def test_fw04_invalid_signature_returns_401(hook: Hook, signature: str | bytes) -> None:
    response = await hook.send(license_event(), signature=signature)

    assert response.status_code == 401
    body = response.json()
    assert body["error"] == "invalid_signature"
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert helpers.api_key_rows(hook.db_path) == []


async def test_fw04b_body_altered_after_signing_returns_401(hook: Hook) -> None:
    signed = json.dumps(license_event()).encode("utf-8")
    tampered = json.dumps(license_event(key=OTHER_LICENSE_KEY)).encode("utf-8")

    response = await hook.send(raw=tampered, signature=helpers.sign(signed, SECRET))

    assert response.status_code == 401
    assert helpers.api_key_rows(hook.db_path) == []


async def test_fw05_unconfigured_secret_returns_503(client: httpx.AsyncClient, db_path: str) -> None:
    body = json.dumps(license_event()).encode("utf-8")

    response = await client.post(ROUTE, content=body, headers={"X-Signature": helpers.sign(body, "")})

    assert response.status_code == 503
    assert response.json()["error"] == "webhook_not_configured"
    assert helpers.api_key_rows(db_path) == []


@pytest.mark.parametrize(
    ("payload", "event"),
    [
        (license_event("order_created"), "order_created"),
        (license_event("subscription_created"), "subscription_created"),
        (license_event("order_refunded"), "order_refunded"),
        (license_event("license_key_updated"), "license_key_updated"),
        (license_event("subscription_payment_success"), "subscription_payment_success"),
        (license_event("LICENSE_KEY_CREATED"), "LICENSE_KEY_CREATED"),
        ({"data": {"attributes": {"key": LICENSE_KEY}}}, ""),
        ({"meta": "texto", "data": {"attributes": {"key": LICENSE_KEY}}}, ""),
        ({"meta": {"event_name": 123}, "data": {"attributes": {"key": LICENSE_KEY}}}, ""),
        ({"meta": {"event_name": ["license_key_created"]}}, ""),
        ({}, ""),
    ],
    ids=[
        "orden",
        "suscripcion",
        "reembolso",
        "licencia_actualizada",
        "renovacion",
        "mayusculas",
        "sin_meta",
        "meta_texto",
        "evento_numero",
        "evento_lista",
        "vacio",
    ],
)
async def test_fw06_other_events_are_acknowledged_without_issuing_keys(
    hook: Hook, payload: dict[str, Any], event: str
) -> None:
    response = await hook.send(payload)

    assert response.status_code == 200
    assert response.json() == not_processed(event)
    assert helpers.api_key_rows(hook.db_path) == []


@pytest.mark.parametrize(
    "raw",
    [b"no es json", b"", b'["license_key_created"]', b'"license_key_created"', b"null", b"\xff\xfe"],
    ids=["texto", "vacio", "lista", "cadena", "nulo", "bytes_invalidos"],
)
async def test_fw07_signed_non_object_body_returns_400(hook: Hook, raw: bytes) -> None:
    response = await hook.send(raw=raw)

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_payload"
    assert helpers.api_key_rows(hook.db_path) == []


@pytest.mark.parametrize(
    "payload",
    [
        license_event(key=_MISSING),
        license_event(key=""),
        license_event(key="   "),
        license_event(key=None),
        license_event(key=12345678901234567890),
        license_event(key=[LICENSE_KEY]),
        license_event(key="a" * 19),
        license_event(key="a" * 129),
        license_event(key="38b1460a 5104 4067 a91d 77b872934d51"),
        license_event(key=LICENSE_KEY + "\n" + LICENSE_KEY),
        license_event(key="clave-con-eñe-0123456789abcdef"),
        license_event(key="clave/con/barras/0123456789abcdef"),
        {"meta": {"event_name": "license_key_created"}},
        {"meta": {"event_name": "license_key_created"}, "data": "texto"},
        {"meta": {"event_name": "license_key_created"}, "data": {"attributes": [LICENSE_KEY]}},
    ],
    ids=[
        "ausente",
        "vacia",
        "solo_espacios",
        "nula",
        "numero",
        "lista",
        "corta",
        "larga",
        "espacios_internos",
        "salto_de_linea",
        "no_ascii",
        "barras",
        "sin_data",
        "data_texto",
        "attributes_lista",
    ],
)
async def test_fw08_missing_or_malformed_license_key_returns_400(hook: Hook, payload: dict[str, Any]) -> None:
    response = await hook.send(payload)

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_payload"
    assert helpers.api_key_rows(hook.db_path) == []


@pytest.mark.parametrize("key", ["a" * 20, "a" * 128, "AbC_123-xyz_AbC_123-xyz", f"  {LICENSE_KEY}\n"])
async def test_fw08b_valid_license_key_shapes_are_accepted(hook: Hook, key: str) -> None:
    response = await hook.send(license_event(key=key))

    assert response.status_code == 200
    assert response.json()["procesado"] is True
    assert [row["key_hash"] for row in helpers.api_key_rows(hook.db_path)] == [
        hashlib.sha256(key.strip().encode("utf-8")).hexdigest()
    ]


async def test_fw09_redelivery_does_not_restore_spent_credits(hook: Hook, upstream: respx.MockRouter) -> None:
    mock_goplus(upstream)

    first = await hook.send(license_event())
    spent = await hook.http.post("/v1/pre-trade", json=PRE_TRADE_BODY, headers={"X-API-Key": LICENSE_KEY})
    second = await hook.send(license_event(email="otra@example.com"))

    assert first.json()["procesado"] is True
    assert spent.status_code == 200
    assert second.status_code == 200
    assert second.json() == not_processed("license_key_created")
    rows = helpers.api_key_rows(hook.db_path)
    assert len(rows) == 1
    assert (rows[0]["credits"], rows[0]["client"]) == (998, EMAIL)


@pytest.mark.parametrize(
    ("attributes", "processed"),
    [
        ({"disabled": True}, False),
        ({"status": "expired"}, False),
        ({"status": "disabled"}, False),
        ({"status": " Expired "}, False),
        ({"disabled": True, "status": "active"}, False),
        ({"status": "inactive"}, True),
        ({"status": "active"}, True),
        ({"status": None, "disabled": None}, True),
        ({"disabled": "true"}, True),
        ({"disabled": 1}, True),
    ],
    ids=[
        "deshabilitada",
        "expirada",
        "estado_disabled",
        "expirada_con_espacios",
        "deshabilitada_activa",
        "inactiva",
        "activa",
        "sin_estado",
        "disabled_texto",
        "disabled_entero",
    ],
)
async def test_fw10_disabled_or_expired_licenses_are_not_registered(
    hook: Hook, attributes: dict[str, Any], processed: bool
) -> None:
    response = await hook.send(license_event(**attributes))

    assert response.status_code == 200
    assert response.json()["procesado"] is processed
    assert len(helpers.api_key_rows(hook.db_path)) == (1 if processed else 0)


@pytest.mark.parametrize(
    ("email", "client_name"),
    [
        ("  principal@example.com  ", "principal@example.com"),
        (_MISSING, "Fiat_Customer"),
        ("", "Fiat_Customer"),
        ("   ", "Fiat_Customer"),
        (None, "Fiat_Customer"),
        (12345, "Fiat_Customer"),
        (["a@example.com"], "Fiat_Customer"),
        ("a" * 300 + "@example.com", ("a" * 300 + "@example.com")[:254]),
    ],
    ids=["recorta_espacios", "ausente", "vacio", "solo_espacios", "nulo", "numero", "lista", "largo"],
)
async def test_fw11_client_name_resolution(hook: Hook, email: Any, client_name: str) -> None:
    response = await hook.send(license_event(email=email))

    assert response.status_code == 200
    assert response.json()["procesado"] is True
    assert [row["client"] for row in helpers.api_key_rows(hook.db_path)] == [client_name]


async def test_fw12_no_secret_material_in_responses_or_logs(hook: Hook, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)

    accepted = await hook.send(license_event())
    repeated = await hook.send(license_event())
    ignored = await hook.send(license_event("order_created"))
    malformed = await hook.send(license_event(key=LICENSE_KEY + " con espacios"))
    rejected = await hook.send(license_event(), signature="0" * 64)

    assert [r.status_code for r in (accepted, repeated, ignored, malformed, rejected)] == [200, 200, 200, 400, 401]
    assert any(ROUTE in record.getMessage() for record in caplog.records if record.name.startswith("dm_agentic"))
    for text in (accepted.text, repeated.text, ignored.text, malformed.text, rejected.text, caplog.text):
        assert EMAIL not in text
        assert SECRET not in text
        assert LICENSE_KEY not in text
        assert LICENSE_KEY[:8] not in text


async def test_fw13_route_is_hidden_from_discovery(hook: Hook) -> None:
    openapi = (await hook.http.get("/openapi.json")).json()
    tools = (await hook.http.get("/mcp/tools")).json()["tools"]
    llms = (await hook.http.get("/llms.txt")).text
    response = await hook.send(license_event("order_refunded"))

    assert ROUTE not in openapi["paths"]
    assert all(ROUTE != tool["endpoint"] for tool in tools)
    assert "webhooks" not in llms
    assert response.headers["X-Request-ID"]


async def test_fw13b_webhook_is_not_rate_limited(app_factory: Callable[..., FastAPI]) -> None:
    application = app_factory(lemon_squeezy_webhook_secret=SECRET, rate_limit_per_minute=1)
    body = json.dumps(license_event("order_refunded")).encode("utf-8")
    headers = {"X-Signature": helpers.sign(body, SECRET)}

    async with make_client(application) as http:
        responses = [await http.post(ROUTE, content=body, headers=headers) for _ in range(3)]

    assert [r.status_code for r in responses] == [200, 200, 200]


async def test_fw14_distinct_license_keys_get_independent_balances(hook: Hook, upstream: respx.MockRouter) -> None:
    mock_goplus(upstream)

    first = await hook.send(license_event())
    second = await hook.send(license_event(key=OTHER_LICENSE_KEY, email="otro@example.com"))
    await hook.http.post("/v1/pre-trade", json=PRE_TRADE_BODY, headers={"X-API-Key": LICENSE_KEY})

    assert first.json()["procesado"] is True and second.json()["procesado"] is True
    assert len(helpers.api_key_rows(hook.db_path)) == 2
    assert helpers.credits_of(hook.db_path, LICENSE_KEY) == 998
    assert helpers.credits_of(hook.db_path, OTHER_LICENSE_KEY) == 1000

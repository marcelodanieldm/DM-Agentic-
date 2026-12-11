"""Pruebas del alta de license keys de Polar (specs/08-polar-license-keys.spec.md)."""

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

POLAR = "https://polar-api.test"
VALIDATE_URL = f"{POLAR}/v1/customer-portal/license-keys/validate"
ORG_ID = "11111111-1111-4111-8111-111111111111"
BENEFIT_ID = "22222222-2222-4222-8222-222222222222"
LICENSE = "DMAGENTIC-7F3C2A91-4B6E-4D2F-9A1C-5E8B0D3F6A21"
BUYER = "buyer@example.com"
ROUTE = "/v1/pre-trade"
BODY = {"network": "base", "token_address": helpers.BASE_TOKEN}


def granted(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": "33333333-3333-4333-8333-333333333333",
        "organization_id": ORG_ID,
        "benefit_id": BENEFIT_ID,
        "status": "granted",
        "key": LICENSE,
        "display_key": "****-6A21",
        "customer": {"id": "44444444-4444-4444-8444-444444444444", "email": BUYER},
        "usage": 0,
        "limit_usage": None,
        "limit_activations": None,
        "validations": 1,
        "expires_at": None,
    }
    payload.update(overrides)
    return payload


@pytest.fixture
async def polar_client(app_factory: Callable[..., FastAPI]) -> AsyncIterator[httpx.AsyncClient]:
    application = app_factory(
        polar_organization_id=ORG_ID, polar_benefit_id=BENEFIT_ID, polar_api_base_url=POLAR
    )
    async with make_client(application) as http:
        yield http


def mock_goplus(upstream: respx.MockRouter) -> respx.Route:
    payload = helpers.goplus_ok(helpers.BASE_TOKEN, helpers.safe_base_token())
    return upstream.get(helpers.GOPLUS + helpers.GOPLUS_BASE_PATH).mock(return_value=httpx.Response(200, json=payload))


async def test_po01_po10_new_license_is_validated_and_credited(
    polar_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    polar = upstream.post(VALIDATE_URL).mock(return_value=httpx.Response(200, json=granted()))
    mock_goplus(upstream)

    response = await polar_client.post(ROUTE, json=BODY, headers={"X-API-Key": LICENSE})

    assert response.status_code == 200
    assert json.loads(polar.calls.last.request.content) == {
        "key": LICENSE,
        "organization_id": ORG_ID,
        "benefit_id": BENEFIT_ID,
    }
    rows = helpers.api_key_rows(db_path)
    assert [(row["provider"], row["client"]) for row in rows] == [("polar", BUYER)]
    assert helpers.credits_of(db_path, LICENSE) == 998
    assert LICENSE not in caplog.text and BUYER not in caplog.text


async def test_po02_known_license_is_not_revalidated(
    polar_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    polar = upstream.post(VALIDATE_URL).mock(return_value=httpx.Response(200, json=granted()))
    mock_goplus(upstream)

    first = await polar_client.post(ROUTE, json=BODY, headers={"X-API-Key": LICENSE})
    second = await polar_client.post(ROUTE, json=BODY, headers={"X-API-Key": LICENSE})

    assert (first.status_code, second.status_code) == (200, 200)
    assert polar.call_count == 1
    assert helpers.credits_of(db_path, LICENSE) == 996


@pytest.mark.parametrize("status", [404, 422, 400, 403])
async def test_po03_unknown_license_is_rejected(
    polar_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str, status: int
) -> None:
    upstream.post(VALIDATE_URL).mock(return_value=httpx.Response(status, json={"error": "ResourceNotFound"}))

    response = await polar_client.post(ROUTE, json=BODY, headers={"X-API-Key": LICENSE})

    assert response.status_code == 401
    assert response.json()["error"] == "invalid_api_key"
    assert helpers.api_key_rows(db_path) == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"benefit_id": "55555555-5555-4555-8555-555555555555"},
        {"organization_id": "66666666-6666-4666-8666-666666666666"},
        {"status": "revoked"},
    ],
)
async def test_po04_mismatched_grant_is_rejected(
    polar_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str, overrides: dict[str, Any]
) -> None:
    upstream.post(VALIDATE_URL).mock(return_value=httpx.Response(200, json=granted(**overrides)))

    response = await polar_client.post(ROUTE, json=BODY, headers={"X-API-Key": LICENSE})

    assert response.status_code == 401
    assert helpers.api_key_rows(db_path) == []


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ReadTimeout("timeout"),
        httpx.ConnectError("down"),
        httpx.Response(500),
        httpx.Response(429),
        httpx.Response(200, text="not json"),
    ],
)
async def test_po05_polar_outage_returns_503_then_recovers(
    polar_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str, failure: Any
) -> None:
    route = upstream.post(VALIDATE_URL)
    if isinstance(failure, Exception):
        route.mock(side_effect=failure)
    else:
        route.mock(return_value=failure)

    failed = await polar_client.post(ROUTE, json=BODY, headers={"X-API-Key": LICENSE})

    assert failed.status_code == 503
    assert failed.json()["error"] == "upstream_unavailable"
    assert helpers.api_key_rows(db_path) == []
    assert helpers.charges(db_path) == []

    route.mock(side_effect=None, return_value=httpx.Response(200, json=granted()))
    mock_goplus(upstream)
    retried = await polar_client.post(ROUTE, json=BODY, headers={"X-API-Key": LICENSE})

    assert retried.status_code == 200
    assert helpers.credits_of(db_path, LICENSE) == 998


@pytest.mark.parametrize("missing", ["polar_organization_id", "polar_benefit_id"])
async def test_po06_integration_off_without_ids(
    app_factory: Callable[..., FastAPI], upstream: respx.MockRouter, missing: str
) -> None:
    settings = {"polar_organization_id": ORG_ID, "polar_benefit_id": BENEFIT_ID, "polar_api_base_url": POLAR}
    settings[missing] = ""
    polar = upstream.post(VALIDATE_URL).mock(return_value=httpx.Response(200, json=granted()))

    async with make_client(app_factory(**settings)) as http:
        response = await http.post(ROUTE, json=BODY, headers={"X-API-Key": LICENSE})

    assert response.status_code == 401
    assert not polar.called


@pytest.mark.parametrize("key", ["short", "has spaces in the key 123", "x" * 129, "clave/con/barras/123456"])
async def test_po07_malformed_keys_skip_polar(
    polar_client: httpx.AsyncClient, upstream: respx.MockRouter, key: str
) -> None:
    polar = upstream.post(VALIDATE_URL).mock(return_value=httpx.Response(200, json=granted()))

    response = await polar_client.post(ROUTE, json=BODY, headers={"X-API-Key": key})

    assert response.status_code == 401
    assert not polar.called


async def test_po08_free_route_never_calls_polar(polar_client: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    polar = upstream.post(VALIDATE_URL).mock(return_value=httpx.Response(200, json=granted()))

    response = await polar_client.post(
        "/v1/travel-bridge", json={"destination": "Patagonia"}, headers={"X-API-Key": LICENSE}
    )

    assert response.status_code == 200
    assert not polar.called


async def test_po09_deactivated_key_is_not_reactivated(
    polar_client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    polar = upstream.post(VALIDATE_URL).mock(return_value=httpx.Response(200, json=granted()))
    helpers.seed_api_key(db_path, api_key=LICENSE, credits=1000)
    helpers.deactivate_api_key(db_path, api_key=LICENSE)

    response = await polar_client.post(ROUTE, json=BODY, headers={"X-API-Key": LICENSE})

    assert response.status_code == 401
    assert not polar.called

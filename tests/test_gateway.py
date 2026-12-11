"""Pruebas del Core Gateway (specs/00-core-gateway.spec.md)."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastapi import APIRouter, Depends, FastAPI
from fastapi.routing import iter_route_contexts
from pydantic import BaseModel, ValidationError

import src.gateway as gateway_module
from src.errors import ResourceNotFoundError, UpstreamUnavailableError
from src.gateway import PRICING, RateLimiter, RoutePrice, create_app, verify_payment_or_credits
from src.ledger import Ledger
from src.schemas.gateway import PaymentContext
from tests import helpers
from tests.conftest import build_settings, make_client

REPO_ROOT = Path(__file__).resolve().parents[1]

PAID_ROUTE = "/test/paid"
UNPRICED_ROUTE = "/test/unpriced"
FREE_ROUTE = "/test/free"
PAID_PRICE = Decimal("0.25")
PAID_UNITS = 250_000
PAID_CREDITS = 3


class EchoRequest(BaseModel):
    value: int


class EchoResponse(BaseModel):
    value: int
    method: str
    credits: int


@dataclass
class PaidEnv:
    build: Callable[..., FastAPI]
    db_path: str
    mode: str = "ok"
    calls: int = 0
    contexts: list[PaymentContext] = field(default_factory=list)


@pytest.fixture
def paid(app_factory: Callable[..., FastAPI], db_path: str, monkeypatch: pytest.MonkeyPatch) -> PaidEnv:
    monkeypatch.setitem(PRICING, PAID_ROUTE, RoutePrice(usdc=PAID_PRICE, credits=PAID_CREDITS))
    monkeypatch.setitem(PRICING, FREE_ROUTE, RoutePrice(usdc=Decimal("0"), credits=0))
    router = APIRouter()

    def build(**overrides: Any) -> FastAPI:
        application = app_factory(**overrides)
        application.include_router(router)
        return application

    env = PaidEnv(build=build, db_path=db_path)

    @router.post(PAID_ROUTE, response_model=EchoResponse)
    async def paid_endpoint(
        payload: EchoRequest,
        payment: PaymentContext = Depends(verify_payment_or_credits),
    ) -> EchoResponse:
        env.calls += 1
        env.contexts.append(payment)
        if env.mode == "upstream":
            raise UpstreamUnavailableError("fuente caída")
        if env.mode == "not_found":
            raise ResourceNotFoundError("sin datos")
        if env.mode == "crash":
            raise RuntimeError("detalle-interno-secreto")
        if env.mode == "drain":
            helpers.set_credits(db_path, 0)
        if env.mode == "deactivate":
            helpers.deactivate_api_key(db_path)
        if env.mode == "steal_proof" and payment.tx_ref is not None:
            helpers.insert_charge(db_path, PAID_ROUTE, payment.tx_ref)
        return EchoResponse(value=payload.value, method=payment.method, credits=payment.credits)

    @router.post(UNPRICED_ROUTE, response_model=EchoResponse)
    async def unpriced_endpoint(
        payload: EchoRequest,
        payment: PaymentContext = Depends(verify_payment_or_credits),
    ) -> EchoResponse:
        env.calls += 1
        return EchoResponse(value=payload.value, method=payment.method, credits=payment.credits)

    @router.post(FREE_ROUTE, response_model=EchoResponse)
    async def free_endpoint(
        payload: EchoRequest,
        payment: PaymentContext = Depends(verify_payment_or_credits),
    ) -> EchoResponse:
        env.calls += 1
        env.contexts.append(payment)
        return EchoResponse(value=payload.value, method=payment.method, credits=payment.credits)

    return env


async def post_paid(application: FastAPI, headers: dict[str, str] | None = None, body: Any = None) -> httpx.Response:
    async with make_client(application) as http:
        return await http.post(PAID_ROUTE, json={"value": 7} if body is None else body, headers=headers or {})


def mock_base_rpc(upstream: respx.MockRouter, **kwargs: Any) -> respx.Route:
    return upstream.post(helpers.BASE_RPC).mock(return_value=httpx.Response(200, json=helpers.base_receipt(**kwargs)))


def mock_solana_rpc(upstream: respx.MockRouter, **kwargs: Any) -> respx.Route:
    return upstream.post(helpers.SOLANA_RPC).mock(
        return_value=httpx.Response(200, json=helpers.solana_transaction(**kwargs))
    )


def _base_receipt_with_data(data: Any) -> dict[str, Any]:
    receipt = helpers.base_receipt(amount=PAID_UNITS)
    receipt["result"]["logs"][0]["data"] = data
    return receipt


# --------------------------------------------------------------------------- rutas propias


async def test_g01_health_reports_online_and_pricing(client: httpx.AsyncClient) -> None:
    response = await client.get("/")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "online"
    assert body["mcp_manifest"] == "/mcp/tools"
    assert body["llms_txt"] == "/llms.txt"
    assert {"path": "/v1/pre-trade", "price_usdc": "0.10", "credits": 2} in body["endpoints"]
    assert {item["path"] for item in body["endpoints"]} == set(PRICING)


async def test_g02_llms_txt_serves_repository_file(client: httpx.AsyncClient) -> None:
    response = await client.get("/llms.txt")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.text == (REPO_ROOT / "llms.txt").read_text(encoding="utf-8")


async def test_g03_every_response_carries_request_id(paid: PaidEnv) -> None:
    application = paid.build()
    async with make_client(application) as http:
        ok = await http.get("/")
        rejected = await http.post(PAID_ROUTE, json={"value": 1})

    assert ok.headers["X-Request-ID"]
    assert rejected.headers["X-Request-ID"] == rejected.json()["request_id"]
    assert ok.headers["X-Request-ID"] != rejected.headers["X-Request-ID"]


# --------------------------------------------------------------------------- 402 sin pago


async def test_g04_missing_payment_returns_402_with_wallets_and_price(paid: PaidEnv) -> None:
    response = await post_paid(paid.build())

    assert response.status_code == 402
    body = response.json()
    assert body["error"] == "payment_required"
    assert body["protocol"] == "x402"
    assert body["currency"] == "USDC"
    assert body["amount_usdc"] == "0.25"
    assert body["credits_required"] == PAID_CREDITS
    assert body["payment_header"] == "X-Payment-Tx"
    assert body["api_key_header"] == "X-API-Key"
    assert body["accepts"] == [
        {
            "network": "base",
            "asset": "USDC",
            "asset_address": helpers.BASE_USDC,
            "pay_to": helpers.BASE_WALLET,
            "amount_usdc": "0.25",
        },
        {
            "network": "solana",
            "asset": "USDC",
            "asset_address": helpers.SOLANA_USDC,
            "pay_to": helpers.SOLANA_WALLET,
            "amount_usdc": "0.25",
        },
    ]
    assert paid.calls == 0


async def test_g05_only_configured_wallets_are_offered(paid: PaidEnv, upstream: respx.MockRouter) -> None:
    application = paid.build(wallet_usdc_solana="")
    solana_rpc = mock_solana_rpc(upstream, post=500_000 + PAID_UNITS)

    without_payment = await post_paid(application)
    unsupported = await post_paid(application, {"X-Payment-Tx": f"solana:{helpers.SOLANA_SIG}"})

    assert [item["network"] for item in without_payment.json()["accepts"]] == ["base"]
    assert unsupported.status_code == 402
    assert unsupported.json()["error"] == "invalid_payment_proof"
    assert not solana_rpc.called


# --------------------------------------------------------------------------- X-API-Key


async def test_g06_api_key_success_charges_exact_credits(paid: PaidEnv) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=10)

    response = await post_paid(application, {"X-API-Key": helpers.API_KEY})

    assert response.status_code == 200
    assert response.json() == {"value": 7, "method": "api_key_credits", "credits": PAID_CREDITS}
    assert helpers.credits_of(paid.db_path) == 10 - PAID_CREDITS
    assert helpers.charges(paid.db_path) == [
        {
            "route": PAID_ROUTE,
            "method": "api_key_credits",
            "client": helpers.API_KEY_CLIENT,
            "amount_usd": 0.25,
            "tx_ref": None,
        }
    ]
    context = paid.contexts[0]
    assert context.client == helpers.API_KEY_CLIENT
    assert context.price_usdc == PAID_PRICE
    assert context.route == PAID_ROUTE
    assert context.network is None and context.tx_ref is None
    assert context.request_id == response.headers["X-Request-ID"]


async def test_g07_unknown_api_key_returns_401(paid: PaidEnv) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=10)

    response = await post_paid(application, {"X-API-Key": "sk_test_no_existe"})

    assert response.status_code == 401
    assert response.json()["error"] == "invalid_api_key"
    assert paid.calls == 0
    assert helpers.credits_of(paid.db_path) == 10


async def test_g08_insufficient_credits_returns_402_without_running_endpoint(paid: PaidEnv) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=PAID_CREDITS - 1)

    response = await post_paid(application, {"X-API-Key": helpers.API_KEY})

    assert response.status_code == 402
    body = response.json()
    assert body["error"] == "insufficient_credits"
    assert body["credits_required"] == PAID_CREDITS
    assert paid.calls == 0
    assert helpers.credits_of(paid.db_path) == PAID_CREDITS - 1
    assert helpers.charges(paid.db_path) == []


async def test_g06b_exact_credit_balance_is_enough(paid: PaidEnv) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=PAID_CREDITS)

    response = await post_paid(application, {"X-API-Key": helpers.API_KEY})

    assert response.status_code == 200
    assert helpers.credits_of(paid.db_path) == 0


@pytest.mark.parametrize(
    ("mode", "status", "error"),
    [("upstream", 503, "upstream_unavailable"), ("not_found", 404, "not_found")],
)
async def test_g09_module_failure_does_not_charge_credits(paid: PaidEnv, mode: str, status: int, error: str) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=10)
    paid.mode = mode

    response = await post_paid(application, {"X-API-Key": helpers.API_KEY})

    assert response.status_code == status
    assert response.json()["error"] == error
    assert response.json()["request_id"] == response.headers["X-Request-ID"]
    assert paid.calls == 1
    assert helpers.credits_of(paid.db_path) == 10
    assert helpers.charges(paid.db_path) == []


async def test_g10_invalid_body_returns_422_without_charging(paid: PaidEnv) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=10)

    response = await post_paid(application, {"X-API-Key": helpers.API_KEY}, body={"value": "no-es-entero"})

    assert response.status_code == 422
    assert paid.calls == 0
    assert helpers.credits_of(paid.db_path) == 10
    assert helpers.charges(paid.db_path) == []


async def test_g10b_invalid_body_without_payment_returns_402(paid: PaidEnv) -> None:
    response = await post_paid(paid.build(), body={"value": "no-es-entero"})

    assert response.status_code == 402


# --------------------------------------------------------------------------- X-Payment-Tx


async def test_g11_valid_base_proof_is_accepted_and_recorded_lowercase(
    paid: PaidEnv, upstream: respx.MockRouter
) -> None:
    application = paid.build()
    rpc = mock_base_rpc(upstream, amount=PAID_UNITS)
    mixed_case = "0x" + "A1" * 32

    response = await post_paid(application, {"X-Payment-Tx": f"base:{mixed_case}"})

    assert response.status_code == 200
    assert response.json()["method"] == "x402_usdc"
    sent = json.loads(rpc.calls.last.request.content)
    assert sent["method"] == "eth_getTransactionReceipt"
    assert sent["params"] == [helpers.BASE_TX]
    assert helpers.charges(paid.db_path) == [
        {"route": PAID_ROUTE, "method": "x402_usdc", "client": None, "amount_usd": 0.25, "tx_ref": helpers.BASE_TX}
    ]
    context = paid.contexts[0]
    assert context.network == "base" and context.tx_ref == helpers.BASE_TX and context.client is None


async def test_g12_valid_solana_proof_is_accepted_and_recorded(paid: PaidEnv, upstream: respx.MockRouter) -> None:
    application = paid.build()
    rpc = mock_solana_rpc(upstream, pre=500_000, post=500_000 + PAID_UNITS)

    response = await post_paid(application, {"X-Payment-Tx": f"solana:{helpers.SOLANA_SIG}"})

    assert response.status_code == 200
    sent = json.loads(rpc.calls.last.request.content)
    assert sent["method"] == "getTransaction"
    assert sent["params"][0] == helpers.SOLANA_SIG
    assert sent["params"][1] == {
        "encoding": "jsonParsed",
        "maxSupportedTransactionVersion": 0,
        "commitment": "confirmed",
    }
    assert [c["tx_ref"] for c in helpers.charges(paid.db_path)] == [helpers.SOLANA_SIG]


async def test_g13_reused_proof_is_rejected_even_with_different_case(
    paid: PaidEnv, upstream: respx.MockRouter
) -> None:
    application = paid.build()
    rpc = mock_base_rpc(upstream, amount=PAID_UNITS)

    first = await post_paid(application, {"X-Payment-Tx": f"base:{helpers.BASE_TX}"})
    second = await post_paid(application, {"X-Payment-Tx": f"base:{helpers.BASE_TX}"})
    third = await post_paid(application, {"X-Payment-Tx": "base:0x" + "A1" * 32})

    assert first.status_code == 200
    assert second.status_code == 402 and second.json()["error"] == "payment_already_used"
    assert third.status_code == 402 and third.json()["error"] == "payment_already_used"
    assert rpc.call_count == 1
    assert paid.calls == 1
    assert len(helpers.charges(paid.db_path)) == 1


async def test_g13b_proof_consumed_by_a_concurrent_request_is_rejected_at_settlement(
    paid: PaidEnv, upstream: respx.MockRouter
) -> None:
    application = paid.build()
    mock_base_rpc(upstream, amount=PAID_UNITS)
    paid.mode = "steal_proof"

    response = await post_paid(application, {"X-Payment-Tx": f"base:{helpers.BASE_TX}"})

    assert response.status_code == 402
    body = response.json()
    assert body["error"] == "payment_already_used"
    assert "value" not in body
    assert paid.calls == 1
    assert len(helpers.charges(paid.db_path)) == 1


@pytest.mark.parametrize(
    "receipt",
    [
        helpers.rpc_null(),
        helpers.base_receipt(amount=PAID_UNITS, status="0x0"),
        helpers.base_receipt(amount=PAID_UNITS, to=helpers.OTHER_WALLET),
        helpers.base_receipt(amount=PAID_UNITS, token=helpers.OTHER_WALLET),
        helpers.base_receipt(amount=PAID_UNITS - 1),
        {"jsonrpc": "2.0", "id": 1, "result": {"status": "0x1", "logs": []}},
        {"jsonrpc": "2.0", "id": 1, "result": {"status": "0x1", "logs": [{"address": helpers.BASE_USDC, "topics": []}]}},
        {"jsonrpc": "2.0", "id": 1, "result": {"status": "0x1", "logs": ["texto", None]}},
        _base_receipt_with_data("0x"),
        _base_receipt_with_data(None),
        _base_receipt_with_data(PAID_UNITS),
        {"jsonrpc": "2.0", "id": 1, "result": {"logs": helpers.base_receipt(amount=PAID_UNITS)["result"]["logs"]}},
    ],
    ids=[
        "inexistente",
        "fallida",
        "otra_billetera",
        "otro_token",
        "importe_menor",
        "sin_logs",
        "log_incompleto",
        "logs_no_objeto",
        "data_vacia",
        "data_ausente",
        "data_no_hex",
        "sin_status",
    ],
)
async def test_g14_unconfirmed_base_payment_returns_402(
    paid: PaidEnv, upstream: respx.MockRouter, receipt: dict[str, Any]
) -> None:
    application = paid.build()
    upstream.post(helpers.BASE_RPC).mock(return_value=httpx.Response(200, json=receipt))

    response = await post_paid(application, {"X-Payment-Tx": f"base:{helpers.BASE_TX}"})

    assert response.status_code == 402
    body = response.json()
    assert body["error"] == "payment_not_confirmed"
    assert body["amount_usdc"] == "0.25"
    assert paid.calls == 0
    assert helpers.charges(paid.db_path) == []


@pytest.mark.parametrize(
    "transaction",
    [
        helpers.rpc_null(),
        helpers.solana_transaction(post=500_000 + PAID_UNITS, err={"InstructionError": [0, "Custom"]}),
        helpers.solana_transaction(post=500_000 + PAID_UNITS - 1),
        helpers.solana_transaction(post=500_000 + PAID_UNITS, owner="9xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"),
        helpers.solana_transaction(post=500_000 + PAID_UNITS, mint="DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"),
        {"jsonrpc": "2.0", "id": 1, "result": {"meta": {"err": None}}},
    ],
    ids=["inexistente", "con_error", "importe_menor", "otro_dueño", "otro_mint", "sin_balances"],
)
async def test_g15_unconfirmed_solana_payment_returns_402(
    paid: PaidEnv, upstream: respx.MockRouter, transaction: dict[str, Any]
) -> None:
    application = paid.build()
    upstream.post(helpers.SOLANA_RPC).mock(return_value=httpx.Response(200, json=transaction))

    response = await post_paid(application, {"X-Payment-Tx": f"solana:{helpers.SOLANA_SIG}"})

    assert response.status_code == 402
    assert response.json()["error"] == "payment_not_confirmed"
    assert paid.calls == 0
    assert helpers.charges(paid.db_path) == []


@pytest.mark.parametrize(
    "proof",
    [
        "base",
        "base:",
        "base:0x123",
        f"base:{'a1' * 32}",
        f"base:0x{'g1' * 32}",
        f"ethereum:{helpers.BASE_TX}",
        f"BASE:{helpers.BASE_TX}",
        f":{helpers.BASE_TX}",
        "solana:abc",
        f"solana:{'0' * 88}",
        f"solana:{helpers.BASE_TX}",
    ],
)
async def test_g16_malformed_proof_returns_402_without_rpc(paid: PaidEnv, upstream: respx.MockRouter, proof: str) -> None:
    application = paid.build()
    base_rpc = mock_base_rpc(upstream, amount=PAID_UNITS)
    solana_rpc = mock_solana_rpc(upstream, post=500_000 + PAID_UNITS)

    response = await post_paid(application, {"X-Payment-Tx": proof})

    assert response.status_code == 402
    assert response.json()["error"] == "invalid_payment_proof"
    assert not base_rpc.called and not solana_rpc.called
    assert paid.calls == 0


@pytest.mark.parametrize(
    "make_outcome",
    [
        lambda: httpx.ConnectTimeout("timeout"),
        lambda: httpx.ReadTimeout("timeout"),
        lambda: httpx.ConnectError("sin red"),
        lambda: httpx.Response(500, text="error"),
        lambda: httpx.Response(200, text="<html>no es json</html>"),
        lambda: httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "error": {"code": -32005, "message": "limit"}}),
        lambda: httpx.Response(200, json=["forma", "inesperada"]),
        lambda: httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "forma-inesperada"}),
    ],
    ids=["connect_timeout", "read_timeout", "sin_red", "http_500", "no_json", "error_rpc", "lista", "result_raro"],
)
@pytest.mark.parametrize("network", ["base", "solana"])
async def test_g17_rpc_failure_returns_503_without_charging(
    paid: PaidEnv, upstream: respx.MockRouter, make_outcome: Callable[[], Any], network: str
) -> None:
    application = paid.build()
    url = helpers.BASE_RPC if network == "base" else helpers.SOLANA_RPC
    proof = helpers.BASE_TX if network == "base" else helpers.SOLANA_SIG
    outcome = make_outcome()
    if isinstance(outcome, Exception):
        upstream.post(url).mock(side_effect=outcome)
    else:
        upstream.post(url).mock(return_value=outcome)

    response = await post_paid(application, {"X-Payment-Tx": f"{network}:{proof}"})

    assert response.status_code == 503
    assert response.json()["error"] == "payment_verification_unavailable"
    assert paid.calls == 0
    assert helpers.charges(paid.db_path) == []


async def test_g18_proof_is_not_consumed_when_endpoint_fails(paid: PaidEnv, upstream: respx.MockRouter) -> None:
    application = paid.build()
    mock_base_rpc(upstream, amount=PAID_UNITS)
    headers = {"X-Payment-Tx": f"base:{helpers.BASE_TX}"}

    paid.mode = "upstream"
    failed = await post_paid(application, headers)
    after_failure = helpers.charges(paid.db_path)
    paid.mode = "ok"
    retried = await post_paid(application, headers)

    assert failed.status_code == 503
    assert after_failure == []
    assert retried.status_code == 200
    assert [c["tx_ref"] for c in helpers.charges(paid.db_path)] == [helpers.BASE_TX]


async def test_g19_api_key_takes_precedence_over_payment_proof(paid: PaidEnv, upstream: respx.MockRouter) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=10)
    rpc = mock_base_rpc(upstream, amount=PAID_UNITS)

    response = await post_paid(
        application,
        {"X-API-Key": helpers.API_KEY, "X-Payment-Tx": f"base:{helpers.BASE_TX}"},
    )

    assert response.status_code == 200
    assert response.json()["method"] == "api_key_credits"
    assert not rpc.called
    assert helpers.credits_of(paid.db_path) == 10 - PAID_CREDITS


# --------------------------------------------------------------------------- rate-limit


async def test_g20_rate_limit_returns_429_per_identity(paid: PaidEnv) -> None:
    application = paid.build(rate_limit_per_minute=3)
    helpers.seed_api_key(paid.db_path, credits=10)

    async with make_client(application) as http:
        allowed = [await http.post(PAID_ROUTE, json={"value": 1}) for _ in range(3)]
        limited = await http.post(PAID_ROUTE, json={"value": 1})
        fake_key = await http.post(PAID_ROUTE, json={"value": 1}, headers={"X-API-Key": "sk_inventada"})
        other_identity = await http.post(PAID_ROUTE, json={"value": 1}, headers={"X-API-Key": helpers.API_KEY})
        free_route = await http.get("/")

    assert [r.status_code for r in allowed] == [402, 402, 402]
    assert limited.status_code == 429
    assert limited.json()["error"] == "rate_limit_exceeded"
    assert int(limited.headers["Retry-After"]) >= 1
    assert fake_key.status_code == 429
    assert other_identity.status_code == 200
    assert free_route.status_code == 200


async def test_g20b_rate_limit_window_expires() -> None:
    limiter = RateLimiter(limit=2, window_seconds=0.05)

    first, second, blocked = limiter.check("a"), limiter.check("a"), limiter.check("a")
    other = limiter.check("b")
    await asyncio.sleep(0.08)
    after_window = limiter.check("a")

    assert first is None and second is None
    assert blocked == 1
    assert other is None
    assert after_window is None


def test_g20c_rate_limiter_forgets_idle_identities(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(RateLimiter, "_PRUNE_THRESHOLD", 3)
    limiter = RateLimiter(limit=5, window_seconds=0.0)

    for index in range(10):
        assert limiter.check(f"ip:{index}") is None

    assert len(limiter._hits) <= 4


async def test_g29_http_client_is_closed_on_shutdown(app: FastAPI) -> None:
    async with app.router.lifespan_context(app):
        assert not app.state.http_client.is_closed

    assert app.state.http_client.is_closed


async def test_g30_free_route_ignores_payment_headers_and_never_charges(
    paid: PaidEnv, upstream: respx.MockRouter
) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=10)
    base_rpc = mock_base_rpc(upstream, amount=PAID_UNITS)
    body = {"value": 5}

    async with make_client(application) as http:
        responses = [
            await http.post(FREE_ROUTE, json=body),
            await http.post(FREE_ROUTE, json=body, headers={"X-API-Key": helpers.API_KEY}),
            await http.post(FREE_ROUTE, json=body, headers={"X-API-Key": "sk_inventada"}),
            await http.post(FREE_ROUTE, json=body, headers={"X-Payment-Tx": f"base:{helpers.BASE_TX}"}),
            await http.post(FREE_ROUTE, json=body, headers={"X-Payment-Tx": "mal-formado"}),
        ]

    assert [r.status_code for r in responses] == [200] * 5
    assert all(r.json() == {"value": 5, "method": "free", "credits": 0} for r in responses)
    assert not base_rpc.called
    assert helpers.credits_of(paid.db_path) == 10
    assert helpers.charges(paid.db_path) == []
    context = paid.contexts[0]
    assert (context.method, context.route, context.price_usdc, context.client, context.tx_ref) == (
        "free",
        FREE_ROUTE,
        Decimal("0"),
        None,
        None,
    )
    billing = context.billing()
    assert (billing.method, billing.amount_usdc, billing.credits_charged) == ("free", Decimal("0"), 0)


async def test_g30b_free_route_is_rate_limited(paid: PaidEnv) -> None:
    application = paid.build(rate_limit_per_minute=2)

    async with make_client(application) as http:
        responses = [await http.post(FREE_ROUTE, json={"value": 1}) for _ in range(3)]

    assert [r.status_code for r in responses] == [200, 200, 429]
    assert paid.calls == 2


@pytest.mark.parametrize(
    ("usdc", "credits"),
    [("0.10", 0), ("0", 1), ("-0.10", 1), ("0.10", -1), ("-1", -1)],
)
def test_g31_inconsistent_route_price_is_rejected(usdc: str, credits: int) -> None:
    with pytest.raises(ValueError):
        RoutePrice(usdc=Decimal(usdc), credits=credits)


def test_g32_secrets_are_masked_and_gemini_model_is_validated(db_path: str) -> None:
    settings = build_settings(
        db_path,
        gemini_api_key="gk_valor_muy_secreto",
        lemon_squeezy_webhook_secret="whsec_valor_muy_secreto",
    )

    for rendered in (repr(settings), str(settings), settings.model_dump_json()):
        assert "gk_valor_muy_secreto" not in rendered
        assert "whsec_valor_muy_secreto" not in rendered
    assert settings.gemini_api_key.get_secret_value() == "gk_valor_muy_secreto"
    for model in ("modelo/../otro", "modelo con espacio", "", "modelo?key=1", "modelo:generateContent"):
        with pytest.raises(ValidationError):
            build_settings(db_path, gemini_model=model)
    assert build_settings(db_path, gemini_model="gemini-2.5-flash_exp.01").gemini_model == "gemini-2.5-flash_exp.01"


# --------------------------------------------------------------------------- liquidación y fallos


async def test_g21_credits_exhausted_during_request_never_go_negative(paid: PaidEnv) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=10)
    paid.mode = "drain"

    response = await post_paid(application, {"X-API-Key": helpers.API_KEY})

    assert response.status_code == 402
    body = response.json()
    assert body["error"] == "insufficient_credits"
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert "value" not in body
    assert paid.calls == 1
    assert helpers.credits_of(paid.db_path) == 0


# --------------------------------------------------------------------------- salud y claves desactivadas


async def test_g34_health_answers_ok_without_headers(app: FastAPI) -> None:
    async with make_client(app) as http:
        response = await http.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "1.16.0"}


async def test_g34b_health_returns_503_when_sqlite_does_not_answer(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_ping(self: Ledger) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(Ledger, "ping", broken_ping, raising=False)

    async with make_client(app) as http:
        response = await http.get("/health")

    assert response.status_code == 503
    assert response.json()["error"] == "database_unavailable"


async def test_g35_deactivated_key_gets_401_keeps_balance_and_is_limited_by_ip(paid: PaidEnv) -> None:
    application = paid.build(rate_limit_per_minute=2)
    helpers.seed_api_key(paid.db_path, credits=10)
    helpers.deactivate_api_key(paid.db_path)

    async with make_client(application) as http:
        responses = [await http.post(PAID_ROUTE, json={"value": 1}, headers={"X-API-Key": helpers.API_KEY}) for _ in range(3)]

    assert [r.status_code for r in responses] == [401, 401, 429]
    assert responses[0].json()["error"] == "invalid_api_key"
    assert paid.calls == 0
    assert helpers.credits_of(paid.db_path) == 10


async def test_g35b_reactivated_key_works_again(paid: PaidEnv) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=10)
    helpers.deactivate_api_key(paid.db_path)
    helpers.activate_api_key(paid.db_path)

    response = await post_paid(application, {"X-API-Key": helpers.API_KEY})

    assert response.status_code == 200
    assert response.json()["credits"] == PAID_CREDITS
    assert helpers.credits_of(paid.db_path) == 10 - PAID_CREDITS


async def test_g36_key_deactivated_during_request_gets_401_and_no_charge(paid: PaidEnv) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=10)
    paid.mode = "deactivate"

    response = await post_paid(application, {"X-API-Key": helpers.API_KEY})

    assert response.status_code == 401
    body = response.json()
    assert body["error"] == "invalid_api_key"
    assert "value" not in body
    assert paid.calls == 1
    assert helpers.credits_of(paid.db_path) == 10


async def test_g37_legacy_api_keys_table_is_migrated_and_keys_keep_working(paid: PaidEnv) -> None:
    helpers.create_legacy_api_keys_table(paid.db_path)
    helpers.seed_api_key(paid.db_path, credits=7)

    paid.build()
    second_boot = paid.build()

    response = await post_paid(second_boot, {"X-API-Key": helpers.API_KEY})

    assert response.status_code == 200
    assert helpers.credits_of(paid.db_path) == 7 - PAID_CREDITS
    with sqlite3.connect(paid.db_path) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(api_keys)")}
    assert "is_active" in columns


@pytest.mark.parametrize(
    ("external_timeout", "expected_timeout"),
    [(5.0, 4.0), (2.0, 2.0)],
)
@pytest.mark.parametrize("network", ["base", "solana"])
async def test_g38_onchain_rpc_timeout_is_capped_at_4_seconds(
    paid: PaidEnv,
    upstream: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    network: str,
    external_timeout: float,
    expected_timeout: float,
) -> None:
    application = paid.build(external_timeout_seconds=external_timeout)
    seen: list[float] = []

    if network == "base":
        original = gateway_module.verify_base_payment

        async def spy_base(*args: Any, **kwargs: Any) -> Any:
            seen.append(kwargs["timeout"])
            return await original(*args, **kwargs)

        monkeypatch.setattr(gateway_module, "verify_base_payment", spy_base)
        mock_base_rpc(upstream, amount=PAID_UNITS)
        proof = f"base:{helpers.BASE_TX}"
    else:
        original_sol = gateway_module.verify_solana_payment

        async def spy_solana(*args: Any, **kwargs: Any) -> Any:
            seen.append(kwargs["timeout"])
            return await original_sol(*args, **kwargs)

        monkeypatch.setattr(gateway_module, "verify_solana_payment", spy_solana)
        mock_solana_rpc(upstream, pre=0, post=PAID_UNITS)
        proof = f"solana:{helpers.SOLANA_SIG}"

    response = await post_paid(application, {"X-Payment-Tx": proof})

    assert response.status_code == 200
    assert seen == [expected_timeout]

    assert len(helpers.charges(paid.db_path)) == 1


async def test_g22_route_without_pricing_fails_closed(paid: PaidEnv) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=10)

    async with make_client(application) as http:
        response = await http.post(UNPRICED_ROUTE, json={"value": 1}, headers={"X-API-Key": helpers.API_KEY})

    assert response.status_code == 500
    assert response.json()["error"] == "pricing_not_configured"
    assert paid.calls == 0
    assert helpers.credits_of(paid.db_path) == 10


@pytest.mark.parametrize("timeout", [5.01, 30.0, 0.0, -1.0])
def test_g23_external_timeout_must_not_exceed_five_seconds(db_path: str, timeout: float) -> None:
    with pytest.raises(ValidationError):
        build_settings(db_path, external_timeout_seconds=timeout)


async def test_g23b_default_http_client_uses_configured_timeout(db_path: str) -> None:
    application = create_app(build_settings(db_path, external_timeout_seconds=2.5))
    try:
        assert application.state.http_client.timeout == httpx.Timeout(2.5)
        assert application.state.http_client.follow_redirects is False
    finally:
        await application.state.http_client.aclose()


async def test_g24_mcp_manifest_lists_one_tool_per_priced_route(client: httpx.AsyncClient) -> None:
    response = await client.get("/mcp/tools")

    assert response.status_code == 200
    body = response.json()
    assert body["server_name"] == "dm-agentic-hub"
    assert sorted(tool["endpoint"] for tool in body["tools"]) == sorted(PRICING)
    for tool in body["tools"]:
        price = PRICING[tool["endpoint"]]
        assert tool["price_usdc"] == str(price.usdc)
        assert tool["credits"] == price.credits
        assert tool["inputSchema"]["type"] == "object"
        assert tool["inputSchema"]["additionalProperties"] is False


async def test_g25_payment_credentials_never_reach_the_logs(
    paid: PaidEnv, upstream: respx.MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=10)
    mock_base_rpc(upstream, amount=PAID_UNITS)
    caplog.set_level(logging.DEBUG)

    await post_paid(application, {"X-API-Key": helpers.API_KEY})
    await post_paid(application, {"X-API-Key": "sk_test_clave_invalida_secreta"})
    await post_paid(application, {"X-Payment-Tx": f"base:{helpers.BASE_TX}"})

    gateway_records = [r for r in caplog.records if r.name.startswith("dm_agentic")]
    assert len(gateway_records) >= 3
    assert helpers.API_KEY not in caplog.text
    assert "sk_test_clave_invalida_secreta" not in caplog.text
    assert helpers.BASE_TX not in caplog.text
    assert any(PAID_ROUTE in r.getMessage() for r in gateway_records)


def test_g26_openapi_file_matches_application(app: FastAPI) -> None:
    stored = json.loads((REPO_ROOT / "openapi.json").read_text(encoding="utf-8"))

    assert stored == app.openapi()


def test_g28_every_versioned_route_is_priced_and_requires_payment(app: FastAPI) -> None:
    def requires_payment(dependant: Any) -> bool:
        return any(
            dependency.call is verify_payment_or_credits or requires_payment(dependency)
            for dependency in dependant.dependencies
        )

    subscriptions = {"/v1/watches", "/v1/watches/{watch_id}", "/v1/spend/summary"}  # solo X-API-Key, specs 19 y 22
    versioned = [
        context for context in iter_route_contexts(app.routes)
        if context.path.startswith("/v1/") and context.path not in subscriptions
    ]

    assert versioned
    assert {context.path for context in versioned} == set(PRICING)
    for context in versioned:
        assert requires_payment(context.original_route.dependant), context.path
        assert context.original_route.path == context.path, "los módulos se montan sin prefijo"


async def test_g27_unhandled_exception_returns_500_without_traceback(paid: PaidEnv) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=10)
    paid.mode = "crash"

    response = await post_paid(application, {"X-API-Key": helpers.API_KEY})

    assert response.status_code == 500
    body = response.json()
    assert body["error"] == "internal_error"
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert "detalle-interno-secreto" not in response.text
    assert "Traceback" not in response.text
    assert helpers.credits_of(paid.db_path) == 10
    assert helpers.charges(paid.db_path) == []


@pytest.mark.parametrize("literal", [b"NaN", b"Infinity", b"-Infinity"])
async def test_g33_non_finite_number_in_body_returns_422_not_500(paid: PaidEnv, literal: bytes) -> None:
    application = paid.build()
    helpers.seed_api_key(paid.db_path, credits=10)

    async with make_client(application) as http:
        response = await http.post(
            PAID_ROUTE,
            content=b'{"value": ' + literal + b"}",
            headers={"X-API-Key": helpers.API_KEY, "Content-Type": "application/json"},
        )

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail[0]["loc"] == ["body", "value"]
    assert response.headers["X-Request-ID"]
    assert paid.calls == 0
    assert helpers.credits_of(paid.db_path) == 10
    assert helpers.charges(paid.db_path) == []

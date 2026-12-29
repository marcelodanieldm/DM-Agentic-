from __future__ import annotations

import ssl
from collections.abc import AsyncIterator, Callable, Iterator
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI

from src.config import Settings
from src.gateway import create_app
from tests import helpers


def build_settings(db_path: str, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "wallet_usdc_base": helpers.BASE_WALLET,
        "wallet_usdc_solana": helpers.SOLANA_WALLET,
        "base_rpc_url": helpers.BASE_RPC,
        "x402_facilitator_url": helpers.FACILITATOR,
        "base_usdc_contract": helpers.BASE_USDC,
        "solana_usdc_mint": helpers.SOLANA_USDC,
        "goplus_base_url": helpers.GOPLUS,
        "gemini_api_key": "",
        "gemini_model": helpers.GEMINI_MODEL,
        "gemini_base_url": helpers.GEMINI,
        "dolarapi_base_url": helpers.DOLARAPI_AR,
        "dolarapi_br_base_url": helpers.DOLARAPI_BR,
        "dolarapi_mx_base_url": helpers.DOLARAPI_MX,
        "frankfurter_base_url": "https://frankfurter.test",
        "binance_spot_base_url": helpers.BINANCE_SPOT,
        "lemon_squeezy_webhook_secret": "",
        "external_timeout_seconds": 5.0,
        "rate_limit_per_minute": 1000,
        "database_path": db_path,
        "watch_scheduler_enabled": False,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def db_path(tmp_path) -> str:
    return str(tmp_path / "gateway_test.db")


@pytest.fixture(scope="session")
def tls_context() -> ssl.SSLContext:
    """Cargar los certificados es lento; se hace una sola vez por sesión."""
    return httpx.create_ssl_context()


@pytest.fixture
async def app_factory(db_path: str, tls_context: ssl.SSLContext) -> AsyncIterator[Callable[..., FastAPI]]:
    created: list[FastAPI] = []

    def factory(**overrides: Any) -> FastAPI:
        settings = build_settings(db_path, **overrides)
        http_client = httpx.AsyncClient(timeout=httpx.Timeout(settings.external_timeout_seconds), verify=tls_context)
        application = create_app(settings, http_client=http_client)
        application.state.fee_payers.set(helpers.FEE_PAYER)
        created.append(application)
        return application

    yield factory
    for application in created:
        await application.state.http_client.aclose()


@pytest.fixture
def app(app_factory: Callable[..., FastAPI]) -> FastAPI:
    return app_factory()


def make_client(application: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="http://testserver")


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with make_client(app) as http:
        yield http


@pytest.fixture
def api_key(app: FastAPI, db_path: str) -> str:
    helpers.seed_api_key(db_path, credits=10)
    return helpers.API_KEY


@pytest.fixture
def upstream() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as router:
        yield router

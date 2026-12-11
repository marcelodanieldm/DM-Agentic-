"""Pruebas de la identidad ERC-8004 (specs/09-erc8004-identity.spec.md)."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from src.config import Settings
from src.gateway import PRICING
from tests.conftest import make_client

PATH = "/.well-known/agent-registration.json"
REGISTRY = "eip155:8453:0x8004A169FB4a3325136EB29fA0ceB6D2e539a432"


async def test_id01_registration_file_shape(client: httpx.AsyncClient) -> None:
    response = await client.get(PATH)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert body["type"] == "https://eips.ethereum.org/EIPS/eip-8004#registration-v1"
    assert body["name"] == "DM Agentic Hub"
    assert body["image"] == "https://agentic.dmglobal.tech/logo.svg"
    assert body["services"] == [
        {"name": "web", "endpoint": "https://agentic.dmglobal.tech/"},
        {"name": "MCP", "endpoint": "https://agentic.dmglobal.tech/mcp", "version": "2025-06-18"},
    ]
    assert body["x402Support"] is True
    assert body["active"] is True
    assert body["supportedTrust"] == ["reputation"]


async def test_id02_registrations_follow_agent_id(app_factory: Callable[..., FastAPI]) -> None:
    async with make_client(app_factory()) as http:
        without = (await http.get(PATH)).json()
    async with make_client(app_factory(erc8004_agent_id=42)) as http:
        with_id = (await http.get(PATH)).json()

    assert without["registrations"] == []
    assert with_id["registrations"] == [{"agentId": 42, "agentRegistry": REGISTRY}]


async def test_id03_urls_ignore_host_header(app_factory: Callable[..., FastAPI]) -> None:
    async with make_client(app_factory(public_base_url="https://agentic.dmglobal.tech")) as http:
        body = (await http.get(PATH, headers={"Host": "evil.example.com"})).json()

    assert all(service["endpoint"].startswith("https://agentic.dmglobal.tech/") for service in body["services"])
    assert "evil" not in str(body)


async def test_id04_description_lists_prices(client: httpx.AsyncClient) -> None:
    description = (await client.get(PATH)).json()["description"]

    for path, price in PRICING.items():
        assert path in description
        if not price.is_free:
            assert f"{price.usdc:f} USDC" in description
    assert "1 credit per call" in description


async def test_id05_logo(client: httpx.AsyncClient) -> None:
    response = await client.get("/logo.svg")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.text.startswith("<svg")


async def test_id06_routes_are_free_and_hidden(client: httpx.AsyncClient) -> None:
    schema = (await client.get("/openapi.json")).json()

    assert PATH not in schema["paths"] and "/logo.svg" not in schema["paths"]
    assert (await client.get(PATH)).status_code == 200


def test_id07_agent_id_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ERC8004_AGENT_ID", "")
    assert Settings(_env_file=None).erc8004_agent_id is None

    for bad in ("-1", "abc"):
        monkeypatch.setenv("ERC8004_AGENT_ID", bad)
        with pytest.raises(ValidationError):
            Settings(_env_file=None)


def test_id08_chain_id_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ERC8004_CHAIN_ID", "")
    assert Settings(_env_file=None).erc8004_chain_id == 8453
    monkeypatch.setenv("ERC8004_CHAIN_ID", "1")
    assert Settings(_env_file=None).erc8004_chain_id == 1


async def test_id09_ethereum_registration(app_factory: Callable[..., FastAPI]) -> None:
    async with make_client(app_factory(erc8004_agent_id=7, erc8004_chain_id=1)) as http:
        body = (await http.get(PATH)).json()

    assert body["registrations"] == [
        {"agentId": 7, "agentRegistry": "eip155:1:0x8004A169FB4a3325136EB29fA0ceB6D2e539a432"}
    ]

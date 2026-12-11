"""Pruebas del puntaje de confianza de agentes (specs/10-agent-trust.spec.md)."""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
import respx
from eth_abi import encode
from eth_utils import function_signature_to_4byte_selector
from fastapi import FastAPI

from src.services.safe_fetch import SafeFetcher, FetchBlocked
from tests import helpers
from tests.conftest import make_client

ROUTE = "/v1/agent-trust"
ETH_RPC = "https://eth-rpc.test"
AGENT_ID = 56903
OWNER = "0xB3C8C4277B49b735549fA188fFAc043e0A95477A"
REGISTRY = "eip155:1:0x8004A169FB4a3325136EB29fA0ceB6D2e539a432"
HOST = "agent.example.com"
URI = f"https://{HOST}/.well-known/agent-registration.json"
MCP_URL = f"https://{HOST}/mcp"
PUBLIC_IP = "93.184.216.34"


def selector(signature: str) -> str:
    return "0x" + function_signature_to_4byte_selector(signature).hex()


def ok(types: list[str], values: list[Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": 1, "result": "0x" + encode(types, values).hex()}


REVERT = {"jsonrpc": "2.0", "id": 1, "error": {"code": 3, "message": "execution reverted"}}


def registration(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "type": "https://eips.ethereum.org/EIPS/eip-8004#registration-v1",
        "name": "Example Agent",
        "description": "Test",
        "services": [{"name": "web", "endpoint": f"https://{HOST}/"}, {"name": "MCP", "endpoint": MCP_URL}],
        "x402Support": True,
        "active": True,
        "registrations": [{"agentId": AGENT_ID, "agentRegistry": REGISTRY}],
    }
    body.update(overrides)
    return body


class Chain:
    """Simula el RPC de Ethereum respondiendo por selector."""

    def __init__(self, *, uri: str = URI, exists: bool = True, clients: int = 25, average: int = 90) -> None:
        self.uri = uri
        self.exists = exists
        self.clients = [f"0x{i:040x}" for i in range(1, clients + 1)]
        self.average = average

    def __call__(self, request: httpx.Request) -> httpx.Response:
        data = json.loads(request.content)["params"][0]["data"]
        sel = data[:10]
        if sel == selector("ownerOf(uint256)"):
            return httpx.Response(200, json=ok(["address"], [OWNER]) if self.exists else REVERT)
        if sel == selector("tokenURI(uint256)"):
            return httpx.Response(200, json=ok(["string"], [self.uri]))
        if sel == selector("getAgentWallet(uint256)"):
            return httpx.Response(200, json=ok(["address"], [OWNER]))
        if sel == selector("getClients(uint256)"):
            return httpx.Response(200, json=ok(["address[]"], [self.clients]))
        if sel == selector("getSummary(uint256,address[],string,string)"):
            return httpx.Response(
                200, json=ok(["uint64", "int128", "uint8"], [len(self.clients), self.average * 100, 2])
            )
        return httpx.Response(200, json=REVERT)


async def fake_resolver(host: str) -> list[str]:
    return {"internal.example.com": ["10.0.0.5"], "loop.example.com": ["127.0.0.1"]}.get(host, [PUBLIC_IP])


@pytest.fixture
def trust_app(app_factory: Callable[..., FastAPI]) -> FastAPI:
    application = app_factory(ethereum_rpc_url=ETH_RPC)
    application.state.dns_resolver = fake_resolver
    return application


@pytest.fixture
async def http(trust_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with make_client(trust_app) as client:
        yield client


def mock_agent_site(upstream: respx.MockRouter, body: Any = None, mcp_status: int = 405) -> None:
    upstream.get(URI).mock(return_value=httpx.Response(200, json=registration() if body is None else body))
    upstream.get(MCP_URL).mock(return_value=httpx.Response(mcp_status))


async def call(http: httpx.AsyncClient, api_key: str, **body: Any) -> httpx.Response:
    payload = {"chain": "ethereum", "agent_id": AGENT_ID, **body}
    return await http.post(ROUTE, json=payload, headers={"X-API-Key": api_key})


async def test_at01_complete_agent_scores_100(
    http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    upstream.post(ETH_RPC).mock(side_effect=Chain())
    mock_agent_site(upstream)

    response = await call(http, api_key)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["score"] == 100
    assert body["verdict"] == "TRUSTED"
    assert body["flags"] == []
    assert body["owner"] == OWNER
    assert body["name"] == "Example Agent"
    assert body["checks"] == {
        "registration_valid": True,
        "back_link": True,
        "domain_verified": True,
        "endpoint_live": True,
        "x402_declared": True,
        "active": True,
    }
    assert body["reputation"] == {"feedback_count": 25, "unique_clients": 25, "average": 90.0}
    assert helpers.credits_of(db_path) == 9


async def test_at02_unknown_agent_is_404_without_charge(
    http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    upstream.post(ETH_RPC).mock(side_effect=Chain(exists=False))

    response = await call(http, api_key)

    assert response.status_code == 404
    assert response.json()["error"] == "not_found"
    assert helpers.credits_of(db_path) == 10


@pytest.mark.parametrize(
    "failure",
    [httpx.ReadTimeout("t"), httpx.Response(500), httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": "busy"}})],
)
async def test_at03_rpc_failure_is_503_without_charge(
    http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str, failure: Any
) -> None:
    route = upstream.post(ETH_RPC)
    route.mock(side_effect=failure) if isinstance(failure, Exception) else route.mock(return_value=failure)

    response = await call(http, api_key)

    assert response.status_code == 503
    assert helpers.credits_of(db_path) == 10


@pytest.mark.parametrize("site", ["unreachable", "invalid"])
async def test_at04_bad_registration(
    http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, site: str
) -> None:
    upstream.post(ETH_RPC).mock(side_effect=Chain(clients=0))
    if site == "unreachable":
        upstream.get(URI).mock(side_effect=httpx.ConnectError("down"))
    else:
        upstream.get(URI).mock(return_value=httpx.Response(200, json={"hello": "world"}))

    body = (await call(http, api_key)).json()

    assert body["score"] == 20
    assert body["verdict"] == "UNTRUSTED"
    for flag in ("registration_invalid", "missing_back_link", "domain_unverified", "endpoint_unreachable", "no_feedback"):
        assert flag in body["flags"]


async def test_at05_data_uri_registration(http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str) -> None:
    encoded = base64.b64encode(json.dumps(registration()).encode()).decode()
    upstream.post(ETH_RPC).mock(side_effect=Chain(uri=f"data:application/json;base64,{encoded}", clients=0))
    upstream.get(URI).mock(return_value=httpx.Response(200, json=registration()))
    upstream.get(MCP_URL).mock(return_value=httpx.Response(200))

    body = (await call(http, api_key)).json()

    assert body["checks"]["registration_valid"] is True
    assert body["checks"]["back_link"] is True
    assert body["checks"]["domain_verified"] is True
    assert body["score"] == 85


@pytest.mark.parametrize(
    "url",
    [
        "http://agent.example.com/x",
        "https://agent.example.com:8443/x",
        "https://user:pw@agent.example.com/x",
        "https://internal.example.com/x",
        "https://loop.example.com/x",
        "https://127.0.0.1/x",
        "https://[::1]/x",
        "ftp://agent.example.com/x",
    ],
)
async def test_at06_safe_fetch_blocks_unsafe_urls(url: str, upstream: respx.MockRouter) -> None:
    async with httpx.AsyncClient() as client:
        fetcher = SafeFetcher(client, fake_resolver, 4.0)
        with pytest.raises(FetchBlocked):
            await fetcher.get(url)


async def test_at06b_safe_fetch_limits(upstream: respx.MockRouter) -> None:
    upstream.get("https://big.example.com/").mock(return_value=httpx.Response(200, content=b"x" * (64 * 1024 + 1)))
    upstream.get("https://redir.example.com/").mock(
        return_value=httpx.Response(302, headers={"Location": "https://internal.example.com/"})
    )
    async with httpx.AsyncClient() as client:
        fetcher = SafeFetcher(client, fake_resolver, 4.0, budget=3)
        with pytest.raises(FetchBlocked):
            await fetcher.get("https://big.example.com/")
        redirected = await fetcher.get("https://redir.example.com/")
        assert redirected.status_code == 302
        await fetcher.get("https://redir.example.com/")
        with pytest.raises(FetchBlocked):
            await fetcher.get("https://redir.example.com/")


async def test_at07_domain_verified_through_well_known(
    http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    other_uri = "https://files.example.org/agent.json"
    upstream.post(ETH_RPC).mock(side_effect=Chain(uri=other_uri, clients=0))
    upstream.get(other_uri).mock(return_value=httpx.Response(200, json=registration()))
    mock_agent_site(upstream)

    body = (await call(http, api_key)).json()

    assert body["checks"]["domain_verified"] is True
    assert upstream.routes[2].called


@pytest.mark.parametrize(
    ("clients", "average", "active", "score", "flag"),
    [
        (3, 90, True, 90, None),
        (5, 90, True, 95, None),
        (20, 90, True, 100, None),
        (20, -10, True, 85, "negative_feedback"),
        (20, 90, False, 40, "inactive"),
    ],
)
async def test_at08_feedback_and_inactive_rules(
    http: httpx.AsyncClient,
    upstream: respx.MockRouter,
    api_key: str,
    clients: int,
    average: int,
    active: bool,
    score: int,
    flag: str | None,
) -> None:
    upstream.post(ETH_RPC).mock(side_effect=Chain(clients=clients, average=average))
    mock_agent_site(upstream, body=registration(active=active))

    body = (await call(http, api_key)).json()

    assert body["score"] == score
    if flag:
        assert flag in body["flags"]


@pytest.mark.parametrize(
    "payload",
    [
        {"chain": "solana", "agent_id": 1},
        {"chain": "ethereum", "agent_id": -1},
        {"chain": "ethereum", "agent_id": 2**63},
        {"chain": "ethereum"},
        {"chain": "ethereum", "agent_id": 1, "extra": True},
    ],
)
async def test_at09_validation_and_payment(http: httpx.AsyncClient, api_key: str, payload: dict[str, Any]) -> None:
    assert (await http.post(ROUTE, json={"chain": "ethereum", "agent_id": 1})).status_code == 402
    assert (await http.post(ROUTE, json=payload, headers={"X-API-Key": api_key})).status_code == 422


async def test_at10_discovery(http: httpx.AsyncClient) -> None:
    tools = {tool["name"]: tool for tool in (await http.get("/mcp/tools")).json()["tools"]}
    tool = tools["check_agent_trust"]
    assert tool["endpoint"] == ROUTE
    assert tool["price_usdc"] == "0.05"
    assert tool["credits"] == 1
    text = (await http.get("/llms.txt")).text
    assert "POST /v1/agent-trust" in text and "check_agent_trust" in text

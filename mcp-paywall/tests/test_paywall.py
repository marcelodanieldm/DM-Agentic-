"""Tests for dm-paywall (specs/15-mcp-paywall-kit.spec.md in the DM Agentic repo)."""

from __future__ import annotations

import json
from decimal import Decimal

import httpx
import pytest

from dm_paywall import PaymentRequired, Paywall, PaywallConfig, PaywallMiddleware, Price
from dm_paywall.__main__ import main as cli
from dm_paywall.x402 import TRANSFER_TOPIC

WALLET = "0x1111111111111111111111111111111111111111"
TX = "0x" + "ab" * 32
BASE_RPC = "https://base-rpc.test"
POLAR = "https://polar.test"


def receipt(amount_units: int, to: str = WALLET, status: str = "0x1") -> dict:
    return {
        "jsonrpc": "2.0", "id": 1,
        "result": {
            "status": status,
            "logs": [{
                "address": "0x833589fCD6eDb6E08f4c7C32D4f71b54bda02913",
                "topics": [TRANSFER_TOPIC, "0x" + "0" * 64, "0x" + to.lower().removeprefix("0x").rjust(64, "0")],
                "data": hex(amount_units),
            }],
        },
    }


class Upstream:
    """httpx mock for the RPC node and Polar."""

    def __init__(self) -> None:
        self.rpc: dict | Exception = receipt(10_000)
        self.polar: tuple[int, dict] = (404, {})
        self.calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url))
        if str(request.url).startswith(BASE_RPC):
            if isinstance(self.rpc, Exception):
                raise self.rpc
            return httpx.Response(200, json=self.rpc)
        if str(request.url).startswith(POLAR):
            return httpx.Response(self.polar[0], json=self.polar[1])
        return httpx.Response(404)


@pytest.fixture
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture
def paywall(tmp_path, upstream: Upstream) -> Paywall:
    config = PaywallConfig(
        db_path=str(tmp_path / "pw.db"), base_wallet=WALLET, base_rpc_url=BASE_RPC,
        polar_organization_id="org", polar_benefit_id="ben", polar_api_base_url=POLAR, polar_credits=50,
        checkout_url="https://buy.test",
    )
    client = httpx.AsyncClient(transport=httpx.MockTransport(upstream.handler))
    return Paywall(config, {"forecast": ("0.01", 1), "report": ("0.10", 5), "ping": ("0", 0)}, http_client=client)


# ----------------------------------------------------------------------------- prices

def test_price_forms() -> None:
    assert Price.of(("0.05", 2)) == Price(Decimal("0.05"), 2)
    assert Price.of("0.031") == Price(Decimal("0.031"), 4)
    assert Price.of(0) == Price(Decimal("0"), 0)
    with pytest.raises(ValueError):
        Price(Decimal("0.1"), 0)
    with pytest.raises(ValueError):
        Price(Decimal("-1"), -1)


# ------------------------------------------------------------------------- core flows

async def test_no_credentials_gives_terms(paywall: Paywall) -> None:
    with pytest.raises(PaymentRequired) as info:
        await paywall.authorize("forecast")
    body = info.value.payload()
    assert body["error"] == "payment_required"
    assert body["amount_usdc"] == "0.01" and body["credits_required"] == 1
    assert body["accepts"][0]["pay_to"] == WALLET and body["checkout_url"] == "https://buy.test"


async def test_free_and_unpriced_tools_pass(paywall: Paywall) -> None:
    assert await paywall.authorize("ping") is None
    assert await paywall.authorize("not_listed") is None


async def test_credits_are_charged_only_on_settle(paywall: Paywall) -> None:
    key = paywall.ledger.issue_key("Acme", 6)
    charge = await paywall.authorize("report", api_key=key)
    assert paywall.ledger.find_key(key).credits == 6
    assert paywall.settle(charge) is None
    assert paywall.ledger.find_key(key).credits == 1
    with pytest.raises(PaymentRequired) as info:
        await paywall.authorize("report", api_key=key)
    assert info.value.error == "insufficient_credits"


async def test_unknown_key_is_rejected(paywall: Paywall) -> None:
    with pytest.raises(PaymentRequired) as info:
        await paywall.authorize("forecast", api_key="pw_nope")
    assert info.value.error == "invalid_api_key"


async def test_x402_payment_once(paywall: Paywall, upstream: Upstream) -> None:
    charge = await paywall.authorize("forecast", payment_tx=f"base:{TX}")
    assert charge.method == "x402"
    assert paywall.settle(charge) is None
    with pytest.raises(PaymentRequired) as info:
        await paywall.authorize("forecast", payment_tx=f"base:{TX}")
    assert info.value.error == "payment_already_used"


async def test_x402_underpaid_and_wrong_wallet(paywall: Paywall, upstream: Upstream) -> None:
    upstream.rpc = receipt(9_999)
    with pytest.raises(PaymentRequired) as info:
        await paywall.authorize("forecast", payment_tx=f"base:{TX}")
    assert info.value.error == "payment_not_confirmed"
    upstream.rpc = receipt(10_000, to="0x2222222222222222222222222222222222222222")
    with pytest.raises(PaymentRequired):
        await paywall.authorize("forecast", payment_tx=f"base:{TX}")


async def test_x402_bad_proof_and_rpc_down(paywall: Paywall, upstream: Upstream) -> None:
    with pytest.raises(PaymentRequired) as info:
        await paywall.authorize("forecast", payment_tx="solana:abc")
    assert info.value.error == "invalid_payment_proof"
    upstream.rpc = httpx.ConnectTimeout("down")
    with pytest.raises(PaymentRequired) as info:
        await paywall.authorize("forecast", payment_tx=f"base:{TX}")
    assert info.value.error == "payment_verification_unavailable" and info.value.retryable


async def test_polar_license_key_is_activated_once(paywall: Paywall, upstream: Upstream) -> None:
    upstream.polar = (200, {"status": "granted", "benefit_id": "ben", "organization_id": "org",
                            "customer": {"email": "buyer@example.com"}})
    key = "POLAR-LICENSE-KEY-0001"
    charge = await paywall.authorize("forecast", api_key=key)
    assert charge.client == "buyer@example.com"
    paywall.settle(charge)
    await paywall.authorize("forecast", api_key=key)
    assert paywall.ledger.find_key(key).credits == 49
    assert sum(POLAR in url for url in upstream.calls) == 1


async def test_call_helper_charges_only_on_success(paywall: Paywall) -> None:
    key = paywall.ledger.issue_key("Acme", 3)

    async def ok(city: str) -> str:
        return f"sun in {city}"

    def boom() -> None:
        raise RuntimeError("fail")

    assert await paywall.call("forecast", ok, "Lima", api_key=key) == "sun in Lima"
    with pytest.raises(RuntimeError):
        await paywall.call("forecast", boom, api_key=key)
    assert paywall.ledger.find_key(key).credits == 2


async def test_usage_report(paywall: Paywall) -> None:
    key = paywall.ledger.issue_key("Acme", 20)
    for tool in ("forecast", "forecast", "report"):
        paywall.settle(await paywall.authorize(tool, api_key=key))
    paywall.settle(await paywall.authorize("forecast", payment_tx=f"base:{TX}"))
    usage = {row.tool: row for row in paywall.usage()}
    assert usage["forecast"].calls == 3 and usage["forecast"].x402_calls == 1
    assert usage["forecast"].usdc == Decimal("0.03")
    assert usage["report"].credits == 5


def test_cli(tmp_path, capsys) -> None:
    db = str(tmp_path / "cli.db")
    assert cli(["--db", db, "keys", "issue", "--client", "Acme", "--credits", "10"]) == 0
    key = capsys.readouterr().out.strip()
    assert key.startswith("pw_")
    assert cli(["--db", db, "keys", "add", "--key", key, "--credits", "5"]) == 0
    assert cli(["--db", db, "usage", "--json"]) == 0
    assert cli(["--db", db, "keys", "disable", "--key", "pw_missing"]) == 1


# ------------------------------------------------------------------------- middleware

def fake_mcp_app(fail: bool = False, sse: bool = False):
    """Minimal Streamable HTTP MCP server: tools/list and tools/call."""

    async def app(scope, receive, send):
        body = b""
        while True:
            message = await receive()
            body += message.get("body", b"")
            if not message.get("more_body"):
                break
        request = json.loads(body)
        if request["method"] == "tools/list":
            result = {"tools": [{"name": "forecast", "description": "Forecast.", "inputSchema": {}},
                                {"name": "ping", "description": "Ping.", "inputSchema": {}}]}
        else:
            result = {"content": [{"type": "text", "text": "ok"}], "isError": fail}
        payload = json.dumps({"jsonrpc": "2.0", "id": request.get("id"), "result": result}).encode()
        if sse:
            payload = b"event: message\ndata: " + payload + b"\n\n"
        ctype = b"text/event-stream" if sse else b"application/json"
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", ctype)]})
        await send({"type": "http.response.body", "body": payload})

    return app


def rpc(method: str, params: dict | None = None, rid: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}


def mw_client(paywall: Paywall, **kwargs) -> httpx.AsyncClient:
    app = PaywallMiddleware(fake_mcp_app(**kwargs), paywall)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_middleware_blocks_unpaid_call(paywall: Paywall) -> None:
    async with mw_client(paywall) as client:
        response = await client.post("/mcp", json=rpc("tools/call", {"name": "forecast", "arguments": {}}))
    error = response.json()["error"]
    assert error["code"] == 402 and error["data"]["error"] == "payment_required"
    assert error["data"]["amount_usdc"] == "0.01"


@pytest.mark.parametrize("sse", [False, True])
async def test_middleware_charges_on_success(paywall: Paywall, sse: bool) -> None:
    key = paywall.ledger.issue_key("Acme", 2)
    async with mw_client(paywall, sse=sse) as client:
        response = await client.post("/mcp", json=rpc("tools/call", {"name": "forecast"}),
                                     headers={"Authorization": f"Bearer {key}"})
    assert response.status_code == 200
    assert "error" not in response.text
    assert paywall.ledger.find_key(key).credits == 1


async def test_middleware_does_not_charge_tool_errors(paywall: Paywall) -> None:
    key = paywall.ledger.issue_key("Acme", 2)
    async with mw_client(paywall, fail=True) as client:
        await client.post("/mcp", json=rpc("tools/call", {"name": "forecast"}), headers={"X-API-Key": key})
    assert paywall.ledger.find_key(key).credits == 2


async def test_middleware_free_tool_and_price_in_list(paywall: Paywall) -> None:
    async with mw_client(paywall) as client:
        free = await client.post("/mcp", json=rpc("tools/call", {"name": "ping"}))
        listed = await client.post("/mcp", json=rpc("tools/list"))
        batch = await client.post("/mcp", json=[rpc("tools/call", {"name": "forecast"})])
    assert free.json()["result"]["isError"] is False
    tools = {t["name"]: t["description"] for t in listed.json()["result"]["tools"]}
    assert tools["forecast"].endswith("Price: 0.01 USDC per call (x402) or 1 credit.")
    assert tools["ping"].endswith("Free.")
    assert batch.json()["error"]["code"] == -32600


async def test_with_official_mcp_sdk(paywall: Paywall) -> None:
    mcpserver = pytest.importorskip("mcp.server.mcpserver")
    server = mcpserver.MCPServer("demo")

    @server.tool()
    def forecast(city: str) -> str:
        """Forecast."""
        return f"sun in {city}"

    inner = server.streamable_http_app(json_response=True, stateless_http=True)
    app = PaywallMiddleware(inner, paywall)
    key = paywall.ledger.issue_key("Acme", 1)
    headers = {"Accept": "application/json, text/event-stream", "X-API-Key": key}
    async with inner.router.lifespan_context(inner):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost:8000") as client:
            init = await client.post("/mcp", headers=headers, json=rpc("initialize", {
                "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}))
            assert init.status_code == 200, init.text
            listed = await client.post("/mcp", headers=headers, json=rpc("tools/list", rid=2))
            called = await client.post("/mcp", headers=headers,
                                       json=rpc("tools/call", {"name": "forecast", "arguments": {"city": "Quito"}}, 3))
            again = await client.post("/mcp", headers=headers,
                                      json=rpc("tools/call", {"name": "forecast", "arguments": {"city": "Quito"}}, 4))
    assert "Price: 0.01 USDC" in listed.text
    assert "sun in Quito" in called.text
    assert paywall.ledger.find_key(key).credits == 0
    assert again.json()["error"]["data"]["error"] == "insufficient_credits"

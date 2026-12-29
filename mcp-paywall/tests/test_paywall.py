"""Tests for dm-paywall (specs/15-mcp-paywall-kit.spec.md in the DM Agentic repo)."""

from __future__ import annotations

import base64
import json
from decimal import Decimal

import httpx
import pytest

from dm_paywall import PaymentRequired, Paywall, PaywallConfig, PaywallMiddleware, Price
from dm_paywall.__main__ import main as cli
from dm_paywall.core import BASE_USDC, SOLANA_USDC
from dm_paywall.x402 import CAIP2, decode, encode

WALLET = "0x1111111111111111111111111111111111111111"
TX = "0x" + "ab" * 32
PAYER = "0x2222222222222222222222222222222222222222"
FEE_PAYER = "CjNFTjvBhbJJd2B5ePPMHRLx1ELZpa8dwQgGL727eKww"
FACILITATOR = "https://facilitator.test"
POLAR = "https://polar.test"


def payment(units: int = 10_000, nonce: str = "a1", **changes) -> dict:
    """Well-formed x402 v2 payment. The signature is a dummy: checking it is the facilitator's job."""
    return {
        "x402Version": 2,
        "accepted": {
            "scheme": "exact", "network": "eip155:8453", "amount": str(units), "asset": BASE_USDC, "payTo": WALLET,
            "maxTimeoutSeconds": 60, "extra": {"name": "USD Coin", "version": "2"}, **changes,
        },
        "payload": {"signature": "0x" + "5e" * 65, "authorization": {
            "from": PAYER, "to": WALLET, "value": str(units), "validAfter": "0", "validBefore": "9999999999",
            "nonce": "0x" + nonce * 32}},
    }


def signed(*args, **kwargs) -> dict[str, str]:
    return {"PAYMENT-SIGNATURE": encode(payment(*args, **kwargs))}


class Upstream:
    """httpx mock for the facilitator and Polar."""

    def __init__(self) -> None:
        self.verify: dict | Exception | httpx.Response = {"isValid": True, "payer": PAYER}
        self.settle: dict | Exception | httpx.Response = {"success": True, "transaction": TX, "payer": PAYER}
        self.supported: dict | Exception | httpx.Response = {"kinds": [
            {"x402Version": 2, "scheme": "exact", "network": CAIP2["solana"], "extra": {"feePayer": FEE_PAYER}}]}
        self.polar: tuple[int, dict] = (404, {})
        self.calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url))
        if str(request.url).startswith(FACILITATOR):
            answer = getattr(self, request.url.path.strip("/"))
            if isinstance(answer, Exception):
                raise answer
            return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)
        if str(request.url).startswith(POLAR):
            return httpx.Response(self.polar[0], json=self.polar[1])
        return httpx.Response(404)


@pytest.fixture
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture
def paywall(tmp_path, upstream: Upstream) -> Paywall:
    config = PaywallConfig(
        db_path=str(tmp_path / "pw.db"), base_wallet=WALLET, facilitator_url=FACILITATOR,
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
    with pytest.raises(ValueError):
        Price(Decimal("0.0000001"), 1)


# ------------------------------------------------------------------------- core flows

async def test_no_credentials_gives_terms(paywall: Paywall) -> None:
    with pytest.raises(PaymentRequired) as info:
        await paywall.authorize("forecast")
    body = info.value.payload()
    assert body["error"] == "payment_required"
    assert body["amount_usdc"] == "0.01" and body["credits_required"] == 1
    assert body["accepts"][0]["payTo"] == WALLET and body["checkout_url"] == "https://buy.test"


async def test_free_and_unpriced_tools_pass(paywall: Paywall) -> None:
    assert await paywall.authorize("ping") is None
    assert await paywall.authorize("not_listed") is None


async def test_credits_are_charged_only_on_settle(paywall: Paywall) -> None:
    key = paywall.ledger.issue_key("Acme", 6)
    charge = await paywall.authorize("report", api_key=key)
    assert paywall.ledger.find_key(key).credits == 6
    assert await paywall.settle(charge) is None
    assert paywall.ledger.find_key(key).credits == 1
    with pytest.raises(PaymentRequired) as info:
        await paywall.authorize("report", api_key=key)
    assert info.value.error == "insufficient_credits"


async def test_unknown_key_is_rejected(paywall: Paywall) -> None:
    with pytest.raises(PaymentRequired) as info:
        await paywall.authorize("forecast", api_key="pw_nope")
    assert info.value.error == "invalid_api_key"


async def test_x402_payment_once(paywall: Paywall, upstream: Upstream) -> None:
    charge = await paywall.authorize("forecast", payment=payment())
    assert charge.method == "x402" and upstream.calls == [f"{FACILITATOR}/verify"]
    assert await paywall.settle(charge) is None
    assert charge.receipt["transaction"] == TX
    for again in (payment(), encode(payment())):
        with pytest.raises(PaymentRequired) as info:
            await paywall.authorize("forecast", payment=again)
        assert info.value.error == "payment_already_used"


async def test_x402_same_transaction_is_not_charged_twice(paywall: Paywall) -> None:
    first = await paywall.authorize("forecast", payment=payment())
    twin = await paywall.authorize("forecast", payment=payment())
    other = await paywall.authorize("forecast", payment=payment(nonce="b2"))
    assert await paywall.settle(first) is None
    assert await paywall.settle(twin) == "payment_already_used"
    assert await paywall.settle(other) == "payment_already_used"  # same TX from the facilitator


async def test_public_transaction_hash_no_longer_pays(paywall: Paywall, upstream: Upstream) -> None:
    with pytest.raises(PaymentRequired) as info:
        await paywall.authorize("forecast", payment_tx=f"base:{TX}")
    assert info.value.error == "payment_method_retired" and upstream.calls == []


def altered(field: str, value: str) -> dict:
    data = payment()
    data["payload"]["authorization"][field] = value
    return data


@pytest.mark.parametrize("bad", [
    "not base64!", encode({}), payment(9_999), payment(network="eip155:1"), payment(payTo=PAYER), payment(asset=PAYER),
    altered("to", PAYER), altered("value", "1"), altered("nonce", "0x1"), {**payment(), "x402Version": 1},
])
async def test_x402_altered_payments_are_rejected_locally(paywall: Paywall, upstream: Upstream, bad) -> None:
    with pytest.raises(PaymentRequired) as info:
        await paywall.authorize("forecast", payment=bad)
    assert info.value.error == "invalid_payment_proof" and upstream.calls == []


async def test_x402_verify_rejection_and_outage(paywall: Paywall, upstream: Upstream) -> None:
    upstream.verify = {"isValid": False, "invalidReason": "insufficient_funds"}
    with pytest.raises(PaymentRequired) as info:
        await paywall.authorize("forecast", payment=payment())
    assert info.value.error == "payment_not_valid"
    for outage in (httpx.ConnectTimeout("down"), httpx.Response(500), httpx.Response(200, text="<html>")):
        upstream.verify = outage
        with pytest.raises(PaymentRequired) as info:
            await paywall.authorize("forecast", payment=payment())
        assert info.value.error == "payment_verification_unavailable" and info.value.retryable


@pytest.mark.parametrize(("answer", "error", "recorded"), [
    ({"success": False, "errorReason": "insufficient_funds"}, "payment_settlement_failed", 0),
    (httpx.ConnectError("down"), "payment_verification_unavailable", 0),
    (httpx.Response(402, json={"error": "no credits"}), "payment_verification_unavailable", 0),
    (httpx.ReadTimeout("slow"), None, 1),
    (httpx.Response(502), None, 1),
    ({"success": False, "errorReason": "settlement_pending"}, None, 1),
])
async def test_x402_settlement_outcomes(paywall: Paywall, upstream: Upstream, answer, error, recorded) -> None:
    charge = await paywall.authorize("forecast", payment=payment())
    upstream.settle = answer
    assert await paywall.settle(charge) == error
    assert sum(row.calls for row in paywall.usage()) == recorded
    assert paywall.ledger.is_payment_used(charge.payment.fingerprint) is bool(recorded)


async def test_solana_needs_the_facilitator_fee_payer(tmp_path, upstream: Upstream) -> None:
    def build(**kwargs) -> Paywall:
        config = PaywallConfig(db_path=str(tmp_path / "s.db"), solana_wallet="So1Wallet", facilitator_url=FACILITATOR)
        for key, value in kwargs.items():
            setattr(config, key, value)
        return Paywall(config, {"forecast": "0.01"},
                       http_client=httpx.AsyncClient(transport=httpx.MockTransport(upstream.handler)))

    wall = build()
    for _ in range(2):
        (option,) = (await wall.terms("forecast"))["accepts"]
        assert option["asset"] == SOLANA_USDC and option["extra"] == {"feePayer": FEE_PAYER}
    assert upstream.calls == [f"{FACILITATOR}/supported"]
    raw = bytes([1]) + bytes(64) + b"message"
    paid = {"x402Version": 2, "accepted": option, "payload": {"transaction": base64.b64encode(raw).decode()}}
    assert await wall.settle(await wall.authorize("forecast", payment=paid)) is None
    raw = bytes([1]) + b"\x01" * 64 + b"message"  # only the empty signature slot changes
    paid["payload"] = {"transaction": base64.b64encode(raw).decode()}
    with pytest.raises(PaymentRequired) as info:
        await wall.authorize("forecast", payment=paid)
    assert info.value.error == "payment_already_used"

    upstream.supported = httpx.ConnectError("down")
    assert (await build().terms("forecast"))["accepts"] == []
    assert (await build(facilitator_url="").terms("forecast"))["accepts"] == []
    with pytest.raises(ValueError):
        build(facilitator_url="http://facilitator.test")


async def test_polar_license_key_is_activated_once(paywall: Paywall, upstream: Upstream) -> None:
    upstream.polar = (200, {"status": "granted", "benefit_id": "ben", "organization_id": "org",
                            "customer": {"email": "buyer@example.com"}})
    key = "POLAR-LICENSE-KEY-0001"
    charge = await paywall.authorize("forecast", api_key=key)
    assert charge.client == "buyer@example.com"
    await paywall.settle(charge)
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
        await paywall.settle(await paywall.authorize(tool, api_key=key))
    await paywall.settle(await paywall.authorize("forecast", payment=payment()))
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
    result = response.json()["result"]
    required, details = (json.loads(block["text"]) for block in result["content"])
    assert result["isError"] is True and result["structuredContent"] == required
    assert required["x402Version"] == 2 and required["resource"]["url"] == "mcp://tool/forecast"
    assert required["accepts"][0]["amount"] == "10000"
    assert details["error"] == "payment_required" and details["amount_usdc"] == "0.01"


@pytest.mark.parametrize("sse", [False, True])
@pytest.mark.parametrize("via_meta", [False, True])
async def test_middleware_x402_payment_and_receipt(paywall: Paywall, sse: bool, via_meta: bool) -> None:
    params = {"name": "forecast", **({"_meta": {"x402/payment": payment()}} if via_meta else {})}
    async with mw_client(paywall, sse=sse) as client:
        response = await client.post("/mcp", json=rpc("tools/call", params), headers={} if via_meta else signed())
        again = await client.post("/mcp", json=rpc("tools/call", params), headers={} if via_meta else signed())
    text = response.text.split("data: ", 1)[1] if sse else response.text
    result = json.loads(text)["result"]
    assert result["content"][0]["text"] == "ok"
    assert result["_meta"]["x402/payment-response"]["transaction"] == TX
    assert decode(response.headers["payment-response"])["transaction"] == TX
    assert again.json()["result"]["structuredContent"]["error"] == "payment_already_used"


async def test_middleware_withholds_result_when_settlement_fails(paywall: Paywall, upstream: Upstream) -> None:
    upstream.settle = {"success": False, "errorReason": "insufficient_funds"}
    async with mw_client(paywall) as client:
        response = await client.post("/mcp", json=rpc("tools/call", {"name": "forecast"}), headers=signed())
        unknown = await client.post("/mcp", json=rpc("tools/call", {"name": "forecast"}), headers={"X-API-Key": "no"})
    assert response.json()["result"]["structuredContent"]["error"] == "payment_settlement_failed"
    assert '"ok"' not in response.text
    assert unknown.json()["error"]["code"] == 402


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
    assert again.json()["result"]["structuredContent"]["error"] == "insufficient_credits"

"""SPEC-00 §7 (M-01 a M-22): servidor MCP en Streamable HTTP, protocolo 2025-06-18."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import httpx
import pytest
import respx

from src.gateway import PRICING
from tests import helpers
from tests.conftest import make_client
from tests.test_oracle_latam import mock_sources

PROTOCOL = "2025-06-18"
MCP = "/mcp"
ORACLE_TOOL = "get_latam_fx_oracle"
FREE_TOOL = "search_china_ready_travel"
PAID_TOOL_ARGS = {"country": "AR"}
ORACLE_PRICE_UNITS = 50_000
OTHER_KEY = "sk_test_ffffffffffffffffffffffffffffffff"
MAX_BODY = 262_144


async def rpc(
    client: httpx.AsyncClient,
    payload: Any,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    body = payload if isinstance(payload, (bytes, str)) else json.dumps(payload)
    return await client.post(MCP, content=body, headers={"Content-Type": "application/json", **(headers or {})})


def call(name: str, arguments: dict[str, Any], *, rpc_id: int = 1) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": rpc_id,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }


def tool_result(response: httpx.Response) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    body = response.json()
    assert "result" in body, body
    return body["result"]


def tool_text(result: dict[str, Any]) -> Any:
    """El detalle de la ruta: el único bloque o, en un 402, el que sigue al PaymentRequired de x402."""
    assert result["content"][-1]["type"] == "text"
    return json.loads(result["content"][-1]["text"])


# M-01
async def test_initialize_accepts_text_and_integer_ids(client: httpx.AsyncClient) -> None:
    init = {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}
    for rpc_id in ("abc", 7):
        response = await rpc(client, {"jsonrpc": "2.0", "id": rpc_id, "method": "initialize", "params": init})
        assert response.status_code == 200
        body = response.json()
        assert body["id"] == rpc_id
        assert body["result"]["protocolVersion"] == PROTOCOL
        assert body["result"]["capabilities"] == {"tools": {"listChanged": False}}
        assert body["result"]["serverInfo"]["title"] == "DM Agentic Hub"
        assert "X-API-Key" in body["result"]["instructions"]
        assert "PAYMENT-SIGNATURE" in body["result"]["instructions"]


# M-02
async def test_initialize_with_other_protocol_version_answers_2025_06_18(client: httpx.AsyncClient) -> None:
    payload = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}}
    body = (await rpc(client, payload)).json()
    assert body["result"]["protocolVersion"] == PROTOCOL


# M-03
async def test_notifications_and_client_responses_return_202_with_empty_body(client: httpx.AsyncClient) -> None:
    for payload in (
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "method": "notifications/unknown-thing"},
        {"jsonrpc": "2.0", "id": 5, "result": {}},
    ):
        response = await rpc(client, payload)
        assert response.status_code == 202
        assert response.content == b""


# M-04
async def test_ping_returns_empty_result(client: httpx.AsyncClient) -> None:
    body = (await rpc(client, {"jsonrpc": "2.0", "id": 3, "method": "ping"})).json()
    assert body == {"jsonrpc": "2.0", "id": 3, "result": {}}


# M-05
async def test_tools_list_matches_manifest_and_has_strict_schemas(client: httpx.AsyncClient) -> None:
    listed = (await rpc(client, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})).json()["result"]["tools"]
    manifest = (await client.get("/mcp/tools")).json()["tools"]
    assert {tool["name"] for tool in listed} == {tool["name"] for tool in manifest}
    for tool in listed:
        assert tool["inputSchema"]["additionalProperties"] is False, tool["name"]
        assert tool["description"].endswith("Free.") or "Price: " in tool["description"], tool["name"]
    paid = next(tool for tool in listed if tool["name"] == ORACLE_TOOL)
    assert paid["description"].endswith("Price: 0.05 USDC per call (x402) or 1 credit.")
    free = next(tool for tool in listed if tool["name"] == FREE_TOOL)
    assert free["description"].endswith("Free.")


# M-06
async def test_paid_tool_with_api_key_charges_exact_credits_and_records_once(
    client: httpx.AsyncClient,
    api_key: str,
    db_path: str,
    upstream: respx.MockRouter,
) -> None:
    mock_sources(upstream)
    before = helpers.credits_of(db_path)
    result = tool_result(
        await rpc(client, call(ORACLE_TOOL, PAID_TOOL_ARGS), headers={"X-API-Key": api_key})
    )
    assert result["isError"] is False
    assert tool_text(result)["country"] == "AR"
    assert helpers.credits_of(db_path) == before - 1
    assert len(helpers.charges(db_path)) == 1


# M-07
async def test_paid_tool_without_payment_returns_402_wallets_and_no_external_call(
    client: httpx.AsyncClient,
    upstream: respx.MockRouter,
) -> None:
    sources = mock_sources(upstream)
    result = tool_result(await rpc(client, call(ORACLE_TOOL, PAID_TOOL_ARGS)))
    assert result["isError"] is True
    payload = tool_text(result)
    assert payload["http_status"] == 402
    assert payload["response"]["accepts"] == [
        helpers.payment_option(network, ORACLE_PRICE_UNITS) for network in ("base", "solana")
    ]
    terms = result["structuredContent"]
    assert json.loads(result["content"][0]["text"]) == terms
    assert terms["x402Version"] == 2 and terms["accepts"] == payload["response"]["accepts"]
    assert terms["resource"]["url"] == f"mcp://tool/{ORACLE_TOOL}"
    assert sources.calls == (0, 0)


# M-08
async def test_upstream_failure_returns_503_and_keeps_credits(
    client: httpx.AsyncClient,
    api_key: str,
    db_path: str,
    upstream: respx.MockRouter,
) -> None:
    upstream.get(f"{helpers.DOLARAPI_AR}/v1/dolares/oficial").mock(side_effect=httpx.ConnectError("down"))
    upstream.get(f"{helpers.DOLARAPI_AR}/v1/dolares/cripto").mock(side_effect=httpx.ConnectError("down"))
    before = helpers.credits_of(db_path)
    result = tool_result(await rpc(client, call(ORACLE_TOOL, PAID_TOOL_ARGS), headers={"X-API-Key": api_key}))
    assert result["isError"] is True
    assert tool_text(result)["http_status"] == 503
    assert helpers.credits_of(db_path) == before
    assert helpers.charges(db_path) == []


# M-09
async def test_invalid_arguments_return_422_and_keep_credits(
    client: httpx.AsyncClient,
    api_key: str,
    db_path: str,
    upstream: respx.MockRouter,
) -> None:
    sources = mock_sources(upstream)
    before = helpers.credits_of(db_path)
    result = tool_result(await rpc(client, call(ORACLE_TOOL, {"country": "ZZ"}), headers={"X-API-Key": api_key}))
    assert result["isError"] is True
    assert tool_text(result)["http_status"] == 422
    assert helpers.credits_of(db_path) == before
    assert sources.calls == (0, 0)


# M-10
async def test_get_tool_sends_arguments_as_query_params(
    client: httpx.AsyncClient,
    api_key: str,
    upstream: respx.MockRouter,
) -> None:
    mock_sources(upstream)
    result = tool_result(await rpc(client, call(ORACLE_TOOL, {}), headers={"X-API-Key": api_key}))
    assert tool_text(result)["country"] == "AR"  # default aplicado por el endpoint GET
    bad = tool_result(await rpc(client, call(ORACLE_TOOL, {"country": 5}), headers={"X-API-Key": api_key}))
    assert tool_text(bad)["http_status"] == 422


# M-11
async def test_free_tool_works_without_any_header(client: httpx.AsyncClient) -> None:
    result = tool_result(await rpc(client, call(FREE_TOOL, {"destination": "Patagonia"})))
    assert result["isError"] is False
    assert tool_text(result)["query"]["destination"] == "Patagonia"


# M-12
async def test_valid_payment_proof_runs_once_then_is_rejected(
    client: httpx.AsyncClient,
    db_path: str,
    upstream: respx.MockRouter,
) -> None:
    mock_sources(upstream)
    helpers.Facilitator(upstream)
    headers = helpers.payment_headers(ORACLE_PRICE_UNITS)
    first = tool_result(await rpc(client, call(ORACLE_TOOL, PAID_TOOL_ARGS), headers=headers))
    assert first["isError"] is False
    assert len(helpers.charges(db_path)) == 1

    second = tool_result(await rpc(client, call(ORACLE_TOOL, PAID_TOOL_ARGS, rpc_id=2), headers=headers))
    assert second["isError"] is True
    assert tool_text(second)["http_status"] == 402
    assert tool_text(second)["response"]["error"] == "payment_already_used"


# X-20
async def test_payment_in_meta_runs_the_tool_and_returns_the_receipt(
    client: httpx.AsyncClient,
    db_path: str,
    upstream: respx.MockRouter,
) -> None:
    mock_sources(upstream)
    helpers.Facilitator(upstream)
    message = call(ORACLE_TOOL, PAID_TOOL_ARGS)
    message["params"]["_meta"] = {"x402/payment": helpers.payment_payload(ORACLE_PRICE_UNITS)}
    result = tool_result(await rpc(client, message))
    assert result["isError"] is False and "structuredContent" not in result
    assert result["_meta"]["x402/payment-response"]["transaction"] == helpers.BASE_TX
    assert [charge["tx_ref"] for charge in helpers.charges(db_path)] == [helpers.BASE_TX]

    message["params"]["_meta"] = {"x402/payment": "texto"}
    assert (await rpc(client, message)).json()["error"]["code"] == -32602


# M-13
async def test_unknown_tool_and_bad_params_return_jsonrpc_errors_and_never_charge(
    client: httpx.AsyncClient,
    api_key: str,
    db_path: str,
) -> None:
    before = helpers.credits_of(db_path)
    cases = [
        call("no_such_tool", {}),
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"arguments": {}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": 5, "arguments": {}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": ORACLE_TOOL, "arguments": []}},
    ]
    for payload in cases:
        response = await rpc(client, payload, headers={"X-API-Key": api_key})
        assert response.status_code == 200
        assert response.json()["error"]["code"] == -32602
    unknown = await rpc(client, {"jsonrpc": "2.0", "id": 9, "method": "resources/list"})
    assert unknown.status_code == 200
    assert unknown.json()["error"]["code"] == -32601
    assert helpers.credits_of(db_path) == before
    assert helpers.charges(db_path) == []


# M-14
async def test_malformed_bodies_return_400_with_correct_codes(client: httpx.AsyncClient) -> None:
    response = await rpc(client, "{not json")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == -32700
    assert response.json()["id"] is None

    for payload in (
        [{"jsonrpc": "2.0", "id": 1, "method": "ping"}],
        {"jsonrpc": "1.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "id": 1, "method": 5},
        {"jsonrpc": "2.0", "id": True, "method": "ping"},
        {"jsonrpc": "2.0", "id": 1.5, "method": "ping"},
        {"jsonrpc": "2.0", "id": None, "method": "ping"},
    ):
        response = await rpc(client, payload)
        assert response.status_code == 400, payload
        assert response.json()["error"]["code"] == -32600, payload
        assert response.json()["id"] is None


async def test_deeply_nested_json_returns_400_not_500(client: httpx.AsyncClient) -> None:
    deep = '{"a":' * 5000 + "1" + "}" * 5000
    response = await rpc(client, deep)
    assert response.status_code == 400


# M-15
async def test_mcp_protocol_version_header_must_be_supported(client: httpx.AsyncClient) -> None:
    response = await rpc(
        client,
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        headers={"MCP-Protocol-Version": "2024-11-05"},
    )
    assert response.status_code == 400
    ok = await rpc(client, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={"MCP-Protocol-Version": PROTOCOL})
    assert ok.status_code == 200


# M-16
async def test_get_and_delete_on_mcp_return_405(client: httpx.AsyncClient) -> None:
    assert (await client.get(MCP)).status_code == 405
    assert (await client.delete(MCP)).status_code == 405


# M-17
async def test_origin_header_must_match_server_origin(client: httpx.AsyncClient) -> None:
    payload = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    foreign = await rpc(client, payload, headers={"Origin": "https://evil.example"})
    assert foreign.status_code == 403
    assert foreign.json()["id"] is None
    assert foreign.json()["error"]["code"] == -32600
    same = await rpc(client, payload, headers={"Origin": "http://testserver"})
    assert same.status_code == 200


# M-18
def _ping_body(pad_chars: int) -> str:
    return json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"pad": "x" * pad_chars}},
        separators=(",", ":"),
    )


async def test_body_size_limit_is_exactly_262144_bytes(client: httpx.AsyncClient) -> None:
    empty = len(_ping_body(0).encode())
    exact = _ping_body(MAX_BODY - empty)
    assert len(exact.encode()) == MAX_BODY
    assert (await rpc(client, exact)).status_code == 200

    too_big = _ping_body(MAX_BODY - empty + 1)
    assert len(too_big.encode()) == MAX_BODY + 1
    response = await rpc(client, too_big)
    assert response.status_code == 413
    assert response.json()["id"] is None


# M-19
async def test_rate_limit_is_per_identity_and_ignores_protocol_methods(
    app_factory,
    db_path: str,
    upstream: respx.MockRouter,
) -> None:
    application = app_factory(rate_limit_per_minute=2)
    helpers.seed_api_key(db_path, credits=10)
    helpers.seed_api_key(db_path, api_key=OTHER_KEY, credits=10, client="other")
    mock_sources(upstream)
    async with make_client(application) as client:
        await rpc(client, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        await rpc(client, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        await rpc(client, {"jsonrpc": "2.0", "id": 3, "method": "tools/list"})

        statuses = []
        for index in range(3):
            result = tool_result(
                await rpc(client, call(ORACLE_TOOL, PAID_TOOL_ARGS, rpc_id=index), headers={"X-API-Key": helpers.API_KEY})
            )
            statuses.append(tool_text(result)["http_status"] if result["isError"] else 200)
        assert statuses == [200, 200, 429]

        other = tool_result(await rpc(client, call(ORACLE_TOOL, PAID_TOOL_ARGS), headers={"X-API-Key": OTHER_KEY}))
        assert other["isError"] is False


# M-20
async def test_api_key_and_payment_proof_never_reach_logs(
    client: httpx.AsyncClient,
    api_key: str,
    db_path: str,
    upstream: respx.MockRouter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    mock_sources(upstream)
    helpers.Facilitator(upstream)
    with caplog.at_level("DEBUG"):
        await rpc(client, call(ORACLE_TOOL, PAID_TOOL_ARGS), headers={"X-API-Key": api_key})
        await rpc(
            client,
            call(ORACLE_TOOL, PAID_TOOL_ARGS, rpc_id=2),
            headers=helpers.payment_headers(ORACLE_PRICE_UNITS),
        )
    assert api_key not in caplog.text
    assert helpers.payment_headers(ORACLE_PRICE_UNITS)["PAYMENT-SIGNATURE"] not in caplog.text


# M-21
async def test_well_known_card_matches_pricing(client: httpx.AsyncClient) -> None:
    card = (await client.get("/.well-known/mcp.json")).json()
    assert card["version"] == "1.19.0"
    assert card["transport"] == "streamable-http"
    assert card["protocol_version"] == PROTOCOL
    assert card["endpoint"].endswith("/mcp")
    assert card["authentication"]["api_key_header"] == "X-API-Key"
    assert card["authentication"]["payment_header"] == "PAYMENT-SIGNATURE"
    assert card["documentation"]["llms_txt"].endswith("/llms.txt")
    by_name = {tool["name"]: tool for tool in card["tools"]}
    assert by_name[ORACLE_TOOL]["price_usdc"] == str(PRICING["/v1/oracle-latam"].usdc)
    assert by_name[ORACLE_TOOL]["credits"] == PRICING["/v1/oracle-latam"].credits
    assert by_name[FREE_TOOL]["price_usdc"] == "0"


# M-22
async def test_mcp_is_hidden_from_openapi_and_documented_in_llms_txt(client: httpx.AsyncClient) -> None:
    schema = (await client.get("/openapi.json")).json()
    assert MCP not in schema["paths"]
    assert "/.well-known/mcp.json" not in schema["paths"]
    llms = (await client.get("/llms.txt")).text
    assert "/mcp" in llms
    assert "/.well-known/mcp.json" in llms


"""Interfaz agéntica: manifiesto REST en `GET /mcp/tools` y servidor MCP en `POST /mcp`.

Cada endpoint monetizado se registra aquí con el JSON Schema de su modelo de entrada.
Precio y créditos salen de `PRICING`, la única tabla de precios del Hub. Las llamadas MCP
no cobran por sí mismas: `tools/call` ejecuta la ruta REST en el mismo proceso y el cobro
ocurre en el gateway.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Final, Literal

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from src.gateway import PRICING, SERVICE_NAME, SERVICE_VERSION, RoutePrice
from src.schemas.audit_llm import AuditLLMRequest
from src.schemas.gateway import McpTool, McpToolsResponse, Network
from src.schemas.mcp import (
    JSONRPC_VERSION,
    MCP_PROTOCOL_VERSION,
    EmptyResult,
    InitializeResult,
    JsonRpcError,
    JsonRpcErrorResponse,
    JsonRpcId,
    JsonRpcResultResponse,
    McpAuthentication,
    McpCardTool,
    McpDocumentation,
    McpResult,
    McpServerCard,
    McpToolDescriptor,
    ServerCapabilities,
    ServerInfo,
    TextContent,
    ToolCallResult,
    ToolsListResult,
)
from src.schemas.agent_ready import AgentReadyRequest
from src.schemas.agent_trust import AgentTrustRequest
from src.schemas.booking_guard import BookingGuardRequest
from src.schemas.kya import KyaRequest
from src.schemas.localize import LocalizeRequest
from src.schemas.spend import SpendCheckRequest
from src.schemas.commerce import CatalogRequest, CatalogSearchQuery
from src.schemas.quality import QualityReportRequest
from src.schemas.latam_verification import BusinessDayQuery, CounterpartyRequest, TaxIdRequest
from src.schemas.oracle_latam import OracleLatamQuery
from src.schemas.pre_trade import PreTradeRequest
from src.schemas.tourism import ChinaAdaptRequest
from src.schemas.travel_bridge import TravelSearchRequest
from src.services.x402_service import decode_header, encode_header

SERVER_NAME = "dm-agentic-hub"
SERVER_DESCRIPTION = (
    "Risk, economic data and travel tools for AI agents. Pay per call in USDC (x402) "
    "or with prepaid credits (X-API-Key)."
)
X402_NETWORKS: tuple[Network, ...] = ("base", "solana")
MAX_BODY_BYTES: Final = 262_144
INTERNAL_BASE_URL: Final = "http://mcp.internal"
INNER_REQUEST_TIMEOUT: Final = httpx.Timeout(5.0)
FORWARDED_HEADERS: Final = ("x-api-key", "payment-signature", "x-payment-tx")
MCP_INSTRUCTIONS: Final = (
    "Authenticate each tools/call with the HTTP header X-API-Key (prepaid credits) or with an x402 v2 payment in "
    "USDC (networks base or solana), sent in _meta[\"x402/payment\"] or in the PAYMENT-SIGNATURE header. Without "
    "credentials, the tool returns isError with the x402 PaymentRequired object in structuredContent."
)


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    endpoint: str
    request_model: type[BaseModel]
    method: Literal["POST", "GET"] = "POST"


TOOL_DEFINITIONS: tuple[ToolDefinition, ...] = (
    ToolDefinition(
        name="scan_pre_trade_risk",
        description=(
            "Scans a Base or Solana token with GoPlus Security and returns a SAFE, CAUTION or REJECT "
            "verdict with the risk flags found."
        ),
        endpoint="/v1/pre-trade",
        request_model=PreTradeRequest,
    ),
    ToolDefinition(
        name="audit_llm_response",
        description=(
            "Audits whether an agent's answer is supported by its source context and free of sensitive data "
            "(emails, cards, private keys, IBANs, tax and ID numbers). Returns approved, faithfulness_score "
            "and the unsupported claims found."
        ),
        endpoint="/v1/audit-llm",
        request_model=AuditLLMRequest,
    ),
    ToolDefinition(
        name="get_latam_fx_oracle",
        description=(
            "Returns the official US dollar rate, the crypto rate, the percentage spread and an arbitrage signal "
            "for Argentina, Brazil or Mexico."
        ),
        endpoint="/v1/oracle-latam",
        request_model=OracleLatamQuery,
        method="GET",
    ),
    ToolDefinition(
        name="adapt_tourism_for_china",
        description=(
            "Adapts a travel experience for the Chinese market: Xiaohongshu title and listing in Simplified "
            "Chinese and a suggested retail price in yuan."
        ),
        endpoint="/v1/tourism/china-adapt",
        request_model=ChinaAdaptRequest,
    ),
    ToolDefinition(
        name="check_agent_trust",
        description=(
            "Checks an ERC-8004 agent on Ethereum or Base: on-chain identity, registration file, back-link, "
            "domain verification, endpoint liveness and on-chain feedback. Returns a 0-100 trust score, a "
            "verdict and the failed checks."
        ),
        endpoint="/v1/agent-trust",
        request_model=AgentTrustRequest,
    ),
    ToolDefinition(
        name="validate_latam_tax_id",
        description=(
            "Validates the format and check digit of a tax id from LatAm, China or India: Argentine CUIT/CUIL, "
            "Brazilian CPF or CNPJ (including alphanumeric CNPJ), Mexican RFC, Colombian NIT, Chinese Unified Social "
            "Credit Code, Indian GSTIN or PAN. Does not query the tax authority."
        ),
        endpoint="/v1/latam/tax-id",
        request_model=TaxIdRequest,
    ),
    ToolDefinition(
        name="check_latam_business_day",
        description=(
            "Says whether a date is a business day in Argentina, Brazil, Mexico, Colombia, China or India (national "
            "holidays, weekends and China's make-up working days) and returns the next business day."
        ),
        endpoint="/v1/latam/business-day",
        request_model=BusinessDayQuery,
        method="GET",
    ),
    ToolDefinition(
        name="check_latam_counterparty",
        description=(
            "One call before paying or invoicing in LatAm, China or India: validates the counterparty's tax id, checks "
            "the business "
            "day and adds the official and crypto dollar rates (AR, BR, MX) or the ECB reference rate (CN, IN), with a "
            "checksum of the result."
        ),
        endpoint="/v1/latam/counterparty",
        request_model=CounterpartyRequest,
    ),
    ToolDefinition(
        name="know_your_agent",
        description=(
            "Before letting an AI agent pay or check out: ALLOW, REVIEW or BLOCK from its ERC-8004 identity, trust "
            "score and on-chain reputation, the amount and your own policy, with the reasons."
        ),
        endpoint="/v1/kya",
        request_model=KyaRequest,
    ),
    ToolDefinition(
        name="check_travel_booking",
        description=(
            "Before your travel agent pays a hotel, flight, tour or transfer: APPROVE, ASK_HUMAN or BLOCK from your "
            "limits, budget, dates, refund terms and allowed sellers, with the reasons and a short approval message "
            "in English, Spanish or Portuguese."
        ),
        endpoint="/v1/travel/booking-guard",
        request_model=BookingGuardRequest,
    ),
    ToolDefinition(
        name="check_spend",
        description=(
            "Before your agent pays anything: APPROVE, ASK_HUMAN or BLOCK from your limits per payment, day, month, "
            "category and team, and your allowed or blocked sellers, with reasons and an approval message. With "
            "X-API-Key the Hub keeps each agent's totals."
        ),
        endpoint="/v1/spend/check",
        request_model=SpendCheckRequest,
    ),
    ToolDefinition(
        name="build_store_catalog",
        description=(
            "Turns a store's products or CSV export (Tiendanube, WooCommerce or your own columns) into schema.org "
            "data, llms.txt and a JSON feed, with what each product is missing. With X-API-Key and publish, hosts "
            "the catalog so agents can search it."
        ),
        endpoint="/v1/commerce/catalog",
        request_model=CatalogRequest,
    ),
    ToolDefinition(
        name="search_store_catalog",
        description=(
            "Searches the products of a store published on DM Agentic Hub: name, price, currency, availability, "
            "product page and buy link. Free to call."
        ),
        endpoint="/v1/commerce/search",
        request_model=CatalogSearchQuery,
        method="GET",
    ),
    ToolDefinition(
        name="agent_quality_report",
        description=(
            "Weekly quality report for a customer service or sales agent: send a week of conversations (your own "
            "format or a Chatwoot export) and the business's knowledge base. Returns resolved, handed-off and sales "
            "counts, answers with invented data, questions the agent could not answer, a 0-100 score, alerts and a "
            "report text ready for WhatsApp or email."
        ),
        endpoint="/v1/quality/report",
        request_model=QualityReportRequest,
    ),
    ToolDefinition(
        name="localize_for_agents",
        description=(
            "Translates up to 20 product, travel or support texts into English, Spanish, Portuguese or Chinese and "
            "checks that numbers, prices, currency codes, URLs, emails and glossary terms did not change."
        ),
        endpoint="/v1/localize",
        request_model=LocalizeRequest,
    ),
    ToolDefinition(
        name="check_agent_ready_site",
        description=(
            "Checks whether a website is ready for AI agents (store, travel business or software docs): robots.txt "
            "rules for AI agents, llms.txt, schema.org data, machine-readable prices, MCP or OpenAPI, sitemap. "
            "Returns a 0-100 score and a fix for each failed check."
        ),
        endpoint="/v1/agent-ready",
        request_model=AgentReadyRequest,
    ),
    ToolDefinition(
        name="search_china_ready_travel",
        description=(
            "Returns a fixed catalog of travel packages with titles in Mandarin, English or Spanish and the "
            "payment methods each accepts, including Alipay and WeChat Pay. Free to call."
        ),
        endpoint="/v1/travel-bridge",
        request_model=TravelSearchRequest,
    ),
)


def _input_schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    schema["additionalProperties"] = False
    return schema


def _price_suffix(price: RoutePrice) -> str:
    if price.is_free:
        return "Free."
    unit = "credit" if price.credits == 1 else "credits"
    return f"Price: {price.usdc:f} USDC per call (x402) or {price.credits} {unit}."


def build_tools() -> list[McpTool]:
    tools: list[McpTool] = []
    for definition in TOOL_DEFINITIONS:
        price = PRICING[definition.endpoint]
        tools.append(
            McpTool(
                name=definition.name,
                description=definition.description,
                input_schema=_input_schema(definition.request_model),
                method=definition.method,
                endpoint=definition.endpoint,
                price_usdc=price.usdc,
                credits=price.credits,
                networks=[] if price.is_free else list(X402_NETWORKS),
            )
        )
    return tools


router = APIRouter(tags=["MCP"])


@router.get("/mcp/tools", response_model=McpToolsResponse, summary="Tool manifest for agents")
async def list_tools() -> McpToolsResponse:
    return McpToolsResponse(server_name=SERVER_NAME, tools=build_tools())


_TOOLS_BY_NAME: Final = {definition.name: definition for definition in TOOL_DEFINITIONS}


def _rpc_result(request_id: JsonRpcId, result: McpResult) -> JSONResponse:
    envelope = JsonRpcResultResponse(id=request_id, result=result)
    return JSONResponse(content=envelope.model_dump(by_alias=True, mode="json"))


def _rpc_error(status: int, code: int, message: str, request_id: JsonRpcId | None = None) -> JSONResponse:
    envelope = JsonRpcErrorResponse(id=request_id, error=JsonRpcError(code=code, message=message))
    return JSONResponse(content=envelope.model_dump(by_alias=True, mode="json"), status_code=status)


def _public_origin(request: Request) -> str:
    scheme = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("host", request.url.netloc)
    return f"{scheme}://{host}"


def _origin_forbidden(request: Request) -> bool:
    origin = request.headers.get("origin")
    if origin is None:
        return False
    return origin.strip().rstrip("/").lower() != _public_origin(request).lower()


async def _read_limited_body(request: Request) -> bytes | None:
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        return None
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_BODY_BYTES:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _initialize_result() -> InitializeResult:
    return InitializeResult(
        protocol_version=MCP_PROTOCOL_VERSION,
        capabilities=ServerCapabilities(),
        server_info=ServerInfo(name=SERVER_NAME, title=SERVICE_NAME, version=SERVICE_VERSION),
        instructions=MCP_INSTRUCTIONS,
    )


def _tool_descriptors() -> list[McpToolDescriptor]:
    return [
        McpToolDescriptor(
            name=definition.name,
            description=f"{definition.description} {_price_suffix(PRICING[definition.endpoint])}",
            input_schema=_input_schema(definition.request_model),
        )
        for definition in TOOL_DEFINITIONS
    ]


def _query_value(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _response_body(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return response.text


async def _call_tool(
    request: Request, definition: ToolDefinition, arguments: dict[str, Any], payment: dict[str, Any] | None = None
) -> ToolCallResult:
    headers = {name: request.headers[name] for name in FORWARDED_HEADERS if name in request.headers}
    if payment is not None:
        headers["payment-signature"] = encode_header(payment)
    client_host = request.client.host if request.client else "unknown"
    transport = httpx.ASGITransport(app=request.app, client=(client_host, 0))
    async with httpx.AsyncClient(
        transport=transport, base_url=INTERNAL_BASE_URL, timeout=INNER_REQUEST_TIMEOUT
    ) as client:
        if definition.method == "GET":
            query = {key: _query_value(value) for key, value in arguments.items()}
            response = await client.get(definition.endpoint, params=query, headers=headers)
        else:
            response = await client.post(definition.endpoint, json=arguments, headers=headers)

    if 200 <= response.status_code < 300:
        receipt = response.headers.get("payment-response")
        return ToolCallResult(
            content=[TextContent(text=response.text)],
            is_error=False,
            meta={"x402/payment-response": decode_header(receipt)} if receipt else None,
        )
    text = json.dumps(
        {"http_status": response.status_code, "response": _response_body(response)},
        ensure_ascii=False,
    )
    required = response.headers.get("payment-required")
    if required is None:
        return ToolCallResult(content=[TextContent(text=text)], is_error=True)
    # Transporte MCP de x402 v2: el primer bloque es el mismo objeto que structuredContent; el segundo, el detalle.
    terms = decode_header(required)
    terms["resource"]["url"] = f"mcp://tool/{definition.name}"
    return ToolCallResult(
        content=[TextContent(text=json.dumps(terms)), TextContent(text=text)], is_error=True, structured_content=terms
    )


async def _tools_call(request: Request, request_id: JsonRpcId, params: Any) -> Response:
    if not isinstance(params, dict):
        return _rpc_error(200, -32602, "params must be an object.", request_id)
    name = params.get("name")
    if not isinstance(name, str):
        return _rpc_error(200, -32602, "name must be a string.", request_id)
    definition = _TOOLS_BY_NAME.get(name)
    if definition is None:
        return _rpc_error(200, -32602, f"Unknown tool: {name}.", request_id)
    arguments = params.get("arguments", {})
    if not isinstance(arguments, dict):
        return _rpc_error(200, -32602, "arguments must be an object.", request_id)
    meta = params.get("_meta")
    payment = meta.get("x402/payment") if isinstance(meta, dict) else None
    if payment is not None and not isinstance(payment, dict):
        return _rpc_error(200, -32602, "_meta[\"x402/payment\"] must be an object.", request_id)
    return _rpc_result(request_id, await _call_tool(request, definition, arguments, payment))


async def _dispatch(request: Request, method: str, request_id: JsonRpcId, params: Any) -> Response:
    if method == "initialize":
        return _rpc_result(request_id, _initialize_result())
    if method == "ping":
        return _rpc_result(request_id, EmptyResult())
    if method == "tools/list":
        return _rpc_result(request_id, ToolsListResult(tools=_tool_descriptors()))
    if method == "tools/call":
        return await _tools_call(request, request_id, params)
    return _rpc_error(200, -32601, f"Method not supported: {method}.", request_id)


@router.post("/mcp", include_in_schema=False)
async def handle_mcp(request: Request) -> Response:
    if _origin_forbidden(request):
        return _rpc_error(403, -32600, "Origin not allowed.")
    protocol_version = request.headers.get("mcp-protocol-version")
    if protocol_version is not None and protocol_version != MCP_PROTOCOL_VERSION:
        return _rpc_error(400, -32600, f"Unsupported protocol version: {protocol_version}.")
    body = await _read_limited_body(request)
    if body is None:
        return _rpc_error(413, -32600, f"The body exceeds {MAX_BODY_BYTES} bytes.")
    try:
        message = json.loads(body)
    except (ValueError, RecursionError):
        return _rpc_error(400, -32700, "The body is not valid JSON.")
    if not isinstance(message, dict) or message.get("jsonrpc") != JSONRPC_VERSION:
        return _rpc_error(400, -32600, "A single JSON-RPC 2.0 message is required.")
    if "method" not in message:
        if "result" in message or "error" in message:
            return Response(status_code=202)
        return _rpc_error(400, -32600, "Missing method.")
    method = message["method"]
    if not isinstance(method, str):
        return _rpc_error(400, -32600, "method must be a string.")
    if "id" not in message:
        return Response(status_code=202)
    request_id = message["id"]
    if isinstance(request_id, bool) or not isinstance(request_id, (str, int)):
        return _rpc_error(400, -32600, "id must be a string or an integer.")
    return await _dispatch(request, method, request_id, message.get("params", {}))


@router.api_route("/mcp", methods=["GET", "DELETE"], include_in_schema=False)
async def mcp_method_not_allowed() -> Response:
    return Response(status_code=405, headers={"Allow": "POST"})


@router.get(
    "/.well-known/mcp.json",
    response_model=McpServerCard,
    include_in_schema=False,
)
async def server_card(request: Request) -> McpServerCard:
    origin = _public_origin(request)
    return McpServerCard(
        name=SERVER_NAME,
        title=SERVICE_NAME,
        version=SERVICE_VERSION,
        description=SERVER_DESCRIPTION,
        protocol_version=MCP_PROTOCOL_VERSION,
        endpoint=f"{origin}/mcp",
        authentication=McpAuthentication(networks=list(X402_NETWORKS)),
        tools=[
            McpCardTool(
                name=tool.name,
                description=tool.description,
                price_usdc=tool.price_usdc,
                credits=tool.credits,
            )
            for tool in build_tools()
        ],
        documentation=McpDocumentation(
            llms_txt=f"{origin}/llms.txt",
            openapi=f"{origin}/openapi.json",
            tools_manifest=f"{origin}/mcp/tools",
        ),
    )

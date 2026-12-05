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
from src.schemas.oracle_latam import OracleLatamQuery
from src.schemas.pre_trade import PreTradeRequest
from src.schemas.tourism import ChinaAdaptRequest
from src.schemas.travel_bridge import TravelSearchRequest

SERVER_NAME = "dm-agentic-hub"
SERVER_DESCRIPTION = (
    "Herramientas de riesgo, datos económicos y turismo para agentes IA. Pago por llamada en USDC (x402) "
    "o con créditos prepagos (X-API-Key)."
)
X402_NETWORKS: tuple[Network, ...] = ("base", "solana")
MAX_BODY_BYTES: Final = 262_144
INTERNAL_BASE_URL: Final = "http://mcp.internal"
INNER_REQUEST_TIMEOUT: Final = httpx.Timeout(5.0)
FORWARDED_HEADERS: Final = ("x-api-key", "x-payment-tx")
MCP_INSTRUCTIONS: Final = (
    "Autentique cada tools/call con el header HTTP X-API-Key (créditos prepagos) o con "
    "X-Payment-Tx: <network>:<tx_ref> (pago x402 en USDC; redes base o solana). Sin credenciales, "
    "la herramienta responde isError con http_status 402 y las instrucciones de pago."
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
            "Escanea un token de Base o Solana con GoPlus Security y devuelve un veredicto "
            "SAFE, CAUTION o REJECT con las banderas de riesgo detectadas."
        ),
        endpoint="/v1/pre-trade",
        request_model=PreTradeRequest,
    ),
    ToolDefinition(
        name="audit_llm_response",
        description=(
            "Audita si la respuesta de un agente está respaldada por su contexto fuente y libre de datos "
            "sensibles (emails, tarjetas, claves privadas, documentos fiscales). Devuelve approved, "
            "faithfulness_score y las invenciones detectadas."
        ),
        endpoint="/v1/audit-llm",
        request_model=AuditLLMRequest,
    ),
    ToolDefinition(
        name="get_latam_fx_oracle",
        description=(
            "Devuelve la tasa oficial del dólar, la tasa cripto, la brecha porcentual y una señal de arbitraje "
            "para Argentina, Brasil o México."
        ),
        endpoint="/v1/oracle-latam",
        request_model=OracleLatamQuery,
        method="GET",
    ),
    ToolDefinition(
        name="adapt_tourism_for_china",
        description=(
            "Adapta una experiencia turística al mercado chino: título y ficha para Xiaohongshu en chino "
            "simplificado y precio de venta sugerido en yuanes."
        ),
        endpoint="/v1/tourism/china-adapt",
        request_model=ChinaAdaptRequest,
    ),
    ToolDefinition(
        name="search_china_ready_travel",
        description=(
            "Devuelve un catálogo fijo de paquetes turísticos con título en mandarín o español y medios de pago "
            "Alipay y WeChat Pay. Consulta gratuita."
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
        return "Gratis."
    return f"Precio: {price.usdc:f} USDC por llamada (x402) o {price.credits} créditos."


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


@router.get("/mcp/tools", response_model=McpToolsResponse, summary="Manifiesto de herramientas para agentes")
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


async def _call_tool(request: Request, definition: ToolDefinition, arguments: dict[str, Any]) -> ToolCallResult:
    headers = {name: request.headers[name] for name in FORWARDED_HEADERS if name in request.headers}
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
        return ToolCallResult(content=[TextContent(text=response.text)], is_error=False)
    text = json.dumps(
        {"http_status": response.status_code, "response": _response_body(response)},
        ensure_ascii=False,
    )
    return ToolCallResult(content=[TextContent(text=text)], is_error=True)


async def _tools_call(request: Request, request_id: JsonRpcId, params: Any) -> Response:
    if not isinstance(params, dict):
        return _rpc_error(200, -32602, "params debe ser un objeto.", request_id)
    name = params.get("name")
    if not isinstance(name, str):
        return _rpc_error(200, -32602, "name debe ser texto.", request_id)
    definition = _TOOLS_BY_NAME.get(name)
    if definition is None:
        return _rpc_error(200, -32602, f"Herramienta desconocida: {name}.", request_id)
    arguments = params.get("arguments", {})
    if not isinstance(arguments, dict):
        return _rpc_error(200, -32602, "arguments debe ser un objeto.", request_id)
    return _rpc_result(request_id, await _call_tool(request, definition, arguments))


async def _dispatch(request: Request, method: str, request_id: JsonRpcId, params: Any) -> Response:
    if method == "initialize":
        return _rpc_result(request_id, _initialize_result())
    if method == "ping":
        return _rpc_result(request_id, EmptyResult())
    if method == "tools/list":
        return _rpc_result(request_id, ToolsListResult(tools=_tool_descriptors()))
    if method == "tools/call":
        return await _tools_call(request, request_id, params)
    return _rpc_error(200, -32601, f"Método no soportado: {method}.", request_id)


@router.post("/mcp", include_in_schema=False)
async def handle_mcp(request: Request) -> Response:
    if _origin_forbidden(request):
        return _rpc_error(403, -32600, "Origin no permitido.")
    protocol_version = request.headers.get("mcp-protocol-version")
    if protocol_version is not None and protocol_version != MCP_PROTOCOL_VERSION:
        return _rpc_error(400, -32600, f"Versión de protocolo no soportada: {protocol_version}.")
    body = await _read_limited_body(request)
    if body is None:
        return _rpc_error(413, -32600, f"El cuerpo supera {MAX_BODY_BYTES} bytes.")
    try:
        message = json.loads(body)
    except (ValueError, RecursionError):
        return _rpc_error(400, -32700, "El cuerpo no es JSON válido.")
    if not isinstance(message, dict) or message.get("jsonrpc") != JSONRPC_VERSION:
        return _rpc_error(400, -32600, "Se requiere un único mensaje JSON-RPC 2.0.")
    if "method" not in message:
        if "result" in message or "error" in message:
            return Response(status_code=202)
        return _rpc_error(400, -32600, "Falta method.")
    method = message["method"]
    if not isinstance(method, str):
        return _rpc_error(400, -32600, "method debe ser texto.")
    if "id" not in message:
        return Response(status_code=202)
    request_id = message["id"]
    if isinstance(request_id, bool) or not isinstance(request_id, (str, int)):
        return _rpc_error(400, -32600, "id debe ser texto o entero.")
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

"""Interfaz agéntica: manifiesto de herramientas MCP en `GET /mcp/tools`.

Cada endpoint monetizado se registra aquí con el JSON Schema de su modelo de entrada.
Precio y créditos salen de `PRICING`, la única tabla de precios del Hub.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from src.gateway import PRICING
from src.schemas.audit_llm import AuditLLMRequest
from src.schemas.gateway import McpTool, McpToolsResponse, Network
from src.schemas.oracle_latam import OracleLatamQuery
from src.schemas.pre_trade import PreTradeRequest
from src.schemas.tourism import ChinaAdaptRequest
from src.schemas.travel_bridge import TravelSearchRequest

SERVER_NAME = "dm-agentic-hub"
X402_NETWORKS: tuple[Network, ...] = ("base", "solana")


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


def build_tools() -> list[McpTool]:
    tools: list[McpTool] = []
    for definition in TOOL_DEFINITIONS:
        price = PRICING[definition.endpoint]
        tools.append(
            McpTool(
                name=definition.name,
                description=definition.description,
                input_schema=definition.request_model.model_json_schema(),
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

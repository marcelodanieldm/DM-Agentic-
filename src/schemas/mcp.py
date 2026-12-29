"""Modelos del servidor MCP (specs/00-core-gateway.spec.md, sección 7)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer

from src.schemas.gateway import Network

MCP_PROTOCOL_VERSION: Final = "2025-06-18"
JSONRPC_VERSION: Final = "2.0"

JsonRpcId = str | int


class JsonRpcError(BaseModel):
    code: int
    message: str


class JsonRpcErrorResponse(BaseModel):
    jsonrpc: Literal["2.0"] = JSONRPC_VERSION
    id: JsonRpcId | None
    error: JsonRpcError


class ToolsCapability(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    list_changed: bool = Field(default=False, alias="listChanged")


class ServerCapabilities(BaseModel):
    tools: ToolsCapability = Field(default_factory=ToolsCapability)


class ServerInfo(BaseModel):
    name: str
    title: str
    version: str


class InitializeResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    protocol_version: str = Field(alias="protocolVersion")
    capabilities: ServerCapabilities
    server_info: ServerInfo = Field(alias="serverInfo")
    instructions: str


class McpToolDescriptor(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str
    description: str
    input_schema: dict[str, Any] = Field(alias="inputSchema")


class ToolsListResult(BaseModel):
    tools: list[McpToolDescriptor]


class TextContent(BaseModel):
    type: Literal["text"] = "text"
    text: str


class ToolCallResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    content: list[TextContent]
    is_error: bool = Field(alias="isError")
    structured_content: dict[str, Any] | None = Field(default=None, alias="structuredContent")
    meta: dict[str, Any] | None = Field(default=None, alias="_meta")

    @model_serializer(mode="wrap")
    def _omit_absent(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data = handler(self)
        return {k: v for k, v in data.items() if v is not None}


class EmptyResult(BaseModel):
    pass


McpResult = InitializeResult | ToolsListResult | ToolCallResult | EmptyResult


class JsonRpcResultResponse(BaseModel):
    jsonrpc: Literal["2.0"] = JSONRPC_VERSION
    id: JsonRpcId
    result: McpResult


class McpAuthentication(BaseModel):
    api_key_header: Literal["X-API-Key"] = "X-API-Key"
    payment_header: Literal["PAYMENT-SIGNATURE"] = "PAYMENT-SIGNATURE"
    payment_header_format: Literal["base64(PaymentPayload)"] = "base64(PaymentPayload)"
    payment_meta: Literal["x402/payment"] = "x402/payment"
    networks: list[Network]


class McpCardTool(BaseModel):
    name: str
    description: str
    price_usdc: Decimal
    credits: int


class McpDocumentation(BaseModel):
    llms_txt: str
    openapi: str
    tools_manifest: str


class McpServerCard(BaseModel):
    name: str
    title: str
    version: str
    description: str
    protocol_version: str
    transport: Literal["streamable-http"] = "streamable-http"
    endpoint: str
    authentication: McpAuthentication
    tools: list[McpCardTool]
    documentation: McpDocumentation

"""Contratos de datos del Core Gateway (specs/00-core-gateway.spec.md)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Network = Literal["base", "solana"]
PaymentMethod = Literal["api_key_credits", "x402_usdc", "free", "acp_escrow"]


class BillingInfo(BaseModel):
    method: PaymentMethod
    amount_usdc: Decimal
    credits_charged: int


class PaymentContext(BaseModel):
    """Cobro autorizado para la petición en curso. Se liquida solo si el endpoint responde 2xx."""

    model_config = ConfigDict(frozen=True)

    request_id: str
    method: PaymentMethod
    route: str
    price_usdc: Decimal
    credits: int
    client: str | None = None
    network: Network | None = None
    tx_ref: str | None = None

    def billing(self) -> BillingInfo:
        if self.method == "api_key_credits":
            return BillingInfo(method=self.method, amount_usdc=Decimal("0"), credits_charged=self.credits)
        if self.method == "x402_usdc":
            return BillingInfo(method=self.method, amount_usdc=self.price_usdc, credits_charged=0)
        return BillingInfo(method=self.method, amount_usdc=Decimal("0"), credits_charged=0)


class ErrorResponse(BaseModel):
    error: str
    message: str
    request_id: str


class PaymentOption(BaseModel):
    network: Network
    asset: Literal["USDC"] = "USDC"
    asset_address: str
    pay_to: str
    amount_usdc: Decimal


class PaymentRequiredResponse(ErrorResponse):
    protocol: Literal["x402"] = "x402"
    currency: Literal["USDC"] = "USDC"
    amount_usdc: Decimal
    credits_required: int
    accepts: list[PaymentOption]
    payment_header: Literal["X-Payment-Tx"] = "X-Payment-Tx"
    payment_header_format: Literal["<network>:<tx_ref>"] = "<network>:<tx_ref>"
    api_key_header: Literal["X-API-Key"] = "X-API-Key"
    checkout_url: str | None = None


class EndpointPrice(BaseModel):
    path: str
    price_usdc: Decimal
    credits: int


class HealthResponse(BaseModel):
    status: Literal["online"] = "online"
    service: str
    version: str
    timestamp: datetime
    endpoints: list[EndpointPrice]
    mcp_manifest: str
    llms_txt: str


class LivenessResponse(BaseModel):
    status: Literal["ok"] = "ok"
    version: str


class McpTool(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str
    description: str
    input_schema: dict[str, Any] = Field(alias="inputSchema")
    method: Literal["POST", "GET"]
    endpoint: str
    price_usdc: Decimal
    credits: int
    networks: list[Network]


class McpToolsResponse(BaseModel):
    server_name: str
    tools: list[McpTool]

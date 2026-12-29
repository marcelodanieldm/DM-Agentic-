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


class PaymentRequirements(BaseModel):
    """One x402 v2 payment option (scheme `exact`)."""

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    scheme: Literal["exact"] = "exact"
    network: str
    amount: str
    asset: str
    pay_to: str = Field(alias="payTo")
    max_timeout_seconds: int = Field(alias="maxTimeoutSeconds")
    extra: dict[str, Any]


class ResourceInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    url: str
    description: str
    mime_type: Literal["application/json"] = Field(default="application/json", alias="mimeType")


class PaymentRequiredResponse(ErrorResponse):
    """x402 v2 `PaymentRequired` plus the credits option. Same terms as the `PAYMENT-REQUIRED` header."""

    model_config = ConfigDict(populate_by_name=True)

    protocol: Literal["x402"] = "x402"
    x402_version: Literal[2] = Field(default=2, alias="x402Version")
    resource: ResourceInfo
    currency: Literal["USDC"] = "USDC"
    amount_usdc: Decimal
    credits_required: int
    accepts: list[PaymentRequirements]
    payment_header: Literal["PAYMENT-SIGNATURE"] = "PAYMENT-SIGNATURE"
    payment_header_format: Literal["base64(PaymentPayload)"] = "base64(PaymentPayload)"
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

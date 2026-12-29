"""Módulo 01 — Escáner Pre-Trade (specs/01-pre-trade-scanner.spec.md).

Router sin lógica de cobro: el precio y la liquidación viven en el Core Gateway.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from src.gateway import verify_payment_or_credits
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.schemas.pre_trade import PreTradeRequest, PreTradeResponse
from src.services.pre_trade_service import scan_token

ROUTE = "/v1/pre-trade"

router = APIRouter(tags=["Services"])


@router.post(
    ROUTE,
    response_model=PreTradeResponse,
    summary="Pre-trade token risk scanner (Base and Solana)",
    description=(
        "Queries GoPlus Security and returns a deterministic SAFE, CAUTION or REJECT verdict. "
        "Costs 0.10 USDC via x402 (`PAYMENT-SIGNATURE`) or 2 credits (`X-API-Key`). "
        "You are charged only when the response is 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Unknown API key."},
        402: {"model": PaymentRequiredResponse, "description": "Payment missing or invalid, or not enough credits."},
        404: {"model": ErrorResponse, "description": "GoPlus has no data for the token. Not charged."},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
        503: {"model": ErrorResponse, "description": "GoPlus or the RPC node did not respond. Not charged."},
    },
)
async def pre_trade(
    payload: PreTradeRequest,
    request: Request,
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> PreTradeResponse:
    settings = request.app.state.settings
    assessment = await scan_token(
        request.app.state.http_client,
        base_url=settings.goplus_base_url,
        timeout=settings.external_timeout_seconds,
        network=payload.network,
        token_address=payload.token_address,
    )
    return PreTradeResponse(
        request_id=payment.request_id,
        network=payload.network,
        token_address=payload.token_address,
        token_name=assessment.token_name,
        token_symbol=assessment.token_symbol,
        holder_count=assessment.holder_count,
        total_supply=assessment.total_supply,
        buy_tax_pct=assessment.buy_tax_pct,
        sell_tax_pct=assessment.sell_tax_pct,
        transfer_fee_pct=assessment.transfer_fee_pct,
        trusted=assessment.trusted,
        verdict=assessment.verdict,
        flags=assessment.flags,
        scanned_at=datetime.now(timezone.utc),
        billing=payment.billing(),
    )

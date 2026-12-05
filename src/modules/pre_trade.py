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

router = APIRouter(tags=["Verticales"])


@router.post(
    ROUTE,
    response_model=PreTradeResponse,
    summary="Escáner Pre-Trade de tokens (Base y Solana)",
    description=(
        "Consulta GoPlus Security y devuelve un veredicto determinista SAFE, CAUTION o REJECT. "
        "Cuesta 0.10 USDC vía x402 (`X-Payment-Tx`) o 2 créditos (`X-API-Key`). "
        "Solo se cobra si la respuesta es 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "API key desconocida."},
        402: {"model": PaymentRequiredResponse, "description": "Falta el pago, es inválido o no hay créditos."},
        404: {"model": ErrorResponse, "description": "GoPlus no tiene datos del token. No se cobra."},
        429: {"model": ErrorResponse, "description": "Límite de peticiones excedido."},
        503: {"model": ErrorResponse, "description": "GoPlus o el nodo RPC no respondieron. No se cobra."},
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

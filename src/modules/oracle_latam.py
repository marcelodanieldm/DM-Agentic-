"""Módulo 03 — Oráculo LatAm (specs/03-module-oracle-latam.spec.md).

Router sin lógica de cobro: el precio y la liquidación viven en el Core Gateway.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from src.gateway import verify_payment_or_credits
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.schemas.oracle_latam import OracleLatamQuery, OracleLatamResponse
from src.services.oracle_latam_service import fetch_quote

ROUTE = "/v1/oracle-latam"

router = APIRouter(tags=["Services"])


@router.get(
    ROUTE,
    response_model=OracleLatamResponse,
    summary="FX oracle for Argentina, Brazil and Mexico",
    description=(
        "Returns the official rate, the crypto rate, the percentage spread and an arbitrage signal. "
        "Data is cached for 60 seconds. "
        "Costs 0.05 USDC via x402 (`PAYMENT-SIGNATURE`) or 1 credit (`X-API-Key`). "
        "You are charged only when the response is 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Unknown API key."},
        402: {"model": PaymentRequiredResponse, "description": "Payment missing or invalid, or not enough credits."},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
        503: {"model": ErrorResponse, "description": "An FX source or the RPC node did not respond. Not charged."},
    },
)
async def oracle_latam(
    query: Annotated[OracleLatamQuery, Query()],
    request: Request,
    _payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> OracleLatamResponse:
    state = request.app.state
    return await state.oracle_cache.get_or_fetch(
        query.country,
        lambda: fetch_quote(state.http_client, state.settings, query.country),
    )

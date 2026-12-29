"""Módulo 04 — Travel Bridge (specs/04-travel-bridge.spec.md).

Ruta gratuita: pasa por el Core Gateway para el rate-limit y la telemetría, sin cobro.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from src.gateway import verify_payment_or_credits
from src.schemas.gateway import ErrorResponse, PaymentContext
from src.schemas.travel_bridge import TravelSearchRequest, TravelSearchResponse
from src.services.travel_bridge_service import SETTLEMENT_NOTE, list_packages

ROUTE = "/v1/travel-bridge"

router = APIRouter(tags=["Services"])


@router.post(
    ROUTE,
    response_model=TravelSearchResponse,
    summary="Travel catalog with titles in Mandarin, English or Spanish",
    description=(
        "Returns a fixed catalog of travel packages with titles in Mandarin, English or Spanish. "
        "Free to call: needs neither `PAYMENT-SIGNATURE` nor `X-API-Key`."
    ),
    responses={429: {"model": ErrorResponse, "description": "Rate limit exceeded."}},
)
async def travel_bridge(
    payload: TravelSearchRequest,
    _payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> TravelSearchResponse:
    return TravelSearchResponse(
        query=payload,
        results=list_packages(payload.output_language),
        settlement_note=SETTLEMENT_NOTE,
    )

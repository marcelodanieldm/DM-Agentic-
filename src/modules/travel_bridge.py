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

router = APIRouter(tags=["Verticales"])


@router.post(
    ROUTE,
    response_model=TravelSearchResponse,
    summary="Catálogo turístico con títulos en mandarín",
    description=(
        "Devuelve un catálogo fijo de paquetes turísticos con título en mandarín o español. "
        "Consulta gratuita: no requiere `X-Payment-Tx` ni `X-API-Key`."
    ),
    responses={429: {"model": ErrorResponse, "description": "Límite de peticiones excedido."}},
)
async def travel_bridge(
    payload: TravelSearchRequest,
    _payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> TravelSearchResponse:
    return TravelSearchResponse(
        consulta=payload,
        resultados=list_packages(payload.idioma_salida),
        nota_liquidacion=SETTLEMENT_NOTE,
    )

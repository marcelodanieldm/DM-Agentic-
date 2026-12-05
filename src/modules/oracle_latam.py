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

router = APIRouter(tags=["Verticales"])


@router.get(
    ROUTE,
    response_model=OracleLatamResponse,
    summary="Oráculo cambiario de Argentina, Brasil y México",
    description=(
        "Devuelve la tasa oficial, la tasa cripto, la brecha porcentual y una señal de arbitraje. "
        "Los datos se guardan en caché durante 60 segundos. "
        "Cuesta 0.15 USDC vía x402 (`X-Payment-Tx`) o 3 créditos (`X-API-Key`). "
        "Solo se cobra si la respuesta es 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "API key desconocida."},
        402: {"model": PaymentRequiredResponse, "description": "Falta el pago, es inválido o no hay créditos."},
        429: {"model": ErrorResponse, "description": "Límite de peticiones excedido."},
        503: {"model": ErrorResponse, "description": "Una fuente cambiaria o el nodo RPC no respondieron. No se cobra."},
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

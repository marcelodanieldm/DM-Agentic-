"""Módulo 03 — Oráculo Cambiario LatAm (specs/03-oracle-latam.spec.md).

Router sin lógica de cobro: el precio y la liquidación viven en el Core Gateway.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from src.gateway import verify_payment_or_credits
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.schemas.oracle_latam import OracleLatamRequest, OracleLatamResponse
from src.services.oracle_latam_service import fetch_fx_arbitrage

ROUTE = "/v1/oracle-latam"

router = APIRouter(tags=["Verticales"])


@router.post(
    ROUTE,
    response_model=OracleLatamResponse,
    summary="Oráculo cambiario de Argentina",
    description=(
        "Devuelve la brecha entre el dólar oficial, el dólar blue y el precio P2P de USDT, "
        "con una bandera de ventana de arbitraje. "
        "Cuesta 0.25 USDC vía x402 (`X-Payment-Tx`) o 1 crédito (`X-API-Key`). "
        "Solo se cobra si la respuesta es 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "API key desconocida."},
        402: {"model": PaymentRequiredResponse, "description": "Falta el pago, es inválido o no hay créditos."},
        429: {"model": ErrorResponse, "description": "Límite de peticiones excedido."},
        503: {"model": ErrorResponse, "description": "DolarApi, Binance P2P o el nodo RPC no respondieron. No se cobra."},
    },
)
async def oracle_latam(
    payload: OracleLatamRequest,
    request: Request,
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> OracleLatamResponse:
    settings = request.app.state.settings
    data = await fetch_fx_arbitrage(
        request.app.state.http_client,
        dolarapi_base_url=settings.dolarapi_base_url,
        binance_p2p_base_url=settings.binance_p2p_base_url,
        timeout=settings.external_timeout_seconds,
    )
    return OracleLatamResponse(
        request_id=payment.request_id,
        timestamp_utc=datetime.now(timezone.utc),
        pais=payload.pais,
        indicador=payload.indicador,
        data=data,
        billing=payment.billing(),
    )

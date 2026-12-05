"""Módulo 04, Ruta A — Adaptación turística a China (specs/04-module-tourism-esports.spec.md).

Router sin lógica de cobro: el precio y la liquidación viven en el Core Gateway.
La Ruta B (e-sports) no está implementada: ver la sección 6.1 de la spec.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from src.gateway import verify_payment_or_credits
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.schemas.tourism import ChinaAdaptRequest, ChinaAdaptResponse
from src.services.tourism_service import contains_chinese, generate_listing, suggested_retail_cny

ROUTE = "/v1/tourism/china-adapt"

router = APIRouter(tags=["Verticales"])


@router.post(
    ROUTE,
    response_model=ChinaAdaptResponse,
    summary="Adaptación de una experiencia turística al mercado chino",
    description=(
        "Genera título y ficha para Xiaohongshu en chino simplificado y un precio de venta sugerido en yuanes. "
        "Cuesta 0.20 USDC vía x402 (`X-Payment-Tx`) o 4 créditos (`X-API-Key`). "
        "Solo se cobra si la respuesta es 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "API key desconocida."},
        402: {"model": PaymentRequiredResponse, "description": "Falta el pago, es inválido o no hay créditos."},
        429: {"model": ErrorResponse, "description": "Límite de peticiones excedido."},
        503: {"model": ErrorResponse, "description": "Gemini o el nodo RPC no respondieron. No se cobra."},
    },
)
async def china_adapt(
    payload: ChinaAdaptRequest,
    request: Request,
    _payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> ChinaAdaptResponse:
    settings = request.app.state.settings
    retail_cny = suggested_retail_cny(payload.net_price_usd)
    listing = await generate_listing(
        request.app.state.http_client,
        base_url=settings.gemini_base_url,
        model=settings.gemini_model,
        api_key=settings.gemini_api_key.get_secret_value(),
        max_timeout=settings.external_timeout_seconds,
        payload=payload,
        retail_cny=retail_cny,
    )
    return ChinaAdaptResponse(
        title_zh_cn=listing.title_zh_cn,
        xiaohongshu_copy_zh=listing.xiaohongshu_copy_zh,
        suggested_retail_cny=retail_cny,
        alipay_wechat_ready=contains_chinese(listing.title_zh_cn) and contains_chinese(listing.xiaohongshu_copy_zh),
    )

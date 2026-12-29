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

router = APIRouter(tags=["Services"])


@router.post(
    ROUTE,
    response_model=ChinaAdaptResponse,
    summary="Adapt a travel experience for the Chinese market",
    description=(
        "Generates a Xiaohongshu title and listing in Simplified Chinese and a suggested retail price in yuan. "
        "Costs 0.20 USDC via x402 (`PAYMENT-SIGNATURE`) or 4 credits (`X-API-Key`). "
        "You are charged only when the response is 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Unknown API key."},
        402: {"model": PaymentRequiredResponse, "description": "Payment missing or invalid, or not enough credits."},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
        503: {"model": ErrorResponse, "description": "Gemini or the RPC node did not respond. Not charged."},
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

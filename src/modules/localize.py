"""Módulo 12 — Traducción y localización para agentes (specs/21-localize.spec.md)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from src.gateway import verify_payment_or_credits
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.schemas.localize import LocalizeRequest, LocalizeResponse
from src.services.localize_service import localize as run_localize

ROUTE = "/v1/localize"

router = APIRouter(tags=["Services"])


@router.post(
    ROUTE,
    response_model=LocalizeResponse,
    summary="Commercial translation for agents, with an integrity check",
    description=(
        "Translates up to 20 product, travel or support texts into English, Spanish, Portuguese or Chinese and "
        "checks each translation: numbers, prices, currency codes, URLs, emails and your glossary terms must stay "
        "exactly as in the original. Each item comes back with integrity_ok and the issues found. "
        "Costs 0.03 USDC via x402 (`PAYMENT-SIGNATURE`) or 1 credit (`X-API-Key`). You are charged only when the "
        "response is 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Unknown API key."},
        402: {"model": PaymentRequiredResponse, "description": "Payment missing or invalid, or not enough credits."},
        422: {"model": ErrorResponse, "description": "Invalid request. Not charged."},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
        503: {"model": ErrorResponse, "description": "The translation model did not respond. Not charged."},
    },
)
async def localize(
    payload: LocalizeRequest,
    request: Request,
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> LocalizeResponse:
    settings = request.app.state.settings
    locale, items = await run_localize(
        request.app.state.http_client,
        base_url=settings.gemini_base_url,
        model=settings.gemini_model,
        api_key=settings.gemini_api_key.get_secret_value(),
        max_timeout=settings.external_timeout_seconds,
        payload=payload,
    )
    return LocalizeResponse(
        target=payload.target,
        locale=locale,
        items=items,
        all_ok=all(item.integrity_ok for item in items),
        billing=payment.billing(),
        request_id=payment.request_id,
        translated_at=datetime.now(timezone.utc),
    )

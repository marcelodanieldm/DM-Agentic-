"""Módulo 02 — Auditor de Respuestas LLM (specs/02-audit-llm.spec.md).

Router sin lógica de cobro: el precio y la liquidación viven en el Core Gateway.
"""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from src.gateway import verify_payment_or_credits
from src.schemas.audit_llm import AuditLLMRequest, AuditLLMResponse
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.services.audit_llm_service import audit_response

ROUTE = "/v1/audit-llm"

router = APIRouter(tags=["Verticales"])


@router.post(
    ROUTE,
    response_model=AuditLLMResponse,
    summary="Auditor de respuestas LLM",
    description=(
        "Evalúa si la respuesta de un LLM está respaldada por el contexto fuente. "
        "Cuesta 0.03 USDC vía x402 (`X-Payment-Tx`) o 1 crédito (`X-API-Key`). "
        "Solo se cobra si la respuesta es 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "API key desconocida."},
        402: {"model": PaymentRequiredResponse, "description": "Falta el pago, es inválido o no hay créditos."},
        429: {"model": ErrorResponse, "description": "Límite de peticiones excedido."},
        503: {"model": ErrorResponse, "description": "Gemini o el nodo RPC no respondieron. No se cobra."},
    },
)
async def audit_llm(
    payload: AuditLLMRequest,
    request: Request,
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> AuditLLMResponse:
    settings = request.app.state.settings
    started = time.perf_counter()
    verdict = await audit_response(
        request.app.state.http_client,
        base_url=settings.gemini_base_url,
        model=settings.gemini_model,
        api_key=settings.gemini_api_key.get_secret_value(),
        timeout=settings.external_timeout_seconds,
        payload=payload,
    )
    latency_ms = int((time.perf_counter() - started) * 1000)
    request.app.state.ledger.record_audit(
        request_id=payment.request_id,
        approved=verdict.aprobado,
        score=verdict.score_confianza,
        engine=verdict.motor,
        latency_ms=latency_ms,
    )
    return AuditLLMResponse(
        request_id=payment.request_id,
        aprobado=verdict.aprobado,
        score_confianza=verdict.score_confianza,
        motivo_fallo=verdict.motivo_fallo,
        latencia_ms=latency_ms,
        motor=verdict.motor,
    )

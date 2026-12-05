"""Módulo 02 — Auditor de Alucinaciones y Guardrails (specs/02-module-guardrails.spec.md).

Router sin lógica de cobro: el precio y la liquidación viven en el Core Gateway.
"""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from src.gateway import verify_payment_or_credits
from src.schemas.audit_llm import AuditLLMRequest, AuditLLMResponse
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.services.audit_llm_service import APPROVAL_THRESHOLD, PII_FLAG, contains_pii, judge_faithfulness

ROUTE = "/v1/audit-llm"

router = APIRouter(tags=["Verticales"])


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


@router.post(
    ROUTE,
    response_model=AuditLLMResponse,
    summary="Auditor de alucinaciones y guardrails",
    description=(
        "Evalúa si la respuesta de un agente está respaldada por su contexto fuente y libre de datos sensibles. "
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
    _payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> AuditLLMResponse:
    started = time.perf_counter()
    if payload.strict_pii_check and contains_pii(payload.generated_response):
        return AuditLLMResponse(
            approved=False,
            faithfulness_score=0.0,
            pii_detected=True,
            hallucination_flags=[PII_FLAG],
            latency_ms=_elapsed_ms(started),
        )

    settings = request.app.state.settings
    verdict = await judge_faithfulness(
        request.app.state.http_client,
        base_url=settings.gemini_base_url,
        model=settings.gemini_model,
        api_key=settings.gemini_api_key.get_secret_value(),
        max_timeout=settings.external_timeout_seconds,
        payload=payload,
    )
    return AuditLLMResponse(
        approved=verdict.faithfulness_score >= APPROVAL_THRESHOLD,
        faithfulness_score=verdict.faithfulness_score,
        pii_detected=False,
        hallucination_flags=verdict.hallucination_flags,
        latency_ms=_elapsed_ms(started),
    )

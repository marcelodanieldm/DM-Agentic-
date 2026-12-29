"""Tablero de calidad del agente (specs/24-agent-quality.spec.md).

Router sin lógica de cobro: el precio y la liquidación viven en el Core Gateway.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from src.gateway import GatewayError, verify_payment_or_credits
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.schemas.quality import QualityReportRequest, QualityReportResponse
from src.services.quality_service import (
    INVENTED_THRESHOLD,
    MAX_LISTED,
    analyze,
    audit_pairs,
    build_alerts,
    build_flagged,
    build_metrics,
    build_report_text,
    normalize_chatwoot,
    quality_score,
    sample_pairs,
)

ROUTE = "/v1/quality/report"

router = APIRouter(tags=["Services"])


@router.post(
    ROUTE,
    response_model=QualityReportResponse,
    summary="Weekly quality report for a customer service or sales agent",
    description=(
        "Reads a week of conversations (your own format or a Chatwoot export) and the business's knowledge base. "
        "Returns resolved, handed-off and sales counts, answers with invented data (a sample audited with Gemini), "
        "questions the agent could not answer, a 0-100 score, alerts against the previous week and a report text "
        "ready for WhatsApp or email. Nothing is stored. Costs 0.25 USDC via x402 (`PAYMENT-SIGNATURE`) or 5 credits "
        "(`X-API-Key`). You are charged only when the response is 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Unknown API key."},
        402: {"model": PaymentRequiredResponse, "description": "Payment missing or invalid, or not enough credits."},
        422: {"model": ErrorResponse, "description": "Invalid input, or no conversation with messages. Not charged."},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
        503: {"model": ErrorResponse, "description": "Gemini did not answer any audit batch. Not charged."},
    },
)
async def quality_report(
    payload: QualityReportRequest,
    request: Request,
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> QualityReportResponse:
    if payload.chatwoot is not None:
        conversations, skipped = normalize_chatwoot(payload.chatwoot, payload.sale_labels, payload.booking_labels)
    else:
        conversations, skipped = list(payload.conversations or []), 0
    if not conversations:
        raise GatewayError(422, "no_conversations")

    analysis = analyze(conversations)
    verdicts: dict[str, tuple[float, list[str]]] = {}
    incomplete = False
    sample = sample_pairs(analysis.pairs, payload.audit_sample) if payload.audit else []
    if sample:
        settings = request.app.state.settings
        verdicts, incomplete = await audit_pairs(
            request.app.state.http_client,
            base_url=settings.gemini_base_url,
            model=settings.gemini_model,
            api_key=settings.gemini_api_key.get_secret_value(),
            max_timeout=settings.external_timeout_seconds,
            knowledge_base=payload.knowledge_base,
            pairs=sample,
        )

    flagged = build_flagged(sample, verdicts)
    invented = sum(1 for score, _ in verdicts.values() if score < INVENTED_THRESHOLD)
    metrics = build_metrics(analysis, audited=len(verdicts), invented=invented)
    score = quality_score(metrics)
    alerts = build_alerts(metrics, score, payload.previous, payload.language)
    unanswered = analysis.unanswered[:MAX_LISTED]
    return QualityReportResponse(
        agent_name=payload.agent_name,
        period_label=payload.period_label,
        quality_score=score,
        metrics=metrics,
        flagged_answers=flagged,
        unanswered=unanswered,
        alerts=alerts,
        audit_incomplete=incomplete,
        report_text=build_report_text(payload, metrics, score, alerts, unanswered, incomplete),
        skipped_conversations=skipped,
        billing=payment.billing(),
        request_id=payment.request_id,
        generated_at=datetime.now(timezone.utc),
    )

"""Módulo 08 — Sitio listo para agentes (specs/16-agent-ready.spec.md)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.exceptions import RequestValidationError

from src.config import MAX_EXTERNAL_TIMEOUT_SECONDS
from src.gateway import verify_payment_or_credits
from src.schemas.agent_ready import AgentReadyRequest, AgentReadyResponse, ReadyCheck
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.services.agent_ready_service import PAGE_MAX_BYTES, evaluate, normalize_url
from src.services.safe_fetch import SafeFetcher, https_host

ROUTE = "/v1/agent-ready"
FETCH_BUDGET = 6

router = APIRouter(tags=["Services"])


@router.post(
    ROUTE,
    response_model=AgentReadyResponse,
    summary="Is this website ready for AI agents?",
    description=(
        "Checks a public website the way an AI shopping or research agent sees it: robots.txt rules for AI agents, "
        "/llms.txt, schema.org JSON-LD, machine-readable prices (stores and travel) or /llms-full.txt (docs), an MCP "
        "manifest or OpenAPI description, a sitemap and the page basics. Returns a 0-100 score, a verdict and a fix "
        "for each failed check. Reads at most six public URLs on the site. "
        "Costs 0.10 USDC via x402 (`PAYMENT-SIGNATURE`) or 2 credits (`X-API-Key`). You are charged only when the "
        "response is 200; an unreachable page is 404 and is not charged."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Unknown API key."},
        402: {"model": PaymentRequiredResponse, "description": "Payment missing or invalid, or not enough credits."},
        404: {"model": ErrorResponse, "description": "The page did not answer 200. Not charged."},
        422: {"model": ErrorResponse, "description": "Invalid request or URL. Not charged."},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
    },
)
async def agent_ready(
    payload: AgentReadyRequest,
    request: Request,
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> AgentReadyResponse:
    url = normalize_url(payload.url)
    if https_host(url) is None:
        raise RequestValidationError([{"type": "value_error", "loc": ["body", "url"],
                                       "msg": "url must be a public https URL", "input": payload.url}])
    state = request.app.state
    timeout = min(state.settings.external_timeout_seconds, MAX_EXTERNAL_TIMEOUT_SECONDS)
    fetcher = SafeFetcher(state.http_client, state.dns_resolver, timeout, budget=FETCH_BUDGET,
                          max_bytes=PAGE_MAX_BYTES, truncate=True)
    report = await evaluate(fetcher, url, payload.profile)
    return AgentReadyResponse(
        url=report.url,
        profile=payload.profile,
        score=report.score,
        verdict=report.verdict,  # type: ignore[arg-type]
        checks=[ReadyCheck(**c.__dict__) for c in report.checks],
        jsonld_types=report.jsonld_types,
        billing=payment.billing(),
        request_id=payment.request_id,
        checked_at=datetime.now(timezone.utc),
    )

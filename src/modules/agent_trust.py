"""Módulo 06 — Puntaje de confianza de agentes ERC-8004 (specs/10-agent-trust.spec.md).

Router sin lógica de cobro: el precio y la liquidación viven en el Core Gateway.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from src.config import MAX_EXTERNAL_TIMEOUT_SECONDS
from src.gateway import verify_payment_or_credits
from src.schemas.agent_trust import AgentTrustRequest, AgentTrustResponse, ReputationSummary, TrustChecks
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.services.agent_trust_service import evaluate, read_onchain
from src.services.safe_fetch import SafeFetcher

ROUTE = "/v1/agent-trust"

router = APIRouter(tags=["Services"])


@router.post(
    ROUTE,
    response_model=AgentTrustResponse,
    summary="Trust score for an ERC-8004 agent (Ethereum and Base)",
    description=(
        "Checks an agent's on-chain identity, registration file, back-link, domain verification, endpoint "
        "liveness and on-chain feedback, and returns a 0-100 score with a verdict. "
        "Costs 0.05 USDC via x402 (`PAYMENT-SIGNATURE`) or 1 credit (`X-API-Key`). "
        "You are charged only when the response is 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Unknown API key."},
        402: {"model": PaymentRequiredResponse, "description": "Payment missing or invalid, or not enough credits."},
        404: {"model": ErrorResponse, "description": "The agent does not exist on that network. Not charged."},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
        503: {"model": ErrorResponse, "description": "The RPC node did not respond. Not charged."},
    },
)
async def agent_trust(
    payload: AgentTrustRequest,
    request: Request,
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> AgentTrustResponse:
    state = request.app.state
    settings = state.settings
    timeout = min(settings.external_timeout_seconds, MAX_EXTERNAL_TIMEOUT_SECONDS)
    rpc_url = settings.ethereum_rpc_url if payload.chain == "ethereum" else settings.base_rpc_url
    onchain = await read_onchain(state.http_client, rpc_url=rpc_url, timeout=timeout, agent_id=payload.agent_id)
    fetcher = SafeFetcher(state.http_client, state.dns_resolver, timeout)
    evaluation = await evaluate(fetcher, chain=payload.chain, agent_id=payload.agent_id, onchain=onchain)
    return AgentTrustResponse(
        chain=payload.chain,
        agent_id=payload.agent_id,
        owner=onchain.owner,
        agent_wallet=onchain.agent_wallet,
        agent_uri=onchain.agent_uri[:512],
        name=evaluation.name,
        score=evaluation.score,
        verdict=evaluation.verdict,  # type: ignore[arg-type]
        flags=evaluation.flags,
        checks=TrustChecks(
            registration_valid=evaluation.registration_valid,
            back_link=evaluation.back_link,
            domain_verified=evaluation.domain_verified,
            endpoint_live=evaluation.endpoint_live,
            x402_declared=evaluation.x402_declared,
            active=evaluation.active,
        ),
        reputation=ReputationSummary(
            feedback_count=onchain.feedback_count,
            unique_clients=onchain.unique_clients,
            average=onchain.average,
        ),
        billing=payment.billing(),
        request_id=payment.request_id,
        checked_at=datetime.now(timezone.utc),
    )

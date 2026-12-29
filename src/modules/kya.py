"""Módulo 09 — Conocé a tu agente / Know Your Agent (specs/18-kya.spec.md)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from src.config import MAX_EXTERNAL_TIMEOUT_SECONDS
from src.errors import ResourceNotFoundError
from src.gateway import verify_payment_or_credits
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.schemas.kya import KyaPolicy, KyaRequest, KyaResponse, KyaTrust
from src.services.agent_trust_service import OnChainAgent, TrustEvaluation, evaluate, read_onchain
from src.services.safe_fetch import SafeFetcher

ROUTE = "/v1/kya"
HIGH_AMOUNT_SCORE = 90

router = APIRouter(tags=["Services"])


def decide(evaluation: TrustEvaluation, onchain: OnChainAgent, amount_usd: float | None,
           policy: KyaPolicy) -> tuple[str, list[str]]:
    """Reglas de la spec 18, sección 3. Devuelve (decisión, motivos)."""
    block: list[str] = []
    review: list[str] = []
    if not evaluation.active:
        block.append("inactive")
    if "negative_feedback" in evaluation.flags:
        block.append("negative_feedback")
    if evaluation.score < 45:
        block.append("low_trust")
    if block:
        return "BLOCK", block
    if evaluation.score < policy.min_score_allow:
        review.append("trust_below_policy")
    if amount_usd is not None and amount_usd > policy.max_unreviewed_usd and evaluation.score < HIGH_AMOUNT_SCORE:
        review.append("amount_above_review_limit")
    if policy.require_domain and not evaluation.domain_verified:
        review.append("domain_unverified")
    if policy.require_wallet and onchain.agent_wallet is None:
        review.append("no_wallet")
    return ("REVIEW", review) if review else ("ALLOW", [])


@router.post(
    ROUTE,
    response_model=KyaResponse,
    summary="Know Your Agent: should you let this AI agent buy?",
    description=(
        "Before an AI agent pays or checks out, answers ALLOW, REVIEW or BLOCK from its ERC-8004 identity, trust "
        "score and on-chain reputation, the amount and your own policy, with the reasons. An agent that is not "
        "registered is a normal 200 answer with BLOCK. "
        "Costs 0.08 USDC via x402 (`PAYMENT-SIGNATURE`) or 2 credits (`X-API-Key`). You are charged only when the "
        "response is 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Unknown API key."},
        402: {"model": PaymentRequiredResponse, "description": "Payment missing or invalid, or not enough credits."},
        422: {"model": ErrorResponse, "description": "Invalid request. Not charged."},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
        503: {"model": ErrorResponse, "description": "The RPC node did not respond. Not charged."},
    },
)
async def kya(
    payload: KyaRequest,
    request: Request,
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> KyaResponse:
    state = request.app.state
    settings = state.settings
    timeout = min(settings.external_timeout_seconds, MAX_EXTERNAL_TIMEOUT_SECONDS)
    rpc_url = settings.ethereum_rpc_url if payload.chain == "ethereum" else settings.base_rpc_url
    common = dict(chain=payload.chain, agent_id=payload.agent_id, policy=payload.policy,
                  billing=payment.billing(), request_id=payment.request_id, checked_at=datetime.now(timezone.utc))
    try:
        onchain = await read_onchain(state.http_client, rpc_url=rpc_url, timeout=timeout, agent_id=payload.agent_id)
    except ResourceNotFoundError:
        return KyaResponse(decision="BLOCK", reasons=["not_registered"], registered=False, name=None, owner=None,
                           agent_wallet=None, trust=None, **common)
    fetcher = SafeFetcher(state.http_client, state.dns_resolver, timeout)
    evaluation = await evaluate(fetcher, chain=payload.chain, agent_id=payload.agent_id, onchain=onchain)
    decision, reasons = decide(evaluation, onchain, payload.amount_usd, payload.policy)
    return KyaResponse(
        decision=decision,  # type: ignore[arg-type]
        reasons=reasons,  # type: ignore[arg-type]
        registered=True,
        name=evaluation.name,
        owner=onchain.owner,
        agent_wallet=onchain.agent_wallet,
        trust=KyaTrust(score=evaluation.score, verdict=evaluation.verdict,  # type: ignore[arg-type]
                       flags=evaluation.flags, domain_verified=evaluation.domain_verified,
                       feedback_count=onchain.feedback_count),
        **common,
    )

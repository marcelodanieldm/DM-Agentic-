"""Módulo 13 — Límites de gasto para agentes que compran (specs/22-spend-limits.spec.md).

Antes de cada pago el agente consulta y recibe APPROVE, ASK_HUMAN o BLOCK. Con X-API-Key el Hub lleva la cuenta
de lo gastado por agente, por día, por mes y por categoría; sin clave, el agente informa lo que ya gastó.
DM Global nunca mueve el dinero.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request

from src.gateway import verify_payment_or_credits
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.schemas.spend import AgentSpend, SpendCheckRequest, SpendCheckResponse, SpendSummary
from src.services.spend_store import SpendStore, Totals

ROUTE = "/v1/spend/check"
SUMMARY_ROUTE = "/v1/spend/summary"

router = APIRouter(tags=["Services"])

_TEXT = {
    "en": {"APPROVE": "OK to pay: {amount} USD to {merchant} ({category}) by {agent}.",
           "ASK_HUMAN": "Approval needed: {amount} USD to {merchant} ({category}) by {agent}. Reasons: {reasons}. "
                        "Reply YES to pay.",
           "BLOCK": "Not paid: {amount} USD to {merchant} ({category}) by {agent}. Reasons: {reasons}."},
    "es": {"APPROVE": "Se puede pagar: {amount} USD a {merchant} ({category}) por {agent}.",
           "ASK_HUMAN": "Necesita tu aprobación: {amount} USD a {merchant} ({category}) por {agent}. "
                        "Motivos: {reasons}. Responde SÍ para pagar.",
           "BLOCK": "No se pagó: {amount} USD a {merchant} ({category}) por {agent}. Motivos: {reasons}."},
    "pt": {"APPROVE": "Pode pagar: {amount} USD para {merchant} ({category}) por {agent}.",
           "ASK_HUMAN": "Precisa da sua aprovação: {amount} USD para {merchant} ({category}) por {agent}. "
                        "Motivos: {reasons}. Responda SIM para pagar.",
           "BLOCK": "Não foi pago: {amount} USD para {merchant} ({category}) por {agent}. Motivos: {reasons}."},
}
_REASON = {
    "en": {"merchant_blocked": "seller on your block list", "category_blocked": "blocked category",
           "above_hard_limit": "above the single-payment limit", "over_daily_limit": "over the daily limit",
           "over_monthly_limit": "over the monthly limit", "over_category_limit": "over the category limit",
           "over_team_limit": "over the team's monthly limit", "above_auto_approve": "above the auto-approve limit",
           "merchant_not_allowed": "seller not on your list", "category_not_allowed": "category not on your list",
           "new_merchant": "first payment to this seller"},
    "es": {"merchant_blocked": "vendedor bloqueado", "category_blocked": "categoría bloqueada",
           "above_hard_limit": "supera el tope por pago", "over_daily_limit": "supera el límite diario",
           "over_monthly_limit": "supera el límite mensual", "over_category_limit": "supera el límite de la categoría",
           "over_team_limit": "supera el límite mensual del equipo",
           "above_auto_approve": "supera el límite automático", "merchant_not_allowed": "vendedor fuera de tu lista",
           "category_not_allowed": "categoría fuera de tu lista", "new_merchant": "primer pago a este vendedor"},
    "pt": {"merchant_blocked": "vendedor bloqueado", "category_blocked": "categoria bloqueada",
           "above_hard_limit": "acima do teto por pagamento", "over_daily_limit": "acima do limite diário",
           "over_monthly_limit": "acima do limite mensal", "over_category_limit": "acima do limite da categoria",
           "over_team_limit": "acima do limite mensal da equipe",
           "above_auto_approve": "acima do limite automático", "merchant_not_allowed": "vendedor fora da sua lista",
           "category_not_allowed": "categoria fora da sua lista", "new_merchant": "primeiro pagamento a este vendedor"},
}


def _over(limit: float | None, spent: float, amount: float) -> bool:
    return limit is not None and spent + amount > limit + 1e-9


def decide(payload: SpendCheckRequest, totals: Totals, stateful: bool) -> tuple[str, list[str]]:
    """Reglas de la spec 22, sección 3."""
    p, amount = payload.policy, payload.amount_usd
    block: list[str] = []
    if payload.merchant in p.blocked_merchants:
        block.append("merchant_blocked")
    if payload.category in p.blocked_categories:
        block.append("category_blocked")
    if amount > p.block_above_usd:
        block.append("above_hard_limit")
    if _over(p.daily_limit_usd, totals.today, amount):
        block.append("over_daily_limit")
    if _over(p.monthly_limit_usd, totals.month, amount):
        block.append("over_monthly_limit")
    if _over(p.category_monthly_limits_usd.get(payload.category), totals.category_month, amount):
        block.append("over_category_limit")
    if stateful and _over(p.team_monthly_limit_usd, totals.team_month, amount):
        block.append("over_team_limit")
    if block:
        return "BLOCK", block
    if payload.human_approved:
        return "APPROVE", []
    ask: list[str] = []
    if amount > p.auto_approve_up_to_usd:
        ask.append("above_auto_approve")
    if p.allowed_merchants and payload.merchant not in p.allowed_merchants:
        ask.append("merchant_not_allowed")
    if p.allowed_categories and payload.category not in p.allowed_categories:
        ask.append("category_not_allowed")
    if stateful and p.ask_on_new_merchant and not totals.merchant_seen:
        ask.append("new_merchant")
    return ("ASK_HUMAN", ask) if ask else ("APPROVE", [])


def _message(payload: SpendCheckRequest, decision: str, reasons: list[str]) -> str:
    lang = payload.summary_language
    return _TEXT[lang][decision].format(amount=f"{payload.amount_usd:.2f}", merchant=payload.merchant,
                                        category=payload.category, agent=payload.agent_id,
                                        reasons=", ".join(_REASON[lang][r] for r in reasons))


def _decision_id(payload: SpendCheckRequest, decision: str, reasons: list[str], now: datetime) -> str:
    canonical = json.dumps({"request": payload.model_dump(mode="json"), "decision": decision, "reasons": reasons,
                            "checked_at": now.isoformat()}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _account(request: Request, api_key: str | None):
    return request.app.state.ledger.find_api_key(api_key) if api_key else None


@router.post(
    ROUTE,
    response_model=SpendCheckResponse,
    summary="Spending limits: may your agent make this payment?",
    description=(
        "Before an AI agent pays, answers APPROVE, ASK_HUMAN or BLOCK from your limits per payment, per day, per "
        "month, per category and per team, and your allowed or blocked sellers and categories, with the reasons and "
        "a short approval message in English, Spanish or Portuguese. With `X-API-Key` the Hub keeps each agent's "
        "totals and records approved payments; with x402 send `spent_today_usd` and `spent_month_usd`. "
        "Costs 0.01 USDC via x402 (`PAYMENT-SIGNATURE`) or 1 credit (`X-API-Key`). You are charged only when the "
        "response is 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Unknown API key."},
        402: {"model": PaymentRequiredResponse, "description": "Payment missing or invalid, or not enough credits."},
        422: {"model": ErrorResponse, "description": "Invalid request. Not charged."},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
    },
)
async def spend_check(
    payload: SpendCheckRequest,
    request: Request,
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key", include_in_schema=False)] = None,
) -> SpendCheckResponse:
    now = datetime.now(timezone.utc)
    account = _account(request, x_api_key) if payment.method == "api_key_credits" else None
    store: SpendStore = request.app.state.spend_store
    common = dict(agent_id=payload.agent_id, amount_usd=payload.amount_usd, merchant=payload.merchant,
                  category=payload.category, policy=payload.policy, billing=payment.billing(),
                  request_id=payment.request_id, checked_at=now)

    if account is None:
        totals = Totals(today=payload.spent_today_usd or 0.0, month=payload.spent_month_usd or 0.0,
                        category_month=0.0, team_month=0.0, merchant_seen=True)
        decision, reasons = decide(payload, totals, stateful=False)
        return _response(payload, decision, reasons, totals, now, stateful=False, recorded=False,
                         already=False, **common)

    with store.transaction() as db:
        if payload.payment_ref:
            existing = store.find_ref(db, account.key_hash, payload.payment_ref)
            if existing is not None:
                totals = store.totals(db, account.key_hash, payload.agent_id, payload.category, payload.merchant, now)
                return _response(payload, "APPROVE", [], totals, now, stateful=True, recorded=False, already=True,
                                 decision_id=existing["decision_id"], counted=True, **common)
        totals = store.totals(db, account.key_hash, payload.agent_id, payload.category, payload.merchant, now)
        decision, reasons = decide(payload, totals, stateful=True)
        decision_id = _decision_id(payload, decision, reasons, now)
        recorded = decision == "APPROVE" and payload.record
        if recorded:
            store.record(db, key_hash=account.key_hash, agent_id=payload.agent_id, merchant=payload.merchant,
                         category=payload.category, amount_usd=payload.amount_usd, payment_ref=payload.payment_ref,
                         decision_id=decision_id, now=now)
    return _response(payload, decision, reasons, totals, now, stateful=True, recorded=recorded, already=False,
                     decision_id=decision_id, **common)


def _response(payload: SpendCheckRequest, decision: str, reasons: list[str], totals: Totals, now: datetime, *,
              stateful: bool, recorded: bool, already: bool, decision_id: str | None = None, counted: bool = False,
              **common) -> SpendCheckResponse:
    limit = payload.policy.monthly_limit_usd
    spent_after = totals.month + (payload.amount_usd if recorded else 0.0)
    return SpendCheckResponse(
        decision=decision,  # type: ignore[arg-type]
        reasons=reasons,  # type: ignore[arg-type]
        stateful=stateful,
        spent_today_usd=round(totals.today, 2),
        spent_month_usd=round(totals.month, 2),
        remaining_month_usd=None if limit is None else round(max(limit - spent_after, 0.0), 2),
        recorded=recorded,
        already_recorded=already,
        approval_message=_message(payload, decision, reasons),
        decision_id=decision_id or _decision_id(payload, decision, reasons, now),
        **common,
    )


@router.get(
    SUMMARY_ROUTE,
    response_model=SpendSummary,
    summary="Spending summary per agent (free, X-API-Key only)",
    description="What each agent of your API key spent today and in a month (UTC), with its top sellers. Free.",
    responses={401: {"model": ErrorResponse, "description": "Missing or unknown API key."}},
)
async def spend_summary(
    request: Request,
    month: Annotated[str | None, Query(description="YYYY-MM, UTC. Default: current month.")] = None,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key", description="Prepaid API key.")] = None,
) -> SpendSummary:
    from src.gateway import GatewayError

    account = _account(request, x_api_key)
    if account is None:
        raise GatewayError(401, "invalid_api_key")
    now = datetime.now(timezone.utc)
    month = month or now.strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise GatewayError(422, "invalid_query")
    agents = [AgentSpend(**row) for row in request.app.state.spend_store.summary(
        account.key_hash, month, now.strftime("%Y-%m-%d"))]
    return SpendSummary(month=month, total_month_usd=round(sum(a.spent_month_usd for a in agents), 2), agents=agents)

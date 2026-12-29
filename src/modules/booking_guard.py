"""Módulo 11 — Control de pago de reservas de viaje (specs/20-booking-guard.spec.md).

Reglas deterministas, sin llamadas externas: antes de que un agente de viajes pague una reserva, responde
APPROVE, ASK_HUMAN o BLOCK con los motivos y un mensaje listo para pedir la aprobación por WhatsApp.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends

from src.gateway import verify_payment_or_credits
from src.schemas.booking_guard import BookingGuardRequest, BookingGuardResponse
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse

ROUTE = "/v1/travel/booking-guard"
SOON = timedelta(hours=48)

router = APIRouter(tags=["Services"])

_TEXT = {
    "en": {
        "APPROVE": "OK to pay: {kind} at {merchant} for {amount} USD.",
        "ASK_HUMAN": "Approval needed: {kind} at {merchant} for {amount} USD. Reasons: {reasons}. Reply YES to pay.",
        "BLOCK": "Not paid: {kind} at {merchant} for {amount} USD. Reasons: {reasons}.",
    },
    "es": {
        "APPROVE": "Se puede pagar: {kind} en {merchant} por {amount} USD.",
        "ASK_HUMAN": "Necesita tu aprobación: {kind} en {merchant} por {amount} USD. Motivos: {reasons}. "
                     "Responde SÍ para pagar.",
        "BLOCK": "No se pagó: {kind} en {merchant} por {amount} USD. Motivos: {reasons}.",
    },
    "pt": {
        "APPROVE": "Pode pagar: {kind} em {merchant} por {amount} USD.",
        "ASK_HUMAN": "Precisa da sua aprovação: {kind} em {merchant} por {amount} USD. Motivos: {reasons}. "
                     "Responda SIM para pagar.",
        "BLOCK": "Não foi pago: {kind} em {merchant} por {amount} USD. Motivos: {reasons}.",
    },
}

_KIND = {
    "en": {"hotel": "hotel", "flight": "flight", "tour": "tour", "transfer": "transfer", "package": "package",
           "other": "booking"},
    "es": {"hotel": "hotel", "flight": "vuelo", "tour": "excursión", "transfer": "traslado", "package": "paquete",
           "other": "reserva"},
    "pt": {"hotel": "hotel", "flight": "voo", "tour": "passeio", "transfer": "traslado", "package": "pacote",
           "other": "reserva"},
}

_REASON = {
    "en": {
        "merchant_blocked": "seller on your block list", "above_hard_limit": "amount above your hard limit",
        "over_budget": "over the remaining budget", "date_in_past": "the date already passed",
        "bad_dates": "end date before start date", "too_many_nights": "longer stay than allowed",
        "above_auto_approve": "amount above the auto-approve limit", "merchant_not_allowed": "seller not on your list",
        "non_refundable": "not refundable", "refund_unknown": "refund terms unknown",
        "per_night_above_limit": "price per night above your limit", "starts_within_48h": "starts within 48 hours",
    },
    "es": {
        "merchant_blocked": "vendedor bloqueado", "above_hard_limit": "monto sobre el tope",
        "over_budget": "supera el presupuesto restante", "date_in_past": "la fecha ya pasó",
        "bad_dates": "la salida es antes de la entrada", "too_many_nights": "más noches de las permitidas",
        "above_auto_approve": "monto sobre el límite automático", "merchant_not_allowed": "vendedor fuera de tu lista",
        "non_refundable": "no reembolsable", "refund_unknown": "no se sabe si es reembolsable",
        "per_night_above_limit": "precio por noche sobre tu límite", "starts_within_48h": "empieza en menos de 48 horas",
    },
    "pt": {
        "merchant_blocked": "vendedor bloqueado", "above_hard_limit": "valor acima do teto",
        "over_budget": "acima do orçamento restante", "date_in_past": "a data já passou",
        "bad_dates": "a saída é antes da entrada", "too_many_nights": "mais noites do que o permitido",
        "above_auto_approve": "valor acima do limite automático", "merchant_not_allowed": "vendedor fora da sua lista",
        "non_refundable": "não reembolsável", "refund_unknown": "não se sabe se é reembolsável",
        "per_night_above_limit": "preço por noite acima do seu limite", "starts_within_48h": "começa em menos de 48 horas",
    },
}


def _nights(payload: BookingGuardRequest) -> int | None:
    if payload.check_out is None:
        return None
    return (payload.check_out - payload.check_in).days


def decide(payload: BookingGuardRequest, now: datetime) -> tuple[str, list[str], int | None, float | None]:
    """Reglas de la spec 20, sección 3. Devuelve (decisión, motivos, noches, precio por noche)."""
    policy = payload.policy
    today: date = now.date()
    reasons: list[str] = []
    nights = _nights(payload)
    per_night = round(payload.amount_usd / nights, 2) if nights and nights > 0 else None

    if payload.merchant in policy.blocked_merchants:
        reasons.append("merchant_blocked")
    if payload.amount_usd > policy.block_above_usd:
        reasons.append("above_hard_limit")
    if policy.remaining_budget_usd is not None and payload.amount_usd > policy.remaining_budget_usd:
        reasons.append("over_budget")
    if payload.check_in < today:
        reasons.append("date_in_past")
    if nights is not None and nights <= 0:
        reasons.append("bad_dates")
    if nights is not None and nights > policy.max_nights:
        reasons.append("too_many_nights")
    if reasons:
        return "BLOCK", reasons, nights, per_night

    if payload.amount_usd > policy.approve_up_to_usd:
        reasons.append("above_auto_approve")
    if policy.allowed_merchants and payload.merchant not in policy.allowed_merchants:
        reasons.append("merchant_not_allowed")
    if not policy.allow_non_refundable:
        deadline = payload.free_cancellation_until
        if deadline is not None and deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        if payload.refundable is False or (deadline is not None and deadline <= now):
            reasons.append("non_refundable")
        elif payload.refundable is None and deadline is None:
            reasons.append("refund_unknown")
    if policy.max_per_night_usd is not None and per_night is not None and per_night > policy.max_per_night_usd:
        reasons.append("per_night_above_limit")
    start = datetime.combine(payload.check_in, datetime.min.time(), tzinfo=timezone.utc)
    if start - now < SOON:
        reasons.append("starts_within_48h")
    return ("ASK_HUMAN", reasons, nights, per_night) if reasons else ("APPROVE", [], nights, per_night)


def message(payload: BookingGuardRequest, decision: str, reasons: list[str]) -> str:
    lang = payload.summary_language
    return _TEXT[lang][decision].format(
        kind=_KIND[lang][payload.kind], merchant=payload.merchant, amount=f"{payload.amount_usd:.2f}",
        reasons=", ".join(_REASON[lang][r] for r in reasons),
    )


def decision_id(payload: BookingGuardRequest, decision: str, reasons: list[str], checked_at: datetime) -> str:
    canonical = json.dumps(
        {"request": payload.model_dump(mode="json"), "decision": decision, "reasons": reasons,
         "checked_at": checked_at.isoformat()},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


@router.post(
    ROUTE,
    response_model=BookingGuardResponse,
    summary="Travel booking guard: may your agent pay this booking?",
    description=(
        "Before a travel agent pays a hotel, flight, tour or transfer, answers APPROVE, ASK_HUMAN or BLOCK from "
        "your limits, budget, dates, refund terms and allowed sellers, with the reasons, a short approval message "
        "in English, Spanish or Portuguese and a SHA-256 decision id for your records. No external calls. "
        "Costs 0.03 USDC via x402 (`PAYMENT-SIGNATURE`) or 1 credit (`X-API-Key`). You are charged only when the "
        "response is 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Unknown API key."},
        402: {"model": PaymentRequiredResponse, "description": "Payment missing or invalid, or not enough credits."},
        422: {"model": ErrorResponse, "description": "Invalid request. Not charged."},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
    },
)
async def booking_guard(
    payload: BookingGuardRequest,
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> BookingGuardResponse:
    now = datetime.now(timezone.utc)
    decision, reasons, nights, per_night = decide(payload, now)
    return BookingGuardResponse(
        decision=decision,  # type: ignore[arg-type]
        reasons=reasons,  # type: ignore[arg-type]
        kind=payload.kind,
        merchant=payload.merchant,
        amount_usd=payload.amount_usd,
        nights=nights,
        per_night_usd=per_night,
        approval_message=message(payload, decision, reasons),
        decision_id=decision_id(payload, decision, reasons, now),
        policy=payload.policy,
        billing=payment.billing(),
        request_id=payment.request_id,
        checked_at=now,
    )

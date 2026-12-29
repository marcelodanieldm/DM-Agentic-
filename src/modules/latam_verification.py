"""Módulo 07 — Verificación de contrapartes en Latinoamérica (specs/13-latam-verification.spec.md).

Router sin lógica de cobro: el precio y la liquidación viven en el Core Gateway.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from src.errors import UpstreamUnavailableError
from src.gateway import verify_payment_or_credits
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.schemas.latam_verification import (
    BusinessDayQuery,
    BusinessDayResponse,
    BusinessDayResult,
    CounterpartyRequest,
    CounterpartyResponse,
    TaxIdChecks,
    TaxIdRequest,
    TaxIdResponse,
    TaxIdResult,
)
from src.services import business_days, reference_fx, tax_id
from src.services.oracle_latam_service import fetch_quote

TAX_ID_ROUTE = "/v1/latam/tax-id"
BUSINESS_DAY_ROUTE = "/v1/latam/business-day"
COUNTERPARTY_ROUTE = "/v1/latam/counterparty"
FX_COUNTRIES = {"AR", "BR", "MX"}

router = APIRouter(tags=["Services"])

_COMMON = {
    401: {"model": ErrorResponse, "description": "Unknown API key."},
    402: {"model": PaymentRequiredResponse, "description": "Payment missing or invalid, or not enough credits."},
    422: {"model": ErrorResponse, "description": "Invalid request. Not charged."},
    429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
}


def _tax_result(country: str, raw: str) -> TaxIdResult:
    o = tax_id.validate(country, raw)
    return TaxIdResult(
        country=o.country, tax_id=o.tax_id, id_type=o.id_type, entity=o.entity, valid=o.valid,  # type: ignore[arg-type]
        checks=TaxIdChecks(format=o.format_ok, check_digit=o.check_digit_ok), reason=o.reason,  # type: ignore[arg-type]
        scope_note=tax_id.SCOPE_NOTE,
    )


def _day(value: date | None) -> date:
    return value or datetime.now(timezone.utc).date()


def _business_result(country: str, value: date | None) -> BusinessDayResult:
    b = business_days.check(country, _day(value))
    return BusinessDayResult(
        country=b.country, date=b.date, business_day=b.business_day, reason=b.reason,  # type: ignore[arg-type]
        holiday_name=b.holiday_name, next_business_day=b.next_business_day, source=business_days.SOURCE,
    )


@router.post(
    TAX_ID_ROUTE,
    response_model=TaxIdResponse,
    summary="Validate a tax id from LatAm, China or India (CUIT/CUIL, CPF, CNPJ, RFC, NIT, USCC, GSTIN, PAN)",
    description=(
        "Checks the format and check digit of an Argentine CUIT/CUIL, a Brazilian CPF or CNPJ (including the "
        "alphanumeric CNPJ), a Mexican RFC, a Colombian NIT, a Chinese Unified Social Credit Code, or an Indian GSTIN "
        "(check digit) or PAN (format only). It does not query the tax authority. "
        "Costs 0.02 USDC via x402 (`PAYMENT-SIGNATURE`) or 1 credit (`X-API-Key`). An invalid id is a 200 answer and is "
        "charged; a malformed request is 422 and is not."
    ),
    responses=_COMMON,
)
async def latam_tax_id(
    payload: TaxIdRequest,
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> TaxIdResponse:
    result = _tax_result(payload.country, payload.tax_id)
    return TaxIdResponse(**result.model_dump(), billing=payment.billing(), request_id=payment.request_id)


@router.get(
    BUSINESS_DAY_ROUTE,
    response_model=BusinessDayResponse,
    summary="Business day check for Argentina, Brazil, Mexico, Colombia, China and India",
    description=(
        "Says whether a date is a business day (national holidays and weekends) and returns the next business day. "
        "For China, weekend make-up working days count as business days. Regional holidays are not included. "
        "Costs 0.01 USDC via x402 (`PAYMENT-SIGNATURE`) or 1 credit (`X-API-Key`). You are charged only when the "
        "response is 200."
    ),
    responses=_COMMON,
)
async def latam_business_day(
    query: Annotated[BusinessDayQuery, Query()],
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> BusinessDayResponse:
    result = _business_result(query.country, query.date)
    return BusinessDayResponse(**result.model_dump(), billing=payment.billing(), request_id=payment.request_id)


def data_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@router.post(
    COUNTERPARTY_ROUTE,
    response_model=CounterpartyResponse,
    summary="One-call counterparty check for LatAm, China and India: tax id, business day and FX",
    description=(
        "Validates the counterparty's tax id, checks whether the operation date is a business day and adds the "
        "official and crypto dollar rates for Argentina, Brazil and Mexico (or the ECB reference rate for China and "
        "India), with a SHA-256 checksum of the result. "
        "Costs 0.08 USDC via x402 (`PAYMENT-SIGNATURE`) or 2 credits (`X-API-Key`). You are charged only when the "
        "response is 200."
    ),
    responses=_COMMON,
)
async def latam_counterparty(
    payload: CounterpartyRequest,
    request: Request,
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> CounterpartyResponse:
    state = request.app.state
    tax = _tax_result(payload.country, payload.tax_id)
    day = _business_result(payload.country, payload.date)
    flags: list[str] = []
    if not day.business_day:
        flags.append("non_business_day")
    fx = None
    fx_reference = None
    if payload.country in reference_fx.CURRENCY:
        try:
            fx_reference = await state.reference_fx_cache.get_or_fetch(
                payload.country, lambda: reference_fx.fetch_reference(state.http_client, state.settings, payload.country)
            )
        except UpstreamUnavailableError:
            flags.append("fx_reference_unavailable")
    elif payload.country not in FX_COUNTRIES:
        flags.append("fx_not_covered")
    else:
        try:
            fx = await state.oracle_cache.get_or_fetch(
                payload.country, lambda: fetch_quote(state.http_client, state.settings, payload.country)
            )
        except UpstreamUnavailableError:
            flags.append("fx_unavailable")
    verdict = "OK" if tax.valid else "INVALID_TAX_ID"
    body = {
        "country": payload.country,
        "verdict": verdict,
        "flags": flags,
        "tax_id": tax.model_dump(mode="json"),
        "business_day": day.model_dump(mode="json"),
        "fx": fx.model_dump(mode="json") if fx else None,
        "fx_reference": fx_reference.model_dump(mode="json") if fx_reference else None,
    }
    return CounterpartyResponse(
        **body,
        data_hash=data_hash(body),
        billing=payment.billing(),
        request_id=payment.request_id,
        checked_at=datetime.now(timezone.utc),
    )

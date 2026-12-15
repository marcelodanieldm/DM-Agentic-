"""Cobros que llegan de Polar, Mercado Pago y Virtuals ACP, avisados por email (specs/25-payment-alerts.spec.md)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import time
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, Field

from src.errors import UpstreamUnavailableError
from src.gateway import GatewayError
from src.services.payment_alerts import PaymentNotice, notify_payment

POLAR_ROUTE = "/webhooks/polar"
MERCADOPAGO_ROUTE = "/webhooks/mercadopago"
INTERNAL_NOTICE_ROUTE = "/internal/payment-notice"
POLAR_PAID_EVENT = "order.paid"
STANDARD_WEBHOOKS_TOLERANCE_SECONDS = 300
SECRET_PREFIX = "whsec_"
MAX_TEXT = 200

logger = logging.getLogger("dm_agentic.payment_webhooks")

router = APIRouter()


class PaymentNoticeResponse(BaseModel):
    recibido: bool = True
    procesado: bool
    event: str = ""


class InternalPaymentNotice(BaseModel):
    reference: str = Field(min_length=1, max_length=200)
    amount_usdc: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    concept: str = Field(min_length=1, max_length=MAX_TEXT)


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return value.strip()[:MAX_TEXT] if isinstance(value, str) else ""


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number > 0 else None


def _json_object(body: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise GatewayError(400, "invalid_payload") from exc
    if not isinstance(payload, dict):
        raise GatewayError(400, "invalid_payload")
    return payload


# --- Polar (Standard Webhooks) ---------------------------------------------------------------------


def _polar_keys(secret: str) -> list[bytes]:
    """Polar firma con el secreto en base64 (endpoints desde el 8/9/2026) o con sus bytes UTF-8 (anteriores)."""
    keys = [secret.encode("utf-8")]
    try:
        keys.insert(0, base64.b64decode(secret.removeprefix(SECRET_PREFIX), validate=True))
    except (binascii.Error, ValueError):
        pass
    return keys


def is_standard_webhook_valid(secret: str, msg_id: str, timestamp: str, body: bytes, header: str) -> bool:
    try:
        sent_at = int(timestamp)
    except ValueError:
        return False
    if abs(time.time() - sent_at) > STANDARD_WEBHOOKS_TOLERANCE_SECONDS:
        return False
    signed = f"{msg_id}.{timestamp}.".encode("utf-8") + body
    candidates = [c.partition(",")[2] for c in header.split() if c.startswith("v1,")]
    for key in _polar_keys(secret):
        expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode("ascii")
        for signature in candidates:
            if hmac.compare_digest(signature.encode("ascii", "replace"), expected.encode("ascii")):
                return True
    return False


def polar_notice(data: dict[str, Any]) -> PaymentNotice | None:
    order_id = _text(data.get("id"))
    cents = _decimal(data.get("total_amount"))
    if not order_id or cents is None:
        return None
    product = _text(_mapping(data.get("product")).get("name")) or _text(data.get("description")) or "Pedido de Polar"
    return PaymentNotice(
        source="polar",
        reference=order_id,
        amount=cents / 100,
        currency=(_text(data.get("currency")) or "usd").upper(),
        concept=product,
        customer=_text(_mapping(data.get("customer")).get("email")) or None,
    )


@router.post(POLAR_ROUTE, response_model=PaymentNoticeResponse, include_in_schema=False)
async def polar_webhook(request: Request) -> PaymentNoticeResponse:
    secret = request.app.state.settings.polar_webhook_secret.get_secret_value()
    if not secret:
        raise GatewayError(503, "webhook_not_configured")
    body = await request.body()
    msg_id = request.headers.get("webhook-id", "")
    if not msg_id or not is_standard_webhook_valid(
        secret,
        msg_id,
        request.headers.get("webhook-timestamp", ""),
        body,
        request.headers.get("webhook-signature", ""),
    ):
        raise GatewayError(401, "invalid_signature")

    payload = _json_object(body)
    event = _text(payload.get("type"))
    if event != POLAR_PAID_EVENT:
        return PaymentNoticeResponse(procesado=False, event=event)
    notice = polar_notice(_mapping(payload.get("data")))
    if notice is None:
        logger.warning("request_id=%s order.paid de Polar sin id o monto", request.state.request_id)
        return PaymentNoticeResponse(procesado=False, event=event)
    processed = await notify_payment(request.app.state, notice, raise_on_failure=True)
    return PaymentNoticeResponse(procesado=processed, event=event)


# --- Mercado Pago ----------------------------------------------------------------------------------


def is_mercadopago_signature_valid(secret: str, data_id: str, request_id: str, header: str) -> bool:
    parts = dict(item.strip().partition("=")[::2] for item in header.split(",") if "=" in item)
    ts, v1 = parts.get("ts", ""), parts.get("v1", "")
    if not ts or not v1:
        return False
    manifest = ""
    if data_id:
        manifest += f"id:{data_id.lower() if data_id.isalnum() else data_id};"
    if request_id:
        manifest += f"request-id:{request_id};"
    manifest += f"ts:{ts};"
    expected = hmac.new(secret.encode("utf-8"), manifest.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode("ascii"), v1.strip().lower().encode("ascii", "replace"))


async def fetch_mercadopago_payment(request: Request, payment_id: str) -> dict[str, Any]:
    settings = request.app.state.settings
    client: httpx.AsyncClient = request.app.state.http_client
    url = f"{settings.mercadopago_api_base_url.rstrip('/')}/v1/payments/{payment_id}"
    try:
        response = await client.get(
            url,
            headers={"Authorization": f"Bearer {settings.mercadopago_access_token.get_secret_value()}"},
            timeout=settings.external_timeout_seconds,
        )
    except httpx.HTTPError as exc:
        raise UpstreamUnavailableError(f"Mercado Pago: {type(exc).__name__}") from None
    if response.status_code != 200:
        raise UpstreamUnavailableError(f"Mercado Pago: HTTP {response.status_code}")
    try:
        return _mapping(response.json())
    except ValueError:
        raise UpstreamUnavailableError("Mercado Pago: respuesta no JSON") from None


def mercadopago_notice(payment: dict[str, Any]) -> PaymentNotice | None:
    if _text(payment.get("status")) != "approved":
        return None
    payment_id = payment.get("id")
    amount = _decimal(payment.get("transaction_amount"))
    if payment_id is None or isinstance(payment_id, bool) or amount is None:
        return None
    return PaymentNotice(
        source="mercadopago",
        reference=str(payment_id)[:MAX_TEXT],
        amount=amount,
        currency=(_text(payment.get("currency_id")) or "ARS").upper(),
        concept=_text(payment.get("description")) or _text(payment.get("external_reference")) or "Pago de Mercado Pago",
        customer=_text(_mapping(payment.get("payer")).get("email")) or None,
    )


@router.post(MERCADOPAGO_ROUTE, response_model=PaymentNoticeResponse, include_in_schema=False)
async def mercadopago_webhook(request: Request) -> PaymentNoticeResponse:
    settings = request.app.state.settings
    secret = settings.mercadopago_webhook_secret.get_secret_value()
    if not secret or not settings.mercadopago_access_token.get_secret_value():
        raise GatewayError(503, "webhook_not_configured")

    body = await request.body()
    payload = _json_object(body) if body.strip() else {}
    data_id = request.query_params.get("data.id") or _text(_mapping(payload.get("data")).get("id"))
    if not is_mercadopago_signature_valid(
        secret, data_id, request.headers.get("x-request-id", ""), request.headers.get("x-signature", "")
    ):
        raise GatewayError(401, "invalid_signature")

    event = _text(payload.get("type")) or request.query_params.get("type", "")
    if event != "payment" or not data_id:
        return PaymentNoticeResponse(procesado=False, event=event)
    if not data_id.isdigit():
        raise GatewayError(400, "invalid_payload")

    notice = mercadopago_notice(await fetch_mercadopago_payment(request, data_id))
    if notice is None:
        return PaymentNoticeResponse(procesado=False, event=event)
    processed = await notify_payment(request.app.state, notice, raise_on_failure=True)
    return PaymentNoticeResponse(procesado=processed, event=event)


# --- Virtuals ACP (aviso interno del vendedor) -----------------------------------------------------


@router.post(INTERNAL_NOTICE_ROUTE, response_model=PaymentNoticeResponse, include_in_schema=False)
async def internal_payment_notice(
    request: Request,
    notice_in: InternalPaymentNotice,
    x_internal_token: Annotated[str, Header(alias="X-Internal-Token")] = "",
) -> PaymentNoticeResponse:
    expected = request.app.state.settings.internal_api_token.get_secret_value()
    if not expected or not hmac.compare_digest(x_internal_token.encode("utf-8"), expected.encode("utf-8")):
        raise GatewayError(401, "invalid_api_key")
    notice = PaymentNotice(
        source="virtuals_acp",
        reference=notice_in.reference.strip(),
        amount=notice_in.amount_usdc,
        currency="USDC",
        concept=notice_in.concept.strip(),
    )
    processed = await notify_payment(request.app.state, notice, raise_on_failure=False)
    return PaymentNoticeResponse(procesado=processed, event="job.completed")

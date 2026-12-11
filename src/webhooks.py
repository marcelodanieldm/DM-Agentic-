"""Webhook de pagos fiat (specs/05-fiat-webhook.spec.md).

Pertenece a la capa de cobro del Core Gateway. Recibe Lemon Squeezy (firma HMAC en
`X-Signature`, da de alta API keys) y Crossmint (firma Svix; en `orders.payment.succeeded` envía la API key por email con Resend).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import re
import time
from typing import Any

from fastapi import APIRouter, Request

from src.gateway import GatewayError
from src.schemas.webhooks import FiatWebhookResponse
from src.services.api_key_mailer import send_api_key_email

ROUTE = "/webhooks/payment"
ALIAS_ROUTE = "/webhooks/lemonsqueezy"
PROVIDER = "lemon_squeezy"
CREDIT_EVENT = "license_key_created"
CREDITS_PER_LICENSE = 1000
REVOKED_STATUSES = frozenset({"expired", "disabled"})
LICENSE_KEY_PATTERN = re.compile(r"[A-Za-z0-9_-]{20,128}")
DEFAULT_CLIENT = "Fiat_Customer"
MAX_CLIENT_LENGTH = 254
DELIVERY_NOTE = "La API key es la license key que Lemon Squeezy entrega al comprador."
SVIX_ID_HEADER = "svix-id"
SVIX_TIMESTAMP_HEADER = "svix-timestamp"
SVIX_SIGNATURE_HEADER = "svix-signature"
SVIX_SECRET_PREFIX = "whsec_"
SVIX_TOLERANCE_SECONDS = 300
CROSSMINT_PAID_EVENT = "orders.payment.succeeded"
CROSSMINT_PROVIDER = "crossmint"
CROSSMINT_DELIVERY_NOTE = "Clave enviada por email al comprador."
CROSSMINT_KEY_CONTEXT = "dm-agentic-key:"
RESEND_TIMEOUT_SECONDS = 5.0
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

logger = logging.getLogger("dm_agentic.webhooks")

router = APIRouter()


def derive_crossmint_api_key(secret: str, order_id: str) -> str:
    """Clave determinista por pedido: un reintento del mismo pedido produce la misma clave."""
    digest = hmac.new(
        secret.encode("utf-8"),
        f"{CROSSMINT_KEY_CONTEXT}{order_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"sk_live_{digest[:32]}"


def _is_signature_valid(secret: str, body: bytes, signature: str) -> bool:
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode("utf-8"), signature.strip().lower().encode("utf-8"))


def _is_svix_signature_valid(secret: str, msg_id: str, timestamp: str, body: bytes, header: str) -> bool:
    try:
        key = base64.b64decode(secret.removeprefix(SVIX_SECRET_PREFIX), validate=True)
        sent_at = int(timestamp)
    except (binascii.Error, ValueError):
        return False
    if abs(time.time() - sent_at) > SVIX_TOLERANCE_SECONDS:
        return False

    signed = f"{msg_id}.{timestamp}.".encode("utf-8") + body
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode("ascii")
    for candidate in header.split():
        version, _, signature = candidate.partition(",")
        if version == "v1" and hmac.compare_digest(signature.encode("ascii", "replace"), expected.encode("ascii")):
            return True
    return False


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


async def _crossmint_event(request: Request, body: bytes) -> FiatWebhookResponse:
    secret: str = request.app.state.settings.crossmint_webhook_secret.get_secret_value()
    if not secret:
        raise GatewayError(503, "webhook_not_configured")

    msg_id = request.headers.get(SVIX_ID_HEADER, "")
    timestamp = request.headers.get(SVIX_TIMESTAMP_HEADER, "")
    header = request.headers.get(SVIX_SIGNATURE_HEADER, "")
    if not msg_id or not _is_svix_signature_valid(secret, msg_id, timestamp, body, header):
        raise GatewayError(401, "invalid_signature")

    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise GatewayError(400, "invalid_payload") from exc
    if not isinstance(payload, dict):
        raise GatewayError(400, "invalid_payload")

    event = _text(payload.get("type"))
    logger.info("request_id=%s webhook crossmint recibido event=%s", request.state.request_id, event)
    ignored = FiatWebhookResponse(recibido=True, procesado=False, event=event)
    if event != CROSSMINT_PAID_EVENT:
        return ignored

    data = _mapping(payload.get("data"))
    payment = _mapping(data.get("payment"))
    order_id = _text(data.get("orderId"))
    if _text(payment.get("status")) != "completed" or not order_id:
        return ignored

    email = _text(payment.get("receiptEmail"))
    if not EMAIL_PATTERN.fullmatch(email):
        logger.warning("request_id=%s pedido pagado sin email válido, no se entrega", request.state.request_id)
        return ignored

    ledger = request.app.state.ledger
    if ledger.fiat_order_exists(order_id):
        return ignored

    settings = request.app.state.settings
    resend_key = settings.resend_api_key.get_secret_value()
    if not resend_key:
        raise GatewayError(503, "webhook_not_configured")

    api_key = derive_crossmint_api_key(secret, order_id)
    await send_api_key_email(
        request.app.state.http_client,
        resend_key=resend_key,
        sender=settings.email_from,
        recipient=email,
        api_key=api_key,
        credits=CREDITS_PER_LICENSE,
        idempotency_key=order_id,
        timeout=min(RESEND_TIMEOUT_SECONDS, settings.external_timeout_seconds),
    )

    registered = ledger.register_fiat_order(
        order_id=order_id,
        api_key=api_key,
        client=email[:MAX_CLIENT_LENGTH],
        credits=CREDITS_PER_LICENSE,
        provider=CROSSMINT_PROVIDER,
    )
    if not registered:
        return ignored

    logger.info(
        "request_id=%s pedido crossmint atendido event=%s creditos=%d",
        request.state.request_id,
        event,
        CREDITS_PER_LICENSE,
    )
    return FiatWebhookResponse(
        recibido=True,
        procesado=True,
        event=event,
        creditos=CREDITS_PER_LICENSE,
        entrega=CROSSMINT_DELIVERY_NOTE,
    )


@router.post(ROUTE, response_model=FiatWebhookResponse, include_in_schema=False)
@router.post(ALIAS_ROUTE, response_model=FiatWebhookResponse, include_in_schema=False)
async def payment_webhook(request: Request) -> FiatWebhookResponse:
    body = await request.body()
    if request.headers.get(SVIX_SIGNATURE_HEADER) is not None:
        return await _crossmint_event(request, body)

    secret: str = request.app.state.settings.lemon_squeezy_webhook_secret.get_secret_value()
    if not secret:
        raise GatewayError(503, "webhook_not_configured")

    if not _is_signature_valid(secret, body, request.headers.get("X-Signature", "")):
        raise GatewayError(401, "invalid_signature")

    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise GatewayError(400, "invalid_payload") from exc
    if not isinstance(payload, dict):
        raise GatewayError(400, "invalid_payload")

    event = _text(_mapping(payload.get("meta")).get("event_name"))
    ignored = FiatWebhookResponse(procesado=False, event=event)
    if event != CREDIT_EVENT:
        return ignored

    attributes = _mapping(_mapping(payload.get("data")).get("attributes"))
    if attributes.get("disabled") is True or _text(attributes.get("status")).lower() in REVOKED_STATUSES:
        return ignored

    license_key = _text(attributes.get("key"))
    if not LICENSE_KEY_PATTERN.fullmatch(license_key):
        raise GatewayError(400, "invalid_payload")

    registered = request.app.state.ledger.register_api_key(
        api_key=license_key,
        client=(_text(attributes.get("user_email")) or DEFAULT_CLIENT)[:MAX_CLIENT_LENGTH],
        credits=CREDITS_PER_LICENSE,
        provider=PROVIDER,
    )
    if not registered:
        return ignored

    logger.info(
        "request_id=%s license key dada de alta event=%s creditos=%d",
        request.state.request_id,
        event,
        CREDITS_PER_LICENSE,
    )
    return FiatWebhookResponse(procesado=True, event=event, creditos=CREDITS_PER_LICENSE, entrega=DELIVERY_NOTE)

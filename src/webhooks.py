"""Webhook de pagos fiat de Lemon Squeezy (specs/05-fiat-webhook.spec.md).

Pertenece a la capa de cobro del Core Gateway: da de alta API keys con créditos.
La API key es la license key que Lemon Squeezy emite y entrega al comprador.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
from typing import Any

from fastapi import APIRouter, Request

from src.gateway import GatewayError
from src.schemas.webhooks import FiatWebhookResponse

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

logger = logging.getLogger("dm_agentic.webhooks")

router = APIRouter()


def _is_signature_valid(secret: str, body: bytes, signature: str) -> bool:
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode("utf-8"), signature.strip().lower().encode("utf-8"))


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


@router.post(ROUTE, response_model=FiatWebhookResponse, include_in_schema=False)
@router.post(ALIAS_ROUTE, response_model=FiatWebhookResponse, include_in_schema=False)
async def lemon_squeezy_webhook(request: Request) -> FiatWebhookResponse:
    secret: str = request.app.state.settings.lemon_squeezy_webhook_secret.get_secret_value()
    if not secret:
        raise GatewayError(503, "webhook_not_configured")

    body = await request.body()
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

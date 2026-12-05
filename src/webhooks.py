"""Webhook de pagos fiat de Lemon Squeezy (specs/05-fiat-webhook.spec.md).

Pertenece a la capa de cobro del Core Gateway: da de alta API keys con créditos.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from typing import Any

from fastapi import APIRouter, Request

from src.gateway import GatewayError
from src.schemas.webhooks import FiatWebhookResponse

ROUTE = "/webhooks/payment"
PROVIDER = "lemon_squeezy"
CREDIT_EVENTS = frozenset({"order_created", "subscription_created"})
CREDITS_PER_ORDER = 1000
DEFAULT_CLIENT = "Fiat_Customer"
MAX_CLIENT_LENGTH = 254
DELIVERY_NOTE = "Pendiente de proveedor de email."

logger = logging.getLogger("dm_agentic.webhooks")

router = APIRouter()


def _is_signature_valid(secret: str, body: bytes, signature: str) -> bool:
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode("utf-8"), signature.strip().lower().encode("utf-8"))


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _client_name(payload: dict[str, Any]) -> str:
    attributes = _mapping(_mapping(payload.get("data")).get("attributes"))
    email = _text(attributes.get("user_email")) or _text(_mapping(attributes.get("first_order_item")).get("user_email"))
    return (email or DEFAULT_CLIENT)[:MAX_CLIENT_LENGTH]


@router.post(ROUTE, response_model=FiatWebhookResponse, include_in_schema=False)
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
    if event not in CREDIT_EVENTS:
        return FiatWebhookResponse(procesado=False, event=event)

    # El valor en claro de la clave se descarta: no hay proveedor de email para entregarla (spec 05, 4.4).
    request.app.state.ledger.create_api_key(
        client=_client_name(payload),
        credits=CREDITS_PER_ORDER,
        provider=PROVIDER,
    )
    logger.info(
        "request_id=%s pago fiat confirmado event=%s creditos=%d",
        request.state.request_id,
        event,
        CREDITS_PER_ORDER,
    )
    return FiatWebhookResponse(procesado=True, event=event, creditos=CREDITS_PER_ORDER, entrega=DELIVERY_NOTE)

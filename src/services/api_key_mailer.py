"""Entrega de la API key al comprador por email con Resend (specs/05-fiat-webhook.spec.md, sección 4.7)."""

from __future__ import annotations

import httpx

from src.errors import UpstreamUnavailableError

RESEND_EMAILS_URL = "https://api.resend.com/emails"
SUBJECT = "Your DM Agentic API key"


async def send_api_key_email(
    client: httpx.AsyncClient,
    *,
    resend_key: str,
    sender: str,
    recipient: str,
    api_key: str,
    credits: int,
    idempotency_key: str,
    timeout: float,
) -> None:
    text = (
        "Thank you for your purchase at DM Agentic.\n\n"
        f"Your API key: {api_key}\n"
        f"Credits included: {credits}\n\n"
        "Send it in the X-API-Key header of every call.\n\n"
        "---\n\n"
        "Gracias por tu compra en DM Agentic.\n\n"
        f"Tu API key: {api_key}\n"
        f"Créditos incluidos: {credits}\n\n"
        "Envíala en el header X-API-Key de cada llamada."
    )
    try:
        response = await client.post(
            RESEND_EMAILS_URL,
            headers={"Authorization": f"Bearer {resend_key}", "Idempotency-Key": idempotency_key},
            json={"from": sender, "to": [recipient], "subject": SUBJECT, "text": text},
            timeout=timeout,
        )
    except httpx.HTTPError as exc:
        # Solo el tipo: el mensaje podría contener datos del envío.
        raise UpstreamUnavailableError(f"Resend: {type(exc).__name__}") from None
    if not 200 <= response.status_code < 300:
        raise UpstreamUnavailableError(f"Resend: HTTP {response.status_code}")

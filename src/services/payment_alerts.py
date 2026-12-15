"""Aviso por email de cada cobro recibido (specs/25-payment-alerts.spec.md).

Junta los cobros de todas las vías (x402 en USDC, trabajos de Virtuals ACP, Polar y Mercado Pago),
los registra en la tabla `ingresos` y manda un aviso por Resend a `PAYMENT_ALERT_EMAIL`.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx

from src.config import Settings
from src.errors import UpstreamUnavailableError
from src.ledger import Ledger

RESEND_EMAILS_URL = "https://api.resend.com/emails"
RESEND_TIMEOUT_SECONDS = 5.0

SOURCE_LABELS = {
    "x402_usdc": "x402 (USDC)",
    "virtuals_acp": "Virtuals ACP",
    "polar": "Polar",
    "mercadopago": "Mercado Pago",
}

logger = logging.getLogger("dm_agentic.payment_alerts")


@dataclass(frozen=True)
class PaymentNotice:
    source: str
    reference: str
    amount: Decimal
    currency: str
    concept: str
    customer: str | None = None

    @property
    def idempotency_key(self) -> str:
        return f"cobro:{self.source}:{self.reference}"[:256]


def format_amount(amount: Decimal) -> str:
    # Hasta 6 decimales para micropagos en USDC; sin ceros de más.
    text = f"{amount.quantize(Decimal('0.000001')):f}".rstrip("0").rstrip(".")
    if "." not in text:
        return f"{text}.00"
    whole, decimals = text.split(".")
    return f"{whole}.{decimals.ljust(2, '0')}"


def alert_subject(notice: PaymentNotice) -> str:
    label = SOURCE_LABELS.get(notice.source, notice.source)
    return f"Cobro recibido: {format_amount(notice.amount)} {notice.currency} · {label} · {notice.concept}"[:200]


def alert_text(notice: PaymentNotice) -> str:
    lines = [
        "Recibiste un cobro en DM Global.",
        "",
        f"Monto: {format_amount(notice.amount)} {notice.currency}",
        f"Medio: {SOURCE_LABELS.get(notice.source, notice.source)}",
        f"Concepto: {notice.concept}",
    ]
    if notice.customer:
        lines.append(f"Cliente: {notice.customer}")
    lines += [f"Referencia: {notice.reference}", "", "Aviso automático de DM Agentic Hub."]
    return "\n".join(lines)


def alerts_enabled(settings: Settings) -> bool:
    return bool(settings.payment_alert_email and settings.resend_api_key.get_secret_value())


def is_above_threshold(settings: Settings, notice: PaymentNotice) -> bool:
    # El umbral solo filtra micropagos en USDC (x402 y ACP); los cobros en moneda fiat siempre avisan.
    if notice.currency != "USDC":
        return True
    return notice.amount >= settings.payment_alert_min_usdc


async def send_payment_alert(client: httpx.AsyncClient, settings: Settings, notice: PaymentNotice) -> None:
    """Manda el aviso. Lanza UpstreamUnavailableError si Resend falla."""
    try:
        response = await client.post(
            RESEND_EMAILS_URL,
            headers={
                "Authorization": f"Bearer {settings.resend_api_key.get_secret_value()}",
                "Idempotency-Key": notice.idempotency_key,
            },
            json={
                "from": settings.email_from,
                "to": [settings.payment_alert_email],
                "subject": alert_subject(notice),
                "text": alert_text(notice),
            },
            timeout=min(RESEND_TIMEOUT_SECONDS, settings.external_timeout_seconds),
        )
    except httpx.HTTPError as exc:
        raise UpstreamUnavailableError(f"Resend: {type(exc).__name__}") from None
    if not 200 <= response.status_code < 300:
        raise UpstreamUnavailableError(f"Resend: HTTP {response.status_code}")


async def notify_payment(state: Any, notice: PaymentNotice, *, raise_on_failure: bool) -> bool:
    """Avisa y registra un cobro. Devuelve False si ya estaba registrado.

    El email sale antes de registrar: si Resend falla no queda nada escrito y un reintento del proveedor
    vuelve a intentarlo; Resend descarta el duplicado por `Idempotency-Key`.
    """
    settings: Settings = state.settings
    ledger: Ledger = state.ledger
    if ledger.income_exists(notice.source, notice.reference):
        return False
    if alerts_enabled(settings) and is_above_threshold(settings, notice):
        try:
            await send_payment_alert(state.http_client, settings, notice)
        except UpstreamUnavailableError as exc:
            logger.warning("aviso de cobro no enviado source=%s: %s", notice.source, exc)
            if raise_on_failure:
                raise
    return ledger.record_income(
        source=notice.source,
        reference=notice.reference,
        amount=notice.amount,
        currency=notice.currency,
        concept=notice.concept,
    )


def notify_in_background(state: Any, notice: PaymentNotice) -> None:
    """Para cobros que ya se liquidaron en la respuesta (x402): no demora al cliente ni puede fallarle."""

    async def run() -> None:
        try:
            await notify_payment(state, notice, raise_on_failure=False)
        except Exception:  # noqa: BLE001 - un aviso nunca puede romper el gateway
            logger.exception("aviso de cobro en segundo plano falló source=%s", notice.source)

    task = asyncio.create_task(run())
    tasks: set[asyncio.Task[None]] = state.background_tasks
    tasks.add(task)
    task.add_done_callback(tasks.discard)

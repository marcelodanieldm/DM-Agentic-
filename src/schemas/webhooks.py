"""Contratos de datos del Webhook de Pagos Fiat (specs/05-fiat-webhook.spec.md)."""

from __future__ import annotations

from pydantic import BaseModel


class FiatWebhookResponse(BaseModel):
    recibido: bool = True
    procesado: bool
    event: str
    creditos: int | None = None
    entrega: str | None = None

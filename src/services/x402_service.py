"""Cobro con el estándar x402 v2 a través de un facilitador (specs/26-x402-standard.spec.md).

El cliente firma una autorización de pago; el Hub la valida, el facilitador la verifica antes de ejecutar el
endpoint y la liquida on-chain después. El Hub no maneja claves privadas y el facilitador no puede cambiar el
importe ni el destinatario, porque ambos van dentro de la firma.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final, Literal

import httpx

from src.config import Settings
from src.schemas.gateway import Network, PaymentRequirements

X402_VERSION: Final = 2
CAIP2: Final[dict[Network, str]] = {
    "base": "eip155:8453",
    "solana": "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp",
}
USDC_UNITS: Final = 10**6
MAX_TIMEOUT_SECONDS: Final = 60
MAX_HEADER_CHARS: Final = 16_384
VERIFY_TIMEOUT_SECONDS: Final = 5.0
# Única excepción al tope de 5 s: esperar la confirmación on-chain evita dudar de un cobro que sí ocurrió.
SETTLE_TIMEOUT_SECONDS: Final = 20.0
FEE_PAYER_TTL_SECONDS: Final = 600.0
FEE_PAYER_RETRY_SECONDS: Final = 30.0

_EVM_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
_EVM_NONCE = re.compile(r"0x[0-9a-fA-F]{64}")
_BASE58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")

logger = logging.getLogger("dm_agentic.x402")


class PaymentVerificationUnavailableError(Exception):
    """El facilitador no respondió; no se cobró nada."""


class InvalidPaymentError(Exception):
    """El header PAYMENT-SIGNATURE no es un pago x402 v2 válido para esta ruta."""


@dataclass(frozen=True)
class SignedPayment:
    network: Network
    payload: dict[str, Any]
    requirements: PaymentRequirements
    fingerprint: str


@dataclass(frozen=True)
class Settlement:
    outcome: Literal["settled", "rejected", "unconfirmed"]
    response: dict[str, Any]

    @property
    def tx_ref(self) -> str | None:
        return self.response.get("transaction") or None


def encode_header(value: dict[str, Any]) -> str:
    return base64.b64encode(json.dumps(value, separators=(",", ":")).encode("utf-8")).decode("ascii")


def decode_header(value: str) -> dict[str, Any]:
    if len(value) > MAX_HEADER_CHARS:
        raise InvalidPaymentError("header demasiado largo")
    try:
        decoded = json.loads(base64.b64decode(value, validate=True))
    except (binascii.Error, ValueError, RecursionError) as exc:
        raise InvalidPaymentError("no es JSON en base64") from exc
    if not isinstance(decoded, dict):
        raise InvalidPaymentError("no es un objeto")
    return decoded


async def _facilitator(
    client: httpx.AsyncClient, settings: Settings, method: str, path: str, timeout: float, body: Any = None
) -> httpx.Response:
    return await client.request(
        method, f"{settings.x402_facilitator_url.rstrip('/')}{path}", json=body, timeout=timeout
    )


class FeePayerCache:
    """Cuenta de Solana con la que el facilitador paga la comisión de red. Sale de `GET /supported`."""

    def __init__(self) -> None:
        self._value: str | None = None
        self._expires = 0.0

    def set(self, value: str | None, ttl: float = FEE_PAYER_TTL_SECONDS) -> None:
        self._value = value
        self._expires = time.monotonic() + ttl

    async def get(self, client: httpx.AsyncClient, settings: Settings) -> str | None:
        if time.monotonic() < self._expires:
            return self._value
        try:
            response = await _facilitator(client, settings, "GET", "/supported", VERIFY_TIMEOUT_SECONDS)
            kinds = response.json()["kinds"] if response.status_code == 200 else None
            fee_payer = next(
                (
                    kind["extra"]["feePayer"]
                    for kind in kinds or []
                    if kind.get("x402Version") == X402_VERSION
                    and kind.get("scheme") == "exact"
                    and kind.get("network") == CAIP2["solana"]
                    and _BASE58.fullmatch(str((kind.get("extra") or {}).get("feePayer")))
                ),
                None,
            )
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning("GET /supported del facilitador falló: %s", type(exc).__name__)
            kinds, fee_payer = None, None
        if kinds is None:
            # Se conserva el último valor conocido y se reintenta pronto.
            self.set(self._value, FEE_PAYER_RETRY_SECONDS)
        else:
            self.set(fee_payer)
        return self._value


async def payment_requirements(
    client: httpx.AsyncClient, settings: Settings, fee_payers: FeePayerCache, price_usdc: Decimal
) -> tuple[PaymentRequirements, ...]:
    """Opciones de pago de una ruta. Vacío si no hay facilitador o billeteras: solo quedan los créditos."""
    if not settings.x402_facilitator_url:
        return ()
    amount = str(int(price_usdc * USDC_UNITS))
    options: list[PaymentRequirements] = []
    if settings.wallet_usdc_base:
        options.append(
            PaymentRequirements(
                network=CAIP2["base"], amount=amount, asset=settings.base_usdc_contract,
                pay_to=settings.wallet_usdc_base, max_timeout_seconds=MAX_TIMEOUT_SECONDS,
                extra={"name": "USD Coin", "version": "2"},
            )
        )
    if settings.wallet_usdc_solana:
        fee_payer = await fee_payers.get(client, settings)
        if fee_payer is not None:
            options.append(
                PaymentRequirements(
                    network=CAIP2["solana"], amount=amount, asset=settings.solana_usdc_mint,
                    pay_to=settings.wallet_usdc_solana, max_timeout_seconds=MAX_TIMEOUT_SECONDS,
                    extra={"feePayer": fee_payer},
                )
            )
    return tuple(options)


def _evm_fingerprint(payload: dict[str, Any], requirements: PaymentRequirements) -> str:
    authorization = payload.get("authorization")
    if not isinstance(authorization, dict) or not isinstance(payload.get("signature"), str):
        raise InvalidPaymentError("falta la autorización firmada")
    payer, nonce = str(authorization.get("from")), str(authorization.get("nonce"))
    if not _EVM_ADDRESS.fullmatch(payer) or not _EVM_NONCE.fullmatch(nonce):
        raise InvalidPaymentError("from o nonce inválidos")
    if str(authorization.get("to")).lower() != requirements.pay_to.lower():
        raise InvalidPaymentError("otro destinatario")
    if str(authorization.get("value")) != requirements.amount:
        raise InvalidPaymentError("otro importe")
    return f"{requirements.network}:{payer.lower()}:{nonce.lower()}"


def _solana_fingerprint(payload: dict[str, Any], requirements: PaymentRequirements) -> str:
    try:
        raw = base64.b64decode(str(payload.get("transaction")), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InvalidPaymentError("transacción inválida") from exc
    # Las firmas van adelante y se excluyen: la del facilitador es un hueco que cualquiera podría alterar.
    message = raw[1 + 64 * raw[0] :] if raw and raw[0] < 128 else b""
    if not message:
        raise InvalidPaymentError("transacción inválida")
    return f"{requirements.network}:{hashlib.sha256(message).hexdigest()}"


def parse_payment(header: str, options: tuple[PaymentRequirements, ...]) -> SignedPayment:
    payment = decode_header(header)
    accepted, payload = payment.get("accepted"), payment.get("payload")
    if payment.get("x402Version") != X402_VERSION or not isinstance(accepted, dict) or not isinstance(payload, dict):
        raise InvalidPaymentError("se requiere x402Version 2, accepted y payload")
    for option in options:
        network: Network = "base" if option.network == CAIP2["base"] else "solana"
        # Las direcciones EVM no distinguen mayúsculas; las de Solana sí.
        norm = str.lower if network == "base" else str
        if (
            accepted.get("scheme") == option.scheme
            and accepted.get("network") == option.network
            and str(accepted.get("amount")) == option.amount
            and norm(str(accepted.get("asset"))) == norm(option.asset)
            and norm(str(accepted.get("payTo"))) == norm(option.pay_to)
        ):
            fingerprint = (_evm_fingerprint if network == "base" else _solana_fingerprint)(payload, option)
            return SignedPayment(network=network, payload=payment, requirements=option, fingerprint=fingerprint)
    raise InvalidPaymentError("no coincide con ninguna opción ofrecida")


def _request_body(payment: SignedPayment) -> dict[str, Any]:
    # Se envían los requisitos propios, nunca los que declara el cliente en `accepted`.
    return {
        "x402Version": X402_VERSION,
        "paymentPayload": payment.payload,
        "paymentRequirements": payment.requirements.model_dump(by_alias=True),
    }


def _json_object(response: httpx.Response) -> dict[str, Any] | None:
    try:
        body = response.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


async def verify_payment(client: httpx.AsyncClient, settings: Settings, payment: SignedPayment) -> bool:
    try:
        response = await _facilitator(
            client, settings, "POST", "/verify", VERIFY_TIMEOUT_SECONDS, _request_body(payment)
        )
    except httpx.HTTPError as exc:
        raise PaymentVerificationUnavailableError(f"verify: {type(exc).__name__}") from exc
    body = _json_object(response)
    if body is None or not isinstance(body.get("isValid"), bool):
        raise PaymentVerificationUnavailableError(f"verify: HTTP {response.status_code}")
    if body["isValid"] and response.status_code != 200:
        raise PaymentVerificationUnavailableError(f"verify: HTTP {response.status_code}")
    if not body["isValid"]:
        logger.info("pago x402 rechazado: %s", str(body.get("invalidReason"))[:80])
    return body["isValid"]


async def settle_payment(client: httpx.AsyncClient, settings: Settings, payment: SignedPayment) -> Settlement:
    """Liquida el pago on-chain.

    `unconfirmed`: el facilitador recibió la orden pero no se sabe si el cobro ocurrió. Si no se pudo ni enviar
    la orden, o el facilitador la rechaza sin resultado (4xx), lanza PaymentVerificationUnavailableError.
    """
    unconfirmed = Settlement("unconfirmed", {})
    try:
        response = await _facilitator(
            client, settings, "POST", "/settle", SETTLE_TIMEOUT_SECONDS, _request_body(payment)
        )
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
        raise PaymentVerificationUnavailableError(f"settle: {type(exc).__name__}") from exc
    except httpx.HTTPError as exc:
        logger.error("settle sin confirmar: %s", type(exc).__name__)
        return unconfirmed
    body = _json_object(response)
    if body is None or not isinstance(body.get("success"), bool):
        if 400 <= response.status_code < 500:
            raise PaymentVerificationUnavailableError(f"settle: HTTP {response.status_code}")
        logger.error("settle sin confirmar: HTTP %d", response.status_code)
        return unconfirmed
    result = {
        "success": body["success"],
        "transaction": str(body.get("transaction") or ""),
        "network": payment.requirements.network,
        "payer": str(body.get("payer") or ""),
    }
    if body["success"] and result["transaction"]:
        return Settlement("settled", result)
    reason = str(body.get("errorReason") or "settlement_failed")[:80]
    if body["success"] or reason == "settlement_pending":
        logger.error("settle sin confirmar: %s", reason)
        return unconfirmed
    logger.warning("settle rechazado: %s", reason)
    return Settlement("rejected", {**result, "errorReason": reason})

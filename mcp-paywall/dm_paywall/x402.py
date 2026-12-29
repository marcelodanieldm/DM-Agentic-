"""x402 v2 payments (scheme `exact`) through a facilitator.

The agent signs a payment authorization bound to your wallet and the exact price. The facilitator checks it before the
call and settles it on-chain after it. No private keys here, and the facilitator cannot change amount or recipient.
Same rules as the gateway of DM Agentic Hub (specs/26-x402-standard.spec.md).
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
from typing import Any

import httpx

X402_VERSION = 2
CAIP2 = {"base": "eip155:8453", "solana": "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp"}
MAX_HEADER = 16_384
CHECK_TIMEOUT = 5.0
SETTLE_TIMEOUT = 20.0  # waiting for the confirmation avoids doubts about a charge that did happen
FEE_PAYER_TTL = 600.0
FEE_PAYER_RETRY = 30.0

_EVM_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
_EVM_NONCE = re.compile(r"0x[0-9a-fA-F]{64}")
_BASE58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")

logger = logging.getLogger("dm_paywall.x402")


class FacilitatorUnavailable(Exception):
    """No usable answer from the facilitator. Nothing was charged."""


class InvalidPayment(Exception):
    """Not an x402 v2 payment for one of the offered options."""


@dataclass(frozen=True)
class SignedPayment:
    payload: dict[str, Any]
    option: dict[str, Any]
    fingerprint: str


def encode(value: dict[str, Any]) -> str:
    return base64.b64encode(json.dumps(value, separators=(",", ":")).encode()).decode()


def decode(value: str) -> dict[str, Any]:
    if len(value) > MAX_HEADER:
        raise InvalidPayment("header too long")
    try:
        decoded = json.loads(base64.b64decode(value, validate=True))
    except (binascii.Error, ValueError, RecursionError) as exc:
        raise InvalidPayment("not base64 JSON") from exc
    if not isinstance(decoded, dict):
        raise InvalidPayment("not an object")
    return decoded


def _evm_fingerprint(payload: dict[str, Any], option: dict[str, Any]) -> str:
    authorization = payload.get("authorization")
    if not isinstance(authorization, dict) or not isinstance(payload.get("signature"), str):
        raise InvalidPayment("missing signed authorization")
    payer, nonce = str(authorization.get("from")), str(authorization.get("nonce"))
    if not _EVM_ADDRESS.fullmatch(payer) or not _EVM_NONCE.fullmatch(nonce):
        raise InvalidPayment("bad payer or nonce")
    if str(authorization.get("to")).lower() != option["payTo"].lower():
        raise InvalidPayment("other recipient")
    if str(authorization.get("value")) != option["amount"]:
        raise InvalidPayment("other amount")
    return f"{option['network']}:{payer.lower()}:{nonce.lower()}"


def _solana_fingerprint(payload: dict[str, Any], option: dict[str, Any]) -> str:
    try:
        raw = base64.b64decode(str(payload.get("transaction")), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InvalidPayment("bad transaction") from exc
    # Signatures come first and are left out: the facilitator's slot is empty and anyone could alter it.
    message = raw[1 + 64 * raw[0] :] if raw and raw[0] < 128 else b""
    if not message:
        raise InvalidPayment("bad transaction")
    return f"{option['network']}:{hashlib.sha256(message).hexdigest()}"


def parse_payment(payment: str | dict[str, Any], options: list[dict[str, Any]]) -> SignedPayment:
    data = decode(payment) if isinstance(payment, str) else payment
    accepted, payload = data.get("accepted"), data.get("payload")
    if data.get("x402Version") != X402_VERSION or not isinstance(accepted, dict) or not isinstance(payload, dict):
        raise InvalidPayment("x402Version 2, accepted and payload are required")
    for option in options:
        evm = option["network"] == CAIP2["base"]
        norm = str.lower if evm else str  # EVM addresses are case-insensitive, Solana ones are not
        if all(str(accepted.get(k)) == option[k] for k in ("scheme", "network", "amount")) and all(
            norm(str(accepted.get(k))) == norm(option[k]) for k in ("asset", "payTo")
        ):
            fingerprint = (_evm_fingerprint if evm else _solana_fingerprint)(payload, option)
            return SignedPayment(payload=data, option=option, fingerprint=fingerprint)
    raise InvalidPayment("does not match an offered option")


class Facilitator:
    def __init__(self, url: str) -> None:
        self.url = url.rstrip("/")
        self._fee_payer: str | None = None
        self._expires = 0.0

    async def fee_payer(self, client: httpx.AsyncClient) -> str | None:
        """Solana account that sponsors network fees, from GET /supported. Cached; keeps the last one on failure."""
        if time.monotonic() < self._expires:
            return self._fee_payer
        ttl = FEE_PAYER_TTL
        try:
            response = await client.get(f"{self.url}/supported", timeout=CHECK_TIMEOUT)
            response.raise_for_status()
            found = None
            for kind in response.json()["kinds"]:
                if (kind.get("x402Version"), kind.get("scheme"), kind.get("network")) == (
                    X402_VERSION, "exact", CAIP2["solana"]
                ):
                    account = str((kind.get("extra") or {}).get("feePayer"))
                    found = account if _BASE58.fullmatch(account) else None
                    break
            self._fee_payer = found
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning("facilitator /supported failed: %s", type(exc).__name__)
            ttl = FEE_PAYER_RETRY
        self._expires = time.monotonic() + ttl
        return self._fee_payer

    async def _post(self, client: httpx.AsyncClient, path: str, payment: SignedPayment, timeout: float):
        # Always our own requirements, never the ones the caller declares in `accepted`.
        body = {"x402Version": X402_VERSION, "paymentPayload": payment.payload, "paymentRequirements": payment.option}
        response = await client.post(f"{self.url}{path}", json=body, timeout=timeout)
        try:
            data = response.json()
        except ValueError:
            data = None
        return response.status_code, data if isinstance(data, dict) else {}

    async def verify(self, client: httpx.AsyncClient, payment: SignedPayment) -> bool:
        try:
            status, data = await self._post(client, "/verify", payment, CHECK_TIMEOUT)
        except httpx.HTTPError as exc:
            raise FacilitatorUnavailable(type(exc).__name__) from exc
        valid = data.get("isValid")
        if not isinstance(valid, bool) or (valid and status != 200):
            raise FacilitatorUnavailable(f"HTTP {status}")
        return valid

    async def settle(self, client: httpx.AsyncClient, payment: SignedPayment) -> tuple[str, dict[str, Any]]:
        """("settled" | "rejected" | "unconfirmed", receipt). Unconfirmed: sent, but the outcome is unknown."""
        try:
            status, data = await self._post(client, "/settle", payment, SETTLE_TIMEOUT)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
            raise FacilitatorUnavailable(type(exc).__name__) from exc
        except httpx.HTTPError as exc:
            logger.error("settlement not confirmed: %s", type(exc).__name__)
            return "unconfirmed", {}
        success = data.get("success")
        if not isinstance(success, bool):
            if 400 <= status < 500:
                raise FacilitatorUnavailable(f"HTTP {status}")
            logger.error("settlement not confirmed: HTTP %d", status)
            return "unconfirmed", {}
        receipt = {"success": success, "transaction": str(data.get("transaction") or ""),
                   "network": payment.option["network"], "payer": str(data.get("payer") or "")}
        if success and receipt["transaction"]:
            return "settled", receipt
        reason = str(data.get("errorReason") or "settlement_failed")[:80]
        if success or reason == "settlement_pending":
            logger.error("settlement not confirmed: %s", reason)
            return "unconfirmed", {}
        return "rejected", {**receipt, "errorReason": reason}

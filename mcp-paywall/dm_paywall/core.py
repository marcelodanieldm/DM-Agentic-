"""Paywall engine: price table, authorization before the call and settlement after it."""

from __future__ import annotations

import hmac
import logging
import re
import sqlite3
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import httpx

from dm_paywall.ledger import Ledger, ToolUsage
from dm_paywall.x402 import CAIP2, Facilitator, FacilitatorUnavailable, InvalidPayment, SignedPayment, parse_payment

USDC_UNITS = 1_000_000
BASE_USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bda02913"
SOLANA_USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
POLAR_VALIDATE_PATH = "/v1/customer-portal/license-keys/validate"

_POLAR_KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")

logger = logging.getLogger("dm_paywall")

MESSAGES = {
    "payment_required": "This is paid. Pay in USDC with x402 v2 (PAYMENT-SIGNATURE), or send X-API-Key with prepaid credits.",
    "invalid_api_key": "The API key is unknown or inactive.",
    "insufficient_credits": "The API key does not have enough credits for this tool.",
    "invalid_payment_proof": "The payment must be an x402 v2 payment for one of the offered options.",
    "payment_already_used": "This payment authorization was already used. Sign a new one.",
    "payment_not_valid": "The payment is not valid: check its signature, balance and expiry. Nothing was charged.",
    "payment_settlement_failed": "The payment could not be settled on-chain. Nothing was charged; sign a new one.",
    "payment_method_retired": (
        "X-Payment-Tx is no longer accepted. Do not send a transfer: sign an x402 v2 payment, or use X-API-Key."
    ),
    "payment_verification_unavailable": "The payment could not be processed right now. Nothing was charged; try again.",
}


@dataclass(frozen=True)
class Price:
    usdc: Decimal
    credits: int

    def __post_init__(self) -> None:
        if self.usdc < 0 or self.credits < 0:
            raise ValueError("prices cannot be negative")
        if self.usdc * USDC_UNITS % 1:
            raise ValueError("USDC prices have at most 6 decimals")
        if (self.usdc == 0) != (self.credits == 0):
            raise ValueError("a free tool has both prices at 0; a paid one has both above 0")

    @classmethod
    def of(cls, value: Price | tuple[Any, int] | str | float | Decimal) -> Price:
        if isinstance(value, Price):
            return value
        if isinstance(value, tuple):
            return cls(Decimal(str(value[0])), int(value[1]))
        usdc = Decimal(str(value))
        # One credit per cent, rounded up, when only a USDC price is given.
        credits = 0 if usdc == 0 else max(1, int((usdc * 100).to_integral_value(rounding="ROUND_CEILING")))
        return cls(usdc, credits)

    @property
    def is_free(self) -> bool:
        return self.usdc == 0


@dataclass
class PaywallConfig:
    db_path: str = "paywall.db"
    base_wallet: str = ""
    solana_wallet: str = ""
    facilitator_url: str = "https://facilitator.payai.network"  # empty turns x402 off
    base_usdc: str = BASE_USDC
    solana_usdc: str = SOLANA_USDC
    polar_timeout: float = 5.0
    checkout_url: str | None = None
    polar_organization_id: str = ""
    polar_benefit_id: str = ""
    polar_credits: int = 1000
    polar_api_base_url: str = "https://api.polar.sh"
    internal_token: str = ""


class PaymentRequired(Exception):
    def __init__(self, error: str, terms: dict[str, Any] | None = None, *, retryable: bool = False) -> None:
        super().__init__(error)
        self.error = error
        self.terms = terms
        self.retryable = retryable

    def payload(self) -> dict[str, Any]:
        body: dict[str, Any] = {"error": self.error, "message": MESSAGES[self.error]}
        if self.terms:
            body.update(self.terms)
        return body


@dataclass
class Charge:
    tool: str
    method: str  # "credits" | "x402" | "internal"
    price: Price
    client: str | None = None
    key_hash: str = ""
    payment: SignedPayment | None = None
    receipt: dict[str, Any] | None = None  # x402 settlement, filled in by settle()


@dataclass
class Paywall:
    config: PaywallConfig
    prices: dict[str, Any]
    http_client: httpx.AsyncClient | None = None
    ledger: Ledger = field(init=False)
    facilitator: Facilitator = field(init=False)

    def __post_init__(self) -> None:
        self.prices = {name: Price.of(value) for name, value in self.prices.items()}
        self.ledger = Ledger(self.config.db_path)
        if self.config.facilitator_url and not self.config.facilitator_url.startswith("https://"):
            raise ValueError("facilitator_url must be https, or empty")
        self.facilitator = Facilitator(self.config.facilitator_url)

    # ------------------------------------------------------------------ helpers
    def price_of(self, tool: str) -> Price | None:
        """None means the tool is not in the price table and is not charged."""
        return self.prices.get(tool)

    async def terms(self, tool: str, resource: str | None = None) -> dict[str, Any]:
        """x402 v2 PaymentRequired fields plus the credits option."""
        cfg, price = self.config, self.prices[tool]
        amount = str(int(price.usdc * USDC_UNITS))
        accepts: list[dict[str, Any]] = []

        def offer(network: str, asset: str, wallet: str, extra: dict[str, str]) -> None:
            accepts.append({"scheme": "exact", "network": CAIP2[network], "amount": amount, "asset": asset,
                            "payTo": wallet, "maxTimeoutSeconds": 60, "extra": extra})

        if cfg.facilitator_url and cfg.base_wallet:
            offer("base", cfg.base_usdc, cfg.base_wallet, {"name": "USD Coin", "version": "2"})
        if cfg.facilitator_url and cfg.solana_wallet:
            fee_payer = await self.facilitator.fee_payer(self._client())
            if fee_payer:
                offer("solana", cfg.solana_usdc, cfg.solana_wallet, {"feePayer": fee_payer})
        terms: dict[str, Any] = {
            "x402Version": 2,
            "resource": {"url": resource or f"mcp://tool/{tool}", "description": tool, "mimeType": "application/json"},
            "accepts": accepts, "tool": tool, "amount_usdc": f"{price.usdc:f}", "credits_required": price.credits,
        }
        if cfg.checkout_url:
            terms["checkout_url"] = cfg.checkout_url
        return terms

    def price_suffix(self, tool: str) -> str:
        price = self.prices.get(tool)
        if price is None or price.is_free:
            return "Free."
        unit = "credit" if price.credits == 1 else "credits"
        return f"Price: {price.usdc:f} USDC per call (x402) or {price.credits} {unit}."

    def _client(self) -> httpx.AsyncClient:
        if self.http_client is None:
            self.http_client = httpx.AsyncClient()
        return self.http_client

    # ------------------------------------------------------------ authorization
    async def authorize(
        self,
        tool: str,
        *,
        api_key: str | None = None,
        payment: str | dict[str, Any] | None = None,
        internal_token: str | None = None,
        payment_tx: str | None = None,
        resource: str | None = None,
    ) -> Charge | None:
        """Checks the caller can pay. Raises PaymentRequired; returns None for free or unpriced tools.

        `payment` is the PAYMENT-SIGNATURE header or the decoded x402 PaymentPayload. `payment_tx` is the retired
        X-Payment-Tx header: it only produces a helpful error.
        """
        price = self.prices.get(tool)
        if price is None or price.is_free:
            return None

        if internal_token is not None:
            expected = self.config.internal_token
            if expected and hmac.compare_digest(internal_token.encode(), expected.encode()):
                return Charge(tool=tool, method="internal", price=price, client="internal")
            raise PaymentRequired("invalid_api_key")

        if api_key:
            account = self.ledger.find_key(api_key)
            if account is None:
                account = await self._activate_polar_key(api_key)
            if account is None:
                raise PaymentRequired("invalid_api_key")
            if account.credits < price.credits:
                raise PaymentRequired("insufficient_credits", await self.terms(tool, resource))
            return Charge(tool=tool, method="credits", price=price, client=account.client, key_hash=account.key_hash)

        terms = await self.terms(tool, resource)
        if payment:
            try:
                signed = parse_payment(payment, terms["accepts"])
            except InvalidPayment:
                raise PaymentRequired("invalid_payment_proof", terms) from None
            if self.ledger.is_payment_used(signed.fingerprint):
                raise PaymentRequired("payment_already_used", terms)
            try:
                valid = await self.facilitator.verify(self._client(), signed)
            except FacilitatorUnavailable:
                raise PaymentRequired("payment_verification_unavailable", retryable=True) from None
            if not valid:
                raise PaymentRequired("payment_not_valid", terms)
            return Charge(tool=tool, method="x402", price=price, payment=signed)

        if payment_tx:
            raise PaymentRequired("payment_method_retired", terms)
        raise PaymentRequired("payment_required", terms)

    async def _activate_polar_key(self, api_key: str):
        cfg = self.config
        if not (cfg.polar_organization_id and cfg.polar_benefit_id):
            return None
        if not _POLAR_KEY.fullmatch(api_key) or self.ledger.key_exists(api_key):
            return None
        try:
            response = await self._client().post(
                cfg.polar_api_base_url.rstrip("/") + POLAR_VALIDATE_PATH,
                json={"key": api_key, "organization_id": cfg.polar_organization_id, "benefit_id": cfg.polar_benefit_id},
                timeout=cfg.polar_timeout,
            )
        except httpx.HTTPError:
            raise PaymentRequired("payment_verification_unavailable", retryable=True) from None
        if response.status_code != 200:
            if 400 <= response.status_code < 500 and response.status_code != 429:
                return None
            raise PaymentRequired("payment_verification_unavailable", retryable=True)
        try:
            data = response.json()
        except ValueError:
            raise PaymentRequired("payment_verification_unavailable", retryable=True) from None
        if not (isinstance(data, dict) and data.get("status") == "granted"
                and data.get("benefit_id") == cfg.polar_benefit_id
                and data.get("organization_id") == cfg.polar_organization_id):
            return None
        customer = data.get("customer")
        email = customer.get("email") if isinstance(customer, dict) else None
        client = email.strip()[:254] if isinstance(email, str) and email.strip() else "Polar_Customer"
        self.ledger.register_key(api_key, client=client, credits=cfg.polar_credits, provider="polar")
        return self.ledger.find_key(api_key)

    # --------------------------------------------------------------- settlement
    async def settle(self, charge: Charge | None) -> str | None:
        """Charges after a successful call. Returns an error code if it could not: do not deliver the result then."""
        if charge is None or charge.method == "internal":
            return None
        if charge.method == "credits":
            ok = self.ledger.settle_credits(key_hash=charge.key_hash, client=charge.client or "",
                                            tool=charge.tool, credits=charge.price.credits, usdc=charge.price.usdc)
            return None if ok else "insufficient_credits"
        if charge.payment is None:
            return "payment_already_used"
        try:
            outcome, receipt = await self.facilitator.settle(self._client(), charge.payment)
        except FacilitatorUnavailable:
            return "payment_verification_unavailable"
        charge.receipt = receipt or None
        if outcome == "rejected":
            return "payment_settlement_failed"
        try:
            ok = self.ledger.settle_x402(tool=charge.tool, fingerprint=charge.payment.fingerprint,
                                         tx_ref=receipt.get("transaction"), usdc=charge.price.usdc)
        except sqlite3.Error as exc:
            # The caller already paid: deliver, and leave a trace to reconcile.
            logger.error("x402 charge not recorded: %s", type(exc).__name__)
            return None
        return None if ok else "payment_already_used"

    async def failure(self, error: str, tool: str, resource: str | None = None) -> PaymentRequired:
        """The exception for an error code returned by settle()."""
        if error == "payment_verification_unavailable":
            return PaymentRequired(error, retryable=True)
        return PaymentRequired(error, await self.terms(tool, resource))

    def usage(self, since: str | None = None) -> list[ToolUsage]:
        return self.ledger.usage(since)

    async def call(self, tool: str, handler, *args, api_key: str | None = None,
                   payment: str | dict[str, Any] | None = None, **kwargs):
        """Authorizes, runs handler(*args, **kwargs) and charges only if it did not raise."""
        charge = await self.authorize(tool, api_key=api_key, payment=payment)
        result = handler(*args, **kwargs)
        if hasattr(result, "__await__"):
            result = await result
        error = await self.settle(charge)
        if error:
            raise await self.failure(error, tool)
        return result

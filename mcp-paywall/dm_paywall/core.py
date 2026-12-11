"""Paywall engine: price table, authorization before the call and settlement after it."""

from __future__ import annotations

import hmac
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import httpx

from dm_paywall.ledger import Ledger, ToolUsage
from dm_paywall.x402 import PaymentVerificationUnavailableError, verify_base_payment, verify_solana_payment

USDC_UNITS = 1_000_000
BASE_USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bda02913"
SOLANA_USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
POLAR_VALIDATE_PATH = "/v1/customer-portal/license-keys/validate"

_BASE_TX = re.compile(r"0x[0-9a-fA-F]{64}")
_SOLANA_SIG = re.compile(r"[1-9A-HJ-NP-Za-km-z]{64,88}")
_POLAR_KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")

MESSAGES = {
    "payment_required": "This tool is paid. Send X-API-Key with prepaid credits or X-Payment-Tx with a USDC payment proof.",
    "invalid_api_key": "The API key is unknown or inactive.",
    "insufficient_credits": "The API key does not have enough credits for this tool.",
    "invalid_payment_proof": "X-Payment-Tx must be base:<tx_hash> or solana:<signature> on an enabled network.",
    "payment_already_used": "This payment proof was already used.",
    "payment_not_confirmed": "The payment was not found, failed, or paid less than the price to the wrong wallet.",
    "payment_verification_unavailable": "The payment could not be checked right now. Try again.",
}


@dataclass(frozen=True)
class Price:
    usdc: Decimal
    credits: int

    def __post_init__(self) -> None:
        if self.usdc < 0 or self.credits < 0:
            raise ValueError("prices cannot be negative")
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
    base_rpc_url: str = "https://mainnet.base.org"
    solana_rpc_url: str = "https://api.mainnet-beta.solana.com"
    base_usdc: str = BASE_USDC
    solana_usdc: str = SOLANA_USDC
    rpc_timeout: float = 5.0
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


@dataclass(frozen=True)
class Charge:
    tool: str
    method: str  # "credits" | "x402" | "internal"
    price: Price
    client: str | None = None
    key_hash: str = ""
    tx_ref: str | None = None


@dataclass
class Paywall:
    config: PaywallConfig
    prices: dict[str, Any]
    http_client: httpx.AsyncClient | None = None
    ledger: Ledger = field(init=False)

    def __post_init__(self) -> None:
        self.prices = {name: Price.of(value) for name, value in self.prices.items()}
        self.ledger = Ledger(self.config.db_path)

    # ------------------------------------------------------------------ helpers
    def price_of(self, tool: str) -> Price | None:
        """None means the tool is not in the price table and is not charged."""
        return self.prices.get(tool)

    def terms(self, tool: str) -> dict[str, Any]:
        price = self.prices[tool]
        accepts = []
        if self.config.base_wallet:
            accepts.append({"network": "base", "asset_address": self.config.base_usdc,
                            "pay_to": self.config.base_wallet, "amount_usdc": f"{price.usdc:f}"})
        if self.config.solana_wallet:
            accepts.append({"network": "solana", "asset_address": self.config.solana_usdc,
                            "pay_to": self.config.solana_wallet, "amount_usdc": f"{price.usdc:f}"})
        terms: dict[str, Any] = {"tool": tool, "amount_usdc": f"{price.usdc:f}",
                                 "credits_required": price.credits, "accepts": accepts}
        if self.config.checkout_url:
            terms["checkout_url"] = self.config.checkout_url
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
        payment_tx: str | None = None,
        internal_token: str | None = None,
    ) -> Charge | None:
        """Checks the caller can pay. Raises PaymentRequired; returns None for free or unpriced tools."""
        price = self.prices.get(tool)
        if price is None or price.is_free:
            return None

        if internal_token is not None:
            expected = self.config.internal_token
            if expected and hmac.compare_digest(internal_token.encode(), expected.encode()):
                return Charge(tool=tool, method="internal", price=price, client="internal")
            raise PaymentRequired("invalid_api_key")

        terms = self.terms(tool)
        if api_key:
            account = self.ledger.find_key(api_key)
            if account is None:
                account = await self._activate_polar_key(api_key)
            if account is None:
                raise PaymentRequired("invalid_api_key")
            if account.credits < price.credits:
                raise PaymentRequired("insufficient_credits", terms)
            return Charge(tool=tool, method="credits", price=price, client=account.client, key_hash=account.key_hash)

        if payment_tx:
            network, _, tx_ref = payment_tx.partition(":")
            if network == "base" and self.config.base_wallet and _BASE_TX.fullmatch(tx_ref):
                tx_ref = tx_ref.lower()
            elif not (network == "solana" and self.config.solana_wallet and _SOLANA_SIG.fullmatch(tx_ref)):
                raise PaymentRequired("invalid_payment_proof", terms)
            if self.ledger.is_tx_used(tx_ref):
                raise PaymentRequired("payment_already_used", terms)
            units = int(price.usdc * USDC_UNITS)
            try:
                if network == "base":
                    confirmed = await verify_base_payment(
                        self._client(), rpc_url=self.config.base_rpc_url, timeout=self.config.rpc_timeout,
                        tx_hash=tx_ref, wallet=self.config.base_wallet, usdc_contract=self.config.base_usdc,
                        amount_units=units,
                    )
                else:
                    confirmed = await verify_solana_payment(
                        self._client(), rpc_url=self.config.solana_rpc_url, timeout=self.config.rpc_timeout,
                        signature=tx_ref, wallet=self.config.solana_wallet, usdc_mint=self.config.solana_usdc,
                        amount_units=units,
                    )
            except PaymentVerificationUnavailableError:
                raise PaymentRequired("payment_verification_unavailable", retryable=True) from None
            if not confirmed:
                raise PaymentRequired("payment_not_confirmed", terms)
            return Charge(tool=tool, method="x402", price=price, tx_ref=tx_ref)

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
                timeout=cfg.rpc_timeout,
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
    def settle(self, charge: Charge | None) -> str | None:
        """Charges after a successful call. Returns an error code if the charge could not be made."""
        if charge is None or charge.method == "internal":
            return None
        if charge.method == "credits":
            ok = self.ledger.settle_credits(key_hash=charge.key_hash, client=charge.client or "",
                                            tool=charge.tool, credits=charge.price.credits, usdc=charge.price.usdc)
            return None if ok else "insufficient_credits"
        ok = self.ledger.settle_x402(tool=charge.tool, tx_ref=charge.tx_ref or "", usdc=charge.price.usdc)
        return None if ok else "payment_already_used"

    def usage(self, since: str | None = None) -> list[ToolUsage]:
        return self.ledger.usage(since)

    async def call(self, tool: str, handler, *args, api_key: str | None = None, payment_tx: str | None = None,
                   **kwargs):
        """Authorizes, runs handler(*args, **kwargs) and charges only if it did not raise."""
        charge = await self.authorize(tool, api_key=api_key, payment_tx=payment_tx)
        result = handler(*args, **kwargs)
        if hasattr(result, "__await__"):
            result = await result
        failure = self.settle(charge)
        if failure:
            raise PaymentRequired(failure, self.terms(tool))
        return result

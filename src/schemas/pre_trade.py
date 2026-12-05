"""Contratos de datos del Escáner Pre-Trade (specs/01-pre-trade-scanner.spec.md)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.schemas.gateway import BillingInfo, Network

Verdict = Literal["SAFE", "CAUTION", "REJECT"]
Severity = Literal["critical", "warning"]
FlagCode = Literal[
    "HONEYPOT",
    "CANNOT_BUY",
    "CANNOT_SELL_ALL",
    "HIGH_BUY_TAX",
    "HIGH_SELL_TAX",
    "OWNER_CAN_CHANGE_BALANCE",
    "SELF_DESTRUCT",
    "NOT_OPEN_SOURCE",
    "PROXY_CONTRACT",
    "MINTABLE",
    "HIDDEN_OWNER",
    "CAN_TAKE_BACK_OWNERSHIP",
    "TRANSFER_PAUSABLE",
    "BLACKLIST_FUNCTION",
    "TAX_MODIFIABLE",
    "NON_TRANSFERABLE",
    "DEFAULT_ACCOUNT_FROZEN",
    "HIGH_TRANSFER_FEE",
    "BALANCE_MUTABLE",
    "FREEZABLE",
    "CLOSABLE",
    "TRANSFER_FEE_UPGRADABLE",
    "TRANSFER_HOOK",
]

_ADDRESS_PATTERNS: dict[str, re.Pattern[str]] = {
    "base": re.compile(r"0x[0-9a-fA-F]{40}"),
    "solana": re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}"),
}


class PreTradeRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {"network": "base", "token_address": "0x532f27101965dd16442E59d40670FaF5eBB142E4"},
                {"network": "solana", "token_address": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"},
            ]
        },
    )

    network: Network = Field(description="Red del token: 'base' o 'solana'.")
    token_address: str = Field(
        min_length=32,
        max_length=44,
        description=(
            "Dirección del token. En 'base': contrato EVM, 0x seguido de 40 caracteres hexadecimales. "
            "En 'solana': mint en base58 de 32 a 44 caracteres."
        ),
    )

    @model_validator(mode="after")
    def _address_matches_network(self) -> PreTradeRequest:
        if not _ADDRESS_PATTERNS[self.network].fullmatch(self.token_address):
            raise ValueError(f"token_address no tiene el formato de una dirección de la red '{self.network}'")
        return self


class RiskFlag(BaseModel):
    code: FlagCode
    severity: Severity


class TokenAssessment(BaseModel):
    """Resultado de evaluar los datos de GoPlus, sin datos de la petición ni de cobro."""

    token_name: str | None
    token_symbol: str | None
    holder_count: int | None
    total_supply: str | None
    buy_tax_pct: float | None
    sell_tax_pct: float | None
    transfer_fee_pct: float | None
    trusted: bool
    verdict: Verdict
    flags: list[RiskFlag]


class PreTradeResponse(BaseModel):
    request_id: str
    network: Network
    token_address: str
    token_name: str | None
    token_symbol: str | None
    holder_count: int | None
    total_supply: str | None
    buy_tax_pct: float | None
    sell_tax_pct: float | None
    transfer_fee_pct: float | None
    trusted: bool
    verdict: Verdict
    flags: list[RiskFlag]
    source: Literal["goplus"] = "goplus"
    scanned_at: datetime
    billing: BillingInfo

"""Consulta a GoPlus Security y reglas de veredicto (specs/01-pre-trade-scanner.spec.md, sección 4)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from src.errors import ResourceNotFoundError, UpstreamUnavailableError
from src.schemas.gateway import Network
from src.schemas.pre_trade import FlagCode, RiskFlag, Severity, TokenAssessment, Verdict

GOPLUS_PATHS: dict[str, str] = {
    "base": "/api/v1/token_security/8453",
    "solana": "/api/v1/solana/token_security",
}
_GOPLUS_OK = 1
_GOPLUS_NOT_FUNGIBLE_TOKEN = 7012
HIGH_RATE_THRESHOLD = Decimal("0.10")

TokenData = Mapping[str, Any]


def _is_on(value: Any) -> bool:
    return str(value) == "1"


def _authority_on(value: Any) -> bool:
    return isinstance(value, Mapping) and _is_on(value.get("status"))


def _rate(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        rate = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return rate if rate.is_finite() else None


def _is_high(rate: Decimal | None) -> bool:
    return rate is not None and rate >= HIGH_RATE_THRESHOLD


def _percent(rate: Decimal | None) -> float | None:
    return None if rate is None else round(float(rate * 100), 2)


def _solana_fee_rate(data: TokenData) -> Decimal | None:
    transfer_fee = data.get("transfer_fee")
    current = transfer_fee.get("current_fee_rate") if isinstance(transfer_fee, Mapping) else None
    return _rate(current.get("fee_rate")) if isinstance(current, Mapping) else None


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return value.strip() or None


def _count(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and value.strip().isdecimal():
        return int(value.strip())
    return None


def _supply(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return str(value)
    return _text(value)


@dataclass(frozen=True)
class FlagRule:
    code: FlagCode
    severity: Severity
    blocking: bool
    triggered: Callable[[TokenData], bool]


def _field_on(field: str) -> Callable[[TokenData], bool]:
    return lambda data: _is_on(data.get(field))


def _field_high(field: str) -> Callable[[TokenData], bool]:
    return lambda data: _is_high(_rate(data.get(field)))


def _field_authority(field: str) -> Callable[[TokenData], bool]:
    return lambda data: _authority_on(data.get(field))


BASE_RULES: tuple[FlagRule, ...] = (
    FlagRule("HONEYPOT", "critical", True, _field_on("is_honeypot")),
    FlagRule("CANNOT_BUY", "critical", True, _field_on("cannot_buy")),
    FlagRule("CANNOT_SELL_ALL", "critical", True, _field_on("cannot_sell_all")),
    FlagRule("HIGH_BUY_TAX", "critical", True, _field_high("buy_tax")),
    FlagRule("HIGH_SELL_TAX", "critical", True, _field_high("sell_tax")),
    FlagRule("OWNER_CAN_CHANGE_BALANCE", "critical", False, _field_on("owner_change_balance")),
    FlagRule("SELF_DESTRUCT", "critical", False, _field_on("selfdestruct")),
    FlagRule("NOT_OPEN_SOURCE", "warning", False, lambda data: str(data.get("is_open_source")) == "0"),
    FlagRule("PROXY_CONTRACT", "warning", False, _field_on("is_proxy")),
    FlagRule("MINTABLE", "warning", False, _field_on("is_mintable")),
    FlagRule("HIDDEN_OWNER", "warning", False, _field_on("hidden_owner")),
    FlagRule("CAN_TAKE_BACK_OWNERSHIP", "warning", False, _field_on("can_take_back_ownership")),
    FlagRule("TRANSFER_PAUSABLE", "warning", False, _field_on("transfer_pausable")),
    FlagRule("BLACKLIST_FUNCTION", "warning", False, _field_on("is_blacklisted")),
    FlagRule("TAX_MODIFIABLE", "warning", False, _field_on("slippage_modifiable")),
)

SOLANA_RULES: tuple[FlagRule, ...] = (
    FlagRule("NON_TRANSFERABLE", "critical", True, _field_on("non_transferable")),
    FlagRule("DEFAULT_ACCOUNT_FROZEN", "critical", True, lambda data: str(data.get("default_account_state")) == "2"),
    FlagRule("HIGH_TRANSFER_FEE", "critical", True, lambda data: _is_high(_solana_fee_rate(data))),
    FlagRule("BALANCE_MUTABLE", "critical", False, _field_authority("balance_mutable_authority")),
    FlagRule("MINTABLE", "warning", False, _field_authority("mintable")),
    FlagRule("FREEZABLE", "warning", False, _field_authority("freezable")),
    FlagRule("CLOSABLE", "warning", False, _field_authority("closable")),
    FlagRule("TRANSFER_FEE_UPGRADABLE", "warning", False, _field_authority("transfer_fee_upgradable")),
    FlagRule(
        "TRANSFER_HOOK",
        "warning",
        False,
        lambda data: isinstance(data.get("transfer_hook"), list) and len(data["transfer_hook"]) > 0,
    ),
)


def _verdict(triggered: list[FlagRule], trusted: bool) -> Verdict:
    effective = [rule for rule in triggered if rule.blocking or not trusted]
    if any(rule.severity == "critical" for rule in effective):
        return "REJECT"
    if effective:
        return "CAUTION"
    return "SAFE"


def assess_token(network: Network, data: TokenData) -> TokenAssessment:
    """Aplica las tablas de banderas y la regla de veredicto. Función pura."""
    if network == "base":
        rules = BASE_RULES
        trusted = _is_on(data.get("trust_list"))
        name, symbol = _text(data.get("token_name")), _text(data.get("token_symbol"))
        buy_tax, sell_tax = _percent(_rate(data.get("buy_tax"))), _percent(_rate(data.get("sell_tax")))
        transfer_fee = None
    else:
        rules = SOLANA_RULES
        trusted = _is_on(data.get("trusted_token"))
        metadata = data.get("metadata")
        metadata = metadata if isinstance(metadata, Mapping) else {}
        name, symbol = _text(metadata.get("name")), _text(metadata.get("symbol"))
        buy_tax = sell_tax = None
        transfer_fee = _percent(_solana_fee_rate(data))

    triggered = [rule for rule in rules if rule.triggered(data)]
    return TokenAssessment(
        token_name=name,
        token_symbol=symbol,
        holder_count=_count(data.get("holder_count")),
        total_supply=_supply(data.get("total_supply")),
        buy_tax_pct=buy_tax,
        sell_tax_pct=sell_tax,
        transfer_fee_pct=transfer_fee,
        trusted=trusted,
        verdict=_verdict(triggered, trusted),
        flags=[RiskFlag(code=rule.code, severity=rule.severity) for rule in triggered],
    )


async def fetch_token_security(
    client: httpx.AsyncClient,
    *,
    base_url: str,
    timeout: float,
    network: Network,
    token_address: str,
) -> dict[str, Any]:
    """Un único intento contra GoPlus. Sin reintentos, caché ni fuente alternativa."""
    url = base_url.rstrip("/") + GOPLUS_PATHS[network]
    try:
        response = await client.get(url, params={"contract_addresses": token_address}, timeout=timeout)
    except httpx.HTTPError as exc:
        raise UpstreamUnavailableError(f"GoPlus: {type(exc).__name__}") from exc
    if response.status_code != 200:
        raise UpstreamUnavailableError(f"GoPlus: HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise UpstreamUnavailableError("GoPlus: respuesta no JSON") from exc
    if not isinstance(payload, dict):
        raise UpstreamUnavailableError("GoPlus: forma inesperada")

    code = payload.get("code")
    if type(code) is not int:
        raise UpstreamUnavailableError("GoPlus: respuesta sin code")
    if code == _GOPLUS_NOT_FUNGIBLE_TOKEN:
        raise ResourceNotFoundError("GoPlus no reconoce la dirección como token fungible.")
    if code != _GOPLUS_OK:
        raise UpstreamUnavailableError(f"GoPlus: code {code}")

    result = payload.get("result")
    if result is None or result == {}:
        raise ResourceNotFoundError("GoPlus no tiene datos del token.")
    if not isinstance(result, dict):
        raise UpstreamUnavailableError("GoPlus: result con forma inesperada")
    entry = next(iter(result.values()))
    if not isinstance(entry, dict):
        raise UpstreamUnavailableError("GoPlus: entrada con forma inesperada")
    return entry


async def scan_token(
    client: httpx.AsyncClient,
    *,
    base_url: str,
    timeout: float,
    network: Network,
    token_address: str,
) -> TokenAssessment:
    data = await fetch_token_security(
        client,
        base_url=base_url,
        timeout=timeout,
        network=network,
        token_address=token_address,
    )
    return assess_token(network, data)

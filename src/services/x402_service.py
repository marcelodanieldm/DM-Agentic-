"""Verificación on-chain de comprobantes x402 en USDC (specs/00-core-gateway.spec.md, 4.2)."""

from __future__ import annotations

from typing import Any

import httpx

TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"


class PaymentVerificationUnavailableError(Exception):
    """El nodo RPC falló o superó el timeout; no se pudo decidir si el pago es válido."""


async def _rpc_call(client: httpx.AsyncClient, url: str, timeout: float, method: str, params: list[Any]) -> Any:
    try:
        response = await client.post(
            url,
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            timeout=timeout,
        )
    except httpx.HTTPError as exc:
        raise PaymentVerificationUnavailableError(f"{method}: {type(exc).__name__}") from exc
    if response.status_code != 200:
        raise PaymentVerificationUnavailableError(f"{method}: HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise PaymentVerificationUnavailableError(f"{method}: respuesta no JSON") from exc
    if not isinstance(payload, dict) or payload.get("error") is not None or "result" not in payload:
        raise PaymentVerificationUnavailableError(f"{method}: respuesta JSON-RPC inválida")
    return payload["result"]


def _hex_int(value: Any) -> int | None:
    if not isinstance(value, str):
        return None
    try:
        return int(value, 16)
    except ValueError:
        return None


async def verify_base_payment(
    client: httpx.AsyncClient,
    *,
    rpc_url: str,
    timeout: float,
    tx_hash: str,
    wallet: str,
    usdc_contract: str,
    amount_units: int,
) -> bool:
    receipt = await _rpc_call(client, rpc_url, timeout, "eth_getTransactionReceipt", [tx_hash])
    if receipt is None:
        return False
    if not isinstance(receipt, dict):
        raise PaymentVerificationUnavailableError("eth_getTransactionReceipt: forma inesperada")
    if _hex_int(receipt.get("status")) != 1:
        return False

    recipient_topic = "0x" + wallet.lower().removeprefix("0x").rjust(64, "0")
    logs = receipt.get("logs")
    for log in logs if isinstance(logs, list) else []:
        if not isinstance(log, dict):
            continue
        topics = log.get("topics")
        if not isinstance(topics, list) or len(topics) < 3:
            continue
        if str(log.get("address", "")).lower() != usdc_contract.lower():
            continue
        if str(topics[0]).lower() != TRANSFER_TOPIC or str(topics[2]).lower() != recipient_topic:
            continue
        amount = _hex_int(log.get("data"))
        if amount is not None and amount >= amount_units:
            return True
    return False


def _usdc_balance(balances: Any, owner: str, mint: str) -> int:
    total = 0
    for balance in balances if isinstance(balances, list) else []:
        if not isinstance(balance, dict) or balance.get("owner") != owner or balance.get("mint") != mint:
            continue
        token_amount = balance.get("uiTokenAmount")
        raw = token_amount.get("amount") if isinstance(token_amount, dict) else None
        if isinstance(raw, str) and raw.isdecimal():
            total += int(raw)
    return total


async def verify_solana_payment(
    client: httpx.AsyncClient,
    *,
    rpc_url: str,
    timeout: float,
    signature: str,
    wallet: str,
    usdc_mint: str,
    amount_units: int,
) -> bool:
    options = {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0, "commitment": "confirmed"}
    transaction = await _rpc_call(client, rpc_url, timeout, "getTransaction", [signature, options])
    if transaction is None:
        return False
    if not isinstance(transaction, dict):
        raise PaymentVerificationUnavailableError("getTransaction: forma inesperada")
    meta = transaction.get("meta")
    if not isinstance(meta, dict) or meta.get("err") is not None:
        return False
    received = _usdc_balance(meta.get("postTokenBalances"), wallet, usdc_mint) - _usdc_balance(
        meta.get("preTokenBalances"), wallet, usdc_mint
    )
    return received >= amount_units

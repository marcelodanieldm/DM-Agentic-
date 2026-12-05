from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

BASE_WALLET = "0x1111111111111111111111111111111111111111"
SOLANA_WALLET = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
BASE_USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bda02913"
SOLANA_USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"

BASE_RPC = "https://base-rpc.test"
SOLANA_RPC = "https://solana-rpc.test"
GOPLUS = "https://goplus.test"
GOPLUS_BASE_PATH = "/api/v1/token_security/8453"
GOPLUS_SOLANA_PATH = "/api/v1/solana/token_security"
GEMINI = "https://gemini.test"
GEMINI_MODEL = "gemini-test-model"
GEMINI_URL = f"{GEMINI}/v1beta/models/{GEMINI_MODEL}:generateContent"
DOLARAPI_AR = "https://dolarapi-ar.test"
DOLARAPI_BR = "https://dolarapi-br.test"
DOLARAPI_MX = "https://dolarapi-mx.test"
BINANCE_SPOT = "https://binance-spot.test"
BINANCE_TICKER_URL = f"{BINANCE_SPOT}/api/v3/ticker/price"

API_KEY = "sk_test_0123456789abcdef0123456789abcdef"
API_KEY_CLIENT = "Cliente_Test"

BASE_TX = "0x" + "a1" * 32
SOLANA_SIG = "5" * 88
OTHER_WALLET = "0x2222222222222222222222222222222222222222"
TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"

BASE_TOKEN = "0x532f27101965dd16442E59d40670FaF5eBB142E4"
SOLANA_TOKEN = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"


def _pad(address: str) -> str:
    return "0x" + address.lower().removeprefix("0x").rjust(64, "0")


def base_receipt(
    *,
    to: str = BASE_WALLET,
    token: str = BASE_USDC,
    amount: int = 100_000,
    status: str = "0x1",
) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "status": status,
            "logs": [
                {
                    "address": token.lower(),
                    "topics": [TRANSFER_TOPIC, _pad(OTHER_WALLET), _pad(to)],
                    "data": hex(amount),
                }
            ],
        },
    }


def solana_transaction(
    *,
    owner: str = SOLANA_WALLET,
    mint: str = SOLANA_USDC,
    pre: int = 500_000,
    post: int = 600_000,
    err: Any = None,
) -> dict[str, Any]:
    def balance(amount: int) -> dict[str, Any]:
        return {"owner": owner, "mint": mint, "uiTokenAmount": {"amount": str(amount), "decimals": 6}}

    return {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "meta": {
                "err": err,
                "preTokenBalances": [balance(pre)],
                "postTokenBalances": [balance(post)],
            }
        },
    }


def rpc_null() -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": 1, "result": None}


def goplus_ok(address: str, data: dict[str, Any], *, lowercase_key: bool = True) -> dict[str, Any]:
    key = address.lower() if lowercase_key else address
    return {"code": 1, "message": "OK", "result": {key: data}}


def safe_base_token(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "token_name": "Brett",
        "token_symbol": "BRETT",
        "holder_count": "909959",
        "total_supply": "9999997543.9763262484467729",
        "buy_tax": "0",
        "sell_tax": "0",
        "is_honeypot": "0",
        "cannot_buy": "0",
        "cannot_sell_all": "0",
        "owner_change_balance": "0",
        "selfdestruct": "0",
        "is_open_source": "1",
        "is_proxy": "0",
        "is_mintable": "0",
        "hidden_owner": "0",
        "can_take_back_ownership": "0",
        "transfer_pausable": "0",
        "is_blacklisted": "0",
        "slippage_modifiable": "0",
    }
    data.update(overrides)
    return data


def _authority(active: bool) -> dict[str, Any]:
    if active:
        return {"authority": [{"address": SOLANA_WALLET, "malicious_address": 0}], "status": "1"}
    return {"authority": [], "status": "0"}


def safe_solana_token(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "metadata": {"name": "Bonk", "symbol": "Bonk", "description": "", "uri": ""},
        "holder_count": "1015169",
        "total_supply": "87994263132281.25296",
        "non_transferable": "0",
        "default_account_state": "1",
        "transfer_fee": {},
        "balance_mutable_authority": _authority(False),
        "mintable": _authority(False),
        "freezable": _authority(False),
        "closable": _authority(False),
        "transfer_fee_upgradable": _authority(False),
        "transfer_hook": [],
        "trusted_token": 0,
    }
    data.update(overrides)
    return data


def active_authority() -> dict[str, Any]:
    return _authority(True)


def solana_fee(rate: str) -> dict[str, Any]:
    return {"current_fee_rate": {"fee_rate": rate, "maximum_fee": "1000"}, "scheduled_fee_rate": []}


def _hash(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def seed_api_key(db_path: str, api_key: str = API_KEY, credits: int = 10, client: str = API_KEY_CLIENT) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute(
            "INSERT OR REPLACE INTO api_keys "
            "(key_hash, key_prefix, cliente, creditos, provider, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'test', ?, ?)",
            (_hash(api_key), api_key[:12], client, credits, now, now),
        )


def set_credits(db_path: str, credits: int, api_key: str = API_KEY) -> None:
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("UPDATE api_keys SET creditos = ? WHERE key_hash = ?", (credits, _hash(api_key)))


def credits_of(db_path: str, api_key: str = API_KEY) -> int:
    with closing(sqlite3.connect(db_path)) as db:
        row = db.execute("SELECT creditos FROM api_keys WHERE key_hash = ?", (_hash(api_key),)).fetchone()
    assert row is not None, "la API key de prueba no existe"
    return int(row[0])


def deactivate_api_key(db_path: str, api_key: str = API_KEY) -> None:
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("UPDATE api_keys SET is_active = 0 WHERE key_hash = ?", (_hash(api_key),))


def activate_api_key(db_path: str, api_key: str = API_KEY) -> None:
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("UPDATE api_keys SET is_active = 1 WHERE key_hash = ?", (_hash(api_key),))


def create_legacy_api_keys_table(db_path: str) -> None:
    """Esquema previo a SPEC-00 v1.3.0: `api_keys` sin la columna `is_active`."""
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute(
            "CREATE TABLE api_keys ("
            "key_hash TEXT PRIMARY KEY, key_prefix TEXT NOT NULL, cliente TEXT NOT NULL, "
            "creditos INTEGER NOT NULL, provider TEXT NOT NULL, "
            "created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )


def insert_charge(db_path: str, route: str, tx_ref: str) -> None:
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute(
            "INSERT INTO cobros (timestamp_utc, ruta, metodo, cliente, pagado_usd, tx_ref) "
            "VALUES (?, ?, 'x402_usdc', NULL, 0.25, ?)",
            (datetime.now(timezone.utc).isoformat(), route, tx_ref),
        )


def api_key_rows(db_path: str) -> list[dict[str, Any]]:
    with closing(sqlite3.connect(db_path)) as db:
        rows = db.execute(
            "SELECT key_hash, key_prefix, cliente, creditos, provider FROM api_keys ORDER BY created_at, key_hash"
        ).fetchall()
    return [
        {"key_hash": r[0], "key_prefix": r[1], "client": r[2], "credits": r[3], "provider": r[4]} for r in rows
    ]


def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def gemini_reply(text: str) -> dict[str, Any]:
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}]}


def gemini_json(payload: Any) -> dict[str, Any]:
    return gemini_reply(json.dumps(payload, ensure_ascii=False))


def charges(db_path: str) -> list[dict[str, Any]]:
    with closing(sqlite3.connect(db_path)) as db:
        rows = db.execute("SELECT ruta, metodo, cliente, pagado_usd, tx_ref FROM cobros ORDER BY id").fetchall()
    return [
        {"route": r[0], "method": r[1], "client": r[2], "amount_usd": r[3], "tx_ref": r[4]}
        for r in rows
    ]

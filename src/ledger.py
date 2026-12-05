"""Persistencia de créditos prepagos y cobros (SQLite, esquema compatible con el starter)."""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS api_keys (
        key_hash TEXT PRIMARY KEY,
        key_prefix TEXT NOT NULL,
        cliente TEXT NOT NULL,
        creditos INTEGER NOT NULL,
        provider TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cobros (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp_utc TEXT NOT NULL,
        ruta TEXT NOT NULL,
        metodo TEXT NOT NULL,
        cliente TEXT,
        pagado_usd REAL NOT NULL,
        tx_ref TEXT
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS cobros_tx_ref_unique
    ON cobros(tx_ref)
    WHERE tx_ref IS NOT NULL AND tx_ref != ''
    """,
    """
    CREATE TABLE IF NOT EXISTS auditorias_llm (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp_utc TEXT NOT NULL,
        request_id TEXT NOT NULL,
        aprobado INTEGER NOT NULL,
        score_confianza REAL NOT NULL,
        motor TEXT NOT NULL,
        latencia_ms INTEGER NOT NULL
    )
    """,
)

API_KEY_PREFIX = "sk_live_"
_KEY_PREFIX_LENGTH = 12

_INSERT_CHARGE = (
    "INSERT INTO cobros (timestamp_utc, ruta, metodo, cliente, pagado_usd, tx_ref) VALUES (?, ?, ?, ?, ?, ?)"
)


def hash_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ApiKeyAccount:
    key_hash: str
    client: str
    credits: int


class Ledger:
    def __init__(self, path: str) -> None:
        self._path = path

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._path, timeout=5.0)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        with self._connection() as db:
            for statement in _SCHEMA:
                db.execute(statement)

    def find_api_key(self, api_key: str) -> ApiKeyAccount | None:
        key_hash = hash_api_key(api_key)
        with self._connection() as db:
            row = db.execute(
                "SELECT cliente, creditos FROM api_keys WHERE key_hash = ?",
                (key_hash,),
            ).fetchone()
        if row is None:
            return None
        return ApiKeyAccount(key_hash=key_hash, client=row[0], credits=int(row[1]))

    def is_tx_used(self, tx_ref: str) -> bool:
        with self._connection() as db:
            row = db.execute("SELECT 1 FROM cobros WHERE tx_ref = ?", (tx_ref,)).fetchone()
        return row is not None

    def settle_credits(self, *, key_hash: str, client: str | None, route: str, credits: int, price_usdc: Decimal) -> bool:
        """Descuenta créditos y registra el cobro de forma atómica. False si el saldo no alcanza."""
        now = _now()
        with self._connection() as db:
            cursor = db.execute(
                "UPDATE api_keys SET creditos = creditos - ?, updated_at = ? WHERE key_hash = ? AND creditos >= ?",
                (credits, now, key_hash, credits),
            )
            if cursor.rowcount != 1:
                return False
            db.execute(_INSERT_CHARGE, (now, route, "api_key_credits", client, float(price_usdc), None))
        return True

    def settle_x402(self, *, route: str, tx_ref: str, price_usdc: Decimal) -> bool:
        """Registra el comprobante. False si ya había sido utilizado."""
        try:
            with self._connection() as db:
                db.execute(_INSERT_CHARGE, (_now(), route, "x402_usdc", None, float(price_usdc), tx_ref))
        except sqlite3.IntegrityError:
            return False
        return True

    def create_api_key(self, *, client: str, credits: int, provider: str) -> str:
        """Da de alta una API key y devuelve su valor en claro, que no se guarda ni debe registrarse."""
        api_key = API_KEY_PREFIX + secrets.token_hex(16)
        now = _now()
        with self._connection() as db:
            db.execute(
                "INSERT INTO api_keys (key_hash, key_prefix, cliente, creditos, provider, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (hash_api_key(api_key), api_key[:_KEY_PREFIX_LENGTH], client, credits, provider, now, now),
            )
        return api_key

    def record_audit(self, *, request_id: str, approved: bool, score: float, engine: str, latency_ms: int) -> None:
        with self._connection() as db:
            db.execute(
                "INSERT INTO auditorias_llm "
                "(timestamp_utc, request_id, aprobado, score_confianza, motor, latencia_ms) VALUES (?, ?, ?, ?, ?, ?)",
                (_now(), request_id, int(approved), score, engine, latency_ms),
            )

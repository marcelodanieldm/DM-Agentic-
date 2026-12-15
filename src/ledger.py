"""Persistencia de créditos prepagos y cobros (SQLite, esquema compatible con el starter)."""

from __future__ import annotations

import hashlib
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
        updated_at TEXT NOT NULL,
        is_active INTEGER NOT NULL DEFAULT 1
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
    CREATE TABLE IF NOT EXISTS ingresos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp_utc TEXT NOT NULL,
        fuente TEXT NOT NULL,
        referencia TEXT NOT NULL,
        monto TEXT NOT NULL,
        moneda TEXT NOT NULL,
        concepto TEXT NOT NULL,
        UNIQUE (fuente, referencia)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS fiat_orders (
        order_id TEXT PRIMARY KEY,
        key_hash TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
)

_KEY_PREFIX_LENGTH = 8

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
            columns = {row[1] for row in db.execute("PRAGMA table_info(api_keys)")}
            if "is_active" not in columns:
                db.execute("ALTER TABLE api_keys ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")

    def ping(self) -> None:
        with self._connection() as db:
            db.execute("SELECT 1").fetchone()

    def find_api_key(self, api_key: str) -> ApiKeyAccount | None:
        key_hash = hash_api_key(api_key)
        with self._connection() as db:
            row = db.execute(
                "SELECT cliente, creditos FROM api_keys WHERE key_hash = ? AND is_active = 1",
                (key_hash,),
            ).fetchone()
        if row is None:
            return None
        return ApiKeyAccount(key_hash=key_hash, client=row[0], credits=int(row[1]))

    def api_key_exists(self, api_key: str) -> bool:
        """True si la clave está registrada, activa o desactivada."""
        with self._connection() as db:
            row = db.execute("SELECT 1 FROM api_keys WHERE key_hash = ?", (hash_api_key(api_key),)).fetchone()
        return row is not None

    def is_api_key_active(self, key_hash: str) -> bool:
        with self._connection() as db:
            row = db.execute("SELECT 1 FROM api_keys WHERE key_hash = ? AND is_active = 1", (key_hash,)).fetchone()
        return row is not None

    def is_tx_used(self, tx_ref: str) -> bool:
        with self._connection() as db:
            row = db.execute("SELECT 1 FROM cobros WHERE tx_ref = ?", (tx_ref,)).fetchone()
        return row is not None

    def settle_credits(self, *, key_hash: str, client: str | None, route: str, credits: int, price_usdc: Decimal) -> bool:
        """Descuenta créditos y registra el cobro de forma atómica. False si el saldo no alcanza."""
        now = _now()
        with self._connection() as db:
            cursor = db.execute(
                "UPDATE api_keys SET creditos = creditos - ?, updated_at = ? "
                "WHERE key_hash = ? AND creditos >= ? AND is_active = 1",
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

    def register_api_key(self, *, api_key: str, client: str, credits: int, provider: str) -> bool:
        """Da de alta una API key emitida por un tercero. False si ya existía; en ese caso no cambia el saldo."""
        now = _now()
        with self._connection() as db:
            cursor = db.execute(
                "INSERT OR IGNORE INTO api_keys "
                "(key_hash, key_prefix, cliente, creditos, provider, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (hash_api_key(api_key), api_key[:_KEY_PREFIX_LENGTH], client, credits, provider, now, now),
            )
            return cursor.rowcount == 1

    def income_exists(self, source: str, reference: str) -> bool:
        with self._connection() as db:
            row = db.execute(
                "SELECT 1 FROM ingresos WHERE fuente = ? AND referencia = ?", (source, reference)
            ).fetchone()
        return row is not None

    def record_income(
        self, *, source: str, reference: str, amount: Decimal, currency: str, concept: str
    ) -> bool:
        """Registra un cobro recibido (spec 25). False si esa referencia ya estaba registrada."""
        try:
            with self._connection() as db:
                db.execute(
                    "INSERT INTO ingresos (timestamp_utc, fuente, referencia, monto, moneda, concepto) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (_now(), source, reference, str(amount), currency, concept),
                )
        except sqlite3.IntegrityError:
            return False
        return True

    def fiat_order_exists(self, order_id: str) -> bool:
        with self._connection() as db:
            row = db.execute("SELECT 1 FROM fiat_orders WHERE order_id = ?", (order_id,)).fetchone()
        return row is not None

    def register_fiat_order(self, *, order_id: str, api_key: str, client: str, credits: int, provider: str) -> bool:
        """Da de alta la clave de un pedido pagado y marca el pedido como atendido, en una sola transacción.

        False si el pedido ya estaba registrado; en ese caso no se crea ni se cambia nada.
        """
        now = _now()
        key_hash = hash_api_key(api_key)
        try:
            with self._connection() as db:
                db.execute(
                    "INSERT INTO fiat_orders (order_id, key_hash, created_at) VALUES (?, ?, ?)",
                    (order_id, key_hash, now),
                )
                db.execute(
                    "INSERT OR IGNORE INTO api_keys "
                    "(key_hash, key_prefix, cliente, creditos, provider, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (key_hash, api_key[:_KEY_PREFIX_LENGTH], client, credits, provider, now, now),
                )
        except sqlite3.IntegrityError:
            return False
        return True

"""SQLite ledger: prepaid keys, charges and used payment authorizations."""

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
    CREATE TABLE IF NOT EXISTS paywall_keys (
        key_hash TEXT PRIMARY KEY,
        key_prefix TEXT NOT NULL,
        client TEXT NOT NULL,
        credits INTEGER NOT NULL,
        provider TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS paywall_charges (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        at TEXT NOT NULL,
        tool TEXT NOT NULL,
        method TEXT NOT NULL,
        client TEXT,
        usdc TEXT NOT NULL,
        credits INTEGER NOT NULL,
        tx_ref TEXT
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS paywall_charges_tx_ref
    ON paywall_charges(tx_ref) WHERE tx_ref IS NOT NULL
    """,
    """
    CREATE TABLE IF NOT EXISTS paywall_payments (
        fingerprint TEXT PRIMARY KEY,
        tx_ref TEXT,
        at TEXT NOT NULL
    )
    """,
)

KEY_PREFIX = "pw_"


def hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class Account:
    key_hash: str
    client: str
    credits: int


@dataclass(frozen=True)
class ToolUsage:
    tool: str
    calls: int
    usdc: Decimal
    credits: int
    x402_calls: int
    credit_calls: int


class Ledger:
    def __init__(self, path: str) -> None:
        self.path = path
        with self._db() as db:
            for statement in _SCHEMA:
                db.execute(statement)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=5.0)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    # ------------------------------------------------------------------ keys
    def issue_key(self, client: str, credits: int) -> str:
        """Creates a prepaid key and returns it. Only its hash is stored."""
        if credits < 0:
            raise ValueError("credits must be 0 or more")
        api_key = KEY_PREFIX + secrets.token_hex(24)
        self.register_key(api_key, client=client, credits=credits, provider="local")
        return api_key

    def register_key(self, api_key: str, *, client: str, credits: int, provider: str) -> bool:
        now = _now()
        with self._db() as db:
            cursor = db.execute(
                "INSERT OR IGNORE INTO paywall_keys (key_hash, key_prefix, client, credits, provider, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (hash_key(api_key), api_key[:8], client, credits, provider, now, now),
            )
            return cursor.rowcount == 1

    def key_exists(self, api_key: str) -> bool:
        with self._db() as db:
            return db.execute("SELECT 1 FROM paywall_keys WHERE key_hash = ?", (hash_key(api_key),)).fetchone() is not None

    def find_key(self, api_key: str) -> Account | None:
        key_hash = hash_key(api_key)
        with self._db() as db:
            row = db.execute(
                "SELECT client, credits FROM paywall_keys WHERE key_hash = ? AND active = 1", (key_hash,)
            ).fetchone()
        return None if row is None else Account(key_hash=key_hash, client=row[0], credits=int(row[1]))

    def add_credits(self, api_key: str, credits: int) -> bool:
        with self._db() as db:
            cursor = db.execute(
                "UPDATE paywall_keys SET credits = credits + ?, updated_at = ? WHERE key_hash = ?",
                (credits, _now(), hash_key(api_key)),
            )
            return cursor.rowcount == 1

    def deactivate_key(self, api_key: str) -> bool:
        with self._db() as db:
            cursor = db.execute(
                "UPDATE paywall_keys SET active = 0, updated_at = ? WHERE key_hash = ?", (_now(), hash_key(api_key))
            )
            return cursor.rowcount == 1

    # --------------------------------------------------------------- charges
    def is_payment_used(self, fingerprint: str) -> bool:
        with self._db() as db:
            return db.execute(
                "SELECT 1 FROM paywall_payments WHERE fingerprint = ?", (fingerprint,)
            ).fetchone() is not None

    def settle_credits(self, *, key_hash: str, client: str, tool: str, credits: int, usdc: Decimal) -> bool:
        """Debits credits and records the charge atomically. False if the balance is short."""
        now = _now()
        with self._db() as db:
            cursor = db.execute(
                "UPDATE paywall_keys SET credits = credits - ?, updated_at = ? "
                "WHERE key_hash = ? AND credits >= ? AND active = 1",
                (credits, now, key_hash, credits),
            )
            if cursor.rowcount != 1:
                return False
            db.execute(
                "INSERT INTO paywall_charges (at, tool, method, client, usdc, credits, tx_ref) VALUES (?, ?, ?, ?, ?, ?, NULL)",
                (now, tool, "credits", client, str(usdc), credits),
            )
        return True

    def settle_x402(self, *, tool: str, fingerprint: str, tx_ref: str | None, usdc: Decimal) -> bool:
        """Records a payment and its charge. False if the authorization or the transaction was already used.

        `tx_ref` is None when the settlement could not be confirmed: reconcile those by hand.
        """
        now = _now()
        try:
            with self._db() as db:
                db.execute("INSERT INTO paywall_payments (fingerprint, tx_ref, at) VALUES (?, ?, ?)",
                           (fingerprint, tx_ref, now))
                db.execute(
                    "INSERT INTO paywall_charges (at, tool, method, client, usdc, credits, tx_ref) VALUES (?, ?, ?, NULL, ?, 0, ?)",
                    (now, tool, "x402", str(usdc), tx_ref),
                )
        except sqlite3.IntegrityError:
            return False
        return True

    def usage(self, since: str | None = None) -> list[ToolUsage]:
        """Calls and revenue per tool, optionally since an ISO date or timestamp."""
        query = "SELECT tool, method, usdc, credits FROM paywall_charges"
        params: tuple = ()
        if since:
            query += " WHERE at >= ?"
            params = (since,)
        totals: dict[str, list] = {}
        with self._db() as db:
            for tool, method, usdc, credits in db.execute(query, params):
                row = totals.setdefault(tool, [0, Decimal("0"), 0, 0, 0])
                row[0] += 1
                row[1] += Decimal(usdc)
                row[2] += int(credits)
                row[3 if method == "x402" else 4] += 1
        return [
            ToolUsage(tool=tool, calls=r[0], usdc=r[1], credits=r[2], x402_calls=r[3], credit_calls=r[4])
            for tool, r in sorted(totals.items(), key=lambda item: (-item[1][1], item[0]))
        ]

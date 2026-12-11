"""Registro de gastos por clave y agente (specs/22-spend-limits.spec.md)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime

_SCHEMA = """
CREATE TABLE IF NOT EXISTS spend_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key_hash TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    merchant TEXT NOT NULL,
    category TEXT NOT NULL,
    amount_usd REAL NOT NULL,
    day TEXT NOT NULL,
    month TEXT NOT NULL,
    payment_ref TEXT,
    decision_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS spend_log_key_month ON spend_log (key_hash, month);
CREATE UNIQUE INDEX IF NOT EXISTS spend_log_ref ON spend_log (key_hash, payment_ref) WHERE payment_ref IS NOT NULL;
"""


@dataclass(frozen=True)
class Totals:
    today: float
    month: float
    category_month: float
    team_month: float
    merchant_seen: bool


class SpendStore:
    def __init__(self, path: str) -> None:
        self.path = path
        with self._db() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Escritura exclusiva: la lectura de totales y el registro no se intercalan con otra consulta."""
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    @staticmethod
    def find_ref(db: sqlite3.Connection, key_hash: str, payment_ref: str) -> sqlite3.Row | None:
        return db.execute("SELECT * FROM spend_log WHERE key_hash = ? AND payment_ref = ?",
                          (key_hash, payment_ref)).fetchone()

    @staticmethod
    def totals(db: sqlite3.Connection, key_hash: str, agent_id: str, category: str, merchant: str,
               now: datetime) -> Totals:
        day, month = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")

        def one(sql: str, *args) -> float:
            return float(db.execute(sql, args).fetchone()[0] or 0)

        base = "SELECT SUM(amount_usd) FROM spend_log WHERE key_hash = ? AND month = ?"
        return Totals(
            today=one(base + " AND agent_id = ? AND day = ?", key_hash, month, agent_id, day),
            month=one(base + " AND agent_id = ?", key_hash, month, agent_id),
            category_month=one(base + " AND agent_id = ? AND category = ?", key_hash, month, agent_id, category),
            team_month=one(base, key_hash, month),
            merchant_seen=db.execute(
                "SELECT 1 FROM spend_log WHERE key_hash = ? AND agent_id = ? AND merchant = ? LIMIT 1",
                (key_hash, agent_id, merchant)).fetchone() is not None,
        )

    @staticmethod
    def record(db: sqlite3.Connection, *, key_hash: str, agent_id: str, merchant: str, category: str,
               amount_usd: float, payment_ref: str | None, decision_id: str, now: datetime) -> None:
        db.execute(
            "INSERT INTO spend_log (key_hash, agent_id, merchant, category, amount_usd, day, month, payment_ref, "
            "decision_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (key_hash, agent_id, merchant, category, amount_usd, now.strftime("%Y-%m-%d"), now.strftime("%Y-%m"),
             payment_ref, decision_id, now.isoformat()),
        )

    def summary(self, key_hash: str, month: str, day: str) -> list[dict]:
        with self._db() as db:
            rows = db.execute(
                "SELECT agent_id, SUM(amount_usd) AS month_total, COUNT(*) AS n, "
                "SUM(CASE WHEN day = ? THEN amount_usd ELSE 0 END) AS today_total "
                "FROM spend_log WHERE key_hash = ? AND month = ? GROUP BY agent_id ORDER BY month_total DESC",
                (day, key_hash, month)).fetchall()
            out = []
            for row in rows:
                merchants = db.execute(
                    "SELECT merchant FROM spend_log WHERE key_hash = ? AND month = ? AND agent_id = ? "
                    "GROUP BY merchant ORDER BY SUM(amount_usd) DESC LIMIT 3",
                    (key_hash, month, row["agent_id"])).fetchall()
                out.append({"agent_id": row["agent_id"], "spent_month_usd": round(row["month_total"], 2),
                            "spent_today_usd": round(row["today_total"], 2), "payments_month": row["n"],
                            "top_merchants": [m[0] for m in merchants]})
            return out

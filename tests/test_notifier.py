"""Pruebas de specs/25-income-notifier.spec.md."""

from __future__ import annotations

import sqlite3
import time

import pytest

from notifier import watcher as w
from src.ledger import Ledger

HUB, ACP, BUYER = "0x" + "Ab" * 20, "0x" + "cd" * 20, "0x" + "12" * 20
SOL = "So1Owner1111111111111111111111111111"


def transfer(sender, to, units, tx="0xaa", block=1005, index=0):
    pad = lambda a: "0x" + a[2:].lower().rjust(64, "0")  # noqa: E731
    return {"topics": [w.TRANSFER_TOPIC, pad(sender), pad(to)], "data": hex(units), "transactionHash": tx,
            "blockNumber": hex(block), "logIndex": hex(index)}


@pytest.fixture
def env(tmp_path):
    return {"WALLET_USDC_BASE": HUB, "ACP_WALLET_ADDRESS": ACP, "NOTIFIER_DB": str(tmp_path / "n.db"),
            "GATEWAY_DB": str(tmp_path / "g.db"), "INCOME_TELEGRAM_BOT_TOKEN": "t"}


@pytest.fixture
def sent(monkeypatch):
    messages = []
    monkeypatch.setattr(w.Watcher, "send", lambda self, text: messages.append(text))
    return messages


def chain(monkeypatch, logs, head=1010, limit=10_000):
    calls = []

    def fake(url, method, params):
        if method == "eth_blockNumber":
            return hex(head)
        start, end = int(params[0]["fromBlock"], 16), int(params[0]["toBlock"], 16)
        if end - start + 1 > limit:
            raise w.SourceError("rango")
        calls.append((start, end))
        return [entry for entry in logs if start <= int(entry["blockNumber"], 16) <= end]

    monkeypatch.setattr(w, "rpc", fake)
    return calls


def link(watcher, chat=7):
    watcher._command({"chat": {"type": "private", "id": chat}, "text": "/start"})


def test_base_income_is_notified_once(env, sent, monkeypatch):
    watcher = w.Watcher(env)
    watcher.set("base_block", 1000)
    chain(monkeypatch, [transfer(BUYER, ACP, 100_000), transfer(HUB, ACP, 5_000_000, "0xbb"), transfer(BUYER, HUB, 0, "0xcc")])
    watcher.check("base")
    link(watcher)
    watcher.flush()
    watcher.set("base_block", 1000)
    watcher.check("base")
    watcher.flush()
    income = [m for m in sent if "Ingreso" in m]
    assert len(income) == 1 and "0,10 USDC" in income[0] and "Vendedor en Virtuals" in income[0]


def test_first_run_starts_at_head(env, sent, monkeypatch):
    watcher = w.Watcher(env)
    chain(monkeypatch, [transfer(BUYER, HUB, 1_000_000, block=900)])
    watcher.check("base")
    assert watcher.get("base_block") == "1005"
    assert watcher.db.execute("SELECT COUNT(*) FROM ingresos").fetchone()[0] == 0


def test_shrinks_range_and_covers_every_block(env, monkeypatch):
    watcher = w.Watcher(env)
    watcher.set("base_block", 0)
    calls = chain(monkeypatch, [], head=505, limit=100)
    watcher.check("base")
    assert calls[0][0] == 1 and calls[-1][1] == 500
    assert all(a[1] + 1 == b[0] for a, b in zip(calls, calls[1:]))


def test_failure_keeps_cursor_and_alerts_after_an_hour(env, sent, monkeypatch):
    watcher = w.Watcher(env)
    watcher.set("base_block", 1000)
    link(watcher)

    def broken(*_):
        raise w.SourceError("HTTP 500")

    monkeypatch.setattr(w, "rpc", broken)
    watcher.check("base")
    watcher.flush()
    assert watcher.get("base_block") == "1000" and len(sent) == 1
    watcher.set("fail:base", time.time() - 4000)
    watcher.flush()
    watcher.flush()
    assert sum("Hace más de una hora" in m for m in sent) == 1
    chain(monkeypatch, [])
    watcher.check("base")
    watcher.flush()
    assert "Volví a consultar base" in sent[-1]


def test_telegram_failure_keeps_income_pending(env, monkeypatch):
    watcher = w.Watcher(env)
    watcher.set("chat", 7)
    watcher.add_income("x", int(time.time()), "A", "o", 1, "USDC", "d", "l")

    def broken(self, text):
        raise w.SourceError("HTTP 500")

    monkeypatch.setattr(w.Watcher, "send", broken)
    with pytest.raises(w.SourceError):
        watcher.flush()
    assert watcher.db.execute("SELECT avisado FROM ingresos").fetchone()[0] == 0


def test_only_first_private_chat_is_linked(env, sent):
    watcher = w.Watcher(env)
    watcher._command({"chat": {"type": "group", "id": 1}, "text": "/start"})
    link(watcher, 7)
    link(watcher, 8)
    watcher._command({"chat": {"type": "private", "id": 8}, "text": "/informe"})
    assert watcher.get("chat") == "7" and len(sent) == 1


def test_solana_income(env, monkeypatch):
    watcher = w.Watcher({**env, "WALLET_USDC_SOLANA": SOL})
    now = int(time.time())
    amount = lambda owner, n: {"mint": watcher.usdc_solana, "owner": owner, "uiTokenAmount": {"amount": str(n)}}  # noqa: E731
    answers = {
        "getTokenAccountsByOwner": {"value": [{"pubkey": "ata"}]},
        "getSignaturesForAddress": [{"signature": "new", "err": None, "blockTime": now + 5},
                                    {"signature": "old", "err": None, "blockTime": now - 9999}],
        "getTransaction": {"meta": {"preTokenBalances": [amount("buyer", 900_000)],
                                    "postTokenBalances": [amount("buyer", 400_000), amount(SOL, 500_000)]}},
    }
    monkeypatch.setattr(w, "rpc", lambda url, method, params: answers[method])
    watcher.check("solana")
    assert watcher.db.execute("SELECT ref, monto, detalle FROM ingresos").fetchall() == [
        (f"solana:new:{SOL}", 0.5, "De buyer")]
    assert watcher.get("solana:ata") == "new"


def test_polar_notifies_only_new_paid_orders(env, sent, monkeypatch):
    watcher = w.Watcher({**env, "POLAR_ACCESS_TOKEN": "p"})
    order = lambda i, status="paid": {"id": i, "status": status, "net_amount": 2900, "currency": "usd",  # noqa: E731
                                      "created_at": "2026-12-15T12:00:00Z", "product": {"name": "Créditos"}}
    orders = [order("1")]
    monkeypatch.setattr(w, "http_json", lambda *a, **k: {"items": orders})
    link(watcher)
    watcher.check("polar")
    orders += [order("2"), order("3", "pending")]
    watcher.check("polar")
    watcher.flush()
    income = [m for m in sent if "Ingreso" in m]
    assert len(income) == 1 and "29,00 USD" in income[0]


def test_report_reads_gateway_and_is_sent_once_per_period(env, sent):
    ledger = Ledger(env["GATEWAY_DB"])
    ledger.initialize()
    ledger.record_activity(route="/v1/x", outcome="sin_pago")
    ledger.record_activity(route="/v1/x", outcome="sin_pago")
    ledger.record_activity(route="/v1/x", outcome="cobrado")
    watcher = w.Watcher(env)
    assert "/v1/x: 3 pedidos, 1 pagos" in watcher.report_text()
    link(watcher)
    watcher.flush()
    assert len(sent) == 1
    watcher.set("report", "2000-01-1")
    watcher._flush_report()
    watcher._flush_report()
    assert sum("Actividad" in m for m in sent) <= 1


def test_report_survives_old_gateway_database(env):
    sqlite3.connect(env["GATEWAY_DB"]).close()
    assert w.Watcher(env).snapshot()["error_hub"] == "OperationalError"


@pytest.mark.parametrize(("value", "text"), [(0.1, "0,10"), (29, "29,00"), (1234.5, "1.234,50"), (0.015, "0,015")])
def test_money(value, text):
    assert w.money(value) == text


async def test_gateway_counts_activity(client, db_path):
    response = await client.post("/v1/spend/check", json={})
    with sqlite3.connect(db_path) as db:
        rows = db.execute("SELECT ruta, cantidad FROM actividad").fetchall()
    assert response.status_code >= 400 and rows == [("/v1/spend/check", 1)]

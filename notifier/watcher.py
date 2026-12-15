"""Avisa por Telegram cada ingreso de los agentes y resume su actividad (specs/25-income-notifier.spec.md).

Solo lectura: usa direcciones públicas, no maneja claves privadas ni puede mover fondos. Sin dependencias externas.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Any

log = logging.getLogger("notifier")

TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
ART = timezone(timedelta(hours=-3))
USDC_UNITS = 1_000_000
MIN_UNITS = 1_000  # 0,001 USDC: descarta transferencias vacías usadas para estafas
CONFIRMATIONS = 5
MAX_RANGE, MIN_RANGE = 1000, 10
MAX_STEPS = 60  # tramos de bloques por vuelta, para ponerse al día de a poco
POLL_SECONDS = 60
POLAR_SECONDS = 300
SNAPSHOT_SECONDS = 6 * 3600
ALERT_AFTER = 3600
REPORT_DAYS, REPORT_HOUR = (1, 16), 9

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ingresos (
    ref TEXT PRIMARY KEY, ts INTEGER NOT NULL, agente TEXT NOT NULL, origen TEXT NOT NULL,
    monto REAL NOT NULL, moneda TEXT NOT NULL, detalle TEXT NOT NULL, enlace TEXT NOT NULL,
    avisado INTEGER NOT NULL DEFAULT 0
);
"""


class SourceError(Exception):
    """Una fuente externa falló. El mensaje nunca incluye la URL, que puede llevar el token."""


def http_json(url: str, body: Any = None, headers: dict[str, str] | None = None, timeout: float = 15.0) -> Any:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json", "User-Agent": "dm-agentic-notifier/1.0", **(headers or {})}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise SourceError(f"HTTP {exc.code}") from None
    except (OSError, ValueError) as exc:
        raise SourceError(type(exc).__name__) from None


def rpc(url: str, method: str, params: list[Any]) -> Any:
    payload = http_json(url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    if not isinstance(payload, dict) or payload.get("error") is not None or "result" not in payload:
        raise SourceError(f"{method}: respuesta inválida")
    return payload["result"]


def parse_wallets(env: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    """Billeteras a vigilar: {dirección: agente} para Base (en minúsculas) y para Solana."""
    base: dict[str, str] = {}
    solana: dict[str, str] = {}

    def add(address: str, name: str) -> None:
        address = address.strip()
        if not address:
            return
        is_base = address.startswith("0x")
        if is_base and len(address) != 42:
            log.error("Billetera ignorada, no es una dirección válida: %s", name)
            return
        target, key = (base, address.lower()) if is_base else (solana, address)
        target[key] = f"{target[key]} / {name}" if key in target else name

    add(env.get("WALLET_USDC_BASE", ""), "DM Agentic Hub (API)")
    add(env.get("WALLET_USDC_SOLANA", ""), "DM Agentic Hub (API)")
    add(env.get("ACP_WALLET_ADDRESS", ""), "Vendedor en Virtuals")
    for item in env.get("INCOME_EXTRA_WALLETS", "").split(","):
        name, separator, address = item.partition("=")
        if separator:
            add(address, name.strip())
    return base, solana


def short(address: str) -> str:
    return f"{address[:6]}…{address[-4:]}" if len(address) > 12 else address


def money(value: float) -> str:
    text = f"{value:,.6f}".rstrip("0")
    whole, _, cents = text.partition(".")
    return whole.replace(",", ".") + "," + cents.ljust(2, "0")


class Watcher:
    def __init__(self, env: dict[str, str]) -> None:
        self.env = env
        self.base_wallets, self.solana_wallets = parse_wallets(env)
        self.token = env.get("INCOME_TELEGRAM_BOT_TOKEN", "").strip()
        self.polar_token = env.get("POLAR_ACCESS_TOKEN", "").strip()
        self.base_rpc = env.get("BASE_RPC_URL") or "https://mainnet.base.org"
        self.solana_rpc = env.get("SOLANA_RPC_URL") or "https://api.mainnet-beta.solana.com"
        self.usdc_base = env.get("BASE_USDC_CONTRACT") or "0x833589fCD6eDb6E08f4c7C32D4f71b54bda02913"
        self.usdc_solana = env.get("SOLANA_USDC_MINT") or "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
        self.gateway_db = env.get("GATEWAY_DB", "/data/agentic_gateway.db")
        self.range = MAX_RANGE
        self.db = sqlite3.connect(env.get("NOTIFIER_DB", "/state/notifier.db"))
        self.db.executescript(SCHEMA)
        if self.get("started") is None:
            self.set("started", int(time.time()))
            self.db.commit()

    # --- estado -----------------------------------------------------------------
    def get(self, key: str) -> str | None:
        row = self.db.execute("SELECT v FROM kv WHERE k = ?", (key,)).fetchone()
        return row[0] if row else None

    def set(self, key: str, value: Any) -> None:
        self.db.execute("INSERT OR REPLACE INTO kv VALUES (?, ?)", (key, str(value)))

    def add_income(self, ref: str, ts: int, agent: str, origin: str, amount: float, currency: str,
                   detail: str, link: str, notified: int = 0) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO ingresos VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ref, ts, agent, origin, amount, currency, detail, link, notified),
        )

    # --- fuentes ----------------------------------------------------------------
    def check_base(self) -> None:
        if not self.base_wallets:
            return
        head = int(rpc(self.base_rpc, "eth_blockNumber", []), 16) - CONFIRMATIONS
        cursor = self.get("base_block")
        if cursor is None:
            self.set("base_block", head)
            self.db.commit()
            return
        start = int(cursor) + 1
        recipients = ["0x" + wallet[2:].rjust(64, "0") for wallet in self.base_wallets]
        for _ in range(MAX_STEPS):
            if start > head:
                break
            end = min(start + self.range - 1, head)
            try:
                logs = rpc(self.base_rpc, "eth_getLogs", [{
                    "fromBlock": hex(start), "toBlock": hex(end), "address": self.usdc_base,
                    "topics": [TRANSFER_TOPIC, None, recipients],
                }])
            except SourceError:
                if self.range <= MIN_RANGE:
                    raise
                self.range = max(self.range // 4, MIN_RANGE)  # cada nodo admite un tramo distinto
                continue
            for entry in logs:
                self._base_transfer(entry, head)
            self.set("base_block", end)
            self.db.commit()
            start = end + 1

    def _base_transfer(self, entry: dict[str, Any], head: int) -> None:
        sender = "0x" + entry["topics"][1][-40:].lower()
        recipient = "0x" + entry["topics"][2][-40:].lower()
        units = int(entry["data"], 16)
        if entry.get("removed") or recipient not in self.base_wallets or sender in self.base_wallets or units < MIN_UNITS:
            return
        # Base produce un bloque cada 2 segundos; evita una consulta extra por transferencia.
        ts = int(time.time()) - 2 * (head + CONFIRMATIONS - int(entry["blockNumber"], 16))
        tx = entry["transactionHash"]
        self.add_income(f"base:{tx}:{int(entry['logIndex'], 16)}", ts, self.base_wallets[recipient], "USDC en Base",
                        units / USDC_UNITS, "USDC", f"De {short(sender)}", f"https://basescan.org/tx/{tx}")

    def check_solana(self) -> None:
        for owner, agent in self.solana_wallets.items():
            accounts = rpc(self.solana_rpc, "getTokenAccountsByOwner",
                           [owner, {"mint": self.usdc_solana}, {"encoding": "jsonParsed"}])["value"]
            for account in accounts:
                self._solana_account(owner, agent, account["pubkey"])

    def _solana_account(self, owner: str, agent: str, account: str) -> None:
        key = f"solana:{account}"
        cursor = self.get(key)
        pending: list[dict[str, Any]] = []
        before = None
        while True:
            options: dict[str, Any] = {"limit": 1000, "commitment": "finalized"}
            if cursor:
                options["until"] = cursor
            if before:
                options["before"] = before
            page = rpc(self.solana_rpc, "getSignaturesForAddress", [account, options])
            started = int(self.get("started") or 0)
            fresh = page if cursor else [s for s in page if (s.get("blockTime") or 0) >= started]
            pending += fresh
            if len(page) < 1000 or len(fresh) < len(page):
                break
            before = page[-1]["signature"]
        for item in reversed(pending):
            if item.get("err") is None:
                self._solana_transfer(owner, agent, item)
            self.set(key, item["signature"])
            self.db.commit()

    def _solana_transfer(self, owner: str, agent: str, item: dict[str, Any]) -> None:
        signature = item["signature"]
        tx = rpc(self.solana_rpc, "getTransaction", [signature, {
            "encoding": "jsonParsed", "maxSupportedTransactionVersion": 0, "commitment": "finalized"}])
        if tx is None:
            raise SourceError("getTransaction: todavía no disponible")
        deltas: dict[str, int] = {}
        for field, sign in (("preTokenBalances", -1), ("postTokenBalances", 1)):
            for balance in tx["meta"].get(field) or []:
                if balance.get("mint") == self.usdc_solana and balance.get("owner"):
                    deltas[balance["owner"]] = (
                        deltas.get(balance["owner"], 0) + sign * int(balance["uiTokenAmount"]["amount"]))
        received = deltas.get(owner, 0)
        sender = min(deltas, key=lambda o: deltas[o], default="")
        if received < MIN_UNITS or sender in self.solana_wallets and sender != owner:
            return
        self.add_income(f"solana:{signature}:{owner}", item.get("blockTime") or int(time.time()), agent,
                        "USDC en Solana", received / USDC_UNITS, "USDC",
                        f"De {short(sender)}", f"https://solscan.io/tx/{signature}")

    def check_polar(self) -> None:
        if not self.polar_token:
            return
        base = (self.env.get("POLAR_API_BASE_URL") or "https://api.polar.sh").rstrip("/")
        orders = http_json(f"{base}/v1/orders/?sorting=-created_at&limit=100",
                           headers={"Authorization": f"Bearer {self.polar_token}"})["items"]
        first_run = self.get("polar_ready") is None
        for order in orders:
            if order.get("status") not in ("paid", "partially_refunded"):
                continue
            cents = order.get("net_amount") or 0
            if cents <= 0:
                continue
            created = datetime.fromisoformat(order["created_at"].replace("Z", "+00:00"))
            product = (order.get("product") or {}).get("name") or "Producto"
            # Las ventas anteriores a la puesta en marcha se guardan para el informe, sin avisar.
            self.add_income(f"polar:{order['id']}", int(created.timestamp()), "DM Agentic Hub (venta con tarjeta)",
                            "Polar", cents / 100, str(order.get("currency", "usd")).upper(), product,
                            "https://polar.sh/dashboard", int(first_run))
        self.set("polar_ready", 1)
        self.db.commit()

    # --- informe ----------------------------------------------------------------
    def snapshot(self, days: int = 15) -> dict[str, Any]:
        """Datos agregados, sin claves ni nombres de clientes."""
        now = datetime.now(timezone.utc)
        since = now - timedelta(days=days)
        agents = sorted({*self.base_wallets.values(), *self.solana_wallets.values()})
        income: dict[str, Any] = {name: {"pagos": 0, "montos": {}} for name in agents}
        for agent, currency, count, total in self.db.execute(
            "SELECT agente, moneda, COUNT(*), SUM(monto) FROM ingresos WHERE ts >= ? GROUP BY agente, moneda",
            (int(since.timestamp()),),
        ):
            item = income.setdefault(agent, {"pagos": 0, "montos": {}})
            item["pagos"] += count
            item["montos"][currency] = round(total, 6)
        started = datetime.fromtimestamp(int(self.get("started") or 0), timezone.utc)
        result: dict[str, Any] = {
            "generado": now.isoformat(timespec="seconds"), "dias": days,
            "vigilando_desde": started.isoformat(timespec="seconds"), "ingresos": income,
            "polar_conectado": bool(self.polar_token), "telegram_vinculado": self.get("chat") is not None,
            "fuentes_con_falla": [s for s in ("base", "solana", "polar") if self.get(f"fail:{s}")],
        }
        try:
            with closing(sqlite3.connect(f"file:{self.gateway_db}?mode=ro", uri=True, timeout=5)) as gateway:
                activity: dict[str, dict[str, int]] = {}
                for route, outcome, count in gateway.execute(
                    "SELECT ruta, resultado, SUM(cantidad) FROM actividad WHERE dia >= ? GROUP BY ruta, resultado",
                    (since.date().isoformat(),),
                ):
                    activity.setdefault(route, {})[outcome] = count
                result["actividad_por_servicio"] = activity
                result["cobros_por_servicio"] = [
                    {"servicio": route, "metodo": method, "cantidad": count, "usd": round(total, 4)}
                    for route, method, count, total in gateway.execute(
                        "SELECT ruta, metodo, COUNT(*), SUM(pagado_usd) FROM cobros WHERE timestamp_utc >= ? "
                        "GROUP BY ruta, metodo", (since.isoformat(),))
                ]
        except sqlite3.Error as exc:
            result["error_hub"] = type(exc).__name__
        return result

    def report_text(self) -> str:
        data = self.snapshot()
        lines = [f"📊 Actividad de tus agentes, últimos {data['dias']} días"]
        started = datetime.fromisoformat(data["vigilando_desde"])
        if started > datetime.now(timezone.utc) - timedelta(days=data["dias"]):
            lines.append(f"(datos desde el {started.astimezone(ART):%d/%m})")
        lines.append("\n💵 Ingresos")
        for agent, item in data["ingresos"].items():
            amounts = " + ".join(f"{money(v)} {c}" for c, v in item["montos"].items()) or "sin ingresos"
            lines.append(f"• {agent}: {amounts}" + (f" ({item['pagos']} pagos)" if item["pagos"] else ""))
        if not data["polar_conectado"]:
            lines.append("• Ventas con tarjeta (Polar): sin conectar")
        lines.append("\n⚙️ Uso por servicio")
        services = data.get("actividad_por_servicio", {})
        ranked = sorted(services.items(), key=lambda pair: (-_paid(pair[1]), -sum(pair[1].values())))
        for route, counts in ranked[:15]:
            lines.append(f"• {route}: {sum(counts.values())} pedidos, {_paid(counts)} pagos")
        if not services:
            lines.append("• Sin datos del Hub" if "error_hub" in data else "• Sin pedidos registrados")
        if data["fuentes_con_falla"]:
            lines.append("\n⚠️ Sin poder consultar ahora: " + ", ".join(data["fuentes_con_falla"]))
        return "\n".join(lines)

    # --- Telegram ---------------------------------------------------------------
    def telegram(self, method: str, body: dict[str, Any], timeout: float = 15.0) -> Any:
        payload = http_json(f"https://api.telegram.org/bot{self.token}/{method}", body, timeout=timeout)
        if not payload.get("ok"):
            raise SourceError(f"Telegram {method} rechazado")
        return payload["result"]

    def send(self, text: str) -> None:
        self.telegram("sendMessage", {
            "chat_id": int(self.get("chat") or 0), "text": text[:4000],
            "link_preview_options": {"is_disabled": True}})

    def flush(self) -> None:
        if not self.token or self.get("chat") is None:
            return
        rows = self.db.execute("SELECT ref, ts, agente, origen, monto, moneda, detalle, enlace FROM ingresos "
                               "WHERE avisado = 0 ORDER BY ts LIMIT 20").fetchall()
        for ref, ts, agent, origin, amount, currency, detail, link in rows:
            when = datetime.fromtimestamp(ts, ART)
            self.send(f"💰 Ingreso: {money(amount)} {currency}\nAgente: {agent}\nVía: {origin}\n{detail}\n"
                      f"{when:%d/%m %H:%M} (hora argentina)\n{link}")
            self.db.execute("UPDATE ingresos SET avisado = 1 WHERE ref = ?", (ref,))
            self.db.commit()
        self._flush_alerts()
        self._flush_report()

    def _flush_alerts(self) -> None:
        for source in ("base", "solana", "polar"):
            failing, alerted = self.get(f"fail:{source}"), self.get(f"alert:{source}")
            if failing and not alerted and time.time() - float(failing) > ALERT_AFTER:
                self.send(f"⚠️ Hace más de una hora que no puedo consultar {source}. Sigo intentando; "
                          "los ingresos de ese período te los aviso cuando vuelva.")
                self.set(f"alert:{source}", 1)
            elif alerted and not failing:
                self.send(f"✅ Volví a consultar {source} con normalidad.")
                self.db.execute("DELETE FROM kv WHERE k = ?", (f"alert:{source}",))
            self.db.commit()

    def _flush_report(self) -> None:
        now = datetime.now(ART)
        period = f"{now:%Y-%m}-{16 if now.day >= 16 else 1}"
        last = self.get("report")
        if last is None:  # recién vinculado: el primero sale en la próxima fecha
            self.set("report", period)
        elif last != period and (now.day not in REPORT_DAYS or now.hour >= REPORT_HOUR):
            self.send(self.report_text())
            self.set("report", period)
        self.db.commit()

    def poll_commands(self, timeout: int) -> None:
        updates = self.telegram("getUpdates", {
            "offset": int(self.get("offset") or 0), "timeout": timeout, "allowed_updates": ["message"]}, timeout + 10)
        for update in updates:
            self.set("offset", update["update_id"] + 1)
            self.db.commit()
            self._command(update.get("message") or {})

    def _command(self, message: dict[str, Any]) -> None:
        chat = message.get("chat") or {}
        text = str(message.get("text") or "").split("@")[0].strip().lower()
        if chat.get("type") != "private":
            return
        if self.get("chat") is None and text.startswith("/start"):
            # Se vincula una sola vez, con el primer /start; después ignora a cualquier otra persona.
            self.set("chat", chat["id"])
            self.db.commit()
            log.info("Telegram vinculado")
            self.send("✅ Listo. Te aviso acá cada ingreso de tus agentes.\n/informe: actividad de los últimos 15 días\n"
                      "/estado: qué estoy vigilando")
            return
        if str(chat.get("id")) != self.get("chat"):
            return
        if text == "/informe":
            self.send(self.report_text())
        elif text in ("/estado", "/start"):
            self.send(self.status_text())

    def status_text(self) -> str:
        wallets = [f"• {name}: {short(address)}" for address, name in
                   [*self.base_wallets.items(), *self.solana_wallets.items()]]
        failing = [s for s in ("base", "solana", "polar") if self.get(f"fail:{s}")]
        return "\n".join(["👀 Vigilando", *wallets,
                          "• Polar: " + ("conectado" if self.polar_token else "sin conectar"),
                          "Estado: " + ("falla en " + ", ".join(failing) if failing else "todo bien")])

    # --- bucle ------------------------------------------------------------------
    def check(self, source: str) -> None:
        try:
            getattr(self, f"check_{source}")()
        except (SourceError, KeyError, TypeError, ValueError, IndexError, AttributeError) as exc:
            self.db.rollback()
            if self.get(f"fail:{source}") is None:
                self.set(f"fail:{source}", time.time())
                log.warning("%s sin respuesta: %s", source, exc if isinstance(exc, SourceError) else type(exc).__name__)
        else:
            if self.get(f"fail:{source}") is not None:
                log.info("%s recuperado", source)
                self.db.execute("DELETE FROM kv WHERE k = ?", (f"fail:{source}",))
        self.db.commit()

    def run(self) -> None:
        log.info("Vigilando %d billeteras en Base y %d en Solana. Polar=%s Telegram=%s", len(self.base_wallets),
                 len(self.solana_wallets), "si" if self.polar_token else "no", "si" if self.token else "falta el token")
        due = {"chain": 0.0, "polar": 0.0, "snapshot": 0.0}
        last_error = ""
        while True:
            now = time.monotonic()
            if now >= due["chain"]:
                self.check("base")
                self.check("solana")
                due["chain"] = now + POLL_SECONDS
            if now >= due["polar"]:
                self.check("polar")
                due["polar"] = now + POLAR_SECONDS
            if now >= due["snapshot"]:
                log.info("INFORME_JSON %s", json.dumps(self.snapshot(), ensure_ascii=False))
                due["snapshot"] = now + SNAPSHOT_SECONDS
            if not self.token:
                time.sleep(POLL_SECONDS)
                continue
            try:
                self.flush()
                self.poll_commands(20)
                last_error = ""
            except SourceError as exc:
                if str(exc) != last_error:
                    log.warning("Telegram no respondió: %s", exc)
                last_error = str(exc)
                time.sleep(15)


def _paid(counts: dict[str, int]) -> int:
    return counts.get("cobrado", 0) + counts.get("acp", 0)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    Watcher(dict(os.environ)).run()

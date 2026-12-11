"""Monitoreo por suscripción: vigilancia de tokens y agentes con aviso por webhook (specs/19-watches.spec.md).

Se paga con créditos (X-API-Key): WATCH_PERIOD_CREDITS por cada período de 30 días y por cada vigilancia.
Un planificador dentro de la app revisa las vigilancias vencidas cada minuto y avisa solo cuando algo cambia.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.config import MAX_EXTERNAL_TIMEOUT_SECONDS
from src.errors import ResourceNotFoundError, UpstreamUnavailableError
from src.schemas.agent_trust import Chain
from src.schemas.gateway import ErrorResponse
from src.schemas.gateway import Network
from src.schemas.pre_trade import _ADDRESS_PATTERNS
from src.services.safe_fetch import SafeFetcher, _is_public, https_host

logger = logging.getLogger("dm_agentic.watches")

ROUTE = "/v1/watches"
WATCH_PERIOD_CREDITS = 100
WATCH_PERIOD_USD = Decimal("3.00")
WATCH_PERIOD = timedelta(days=30)
CHECK_INTERVAL = timedelta(hours=6)
MAX_ACTIVE_WATCHES = 10
SCORE_DELTA = 10
TICK_SECONDS = 60
WEBHOOK_TIMEOUT = 5.0

_SCHEMA = """
CREATE TABLE IF NOT EXISTS watches (
    id TEXT PRIMARY KEY,
    key_hash TEXT NOT NULL,
    client TEXT,
    kind TEXT NOT NULL,
    target TEXT NOT NULL,
    label TEXT,
    webhook_url TEXT NOT NULL,
    secret TEXT NOT NULL,
    status TEXT NOT NULL,
    auto_renew INTEGER NOT NULL,
    snapshot TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    next_check_at TEXT NOT NULL,
    last_checked_at TEXT,
    last_alert_at TEXT,
    alerts INTEGER NOT NULL DEFAULT 0,
    failures INTEGER NOT NULL DEFAULT 0
)
"""


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


# ----------------------------------------------------------------------------------------------- schemas

class WatchTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    network: Network | None = Field(default=None, description="For kind 'token': 'base' or 'solana'.")
    token_address: str | None = Field(default=None, description="For kind 'token'.")
    chain: Chain | None = Field(default=None, description="For kind 'agent': 'ethereum' or 'base'.")
    agent_id: int | None = Field(default=None, ge=0, le=2**63 - 1, description="For kind 'agent': ERC-8004 agentId.")


class WatchCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{
            "kind": "token",
            "target": {"network": "base", "token_address": "0x532f27101965dd16442E59d40670FaF5eBB142E4"},
            "webhook_url": "https://example.com/hooks/dm-agentic",
            "label": "BRETT",
        }]},
    )

    kind: Literal["token", "agent"] = Field(description="'token' watches the pre-trade scan; 'agent' the trust score.")
    target: WatchTarget
    webhook_url: str = Field(max_length=512, description="Public https URL that receives the alerts (POST, JSON).")
    label: str | None = Field(default=None, max_length=80)
    auto_renew: bool = Field(default=True, description="Renew every 30 days while the key has credits.")

    @model_validator(mode="after")
    def _check_target(self) -> WatchCreate:
        t = self.target
        if self.kind == "token":
            if t.network is None or t.token_address is None or t.chain is not None or t.agent_id is not None:
                raise ValueError("a token watch needs target.network and target.token_address only")
            if not _ADDRESS_PATTERNS[t.network].fullmatch(t.token_address):
                raise ValueError("target.token_address is not valid for that network")
        else:
            if t.chain is None or t.agent_id is None or t.network is not None or t.token_address is not None:
                raise ValueError("an agent watch needs target.chain and target.agent_id only")
        if https_host(self.webhook_url) is None:
            raise ValueError("webhook_url must be an https URL on port 443")
        return self


class WatchView(BaseModel):
    id: str
    kind: Literal["token", "agent"]
    target: dict[str, Any]
    label: str | None
    webhook_url: str
    status: Literal["active", "expired", "cancelled"]
    auto_renew: bool
    current: dict[str, Any] | None
    created_at: datetime
    expires_at: datetime
    next_check_at: datetime
    last_checked_at: datetime | None
    alerts_sent: int


class WatchCreated(WatchView):
    secret: str = Field(description="Shown once. Alerts carry X-DMA-Signature: sha256=HMAC-SHA256(secret, body).")
    credits_charged: int
    credits_left: int


class WatchList(BaseModel):
    watches: list[WatchView]
    period_credits: int = WATCH_PERIOD_CREDITS
    max_active: int = MAX_ACTIVE_WATCHES


# ------------------------------------------------------------------------------------------------- store

class WatchStore:
    def __init__(self, path: str) -> None:
        self.path = path
        with self._db() as db:
            db.execute(_SCHEMA)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=5.0)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def count_active(self, key_hash: str) -> int:
        with self._db() as db:
            return db.execute("SELECT COUNT(*) FROM watches WHERE key_hash = ? AND status = 'active'",
                              (key_hash,)).fetchone()[0]

    def insert(self, row: dict[str, Any]) -> None:
        cols = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        with self._db() as db:
            db.execute(f"INSERT INTO watches ({cols}) VALUES ({marks})", tuple(row.values()))

    def list_for(self, key_hash: str) -> list[sqlite3.Row]:
        with self._db() as db:
            return db.execute("SELECT * FROM watches WHERE key_hash = ? ORDER BY created_at DESC LIMIT 100",
                              (key_hash,)).fetchall()

    def get(self, watch_id: str) -> sqlite3.Row | None:
        with self._db() as db:
            return db.execute("SELECT * FROM watches WHERE id = ?", (watch_id,)).fetchone()

    def update(self, watch_id: str, **fields: Any) -> None:
        sets = ", ".join(f"{k} = ?" for k in fields)
        with self._db() as db:
            db.execute(f"UPDATE watches SET {sets} WHERE id = ?", (*fields.values(), watch_id))

    def due(self, now: datetime, limit: int = 20) -> list[sqlite3.Row]:
        with self._db() as db:
            return db.execute(
                "SELECT * FROM watches WHERE status = 'active' AND (next_check_at <= ? OR expires_at <= ?) "
                "ORDER BY next_check_at LIMIT ?", (_iso(now), _iso(now), limit)).fetchall()


def view(row: sqlite3.Row) -> dict[str, Any]:
    snapshot = json.loads(row["snapshot"]) if row["snapshot"] else None
    return dict(
        id=row["id"], kind=row["kind"], target=json.loads(row["target"]), label=row["label"],
        webhook_url=row["webhook_url"], status=row["status"], auto_renew=bool(row["auto_renew"]),
        current=snapshot, created_at=_parse(row["created_at"]), expires_at=_parse(row["expires_at"]),
        next_check_at=_parse(row["next_check_at"]),
        last_checked_at=_parse(row["last_checked_at"]) if row["last_checked_at"] else None,
        alerts_sent=row["alerts"],
    )


# --------------------------------------------------------------------------------------------- snapshots

async def take_snapshot(state, kind: str, target: dict[str, Any]) -> dict[str, Any]:
    """Estado actual del objetivo. Lanza UpstreamUnavailableError si la fuente no responde."""
    settings = state.settings
    timeout = min(settings.external_timeout_seconds, MAX_EXTERNAL_TIMEOUT_SECONDS)
    if kind == "token":
        from src.services.pre_trade_service import scan_token

        assessment = await scan_token(state.http_client, base_url=settings.goplus_base_url, timeout=timeout,
                                      network=target["network"], token_address=target["token_address"])
        return {"verdict": assessment.verdict, "flags": sorted(f.code for f in assessment.flags),
                "sell_tax_pct": assessment.sell_tax_pct, "buy_tax_pct": assessment.buy_tax_pct}
    from src.services.agent_trust_service import evaluate, read_onchain

    rpc_url = settings.ethereum_rpc_url if target["chain"] == "ethereum" else settings.base_rpc_url
    try:
        onchain = await read_onchain(state.http_client, rpc_url=rpc_url, timeout=timeout, agent_id=target["agent_id"])
    except ResourceNotFoundError:
        return {"verdict": "NOT_REGISTERED", "score": 0, "flags": ["not_registered"]}
    fetcher = SafeFetcher(state.http_client, state.dns_resolver, timeout)
    ev = await evaluate(fetcher, chain=target["chain"], agent_id=target["agent_id"], onchain=onchain)
    return {"verdict": ev.verdict, "score": ev.score, "flags": sorted(ev.flags)}


def changes(previous: dict[str, Any] | None, current: dict[str, Any]) -> list[str]:
    if previous is None:
        return []
    out: list[str] = []
    if previous.get("verdict") != current.get("verdict"):
        out.append("verdict")
    if set(previous.get("flags", [])) != set(current.get("flags", [])):
        out.append("flags")
    if "score" in current and abs((current.get("score") or 0) - (previous.get("score") or 0)) >= SCORE_DELTA:
        out.append("score")
    return out


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


async def deliver(state, url: str, secret: str, payload: dict[str, Any]) -> bool:
    """POST del aviso con las reglas SSRF de la spec 10: solo https y direcciones públicas, sin redirecciones."""
    host = https_host(url)
    if host is None:
        return False
    try:
        try:
            addresses = [str(ipaddress.ip_address(host.strip("[]")))]
        except ValueError:
            addresses = await asyncio.wait_for(state.dns_resolver(host), timeout=WEBHOOK_TIMEOUT)
        if not addresses or not all(_is_public(a) for a in addresses):
            return False
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str).encode()
        response = await state.http_client.post(
            url, content=body, timeout=WEBHOOK_TIMEOUT, follow_redirects=False,
            headers={"Content-Type": "application/json", "X-DMA-Signature": sign(secret, body),
                     "User-Agent": "DM-Agentic-Watch/1"},
        )
        return 200 <= response.status_code < 300
    except (OSError, asyncio.TimeoutError, httpx.HTTPError):
        return False


async def run_due(state, now: datetime | None = None) -> int:
    """Procesa las vigilancias vencidas. Devuelve cuántas revisó."""
    store: WatchStore = state.watch_store
    now = now or datetime.now(timezone.utc)
    rows = store.due(now)
    for row in rows:
        try:
            await _process(state, store, row, now)
        except Exception:  # noqa: BLE001  una vigilancia rota no frena a las demás
            logger.exception("watch=%s error al procesar", row["id"])
    return len(rows)


async def _process(state, store: WatchStore, row: sqlite3.Row, now: datetime) -> None:
    if _parse(row["expires_at"]) <= now:
        renewed = bool(row["auto_renew"]) and state.ledger.settle_credits(
            key_hash=row["key_hash"], client=row["client"], route=ROUTE, credits=WATCH_PERIOD_CREDITS,
            price_usdc=WATCH_PERIOD_USD)
        if not renewed:
            store.update(row["id"], status="expired")
            return
        store.update(row["id"], expires_at=_iso(_parse(row["expires_at"]) + WATCH_PERIOD))
    if _parse(row["next_check_at"]) > now:
        return
    target = json.loads(row["target"])
    previous = json.loads(row["snapshot"]) if row["snapshot"] else None
    try:
        current = await take_snapshot(state, row["kind"], target)
    except (UpstreamUnavailableError, ResourceNotFoundError):
        store.update(row["id"], next_check_at=_iso(now + timedelta(minutes=30)), failures=row["failures"] + 1)
        return
    changed = changes(previous, current)
    fields: dict[str, Any] = dict(snapshot=json.dumps(current), last_checked_at=_iso(now),
                                  next_check_at=_iso(now + CHECK_INTERVAL))
    if changed:
        payload = {"watch_id": row["id"], "kind": row["kind"], "target": target, "label": row["label"],
                   "changed": changed, "previous": previous, "current": current, "checked_at": _iso(now)}
        if await deliver(state, row["webhook_url"], row["secret"], payload):
            fields.update(alerts=row["alerts"] + 1, last_alert_at=_iso(now))
        else:
            fields.update(failures=row["failures"] + 1)
    store.update(row["id"], **fields)


async def scheduler(app) -> None:
    while True:
        try:
            await run_due(app.state)
        except Exception:  # noqa: BLE001
            logger.exception("error en el planificador de vigilancias")
        await asyncio.sleep(TICK_SECONDS)


# ------------------------------------------------------------------------------------------------ routes

router = APIRouter(tags=["Watches"])

_RESPONSES = {
    401: {"model": ErrorResponse, "description": "Missing or unknown API key."},
    402: {"model": ErrorResponse, "description": "Not enough credits."},
    404: {"model": ErrorResponse, "description": "Watch not found."},
    409: {"model": ErrorResponse, "description": "Too many active watches."},
    422: {"model": ErrorResponse, "description": "Invalid request. Not charged."},
}


def _account(request: Request, api_key: str | None):
    from src.gateway import GatewayError

    account = request.app.state.ledger.find_api_key(api_key) if api_key else None
    if account is None:
        raise GatewayError(401, "invalid_api_key")
    return account


@router.post(
    ROUTE, response_model=WatchCreated, status_code=201, responses=_RESPONSES,
    summary="Watch a token or an agent and get a webhook when it changes",
    description=(
        "Subscription: re-checks a token (pre-trade scan) or an ERC-8004 agent (trust score) every 6 hours and "
        "POSTs to your webhook when the verdict or flags change, or the trust score moves 10 points or more. "
        f"Costs {WATCH_PERIOD_CREDITS} credits per watch every 30 days (`X-API-Key` only), renewed automatically "
        f"while you have credits. Up to {MAX_ACTIVE_WATCHES} active watches per key."
    ),
)
async def create_watch(
    payload: WatchCreate,
    request: Request,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key", description="Prepaid API key.")] = None,
) -> WatchCreated:
    from src.gateway import GatewayError

    state = request.app.state
    account = _account(request, x_api_key)
    store: WatchStore = state.watch_store
    if store.count_active(account.key_hash) >= MAX_ACTIVE_WATCHES:
        raise GatewayError(409, "too_many_watches")
    if account.credits < WATCH_PERIOD_CREDITS:
        raise GatewayError(402, "insufficient_credits")
    target = payload.target.model_dump(exclude_none=True)
    snapshot = await take_snapshot(state, payload.kind, target)
    if not state.ledger.settle_credits(key_hash=account.key_hash, client=account.client, route=ROUTE,
                                       credits=WATCH_PERIOD_CREDITS, price_usdc=WATCH_PERIOD_USD):
        raise GatewayError(402, "insufficient_credits")
    now = datetime.now(timezone.utc)
    secret = secrets.token_hex(24)
    row = dict(
        id="w_" + secrets.token_hex(8), key_hash=account.key_hash, client=account.client, kind=payload.kind,
        target=json.dumps(target), label=payload.label, webhook_url=payload.webhook_url, secret=secret,
        status="active", auto_renew=int(payload.auto_renew), snapshot=json.dumps(snapshot), created_at=_iso(now),
        expires_at=_iso(now + WATCH_PERIOD), next_check_at=_iso(now + CHECK_INTERVAL), last_checked_at=_iso(now),
    )
    store.insert(row)
    created = store.get(row["id"])
    return WatchCreated(**view(created), secret=secret, credits_charged=WATCH_PERIOD_CREDITS,
                        credits_left=account.credits - WATCH_PERIOD_CREDITS)


@router.get(ROUTE, response_model=WatchList, responses=_RESPONSES, summary="List your watches")
async def list_watches(
    request: Request,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key", description="Prepaid API key.")] = None,
) -> WatchList:
    account = _account(request, x_api_key)
    return WatchList(watches=[WatchView(**view(r)) for r in request.app.state.watch_store.list_for(account.key_hash)])


@router.delete(ROUTE + "/{watch_id}", response_model=WatchView, responses=_RESPONSES,
               summary="Cancel a watch (the current period is not refunded)")
async def cancel_watch(
    watch_id: str,
    request: Request,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key", description="Prepaid API key.")] = None,
) -> WatchView:
    from src.gateway import GatewayError

    account = _account(request, x_api_key)
    store: WatchStore = request.app.state.watch_store
    row = store.get(watch_id)
    if row is None or row["key_hash"] != account.key_hash:
        raise GatewayError(404, "not_found")
    store.update(watch_id, status="cancelled")
    return WatchView(**view(store.get(watch_id)))

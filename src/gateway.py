"""Core Gateway: cobro dual, rate-limit, telemetría y traducción de errores.

Implementa specs/00-core-gateway.spec.md. Los módulos de `src/modules` solo declaran
`Depends(verify_payment_or_credits)`; no contienen lógica de cobro.
"""

from __future__ import annotations

import logging
import math
import re
import sqlite3
import time
import uuid
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, FastAPI, Header, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, Response

from src.config import PROJECT_ROOT, Settings, get_settings
from src.errors import ResourceNotFoundError, UpstreamUnavailableError
from src.ledger import Ledger
from src.schemas.gateway import (
    EndpointPrice,
    ErrorResponse,
    HealthResponse,
    LivenessResponse,
    Network,
    PaymentContext,
    PaymentOption,
    PaymentRequiredResponse,
)
from src.services.x402_service import (
    PaymentVerificationUnavailableError,
    verify_base_payment,
    verify_solana_payment,
)

SERVICE_NAME = "DM Agentic Hub"
SERVICE_VERSION = "1.3.0"
USDC_UNITS = 10**6
RATE_LIMIT_WINDOW_SECONDS = 60.0
ONCHAIN_RPC_TIMEOUT_SECONDS = 4.0

logger = logging.getLogger("dm_agentic.gateway")


@dataclass(frozen=True)
class RoutePrice:
    usdc: Decimal
    credits: int

    def __post_init__(self) -> None:
        if self.usdc < 0 or self.credits < 0:
            raise ValueError("El precio y los créditos no pueden ser negativos.")
        if (self.usdc == 0) != (self.credits == 0):
            raise ValueError("Una ruta es gratuita solo si el precio y los créditos son ambos cero.")

    @property
    def is_free(self) -> bool:
        return self.usdc == 0


PRICING: dict[str, RoutePrice] = {
    "/v1/pre-trade": RoutePrice(usdc=Decimal("0.10"), credits=2),
    "/v1/audit-llm": RoutePrice(usdc=Decimal("0.03"), credits=1),
    "/v1/oracle-latam": RoutePrice(usdc=Decimal("0.15"), credits=3),
    "/v1/tourism/china-adapt": RoutePrice(usdc=Decimal("0.20"), credits=4),
    "/v1/travel-bridge": RoutePrice(usdc=Decimal("0"), credits=0),
}

_MESSAGES: dict[str, str] = {
    "invalid_api_key": "La API key no existe o fue revocada.",
    "payment_required": "Pague en USDC y reenvíe con X-Payment-Tx, o use X-API-Key.",
    "insufficient_credits": "Créditos insuficientes para esta ruta.",
    "invalid_payment_proof": "X-Payment-Tx debe tener el formato <network>:<tx_ref> para una red ofrecida.",
    "payment_already_used": "Ese comprobante de pago ya fue utilizado.",
    "payment_not_confirmed": "La transacción no acredita el importe exigido en la billetera del servicio.",
    "not_found": "La fuente externa no tiene datos del recurso solicitado. No se realizó ningún cobro.",
    "rate_limit_exceeded": "Demasiadas peticiones. Reintente más tarde.",
    "pricing_not_configured": "La ruta no tiene precio configurado.",
    "internal_error": "Error interno. No se realizó ningún cobro.",
    "payment_verification_unavailable": "No se pudo verificar el pago on-chain. No se realizó ningún cobro; reintente.",
    "upstream_unavailable": "La fuente externa no respondió. No se realizó ningún cobro; reintente.",
    "database_unavailable": "La base de datos no responde. Reintente más tarde.",
    "webhook_not_configured": "El webhook de pagos no está configurado.",
    "invalid_signature": "La firma del webhook falta o no es válida.",
    "invalid_payload": "El cuerpo del webhook no tiene el formato esperado.",
}

_BASE_TX_HASH = re.compile(r"0x[0-9a-fA-F]{64}")
_SOLANA_SIGNATURE = re.compile(r"[1-9A-HJ-NP-Za-km-z]{64,88}")


@dataclass(frozen=True)
class PaymentTerms:
    amount_usdc: Decimal
    credits_required: int
    accepts: tuple[PaymentOption, ...]


class GatewayError(Exception):
    def __init__(
        self,
        status_code: int,
        error: str,
        *,
        terms: PaymentTerms | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(error)
        self.status_code = status_code
        self.error = error
        self.terms = terms
        self.headers = headers


@dataclass(frozen=True)
class Authorization:
    """Cobro autorizado y aún no liquidado."""

    context: PaymentContext
    terms: PaymentTerms
    key_hash: str = ""


class RateLimiter:
    """Ventana móvil en memoria por identidad."""

    _PRUNE_THRESHOLD = 10_000

    def __init__(self, limit: int, window_seconds: float = RATE_LIMIT_WINDOW_SECONDS) -> None:
        self._limit = limit
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def check(self, identity: str) -> int | None:
        """Registra la petición. Devuelve los segundos de espera si se superó el límite."""
        now = time.monotonic()
        if len(self._hits) > self._PRUNE_THRESHOLD:
            self._prune(now)
        hits = self._hits.setdefault(identity, deque())
        while hits and now - hits[0] >= self._window:
            hits.popleft()
        if len(hits) >= self._limit:
            return max(1, math.ceil(hits[0] + self._window - now))
        hits.append(now)
        return None

    def _prune(self, now: float) -> None:
        stale = [key for key, hits in self._hits.items() if not hits or now - hits[-1] >= self._window]
        for key in stale:
            del self._hits[key]


def _payment_terms(settings: Settings, price: RoutePrice) -> PaymentTerms:
    accepts: list[PaymentOption] = []
    if settings.wallet_usdc_base:
        accepts.append(
            PaymentOption(
                network="base",
                asset_address=settings.base_usdc_contract,
                pay_to=settings.wallet_usdc_base,
                amount_usdc=price.usdc,
            )
        )
    if settings.wallet_usdc_solana:
        accepts.append(
            PaymentOption(
                network="solana",
                asset_address=settings.solana_usdc_mint,
                pay_to=settings.wallet_usdc_solana,
                amount_usdc=price.usdc,
            )
        )
    return PaymentTerms(amount_usdc=price.usdc, credits_required=price.credits, accepts=tuple(accepts))


def _parse_payment_proof(value: str, settings: Settings) -> tuple[Network, str] | None:
    network, _, tx_ref = value.partition(":")
    if network == "base" and settings.wallet_usdc_base and _BASE_TX_HASH.fullmatch(tx_ref):
        return "base", tx_ref.lower()
    if network == "solana" and settings.wallet_usdc_solana and _SOLANA_SIGNATURE.fullmatch(tx_ref):
        return "solana", tx_ref
    return None


async def _is_payment_confirmed(request: Request, network: Network, tx_ref: str, amount_units: int) -> bool:
    settings: Settings = request.app.state.settings
    client: httpx.AsyncClient = request.app.state.http_client
    if network == "base":
        return await verify_base_payment(
            client,
            rpc_url=settings.base_rpc_url,
            timeout=min(ONCHAIN_RPC_TIMEOUT_SECONDS, settings.external_timeout_seconds),
            tx_hash=tx_ref,
            wallet=settings.wallet_usdc_base,
            usdc_contract=settings.base_usdc_contract,
            amount_units=amount_units,
        )
    return await verify_solana_payment(
        client,
        rpc_url=settings.solana_rpc_url,
        timeout=min(ONCHAIN_RPC_TIMEOUT_SECONDS, settings.external_timeout_seconds),
        signature=tx_ref,
        wallet=settings.wallet_usdc_solana,
        usdc_mint=settings.solana_usdc_mint,
        amount_units=amount_units,
    )


async def verify_payment_or_credits(
    request: Request,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key", description="API key prepaga.")] = None,
    x_payment_tx: Annotated[
        str | None,
        Header(alias="X-Payment-Tx", description="Comprobante x402: `base:<tx_hash>` o `solana:<signature>`."),
    ] = None,
) -> PaymentContext:
    """Dependencia de cobro dual. Autoriza; la liquidación ocurre tras una respuesta 2xx."""
    state = request.app.state
    settings: Settings = state.settings
    ledger: Ledger = state.ledger

    route = request.scope.get("route")
    route_path: str = getattr(route, "path", request.url.path)
    price = PRICING.get(route_path)
    if price is None:
        raise GatewayError(500, "pricing_not_configured")

    account = ledger.find_api_key(x_api_key) if x_api_key else None
    client_ip = request.client.host if request.client else "unknown"
    identity = f"key:{account.key_hash}" if account else f"ip:{client_ip}"
    retry_after = state.rate_limiter.check(identity)
    if retry_after is not None:
        raise GatewayError(429, "rate_limit_exceeded", headers={"Retry-After": str(retry_after)})

    request_id: str = request.state.request_id
    if price.is_free:
        return PaymentContext(
            request_id=request_id,
            method="free",
            route=route_path,
            price_usdc=price.usdc,
            credits=price.credits,
        )

    terms = _payment_terms(settings, price)

    if x_api_key:
        if account is None:
            raise GatewayError(401, "invalid_api_key")
        if account.credits < price.credits:
            raise GatewayError(402, "insufficient_credits", terms=terms)
        context = PaymentContext(
            request_id=request_id,
            method="api_key_credits",
            route=route_path,
            price_usdc=price.usdc,
            credits=price.credits,
            client=account.client,
        )
        request.state.authorization = Authorization(context=context, terms=terms, key_hash=account.key_hash)
        return context

    if x_payment_tx:
        proof = _parse_payment_proof(x_payment_tx, settings)
        if proof is None:
            raise GatewayError(402, "invalid_payment_proof", terms=terms)
        network, tx_ref = proof
        if ledger.is_tx_used(tx_ref):
            raise GatewayError(402, "payment_already_used", terms=terms)
        try:
            confirmed = await _is_payment_confirmed(request, network, tx_ref, int(price.usdc * USDC_UNITS))
        except PaymentVerificationUnavailableError as exc:
            logger.warning("request_id=%s verificación x402 no disponible: %s", request_id, exc)
            raise GatewayError(503, "payment_verification_unavailable") from exc
        if not confirmed:
            raise GatewayError(402, "payment_not_confirmed", terms=terms)
        context = PaymentContext(
            request_id=request_id,
            method="x402_usdc",
            route=route_path,
            price_usdc=price.usdc,
            credits=price.credits,
            network=network,
            tx_ref=tx_ref,
        )
        request.state.authorization = Authorization(context=context, terms=terms)
        return context

    raise GatewayError(402, "payment_required", terms=terms)


def _error_response(
    request_id: str,
    status_code: int,
    error: str,
    *,
    terms: PaymentTerms | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body: ErrorResponse
    if terms is None:
        body = ErrorResponse(error=error, message=_MESSAGES[error], request_id=request_id)
    else:
        body = PaymentRequiredResponse(
            error=error,
            message=_MESSAGES[error],
            request_id=request_id,
            amount_usdc=terms.amount_usdc,
            credits_required=terms.credits_required,
            accepts=list(terms.accepts),
        )
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"), headers=headers)


async def _handle_gateway_error(request: Request, exc: GatewayError) -> JSONResponse:
    return _error_response(
        request.state.request_id,
        exc.status_code,
        exc.error,
        terms=exc.terms,
        headers=exc.headers,
    )


async def _handle_upstream_unavailable(request: Request, exc: UpstreamUnavailableError) -> JSONResponse:
    logger.warning("request_id=%s fuente externa no disponible: %s", request.state.request_id, exc)
    return _error_response(request.state.request_id, 503, "upstream_unavailable")


async def _handle_resource_not_found(request: Request, exc: ResourceNotFoundError) -> JSONResponse:
    return _error_response(request.state.request_id, 404, "not_found")


def _json_safe(value: Any) -> Any:
    """Reemplaza los números no finitos, que JSON no puede representar, por su texto."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


async def _handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Mismo formato que FastAPI; sin esto, un NaN en la entrada rompe la respuesta y termina en 500.
    return JSONResponse(status_code=422, content={"detail": _json_safe(jsonable_encoder(exc.errors()))})


def _settle(ledger: Ledger, authorization: Authorization) -> str | None:
    """Ejecuta el cobro. Devuelve el código de error si no pudo liquidarse."""
    context = authorization.context
    if context.method == "api_key_credits":
        settled = ledger.settle_credits(
            key_hash=authorization.key_hash,
            client=context.client,
            route=context.route,
            credits=context.credits,
            price_usdc=context.price_usdc,
        )
        return None if settled else "insufficient_credits"
    if context.tx_ref is None:
        return "payment_already_used"
    settled = ledger.settle_x402(route=context.route, tx_ref=context.tx_ref, price_usdc=context.price_usdc)
    return None if settled else "payment_already_used"


async def _gateway_middleware(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    request_id = uuid.uuid4().hex
    request.state.request_id = request_id
    started = time.perf_counter()

    try:
        response = await call_next(request)
    except Exception:
        logger.exception("request_id=%s excepción no controlada en %s", request_id, request.url.path)
        response = _error_response(request_id, 500, "internal_error")

    authorization: Authorization | None = getattr(request.state, "authorization", None)
    settled = False
    if authorization is not None and 200 <= response.status_code < 300:
        failure = _settle(request.app.state.ledger, authorization)
        if failure is None:
            settled = True
        elif failure == "insufficient_credits" and not request.app.state.ledger.is_api_key_active(
            authorization.key_hash or ""
        ):
            response = _error_response(request_id, 401, "invalid_api_key")
        else:
            response = _error_response(request_id, 402, failure, terms=authorization.terms)

    response.headers["X-Request-ID"] = request_id
    logger.info(
        "request_id=%s method=%s path=%s status=%d latency_ms=%d billing=%s settled=%s",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        int((time.perf_counter() - started) * 1000),
        authorization.context.method if authorization else "none",
        settled,
    )
    return response


system_router = APIRouter()


@system_router.get("/health", response_model=LivenessResponse, tags=["Sistema"], summary="Liveness con verificación de SQLite")
async def liveness(request: Request) -> LivenessResponse:
    try:
        request.app.state.ledger.ping()
    except sqlite3.Error as exc:
        logger.error("request_id=%s SQLite no responde: %s", request.state.request_id, exc)
        raise GatewayError(503, "database_unavailable") from exc
    return LivenessResponse(version=SERVICE_VERSION)


@system_router.get("/", response_model=HealthResponse, tags=["Sistema"], summary="Estado del servicio y precios")
async def health() -> HealthResponse:
    return HealthResponse(
        service=SERVICE_NAME,
        version=SERVICE_VERSION,
        timestamp=datetime.now(timezone.utc),
        endpoints=[
            EndpointPrice(path=path, price_usdc=price.usdc, credits=price.credits) for path, price in PRICING.items()
        ],
        mcp_manifest="/mcp/tools",
        llms_txt="/llms.txt",
    )


@system_router.get(
    "/llms.txt",
    response_class=PlainTextResponse,
    tags=["Descubrimiento IA"],
    summary="Guía de consumo para agentes de IA",
)
async def llms_txt(request: Request) -> PlainTextResponse:
    return PlainTextResponse(request.app.state.llms_txt)


def _configure_logging() -> None:
    package_logger = logging.getLogger("dm_agentic")
    if not package_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s"))
        package_logger.addHandler(handler)
    package_logger.setLevel(logging.INFO)


def create_app(settings: Settings | None = None, *, http_client: httpx.AsyncClient | None = None) -> FastAPI:
    from src import mcp_server, webhooks
    from src.modules import audit_llm, oracle_latam, pre_trade, tourism, travel_bridge
    from src.services.oracle_latam_service import QuoteCache

    settings = settings or get_settings()
    _configure_logging()

    ledger = Ledger(settings.database_path)
    ledger.initialize()
    if http_client is None:
        http_client = httpx.AsyncClient(timeout=httpx.Timeout(settings.external_timeout_seconds))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await http_client.aclose()

    app = FastAPI(
        title=SERVICE_NAME,
        version=SERVICE_VERSION,
        description=(
            "Hub de servicios para agentes con cobro dual: micropagos x402 en USDC (Base y Solana) "
            "o créditos prepagos con X-API-Key."
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.ledger = ledger
    app.state.http_client = http_client
    app.state.rate_limiter = RateLimiter(settings.rate_limit_per_minute)
    app.state.oracle_cache = QuoteCache()
    app.state.llms_txt = (PROJECT_ROOT / "llms.txt").read_text(encoding="utf-8")

    app.middleware("http")(_gateway_middleware)
    app.add_exception_handler(GatewayError, _handle_gateway_error)  # type: ignore[arg-type]
    app.add_exception_handler(UpstreamUnavailableError, _handle_upstream_unavailable)  # type: ignore[arg-type]
    app.add_exception_handler(ResourceNotFoundError, _handle_resource_not_found)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _handle_validation_error)  # type: ignore[arg-type]

    app.include_router(system_router)
    app.include_router(mcp_server.router)
    app.include_router(webhooks.router)
    for module in (pre_trade, audit_llm, oracle_latam, tourism, travel_bridge):
        app.include_router(module.router)
    return app

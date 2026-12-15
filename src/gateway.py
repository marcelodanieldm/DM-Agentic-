"""Core Gateway: cobro dual, rate-limit, telemetría y traducción de errores.

Implementa specs/00-core-gateway.spec.md. Los módulos de `src/modules` solo declaran
`Depends(verify_payment_or_credits)`; no contienen lógica de cobro.
"""

from __future__ import annotations

import asyncio

import hmac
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
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response

from src.config import MAX_EXTERNAL_TIMEOUT_SECONDS, PROJECT_ROOT, Settings, get_settings
from src.errors import ResourceNotFoundError, UpstreamUnavailableError
from src.ledger import ApiKeyAccount, Ledger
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
from src.services.polar_service import looks_like_license_key, validate_license_key
from src.services.x402_service import (
    PaymentVerificationUnavailableError,
    verify_base_payment,
    verify_solana_payment,
)

SERVICE_NAME = "DM Agentic Hub"
SERVICE_VERSION = "1.18.0"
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
    "/v1/oracle-latam": RoutePrice(usdc=Decimal("0.05"), credits=1),
    "/v1/tourism/china-adapt": RoutePrice(usdc=Decimal("0.20"), credits=4),
    "/v1/agent-trust": RoutePrice(usdc=Decimal("0.05"), credits=1),
    "/v1/latam/tax-id": RoutePrice(usdc=Decimal("0.02"), credits=1),
    "/v1/latam/business-day": RoutePrice(usdc=Decimal("0.01"), credits=1),
    "/v1/latam/counterparty": RoutePrice(usdc=Decimal("0.08"), credits=2),
    "/v1/agent-ready": RoutePrice(usdc=Decimal("0.10"), credits=2),
    "/v1/kya": RoutePrice(usdc=Decimal("0.08"), credits=2),
    "/v1/travel/booking-guard": RoutePrice(usdc=Decimal("0.03"), credits=1),
    "/v1/localize": RoutePrice(usdc=Decimal("0.03"), credits=1),
    "/v1/spend/check": RoutePrice(usdc=Decimal("0.01"), credits=1),
    "/v1/commerce/catalog": RoutePrice(usdc=Decimal("0.10"), credits=2),
    "/v1/commerce/search": RoutePrice(usdc=Decimal("0"), credits=0),
    "/v1/quality/report": RoutePrice(usdc=Decimal("0.25"), credits=5),
    "/v1/travel-bridge": RoutePrice(usdc=Decimal("0"), credits=0),
}

_MESSAGES: dict[str, str] = {
    "invalid_api_key": "The API key does not exist or was revoked.",
    "payment_required": "Pay in USDC and retry with X-Payment-Tx, or use X-API-Key.",
    "insufficient_credits": "Not enough credits for this route.",
    "invalid_payment_proof": "X-Payment-Tx must use the format <network>:<tx_ref> for an offered network.",
    "payment_already_used": "This payment proof was already used.",
    "payment_not_confirmed": "The transaction does not credit the required amount to the service wallet.",
    "not_found": "The external source has no data for the requested resource. Nothing was charged.",
    "rate_limit_exceeded": "Too many requests. Try again later.",
    "pricing_not_configured": "This route has no price configured.",
    "internal_error": "Internal error. Nothing was charged.",
    "payment_verification_unavailable": "The on-chain payment could not be verified. Nothing was charged; try again.",
    "upstream_unavailable": "The external source did not respond. Nothing was charged; try again.",
    "database_unavailable": "The database is not responding. Try again later.",
    "webhook_not_configured": "The payment webhook is not configured.",
    "invalid_signature": "The webhook signature is missing or invalid.",
    "invalid_payload": "The webhook body does not have the expected format.",
    "too_many_watches": "This API key already has the maximum number of active watches.",
    "invalid_query": "A query parameter is invalid. Not charged.",
    "store_slug_taken": "This store slug belongs to another API key. Choose another one. Not charged.",
    "no_valid_products": "No valid products were found: each needs a name and a price. Not charged.",
    "no_conversations": "No conversation with messages was found. Not charged.",
}

_BASE_TX_HASH = re.compile(r"0x[0-9a-fA-F]{64}")
_SOLANA_SIGNATURE = re.compile(r"[1-9A-HJ-NP-Za-km-z]{64,88}")


@dataclass(frozen=True)
class PaymentTerms:
    amount_usdc: Decimal
    credits_required: int
    accepts: tuple[PaymentOption, ...]
    checkout_url: str | None = None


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
    return PaymentTerms(
        amount_usdc=price.usdc,
        credits_required=price.credits,
        accepts=tuple(accepts),
        checkout_url=settings.checkout_url,
    )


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


async def _activate_polar_key(request: Request, settings: Settings, ledger: Ledger, api_key: str) -> ApiKeyAccount | None:
    """Alta perezosa de una license key de Polar (specs/08-polar-license-keys.spec.md)."""
    if not (settings.polar_organization_id and settings.polar_benefit_id):
        return None
    if not looks_like_license_key(api_key) or ledger.api_key_exists(api_key):
        return None
    from src.webhooks import CREDITS_PER_LICENSE

    grant = await validate_license_key(
        request.app.state.http_client,
        base_url=settings.polar_api_base_url,
        organization_id=settings.polar_organization_id,
        benefit_id=settings.polar_benefit_id,
        key=api_key,
        timeout=min(settings.external_timeout_seconds, MAX_EXTERNAL_TIMEOUT_SECONDS),
    )
    if grant is None:
        return None
    if ledger.register_api_key(api_key=api_key, client=grant.client, credits=CREDITS_PER_LICENSE, provider="polar"):
        logger.info("request_id=%s license key de Polar dada de alta", request.state.request_id)
    return ledger.find_api_key(api_key)


async def verify_payment_or_credits(
    request: Request,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key", description="Prepaid API key.")] = None,
    x_payment_tx: Annotated[
        str | None,
        Header(alias="X-Payment-Tx", description="x402 payment proof: `base:<tx_hash>` or `solana:<signature>`."),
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

    internal_token = request.headers.get("x-internal-token")
    if internal_token is not None:
        # Spec 11, sección 4: trabajos de Virtuals ACP, ya cobrados en el escrow de ACP.
        expected = settings.internal_api_token.get_secret_value()
        if not expected or not hmac.compare_digest(internal_token.encode("utf-8"), expected.encode("utf-8")):
            raise GatewayError(401, "invalid_api_key")
        return PaymentContext(
            request_id=request_id,
            method="acp_escrow",
            route=route_path,
            price_usdc=price.usdc,
            credits=price.credits,
            client="acp",
        )

    terms = _payment_terms(settings, price)

    if x_api_key and account is None:
        account = await _activate_polar_key(request, settings, ledger, x_api_key)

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
            checkout_url=terms.checkout_url,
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


def _record_activity(request: Request, status_code: int, settled: bool) -> None:
    """Contador diario por servicio (spec 25). Una falla acá nunca afecta la respuesta ni el cobro."""
    route = getattr(request.scope.get("route"), "path", request.url.path)
    price = PRICING.get(route)
    if price is None:
        return
    if status_code >= 500:
        outcome = "error"
    elif status_code == 402:
        outcome = "sin_pago"
    elif status_code >= 400:
        outcome = "rechazado"
    elif settled:
        outcome = "cobrado"
    else:
        outcome = "gratis" if price.is_free else "acp"
    try:
        request.app.state.ledger.record_activity(route=route, outcome=outcome)
    except sqlite3.Error:
        logger.warning("No se pudo registrar la actividad de %s", route)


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
    _record_activity(request, response.status_code, settled)
    return response


system_router = APIRouter()


@system_router.get("/health", response_model=LivenessResponse, tags=["System"], summary="Liveness check, including SQLite")
async def liveness(request: Request) -> LivenessResponse:
    try:
        request.app.state.ledger.ping()
    except sqlite3.Error as exc:
        logger.error("request_id=%s SQLite no responde: %s", request.state.request_id, exc)
        raise GatewayError(503, "database_unavailable") from exc
    return LivenessResponse(version=SERVICE_VERSION)


@system_router.get("/es", include_in_schema=False)
async def landing_es(request: Request) -> HTMLResponse:
    from src.landing import render_landing

    return HTMLResponse(render_landing(request.app.state.settings, SERVICE_VERSION, "es"))


@system_router.get("/pt", include_in_schema=False)
async def landing_pt(request: Request) -> HTMLResponse:
    from src.landing import render_landing

    return HTMLResponse(render_landing(request.app.state.settings, SERVICE_VERSION, "pt"))


@system_router.get(
    "/",
    response_model=HealthResponse,
    tags=["System"],
    summary="Service status and prices",
    description="Browsers that send `Accept: text/html` get the sales page instead of this JSON.",
)
async def health(request: Request) -> HealthResponse | HTMLResponse:
    if "text/html" in request.headers.get("accept", "").lower():
        from src.landing import render_landing

        return HTMLResponse(render_landing(request.app.state.settings, SERVICE_VERSION))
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
    tags=["AI discovery"],
    summary="Usage guide for AI agents",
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
    from src import identity, mcp_server, qa_page, service_pages, watches, webhooks
    from src.modules import (
        agent_ready, agent_trust, audit_llm, booking_guard, commerce, kya, latam_verification, localize,
        oracle_latam, pre_trade, quality, spend, tourism, travel_bridge,
    )
    from src.services.safe_fetch import system_resolver
    from src.services.spend_store import SpendStore
    from src.services.catalog import CatalogStore
    from src.services.oracle_latam_service import QuoteCache

    settings = settings or get_settings()
    _configure_logging()

    ledger = Ledger(settings.database_path)
    ledger.initialize()
    if http_client is None:
        http_client = httpx.AsyncClient(timeout=httpx.Timeout(settings.external_timeout_seconds))

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        task = asyncio.create_task(watches.scheduler(application)) if settings.watch_scheduler_enabled else None
        yield
        if task is not None:
            task.cancel()
        await http_client.aclose()

    app = FastAPI(
        title=SERVICE_NAME,
        version=SERVICE_VERSION,
        description=(
            "Pay-per-call data services for AI agents: x402 micropayments in USDC (Base and Solana) "
            "or prepaid credits with X-API-Key."
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.ledger = ledger
    app.state.http_client = http_client
    app.state.rate_limiter = RateLimiter(settings.rate_limit_per_minute)
    app.state.oracle_cache = QuoteCache()
    app.state.reference_fx_cache = QuoteCache(ttl_seconds=3600.0)
    app.state.dns_resolver = system_resolver
    app.state.watch_store = watches.WatchStore(settings.database_path)
    app.state.spend_store = SpendStore(settings.database_path)
    app.state.catalog_store = CatalogStore(settings.database_path)
    app.state.llms_txt = (PROJECT_ROOT / "llms.txt").read_text(encoding="utf-8")

    app.middleware("http")(_gateway_middleware)
    app.add_exception_handler(GatewayError, _handle_gateway_error)  # type: ignore[arg-type]
    app.add_exception_handler(UpstreamUnavailableError, _handle_upstream_unavailable)  # type: ignore[arg-type]
    app.add_exception_handler(ResourceNotFoundError, _handle_resource_not_found)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _handle_validation_error)  # type: ignore[arg-type]

    app.include_router(system_router)
    app.include_router(mcp_server.router)
    app.include_router(identity.router)
    app.include_router(webhooks.router)
    app.include_router(qa_page.router)
    app.include_router(service_pages.router)
    app.include_router(watches.router)
    app.include_router(commerce.public_router)
    for module in (pre_trade, audit_llm, oracle_latam, tourism, agent_trust, kya, latam_verification, agent_ready,
                   booking_guard, commerce, localize, quality, spend, travel_bridge):
        app.include_router(module.router)
    return app

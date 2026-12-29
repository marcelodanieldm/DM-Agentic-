"""Core Gateway: cobro dual, rate-limit, telemetría y traducción de errores.

Implementa specs/00-core-gateway.spec.md. Los módulos de `src/modules` solo declaran
`Depends(verify_payment_or_credits)`; no contienen lógica de cobro.
"""

from __future__ import annotations

import asyncio

import hmac
import logging
import math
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
    PaymentContext,
    PaymentRequiredResponse,
    PaymentRequirements,
    ResourceInfo,
)
from src.services.polar_service import looks_like_license_key, validate_license_key
from src.services.x402_service import (
    FeePayerCache,
    InvalidPaymentError,
    PaymentVerificationUnavailableError,
    SignedPayment,
    encode_header,
    parse_payment,
    payment_requirements,
    settle_payment,
    verify_payment,
)

SERVICE_NAME = "DM Agentic Hub"
SERVICE_VERSION = "1.19.0"
RATE_LIMIT_WINDOW_SECONDS = 60.0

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
    "payment_required": "Pay in USDC with x402 (PAYMENT-SIGNATURE header), or use X-API-Key.",
    "insufficient_credits": "Not enough credits for this route.",
    "invalid_payment_proof": "PAYMENT-SIGNATURE must be a base64 x402 v2 payment for one of the offered options.",
    "payment_already_used": "This payment authorization was already used. Sign a new one.",
    "payment_not_valid": "The payment authorization is not valid: check its signature, balance and expiry. Not charged.",
    "payment_settlement_failed": "The payment could not be settled on-chain. Nothing was charged; sign a new one.",
    "payment_method_retired": (
        "X-Payment-Tx is no longer accepted. Do not send a transfer: sign an x402 v2 payment and send it in "
        "PAYMENT-SIGNATURE, or use X-API-Key."
    ),
    "store_not_found": "No store is published with that slug.",
    "not_found": "The external source has no data for the requested resource. Nothing was charged.",
    "rate_limit_exceeded": "Too many requests. Try again later.",
    "pricing_not_configured": "This route has no price configured.",
    "internal_error": "Internal error. Nothing was charged.",
    "payment_verification_unavailable": "The payment could not be processed. Nothing was charged; try again.",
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


@dataclass(frozen=True)
class PaymentTerms:
    amount_usdc: Decimal
    credits_required: int
    accepts: tuple[PaymentRequirements, ...]
    resource: ResourceInfo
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
    terms: PaymentTerms | None = None  # solo en pagos x402: con créditos se calculan si hace falta un 402
    key_hash: str = ""
    payment: SignedPayment | None = None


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


async def _payment_terms(request: Request, route: str, price: RoutePrice) -> PaymentTerms:
    state = request.app.state
    settings: Settings = state.settings
    return PaymentTerms(
        amount_usdc=price.usdc,
        credits_required=price.credits,
        accepts=await payment_requirements(state.http_client, settings, state.fee_payers, price.usdc),
        resource=ResourceInfo(
            url=f"{settings.public_base_url.rstrip('/')}{route}", description=f"{SERVICE_NAME}: {route}"
        ),
        checkout_url=settings.checkout_url,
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
    payment_signature: Annotated[
        str | None,
        Header(
            alias="PAYMENT-SIGNATURE",
            description="x402 v2 payment: base64-encoded `PaymentPayload` for one of the options in `accepts`.",
        ),
    ] = None,
    x_payment_tx: Annotated[str | None, Header(alias="X-Payment-Tx", include_in_schema=False)] = None,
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

    if x_api_key and account is None:
        account = await _activate_polar_key(request, settings, ledger, x_api_key)

    if x_api_key:
        if account is None:
            raise GatewayError(401, "invalid_api_key")
        if account.credits < price.credits:
            raise GatewayError(
                402, "insufficient_credits", terms=await _payment_terms(request, route_path, price)
            )
        context = PaymentContext(
            request_id=request_id,
            method="api_key_credits",
            route=route_path,
            price_usdc=price.usdc,
            credits=price.credits,
            client=account.client,
        )
        request.state.authorization = Authorization(context=context, key_hash=account.key_hash)
        return context

    terms = await _payment_terms(request, route_path, price)

    if payment_signature:
        try:
            payment = parse_payment(payment_signature, terms.accepts)
        except InvalidPaymentError as exc:
            logger.info("request_id=%s pago x402 mal formado: %s", request_id, exc)
            raise GatewayError(402, "invalid_payment_proof", terms=terms) from exc
        if ledger.is_payment_used(payment.fingerprint):
            raise GatewayError(402, "payment_already_used", terms=terms)
        try:
            valid = await verify_payment(state.http_client, settings, payment)
        except PaymentVerificationUnavailableError as exc:
            logger.warning("request_id=%s verificación x402 no disponible: %s", request_id, exc)
            raise GatewayError(503, "payment_verification_unavailable") from exc
        if not valid:
            raise GatewayError(402, "payment_not_valid", terms=terms)
        context = PaymentContext(
            request_id=request_id,
            method="x402_usdc",
            route=route_path,
            price_usdc=price.usdc,
            credits=price.credits,
            network=payment.network,
            tx_ref=payment.fingerprint,
        )
        request.state.authorization = Authorization(context=context, terms=terms, payment=payment)
        return context

    if x_payment_tx:
        raise GatewayError(402, "payment_method_retired", terms=terms)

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
    headers = dict(headers or {})
    if terms is None:
        body = ErrorResponse(error=error, message=_MESSAGES[error], request_id=request_id)
    else:
        body = PaymentRequiredResponse(
            error=error,
            message=_MESSAGES[error],
            request_id=request_id,
            amount_usdc=terms.amount_usdc,
            credits_required=terms.credits_required,
            resource=terms.resource,
            accepts=list(terms.accepts),
            checkout_url=terms.checkout_url,
        )
        headers["PAYMENT-REQUIRED"] = encode_header(
            {
                "x402Version": 2,
                "error": error,
                "resource": terms.resource.model_dump(by_alias=True),
                "accepts": [option.model_dump(by_alias=True) for option in terms.accepts],
            }
        )
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json", by_alias=True), headers=headers)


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


async def _settle(request: Request, authorization: Authorization) -> tuple[str | None, dict[str, str]]:
    """Ejecuta el cobro. Devuelve el código de error, si no pudo liquidarse, y los headers del resultado."""
    state = request.app.state
    ledger: Ledger = state.ledger
    context = authorization.context
    if context.method == "api_key_credits":
        settled = ledger.settle_credits(
            key_hash=authorization.key_hash,
            client=context.client,
            route=context.route,
            credits=context.credits,
            price_usdc=context.price_usdc,
        )
        return (None if settled else "insufficient_credits"), {}

    payment = authorization.payment
    if payment is None:
        return "payment_already_used", {}
    try:
        settlement = await settle_payment(state.http_client, state.settings, payment)
    except PaymentVerificationUnavailableError as exc:
        logger.warning("request_id=%s liquidación x402 no disponible: %s", context.request_id, exc)
        return "payment_verification_unavailable", {}
    headers = {"PAYMENT-RESPONSE": encode_header(settlement.response)} if settlement.response else {}
    if settlement.outcome == "rejected":
        return "payment_settlement_failed", headers
    try:
        recorded = ledger.settle_x402(
            route=context.route,
            fingerprint=payment.fingerprint,
            tx_ref=settlement.tx_ref,
            price_usdc=context.price_usdc,
        )
    except sqlite3.Error as exc:
        # El cliente ya pagó: se entrega igual y queda el aviso para conciliar.
        logger.error("request_id=%s cobro x402 sin registrar: %s", context.request_id, type(exc).__name__)
        return None, headers
    return (None if recorded else "payment_already_used"), headers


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
        failure, payment_headers = await _settle(request, authorization)
        if failure is None:
            settled = True
            response.headers.update(payment_headers)
        elif failure == "payment_verification_unavailable":
            response = _error_response(request_id, 503, failure)
        elif failure == "insufficient_credits" and not request.app.state.ledger.is_api_key_active(
            authorization.key_hash or ""
        ):
            response = _error_response(request_id, 401, "invalid_api_key")
        else:
            context = authorization.context
            terms = authorization.terms or await _payment_terms(request, context.route, PRICING[context.route])
            response = _error_response(request_id, 402, failure, terms=terms, headers=payment_headers)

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


def _public_pages() -> list[str]:
    from src import qa_page, service_pages

    skipped = {"/qa/sample", "/qa/es/sample"}
    pages = [route.path for module in (qa_page, service_pages) for route in module.router.routes]
    return ["/", "/es", "/pt", *(path for path in pages if path not in skipped and "{" not in path)]


@system_router.get("/robots.txt", include_in_schema=False)
async def robots_txt(request: Request) -> PlainTextResponse:
    base = request.app.state.settings.public_base_url.rstrip("/")
    return PlainTextResponse(f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n")


@system_router.get("/sitemap.xml", include_in_schema=False)
async def sitemap_xml(request: Request) -> Response:
    base = request.app.state.settings.public_base_url.rstrip("/")
    urls = "".join(f"  <url><loc>{base}{path}</loc></url>\n" for path in [*_public_pages(), "/llms.txt"])
    return Response(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n',
        media_type="application/xml",
    )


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
    app.state.fee_payers = FeePayerCache()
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

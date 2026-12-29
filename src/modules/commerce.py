"""Módulo 14 — Tienda vendible por agentes (specs/23-agent-commerce.spec.md).

- POST /v1/commerce/catalog (pago): CSV o lista de productos → schema.org, llms.txt, feed JSON y problemas por
  producto. Con X-API-Key y publish, el Hub aloja el catálogo para que los agentes lo encuentren.
- GET /v1/commerce/search (gratis): búsqueda en un catálogo publicado; herramienta MCP search_store_catalog.
- GET /stores/{slug}/llms.txt, /products.json y /catalog.jsonld (públicas, fuera de OpenAPI).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from src.gateway import verify_payment_or_credits
from src.schemas.commerce import (
    CatalogRequest, CatalogResponse, CatalogSearchQuery, CatalogSearchResponse, SkippedRow,
)
from src.schemas.gateway import ErrorResponse, PaymentContext, PaymentRequiredResponse
from src.services.catalog import (
    CatalogStore, build_feed, build_jsonld, build_llms_txt, parse_csv, product_issues, search,
)

ROUTE = "/v1/commerce/catalog"
SEARCH_ROUTE = "/v1/commerce/search"

router = APIRouter(tags=["Services"])


def _urls(base: str, slug: str) -> dict[str, str]:
    root = f"{base.rstrip('/')}/stores/{slug}"
    return {"llms_txt": f"{root}/llms.txt", "products_json": f"{root}/products.json",
            "catalog_jsonld": f"{root}/catalog.jsonld",
            "search": f"{base.rstrip('/')}{SEARCH_ROUTE}?store={slug}&q="}


@router.post(
    ROUTE,
    response_model=CatalogResponse,
    summary="Make a store's catalog readable and buyable by AI agents",
    description=(
        "Turns a product list or a CSV export (Tiendanube, WooCommerce or your own columns, in English, Spanish or "
        "Portuguese) into schema.org Product data, an llms.txt file and a JSON feed, and lists what each product "
        "is missing (description, image, URL). With `X-API-Key`, `store_slug` and `publish`, the Hub hosts the "
        "catalog under /stores/{slug}/ and agents can search it for free. "
        "Costs 0.10 USDC via x402 (`PAYMENT-SIGNATURE`) or 2 credits (`X-API-Key`). You are charged only when the "
        "response is 200."
    ),
    responses={
        401: {"model": ErrorResponse, "description": "Unknown API key."},
        402: {"model": PaymentRequiredResponse, "description": "Payment missing or invalid, or not enough credits."},
        409: {"model": ErrorResponse, "description": "The store slug belongs to another API key. Not charged."},
        422: {"model": ErrorResponse, "description": "Invalid request or no valid products. Not charged."},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
    },
)
async def build_catalog(
    payload: CatalogRequest,
    request: Request,
    payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key", include_in_schema=False)] = None,
) -> CatalogResponse:
    from src.gateway import GatewayError

    state = request.app.state
    store: CatalogStore = state.catalog_store
    account = None
    if payload.publish:
        account = state.ledger.find_api_key(x_api_key) if x_api_key and payment.method == "api_key_credits" else None
        if account is None:
            raise GatewayError(401, "invalid_api_key")
        owner = store.owner(payload.store_slug)
        if owner is not None and owner != account.key_hash:
            raise GatewayError(409, "store_slug_taken")

    if payload.csv is not None:
        products, skipped = parse_csv(payload.csv, payload.base_url, payload.url_pattern)
    else:
        products, skipped = list(payload.products or []), []
    if not products:
        raise GatewayError(422, "no_valid_products")

    now = datetime.now(timezone.utc)
    base = state.settings.public_base_url
    urls = _urls(base, payload.store_slug) if payload.publish else None
    jsonld = build_jsonld(payload, products)
    feed = build_feed(payload, products, now)
    llms_txt = build_llms_txt(payload, products, urls["products_json"] if urls else None)
    if payload.publish and account is not None:
        store.save(payload.store_slug, account.key_hash, payload.store_name, feed, llms_txt, jsonld)
    return CatalogResponse(
        store_name=payload.store_name, product_count=len(products), skipped=skipped[:200],
        issues=product_issues(products), jsonld=jsonld, llms_txt=llms_txt, feed=feed,
        published=bool(payload.publish), public_urls=urls, billing=payment.billing(),
        request_id=payment.request_id, generated_at=now,
    )


@router.get(
    SEARCH_ROUTE,
    response_model=CatalogSearchResponse,
    summary="Search a store catalog published on the Hub (free)",
    description="Finds products by words in a store published with /v1/commerce/catalog. Free; rate limited.",
    responses={404: {"model": ErrorResponse, "description": "No store with that slug."},
               429: {"model": ErrorResponse, "description": "Rate limit exceeded."}},
)
async def search_catalog(
    query: Annotated[CatalogSearchQuery, Query()],
    request: Request,
    _payment: Annotated[PaymentContext, Depends(verify_payment_or_credits)],
) -> CatalogSearchResponse:
    from src.gateway import GatewayError

    row = request.app.state.catalog_store.get(query.store)
    if row is None:
        raise GatewayError(404, "store_not_found")
    feed = json.loads(row["feed"])
    return CatalogSearchResponse(
        store=query.store, store_name=feed["store"], currency=feed["currency"], contact=feed.get("contact"),
        query=query.q, results=search(feed, query.q, query.max_results), total_products=len(feed["products"]),
        feed_url=_urls(request.app.state.settings.public_base_url, query.store)["products_json"],
    )


public_router = APIRouter(include_in_schema=False)


def _row(request: Request, slug: str):
    from src.gateway import GatewayError

    row = request.app.state.catalog_store.get(slug) if len(slug) <= 40 else None
    if row is None:
        raise GatewayError(404, "store_not_found")
    return row


@public_router.get("/stores/{slug}/llms.txt")
async def store_llms(slug: str, request: Request) -> PlainTextResponse:
    return PlainTextResponse(_row(request, slug)["llms_txt"], media_type="text/plain; charset=utf-8")


@public_router.get("/stores/{slug}/products.json")
async def store_feed(slug: str, request: Request) -> JSONResponse:
    return JSONResponse(json.loads(_row(request, slug)["feed"]))


@public_router.get("/stores/{slug}/catalog.jsonld")
async def store_jsonld(slug: str, request: Request) -> JSONResponse:
    return JSONResponse(json.loads(_row(request, slug)["jsonld"]), media_type="application/ld+json")

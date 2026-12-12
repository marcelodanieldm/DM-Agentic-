"""Contratos de /v1/commerce (specs/23-agent-commerce.spec.md)."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.schemas.gateway import BillingInfo

Availability = Literal["in_stock", "out_of_stock", "preorder"]
_HTTPS = r"^https://[^\s<>\"']{3,2000}$"
_SLUG = r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$"
MAX_PRODUCTS = 500
MAX_CSV_CHARS = 500_000


class CatalogProduct(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64, description="Your product id or SKU.")
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    price: float = Field(ge=0, le=100_000_000)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$", description="ISO 4217. Default: the store's.")
    url: str | None = Field(default=None, pattern=_HTTPS, description="Product page (https).")
    image: str | None = Field(default=None, pattern=_HTTPS)
    availability: Availability = "in_stock"
    category: str | None = Field(default=None, max_length=80)
    buy_url: str | None = Field(default=None, pattern=_HTTPS,
                                description="Direct checkout or payment link, for example a Mercado Pago link.")


class CatalogRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{
            "store_name": "Example Store", "base_url": "https://example.com", "currency": "ARS", "language": "es",
            "products": [{"id": "sku-1", "name": "Yerba mate 1 kg", "price": 5900, "url": "https://example.com/p/1"}],
        }]},
    )

    store_name: str = Field(min_length=1, max_length=120)
    base_url: str = Field(pattern=_HTTPS, description="Store home page (https).")
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    language: Literal["en", "es", "pt"] = "es"
    contact: str | None = Field(default=None, max_length=200, description="WhatsApp, email or page for orders.")
    products: list[CatalogProduct] | None = Field(default=None, max_length=MAX_PRODUCTS)
    csv: str | None = Field(default=None, max_length=MAX_CSV_CHARS,
                            description="Product export as CSV (Tiendanube, WooCommerce or your own columns).")
    url_pattern: str = Field(default="{base_url}/productos/{slug}/", max_length=300,
                             description="Builds the product URL from a slug column when the CSV has no URL.")
    store_slug: str | None = Field(default=None, pattern=_SLUG,
                                   description="Public name for publishing, 3 to 40 lowercase letters, digits, '-'.")
    publish: bool = Field(default=False, description="With X-API-Key and store_slug, host the catalog for agents.")

    @model_validator(mode="after")
    def _one_source(self) -> CatalogRequest:
        if (self.products is None) == (self.csv is None):
            raise ValueError("send exactly one of products or csv")
        if self.publish and not self.store_slug:
            raise ValueError("publish needs store_slug")
        return self


class SkippedRow(BaseModel):
    row: int
    reason: str


class ProductIssue(BaseModel):
    id: str
    issues: list[Literal["missing_description", "missing_image", "missing_url", "price_zero", "out_of_stock"]]


class CatalogResponse(BaseModel):
    store_name: str
    product_count: int
    skipped: list[SkippedRow]
    issues: list[ProductIssue]
    jsonld: dict[str, Any]
    llms_txt: str
    feed: dict[str, Any]
    published: bool
    public_urls: dict[str, str] | None
    billing: BillingInfo
    request_id: str
    generated_at: dt.datetime


class CatalogSearchQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"store": "example-store", "q": "yerba"}]})

    store: str = Field(pattern=_SLUG, description="Store slug published on DM Agentic Hub.")
    q: str = Field(default="", max_length=120, description="Words to search in name, description and category.")
    max_results: int = Field(default=10, ge=1, le=50)


class CatalogSearchResponse(BaseModel):
    store: str
    store_name: str
    currency: str
    contact: str | None
    query: str
    results: list[dict[str, Any]]
    total_products: int
    feed_url: str

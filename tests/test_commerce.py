"""Pruebas de /v1/commerce (specs/23-agent-commerce.spec.md)."""

from __future__ import annotations

from typing import Any

import httpx

from src.services.catalog import parse_price
from tests import helpers

ROUTE = "/v1/commerce/catalog"
KEY = {"X-API-Key": helpers.API_KEY}
BASE = {"store_name": "Almacén Demo", "base_url": "https://almacen.example.com", "currency": "ARS"}
TIENDANUBE_CSV = (
    "Identificador de URL;Nombre;Categorías;Precio;Stock;SKU;Descripción;Imagen\n"
    "yerba-1kg;Yerba mate 1 kg;Almacén;5.900,00;12;YM1;<p>Yerba <b>suave</b></p>;https://cdn.example.com/y.jpg\n"
    "yerba-1kg;;;5.900,00;3;YM1-B;;\n"
    "mate-calabaza;Mate de calabaza;Regalería;12.500,50;0;MC1;;\n"
    "roto;Producto roto;;gratis;1;R1;;\n"
)


async def build(client: httpx.AsyncClient, headers: dict | None = None, **body: Any) -> httpx.Response:
    return await client.post(ROUTE, json={**BASE, **body}, headers=KEY if headers is None else headers)


async def test_ac01_products_list(client: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    response = await build(client, products=[
        {"id": "p1", "name": "Alfajores x12", "price": 8000, "url": "https://almacen.example.com/p/1",
         "buy_url": "https://mpago.la/abc123", "description": "Caja de 12"},
        {"id": "p2", "name": "Dulce de leche", "price": 0},
    ])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["product_count"] == 2 and body["published"] is False
    offer = body["jsonld"]["itemListElement"][0]["item"]["offers"]
    assert offer["price"] == "8000.00" and offer["priceCurrency"] == "ARS" and offer["url"] == "https://mpago.la/abc123"
    assert "[Alfajores x12](https://mpago.la/abc123)" in body["llms_txt"]
    issues = {i["id"]: i["issues"] for i in body["issues"]}
    assert issues["p2"] == ["missing_description", "missing_image", "missing_url", "price_zero"]
    assert helpers.credits_of(db_path) == 8


async def test_ac02_tiendanube_csv(client: httpx.AsyncClient, api_key: str) -> None:
    body = (await build(client, csv=TIENDANUBE_CSV)).json()
    assert body["product_count"] == 2
    reasons = {s["reason"] for s in body["skipped"]}
    assert reasons == {"variant_or_no_name", "invalid_price"}
    yerba, mate = body["feed"]["products"]
    assert yerba["price"] == 5900 and yerba["url"] == "https://almacen.example.com/productos/yerba-1kg/"
    assert yerba["description"] == "Yerba suave" and yerba["category"] == "Almacén"
    assert mate["price"] == 12500.5 and mate["availability"] == "out_of_stock"


async def test_ac03_publish_and_public_pages(client: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    body = (await build(client, csv=TIENDANUBE_CSV, store_slug="almacen-demo", publish=True)).json()
    assert body["published"] is True
    assert body["public_urls"]["llms_txt"].endswith("/stores/almacen-demo/llms.txt")
    llms = await client.get("/stores/almacen-demo/llms.txt")
    assert llms.status_code == 200 and "Yerba mate 1 kg" in llms.text
    assert (await client.get("/stores/almacen-demo/products.json")).json()["store"] == "Almacén Demo"
    assert (await client.get("/stores/almacen-demo/catalog.jsonld")).json()["@type"] == "ItemList"
    helpers.seed_api_key(db_path, api_key="sk_other_key_0123456789abcdef", credits=10, client="other")
    taken = await build(client, headers={"X-API-Key": "sk_other_key_0123456789abcdef"}, csv=TIENDANUBE_CSV,
                        store_slug="almacen-demo", publish=True)
    assert taken.status_code == 409 and helpers.credits_of(db_path, "sk_other_key_0123456789abcdef") == 10


async def test_ac04_free_search(client: httpx.AsyncClient, api_key: str) -> None:
    await build(client, csv=TIENDANUBE_CSV, store_slug="almacen-demo", publish=True)
    found = await client.get("/v1/commerce/search", params={"store": "almacen-demo", "q": "yerba"})
    assert found.status_code == 200
    data = found.json()
    assert [r["name"] for r in data["results"]] == ["Yerba mate 1 kg"] and data["total_products"] == 2
    assert (await client.get("/v1/commerce/search", params={"store": "nope-store"})).status_code == 404


async def test_ac05_errors_price_and_mcp(client: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    bad = await build(client, csv="foo;bar\n1;2\n")
    assert bad.status_code == 422 and helpers.credits_of(db_path) == 10
    unpaid = await client.post(ROUTE, json={**BASE, "products": [{"id": "a", "name": "a", "price": 1}]})
    assert unpaid.status_code == 402 and unpaid.json()["amount_usdc"] == "0.10"
    names = {t["name"] for t in (await client.get("/mcp/tools")).json()["tools"]}
    assert {"build_store_catalog", "search_store_catalog"} <= names


def test_prices() -> None:
    assert parse_price("1.234,56") == 1234.56
    assert parse_price("1,234.56") == 1234.56
    assert parse_price("$ 5900") == 5900
    assert parse_price("R$ 10,00") == 10.0
    assert parse_price("5.900") == 5900
    assert parse_price("gratis") is None

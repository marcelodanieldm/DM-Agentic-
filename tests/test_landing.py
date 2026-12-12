"""Pruebas de la página de venta y el link de compra (specs/07-landing-and-checkout.spec.md)."""

from __future__ import annotations

import re
from collections.abc import Callable
from decimal import Decimal

import httpx
import pytest
from fastapi import FastAPI

from src.gateway import PRICING
from tests.conftest import make_client

CHECKOUT = "https://www.crossmint.com/checkout/dm-agentic-credits-1000"
HTML = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
SPANISH_CHARS = re.compile(r"[áéíóúñÁÉÍÓÚÑ¿¡]")


async def page(app_factory: Callable[..., FastAPI], **overrides: object) -> httpx.Response:
    async with make_client(app_factory(**overrides)) as http:
        return await http.get("/", headers=HTML)


async def test_lp01_browsers_get_the_sales_page(app_factory: Callable[..., FastAPI]) -> None:
    response = await page(app_factory, credits_checkout_url=CHECKOUT)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    html = response.text
    for token in ("#2d4bf0", "#ffc23d", "#1b1f3b", "Bricolage Grotesque", "DM Sans", 'aria-label="DM Global"'):
        assert token in html, token
    for path, price in PRICING.items():
        assert path in html, path
        if not price.is_free:
            assert f"{price.usdc:f} <small>USDC</small>" in html, path
    assert "Free" in html


@pytest.mark.parametrize("accept", [None, "*/*", "application/json"])
async def test_lp02_agents_still_get_json(client: httpx.AsyncClient, accept: str | None) -> None:
    headers = {"Accept": accept} if accept else {}

    response = await client.get("/", headers=headers)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["status"] == "online"


async def test_lp03_checkout_url_in_page_and_402(app_factory: Callable[..., FastAPI]) -> None:
    async with make_client(app_factory(credits_checkout_url=CHECKOUT)) as http:
        html = (await http.get("/", headers=HTML)).text
        unpaid = await http.get("/v1/oracle-latam")

    assert html.count(f'href="{CHECKOUT}"') >= 3
    assert "Buy credits" in html
    assert unpaid.status_code == 402
    assert unpaid.json()["checkout_url"] == CHECKOUT


@pytest.mark.parametrize("url", ["", "http://insecure.example.com/buy", "javascript:alert(1)", "https://"])
async def test_lp04_missing_or_unsafe_url_is_not_configured(app_factory: Callable[..., FastAPI], url: str) -> None:
    async with make_client(app_factory(credits_checkout_url=url)) as http:
        html = (await http.get("/", headers=HTML)).text
        unpaid = await http.get("/v1/oracle-latam")

    assert unpaid.json()["checkout_url"] is None
    assert 'href="https://dmglobal.tech"' in html
    assert "Get credits" in html
    if url and url != "https://":
        assert url not in html


async def test_lp05_pack_price_is_optional(app_factory: Callable[..., FastAPI]) -> None:
    with_price = (await page(app_factory, credits_pack_price_usd=Decimal("29"))).text
    without_price = (await page(app_factory)).text

    assert "$29 <small>one-time</small>" in with_price
    assert "one-time" not in without_price


async def test_lp06_page_is_english_and_has_no_scripts(app_factory: Callable[..., FastAPI]) -> None:
    html = (await page(app_factory, credits_checkout_url=CHECKOUT)).text

    assert not SPANISH_CHARS.search(html)
    assert "<script" not in html.lower()
    assert "{{" not in html


async def test_lp07_checkout_url_is_escaped(app_factory: Callable[..., FastAPI]) -> None:
    html = (await page(app_factory, credits_checkout_url='https://shop.example.com/"><img src=x>')).text

    assert "<img src=x>" not in html
    assert "&quot;&gt;&lt;img src=x&gt;" in html


def test_lp08_empty_price_variable_means_no_price(monkeypatch: pytest.MonkeyPatch) -> None:
    """deploy.yml pasa CREDITS_PACK_PRICE_USD vacía si la variable no existe en GitHub."""
    from src.config import Settings

    monkeypatch.setenv("CREDITS_PACK_PRICE_USD", "")
    monkeypatch.setenv("CREDITS_CHECKOUT_URL", "")

    settings = Settings(_env_file=None)

    assert settings.credits_pack_price_usd == 0
    assert settings.checkout_url is None


@pytest.mark.parametrize(("path", "lang", "text", "suffix"), [
    ("/es", "es-419", "Servicios para agentes de IA", "/es"),
    ("/pt", "pt-BR", "Serviços para agentes de IA", "/pt"),
])
async def test_lp09_spanish_and_portuguese_pages(
    app_factory: Callable[..., FastAPI], path: str, lang: str, text: str, suffix: str
) -> None:
    async with make_client(app_factory(credits_checkout_url=CHECKOUT)) as http:
        response = await http.get(path)

    assert response.status_code == 200
    html = response.text
    assert f'<html lang="{lang}">' in html and text in html
    assert "<script" not in html.lower() and "{{" not in html and "[COUNT" not in html
    for route, price in PRICING.items():
        assert route in html, route
        if not price.is_free:
            assert f"{price.usdc:f} <small>USDC</small>" in html, route
    assert f'href="/kya{suffix}"' in html and f'href="/quality{suffix}"' in html
    assert 'hreflang="en" href="/"' in html and 'aria-current="true"' in html


async def test_lp10_catalog_is_grouped_by_area(app_factory: Callable[..., FastAPI]) -> None:
    from src.landing import AREAS, SERVICE_COPY

    html = (await page(app_factory)).text
    assert set(SERVICE_COPY) == set(PRICING)
    for area_id, *_ in AREAS:
        assert f'id="f-{area_id}"' in html and f'class="card a-{area_id}' in html
    assert "Done-for-you package" in html and "From 450 USD" in html

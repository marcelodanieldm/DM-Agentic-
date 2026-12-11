"""Pruebas de /v1/agent-ready (specs/16-agent-ready.spec.md)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable

import httpx
import pytest
import respx
from fastapi import FastAPI

from src.services.agent_ready_service import robots_blocks_agents
from tests import helpers
from tests.conftest import make_client

ROUTE = "/v1/agent-ready"
SITE = "https://tours.example.com"
KEY = {"X-API-Key": helpers.API_KEY}


async def resolver(host: str) -> list[str]:
    return {"internal.example.com": ["10.0.0.7"]}.get(host, ["93.184.216.34"])


@pytest.fixture
def ready_app(app_factory: Callable[..., FastAPI]) -> FastAPI:
    application = app_factory()
    application.state.dns_resolver = resolver
    return application


@pytest.fixture
async def http(ready_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with make_client(ready_app) as client:
        yield client


TRIP = {
    "@context": "https://schema.org",
    "@type": "TouristTrip",
    "name": "Glacier day trip",
    "offers": {"@type": "Offer", "price": "180", "priceCurrency": "USD"},
}


def full_page() -> str:
    return (
        '<!doctype html><html lang="es"><head><title>Tours Patagonia</title>'
        '<meta name="description" content="Excursiones al glaciar">'
        f'<script type="application/ld+json">{json.dumps(TRIP)}</script></head><body>Hola</body></html>'
    )


def mock_site(upstream: respx.MockRouter, *, page: str | None = None, robots: str | None = "User-agent: *\nAllow: /\nSitemap: https://tours.example.com/sitemap.xml",
              llms: str | None = "# Tours Patagonia\n\nExcursiones.", mcp: dict | None = {"name": "tours"}) -> dict[str, respx.Route]:
    def resp(body, ctype="text/plain"):
        if body is None:
            return httpx.Response(404)
        if isinstance(body, dict):
            return httpx.Response(200, json=body)
        return httpx.Response(200, text=body, headers={"content-type": ctype})

    return {
        "page": upstream.get(f"{SITE}/").mock(return_value=resp(page if page is not None else full_page(), "text/html")),
        "robots": upstream.get(f"{SITE}/robots.txt").mock(return_value=resp(robots)),
        "llms": upstream.get(f"{SITE}/llms.txt").mock(return_value=resp(llms)),
        "mcp": upstream.get(f"{SITE}/.well-known/mcp.json").mock(return_value=resp(mcp)),
        "sitemap": upstream.get(f"{SITE}/sitemap.xml").mock(return_value=httpx.Response(404)),
        "full": upstream.get(f"{SITE}/llms-full.txt").mock(return_value=httpx.Response(404)),
    }


async def test_ac01_complete_travel_site_is_ready(
    http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    routes = mock_site(upstream)
    response = await http.post(ROUTE, json={"url": "tours.example.com", "profile": "travel"}, headers=KEY)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["score"] == 100 and body["verdict"] == "READY"
    assert all(c["passed"] and c["fix"] is None for c in body["checks"])
    assert "touristtrip" in body["jsonld_types"] and body["url"] == f"{SITE}/"
    assert routes["sitemap"].call_count == 0 and routes["full"].call_count == 0
    assert helpers.credits_of(db_path) == 8


async def test_ac02_empty_site_is_not_ready(http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str) -> None:
    mock_site(upstream, page="<html><body>hola</body></html>", robots=None, llms=None, mcp=None)
    body = (await http.post(ROUTE, json={"url": f"{SITE}/", "profile": "commerce"}, headers=KEY)).json()
    assert body["verdict"] == "NOT_READY"
    failed = {c["id"] for c in body["checks"] if not c["passed"]}
    assert failed == {"llms_txt", "structured_data", "machine_prices", "agent_interface", "sitemap", "page_basics"}
    assert all(c["fix"] for c in body["checks"] if not c["passed"])
    assert body["score"] == 15  # robots ausente no bloquea


def test_ac03_robots_rules() -> None:
    assert robots_blocks_agents("User-agent: GPTBot\nDisallow: /\n") == ["gptbot"]
    everyone = robots_blocks_agents("User-agent: *\nDisallow: /\n\nUser-agent: ClaudeBot\nAllow: /\n")
    assert "claudebot" not in everyone and "gptbot" in everyone
    assert robots_blocks_agents("User-agent: *\nDisallow: /admin\n") == []
    grouped = robots_blocks_agents("User-agent: GPTBot\nUser-agent: PerplexityBot\nDisallow: /\n")
    assert grouped == ["gptbot", "perplexitybot"]


async def test_ac03_blocked_robots_names_the_agent(http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str) -> None:
    mock_site(upstream, robots="User-agent: GPTBot\nDisallow: /\nSitemap: https://tours.example.com/s.xml")
    body = (await http.post(ROUTE, json={"url": SITE, "profile": "travel"}, headers=KEY)).json()
    robots = next(c for c in body["checks"] if c["id"] == "robots_allow_agents")
    assert not robots["passed"] and "gptbot" in robots["detail"] and body["score"] == 85


async def test_ac04_docs_profile(http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str) -> None:
    routes = mock_site(upstream)
    routes["full"].mock(return_value=httpx.Response(200, text="# Docs\n\nTodo."))
    body = (await http.post(ROUTE, json={"url": SITE, "profile": "docs"}, headers=KEY)).json()
    ids = {c["id"]: c["passed"] for c in body["checks"]}
    assert "machine_prices" not in ids and ids["llms_full_or_markdown"] is True
    assert ids["structured_data"] is False  # TouristTrip no es un tipo de documentación


@pytest.mark.parametrize("url", ["http://tours.example.com/", "https://tours.example.com:8443/"])
async def test_ac05_bad_url_is_422(http: httpx.AsyncClient, api_key: str, db_path: str, url: str) -> None:
    response = await http.post(ROUTE, json={"url": url}, headers=KEY)
    assert response.status_code == 422 and helpers.credits_of(db_path) == 10


async def test_ac05_unreachable_or_private_is_404_without_charge(
    http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    upstream.get(f"{SITE}/").mock(return_value=httpx.Response(500))
    assert (await http.post(ROUTE, json={"url": SITE}, headers=KEY)).status_code == 404
    assert (await http.post(ROUTE, json={"url": "https://internal.example.com/"}, headers=KEY)).status_code == 404
    assert helpers.credits_of(db_path) == 10


async def test_ac05_price_in_402(http: httpx.AsyncClient) -> None:
    response = await http.post(ROUTE, json={"url": SITE})
    assert response.status_code == 402
    assert response.json()["amount_usdc"] == "0.10" and response.json()["credits_required"] == 2


async def test_ac06_large_page_is_truncated(http: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str) -> None:
    mock_site(upstream, page=full_page() + "<p>" + "x" * 700_000 + "</p>")
    response = await http.post(ROUTE, json={"url": SITE, "profile": "travel"}, headers=KEY)
    assert response.status_code == 200 and response.json()["score"] == 100

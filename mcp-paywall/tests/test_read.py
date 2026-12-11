"""Tests for pay per read (spec 15, section 7, in the DM Agentic repo)."""

from __future__ import annotations

import httpx
import pytest

from dm_paywall import Paywall, PaywallConfig, PayPerReadMiddleware
from tests.test_paywall import BASE_RPC, TX, WALLET, Upstream, receipt

ARTICLE = b"<html><body>Full article</body></html>"


async def site(scope, receive, send) -> None:
    status = 404 if scope["path"].startswith("/missing") else 200
    await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"text/html")]})
    await send({"type": "http.response.body", "body": ARTICLE})


@pytest.fixture
def paywall(tmp_path, upstream: Upstream) -> Paywall:
    config = PaywallConfig(db_path=str(tmp_path / "read.db"), base_wallet=WALLET, base_rpc_url=BASE_RPC)
    client = httpx.AsyncClient(transport=httpx.MockTransport(upstream.handler))
    return Paywall(config, {"read": ("0.01", 1), "premium": ("0.05", 5)}, http_client=client)


@pytest.fixture
def upstream() -> Upstream:
    return Upstream()


def client(paywall: Paywall, **kwargs) -> httpx.AsyncClient:
    app = PayPerReadMiddleware(site, paywall, **kwargs)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://news.test")


async def test_people_and_search_crawlers_read_free(paywall: Paywall) -> None:
    async with client(paywall) as http:
        for ua in ("Mozilla/5.0 (Macintosh)", "Mozilla/5.0 (compatible; Googlebot/2.1)"):
            response = await http.get("/2026/story", headers={"User-Agent": ua})
            assert response.status_code == 200 and response.content == ARTICLE


async def test_agent_without_payment_gets_402_terms(paywall: Paywall) -> None:
    async with client(paywall) as http:
        response = await http.get("/2026/story", headers={"User-Agent": "Mozilla/5.0; GPTBot/1.2"})
        assert response.status_code == 402
        body = response.json()
        assert body["error"] == "payment_required" and body["amount_usdc"] == "0.01"
        assert body["resource"] == "/2026/story" and body["accepts"][0]["pay_to"] == WALLET
        assert (await http.get("/robots.txt", headers={"User-Agent": "ClaudeBot"})).status_code == 200


async def test_agent_with_credits_is_charged_only_on_success(paywall: Paywall) -> None:
    key = paywall.ledger.issue_key("Agent Co", 3)
    async with client(paywall) as http:
        ok = await http.get("/2026/story", headers={"X-API-Key": key})
        assert ok.status_code == 200 and ok.content == ARTICLE
        assert ok.headers["x-paywall-charged"] == "0.01 USDC"
        missing = await http.get("/missing", headers={"X-API-Key": key})
        assert missing.status_code == 404
    assert paywall.ledger.find_key(key).credits == 2


async def test_x402_proof_and_prefix_prices(paywall: Paywall, upstream: Upstream) -> None:
    upstream.rpc = receipt(50_000)
    async with client(paywall, prices_by_prefix={"/": "read", "/premium": "premium"}) as http:
        response = await http.get("/premium/report", headers={"X-Payment-Tx": f"base:{TX}"})
        assert response.status_code == 200
        again = await http.get("/premium/report", headers={"X-Payment-Tx": f"base:{TX}"})
        assert again.status_code == 402 and again.json()["error"] == "payment_already_used"


def test_unknown_price_name_is_rejected(paywall: Paywall) -> None:
    with pytest.raises(ValueError):
        PayPerReadMiddleware(site, paywall, prices_by_prefix={"/": "nope"})

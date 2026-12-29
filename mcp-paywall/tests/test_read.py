"""Tests for pay per read (spec 15, section 7, in the DM Agentic repo)."""

from __future__ import annotations

import httpx
import pytest

from dm_paywall import Paywall, PaywallConfig, PayPerReadMiddleware
from dm_paywall.x402 import decode
from tests.test_paywall import FACILITATOR, TX, WALLET, Upstream, signed

ARTICLE = b"<html><body>Full article</body></html>"


async def site(scope, receive, send) -> None:
    status = 404 if scope["path"].startswith("/missing") else 200
    await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"text/html")]})
    await send({"type": "http.response.body", "body": ARTICLE})


@pytest.fixture
def paywall(tmp_path, upstream: Upstream) -> Paywall:
    config = PaywallConfig(db_path=str(tmp_path / "read.db"), base_wallet=WALLET, facilitator_url=FACILITATOR)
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
        assert body["resource"]["url"] == "https://news.test/2026/story" and body["accepts"][0]["payTo"] == WALLET
        assert decode(response.headers["payment-required"])["accepts"] == body["accepts"]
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


async def test_x402_payment_and_prefix_prices(paywall: Paywall, upstream: Upstream) -> None:
    async with client(paywall, prices_by_prefix={"/": "read", "/premium": "premium"}) as http:
        short = await http.get("/premium/report", headers=signed(10_000))
        assert short.status_code == 402 and short.json()["error"] == "invalid_payment_proof"
        response = await http.get("/premium/report", headers=signed(50_000))
        assert response.status_code == 200 and decode(response.headers["payment-response"])["transaction"] == TX
        again = await http.get("/premium/report", headers=signed(50_000))
        assert again.status_code == 402 and again.json()["error"] == "payment_already_used"
        old = await http.get("/premium/report", headers={"X-Payment-Tx": f"base:{TX}"})
        assert old.status_code == 402 and old.json()["error"] == "payment_method_retired"
        assert (await http.get("/premium/report", headers={"X-API-Key": "no"})).status_code == 401


async def test_failed_settlement_withholds_the_page(paywall: Paywall, upstream: Upstream) -> None:
    upstream.settle = {"success": False, "errorReason": "insufficient_funds"}
    async with client(paywall) as http:
        failed = await http.get("/2026/story", headers=signed())
        assert failed.status_code == 402 and ARTICLE not in failed.content
        assert decode(failed.headers["payment-response"])["errorReason"] == "insufficient_funds"
        upstream.settle = httpx.ConnectError("down")
        assert (await http.get("/2026/story", headers=signed())).status_code == 503


def test_unknown_price_name_is_rejected(paywall: Paywall) -> None:
    with pytest.raises(ValueError):
        PayPerReadMiddleware(site, paywall, prices_by_prefix={"/": "nope"})

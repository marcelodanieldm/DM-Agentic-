"""Pay per read: AI agents pay per page, people read for free.

ASGI middleware for any website or API (Starlette, FastAPI, Django ASGI...). For GET and HEAD requests under the
priced paths it looks at the caller:

- A person or a regular search crawler passes through untouched.
- An AI agent (known User-Agent, a Signature-Agent header, or payment headers) without credentials gets
  402 with the price and how to pay in USDC (x402) or with credits.
- An AI agent with X-API-Key or X-Payment-Tx gets the page, and is charged only if the page answered 2xx.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable

from dm_paywall.asgi import _credentials, _header, _run, _send_raw
from dm_paywall.core import PaymentRequired, Paywall

DEFAULT_AGENT_PATTERNS: tuple[str, ...] = (
    "GPTBot", "ChatGPT-User", "OAI-SearchBot", "ClaudeBot", "Claude-User", "Claude-SearchBot", "anthropic-ai",
    "PerplexityBot", "Perplexity-User", "CCBot", "Bytespider", "Amazonbot", "meta-externalagent",
    "meta-externalfetcher", "cohere-ai", "Diffbot", "MistralAI-User", "DuckAssistBot", "YouBot", "Timpibot",
)
DEFAULT_FREE_PATHS: tuple[str, ...] = ("/robots.txt", "/llms.txt", "/llms-full.txt", "/sitemap.xml", "/favicon.ico")


class PayPerReadMiddleware:
    def __init__(
        self,
        app,
        paywall: Paywall,
        *,
        prices_by_prefix: dict[str, str] | None = None,
        agent_patterns: Iterable[str] = DEFAULT_AGENT_PATTERNS,
        free_paths: Iterable[str] = DEFAULT_FREE_PATHS,
    ) -> None:
        self.app = app
        self.paywall = paywall
        self.prefixes = sorted((prices_by_prefix or {"/": "read"}).items(), key=lambda kv: len(kv[0]), reverse=True)
        for _, name in self.prefixes:
            if paywall.price_of(name) is None:
                raise ValueError(f"price '{name}' is not in the paywall price table")
        patterns = [re.escape(p) for p in agent_patterns]
        self.agents = re.compile("|".join(patterns), re.IGNORECASE) if patterns else None
        self.free_paths = {p.rstrip("/") or "/" for p in free_paths}

    def price_name(self, path: str) -> str | None:
        if (path.rstrip("/") or "/") in self.free_paths:
            return None
        for prefix, name in self.prefixes:
            if path == prefix or path.startswith(prefix.rstrip("/") + "/") or prefix == "/":
                return name
        return None

    def is_agent(self, scope: dict) -> bool:
        if _header(scope, b"x-api-key") or _header(scope, b"x-payment-tx") or _header(scope, b"signature-agent"):
            return True
        user_agent = _header(scope, b"user-agent") or ""
        return bool(self.agents and self.agents.search(user_agent))

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["method"] not in ("GET", "HEAD"):
            await self.app(scope, receive, send)
            return
        name = self.price_name(scope["path"])
        price = self.paywall.price_of(name) if name else None
        if price is None or price.is_free or not self.is_agent(scope):
            await self.app(scope, receive, send)
            return

        try:
            charge = await self.paywall.authorize(name, **_credentials(scope))
        except PaymentRequired as exc:
            await self._payment_required(send, exc, scope["path"])
            return

        status, headers, body = await _run(self.app, scope, b"")
        if 200 <= status < 300:
            failure = self.paywall.settle(charge)
            if failure:
                await self._payment_required(send, PaymentRequired(failure, self.paywall.terms(name)), scope["path"])
                return
            headers = [*headers, (b"x-paywall-charged", f"{price.usdc:f} USDC".encode())]
        await _send_raw(send, status, headers, body)

    async def _payment_required(self, send, exc: PaymentRequired, path: str) -> None:
        payload = {**exc.payload(), "resource": path,
                   "how_to_pay": "Retry with X-API-Key (prepaid credits) or X-Payment-Tx: base:<tx_hash> or "
                                 "solana:<signature> after paying amount_usdc in USDC to pay_to."}
        body = json.dumps(payload, ensure_ascii=False).encode()
        status = 503 if exc.retryable else 402
        await _send_raw(send, status, [(b"content-type", b"application/json"),
                                       (b"content-length", str(len(body)).encode())], body)

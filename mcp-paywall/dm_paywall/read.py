"""Pay per read: AI agents pay per page, people read for free.

ASGI middleware for any website or API (Starlette, FastAPI, Django ASGI...). For GET and HEAD requests under the
priced paths it looks at the caller:

- A person or a regular search crawler passes through untouched.
- An AI agent (known User-Agent, a Signature-Agent header, or payment headers) without credentials gets
  402 with the price and how to pay in USDC (x402) or with credits.
- An AI agent with X-API-Key or PAYMENT-SIGNATURE gets the page, and is charged only if the page answered 2xx.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable

from dm_paywall.asgi import _credentials, _header, _run, _send_raw
from dm_paywall.core import PaymentRequired, Paywall
from dm_paywall.x402 import encode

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
        names = (b"x-api-key", b"payment-signature", b"x-payment-tx", b"signature-agent")
        if any(_header(scope, name) for name in names):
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

        host = _header(scope, b"host") or "localhost"
        resource = f"{scope.get('scheme', 'https')}://{host}{scope['path']}"
        try:
            charge = await self.paywall.authorize(name, resource=resource, **_credentials(scope))
        except PaymentRequired as exc:
            await self._payment_required(send, exc)
            return

        status, headers, body = await _run(self.app, scope, b"")
        if 200 <= status < 300:
            error = await self.paywall.settle(charge)
            if error:
                receipt = charge.receipt if charge else None
                await self._payment_required(send, await self.paywall.failure(error, name, resource), receipt)
                return
            headers = [*headers, (b"x-paywall-charged", f"{price.usdc:f} USDC".encode())]
            if charge and charge.receipt:
                headers.append((b"payment-response", encode(charge.receipt).encode()))
        await _send_raw(send, status, headers, body)

    async def _payment_required(self, send, exc: PaymentRequired, receipt: dict | None = None) -> None:
        body = json.dumps(exc.payload(), ensure_ascii=False).encode()
        headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
        if exc.terms is not None:
            required = {"error": exc.error, **{key: exc.terms[key] for key in ("x402Version", "resource", "accepts")}}
            required["resource"] = {**required["resource"], "mimeType": "text/html"}
            headers.append((b"payment-required", encode(required).encode()))
        if receipt:
            headers.append((b"payment-response", encode(receipt).encode()))
        status = 503 if exc.retryable else 402 if exc.terms is not None else 401
        await _send_raw(send, status, headers, body)

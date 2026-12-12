"""Página de venta en `GET /` para navegadores (specs/07-landing-and-checkout.spec.md)."""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from html import escape
from pathlib import Path

from src.config import Settings

STATIC_DIR = Path(__file__).resolve().parent / "static"
TEMPLATE_PATH = STATIC_DIR / "landing.html"
LOGO_PATH = STATIC_DIR / "dm-global-logo.svg"
FALLBACK_URL = "https://dmglobal.tech"
NUMBER_WORDS = {3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten"}

# Texto de venta por ruta. El precio y la herramienta MCP salen de PRICING y TOOL_DEFINITIONS.
SERVICE_COPY: dict[str, tuple[str, str, str]] = {
    "/v1/pre-trade": (
        "Pre-trade token scanner",
        "Checks a Base or Solana token with GoPlus before your bot buys it: honeypots, mint rights, taxes. "
        "Returns SAFE, CAUTION or REJECT.",
        "var(--coral)",
    ),
    "/v1/audit-llm": (
        "LLM answer auditor",
        "Tells you whether an answer is backed by its source and free of personal data, before your user "
        "sees it. Any language in, English report out.",
        "var(--blue)",
    ),
    "/v1/oracle-latam": (
        "LatAm FX oracle",
        "Official and crypto dollar rates for Argentina, Brazil and Mexico, the spread between them and an "
        "arbitrage signal.",
        "var(--green)",
    ),
    "/v1/tourism/china-adapt": (
        "China-ready travel listings",
        "Turns a tour description into a Xiaohongshu title and listing in Simplified Chinese, with a "
        "suggested price in yuan.",
        "var(--yellow)",
    ),
    "/v1/agent-trust": (
        "Agent trust score",
        "Before your agent pays another agent, check it: ERC-8004 identity, registration file, verified "
        "domain, live endpoint and on-chain feedback, rolled into a 0-100 score.",
        "var(--blue)",
    ),
    "/v1/latam/tax-id": (
        "Tax id check: LatAm, China, India",
        "CUIT/CUIL, CPF, CNPJ, RFC, NIT, China's USCC and India's GSTIN and PAN: format and check digit "
        "before your agent invoices or pays.",
        "var(--green)",
    ),
    "/v1/latam/business-day": (
        "Business days: LatAm, China, India",
        "Is it a business day in Argentina, Brazil, Mexico, Colombia, China or India? National holidays, "
        "China's make-up workdays and the next business day.",
        "var(--yellow)",
    ),
    "/v1/latam/counterparty": (
        "Counterparty check",
        "Tax id, business day and dollar rates in one call, with a checksum you can keep for your records.",
        "var(--coral)",
    ),
    "/v1/kya": (
        "Know Your Agent",
        "Allow, review or block an AI agent before it pays, from its on-chain identity, trust score and your rules.",
        "var(--coral)",
    ),
    "/v1/travel/booking-guard": (
        "Travel booking guard",
        "Before your travel agent pays: approve, ask a person or block, from your limits, dates and refund terms.",
        "var(--coral)",
    ),
    "/v1/spend/check": (
        "Spending limits for agents",
        "Before an agent pays: approve, ask a person or block, with running totals per agent, day, month and team.",
        "var(--coral)",
    ),
    "/v1/commerce/catalog": (
        "Store catalog for agents",
        "A product list or CSV becomes schema.org data, llms.txt and a JSON feed agents can search and buy from.",
        "var(--coral)",
    ),
    "/v1/commerce/search": (
        "Search a store",
        "Free search in store catalogs published on the Hub: price, availability and buy link.",
        "var(--green)",
    ),
    "/v1/quality/report": (
        "Agent quality report",
        "A week of conversations becomes a score, invented answers, unanswered questions and a report for WhatsApp.",
        "var(--coral)",
    ),
    "/v1/localize": (
        "Translation for agents",
        "Product and travel texts in English, Spanish, Portuguese or Chinese, with prices and links checked.",
        "var(--coral)",
    ),
    "/v1/agent-ready": (
        "Agent-ready website check",
        "Can AI agents read, price and buy from this site? robots.txt, llms.txt, schema.org prices, MCP and a "
        "fix for every gap.",
        "var(--blue)",
    ),
    "/v1/travel-bridge": (
        "Travel catalog",
        "A sample catalog of travel packages with titles in Mandarin, English or Spanish and the payment "
        "methods each accepts.",
        "var(--navy)",
    ),
}


@lru_cache
def _template() -> str:
    return TEMPLATE_PATH.read_text(encoding="utf-8")


@lru_cache
def _logo() -> str:
    return LOGO_PATH.read_text(encoding="utf-8").strip()


def _usdc(value: Decimal) -> str:
    return f"{value:f}"


def _service_cards() -> tuple[str, int]:
    from src.gateway import PRICING
    from src.mcp_server import TOOL_DEFINITIONS

    tools = {definition.endpoint: definition for definition in TOOL_DEFINITIONS}
    cards: list[str] = []
    for path, price in PRICING.items():
        name, blurb, color = SERVICE_COPY.get(path, (path, "", "var(--navy)"))
        tool = tools.get(path)
        method = tool.method if tool else "POST"
        tool_name = tool.name if tool else ""
        if price.is_free:
            price_html = '<span class="price">Free</span>'
        else:
            unit = "credit" if price.credits == 1 else "credits"
            price_html = (
                f'<span class="price">{escape(_usdc(price.usdc))} <small>USDC</small></span>'
                f"<small class=\"mono\">or {price.credits} {unit}</small>"
            )
        cards.append(
            f'<article class="card{" free" if price.is_free else ""}">'
            f'<span class="chip" style="background:{color}"><i></i></span>'
            f"<h3>{escape(name)}</h3>"
            f"<p>{escape(blurb)}</p>"
            f'<code class="mono">{escape(method)} {escape(path)}</code>'
            f'<div class="meta">{price_html}</div>'
            f'<small>MCP tool <span class="tool mono">{escape(tool_name)}</span></small>'
            "</article>"
        )
    return "\n".join(cards), len(cards)


def _yield_rows(pack_credits: int) -> tuple[str, str]:
    from src.gateway import PRICING

    rows: list[str] = []
    paid = [(path, price) for path, price in PRICING.items() if not price.is_free]
    for path, price in paid:
        name = SERVICE_COPY.get(path, (path, "", ""))[0]
        rows.append(f"<tr><td>{escape(name)}</td><td>{pack_credits // price.credits:,} calls</td></tr>")
    minimum = min((price.usdc for _, price in paid), default=Decimal("0"))
    return "\n".join(rows), _usdc(minimum)


def render_landing(settings: Settings, version: str) -> str:
    from src.webhooks import CREDITS_PER_LICENSE

    checkout = settings.checkout_url
    cards, count = _service_cards()
    rows, min_price = _yield_rows(CREDITS_PER_LICENSE)
    price = settings.credits_pack_price_usd
    if price > 0:
        amount = f"{price:,.2f}".removesuffix(".00")
        price_html = f'<p class="price" style="font-size:30px">${escape(amount)} <small>one-time</small></p>'
    else:
        price_html = ""

    values = {
        "{{LOGO}}": _logo(),
        "{{CHECKOUT_URL}}": escape(checkout or FALLBACK_URL, quote=True),
        "{{CHECKOUT_SHOWN}}": escape(checkout or "https://…", quote=True),
        "{{BUY_LABEL}}": "Buy credits" if checkout else "Get credits",
        "{{SERVICE_CARDS}}": cards,
        "{{SERVICE_COUNT}}": str(count),
        "{{SERVICE_COUNT_WORD}}": NUMBER_WORDS.get(count, str(count)),
        "{{PACK_CREDITS}}": f"{CREDITS_PER_LICENSE:,}",
        "{{PACK_PRICE}}": price_html,
        "{{YIELD_ROWS}}": rows,
        "{{MIN_PRICE}}": escape(min_price),
        "{{VERSION}}": escape(version),
    }
    page = _template()
    for placeholder, value in values.items():
        page = page.replace(placeholder, value)
    return page

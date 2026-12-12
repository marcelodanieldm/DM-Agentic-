"""Página de venta en `GET /` para navegadores (specs/07-landing-and-checkout.spec.md)."""

from __future__ import annotations

import re
from decimal import Decimal
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import NamedTuple

from src.config import Settings

STATIC_DIR = Path(__file__).resolve().parent / "static"
TEMPLATE_PATH = STATIC_DIR / "landing.html"
LOGO_PATH = STATIC_DIR / "dm-global-logo.svg"
FALLBACK_URL = "https://dmglobal.tech"
NUMBER_WORDS = {3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten",
                11: "Eleven", 12: "Twelve", 13: "Thirteen", 14: "Fourteen", 15: "Fifteen", 16: "Sixteen",
                17: "Seventeen", 18: "Eighteen", 19: "Nineteen", 20: "Twenty"}

class ServiceInfo(NamedTuple):
    """Ficha de venta de una ruta. El precio y la herramienta MCP salen de PRICING y TOOL_DEFINITIONS."""

    name: str
    blurb: str
    color: str
    area: str
    use_when: str
    returns: tuple[str, ...]
    page: str | None = None


# Las cuatro áreas del catálogo, en el orden de la página: (id, título, color, texto de fondo, problema, resultado).
AREAS: tuple[tuple[str, str, str, str, str, str], ...] = (
    ("trust", "Trust and payments", "var(--blue)", "var(--white)",
     "Agents now pay other agents, stores and travel sites. Someone has to say yes, ask a person or stop it.",
     "Every payment checked against your rules, with a record you can audit."),
    ("quality", "Quality and safety", "var(--coral)", "var(--navy)",
     "Agents make things up, leak personal data and miss what customers ask.",
     "Answers checked against your sources and a weekly score for each agent."),
    ("commerce", "Commerce and travel", "var(--yellow)", "var(--navy)",
     "Shoppers ask agents to find and buy. Most stores and tours are invisible to them.",
     "Catalogs, prices and buy links agents can read, in four languages."),
    ("latam", "LatAm and Asia data", "var(--green)", "var(--navy)",
     "Agents that invoice or pay in Latin America, China or India need local rules and rates.",
     "Tax ids, business days and dollar rates in one call each."),
)

SERVICE_COPY: dict[str, ServiceInfo] = {
    "/v1/pre-trade": ServiceInfo(
        "Pre-trade token scanner",
        "Checks a Base or Solana token with GoPlus before your bot buys it: honeypots, mint rights, taxes. "
        "Returns SAFE, CAUTION or REJECT.",
        "var(--blue)", "trust",
        "A trading agent is about to buy a token it has never seen.",
        ("SAFE / CAUTION / REJECT", "risk flags", "buy and sell tax"),
    ),
    "/v1/agent-trust": ServiceInfo(
        "Agent trust score",
        "Before your agent pays another agent, check it: ERC-8004 identity, registration file, verified "
        "domain, live endpoint and on-chain feedback, rolled into a 0-100 score.",
        "var(--blue)", "trust",
        "Your agent is about to hire or pay an agent it does not know.",
        ("0-100 score", "TRUSTED / CAUTION / UNTRUSTED", "failed checks"),
    ),
    "/v1/kya": ServiceInfo(
        "Know Your Agent",
        "Allow, review or block an AI agent before it pays, from its on-chain identity, trust score and your rules.",
        "var(--blue)", "trust",
        "An AI agent wants to buy from your store or API.",
        ("ALLOW / REVIEW / BLOCK", "reasons", "trust details"),
        "/kya",
    ),
    "/v1/spend/check": ServiceInfo(
        "Spending limits for agents",
        "Before an agent pays: approve, ask a person or block, with running totals per agent, day, month and team.",
        "var(--blue)", "trust",
        "Your agents buy ads, supplies or services with a company card or wallet.",
        ("APPROVE / ASK_HUMAN / BLOCK", "spent this month", "approval message"),
        "/spend",
    ),
    "/v1/travel/booking-guard": ServiceInfo(
        "Travel booking guard",
        "Before your travel agent pays: approve, ask a person or block, from your limits, dates and refund terms.",
        "var(--blue)", "trust",
        "A booking agent is about to pay for a hotel, flight or tour.",
        ("APPROVE / ASK_HUMAN / BLOCK", "per-night price", "decision id"),
        "/travel",
    ),
    "/v1/audit-llm": ServiceInfo(
        "LLM answer auditor",
        "Tells you whether an answer is backed by its source and free of personal data, before your user "
        "sees it. Any language in, English report out.",
        "var(--coral)", "quality",
        "Your agent answers customers from your documents and must not invent.",
        ("approved yes / no", "faithfulness 0-1", "personal data found"),
        "/qa",
    ),
    "/v1/quality/report": ServiceInfo(
        "Agent quality report",
        "A week of conversations becomes a score, invented answers, unanswered questions and a report for WhatsApp.",
        "var(--coral)", "quality",
        "You run a sales or support agent on WhatsApp and want to know if it sells well.",
        ("0-100 score", "invented answers", "unanswered questions", "report text"),
        "/quality",
    ),
    "/v1/agent-ready": ServiceInfo(
        "Agent-ready website check",
        "Can AI agents read, price and buy from this site? robots.txt, llms.txt, schema.org prices, MCP and a "
        "fix for every gap.",
        "var(--coral)", "quality",
        "You want ChatGPT, Claude or Perplexity to find and recommend a website.",
        ("0-100 score", "READY / PARTIAL / NOT_READY", "a fix for each gap"),
        "/ready",
    ),
    "/v1/commerce/catalog": ServiceInfo(
        "Store catalog for agents",
        "A product list or CSV becomes schema.org data, llms.txt and a JSON feed agents can search and buy from.",
        "var(--yellow)", "commerce",
        "You sell on Tiendanube, WooCommerce or a spreadsheet and want AI shoppers to find you.",
        ("schema.org data", "llms.txt", "JSON feed", "what each product is missing"),
        "/commerce",
    ),
    "/v1/commerce/search": ServiceInfo(
        "Search a store",
        "Free search in store catalogs published on the Hub: price, availability and buy link.",
        "var(--yellow)", "commerce",
        "A shopping agent looks for a product in a store published on the Hub.",
        ("products", "price and stock", "buy link"),
        "/commerce",
    ),
    "/v1/localize": ServiceInfo(
        "Translation for agents",
        "Product and travel texts in English, Spanish, Portuguese or Chinese, with prices and links checked.",
        "var(--yellow)", "commerce",
        "Your catalog must reach buyers and agents in other languages without breaking prices.",
        ("translated texts", "integrity check", "changed prices or links"),
        "/localize",
    ),
    "/v1/tourism/china-adapt": ServiceInfo(
        "China-ready travel listings",
        "Turns a tour description into a Xiaohongshu title and listing in Simplified Chinese, with a "
        "suggested price in yuan.",
        "var(--yellow)", "commerce",
        "You sell tours and want to reach Chinese travelers.",
        ("title in Chinese", "Xiaohongshu copy", "price in yuan"),
    ),
    "/v1/travel-bridge": ServiceInfo(
        "Travel catalog",
        "A sample catalog of travel packages with titles in Mandarin, English or Spanish and the payment "
        "methods each accepts.",
        "var(--yellow)", "commerce",
        "You are testing a travel agent and need packages to search.",
        ("packages", "localized titles", "payment methods"),
    ),
    "/v1/oracle-latam": ServiceInfo(
        "LatAm FX oracle",
        "Official and crypto dollar rates for Argentina, Brazil and Mexico, the spread between them and an "
        "arbitrage signal.",
        "var(--green)", "latam",
        "Your agent quotes, pays or settles in pesos or reais.",
        ("official rate", "crypto rate", "spread", "arbitrage signal"),
    ),
    "/v1/latam/tax-id": ServiceInfo(
        "Tax id check: LatAm, China, India",
        "CUIT/CUIL, CPF, CNPJ, RFC, NIT, China's USCC and India's GSTIN and PAN: format and check digit "
        "before your agent invoices or pays.",
        "var(--green)", "latam",
        "Your agent is about to invoice or pay a company abroad.",
        ("valid yes / no", "id type", "person or company"),
    ),
    "/v1/latam/business-day": ServiceInfo(
        "Business days: LatAm, China, India",
        "Is it a business day in Argentina, Brazil, Mexico, Colombia, China or India? National holidays, "
        "China's make-up workdays and the next business day.",
        "var(--green)", "latam",
        "Your agent schedules a payment, a delivery or a deadline.",
        ("business day yes / no", "holiday name", "next business day"),
    ),
    "/v1/latam/counterparty": ServiceInfo(
        "Counterparty check",
        "Tax id, business day and dollar rates in one call, with a checksum you can keep for your records.",
        "var(--green)", "latam",
        "You want the three checks above before one payment, in a single call.",
        ("OK / INVALID_TAX_ID", "flags", "rates", "checksum"),
    ),
}

# Paquetes para negocios, agrupados por objetivo: (título, color, texto de fondo, [(nombre, ruta, texto)]).
BUSINESS_GOALS: tuple[tuple[str, str, str, tuple[tuple[str, str, str], ...]], ...] = (
    ("Sell to AI agents", "var(--yellow)", "var(--navy)", (
        ("Agent-ready sites", "/ready", "Let AI agents find, price and book your business."),
        ("Agent-ready store", "/commerce", "Your store, buyable by AI agents: catalog, buy links and checkout."),
        ("Translation", "/localize", "Your catalog in four languages, with prices checked."),
        ("Pay per read", "/publishers", "People read free; AI agents pay per page."),
    )),
    ("Control what agents pay", "var(--blue)", "var(--white)", (
        ("Know Your Agent", "/kya", "Decide which AI agents can buy from you."),
        ("Spending limits", "/spend", "Let your agents buy within your limits, per agent, month and team."),
        ("Travel agents", "/travel", "Booking agents that pay only within your rules."),
    )),
    ("Run your own agents well", "var(--coral)", "var(--navy)", (
        ("Digital staff", "/staff", "Rent a receptionist, sales rep or revenue manager that works 24/7."),
        ("Agent QA", "/qa", "Attack tests and a report before your agent meets real customers."),
        ("Agent quality report", "/quality", "Weekly score for your WhatsApp agent: sales, invented answers and "
         "unanswered questions."),
    )),
)



@lru_cache
def _template() -> str:
    return TEMPLATE_PATH.read_text(encoding="utf-8")


@lru_cache
def _logo() -> str:
    return LOGO_PATH.read_text(encoding="utf-8").strip()


def _usdc(value: Decimal) -> str:
    return f"{value:f}"


def _t(lang: str, key: str) -> str:
    from src.landing_i18n import STRINGS

    return STRINGS[lang][key]


def _amount(text: str) -> float:
    compact = text.replace(" ", "")
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", compact):
        compact = re.sub(r"[.,]", "", compact)
    return float(compact.replace(",", "."))


def _price_html(price: object, lang: str = "en") -> str:
    if price.is_free:  # type: ignore[attr-defined]
        return f'<span class="price">{_t(lang, "free")}</span>'
    credits = price.credits  # type: ignore[attr-defined]
    unit = _t(lang, "or_credit") if credits == 1 else _t(lang, "or_credits").replace("[N]", str(credits))
    return (
        f'<span class="price">{escape(_usdc(price.usdc))} <small>USDC</small></span>'  # type: ignore[attr-defined]
        f'<small class="mono">{unit}</small>'
    )


def _ordered_services() -> list[tuple[str, ServiceInfo]]:
    from src.gateway import PRICING

    order = {area[0]: index for index, area in enumerate(AREAS)}
    known = [(path, SERVICE_COPY[path]) for path in PRICING if path in SERVICE_COPY]
    unknown = [(path, ServiceInfo(path, "", "var(--navy)", "latam", "", ())) for path in PRICING
               if path not in SERVICE_COPY]
    return sorted(known, key=lambda item: order[item[1].area]) + unknown


def _service_text(path: str, info: ServiceInfo, lang: str) -> tuple[str, str, str, tuple[str, ...]]:
    from src.landing_i18n import SERVICE_TEXT

    return SERVICE_TEXT.get(lang, {}).get(path, (info.name, info.blurb, info.use_when, info.returns))


def _area_text(area: tuple[str, str, str, str, str, str], lang: str) -> tuple[str, str, str]:
    from src.landing_i18n import AREA_TEXT

    return AREA_TEXT.get(lang, {}).get(area[0], (area[1], area[4], area[5]))


def _page_link(page: str, lang: str) -> str:
    from src.landing_i18n import PAGE_SUFFIX

    return page + PAGE_SUFFIX[lang]


def _service_cards(lang: str = "en") -> tuple[str, int]:
    from src.gateway import PRICING
    from src.mcp_server import TOOL_DEFINITIONS

    tools = {definition.endpoint: definition for definition in TOOL_DEFINITIONS}
    areas = {area[0]: area for area in AREAS}
    cards: list[str] = []
    for path, info in _ordered_services():
        price = PRICING[path]
        tool = tools.get(path)
        method = tool.method if tool else "POST"
        tool_name = tool.name if tool else ""
        area = areas[info.area]
        area_title = _area_text(area, lang)[0]
        name, blurb, use_when, returns_list = _service_text(path, info, lang)
        returns = "".join(f"<li>{escape(item)}</li>" for item in returns_list)
        when = (f'<p class="when"><b>{_t(lang, "use_when")}</b>{escape(use_when)}</p>' if use_when else "")
        more = (f'<a class="more" href="{escape(_page_link(info.page, lang), quote=True)}">'
                f'{_t(lang, "done_for_you")} &rarr;</a>' if info.page else "")
        cards.append(
            f'<article class="card a-{info.area}{" free" if price.is_free else ""}">'
            f'<div class="ctop"><span class="atag" style="background:{area[2]};color:{area[3]}">'
            f"{escape(area_title)}</span><div>{_price_html(price, lang)}</div></div>"
            f"<h3>{escape(name)}</h3>"
            f'<p class="blurb">{escape(blurb)}</p>'
            f"{when}"
            + (f'<div class="ret"><b>{_t(lang, "returns")}</b><ul class="pills">{returns}</ul></div>'
               if returns else "")
            + f'<div class="meta"><code class="mono">{escape(method)} {escape(path)}</code>'
            f'<small>MCP <span class="tool mono">{escape(tool_name)}</span></small></div>'
            f"{more}"
            "</article>"
        )
    return "\n".join(cards), len(cards)


def _area_counts() -> dict[str, int]:
    counts = {area[0]: 0 for area in AREAS}
    for _, info in _ordered_services():
        counts[info.area] = counts.get(info.area, 0) + 1
    return counts


def _area_cards(lang: str = "en") -> str:
    counts = _area_counts()
    cards = []
    for number, area in enumerate(AREAS, start=1):
        area_id, _, color, fg, _, _ = area
        title, problem, outcome = _area_text(area, lang)
        see = _t(lang, "see_services").replace("[COUNT]", str(counts[area_id]))
        cards.append(
            f'<article class="area" style="background:{color};color:{fg}">'
            f'<span class="glyph g{number}" aria-hidden="true"><i></i><i></i><i></i><i></i></span>'
            f"<h3>{escape(title)}</h3>"
            f'<span class="label">{_t(lang, "problem")}</span><p>{escape(problem)}</p>'
            f'<span class="label">{_t(lang, "outcome")}</span><p>{escape(outcome)}</p>'
            f'<label class="go" for="f-{area_id}">{see} &rarr;</label>'
            "</article>"
        )
    return "\n".join(cards)


def _filters(lang: str = "en") -> tuple[str, str]:
    counts = _area_counts()
    total = sum(counts.values())
    inputs = ['<input class="sr" type="radio" name="area" id="f-all" checked>']
    labels = [f'<label for="f-all">{_t(lang, "all")} <span>{total}</span></label>']
    for area in AREAS:
        area_id = area[0]
        inputs.append(f'<input class="sr" type="radio" name="area" id="f-{area_id}">')
        labels.append(f'<label for="f-{area_id}">{escape(_area_text(area, lang)[0])} '
                      f"<span>{counts[area_id]}</span></label>")
    return "".join(inputs), "".join(labels)


_MONTHLY = re.compile(r"month|m[eê]s", re.IGNORECASE)


def _from_price(slug: str, lang: str = "en") -> str:
    from src.landing_i18n import QA_FROM
    from src.service_pages import PAGES

    if slug == "qa":
        amount, unit = QA_FROM[lang]
    else:
        plans = [(plan[1], plan[2]) for plan in PAGES[slug][lang]["plans"]]
        # La puerta de entrada: si hay algo que no sea un abono mensual, el abono no cuenta como «desde».
        upfront = [plan for plan in plans if not _MONTHLY.search(plan[1])]
        amount, unit = min(upfront or plans, key=lambda plan: _amount(plan[0]))
    if _amount(amount) == 0:
        return _t(lang, "free_kit")
    return f"{_t(lang, 'from')} {amount} {unit}"


def _business_goals(lang: str = "en") -> str:
    from src.landing_i18n import GOAL_TITLES, PACKAGE_TEXT

    columns = []
    for index, (_, color, fg, packages) in enumerate(BUSINESS_GOALS):
        rows = []
        for name, href, text in packages:
            name, text = PACKAGE_TEXT.get(lang, {}).get(href, (name, text))
            rows.append(
                f'<a class="pkg" href="{escape(_page_link(href, lang), quote=True)}"><b>{escape(name)}</b>'
                f"<span>{escape(text)}</span><em>{escape(_from_price(href.strip('/'), lang))}</em></a>"
            )
        columns.append(f'<div class="goal"><h3 style="background:{color};color:{fg}">'
                       f"{escape(GOAL_TITLES[lang][index])}</h3>{''.join(rows)}</div>")
    return "\n".join(columns)


def _yield_rows(pack_credits: int, lang: str = "en") -> tuple[str, str]:
    from src.gateway import PRICING

    rows: list[str] = []
    paid = [(path, PRICING[path]) for path, _ in _ordered_services() if not PRICING[path].is_free]
    calls = _t(lang, "calls")
    for path, price in paid:
        name = _service_text(path, SERVICE_COPY.get(path, ServiceInfo(path, "", "", "latam", "", ())), lang)[0]
        count = f"{pack_credits // price.credits:,}"
        if lang != "en":
            count = count.replace(",", ".")
        rows.append(f"<tr><td>{escape(name)}</td><td>{count} {calls}</td></tr>")
    minimum = min((price.usdc for _, price in paid), default=Decimal("0"))
    return "\n".join(rows), _usdc(minimum)


def render_landing(settings: Settings, version: str, lang: str = "en") -> str:
    from src.landing_i18n import HTML_LANG, LANG_PATHS, LANG_SHORT, STRINGS
    from src.webhooks import CREDITS_PER_LICENSE

    checkout = settings.checkout_url
    cards, count = _service_cards(lang)
    filter_inputs, filter_labels = _filters(lang)
    rows, min_price = _yield_rows(CREDITS_PER_LICENSE, lang)
    price = settings.credits_pack_price_usd
    if price > 0:
        amount = f"{price:,.2f}".removesuffix(".00")
        price_html = (f'<p class="price" style="font-size:30px">${escape(amount)} '
                      f'<small>{_t(lang, "one_time")}</small></p>')
    else:
        price_html = ""
    pack = f"{CREDITS_PER_LICENSE:,}" if lang == "en" else f"{CREDITS_PER_LICENSE:,}".replace(",", ".")
    count_word = NUMBER_WORDS.get(count, str(count)) if lang == "en" else str(count)
    switch = "".join(
        f'<a href="{path}" hreflang="{HTML_LANG[code]}"{" aria-current=\"true\"" if code == lang else ""}>'
        f"{LANG_SHORT[code]}</a>"
        for code, path in LANG_PATHS.items()
    )
    alternates = "".join(
        f'<link rel="alternate" hreflang="{HTML_LANG[code]}" href="{path}">' for code, path in LANG_PATHS.items()
    )

    values = {
        "{{LOGO}}": _logo(),
        "{{HTML_LANG}}": HTML_LANG[lang],
        "{{ALTERNATES}}": alternates,
        "{{LANG_SWITCH}}": switch,
        "{{CHECKOUT_URL}}": escape(checkout or FALLBACK_URL, quote=True),
        "{{CHECKOUT_SHOWN}}": escape(checkout or "https://…", quote=True),
        "{{BUY_LABEL}}": _t(lang, "buy") if checkout else _t(lang, "get"),
        "{{SERVICE_CARDS}}": cards,
        "{{AREA_CARDS}}": _area_cards(lang),
        "{{FILTER_INPUTS}}": filter_inputs,
        "{{FILTER_LABELS}}": filter_labels,
        "{{BUSINESS_GOALS}}": _business_goals(lang),
        "{{PACK_CREDITS}}": pack,
        "{{PACK_PRICE}}": price_html,
        "{{YIELD_ROWS}}": rows,
        "{{VERSION}}": escape(version),
    }
    page = _template()
    for key, text in STRINGS[lang].items():
        page = page.replace("{{t." + key + "}}", text)
    for placeholder, value in values.items():
        page = page.replace(placeholder, value)
    return (page.replace("[COUNT_WORD]", count_word).replace("[COUNT]", str(count))
            .replace("[PACK]", pack).replace("[MIN_PRICE]", escape(min_price)))

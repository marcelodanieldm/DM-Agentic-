"""¿Está este sitio listo para agentes de IA? (specs/16-agent-ready.spec.md).

Descarga como máximo seis recursos públicos del sitio con las reglas SSRF de la spec 10 y puntúa de 0 a 100.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from src.errors import ResourceNotFoundError
from src.services.safe_fetch import FetchBlocked, SafeFetcher

PAGE_MAX_BYTES = 512 * 1024
AI_AGENTS = ("gptbot", "chatgpt-user", "oai-searchbot", "claudebot", "claude-user", "claude-searchbot",
             "perplexitybot", "perplexity-user", "google-extended", "applebot-extended")
COMMERCE_TYPES = {"product", "offer", "aggregateoffer", "organization", "localbusiness", "store"}
TRAVEL_TYPES = {"touristtrip", "trip", "touristattraction", "travelagency", "lodgingbusiness", "hotel", "event",
                "offer", "product", "touristdestination"}
DOCS_TYPES = {"techarticle", "softwareapplication", "webapi", "apireference", "softwaresourcecode", "howto",
              "article", "faqpage"}
PROFILE_TYPES = {"commerce": COMMERCE_TYPES, "travel": TRAVEL_TYPES, "docs": DOCS_TYPES}

WEIGHTS = {
    "robots_allow_agents": 15,
    "llms_txt": 15,
    "structured_data": 15,
    "machine_prices": 15,  # commerce y travel
    "llms_full_or_markdown": 15,  # docs
    "agent_interface": 15,
    "sitemap": 10,
    "page_basics": 15,
}

FIXES = {
    "robots_allow_agents": "Allow AI agents and assistants (GPTBot, ChatGPT-User, ClaudeBot, Claude-User, "
                           "PerplexityBot and others) in robots.txt, or remove the rule that blocks them.",
    "llms_txt": "Publish /llms.txt: a Markdown file that starts with '# Name', says what you sell or document and "
                "links the key pages.",
    "structured_data": "Add schema.org JSON-LD to the page with the types that describe it.",
    "machine_prices": "Add schema.org Offer data with price and priceCurrency for each product, room or tour.",
    "llms_full_or_markdown": "Publish /llms-full.txt with the full docs, or serve each page as Markdown "
                             "(page.md or Accept: text/markdown).",
    "agent_interface": "Expose a way for agents to act: an MCP server listed at /.well-known/mcp.json or an "
                       "OpenAPI description linked from the page.",
    "sitemap": "Publish /sitemap.xml and list it in robots.txt with a Sitemap: line.",
    "page_basics": "Give the page a <title>, a meta description and a lang attribute on <html>.",
}


@dataclass
class Check:
    id: str
    passed: bool
    weight: int
    detail: str
    fix: str | None = None


@dataclass
class ReadyReport:
    url: str
    profile: str
    score: int
    verdict: str
    checks: list[Check] = field(default_factory=list)
    jsonld_types: list[str] = field(default_factory=list)


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lang = ""
        self.title = ""
        self.description = ""
        self.jsonld: list[str] = []
        self.service_desc = ""
        self._in_title = False
        self._in_jsonld = False
        self._buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "html":
            self.lang = a.get("lang", "").strip()
        elif tag == "title":
            self._in_title = True
        elif tag == "meta" and a.get("name", "").lower() == "description":
            self.description = a.get("content", "").strip()
        elif tag == "script" and a.get("type", "").lower().startswith("application/ld+json"):
            self._in_jsonld, self._buffer = True, []
        elif tag == "link" and "service-desc" in a.get("rel", "").lower().split():
            self.service_desc = a.get("href", "")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "script" and self._in_jsonld:
            self.jsonld.append("".join(self._buffer))
            self._in_jsonld = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif self._in_jsonld:
            self._buffer.append(data)


def _walk(node, found: list[dict]) -> None:
    if isinstance(node, list):
        for item in node:
            _walk(item, found)
    elif isinstance(node, dict):
        found.append(node)
        for value in node.values():
            if isinstance(value, (dict, list)):
                _walk(value, found)


def _types(nodes: list[dict]) -> set[str]:
    out: set[str] = set()
    for n in nodes:
        t = n.get("@type")
        for name in t if isinstance(t, list) else [t]:
            if isinstance(name, str):
                out.add(name.split("/")[-1].lower())
    return out


def _has_price(nodes: list[dict]) -> bool:
    for n in nodes:
        t = n.get("@type")
        names = {x.lower() for x in (t if isinstance(t, list) else [t]) if isinstance(x, str)}
        if names & {"offer", "aggregateoffer"}:
            if any(k in n for k in ("price", "lowPrice")) and n.get("priceCurrency"):
                return True
            spec = n.get("priceSpecification")
            for item in spec if isinstance(spec, list) else [spec]:
                if isinstance(item, dict) and "price" in item and item.get("priceCurrency"):
                    return True
    return False


def robots_blocks_agents(text: str) -> list[str]:
    """Agentes de IA (o '*') a los que robots.txt les prohíbe la raíz."""
    groups: list[tuple[list[str], list[str]]] = []
    agents: list[str] = []
    rules: list[str] = []
    last_was_agent = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = (part.strip() for part in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if not last_was_agent and agents:
                groups.append((agents, rules))
                agents, rules = [], []
            agents.append(value.lower())
            last_was_agent = True
        elif key in ("disallow", "allow"):
            rules.append(f"{key}:{value}")
            last_was_agent = False
    if agents:
        groups.append((agents, rules))
    blocked_all = any("*" in ag and "disallow:/" in rules and "allow:/" not in rules for ag, rules in groups)
    blocked: list[str] = []
    for bot in AI_AGENTS:
        specific = [rules for ag, rules in groups if bot in ag]
        if specific:
            if any("disallow:/" in r and "allow:/" not in r for r in specific):
                blocked.append(bot)
        elif blocked_all:
            blocked.append(bot)
    return blocked


async def _get(fetcher: SafeFetcher, url: str):
    try:
        return await fetcher.get(url)
    except FetchBlocked:
        return None


def _ok(result) -> bool:
    return result is not None and result.status_code == 200 and len(result.body) > 0


def _text(result) -> str:
    return result.body.decode("utf-8", "replace") if result is not None else ""


async def evaluate(fetcher: SafeFetcher, url: str, profile: str) -> ReadyReport:
    parts = urlsplit(url)
    origin = f"https://{parts.netloc}"
    page = await _get(fetcher, url)
    if page is None or page.status_code != 200:
        raise ResourceNotFoundError("page unreachable")
    parser = _PageParser()
    try:
        parser.feed(_text(page))
    except Exception:  # noqa: BLE001  HTML roto: se usa lo leído hasta ahí
        pass
    nodes: list[dict] = []
    for block in parser.jsonld:
        try:
            _walk(json.loads(block), nodes)
        except ValueError:
            continue
    types = _types(nodes)

    robots, llms, mcp = await asyncio.gather(
        _get(fetcher, origin + "/robots.txt"),
        _get(fetcher, origin + "/llms.txt"),
        _get(fetcher, origin + "/.well-known/mcp.json"),
    )
    robots_text = _text(robots) if _ok(robots) else ""
    sitemap_in_robots = bool(re.search(r"(?im)^\s*sitemap\s*:\s*\S+", robots_text))
    sitemap = None if sitemap_in_robots else await _get(fetcher, origin + "/sitemap.xml")

    checks: list[Check] = []

    blocked = robots_blocks_agents(robots_text)
    checks.append(Check("robots_allow_agents", not blocked, WEIGHTS["robots_allow_agents"],
                        "No robots.txt rule blocks AI agents." if not blocked
                        else "robots.txt blocks: " + ", ".join(blocked) + "."))

    llms_text = _text(llms).lstrip("﻿").lstrip() if _ok(llms) else ""
    llms_ok = llms_text.startswith("# ") and "<html" not in llms_text[:500].lower()
    checks.append(Check("llms_txt", llms_ok, WEIGHTS["llms_txt"],
                        "/llms.txt found." if llms_ok else "No Markdown /llms.txt found."))

    wanted = PROFILE_TYPES[profile]
    matched = sorted(types & wanted)
    checks.append(Check("structured_data", bool(matched), WEIGHTS["structured_data"],
                        ("JSON-LD types: " + ", ".join(matched) + ".") if matched
                        else ("JSON-LD found, but none of the types this profile needs." if types
                              else "No schema.org JSON-LD on the page.")))

    if profile in ("commerce", "travel"):
        priced = _has_price(nodes)
        checks.append(Check("machine_prices", priced, WEIGHTS["machine_prices"],
                            "Offer with price and currency found." if priced
                            else "No Offer with price and priceCurrency on the page."))
    else:
        full = await _get(fetcher, origin + "/llms-full.txt")
        full_ok = _ok(full) and "<html" not in _text(full)[:500].lower()
        checks.append(Check("llms_full_or_markdown", full_ok, WEIGHTS["llms_full_or_markdown"],
                            "/llms-full.txt found." if full_ok else "No /llms-full.txt found."))

    mcp_ok = False
    if _ok(mcp):
        try:
            mcp_ok = isinstance(json.loads(_text(mcp)), dict)
        except ValueError:
            mcp_ok = False
    api_ok = bool(parser.service_desc)
    agent_ok = mcp_ok or api_ok
    detail = ("MCP manifest at /.well-known/mcp.json." if mcp_ok
              else "OpenAPI description linked from the page." if api_ok
              else "No MCP manifest and no linked OpenAPI description.")
    checks.append(Check("agent_interface", agent_ok, WEIGHTS["agent_interface"], detail))

    sitemap_ok = sitemap_in_robots or (_ok(sitemap) and b"<urlset" in sitemap.body[:2048] or
                                       _ok(sitemap) and b"<sitemapindex" in sitemap.body[:2048])
    checks.append(Check("sitemap", bool(sitemap_ok), WEIGHTS["sitemap"],
                        "Sitemap declared in robots.txt." if sitemap_in_robots
                        else "/sitemap.xml found." if sitemap_ok else "No sitemap found."))

    basics = bool(parser.title.strip() and parser.description and parser.lang)
    missing = [name for name, val in (("title", parser.title.strip()), ("meta description", parser.description),
                                      ("lang", parser.lang)) if not val]
    checks.append(Check("page_basics", basics, WEIGHTS["page_basics"],
                        "Title, meta description and lang present." if basics else "Missing: " + ", ".join(missing) + "."))

    for c in checks:
        if not c.passed:
            c.fix = FIXES[c.id]
    score = sum(c.weight for c in checks if c.passed)
    verdict = "READY" if score >= 75 else "PARTIAL" if score >= 45 else "NOT_READY"
    return ReadyReport(url=url, profile=profile, score=score, verdict=verdict, checks=checks,
                       jsonld_types=sorted(types)[:30])


def normalize_url(raw: str) -> str:
    url = raw.strip()
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    if not parts.path:
        url = urljoin(url, "/")
    return url

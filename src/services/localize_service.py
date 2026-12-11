"""Traducción comercial con control de integridad (specs/21-localize.spec.md)."""

from __future__ import annotations

import re
from collections import Counter

import httpx

from src.errors import UpstreamUnavailableError
from src.schemas.localize import LocalizedItem, LocalizeRequest
from src.services.gemini_client import generate_json

LOCALIZE_TIMEOUT_SECONDS = 5.0
DEFAULT_LOCALE = {"en": "en-US", "es": "es-419", "pt": "pt-BR", "zh": "zh-CN"}

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_URL = re.compile(r"https?://[^\s<>\"')\]]+")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CURRENCY = re.compile(r"\b(USD|EUR|BRL|ARS|MXN|COP|CLP|PEN|UYU|PYG|BOB|CNY|RMB|INR|GBP|JPY|CAD|AUD|USDC)\b")

SYSTEM_INSTRUCTION = (
    "You translate short commercial texts for AI agents that sell products and travel. Translate each item's "
    "'text' into the language and locale given in 'target' and 'locale', in the given 'tone'. Rules: keep every "
    "number, price, date digit, currency code, URL, email address and every glossary term exactly as written, "
    "character by character; do not convert currencies or units; do not add or remove information; keep line "
    "breaks. For Spanish use neutral wording with 'tú' unless the locale is es-AR, and avoid regional slang. "
    "Answer only with JSON: {\"items\": [{\"id\": \"<same id>\", \"text\": \"<translation>\"}]} with every id once."
)


def _tokens(pattern: re.Pattern[str], text: str) -> Counter[str]:
    return Counter(match.rstrip(".,;:!?") for match in pattern.findall(text))


def check_integrity(source: str, translated: str, glossary: list[str]) -> list[str]:
    """Códigos de la spec 21, sección 3: lo que cambió entre el original y la traducción."""
    if not translated.strip():
        return ["empty"]
    issues: list[str] = []
    if _tokens(_NUMBER, source) != _tokens(_NUMBER, translated):
        issues.append("number_changed")
    if _tokens(_CURRENCY, source) != _tokens(_CURRENCY, translated):
        issues.append("currency_changed")
    if _tokens(_URL, source) != _tokens(_URL, translated):
        issues.append("url_changed")
    if _tokens(_EMAIL, source) != _tokens(_EMAIL, translated):
        issues.append("email_changed")
    if any(term in source and term not in translated for term in glossary):
        issues.append("glossary_term_missing")
    return issues


async def localize(
    client: httpx.AsyncClient, *, base_url: str, model: str, api_key: str, max_timeout: float,
    payload: LocalizeRequest,
) -> tuple[str, list[LocalizedItem]]:
    locale = payload.locale or DEFAULT_LOCALE[payload.target]
    result = await generate_json(
        client, base_url=base_url, model=model, api_key=api_key, max_timeout=max_timeout,
        system_instruction=SYSTEM_INSTRUCTION, timeout_cap=LOCALIZE_TIMEOUT_SECONDS,
        payload={
            "target": payload.target, "locale": locale, "source": payload.source, "tone": payload.tone,
            "glossary": payload.glossary,
            "items": [{"id": item.id, "kind": item.kind, "text": item.text} for item in payload.items],
        },
    )
    raw = result.get("items")
    if not isinstance(raw, list):
        raise UpstreamUnavailableError("Gemini: respuesta sin items")
    translations: dict[str, str] = {}
    for entry in raw:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str) and isinstance(entry.get("text"), str):
            translations.setdefault(entry["id"], entry["text"])
    if set(translations) != {item.id for item in payload.items}:
        raise UpstreamUnavailableError("Gemini: faltan o sobran items")
    items = []
    for item in payload.items:
        text = translations[item.id].strip()
        issues = check_integrity(item.text, text, payload.glossary)
        items.append(LocalizedItem(id=item.id, text=text, integrity_ok=not issues, issues=issues))  # type: ignore[arg-type]
    return locale, items

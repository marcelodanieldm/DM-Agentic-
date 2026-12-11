"""Contratos de /v1/localize (specs/21-localize.spec.md)."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.schemas.gateway import BillingInfo

Language = Literal["en", "es", "pt", "zh"]
Locale = Literal["en-US", "en-GB", "es-419", "es-AR", "es-MX", "es-CO", "es-ES", "pt-BR", "pt-PT", "zh-CN", "zh-TW"]
Issue = Literal["number_changed", "currency_changed", "url_changed", "email_changed", "glossary_term_missing",
                "empty"]
MAX_ITEMS = 20
MAX_TOTAL_CHARS = 3000


class LocalizeItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$", description="Your id for this text.")
    text: str = Field(min_length=1, max_length=2000, description="Text to translate.")
    kind: Literal["title", "description", "message", "other"] = Field(default="other",
                                                                      description="What the text is.")


class LocalizeRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{
            "target": "es", "locale": "es-419",
            "items": [{"id": "sku-1", "kind": "title", "text": "Iguazu Falls day tour - 89 USD per person"}],
            "glossary": ["Iguazu"],
        }]},
    )

    items: list[LocalizeItem] = Field(min_length=1, max_length=MAX_ITEMS,
                                      description=f"Up to {MAX_ITEMS} texts, {MAX_TOTAL_CHARS} characters in total.")
    target: Language = Field(description="Target language: en, es, pt or zh.")
    locale: Locale | None = Field(default=None, description="Regional variant, for example es-MX or pt-BR. Optional.")
    source: Language | None = Field(default=None, description="Source language. Optional; detected if missing.")
    glossary: list[str] = Field(default_factory=list, max_length=50,
                                description="Terms to keep exactly as written, such as brand names.")
    tone: Literal["neutral", "formal", "friendly"] = Field(default="neutral", description="Tone of the translation.")

    @model_validator(mode="after")
    def _limits(self) -> LocalizeRequest:
        if sum(len(item.text) for item in self.items) > MAX_TOTAL_CHARS:
            raise ValueError(f"items may have at most {MAX_TOTAL_CHARS} characters in total")
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("item ids must be unique")
        if self.locale is not None and not self.locale.startswith(self.target):
            raise ValueError("locale must match the target language")
        if any(not term.strip() or len(term) > 80 for term in self.glossary):
            raise ValueError("glossary terms must have 1 to 80 characters")
        return self


class LocalizedItem(BaseModel):
    id: str
    text: str
    integrity_ok: bool
    issues: list[Issue]


class LocalizeResponse(BaseModel):
    target: Language
    locale: str
    items: list[LocalizedItem]
    all_ok: bool
    billing: BillingInfo
    request_id: str
    translated_at: dt.datetime

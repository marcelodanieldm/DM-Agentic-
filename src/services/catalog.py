"""Catálogo legible por agentes: CSV o productos → schema.org, llms.txt y feed (specs/23-agent-commerce.spec.md)."""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from src.schemas.commerce import MAX_PRODUCTS, CatalogProduct, CatalogRequest, ProductIssue, SkippedRow

_ALIASES = {
    "id": ("id", "sku", "codigo", "code", "codigo sku", "product id"),
    "slug": ("slug", "identificador de url", "handle", "url handle"),
    "name": ("name", "nombre", "nome", "titulo", "title", "producto", "produto", "product"),
    "description": ("description", "descripcion", "descricao", "short description", "body"),
    "price": ("price", "precio", "preco", "valor", "regular price", "precio promocional"),
    "currency": ("currency", "moneda", "moeda"),
    "url": ("url", "link", "enlace", "product url", "permalink"),
    "image": ("image", "imagen", "imagem", "images", "imagenes", "url de imagen", "foto", "image src"),
    "category": ("category", "categoria", "categorias", "categories", "tipo"),
    "stock": ("stock", "estoque", "inventario", "existencias", "quantity"),
    "buy_url": ("buy_url", "link de pago", "payment link", "payment_link", "link de pagamento", "checkout"),
}


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().strip()
    return re.sub(r"\s+", " ", text)


def parse_price(raw: str) -> float | None:
    """Acepta 1.234,56 · 1,234.56 · $ 5900 · R$ 10,00."""
    text = re.sub(r"[^\d.,]", "", raw or "")
    if not text:
        return None
    if "," in text and "." in text:
        decimal = "," if text.rfind(",") > text.rfind(".") else "."
        text = text.replace("." if decimal == "," else ",", "").replace(decimal, ".")
    elif "," in text:
        head, _, tail = text.rpartition(",")
        text = f"{head.replace(',', '')}.{tail}" if len(tail) in (1, 2) else text.replace(",", "")
    elif text.count(".") > 1 or (len(text.rpartition(".")[2]) == 3 and "." in text):
        text = text.replace(".", "")
    try:
        return float(text)
    except ValueError:
        return None


def parse_csv(raw: str, base_url: str, url_pattern: str) -> tuple[list[CatalogProduct], list[SkippedRow]]:
    sample = raw[:5000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(raw), dialect)
    rows = list(reader)
    if not rows:
        return [], [SkippedRow(row=0, reason="empty_csv")]
    header = [_norm(h) for h in rows[0]]
    column: dict[str, int] = {}
    for field, names in _ALIASES.items():
        for i, h in enumerate(header):
            if h in names and field not in column:
                column[field] = i
    if "name" not in column or "price" not in column:
        return [], [SkippedRow(row=1, reason="missing_name_or_price_column")]

    def cell(row: list[str], field: str) -> str:
        i = column.get(field)
        return row[i].strip() if i is not None and i < len(row) else ""

    products: list[CatalogProduct] = []
    skipped: list[SkippedRow] = []
    seen: set[str] = set()
    for n, row in enumerate(rows[1:], start=2):
        if not any(c.strip() for c in row):
            continue
        name = cell(row, "name")
        if not name:  # Tiendanube repite filas de variantes sin nombre
            skipped.append(SkippedRow(row=n, reason="variant_or_no_name"))
            continue
        price = parse_price(cell(row, "price"))
        if price is None:
            skipped.append(SkippedRow(row=n, reason="invalid_price"))
            continue
        slug = cell(row, "slug")
        pid = cell(row, "id") or slug or f"row-{n}"
        if pid in seen:
            skipped.append(SkippedRow(row=n, reason="duplicate_id"))
            continue
        url = cell(row, "url") or (url_pattern.format(base_url=base_url.rstrip("/"), slug=slug) if slug else "")
        image = cell(row, "image").split(",")[0].strip()
        stock = cell(row, "stock")
        availability = "in_stock"
        if stock and re.fullmatch(r"-?\d+", stock) and int(stock) <= 0:
            availability = "out_of_stock"
        description = re.sub(r"<[^>]+>", " ", cell(row, "description"))
        description = re.sub(r"\s+", " ", description).strip()[:2000] or None
        currency = cell(row, "currency").upper() or None
        try:
            product = CatalogProduct(
                id=pid[:64], name=name[:200], description=description, price=price,
                currency=currency if currency and re.fullmatch(r"[A-Z]{3}", currency) else None,
                url=url if url.startswith("https://") else None,
                image=image if image.startswith("https://") else None, availability=availability,
                category=(cell(row, "category").split(",")[0].strip()[:80] or None),
                buy_url=cell(row, "buy_url") if cell(row, "buy_url").startswith("https://") else None,
            )
        except ValidationError:
            skipped.append(SkippedRow(row=n, reason="invalid_row"))
            continue
        seen.add(pid)
        products.append(product)
        if len(products) >= MAX_PRODUCTS:
            break
    return products, skipped


def product_issues(products: list[CatalogProduct]) -> list[ProductIssue]:
    out = []
    for p in products:
        issues = []
        if not p.description:
            issues.append("missing_description")
        if not p.image:
            issues.append("missing_image")
        if not p.url:
            issues.append("missing_url")
        if p.price == 0:
            issues.append("price_zero")
        if p.availability == "out_of_stock":
            issues.append("out_of_stock")
        if issues:
            out.append(ProductIssue(id=p.id, issues=issues))  # type: ignore[arg-type]
    return out


_SCHEMA_AVAIL = {"in_stock": "https://schema.org/InStock", "out_of_stock": "https://schema.org/OutOfStock",
                 "preorder": "https://schema.org/PreOrder"}


def build_jsonld(req: CatalogRequest, products: list[CatalogProduct]) -> dict[str, Any]:
    items = []
    for i, p in enumerate(products, start=1):
        item: dict[str, Any] = {"@type": "Product", "sku": p.id, "name": p.name,
                                "offers": {"@type": "Offer", "price": f"{p.price:.2f}",
                                           "priceCurrency": p.currency or req.currency,
                                           "availability": _SCHEMA_AVAIL[p.availability]}}
        if p.description:
            item["description"] = p.description
        if p.image:
            item["image"] = p.image
        if p.url:
            item["url"] = p.url
            item["offers"]["url"] = p.buy_url or p.url
        if p.category:
            item["category"] = p.category
        items.append({"@type": "ListItem", "position": i, "item": item})
    return {"@context": "https://schema.org", "@type": "ItemList", "name": req.store_name, "url": req.base_url,
            "numberOfItems": len(items), "itemListElement": items}


def build_feed(req: CatalogRequest, products: list[CatalogProduct], generated_at: datetime) -> dict[str, Any]:
    return {"store": req.store_name, "url": req.base_url, "currency": req.currency, "language": req.language,
            "contact": req.contact, "generated_at": generated_at.isoformat(),
            "products": [p.model_dump(exclude_none=True) | {"currency": p.currency or req.currency}
                         for p in products]}


_LLMS = {
    "en": ("Online store. Products, prices and availability below. To buy, open the product page or the buy link.",
           "Products", "Orders and questions"),
    "es": ("Tienda online. Abajo están los productos, precios y disponibilidad. Para comprar, abre la página del "
           "producto o el link de compra.", "Productos", "Pedidos y consultas"),
    "pt": ("Loja online. Abaixo estão os produtos, preços e disponibilidade. Para comprar, abra a página do produto "
           "ou o link de compra.", "Produtos", "Pedidos e dúvidas"),
}


def build_llms_txt(req: CatalogRequest, products: list[CatalogProduct], feed_url: str | None) -> str:
    intro, heading, contact = _LLMS[req.language]
    lines = [f"# {req.store_name}", "", f"> {intro}", "", f"Website: {req.base_url}"]
    if feed_url:
        lines.append(f"Machine-readable catalog (JSON): {feed_url}")
    if req.contact:
        lines.append(f"{contact}: {req.contact}")
    lines += ["", f"## {heading}", ""]
    for p in products[:200]:
        price = f"{p.price:,.2f} {p.currency or req.currency}"
        link = p.buy_url or p.url
        status = "" if p.availability == "in_stock" else f" ({p.availability.replace('_', ' ')})"
        entry = f"- [{p.name}]({link}): {price}{status}" if link else f"- {p.name}: {price}{status}"
        if p.description:
            entry += f". {p.description[:160]}"
        lines.append(entry)
    if len(products) > 200:
        lines.append(f"- … {len(products) - 200} more in the JSON catalog.")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------------------------------- store

_SCHEMA = """
CREATE TABLE IF NOT EXISTS store_catalogs (
    slug TEXT PRIMARY KEY,
    key_hash TEXT NOT NULL,
    store_name TEXT NOT NULL,
    feed TEXT NOT NULL,
    llms_txt TEXT NOT NULL,
    jsonld TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""


class CatalogStore:
    def __init__(self, path: str) -> None:
        self.path = path
        with self._db() as db:
            db.execute(_SCHEMA)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=5.0)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def owner(self, slug: str) -> str | None:
        with self._db() as db:
            row = db.execute("SELECT key_hash FROM store_catalogs WHERE slug = ?", (slug,)).fetchone()
        return row[0] if row else None

    def save(self, slug: str, key_hash: str, store_name: str, feed: dict, llms_txt: str, jsonld: dict) -> None:
        with self._db() as db:
            db.execute(
                "INSERT INTO store_catalogs (slug, key_hash, store_name, feed, llms_txt, jsonld, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(slug) DO UPDATE SET store_name = excluded.store_name, "
                "feed = excluded.feed, llms_txt = excluded.llms_txt, jsonld = excluded.jsonld, "
                "updated_at = excluded.updated_at WHERE store_catalogs.key_hash = excluded.key_hash",
                (slug, key_hash, store_name, json.dumps(feed, ensure_ascii=False), llms_txt,
                 json.dumps(jsonld, ensure_ascii=False), datetime.now(timezone.utc).isoformat()))

    def get(self, slug: str) -> sqlite3.Row | None:
        with self._db() as db:
            return db.execute("SELECT * FROM store_catalogs WHERE slug = ?", (slug,)).fetchone()


def search(feed: dict[str, Any], q: str, limit: int) -> list[dict[str, Any]]:
    words = [w for w in _norm(q).split() if len(w) > 1]
    scored = []
    for p in feed["products"]:
        name, text = _norm(p.get("name", "")), _norm(" ".join(str(p.get(k, "")) for k in ("description", "category")))
        score = sum(3 if w in name else 1 if w in text else 0 for w in words) if words else 1
        if score and (not words or all(w in name or w in text for w in words)):
            scored.append((score, p))
    scored.sort(key=lambda sp: (-sp[0], sp[1].get("availability") != "in_stock", sp[1].get("price", 0)))
    return [p for _, p in scored[:limit]]

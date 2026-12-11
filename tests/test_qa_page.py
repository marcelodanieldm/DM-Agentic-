"""Pruebas de la página de venta del QA de agentes (specs/14-qa-service-page.spec.md)."""

from __future__ import annotations

import httpx
import pytest

from src.config import Settings
from src.qa_page import render_qa_page


async def test_ac01_english_and_spanish_pages(client: httpx.AsyncClient) -> None:
    en = await client.get("/qa")
    es = await client.get("/qa/es")
    assert en.status_code == 200 and es.status_code == 200
    assert en.headers["content-type"].startswith("text/html")
    assert '<html lang="en">' in en.text and '<html lang="es">' in es.text
    for amount in ("1,500", "4,000", "400"):
        assert amount in en.text
    for amount in ("1.500", "4.000", "400"):
        assert amount in es.text
    assert 'href="/qa/es"' in en.text and 'href="/qa"' in es.text
    assert "written authorization" in en.text and "autorización por escrito" in es.text


@pytest.mark.parametrize("url", ["https://cal.com/dmglobal/qa", "mailto:qa@dmglobal.tech"])
def test_ac02_contact_button_with_url(url: str) -> None:
    page = render_qa_page("en", url)
    assert f'href="{url}"' in page
    assert "Book a QA review" in page


@pytest.mark.parametrize("url", ["", "javascript:alert(1)", "http://insecure.example"])
def test_ac02_no_contact_button_without_valid_url(url: str) -> None:
    page = render_qa_page("es", url)
    assert "Pedir una revisión" not in page
    assert "javascript:" not in page
    assert "dmglobal.tech" in page


def test_ac02_setting_defaults_to_empty() -> None:
    assert Settings(_env_file=None).qa_contact_url == ""


async def test_ac03_not_in_openapi_and_linked_from_landing(client: httpx.AsyncClient) -> None:
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert "/qa" not in paths and "/qa/es" not in paths
    landing = await client.get("/", headers={"Accept": "text/html"})
    assert 'href="/qa"' in landing.text

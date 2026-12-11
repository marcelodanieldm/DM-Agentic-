"""Pruebas de la página de venta del QA de agentes (specs/14-qa-service-page.spec.md)."""

from __future__ import annotations

import httpx
import pytest

from src.config import Settings
from src.qa_page import render_qa_page


async def test_ac01_english_and_spanish_pages(client: httpx.AsyncClient) -> None:
    en = await client.get("/qa")
    es = await client.get("/qa/es")
    pt = await client.get("/qa/pt")
    assert en.status_code == 200 and es.status_code == 200 and pt.status_code == 200
    assert '<html lang="pt-BR">' in pt.text and "1.500" in pt.text and "autorização por escrito" in pt.text
    assert en.headers["content-type"].startswith("text/html")
    assert '<html lang="en">' in en.text and '<html lang="es">' in es.text
    for amount in ("1,500", "4,000", "400"):
        assert amount in en.text
    for amount in ("1.500", "4.000", "400"):
        assert amount in es.text
    assert 'href="/qa/es"' in en.text and 'href="/qa/pt"' in en.text and 'href="/qa"' in es.text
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


async def test_ac02_each_language_links_its_own_form(client: httpx.AsyncClient) -> None:
    settings = Settings(_env_file=None)
    for path, url in (("/qa", settings.qa_contact_url_en), ("/qa/es", settings.qa_contact_url_es),
                      ("/qa/pt", settings.qa_contact_url_pt)):
        assert url.startswith("https://form.jotform.com/")
        assert f'href="{url}"' in (await client.get(path)).text
    assert len({settings.qa_contact_url_en, settings.qa_contact_url_es, settings.qa_contact_url_pt}) == 3


async def test_ac03_not_in_openapi_and_linked_from_landing(client: httpx.AsyncClient) -> None:
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert not {"/qa", "/qa/es", "/qa/pt"} & set(paths)
    landing = await client.get("/", headers={"Accept": "text/html"})
    assert 'href="/qa"' in landing.text


async def test_ac04_sample_reports(client: httpx.AsyncClient) -> None:
    en = await client.get("/qa/sample")
    es = await client.get("/qa/es/sample")
    assert en.status_code == 200 and es.status_code == 200
    assert "Agent QA report" in en.text and '<html lang="es">' in es.text
    assert "Sample sales agent" in en.text and "Agente de ventas de muestra" in es.text
    for path, link in (("/qa", "/qa/sample"), ("/qa/es", "/qa/es/sample"), ("/qa/pt", "/qa/sample")):
        assert f'href="{link}"' in (await client.get(path)).text

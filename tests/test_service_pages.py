"""Pruebas de /ready y /staff (specs/17-service-pages.spec.md)."""

from __future__ import annotations

import httpx
import pytest

from src.config import Settings
from src.service_pages import render

PAGES = {
    "/ready": ("en", ["450", "700", "900", "29"]),
    "/ready/es": ("es", ["450", "700", "900", "29"]),
    "/ready/pt": ("pt-BR", ["450", "700", "900", "29"]),
    "/staff": ("en", ["99", "249"]),
    "/staff/es": ("es", ["99", "249"]),
    "/staff/pt": ("pt-BR", ["99", "249"]),
    "/kya": ("en", ["0.08", "49", "450"]),
    "/kya/es": ("es", ["0,08", "49", "450"]),
    "/kya/pt": ("pt-BR", ["0,08", "49", "450"]),
    "/travel": ("en", ["0.03", "600", "49"]),
    "/travel/es": ("es", ["0,03", "600", "49"]),
    "/travel/pt": ("pt-BR", ["0,03", "600", "49"]),
    "/publishers": ("en", ["0", "350", "19"]),
    "/publishers/es": ("es", ["0", "350", "19"]),
    "/publishers/pt": ("pt-BR", ["0", "350", "19"]),
    "/localize": ("en", ["0.03", "150", "29"]),
    "/localize/es": ("es", ["0,03", "150", "29"]),
    "/localize/pt": ("pt-BR", ["0,03", "150", "29"]),
    "/spend": ("en", ["0.01", "49", "600"]),
    "/spend/es": ("es", ["0,01", "49", "600"]),
    "/spend/pt": ("pt-BR", ["0,01", "49", "600"]),
    "/commerce": ("en", ["450", "650", "900", "39"]),
    "/commerce/es": ("es", ["450", "650", "900", "39"]),
    "/commerce/pt": ("pt-BR", ["450", "650", "900", "39"]),
    "/quality": ("en", ["29", "79"]),
    "/quality/es": ("es", ["29", "79"]),
    "/quality/pt": ("pt-BR", ["29", "79"]),
}


@pytest.mark.parametrize("path", list(PAGES))
async def test_ac01_pages_in_three_languages(client: httpx.AsyncClient, path: str) -> None:
    lang, prices = PAGES[path]
    response = await client.get(path)
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/html")
    assert f'<html lang="{lang}">' in response.text
    for price in prices:
        assert f'<p class="amount">{price} ' in response.text
    base = path.split("/")[1]
    others = {f"/{base}", f"/{base}/es", f"/{base}/pt"} - {path}
    for other in others:
        assert f'href="{other}"' in response.text


async def test_ac02_each_language_links_its_form(client: httpx.AsyncClient) -> None:
    settings = Settings(_env_file=None)
    for suffix, lang in (("", "en"), ("/es", "es"), ("/pt", "pt")):
        url = getattr(settings, f"proposal_contact_url_{lang}")
        assert url.startswith("https://form.jotform.com/")
        for page in ("ready", "staff", "kya", "travel", "publishers", "localize", "spend", "commerce", "quality"):
            assert f'href="{url}"' in (await client.get(f"/{page}{suffix}")).text


@pytest.mark.parametrize("url", ["", "javascript:alert(1)"])
def test_ac02_no_button_without_valid_url(url: str) -> None:
    page = render("ready", "es", url)
    assert "Pedir el diagnóstico gratis" not in page and "javascript:" not in page


async def test_ac03_roles_schema_and_landing(client: httpx.AsyncClient) -> None:
    staff = (await client.get("/staff/es")).text
    for role in ("Recepcionista", "Gerente de ingresos", "Vendedor de excursiones", "Coordinador de salidas",
                 "Anfitrión", "Planificador de cocina", "Coordinador de traslados", "Gestor de reputación"):
        assert role in staff
    paths = set((await client.get("/openapi.json")).json()["paths"])
    assert not paths & set(PAGES)
    landing = (await client.get("/", headers={"Accept": "text/html"})).text
    for page in ("ready", "staff", "kya", "travel", "publishers", "localize", "spend", "commerce", "quality"):
        assert f'href="/{page}"' in landing

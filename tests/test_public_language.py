"""Pruebas del idioma de la capa pública (specs/06-public-language.spec.md)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest

from src.gateway import _MESSAGES

REPO_ROOT = Path(__file__).resolve().parent.parent
SPANISH_CHARS = re.compile(r"[áéíóúñÁÉÍÓÚÑ¿¡]")
CJK = re.compile(r"[一-鿿]")


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in _strings(item)]
    if isinstance(value, list):
        return [text for item in value for text in _strings(item)]
    return []


def test_l01_error_messages_are_english() -> None:
    for error, message in _MESSAGES.items():
        assert not SPANISH_CHARS.search(message), error


@pytest.mark.parametrize(
    "body",
    [
        "{no json",
        json.dumps([{"jsonrpc": "2.0", "id": 1, "method": "ping"}]),
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "nope"}),
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "unknown"}}),
    ],
)
async def test_l01_jsonrpc_errors_are_english(client: httpx.AsyncClient, body: str) -> None:
    response = await client.post(
        "/mcp",
        content=body,
        headers={"Content-Type": "application/json", "MCP-Protocol-Version": "2025-06-18"},
    )

    message = response.json()["error"]["message"]
    assert not SPANISH_CHARS.search(message), message


async def test_l01_payment_required_message_is_english(client: httpx.AsyncClient) -> None:
    response = await client.get("/v1/oracle-latam")

    assert response.status_code == 402
    assert response.json()["message"] == "Pay in USDC with x402 (PAYMENT-SIGNATURE header), or use X-API-Key."


async def test_l02_tool_and_server_descriptions_are_english(client: httpx.AsyncClient) -> None:
    manifest = (await client.get("/mcp/tools")).json()["tools"]
    listed = (
        await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={"MCP-Protocol-Version": "2025-06-18"},
        )
    ).json()["result"]["tools"]
    card = (await client.get("/.well-known/mcp.json")).json()

    texts = [tool["description"] for tool in manifest + listed] + [card["description"]]
    texts += [tool["description"] for tool in card["tools"]]
    for text in texts:
        assert not SPANISH_CHARS.search(text), text


async def test_l03_openapi_is_english_outside_sample_data(client: httpx.AsyncClient) -> None:
    schema = (await client.get("/openapi.json")).json()
    allowed_paths = {"/v1/tourism/china-adapt", "/v1/travel-bridge"}
    paths = {path: item for path, item in schema["paths"].items() if path not in allowed_paths}

    offenders = [text for text in _strings({**schema, "paths": paths}) if SPANISH_CHARS.search(text)]
    offenders = [text for text in offenders if not CJK.search(text)]
    assert offenders == []


async def test_l04_llms_txt_is_english(client: httpx.AsyncClient) -> None:
    text = (await client.get("/llms.txt")).text

    assert not SPANISH_CHARS.search(text.replace("dólar cripto", ""))
    for fragment in ('"output_language"', '"destination"', "localized_title", "settlement_note"):
        assert fragment in text, fragment


def test_l04_llms_txt_file_matches_route_contract() -> None:
    text = (REPO_ROOT / "llms.txt").read_text(encoding="utf-8")

    for legacy in ('"destino"', '"idioma_salida"', "nota_liquidacion", "Gratis"):
        assert legacy not in text, legacy


async def test_l06_health_reports_new_version(client: httpx.AsyncClient) -> None:
    assert (await client.get("/health")).json() == {"status": "ok", "version": "1.19.0"}

"""Llamada a Gemini que devuelve un objeto JSON. La comparten los módulos que usan un LLM."""

from __future__ import annotations

import json
from typing import Any

import httpx

from src.errors import UpstreamUnavailableError

GEMINI_TIMEOUT_SECONDS = 3.5


def _candidate_text(payload: Any) -> str:
    candidates = payload.get("candidates") if isinstance(payload, dict) else None
    candidate = candidates[0] if isinstance(candidates, list) and candidates else None
    content = candidate.get("content") if isinstance(candidate, dict) else None
    parts = content.get("parts") if isinstance(content, dict) else None
    part = parts[0] if isinstance(parts, list) and parts else None
    text = part.get("text") if isinstance(part, dict) else None
    if not isinstance(text, str):
        raise UpstreamUnavailableError("Gemini: respuesta sin texto")
    return text


def _strip_code_fence(text: str) -> str:
    text = text.strip()
    if not text.startswith("```"):
        return text
    _, _, body = text.partition("\n")
    return body.strip().removesuffix("```").strip()


async def generate_json(
    client: httpx.AsyncClient,
    *,
    base_url: str,
    model: str,
    api_key: str,
    max_timeout: float,
    system_instruction: str,
    payload: dict[str, Any],
    timeout_cap: float = GEMINI_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Un único intento. Cualquier fallo o forma inesperada es UpstreamUnavailableError (503 sin cobro)."""
    if not api_key:
        raise UpstreamUnavailableError("Gemini: GEMINI_API_KEY sin configurar")

    url = f"{base_url.rstrip('/')}/v1beta/models/{model}:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": json.dumps(payload, ensure_ascii=False)}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    try:
        response = await client.post(
            url,
            headers={"x-goog-api-key": api_key},
            json=body,
            timeout=min(timeout_cap, max_timeout),
        )
    except httpx.HTTPError as exc:
        # Solo el tipo: el mensaje de la excepción podría contener datos de la petición.
        raise UpstreamUnavailableError(f"Gemini: {type(exc).__name__}") from None
    if response.status_code != 200:
        raise UpstreamUnavailableError(f"Gemini: HTTP {response.status_code}")
    try:
        text = _candidate_text(response.json())
        result = json.loads(_strip_code_fence(text))
    except ValueError as exc:
        raise UpstreamUnavailableError("Gemini: respuesta no JSON") from exc
    if not isinstance(result, dict):
        raise UpstreamUnavailableError("Gemini: la respuesta no es un objeto JSON")
    return result

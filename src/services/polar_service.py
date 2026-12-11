"""Validación de license keys de Polar (specs/08-polar-license-keys.spec.md)."""

from __future__ import annotations

import re
from dataclasses import dataclass

import httpx

from src.errors import UpstreamUnavailableError

VALIDATE_PATH = "/v1/customer-portal/license-keys/validate"
KEY_SHAPE = re.compile(r"[A-Za-z0-9_-]{16,128}")
FALLBACK_CLIENT = "Polar_Customer"
MAX_CLIENT_LENGTH = 254


@dataclass(frozen=True)
class PolarGrant:
    client: str


def looks_like_license_key(key: str) -> bool:
    return KEY_SHAPE.fullmatch(key) is not None


async def validate_license_key(
    client: httpx.AsyncClient,
    *,
    base_url: str,
    organization_id: str,
    benefit_id: str,
    key: str,
    timeout: float,
) -> PolarGrant | None:
    """None si Polar no reconoce la clave para este beneficio. UpstreamUnavailableError si Polar no responde."""
    try:
        response = await client.post(
            base_url.rstrip("/") + VALIDATE_PATH,
            json={"key": key, "organization_id": organization_id, "benefit_id": benefit_id},
            timeout=timeout,
        )
    except httpx.HTTPError as exc:
        # Solo el tipo: el mensaje podría incluir la clave.
        raise UpstreamUnavailableError(f"Polar: {type(exc).__name__}") from None

    status = response.status_code
    if 400 <= status < 500 and status != 429:
        # 404: clave inexistente, revocada, deshabilitada o vencida; 422 y otros 4xx: no es una clave válida.
        return None
    if status != 200:
        raise UpstreamUnavailableError(f"Polar: HTTP {response.status_code}")
    try:
        data = response.json()
    except ValueError:
        raise UpstreamUnavailableError("Polar: respuesta no JSON") from None
    if not isinstance(data, dict):
        raise UpstreamUnavailableError("Polar: respuesta con forma inesperada")

    if (
        data.get("status") != "granted"
        or data.get("benefit_id") != benefit_id
        or data.get("organization_id") != organization_id
    ):
        return None

    customer = data.get("customer")
    email = customer.get("email") if isinstance(customer, dict) else None
    client_label = email.strip()[:MAX_CLIENT_LENGTH] if isinstance(email, str) and email.strip() else FALLBACK_CLIENT
    return PolarGrant(client=client_label)

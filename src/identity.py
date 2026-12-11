"""Identidad ERC-8004: registration file y logo (specs/09-erc8004-identity.spec.md)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from src.config import Settings
from src.schemas.identity import AgentRegistration, AgentRegistrationFile, AgentService

AGENT_NAME = "DM Agentic Hub"
REGISTRATION_PATH = "/.well-known/agent-registration.json"
LOGO_PATH = "/logo.svg"
MCP_PROTOCOL_VERSION = "2025-06-18"

router = APIRouter()


def _description() -> str:
    from src.gateway import PRICING
    from src.landing import SERVICE_COPY

    parts: list[str] = []
    for path, price in PRICING.items():
        name = SERVICE_COPY.get(path, (path, "", ""))[0]
        if price.is_free:
            parts.append(f"{name} ({path}, free)")
        else:
            unit = "credit" if price.credits == 1 else "credits"
            parts.append(f"{name} ({path}, {price.usdc:f} USDC or {price.credits} {unit} per call)")
    return (
        "Pay-per-call data services for AI agents by DM Global: "
        + "; ".join(parts)
        + ". Pay with x402 in USDC on Base or Solana, or with prepaid credits (X-API-Key). "
        "Charged only on HTTP 200. Also available as an MCP server."
    )


def build_registration(settings: Settings) -> AgentRegistrationFile:
    base = settings.public_base_url.rstrip("/")
    registrations: list[AgentRegistration] = []
    if settings.erc8004_agent_id is not None:
        registrations.append(
            AgentRegistration(
                agent_id=settings.erc8004_agent_id,
                agent_registry=f"eip155:{settings.erc8004_chain_id}:{settings.erc8004_identity_registry}",
            )
        )
    return AgentRegistrationFile(
        name=AGENT_NAME,
        description=_description(),
        image=f"{base}{LOGO_PATH}",
        services=[
            AgentService(name="web", endpoint=f"{base}/"),
            AgentService(name="MCP", endpoint=f"{base}/mcp", version=MCP_PROTOCOL_VERSION),
        ],
        x402_support=True,
        registrations=registrations,
        supported_trust=["reputation"],
    )


@router.get(REGISTRATION_PATH, include_in_schema=False)
async def agent_registration(request: Request) -> JSONResponse:
    registration = build_registration(request.app.state.settings)
    return JSONResponse(registration.model_dump(mode="json", by_alias=True, exclude_none=True))


@router.get(LOGO_PATH, include_in_schema=False)
async def logo() -> Response:
    from src.landing import _logo

    return Response(content=_logo(), media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})

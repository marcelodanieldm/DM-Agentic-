"""Registration file de ERC-8004 (specs/09-erc8004-identity.spec.md)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

REGISTRATION_TYPE = "https://eips.ethereum.org/EIPS/eip-8004#registration-v1"


class AgentService(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    endpoint: str
    version: str | None = None


class AgentRegistration(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    agent_id: int = Field(alias="agentId")
    agent_registry: str = Field(alias="agentRegistry")


class AgentRegistrationFile(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    type: Literal["https://eips.ethereum.org/EIPS/eip-8004#registration-v1"] = REGISTRATION_TYPE
    name: str
    description: str
    image: str
    services: list[AgentService]
    x402_support: bool = Field(alias="x402Support")
    active: bool = True
    registrations: list[AgentRegistration]
    supported_trust: list[str] = Field(alias="supportedTrust")

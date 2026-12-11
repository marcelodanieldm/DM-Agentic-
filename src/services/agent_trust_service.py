"""Puntaje de confianza de agentes ERC-8004 (specs/10-agent-trust.spec.md, sección 4)."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx
from eth_abi import decode, encode
from eth_utils import function_signature_to_4byte_selector, to_checksum_address

from src.errors import ResourceNotFoundError, UpstreamUnavailableError
from src.services.safe_fetch import FetchBlocked, SafeFetcher, https_host

IDENTITY_REGISTRY = "0x8004A169FB4a3325136EB29fA0ceB6D2e539a432"
REPUTATION_REGISTRY = "0x8004BAa17C55a88189AE136b182e5fdA19dE9b63"
CHAIN_IDS = {"ethereum": 1, "base": 8453}
REGISTRATION_TYPE = "https://eips.ethereum.org/EIPS/eip-8004#registration-v1"
WELL_KNOWN_PATH = "/.well-known/agent-registration.json"
DATA_URI_PREFIX = "data:application/json;base64,"
MAX_CLIENTS = 100
MAX_DOMAINS = 2
MAX_NAME_LENGTH = 120
ZERO_ADDRESS = "0x" + "0" * 40


class ContractReverted(Exception):
    """eth_call revirtió."""


def _selector(signature: str) -> str:
    return "0x" + function_signature_to_4byte_selector(signature).hex()


def _calldata(signature: str, types: list[str], values: list[Any]) -> str:
    return _selector(signature) + encode(types, values).hex()


async def _eth_call(client: httpx.AsyncClient, rpc_url: str, timeout: float, to: str, data: str) -> bytes:
    try:
        response = await client.post(
            rpc_url,
            json={"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": [{"to": to, "data": data}, "latest"]},
            timeout=timeout,
        )
    except httpx.HTTPError as exc:
        raise UpstreamUnavailableError(f"rpc: {type(exc).__name__}") from None
    if response.status_code != 200:
        raise UpstreamUnavailableError(f"rpc: HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError:
        raise UpstreamUnavailableError("rpc: respuesta no JSON") from None
    if not isinstance(payload, dict):
        raise UpstreamUnavailableError("rpc: respuesta con forma inesperada")
    error = payload.get("error")
    if error is not None:
        message = str(error.get("message", "")).lower() if isinstance(error, dict) else ""
        code = error.get("code") if isinstance(error, dict) else None
        if code == 3 or "revert" in message:
            raise ContractReverted()
        raise UpstreamUnavailableError("rpc: error JSON-RPC")
    result = payload.get("result")
    if not isinstance(result, str) or not result.startswith("0x"):
        raise UpstreamUnavailableError("rpc: resultado inválido")
    if result == "0x":
        raise ContractReverted()
    try:
        return bytes.fromhex(result[2:])
    except ValueError:
        raise UpstreamUnavailableError("rpc: resultado no hexadecimal") from None


def _decode(types: list[str], data: bytes) -> tuple[Any, ...]:
    try:
        return decode(types, data)
    except Exception:  # noqa: BLE001 - cualquier fallo de decodificación es un resultado inválido del RPC
        raise UpstreamUnavailableError("rpc: no se pudo decodificar el resultado") from None


@dataclass
class OnChainAgent:
    owner: str
    agent_uri: str
    agent_wallet: str | None
    unique_clients: int
    feedback_count: int
    average: float | None


async def read_onchain(client: httpx.AsyncClient, *, rpc_url: str, timeout: float, agent_id: int) -> OnChainAgent:
    async def call(to: str, signature: str, types: list[str], values: list[Any], out: list[str]) -> tuple[Any, ...]:
        raw = await _eth_call(client, rpc_url, timeout, to, _calldata(signature, types, values))
        return _decode(out, raw)

    try:
        (owner,) = await call(IDENTITY_REGISTRY, "ownerOf(uint256)", ["uint256"], [agent_id], ["address"])
    except ContractReverted:
        raise ResourceNotFoundError("ERC-8004: el agente no existe") from None
    try:
        (agent_uri,) = await call(IDENTITY_REGISTRY, "tokenURI(uint256)", ["uint256"], [agent_id], ["string"])
    except ContractReverted:
        agent_uri = ""
    try:
        (wallet,) = await call(IDENTITY_REGISTRY, "getAgentWallet(uint256)", ["uint256"], [agent_id], ["address"])
        agent_wallet: str | None = None if wallet.lower() == ZERO_ADDRESS else wallet
    except ContractReverted:
        agent_wallet = None
    try:
        (clients,) = await call(REPUTATION_REGISTRY, "getClients(uint256)", ["uint256"], [agent_id], ["address[]"])
    except ContractReverted:
        clients = ()
    clients = list(clients)
    feedback_count = 0
    average: float | None = None
    if clients:
        try:
            count, value, decimals = await call(
                REPUTATION_REGISTRY,
                "getSummary(uint256,address[],string,string)",
                ["uint256", "address[]", "string", "string"],
                [agent_id, clients[:MAX_CLIENTS], "", ""],
                ["uint64", "int128", "uint8"],
            )
            feedback_count = int(count)
            if feedback_count > 0:
                average = round(int(value) / (10 ** int(decimals)), 4)
        except ContractReverted:
            pass
    return OnChainAgent(
        owner=to_checksum_address(owner),
        agent_uri=agent_uri,
        agent_wallet=to_checksum_address(agent_wallet) if agent_wallet else None,
        unique_clients=len(clients),
        feedback_count=feedback_count,
        average=average,
    )


def _parse_registration(body: bytes) -> dict[str, Any] | None:
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict) or data.get("type") != REGISTRATION_TYPE or not isinstance(data.get("name"), str):
        return None
    return data


def _has_back_link(registration: dict[str, Any] | None, agent_id: int, registry: str) -> bool:
    if registration is None:
        return False
    entries = registration.get("registrations")
    if not isinstance(entries, list):
        return False
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        entry_id = entry.get("agentId")
        entry_registry = entry.get("agentRegistry")
        if isinstance(entry_id, bool) or not isinstance(entry_registry, str):
            continue
        try:
            same_id = int(entry_id) == agent_id
        except (TypeError, ValueError):
            continue
        if same_id and entry_registry.lower() == registry.lower():
            return True
    return False


def _services(registration: dict[str, Any] | None) -> list[dict[str, Any]]:
    if registration is None:
        return []
    services = registration.get("services", registration.get("endpoints"))
    if not isinstance(services, list):
        return []
    return [s for s in services if isinstance(s, dict) and isinstance(s.get("endpoint"), str)]


@dataclass
class TrustEvaluation:
    name: str | None
    registration_valid: bool
    back_link: bool
    domain_verified: bool
    endpoint_live: bool
    x402_declared: bool
    active: bool
    score: int = 0
    verdict: str = "UNTRUSTED"
    flags: list[str] = field(default_factory=list)


async def evaluate(fetcher: SafeFetcher, *, chain: str, agent_id: int, onchain: OnChainAgent) -> TrustEvaluation:
    registry = f"eip155:{CHAIN_IDS[chain]}:{IDENTITY_REGISTRY}"
    registration: dict[str, Any] | None = None
    uri = onchain.agent_uri
    if uri.startswith(DATA_URI_PREFIX):
        try:
            registration = _parse_registration(base64.b64decode(uri[len(DATA_URI_PREFIX):], validate=True))
        except ValueError:
            registration = None
    elif https_host(uri) is not None:
        try:
            result = await fetcher.get(uri)
            if result.status_code == 200:
                registration = _parse_registration(result.body)
        except FetchBlocked:
            registration = None

    back_link = _has_back_link(registration, agent_id, registry)
    services = _services(registration)

    domain_verified = False
    hosts: list[str] = []
    for service in services:
        host = https_host(service["endpoint"])
        if host and host not in hosts:
            hosts.append(host)
    hosts = hosts[:MAX_DOMAINS]
    uri_host = https_host(uri)
    if back_link and uri_host is not None and uri_host in hosts:
        domain_verified = True
    else:
        for host in hosts:
            try:
                result = await fetcher.get(f"https://{host}{WELL_KNOWN_PATH}")
            except FetchBlocked:
                continue
            if result.status_code == 200 and _has_back_link(_parse_registration(result.body), agent_id, registry):
                domain_verified = True
                break

    probe = next((s for s in services if str(s.get("name", "")).lower() == "mcp"), None)
    probe = probe or next((s for s in services if str(s.get("name", "")).lower() == "web"), None)
    endpoint_live = False
    if probe is not None:
        try:
            endpoint_live = (await fetcher.get(probe["endpoint"])).status_code < 500
        except FetchBlocked:
            endpoint_live = False

    name = registration.get("name")[:MAX_NAME_LENGTH] if registration else None
    evaluation = TrustEvaluation(
        name=name,
        registration_valid=registration is not None,
        back_link=back_link,
        domain_verified=domain_verified,
        endpoint_live=endpoint_live,
        x402_declared=bool(registration and registration.get("x402Support") is True),
        active=not (registration and registration.get("active") is False),
    )
    _score(evaluation, onchain)
    return evaluation


def _score(evaluation: TrustEvaluation, onchain: OnChainAgent) -> None:
    score = 20
    flags: list[str] = []
    if evaluation.registration_valid:
        score += 20
    else:
        flags.append("registration_invalid")
    if evaluation.back_link:
        score += 15
    else:
        flags.append("missing_back_link")
    if evaluation.domain_verified:
        score += 15
    else:
        flags.append("domain_unverified")
    if evaluation.endpoint_live:
        score += 15
    else:
        flags.append("endpoint_unreachable")

    count = onchain.feedback_count
    if count == 0:
        flags.append("no_feedback")
    elif onchain.average is not None and onchain.average < 0:
        flags.append("negative_feedback")
    elif count >= 20:
        score += 15
    elif count >= 5:
        score += 10
    else:
        score += 5

    if not evaluation.x402_declared:
        flags.append("x402_not_declared")
    if not evaluation.active:
        flags.append("inactive")
        score = min(score, 40)

    evaluation.score = score
    evaluation.flags = flags
    evaluation.verdict = "TRUSTED" if score >= 75 else "CAUTION" if score >= 45 else "UNTRUSTED"

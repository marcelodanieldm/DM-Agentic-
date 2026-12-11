"""Descarga de URLs de terceros con protección SSRF (specs/10-agent-trust.spec.md, 4.2)."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

MAX_BYTES = 64 * 1024
MAX_TIMEOUT_SECONDS = 4.0

Resolver = Callable[[str], Awaitable[list[str]]]


class FetchBlocked(Exception):
    """La URL no cumple las reglas o la descarga falló. Nunca se traduce a 503."""


@dataclass(frozen=True)
class FetchResult:
    status_code: int
    body: bytes
    truncated: bool = False
    content_type: str = ""


async def system_resolver(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return sorted({info[4][0] for info in infos})


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or (ip.version == 6 and ip.ipv4_mapped is not None and not _is_public(str(ip.ipv4_mapped)))
    )


def https_host(url: str) -> str | None:
    """Host de una URL https:// apta para safe fetch, o None."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return None
    if port not in (None, 443):
        return None
    return parts.hostname.lower()


class SafeFetcher:
    """Aplica las reglas de 4.2 y cuenta las descargas de una consulta."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        resolver: Resolver,
        timeout: float,
        budget: int = 4,
        *,
        max_bytes: int = MAX_BYTES,
        truncate: bool = False,
    ) -> None:
        self._client = client
        self._max_bytes = max_bytes
        self._truncate = truncate
        self._resolver = resolver
        self._timeout = min(timeout, MAX_TIMEOUT_SECONDS)
        self._budget = budget

    async def get(self, url: str) -> FetchResult:
        host = https_host(url)
        if host is None:
            raise FetchBlocked("url no permitida")
        if self._budget <= 0:
            raise FetchBlocked("sin presupuesto de descargas")
        self._budget -= 1
        try:
            literal = ipaddress.ip_address(host.strip("[]"))
            addresses = [str(literal)]
        except ValueError:
            try:
                addresses = await asyncio.wait_for(self._resolver(host), timeout=self._timeout)
            except (OSError, asyncio.TimeoutError) as exc:
                raise FetchBlocked(f"dns: {type(exc).__name__}") from None
        if not addresses or not all(_is_public(address) for address in addresses):
            raise FetchBlocked("el host resuelve a una dirección no pública")
        try:
            async with self._client.stream("GET", url, timeout=self._timeout, follow_redirects=False) as response:
                chunks: list[bytes] = []
                size = 0
                truncated = False
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > self._max_bytes:
                        if not self._truncate:
                            raise FetchBlocked("cuerpo demasiado grande")
                        chunks.append(chunk[: len(chunk) - (size - self._max_bytes)])
                        truncated = True
                        break
                    chunks.append(chunk)
                return FetchResult(
                    status_code=response.status_code,
                    body=b"".join(chunks),
                    truncated=truncated,
                    content_type=response.headers.get("content-type", ""),
                )
        except httpx.HTTPError as exc:
            raise FetchBlocked(f"http: {type(exc).__name__}") from None

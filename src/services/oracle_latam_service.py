"""Consulta de cotizaciones y cálculo de brechas (specs/03-oracle-latam.spec.md, sección 4)."""

from __future__ import annotations

import asyncio
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import Any

import httpx

from src.errors import UpstreamUnavailableError
from src.schemas.oracle_latam import FxArbitrageData

OFICIAL_PATH = "/v1/dolares/oficial"
BLUE_PATH = "/v1/dolares/blue"
BINANCE_P2P_PATH = "/bapi/c2c/v2/friendly/c2c/adv/search"
BINANCE_P2P_QUERY: dict[str, Any] = {"asset": "USDT", "fiat": "ARS", "tradeType": "BUY", "page": 1, "rows": 10}
ARBITRAGE_THRESHOLD_PCT = Fraction(3)


MIN_PRICE_EXPONENT, MAX_PRICE_EXPONENT = -9, 11


def _price(value: Any) -> Fraction | None:
    """Número o texto numérico, finito, mayor que cero y de magnitud razonable."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    if not number.is_finite() or number <= 0:
        return None
    # Acota la magnitud antes de convertir: un exponente enorme agotaría la memoria.
    if not MIN_PRICE_EXPONENT <= number.adjusted() <= MAX_PRICE_EXPONENT:
        return None
    return Fraction(number)


def _round2(value: Fraction) -> float:
    """Redondeo exacto a 2 decimales, mitad hacia arriba."""
    scaled = abs(value) * 100 + Fraction(1, 2)
    cents = scaled.numerator // scaled.denominator
    return float(Fraction(cents if value >= 0 else -cents, 100))


async def _fetch_json(
    client: httpx.AsyncClient,
    source: str,
    method: str,
    url: str,
    timeout: float,
    body: dict[str, Any] | None = None,
) -> Any:
    try:
        response = await client.request(method, url, json=body, timeout=timeout)
    except httpx.HTTPError as exc:
        raise UpstreamUnavailableError(f"{source}: {type(exc).__name__}") from exc
    if response.status_code != 200:
        raise UpstreamUnavailableError(f"{source}: HTTP {response.status_code}")
    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamUnavailableError(f"{source}: respuesta no JSON") from exc


async def fetch_dolar_quote(client: httpx.AsyncClient, url: str, timeout: float, source: str) -> Fraction:
    payload = await _fetch_json(client, source, "GET", url, timeout)
    price = _price(payload.get("venta")) if isinstance(payload, dict) else None
    if price is None:
        raise UpstreamUnavailableError(f"{source}: cotización de venta inválida")
    return price


async def fetch_p2p_average(client: httpx.AsyncClient, url: str, timeout: float) -> Fraction:
    payload = await _fetch_json(client, "Binance P2P", "POST", url, timeout, BINANCE_P2P_QUERY)
    ads = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(ads, list):
        raise UpstreamUnavailableError("Binance P2P: forma inesperada")
    prices: list[Fraction] = []
    for ad in ads:
        adv = ad.get("adv") if isinstance(ad, dict) else None
        price = _price(adv.get("price")) if isinstance(adv, dict) else None
        if price is not None:
            prices.append(price)
    if not prices:
        raise UpstreamUnavailableError("Binance P2P: sin avisos con precio válido")
    return sum(prices, Fraction(0)) / len(prices)


def compute_gaps(oficial: Fraction, blue: Fraction, p2p: Fraction, sources: list[str]) -> FxArbitrageData:
    """Brechas y bandera de arbitraje. Función pura; la comparación usa valores sin redondear."""
    blue_gap = (blue - oficial) / oficial * 100
    p2p_gap = (p2p - oficial) / oficial * 100
    return FxArbitrageData(
        fx_oficial=float(oficial),
        fx_blue=float(blue),
        usdt_p2p_promedio=_round2(p2p),
        brecha_blue_porcentual=_round2(blue_gap),
        brecha_p2p_porcentual=_round2(p2p_gap),
        ventana_arbitraje_detectada=max(blue_gap, p2p_gap) >= ARBITRAGE_THRESHOLD_PCT,
        fuentes=sources,
    )


async def fetch_fx_arbitrage(
    client: httpx.AsyncClient,
    *,
    dolarapi_base_url: str,
    binance_p2p_base_url: str,
    timeout: float,
) -> FxArbitrageData:
    """Un único intento por fuente, en paralelo. Sin reintentos, caché ni fuente alternativa."""
    dolarapi = dolarapi_base_url.rstrip("/")
    binance = binance_p2p_base_url.rstrip("/")
    oficial_url, blue_url = dolarapi + OFICIAL_PATH, dolarapi + BLUE_PATH

    results = await asyncio.gather(
        fetch_dolar_quote(client, oficial_url, timeout, "DolarApi oficial"),
        fetch_dolar_quote(client, blue_url, timeout, "DolarApi blue"),
        fetch_p2p_average(client, binance + BINANCE_P2P_PATH, timeout),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, BaseException):
            raise result
    oficial, blue, p2p = results
    return compute_gaps(oficial, blue, p2p, [oficial_url, blue_url, binance])

"""Pruebas de la verificación de contrapartes LatAm (specs/13-latam-verification.spec.md)."""

from __future__ import annotations

import hashlib
import json
from datetime import date

import httpx
import pytest
import respx

from src.services import business_days, tax_id
from tests import helpers
from tests.test_oracle_latam import mock_sources

KEY = {"X-API-Key": helpers.API_KEY}
TAX = "/v1/latam/tax-id"
DAY = "/v1/latam/business-day"
CP = "/v1/latam/counterparty"


# --------------------------------------------------------------------------- AC-01 / AC-02: servicio puro

@pytest.mark.parametrize(
    ("country", "raw", "id_type", "entity"),
    [
        ("AR", "33-69345023-9", "CUIT_CUIL", "company"),
        ("BR", "529.982.247-25", "CPF", "person"),
        ("BR", "11.222.333/0001-81", "CNPJ", "company"),
        ("BR", "12.ABC.345/01DE-35", "CNPJ", "company"),
        ("MX", "GODE561231GR8", "RFC", "person"),
        ("MX", "XAXX010101000", "RFC", None),
        ("CO", "890903938-8", "NIT", None),
    ],
)
def test_ac01_known_valid_ids(country: str, raw: str, id_type: str, entity: str | None) -> None:
    outcome = tax_id.validate(country, raw)
    assert outcome.valid, outcome
    assert outcome.id_type == id_type
    if entity is not None:
        assert outcome.entity == entity
    assert outcome.reason is None


@pytest.mark.parametrize(
    ("country", "raw"),
    [("AR", "33-69345023-8"), ("BR", "529.982.247-26"), ("BR", "11.222.333/0001-82"), ("CO", "890903938-7")],
)
def test_ac02_changed_digit_is_check_digit_mismatch(country: str, raw: str) -> None:
    outcome = tax_id.validate(country, raw)
    assert not outcome.valid
    assert outcome.reason == "check_digit_mismatch"
    assert outcome.format_ok and not outcome.check_digit_ok


@pytest.mark.parametrize(
    ("country", "raw", "reason"),
    [
        ("AR", "123", "bad_length"),
        ("BR", "111.111.111-11", "repeated_digits"),
        ("AR", "99-69345023-9", "bad_prefix"),
        ("MX", "GODE561331GR8", "bad_date"),
        ("CO", "89090A938-8", "bad_characters"),
    ],
)
def test_ac02_format_errors_have_their_code(country: str, raw: str, reason: str) -> None:
    outcome = tax_id.validate(country, raw)
    assert not outcome.valid
    assert outcome.reason == reason


def test_ac03_weekend_holiday_and_next_business_day() -> None:
    saturday = business_days.check("AR", date(2026, 12, 26))
    assert saturday.reason == "weekend" and not saturday.business_day
    for country in ("AR", "BR", "MX", "CO"):
        xmas = business_days.check(country, date(2026, 12, 25))
        assert xmas.reason == "holiday" and xmas.holiday_name
        assert xmas.next_business_day == date(2026, 12, 28)
    weekday = business_days.check("BR", date(2026, 12, 23))
    assert weekday.business_day and weekday.reason is None and weekday.next_business_day == date(2026, 12, 24)


# --------------------------------------------------------------------------- HTTP

async def test_tax_id_route_charges_one_credit(client: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    response = await client.post(TAX, json={"country": "BR", "tax_id": "11.222.333/0001-81"}, headers=KEY)
    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is True and body["tax_id"] == "11222333000181" and body["id_type"] == "CNPJ"
    assert body["checks"] == {"format": True, "check_digit": True}
    assert "does not query" in body["scope_note"]
    assert helpers.credits_of(db_path) == 9


async def test_invalid_id_is_200_and_charged(client: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    response = await client.post(TAX, json={"country": "AR", "tax_id": "33-69345023-8"}, headers=KEY)
    assert response.status_code == 200
    assert response.json()["valid"] is False
    assert helpers.credits_of(db_path) == 9


async def test_business_day_route(client: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    response = await client.get(DAY, params={"country": "MX", "date": "2026-12-25"}, headers=KEY)
    assert response.status_code == 200
    body = response.json()
    assert body["business_day"] is False and body["reason"] == "holiday"
    assert body["next_business_day"] == "2026-12-28"
    assert body["source"].startswith("python-holidays ")
    assert helpers.credits_of(db_path) == 9


async def test_counterparty_ar_uses_oracle_and_hash_is_reproducible(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    mock_sources(upstream, "AR")
    response = await client.post(CP, json={"country": "AR", "tax_id": "33-69345023-9", "date": "2026-12-24"}, headers=KEY)
    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "OK" and body["flags"] == []
    assert body["fx"]["country"] == "AR"
    hashed = {k: body[k] for k in ("country", "verdict", "flags", "tax_id", "business_day", "fx", "fx_reference")}
    canonical = json.dumps(hashed, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert body["data_hash"] == hashlib.sha256(canonical.encode()).hexdigest()
    assert helpers.credits_of(db_path) == 8


async def test_counterparty_co_has_no_fx(client: httpx.AsyncClient, api_key: str) -> None:
    response = await client.post(CP, json={"country": "CO", "tax_id": "890903938-7", "date": "2026-12-25"}, headers=KEY)
    body = response.json()
    assert response.status_code == 200
    assert body["verdict"] == "INVALID_TAX_ID"
    assert body["fx"] is None
    assert set(body["flags"]) == {"non_business_day", "fx_not_covered"}


async def test_counterparty_oracle_down_is_still_200(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    sources = mock_sources(upstream, "BR")
    sources.crypto.mock(side_effect=httpx.ReadTimeout("timeout"))
    response = await client.post(CP, json={"country": "BR", "tax_id": "529.982.247-25"}, headers=KEY)
    assert response.status_code == 200
    assert response.json()["fx"] is None
    assert "fx_unavailable" in response.json()["flags"]


@pytest.mark.parametrize(
    "payload",
    [{"country": "PE", "tax_id": "20100047218"}, {"country": "JP", "tax_id": "1"}, {"country": "AR", "tax_id": "1", "extra": 1}, {"country": "AR", "tax_id": ""}],
)
async def test_ac06_bad_body_is_422_without_charge(
    client: httpx.AsyncClient, api_key: str, db_path: str, payload: dict
) -> None:
    response = await client.post(TAX, json=payload, headers=KEY)
    assert response.status_code == 422
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []


async def test_date_out_of_range_is_422(client: httpx.AsyncClient, api_key: str, db_path: str) -> None:
    response = await client.get(DAY, params={"country": "AR", "date": "1999-12-31"}, headers=KEY)
    assert response.status_code == 422
    assert helpers.credits_of(db_path) == 10


@pytest.mark.parametrize(("route", "usdc", "credits"), [(TAX, "0.02", 1), (DAY, "0.01", 1), (CP, "0.08", 2)])
async def test_ac05_prices_in_402_and_manifest(client: httpx.AsyncClient, route: str, usdc: str, credits: int) -> None:
    if route == DAY:
        response = await client.get(route)
    else:
        response = await client.post(route, json={"country": "AR", "tax_id": "33693450239"})
    assert response.status_code == 402
    assert response.json()["amount_usdc"] == usdc
    assert response.json()["credits_required"] == credits

    tools = (await client.get("/mcp/tools")).json()["tools"]
    tool = next(t for t in tools if t["endpoint"] == route)
    assert tool["price_usdc"] == usdc and tool["credits"] == credits

    text = (await client.get("/llms.txt")).text
    assert route in text and tool["name"] in text


# --------------------------------------------------------------------------- AC-07 / AC-08: China e India

@pytest.mark.parametrize(
    ("country", "raw", "id_type", "entity", "check_digit"),
    [
        ("CN", "91350100M000100Y43", "USCC", "company", True),
        ("CN", "91110000600037341L", "USCC", "company", True),
        ("IN", "27AAPFU0939F1ZV", "GSTIN", "company", True),
        ("IN", "29AAGCB7383J1Z4", "GSTIN", "company", True),
        ("IN", "AAPFU0939F", "PAN", "company", None),
        ("IN", "ABCPE1234F", "PAN", "person", None),
    ],
)
def test_ac07_china_and_india_valid_ids(country, raw, id_type, entity, check_digit) -> None:
    outcome = tax_id.validate(country, raw)
    assert outcome.valid and outcome.id_type == id_type and outcome.entity == entity
    assert outcome.check_digit_ok is check_digit


@pytest.mark.parametrize(
    ("country", "raw", "reason"),
    [
        ("CN", "91350100M000100Y44", "check_digit_mismatch"),
        ("CN", "91350100M000100Y4", "bad_length"),
        ("CN", "9135010OM000100Y43", "bad_characters"),
        ("IN", "27AAPFU0939F1ZW", "check_digit_mismatch"),
        ("IN", "40AAPFU0939F1ZV", "bad_prefix"),
        ("IN", "AAPXU0939F", "bad_characters"),
    ],
)
def test_ac07_china_and_india_errors(country, raw, reason) -> None:
    outcome = tax_id.validate(country, raw)
    assert not outcome.valid and outcome.reason == reason


def test_ac08_china_makeup_workday_and_india_holiday() -> None:
    sunday = business_days.check("CN", date(2026, 1, 4))
    assert sunday.business_day and sunday.reason is None
    eve = business_days.check("CN", date(2026, 2, 16))
    assert eve.reason == "holiday" and eve.next_business_day == date(2026, 2, 24)
    republic = business_days.check("IN", date(2026, 1, 26))
    assert republic.reason == "holiday" and republic.holiday_name == "Republic Day"


async def test_india_pan_over_http_and_counterparty_cn(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    upstream.get("https://frankfurter.test/v1/latest").mock(
        return_value=httpx.Response(200, json={"amount": 1, "base": "USD", "date": "2026-01-02", "rates": {"CNY": 7.12345}})
    )
    pan = await client.post(TAX, json={"country": "IN", "tax_id": "AAPFU0939F"}, headers=KEY)
    assert pan.status_code == 200
    assert pan.json()["checks"] == {"format": True, "check_digit": None} and pan.json()["valid"] is True
    cp = await client.post(CP, json={"country": "CN", "tax_id": "91350100M000100Y43", "date": "2026-01-04"},
                           headers=KEY)
    body = cp.json()
    assert cp.status_code == 200 and body["verdict"] == "OK"
    assert body["fx"] is None and body["flags"] == []
    assert body["fx_reference"] == {
        "currency": "CNY", "units_per_usd": 7.1235, "rate_date": "2026-01-02",
        "source": "European Central Bank reference rate (via Frankfurter)",
    }


async def test_ac09_reference_rate_cached_and_failure_is_200(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    helpers.set_credits(db_path, 20)
    route = upstream.get("https://frankfurter.test/v1/latest").mock(
        return_value=httpx.Response(200, json={"amount": 1, "base": "USD", "date": "2026-12-10", "rates": {"INR": 84.5}})
    )
    payload = {"country": "IN", "tax_id": "27AAPFU0939F1ZV", "date": "2026-12-10"}
    first = (await client.post(CP, json=payload, headers=KEY)).json()
    second = (await client.post(CP, json=payload, headers=KEY)).json()
    assert first["fx_reference"]["currency"] == "INR" and second["fx_reference"] == first["fx_reference"]
    assert route.call_count == 1

    down = upstream.get("https://frankfurter.test/v1/latest").mock(side_effect=httpx.ConnectTimeout("down"))
    response = await client.post(CP, json={"country": "CN", "tax_id": "91350100M000100Y43"}, headers=KEY)
    assert response.status_code == 200 and down.call_count == 2  # misma ruta de respx: 1 de IN + 1 de CN
    assert response.json()["fx_reference"] is None
    assert "fx_reference_unavailable" in response.json()["flags"]

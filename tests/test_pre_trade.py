"""Pruebas del Escáner Pre-Trade (specs/01-pre-trade-scanner.spec.md)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
import respx

from tests import helpers

ROUTE = "/v1/pre-trade"
BASE_BODY = {"network": "base", "token_address": helpers.BASE_TOKEN}
SOLANA_BODY = {"network": "solana", "token_address": helpers.SOLANA_TOKEN}
PRICE_UNITS = 100_000


def mock_goplus_base(upstream: respx.MockRouter, data: dict[str, Any] | None = None) -> respx.Route:
    payload = helpers.goplus_ok(helpers.BASE_TOKEN, helpers.safe_base_token() if data is None else data)
    return upstream.get(helpers.GOPLUS + helpers.GOPLUS_BASE_PATH).mock(return_value=httpx.Response(200, json=payload))


def mock_goplus_solana(upstream: respx.MockRouter, data: dict[str, Any] | None = None) -> respx.Route:
    payload = helpers.goplus_ok(
        helpers.SOLANA_TOKEN,
        helpers.safe_solana_token() if data is None else data,
        lowercase_key=False,
    )
    return upstream.get(helpers.GOPLUS + helpers.GOPLUS_SOLANA_PATH).mock(
        return_value=httpx.Response(200, json=payload)
    )


def mock_goplus_any(upstream: respx.MockRouter) -> respx.Route:
    return upstream.get(url__startswith=helpers.GOPLUS).mock(
        return_value=httpx.Response(200, json=helpers.goplus_ok(helpers.BASE_TOKEN, helpers.safe_base_token()))
    )


async def scan_base(client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, **token: Any) -> dict[str, Any]:
    mock_goplus_base(upstream, helpers.safe_base_token(**token))
    response = await client.post(ROUTE, json=BASE_BODY, headers={"X-API-Key": api_key})
    assert response.status_code == 200, response.text
    return response.json()


async def scan_solana(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, **token: Any
) -> dict[str, Any]:
    mock_goplus_solana(upstream, helpers.safe_solana_token(**token))
    response = await client.post(ROUTE, json=SOLANA_BODY, headers={"X-API-Key": api_key})
    assert response.status_code == 200, response.text
    return response.json()


def codes(body: dict[str, Any]) -> list[str]:
    return [flag["code"] for flag in body["flags"]]


# --------------------------------------------------------------------------- caminos felices


async def test_pt01_base_happy_path_with_api_key(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    goplus = mock_goplus_base(upstream)
    before = datetime.now(timezone.utc) - timedelta(seconds=1)

    response = await client.post(ROUTE, json=BASE_BODY, headers={"X-API-Key": api_key})

    assert response.status_code == 200
    body = response.json()
    scanned_at = datetime.fromisoformat(body.pop("scanned_at"))
    assert scanned_at.tzinfo is not None
    assert before <= scanned_at <= datetime.now(timezone.utc) + timedelta(seconds=1)
    assert body == {
        "request_id": response.headers["X-Request-ID"],
        "network": "base",
        "token_address": helpers.BASE_TOKEN,
        "token_name": "Brett",
        "token_symbol": "BRETT",
        "holder_count": 909959,
        "total_supply": "9999997543.9763262484467729",
        "buy_tax_pct": 0.0,
        "sell_tax_pct": 0.0,
        "transfer_fee_pct": None,
        "trusted": False,
        "verdict": "SAFE",
        "flags": [],
        "source": "goplus",
        "billing": {"method": "api_key_credits", "amount_usdc": "0", "credits_charged": 2},
    }
    assert goplus.call_count == 1
    sent = goplus.calls.last.request
    assert sent.method == "GET"
    assert sent.url.path == helpers.GOPLUS_BASE_PATH
    assert dict(sent.url.params) == {"contract_addresses": helpers.BASE_TOKEN}
    assert helpers.credits_of(db_path) == 8
    assert helpers.charges(db_path) == [
        {
            "route": ROUTE,
            "method": "api_key_credits",
            "client": helpers.API_KEY_CLIENT,
            "amount_usd": 0.10,
            "tx_ref": None,
        }
    ]


async def test_pt02_solana_happy_path_with_api_key(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    goplus = mock_goplus_solana(upstream)

    response = await client.post(ROUTE, json=SOLANA_BODY, headers={"X-API-Key": api_key})

    assert response.status_code == 200
    body = response.json()
    assert body["network"] == "solana"
    assert body["token_address"] == helpers.SOLANA_TOKEN
    assert body["token_name"] == "Bonk"
    assert body["token_symbol"] == "Bonk"
    assert body["holder_count"] == 1015169
    assert body["total_supply"] == "87994263132281.25296"
    assert body["buy_tax_pct"] is None and body["sell_tax_pct"] is None
    assert body["transfer_fee_pct"] is None
    assert body["verdict"] == "SAFE" and body["flags"] == [] and body["trusted"] is False
    sent = goplus.calls.last.request
    assert sent.url.path == helpers.GOPLUS_SOLANA_PATH
    assert dict(sent.url.params) == {"contract_addresses": helpers.SOLANA_TOKEN}
    assert helpers.credits_of(db_path) == 8


async def test_pt03_x402_payment_on_base_charges_ten_cents(
    client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    mock_goplus_base(upstream)
    rpc = upstream.post(helpers.BASE_RPC).mock(
        return_value=httpx.Response(200, json=helpers.base_receipt(amount=PRICE_UNITS))
    )

    response = await client.post(ROUTE, json=BASE_BODY, headers={"X-Payment-Tx": f"base:{helpers.BASE_TX}"})

    assert response.status_code == 200
    assert response.json()["billing"] == {"method": "x402_usdc", "amount_usdc": "0.10", "credits_charged": 0}
    assert json.loads(rpc.calls.last.request.content)["params"] == [helpers.BASE_TX]
    assert helpers.charges(db_path) == [
        {"route": ROUTE, "method": "x402_usdc", "client": None, "amount_usd": 0.10, "tx_ref": helpers.BASE_TX}
    ]


async def test_pt03b_x402_payment_one_unit_short_is_rejected(
    client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    goplus = mock_goplus_base(upstream)
    upstream.post(helpers.BASE_RPC).mock(
        return_value=httpx.Response(200, json=helpers.base_receipt(amount=PRICE_UNITS - 1))
    )

    response = await client.post(ROUTE, json=BASE_BODY, headers={"X-Payment-Tx": f"base:{helpers.BASE_TX}"})

    assert response.status_code == 402
    assert response.json()["error"] == "payment_not_confirmed"
    assert not goplus.called
    assert helpers.charges(db_path) == []


async def test_pt03c_x402_payment_on_solana_is_accepted(
    client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    mock_goplus_solana(upstream)
    upstream.post(helpers.SOLANA_RPC).mock(
        return_value=httpx.Response(200, json=helpers.solana_transaction(pre=0, post=PRICE_UNITS))
    )

    response = await client.post(ROUTE, json=SOLANA_BODY, headers={"X-Payment-Tx": f"solana:{helpers.SOLANA_SIG}"})

    assert response.status_code == 200
    assert response.json()["billing"]["method"] == "x402_usdc"
    assert [c["tx_ref"] for c in helpers.charges(db_path)] == [helpers.SOLANA_SIG]


# --------------------------------------------------------------------------- cobro


async def test_pt04_missing_payment_returns_402_with_wallets_and_exact_amount(
    client: httpx.AsyncClient, upstream: respx.MockRouter
) -> None:
    goplus = mock_goplus_any(upstream)

    response = await client.post(ROUTE, json=BASE_BODY)

    assert response.status_code == 402
    body = response.json()
    assert body["error"] == "payment_required"
    assert body["protocol"] == "x402"
    assert body["currency"] == "USDC"
    assert body["amount_usdc"] == "0.10"
    assert body["credits_required"] == 2
    assert body["payment_header"] == "X-Payment-Tx"
    assert body["api_key_header"] == "X-API-Key"
    offers = {item["network"]: item for item in body["accepts"]}
    assert set(offers) == {"base", "solana"}
    assert offers["base"]["pay_to"] == helpers.BASE_WALLET
    assert offers["base"]["asset_address"] == helpers.BASE_USDC
    assert offers["solana"]["pay_to"] == helpers.SOLANA_WALLET
    assert offers["solana"]["asset_address"] == helpers.SOLANA_USDC
    assert all(item["amount_usdc"] == "0.10" and item["asset"] == "USDC" for item in body["accepts"])
    assert not goplus.called


async def test_pt05_one_credit_is_not_enough(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    goplus = mock_goplus_any(upstream)
    helpers.set_credits(db_path, 1)

    response = await client.post(ROUTE, json=BASE_BODY, headers={"X-API-Key": api_key})

    assert response.status_code == 402
    assert response.json()["error"] == "insufficient_credits"
    assert response.json()["credits_required"] == 2
    assert helpers.credits_of(db_path) == 1
    assert not goplus.called


async def test_pt05b_unknown_api_key_returns_401(client: httpx.AsyncClient, upstream: respx.MockRouter) -> None:
    goplus = mock_goplus_any(upstream)

    response = await client.post(ROUTE, json=BASE_BODY, headers={"X-API-Key": "sk_no_existe"})

    assert response.status_code == 401
    assert response.json()["error"] == "invalid_api_key"
    assert not goplus.called


# --------------------------------------------------------------------------- 422


@pytest.mark.parametrize(
    "body",
    [
        {"network": "ethereum", "token_address": helpers.BASE_TOKEN},
        {"network": "BASE", "token_address": helpers.BASE_TOKEN},
        {"network": "base", "token_address": "0x123"},
        {"network": "base", "token_address": helpers.BASE_TOKEN + "00"},
        {"network": "base", "token_address": "0x" + "Z" * 40},
        {"network": "base", "token_address": helpers.BASE_TOKEN.removeprefix("0x")},
        {"network": "solana", "token_address": helpers.BASE_TOKEN},
        {"network": "base", "token_address": helpers.SOLANA_TOKEN},
        {"network": "solana", "token_address": "0OIl" + "1" * 40},
        {"network": "solana", "token_address": "1" * 31},
        {"network": "solana", "token_address": "1" * 45},
        {"network": "base", "token_address": helpers.BASE_TOKEN + "?x=1&contract_addresses=0xabc"},
        {"network": "base", "token_address": ""},
        {"network": "base"},
        {"token_address": helpers.BASE_TOKEN},
        {},
        {"network": "base", "token_address": helpers.BASE_TOKEN, "extra": "campo"},
        {"network": "base", "token_address": 12345},
        {"network": ["base"], "token_address": helpers.BASE_TOKEN},
        {"network": None, "token_address": None},
        ["network", "base"],
    ],
    ids=[
        "red_no_soportada",
        "red_mayusculas",
        "evm_corta",
        "evm_larga",
        "evm_no_hex",
        "evm_sin_prefijo",
        "evm_en_solana",
        "solana_en_base",
        "solana_no_base58",
        "solana_corta",
        "solana_larga",
        "inyeccion_query",
        "direccion_vacia",
        "falta_direccion",
        "falta_red",
        "vacio",
        "campo_adicional",
        "tipo_incorrecto",
        "red_lista",
        "nulos",
        "cuerpo_lista",
    ],
)
async def test_pt06_invalid_payload_returns_422_without_charging(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str, body: Any
) -> None:
    goplus = mock_goplus_any(upstream)

    response = await client.post(ROUTE, json=body, headers={"X-API-Key": api_key})

    assert response.status_code == 422
    assert not goplus.called
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []


async def test_pt06b_malformed_json_returns_422(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, db_path: str
) -> None:
    goplus = mock_goplus_any(upstream)

    response = await client.post(
        ROUTE,
        content=b'{"network": "base", ',
        headers={"X-API-Key": api_key, "Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert not goplus.called
    assert helpers.credits_of(db_path) == 10


async def test_pt06c_surrounding_whitespace_is_trimmed(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    goplus = mock_goplus_base(upstream)

    response = await client.post(
        ROUTE,
        json={"network": "base", "token_address": f"  {helpers.BASE_TOKEN}  "},
        headers={"X-API-Key": api_key},
    )

    assert response.status_code == 200
    assert response.json()["token_address"] == helpers.BASE_TOKEN
    assert dict(goplus.calls.last.request.url.params) == {"contract_addresses": helpers.BASE_TOKEN}


# --------------------------------------------------------------------------- 503 / 404


@pytest.mark.parametrize(
    "make_outcome",
    [
        lambda: httpx.ConnectTimeout("timeout"),
        lambda: httpx.ReadTimeout("timeout"),
        lambda: httpx.ConnectError("sin red"),
        lambda: httpx.Response(500, text="error"),
        lambda: httpx.Response(429, text="too many"),
        lambda: httpx.Response(200, text="<html>no es json</html>"),
        lambda: httpx.Response(200, json={"code": 4029, "message": "too many requests", "result": None}),
        lambda: httpx.Response(200, json={"code": 5000, "message": "system error", "result": None}),
        lambda: httpx.Response(200, json={"message": "sin code"}),
        lambda: httpx.Response(200, json=["forma", "inesperada"]),
        lambda: httpx.Response(200, json={"code": 1, "message": "OK", "result": ["lista"]}),
        lambda: httpx.Response(200, json={"code": 1, "message": "OK", "result": {"0xabc": "no-es-objeto"}}),
    ],
    ids=[
        "connect_timeout",
        "read_timeout",
        "sin_red",
        "http_500",
        "http_429",
        "no_json",
        "code_4029",
        "code_5000",
        "sin_code",
        "lista",
        "result_lista",
        "entrada_no_objeto",
    ],
)
@pytest.mark.parametrize("body", [BASE_BODY, SOLANA_BODY], ids=["base", "solana"])
async def test_pt07_goplus_failure_returns_503_without_charging(
    client: httpx.AsyncClient,
    upstream: respx.MockRouter,
    api_key: str,
    db_path: str,
    make_outcome: Callable[[], Any],
    body: dict[str, str],
) -> None:
    outcome = make_outcome()
    route = upstream.get(url__startswith=helpers.GOPLUS)
    if isinstance(outcome, Exception):
        route.mock(side_effect=outcome)
    else:
        route.mock(return_value=outcome)

    response = await client.post(ROUTE, json=body, headers={"X-API-Key": api_key})

    assert response.status_code == 503
    payload = response.json()
    assert payload["error"] == "upstream_unavailable"
    assert payload["request_id"] == response.headers["X-Request-ID"]
    assert route.call_count == 1
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []


async def test_pt08_x402_proof_survives_goplus_outage(
    client: httpx.AsyncClient, upstream: respx.MockRouter, db_path: str
) -> None:
    upstream.post(helpers.BASE_RPC).mock(
        return_value=httpx.Response(200, json=helpers.base_receipt(amount=PRICE_UNITS))
    )
    goplus = upstream.get(helpers.GOPLUS + helpers.GOPLUS_BASE_PATH)
    headers = {"X-Payment-Tx": f"base:{helpers.BASE_TX}"}

    goplus.mock(side_effect=httpx.ReadTimeout("timeout"))
    failed = await client.post(ROUTE, json=BASE_BODY, headers=headers)
    after_failure = helpers.charges(db_path)
    goplus.mock(
        side_effect=None,
        return_value=httpx.Response(200, json=helpers.goplus_ok(helpers.BASE_TOKEN, helpers.safe_base_token())),
    )
    retried = await client.post(ROUTE, json=BASE_BODY, headers=headers)
    reused = await client.post(ROUTE, json=BASE_BODY, headers=headers)

    assert failed.status_code == 503
    assert after_failure == []
    assert retried.status_code == 200
    assert reused.status_code == 402 and reused.json()["error"] == "payment_already_used"
    assert [c["tx_ref"] for c in helpers.charges(db_path)] == [helpers.BASE_TX]


@pytest.mark.parametrize(
    ("body", "payload"),
    [
        (BASE_BODY, {"code": 1, "message": "OK", "result": {}}),
        (BASE_BODY, {"code": 1, "message": "OK", "result": None}),
        (SOLANA_BODY, {"code": 1, "message": "ok", "result": {}}),
        (SOLANA_BODY, {"code": 7012, "message": "Not fungible spl token address ", "result": None}),
    ],
    ids=["base_vacio", "base_null", "solana_vacio", "solana_7012"],
)
async def test_pt09_unknown_token_returns_404_without_charging(
    client: httpx.AsyncClient,
    upstream: respx.MockRouter,
    api_key: str,
    db_path: str,
    body: dict[str, str],
    payload: dict[str, Any],
) -> None:
    upstream.get(url__startswith=helpers.GOPLUS).mock(return_value=httpx.Response(200, json=payload))

    response = await client.post(ROUTE, json=body, headers={"X-API-Key": api_key})

    assert response.status_code == 404
    assert response.json()["error"] == "not_found"
    assert helpers.credits_of(db_path) == 10
    assert helpers.charges(db_path) == []


# --------------------------------------------------------------------------- reglas Base


async def test_pt10_honeypot_is_rejected(client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str) -> None:
    body = await scan_base(client, upstream, api_key, is_honeypot="1")

    assert body["verdict"] == "REJECT"
    assert body["flags"] == [{"code": "HONEYPOT", "severity": "critical"}]


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("cannot_buy", "1", "CANNOT_BUY"),
        ("cannot_sell_all", "1", "CANNOT_SELL_ALL"),
        ("owner_change_balance", "1", "OWNER_CAN_CHANGE_BALANCE"),
        ("selfdestruct", "1", "SELF_DESTRUCT"),
        ("is_honeypot", 1, "HONEYPOT"),
    ],
)
async def test_pt10b_each_critical_base_flag_rejects(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str, field: str, value: Any, code: str
) -> None:
    body = await scan_base(client, upstream, api_key, **{field: value})

    assert body["verdict"] == "REJECT"
    assert body["flags"] == [{"code": code, "severity": "critical"}]


@pytest.mark.parametrize(
    ("buy_tax", "sell_tax", "expected_codes", "verdict", "buy_pct", "sell_pct"),
    [
        ("0.0999", "0.0999", [], "SAFE", 9.99, 9.99),
        ("0.10", "0", ["HIGH_BUY_TAX"], "REJECT", 10.0, 0.0),
        ("0", "0.1", ["HIGH_SELL_TAX"], "REJECT", 0.0, 10.0),
        ("1", "1", ["HIGH_BUY_TAX", "HIGH_SELL_TAX"], "REJECT", 100.0, 100.0),
        ("0.05", "0.03", [], "SAFE", 5.0, 3.0),
        ("", "", [], "SAFE", None, None),
        ("n/a", None, [], "SAFE", None, None),
    ],
)
async def test_pt11_tax_threshold_is_ten_percent(
    client: httpx.AsyncClient,
    upstream: respx.MockRouter,
    api_key: str,
    buy_tax: Any,
    sell_tax: Any,
    expected_codes: list[str],
    verdict: str,
    buy_pct: float | None,
    sell_pct: float | None,
) -> None:
    body = await scan_base(client, upstream, api_key, buy_tax=buy_tax, sell_tax=sell_tax)

    assert codes(body) == expected_codes
    assert body["verdict"] == verdict
    assert body["buy_tax_pct"] == buy_pct
    assert body["sell_tax_pct"] == sell_pct


async def test_pt12_warning_flags_give_caution_in_table_order(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    body = await scan_base(client, upstream, api_key, is_mintable="1", is_open_source="0", is_proxy="1")

    assert body["verdict"] == "CAUTION"
    assert body["flags"] == [
        {"code": "NOT_OPEN_SOURCE", "severity": "warning"},
        {"code": "PROXY_CONTRACT", "severity": "warning"},
        {"code": "MINTABLE", "severity": "warning"},
    ]


async def test_pt12b_all_base_flags_keep_table_order(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    body = await scan_base(
        client,
        upstream,
        api_key,
        is_honeypot="1",
        cannot_buy="1",
        cannot_sell_all="1",
        buy_tax="0.5",
        sell_tax="0.5",
        owner_change_balance="1",
        selfdestruct="1",
        is_open_source="0",
        is_proxy="1",
        is_mintable="1",
        hidden_owner="1",
        can_take_back_ownership="1",
        transfer_pausable="1",
        is_blacklisted="1",
        slippage_modifiable="1",
    )

    assert body["verdict"] == "REJECT"
    assert codes(body) == [
        "HONEYPOT",
        "CANNOT_BUY",
        "CANNOT_SELL_ALL",
        "HIGH_BUY_TAX",
        "HIGH_SELL_TAX",
        "OWNER_CAN_CHANGE_BALANCE",
        "SELF_DESTRUCT",
        "NOT_OPEN_SOURCE",
        "PROXY_CONTRACT",
        "MINTABLE",
        "HIDDEN_OWNER",
        "CAN_TAKE_BACK_OWNERSHIP",
        "TRANSFER_PAUSABLE",
        "BLACKLIST_FUNCTION",
        "TAX_MODIFIABLE",
    ]
    assert [f["severity"] for f in body["flags"]] == ["critical"] * 7 + ["warning"] * 8


async def test_pt13_trusted_base_token_ignores_authority_flags(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    body = await scan_base(
        client, upstream, api_key, trust_list="1", is_proxy="1", is_mintable="1", owner_change_balance="1"
    )

    assert body["trusted"] is True
    assert body["verdict"] == "SAFE"
    assert codes(body) == ["OWNER_CAN_CHANGE_BALANCE", "PROXY_CONTRACT", "MINTABLE"]


async def test_pt13b_trusted_base_token_with_blocking_flag_is_rejected(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    body = await scan_base(client, upstream, api_key, trust_list="1", is_honeypot="1", is_proxy="1")

    assert body["trusted"] is True
    assert body["verdict"] == "REJECT"
    assert codes(body) == ["HONEYPOT", "PROXY_CONTRACT"]


# --------------------------------------------------------------------------- reglas Solana


@pytest.mark.parametrize(
    ("token", "expected_flags", "verdict", "fee_pct"),
    [
        (
            {"mintable": helpers.active_authority(), "freezable": helpers.active_authority()},
            [("MINTABLE", "warning"), ("FREEZABLE", "warning")],
            "CAUTION",
            None,
        ),
        (
            {"balance_mutable_authority": helpers.active_authority()},
            [("BALANCE_MUTABLE", "critical")],
            "REJECT",
            None,
        ),
        ({"transfer_fee": helpers.solana_fee("0.10")}, [("HIGH_TRANSFER_FEE", "critical")], "REJECT", 10.0),
        ({"transfer_fee": helpers.solana_fee("0.0999")}, [], "SAFE", 9.99),
        ({"transfer_fee": helpers.solana_fee("0.0269")}, [], "SAFE", 2.69),
        ({"transfer_fee": helpers.solana_fee("0")}, [], "SAFE", 0.0),
        ({"non_transferable": "1"}, [("NON_TRANSFERABLE", "critical")], "REJECT", None),
        ({"default_account_state": "2"}, [("DEFAULT_ACCOUNT_FROZEN", "critical")], "REJECT", None),
        ({"default_account_state": "0"}, [], "SAFE", None),
        ({"transfer_hook": [{"address": helpers.SOLANA_WALLET}]}, [("TRANSFER_HOOK", "warning")], "CAUTION", None),
        ({"closable": helpers.active_authority()}, [("CLOSABLE", "warning")], "CAUTION", None),
        (
            {"transfer_fee_upgradable": helpers.active_authority()},
            [("TRANSFER_FEE_UPGRADABLE", "warning")],
            "CAUTION",
            None,
        ),
    ],
    ids=[
        "mint_y_freeze",
        "balance_mutable",
        "comision_10",
        "comision_9_99",
        "comision_2_69",
        "comision_0",
        "no_transferible",
        "cuenta_congelada",
        "cuenta_sin_inicializar",
        "transfer_hook",
        "closable",
        "comision_modificable",
    ],
)
async def test_pt14_solana_rules(
    client: httpx.AsyncClient,
    upstream: respx.MockRouter,
    api_key: str,
    token: dict[str, Any],
    expected_flags: list[tuple[str, str]],
    verdict: str,
    fee_pct: float | None,
) -> None:
    body = await scan_solana(client, upstream, api_key, **token)

    assert [(f["code"], f["severity"]) for f in body["flags"]] == expected_flags
    assert body["verdict"] == verdict
    assert body["transfer_fee_pct"] == fee_pct
    assert body["buy_tax_pct"] is None and body["sell_tax_pct"] is None


async def test_pt14b_all_solana_flags_keep_table_order(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    body = await scan_solana(
        client,
        upstream,
        api_key,
        non_transferable="1",
        default_account_state="2",
        transfer_fee=helpers.solana_fee("0.25"),
        balance_mutable_authority=helpers.active_authority(),
        mintable=helpers.active_authority(),
        freezable=helpers.active_authority(),
        closable=helpers.active_authority(),
        transfer_fee_upgradable=helpers.active_authority(),
        transfer_hook=[{"address": helpers.SOLANA_WALLET}],
    )

    assert body["verdict"] == "REJECT"
    assert codes(body) == [
        "NON_TRANSFERABLE",
        "DEFAULT_ACCOUNT_FROZEN",
        "HIGH_TRANSFER_FEE",
        "BALANCE_MUTABLE",
        "MINTABLE",
        "FREEZABLE",
        "CLOSABLE",
        "TRANSFER_FEE_UPGRADABLE",
        "TRANSFER_HOOK",
    ]


async def test_pt15_trusted_solana_token_ignores_authority_flags(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    body = await scan_solana(
        client,
        upstream,
        api_key,
        trusted_token=1,
        balance_mutable_authority=helpers.active_authority(),
        mintable=helpers.active_authority(),
        freezable=helpers.active_authority(),
    )

    assert body["trusted"] is True
    assert body["verdict"] == "SAFE"
    assert codes(body) == ["BALANCE_MUTABLE", "MINTABLE", "FREEZABLE"]


async def test_pt15b_trusted_solana_token_with_blocking_flag_is_rejected(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    body = await scan_solana(client, upstream, api_key, trusted_token=1, non_transferable="1")

    assert body["trusted"] is True
    assert body["verdict"] == "REJECT"


# --------------------------------------------------------------------------- respuestas escasas


async def test_pt16_sparse_base_response_yields_nulls_and_no_flags(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    mock_goplus_base(
        upstream,
        {"token_name": "", "holder_count": "muchos", "total_supply": "", "transfer_tax": "", "is_proxy": ""},
    )

    response = await client.post(ROUTE, json=BASE_BODY, headers={"X-API-Key": api_key})

    assert response.status_code == 200
    body = response.json()
    assert body["token_name"] is None
    assert body["token_symbol"] is None
    assert body["holder_count"] is None
    assert body["total_supply"] is None
    assert body["buy_tax_pct"] is None and body["sell_tax_pct"] is None
    assert body["trusted"] is False
    assert body["flags"] == []
    assert body["verdict"] == "SAFE"


async def test_pt16b_sparse_solana_response_yields_nulls_and_no_flags(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    mock_goplus_solana(
        upstream,
        {"metadata": {"name": "", "symbol": ""}, "transfer_fee": {}, "mintable": "1", "transfer_hook": None},
    )

    response = await client.post(ROUTE, json=SOLANA_BODY, headers={"X-API-Key": api_key})

    assert response.status_code == 200
    body = response.json()
    assert body["token_name"] is None and body["token_symbol"] is None
    assert body["holder_count"] is None and body["total_supply"] is None
    assert body["transfer_fee_pct"] is None
    assert body["flags"] == []
    assert body["verdict"] == "SAFE"


@pytest.mark.parametrize(
    ("holder_count", "total_supply", "expected_holders", "expected_supply"),
    [
        (1234, 1000000, 1234, "1000000"),
        (" 77 ", " 12.5 ", 77, "12.5"),
        (-5, 2.5, None, "2.5"),
        (True, False, None, None),
        (12.0, None, None, None),
    ],
)
async def test_pt16c_counts_and_supply_accept_numbers_but_not_other_types(
    client: httpx.AsyncClient,
    upstream: respx.MockRouter,
    api_key: str,
    holder_count: Any,
    total_supply: Any,
    expected_holders: int | None,
    expected_supply: str | None,
) -> None:
    body = await scan_base(client, upstream, api_key, holder_count=holder_count, total_supply=total_supply)

    assert body["holder_count"] == expected_holders
    assert body["total_supply"] == expected_supply


async def test_pt17_request_id_matches_response_header(
    client: httpx.AsyncClient, upstream: respx.MockRouter, api_key: str
) -> None:
    mock_goplus_base(upstream)

    first = await client.post(ROUTE, json=BASE_BODY, headers={"X-API-Key": api_key})
    second = await client.post(ROUTE, json=BASE_BODY, headers={"X-API-Key": api_key})

    assert first.json()["request_id"] == first.headers["X-Request-ID"]
    assert second.json()["request_id"] == second.headers["X-Request-ID"]
    assert first.json()["request_id"] != second.json()["request_id"]


# --------------------------------------------------------------------------- descubrimiento


async def test_pt18_mcp_manifest_exposes_scan_tool(client: httpx.AsyncClient) -> None:
    response = await client.get("/mcp/tools")

    assert response.status_code == 200
    tools = {tool["name"]: tool for tool in response.json()["tools"]}
    tool = tools["scan_pre_trade_risk"]
    assert tool["description"] == (
        "Escanea un token de Base o Solana con GoPlus Security y devuelve un veredicto "
        "SAFE, CAUTION o REJECT con las banderas de riesgo detectadas."
    )
    assert tool["method"] == "POST"
    assert tool["endpoint"] == ROUTE
    assert tool["price_usdc"] == "0.10"
    assert tool["credits"] == 2
    assert tool["networks"] == ["base", "solana"]
    schema = tool["inputSchema"]
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == ["network", "token_address"]
    assert set(schema["properties"]) == {"network", "token_address"}
    assert schema["properties"]["network"]["enum"] == ["base", "solana"]
    assert schema["properties"]["token_address"]["type"] == "string"


async def test_pt19_llms_txt_documents_the_endpoint(client: httpx.AsyncClient) -> None:
    response = await client.get("/llms.txt")

    assert response.status_code == 200
    text = response.text
    for fragment in (
        "POST /v1/pre-trade",
        "0.10 USDC",
        "2 créditos",
        "X-Payment-Tx",
        "X-API-Key",
        "base",
        "solana",
        "scan_pre_trade_risk",
        "curl",
        '"network"',
        '"token_address"',
    ):
        assert fragment in text, fragment


async def test_pt20_openapi_documents_contract_and_errors(client: httpx.AsyncClient) -> None:
    response = await client.get("/openapi.json")

    assert response.status_code == 200
    operation = response.json()["paths"][ROUTE]["post"]
    assert {"200", "401", "402", "404", "422", "429", "503"} <= set(operation["responses"])
    schemas = response.json()["components"]["schemas"]
    assert {"PreTradeRequest", "PreTradeResponse", "PaymentRequiredResponse", "ErrorResponse"} <= set(schemas)

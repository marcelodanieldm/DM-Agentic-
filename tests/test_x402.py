"""Pruebas del cobro x402 estándar (specs/26-x402-standard.spec.md)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from typing import Any

import httpx
import pytest
import respx

from src.ledger import Ledger
from src.services import x402_service
from tests import helpers
from tests.conftest import make_client
from tests.test_gateway import PAID_ROUTE, PAID_UNITS, PaidEnv, paid, post_paid  # noqa: F401

TIMEOUT = httpx.ReadTimeout("timeout")


def headers(payload: Any) -> dict[str, str]:
    return {"PAYMENT-SIGNATURE": helpers.encode(payload)}


@pytest.mark.parametrize(("network", "tx"), [("base", helpers.BASE_TX), ("solana", helpers.SOLANA_SIG)])
async def test_x01_valid_payment_is_verified_settled_and_recorded(
    paid: PaidEnv, upstream: respx.MockRouter, network: str, tx: str
) -> None:
    facilitator = helpers.Facilitator(upstream, tx=tx)

    response = await post_paid(paid.build(), helpers.payment_headers(PAID_UNITS, network))

    assert response.status_code == 200 and response.json()["method"] == "x402_usdc"
    expected = {
        "x402Version": 2,
        "paymentPayload": helpers.payment_payload(PAID_UNITS, network),
        "paymentRequirements": helpers.payment_option(network, PAID_UNITS),
    }
    for route in (facilitator.verify, facilitator.settle):
        assert route.call_count == 1 and json.loads(route.calls.last.request.content) == expected
    receipt = helpers.decode(response.headers["PAYMENT-RESPONSE"])
    assert receipt == {
        "success": True, "transaction": tx, "network": helpers.CAIP2[network], "payer": helpers.OTHER_WALLET
    }
    assert helpers.charges(paid.db_path) == [
        {"route": PAID_ROUTE, "method": "x402_usdc", "client": None, "amount_usd": 0.25, "tx_ref": tx}
    ]


async def test_x02_public_transaction_no_longer_pays(paid: PaidEnv, upstream: respx.MockRouter) -> None:
    """El hash de una transferencia ajena o vieja a la billetera ya no sirve para pagar."""
    facilitator = helpers.Facilitator(upstream)

    response = await post_paid(paid.build(), {"X-Payment-Tx": f"base:{helpers.BASE_TX}"})

    assert response.status_code == 402 and response.json()["error"] == "payment_method_retired"
    assert paid.calls == 0 and not facilitator.verify.called


async def test_x03_same_authorization_pays_once(paid: PaidEnv, upstream: respx.MockRouter) -> None:
    application = paid.build()
    facilitator = helpers.Facilitator(upstream)
    upper = helpers.payment_payload(PAID_UNITS)
    upper["payload"]["authorization"]["nonce"] = "0x" + "A1" * 32
    upper["payload"]["signature"] = "0x" + "77" * 65

    first = await post_paid(application, helpers.payment_headers(PAID_UNITS))
    second = await post_paid(application, helpers.payment_headers(PAID_UNITS))
    third = await post_paid(application, headers(upper))

    assert first.status_code == 200
    for response in (second, third):
        assert response.status_code == 402 and response.json()["error"] == "payment_already_used"
    assert facilitator.verify.call_count == 1 and paid.calls == 1


async def test_x03b_solana_signature_slots_do_not_change_the_fingerprint(
    paid: PaidEnv, upstream: respx.MockRouter
) -> None:
    import base64

    application = paid.build()
    helpers.Facilitator(upstream, tx=helpers.SOLANA_SIG)
    altered = helpers.payment_payload(PAID_UNITS, "solana")
    raw = bytearray(base64.b64decode(altered["payload"]["transaction"]))
    raw[5] ^= 0xFF
    altered["payload"]["transaction"] = base64.b64encode(bytes(raw)).decode()

    first = await post_paid(application, helpers.payment_headers(PAID_UNITS, "solana"))
    second = await post_paid(application, headers(altered))

    assert first.status_code == 200
    assert second.status_code == 402 and second.json()["error"] == "payment_already_used"


async def test_x04_payment_used_meanwhile_or_repeated_transaction_is_not_served(
    paid: PaidEnv, upstream: respx.MockRouter
) -> None:
    application = paid.build()
    helpers.Facilitator(upstream)
    paid.mode = "steal_proof"
    stolen = await post_paid(application, helpers.payment_headers(PAID_UNITS))
    paid.mode = "ok"
    # Dos autorizaciones distintas que el facilitador dice haber liquidado con la misma transacción.
    one = await post_paid(application, helpers.payment_headers(PAID_UNITS, nonce="b2"))
    two = await post_paid(application, helpers.payment_headers(PAID_UNITS, nonce="c3"))

    assert one.status_code == 200
    for response in (stolen, two):
        assert response.status_code == 402 and response.json()["error"] == "payment_already_used"
        assert "value" not in response.json()
    assert len(helpers.charges(paid.db_path)) == 1


async def test_x05_simultaneous_requests_with_one_authorization_serve_one(
    paid: PaidEnv, upstream: respx.MockRouter
) -> None:
    application = paid.build()
    helpers.Facilitator(upstream)

    responses = await asyncio.gather(*(post_paid(application, helpers.payment_headers(PAID_UNITS)) for _ in range(5)))

    assert sorted(r.status_code for r in responses) == [200, 402, 402, 402, 402]
    assert len(helpers.charges(paid.db_path)) == 1


def _with(**changes: Any) -> dict[str, Any]:
    payment = helpers.payment_payload(PAID_UNITS)
    for path, value in changes.items():
        *parents, last = path.split("__")
        target = payment
        for parent in parents:
            target = target[parent]
        target[last] = value
    return payment


@pytest.mark.parametrize(
    "header",
    [
        "no-base64!",
        helpers.encode([]),
        helpers.encode({}),
        "A" * 16_385,
        helpers.encode(_with(x402Version=1)),
        helpers.encode(_with(accepted="texto")),
        helpers.encode(_with(accepted__scheme="upto")),
        helpers.encode(_with(accepted__network="eip155:1")),
        helpers.encode(_with(accepted__amount="1")),
        helpers.encode(_with(accepted__payTo=helpers.OTHER_WALLET)),
        helpers.encode(_with(accepted__asset=helpers.OTHER_WALLET)),
        helpers.encode(_with(payload__authorization=None)),
        helpers.encode(_with(payload__signature=None)),
        helpers.encode(_with(payload__authorization__to=helpers.OTHER_WALLET)),
        helpers.encode(_with(payload__authorization__value="1")),
        helpers.encode(_with(payload__authorization__nonce="0x1")),
        helpers.encode({**helpers.payment_payload(PAID_UNITS, "solana"), "payload": {"transaction": "AA=="}}),
        helpers.encode({**helpers.payment_payload(PAID_UNITS, "solana"), "payload": {}}),
    ],
)
async def test_x06_malformed_or_altered_payment_is_rejected_locally(
    paid: PaidEnv, upstream: respx.MockRouter, header: str
) -> None:
    facilitator = helpers.Facilitator(upstream)

    response = await post_paid(paid.build(), {"PAYMENT-SIGNATURE": header})

    assert response.status_code == 402 and response.json()["error"] == "invalid_payment_proof"
    assert not facilitator.verify.called and paid.calls == 0


async def test_x07_payment_rejected_by_the_facilitator_does_not_run(paid: PaidEnv, upstream: respx.MockRouter) -> None:
    facilitator = helpers.Facilitator(upstream, valid=False)

    response = await post_paid(paid.build(), helpers.payment_headers(PAID_UNITS))

    assert response.status_code == 402 and response.json()["error"] == "payment_not_valid"
    assert "PAYMENT-REQUIRED" in response.headers
    assert paid.calls == 0 and not facilitator.settle.called


@pytest.mark.parametrize(
    "outcome",
    [
        TIMEOUT,
        httpx.ConnectError("sin red"),
        httpx.Response(500, text="error"),
        httpx.Response(429, json={"error": "limit"}),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json=["lista"]),
        httpx.Response(500, json={"isValid": True}),
    ],
)
async def test_x08_verify_outage_returns_503_without_running(
    paid: PaidEnv, upstream: respx.MockRouter, outcome: Any
) -> None:
    facilitator = helpers.Facilitator(upstream)
    facilitator.verify.mock(side_effect=lambda request: (_ for _ in ()).throw(outcome) if isinstance(outcome, Exception)
                            else outcome)

    response = await post_paid(paid.build(), helpers.payment_headers(PAID_UNITS))

    assert response.status_code == 503 and response.json()["error"] == "payment_verification_unavailable"
    assert paid.calls == 0 and helpers.charges(paid.db_path) == []


async def test_x09_failed_endpoint_is_not_settled_and_payment_can_be_retried(
    paid: PaidEnv, upstream: respx.MockRouter
) -> None:
    application = paid.build()
    facilitator = helpers.Facilitator(upstream)
    paid.mode = "upstream"
    failed = await post_paid(application, helpers.payment_headers(PAID_UNITS))
    invalid = await post_paid(application, helpers.payment_headers(PAID_UNITS), body={"value": "texto"})
    settled_before = facilitator.settle.call_count
    paid.mode = "ok"
    retried = await post_paid(application, helpers.payment_headers(PAID_UNITS))

    assert (failed.status_code, invalid.status_code, settled_before) == (503, 422, 0)
    assert retried.status_code == 200
    assert len(helpers.charges(paid.db_path)) == 1


async def test_x10_rejected_settlement_withholds_the_answer(paid: PaidEnv, upstream: respx.MockRouter) -> None:
    facilitator = helpers.Facilitator(upstream)
    facilitator.settle.mock(
        return_value=httpx.Response(200, json={"success": False, "errorReason": "insufficient_funds", "transaction": ""})
    )

    response = await post_paid(paid.build(), helpers.payment_headers(PAID_UNITS))

    assert response.status_code == 402 and response.json()["error"] == "payment_settlement_failed"
    assert "value" not in response.json()
    assert helpers.decode(response.headers["PAYMENT-RESPONSE"])["errorReason"] == "insufficient_funds"
    assert helpers.charges(paid.db_path) == []


@pytest.mark.parametrize("outcome", [httpx.ConnectError("sin red"), httpx.Response(402, json={"error": "sin cupo"})])
async def test_x11_settlement_that_never_started_returns_503(
    paid: PaidEnv, upstream: respx.MockRouter, outcome: Any
) -> None:
    facilitator = helpers.Facilitator(upstream)
    if isinstance(outcome, Exception):
        facilitator.settle.mock(side_effect=outcome)
    else:
        facilitator.settle.mock(return_value=outcome)

    response = await post_paid(paid.build(), helpers.payment_headers(PAID_UNITS))

    assert response.status_code == 503 and "value" not in response.json()
    assert helpers.charges(paid.db_path) == []


@pytest.mark.parametrize(
    "outcome",
    [
        TIMEOUT,
        httpx.Response(502, text="bad gateway"),
        httpx.Response(200, json={"success": False, "errorReason": "settlement_pending", "transaction": "0x1"}),
    ],
)
async def test_x12_unconfirmed_settlement_is_served_once(
    paid: PaidEnv, upstream: respx.MockRouter, outcome: Any
) -> None:
    """Puede que el cliente ya haya pagado: recibe su respuesta y la autorización queda usada."""
    application = paid.build()
    facilitator = helpers.Facilitator(upstream)
    if isinstance(outcome, Exception):
        facilitator.settle.mock(side_effect=outcome)
    else:
        facilitator.settle.mock(return_value=outcome)

    first = await post_paid(application, helpers.payment_headers(PAID_UNITS))
    second = await post_paid(application, helpers.payment_headers(PAID_UNITS))

    assert first.status_code == 200 and "PAYMENT-RESPONSE" not in first.headers
    assert second.status_code == 402 and second.json()["error"] == "payment_already_used"
    assert [charge["tx_ref"] for charge in helpers.charges(paid.db_path)] == [None]


async def test_x13_paid_answer_is_delivered_even_if_the_ledger_fails(
    paid: PaidEnv, upstream: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    helpers.Facilitator(upstream)

    def broken(*args: Any, **kwargs: Any) -> bool:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(Ledger, "settle_x402", broken)
    response = await post_paid(paid.build(), helpers.payment_headers(PAID_UNITS))

    assert response.status_code == 200 and "PAYMENT-RESPONSE" in response.headers


async def test_x14_without_facilitator_only_credits_are_offered(paid: PaidEnv, upstream: respx.MockRouter) -> None:
    application = paid.build(x402_facilitator_url="")
    helpers.seed_api_key(paid.db_path, credits=10)

    unpaid = await post_paid(application)
    credits = await post_paid(application, {"X-API-Key": helpers.API_KEY})

    assert unpaid.status_code == 402 and unpaid.json()["accepts"] == []
    assert credits.status_code == 200


def supported(fee_payer: Any) -> httpx.Response:
    return httpx.Response(200, json={"kinds": [
        {"x402Version": 1, "scheme": "exact", "network": "solana", "extra": {"feePayer": "otro"}},
        {"x402Version": 2, "scheme": "exact", "network": helpers.CAIP2["base"]},
        {"x402Version": 2, "scheme": "exact", "network": helpers.CAIP2["solana"], "extra": {"feePayer": fee_payer}},
    ]})


async def test_x15_fee_payer_comes_from_the_facilitator_and_is_cached(
    paid: PaidEnv, upstream: respx.MockRouter
) -> None:
    application = paid.build()
    application.state.fee_payers = x402_service.FeePayerCache()
    route = upstream.get(f"{helpers.FACILITATOR}/supported").mock(return_value=supported(helpers.FEE_PAYER))

    bodies = [(await post_paid(application)).json() for _ in range(2)]

    assert route.call_count == 1
    assert all(body["accepts"][1]["extra"] == {"feePayer": helpers.FEE_PAYER} for body in bodies)


@pytest.mark.parametrize("outcome", [TIMEOUT, httpx.Response(500), httpx.Response(200, json=[]), supported("no-válido")])
async def test_x16_without_fee_payer_solana_is_not_offered(
    paid: PaidEnv, upstream: respx.MockRouter, outcome: Any
) -> None:
    application = paid.build()
    application.state.fee_payers = x402_service.FeePayerCache()
    route = upstream.get(f"{helpers.FACILITATOR}/supported")
    route.mock(side_effect=outcome) if isinstance(outcome, Exception) else route.mock(return_value=outcome)

    response = await post_paid(application)

    assert response.status_code == 402
    assert [option["network"] for option in response.json()["accepts"]] == [helpers.CAIP2["base"]]


async def test_x17_fee_payer_survives_a_facilitator_outage(paid: PaidEnv, upstream: respx.MockRouter) -> None:
    application = paid.build()
    application.state.fee_payers.set(helpers.FEE_PAYER, ttl=-1)
    upstream.get(f"{helpers.FACILITATOR}/supported").mock(side_effect=TIMEOUT)

    assert len((await post_paid(application)).json()["accepts"]) == 2


async def test_x18_credits_never_wait_for_the_facilitator(paid: PaidEnv, upstream: respx.MockRouter) -> None:
    application = paid.build()
    application.state.fee_payers = x402_service.FeePayerCache()
    helpers.seed_api_key(paid.db_path, credits=10)

    # `upstream` rechaza cualquier llamada externa sin mock.
    assert (await post_paid(application, {"X-API-Key": helpers.API_KEY})).status_code == 200


async def test_x19_402_headers_fit_common_clients(client: httpx.AsyncClient) -> None:
    response = await client.post("/v1/pre-trade", json={})
    assert response.status_code == 402 and len(response.headers["PAYMENT-REQUIRED"]) < 8190


async def test_x21_robots_and_sitemap(app: Any) -> None:
    async with make_client(app) as http:
        robots = await http.get("/robots.txt")
        sitemap = await http.get("/sitemap.xml")
        assert "Sitemap: https://agentic.dmglobal.tech/sitemap.xml" in robots.text and "Disallow" not in robots.text
        assert sitemap.headers["content-type"].startswith("application/xml")
        paths = [part.split("</loc>")[0] for part in sitemap.text.split("https://agentic.dmglobal.tech")[1:]]
        assert {"/", "/es", "/qa", "/ready/pt", "/llms.txt"} <= set(paths) and len(paths) == len(set(paths))
        for path in paths:
            assert (await http.get(path)).status_code == 200, path


async def test_x22_unknown_store_has_its_own_message(client: httpx.AsyncClient) -> None:
    response = await client.get("/v1/commerce/search", params={"store": "no-existe"})
    assert response.status_code == 404
    assert response.json()["error"] == "store_not_found" and "store" in response.json()["message"]

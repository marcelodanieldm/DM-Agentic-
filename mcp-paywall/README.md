# dm-paywall

Charge per tool call on your MCP server, or per page an AI agent reads. [Leer en español](README.es.md).

`dm-paywall` sits in front of any Streamable HTTP MCP server written in Python and charges each paid tool call in one of three ways:

- **x402 USDC** on Base or Solana. Any standard x402 v2 client works: the agent signs a payment for your wallet and the exact price, a facilitator settles it on-chain after the call succeeds, and you never handle private keys.
- **Prepaid credit keys** you issue from the command line, sent as `X-API-Key` or `Authorization: Bearer`.
- **Polar license keys.** A customer buys a credit pack on Polar; the first time their license key is used it is validated with Polar and loaded with credits.

The charge is made only when the tool returns a result that is not an error. Every charge is recorded per tool, so you can see calls and revenue by tool.

It is the payment layer of [DM Agentic Hub](https://agentic.dmglobal.tech), extracted so you can use it on your own server. MIT license.

## Install

```
pip install "git+https://github.com/marcelodanieldm/DM-Agentic-.git#subdirectory=mcp-paywall"
```

Python 3.11 or later. The only dependency is `httpx`.

## Five lines on an MCP server

```python
from mcp.server.mcpserver import MCPServer   # official SDK 2.x (FastMCP in 1.x)
from dm_paywall import Paywall, PaywallConfig, PaywallMiddleware

server = MCPServer("weather")

@server.tool()
def forecast(city: str) -> str:
    return f"Sunny in {city}."

paywall = Paywall(
    PaywallConfig(db_path="paywall.db", base_wallet="0xYourBaseWallet"),
    prices={"forecast": ("0.01", 1)},   # 0.01 USDC or 1 credit per call
)
app = PaywallMiddleware(server.streamable_http_app(json_response=True), paywall)
# uvicorn module:app
```

Tools that are not in `prices` stay free. A full example is in `examples/mcpserver_paid.py`.

## What the agent sees

- `tools/list`: each priced tool's description ends with `Price: 0.01 USDC per call (x402) or 1 credit.`
- A paid call without valid payment returns a tool result with `isError: true` and the x402 `PaymentRequired` object in `structuredContent`. The second text block adds `message`, `amount_usdc`, `credits_required` and `checkout_url` if you set one.
- The agent pays in `_meta["x402/payment"]` or in the `PAYMENT-SIGNATURE` header. The receipt comes back in `_meta["x402/payment-response"]` and in `PAYMENT-RESPONSE`.
- An unknown API key or an outage returns a JSON-RPC error with code `402`.

Error codes: `payment_required`, `invalid_api_key`, `insufficient_credits`, `invalid_payment_proof`, `payment_already_used`, `payment_not_valid`, `payment_settlement_failed`, `payment_method_retired`, `payment_verification_unavailable`.

## Keys and usage

```
dm-paywall --db paywall.db keys issue --client "Acme" --credits 1000
dm-paywall --db paywall.db keys add --key pw_... --credits 500
dm-paywall --db paywall.db keys disable --key pw_...
dm-paywall --db paywall.db usage --since 2026-12-01
```

Keys are stored as SHA-256 hashes only; the plain key is shown once, when it is issued.

## Without the middleware

```python
charge = await paywall.authorize("forecast", api_key=key)      # raises PaymentRequired
result = do_the_work()
error = await paywall.settle(charge)                            # charge only after success; if error, do not deliver
# or in one step:
result = await paywall.call("forecast", do_the_work, api_key=key)
```

## Configuration

| Field | Default | Use |
|---|---|---|
| `db_path` | `paywall.db` | SQLite file |
| `base_wallet`, `solana_wallet` | empty | Your USDC wallets. Empty disables that network |
| `facilitator_url` | `https://facilitator.payai.network` | Checks and settles x402 payments. Empty turns x402 off. Must be `https` |
| `checkout_url` | none | Where a human can buy credits |
| `polar_organization_id`, `polar_benefit_id`, `polar_credits` | empty, 1000 | Polar license keys |
| `internal_token` | empty | `X-Internal-Token` for calls already paid elsewhere (not charged) |

## Limits

- Streamable HTTP only; stdio has no headers to carry payment.
- Paid calls are answered in one piece, so progress notifications arrive with the result.
- Paid tools cannot be called inside a JSON-RPC batch.
- x402 v2 only, scheme `exact`, USDC on Base or Solana.
- The default facilitator, PayAI, is free for its first 1,000 credits and then asks for an API key, which this version does not send. Paid x402 calls answer `payment_verification_unavailable` when the quota runs out; credit keys keep working.
- If a settlement cannot be confirmed, the result is delivered and the charge is stored without a transaction. Reconcile those: `SELECT * FROM paywall_charges WHERE method = 'x402' AND tx_ref IS NULL`.
- SQLite fits one server process. For several replicas, put the ledger behind a shared database.

## Pay per read for publishers and creators

`PayPerReadMiddleware` works on any ASGI site (FastAPI, Starlette, Django). People and regular search crawlers read for free; AI agents pay per page.

```python
from dm_paywall import Paywall, PaywallConfig, PayPerReadMiddleware

paywall = Paywall(PaywallConfig(base_wallet="0xYOUR_WALLET"), {"read": "0.01", "premium": "0.05"})
app = PayPerReadMiddleware(app, paywall, prices_by_prefix={"/": "read", "/reports": "premium"})
```

- A caller counts as an agent if it sends `X-API-Key`, `PAYMENT-SIGNATURE` or `Signature-Agent`, or if its User-Agent belongs to a known agent (GPTBot, ChatGPT-User, ClaudeBot, PerplexityBot and others; change the list with `agent_patterns`).
- Without payment it gets `402` with the price, the wallet and how to pay. With payment it gets the page and is charged only if the response is 2xx; the response carries `X-Paywall-Charged`.
- `robots.txt`, `llms.txt`, `llms-full.txt`, `sitemap.xml` and `favicon.ico` are always free, so agents can find the terms.
- Only `GET` and `HEAD` are charged.

## Upgrading from 0.2

Upgrade as soon as you can: before 0.3 a payment was proven with a public transaction hash that was not tied to whoever paid.

- `X-Payment-Tx` is retired and answers `payment_method_retired`.
- `paywall.settle()` and `paywall.terms()` are now async, and `payment_tx=` is now `payment=`.
- `base_rpc_url`, `solana_rpc_url` and `rpc_timeout` are gone; see `facilitator_url` and `polar_timeout`.
- The database is upgraded on start. Keys and credits stay as they are.

## Setup service

DM Global installs it on your server, connects your wallets and Polar, and sets prices with you, for a fixed 800 USD. Write through [dmglobal.tech](https://dmglobal.tech).

## Tests

```
pip install -e ".[test]" && pytest
```

# dm-paywall

Charge per tool call on your MCP server, or per page an AI agent reads. [Leer en español](README.es.md).

`dm-paywall` sits in front of any Streamable HTTP MCP server written in Python and charges each paid tool call in one of three ways:

- **x402 USDC** on Base or Solana. The agent pays your wallet and sends the transaction as `X-Payment-Tx: base:<tx_hash>` or `solana:<signature>`. The payment is checked on-chain and each proof works once.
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
- A paid call without valid payment returns a JSON-RPC error with code `402`. Its `data` carries the terms: `error`, `message`, `amount_usdc`, `credits_required`, `accepts` (network, USDC contract, wallet, amount) and `checkout_url` if you set one.

Error codes: `payment_required`, `invalid_api_key`, `insufficient_credits`, `invalid_payment_proof`, `payment_already_used`, `payment_not_confirmed`, `payment_verification_unavailable`.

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
paywall.settle(charge)                                          # charge only after success
# or in one step:
result = await paywall.call("forecast", do_the_work, api_key=key)
```

## Configuration

| Field | Default | Use |
|---|---|---|
| `db_path` | `paywall.db` | SQLite file |
| `base_wallet`, `solana_wallet` | empty | Your USDC wallets. Empty disables that network |
| `base_rpc_url`, `solana_rpc_url` | public nodes | Use your own RPC in production |
| `checkout_url` | none | Where a human can buy credits |
| `polar_organization_id`, `polar_benefit_id`, `polar_credits` | empty, 1000 | Polar license keys |
| `internal_token` | empty | `X-Internal-Token` for calls already paid elsewhere (not charged) |

## Limits

- Streamable HTTP only; stdio has no headers to carry payment.
- Paid calls are answered in one piece, so progress notifications arrive with the result.
- Paid tools cannot be called inside a JSON-RPC batch.
- A payment over the price is accepted and the difference is not refunded.
- SQLite fits one server process. For several replicas, put the ledger behind a shared database.

## Pay per read for publishers and creators

`PayPerReadMiddleware` works on any ASGI site (FastAPI, Starlette, Django). People and regular search crawlers read for free; AI agents pay per page.

```python
from dm_paywall import Paywall, PaywallConfig, PayPerReadMiddleware

paywall = Paywall(PaywallConfig(base_wallet="0xYOUR_WALLET"), {"read": "0.01", "premium": "0.05"})
app = PayPerReadMiddleware(app, paywall, prices_by_prefix={"/": "read", "/reports": "premium"})
```

- A caller counts as an agent if it sends `X-API-Key`, `X-Payment-Tx` or `Signature-Agent`, or if its User-Agent belongs to a known agent (GPTBot, ChatGPT-User, ClaudeBot, PerplexityBot and others; change the list with `agent_patterns`).
- Without payment it gets `402` with the price, the wallet and how to pay. With payment it gets the page and is charged only if the response is 2xx; the response carries `X-Paywall-Charged`.
- `robots.txt`, `llms.txt`, `llms-full.txt`, `sitemap.xml` and `favicon.ico` are always free, so agents can find the terms.
- Only `GET` and `HEAD` are charged.

## Setup service

DM Global installs it on your server, connects your wallets and Polar, and sets prices with you, for a fixed 800 USD. Write through [dmglobal.tech](https://dmglobal.tech).

## Tests

```
pip install -e ".[test]" && pytest
```

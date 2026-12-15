# Deployment

DM Agentic is published behind the Traefik instance already running on VPS `2199232`. The app does not bind ports 80 or 443.

Public domain: `agentic.dmglobal.tech`.

## Required GitHub secrets

- `VPS_HOST`: `179.236.84.75`
- `VPS_USER`: `root`
- `VPS_SSH_KEY`: private deployment key in OpenSSH format.
- `VPS_KNOWN_HOSTS`: output of `ssh-keyscan -H 179.236.84.75`.
- `DOMAIN`: `agentic.dmglobal.tech`
- `TRAEFIK_NETWORK`: existing Docker network the app joins. It is declared as external, so the deploy fails without creating a container if it does not exist. Default: `traefik-proxy`.
- `TRAEFIK_ENTRYPOINT`: Traefik HTTPS entrypoint. Default: `websecure`.
- `TRAEFIK_CERTRESOLVER`: Traefik certificate resolver. Default: `letsencrypt`.
- `GEMINI_API_KEY`
- `WALLET_USDC_BASE`
- `WALLET_USDC_SOLANA`
- `LEMON_SQUEEZY_WEBHOOK_SECRET`
- `CROSSMINT_WEBHOOK_SECRET`
- `RESEND_API_KEY`
- `EMAIL_FROM`
- `PAYMENT_ALERT_EMAIL`, `POLAR_WEBHOOK_SECRET`, `MERCADOPAGO_WEBHOOK_SECRET`, `MERCADOPAGO_ACCESS_TOKEN` (optional, see "Payment alerts by email")

Traefik on this VPS runs with host networking, so it is not attached to any Docker network: it reaches the app through the container's address on `TRAEFIK_NETWORK`. Confirm that network exists before deploying:

```bash
docker network ls --format '{{.Name}}'
```

If `traefik-proxy` is not listed, set `TRAEFIK_NETWORK` to a network that is.

## What the image runs

The image contains only `src/` and `llms.txt` and starts the Core Gateway:

```bash
FORWARDED_ALLOW_IPS='*' uvicorn src.gateway:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers
```

`agentic_gateway_starter.py` is no longer deployed. Forwarded headers are trusted because the container publishes no ports and is reachable only through Traefik; the rate limiter needs them to see the real client IP.

Settings are read from environment variables (see `specs/00-core-gateway.spec.md`, section 3.1). If `GEMINI_API_KEY` is empty, `/v1/audit-llm` (except its local PII check) and `/v1/tourism/china-adapt` answer `503` without charging; if `LEMON_SQUEEZY_WEBHOOK_SECRET` is empty, the Lemon Squeezy webhook answers `503`; if `CROSSMINT_WEBHOOK_SECRET` is empty, the Crossmint webhook answers `503`.
`GEMINI_MODEL` defaults to `gemini-3.1-flash-lite` and `deploy.yml` does not override it. Google retires models by name: when that happens the two Gemini routes answer `503` until `GEMINI_MODEL` is changed. List the models your key can use with:

```bash
curl -s "https://generativelanguage.googleapis.com/v1beta/models?pageSize=200" -H "x-goog-api-key: $GEMINI_API_KEY" | grep '"name"'
```

## Health checks and agent discovery

- `GET /health` is public and free. It pings SQLite and returns `{"status": "ok", "version": "1.19.0"}`, or `503` with `database_unavailable` if the database cannot be read. Use it as the container and Traefik health check.
- `GET /.well-known/mcp.json` is the MCP server card. Submit this URL to MCP directories.
- `POST /mcp` is the MCP endpoint (JSON-RPC 2.0, Streamable HTTP, protocol `2025-06-18`). It is hidden from OpenAPI and documented in `llms.txt`. Verify it after each deploy:

```bash
curl -s https://agentic.dmglobal.tech/health
curl -s -X POST https://agentic.dmglobal.tech/mcp -H 'Content-Type: application/json' -H 'MCP-Protocol-Version: 2025-06-18' -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

## ERC-8004 agent identity

The gateway serves its ERC-8004 registration file at `https://agentic.dmglobal.tech/.well-known/agent-registration.json` (`specs/09-erc8004-identity.spec.md`). To register the agent (on Ethereum mainnet, `ERC8004_CHAIN_ID=1`; the registry has the same address on Base), the owner calls `register(string agentURI)` on the Identity Registry `0x8004A169FB4a3325136EB29fA0ceB6D2e539a432` from the project wallet, with that URL as `agentURI`. Then store the minted `agentId` as the repository variable `ERC8004_AGENT_ID` and redeploy, so the file lists the on-chain registration.

Registered on 2026-12-11: agentId **56903** on Ethereum mainnet (`eip155:1:0x8004A169FB4a3325136EB29fA0ceB6D2e539a432`), owner `0xB3C8C4277B49b735549fA188fFAc043e0A95477A`, transaction `0x29bffbead6bba979ff5e7d791c8c629dc3f1e0bb249d926ba48b67aa05f5876b`. Repository variables: `ERC8004_AGENT_ID=56903`, `ERC8004_CHAIN_ID=1`.

## Virtuals ACP seller

The `acp-seller` service (`acp-seller/`, `specs/11-acp-seller.spec.md`) sells `pre_trade_scan` (0.10 USDC), `agent_trust_check` (0.05 USDC) and `deliverable_check` (0.02 USDC) on Virtuals ACP, and acts as a third-party evaluator when a buyer names it and calls the gateway over the Docker network with `X-Internal-Token`. It needs:

- Repository variables `ACP_WALLET_ADDRESS` and `ACP_WALLET_ID` (agent page on app.virtuals.io, Signers tab).
- Repository secrets `ACP_SIGNER_PRIVATE_KEY` (+ Add Signer, Copy Key) and `INTERNAL_API_TOKEN` (any long random string; the gateway reads the same value).

Without them the service exits after three attempts and the gateway is unaffected.

## MCP registry

`server.json` describes the remote MCP server for the official registry (`registry.modelcontextprotocol.io`) as `io.github.marcelodanieldm/dm-agentic-hub`. The workflow `.github/workflows/publish-mcp.yml` publishes it with GitHub OIDC (no secret) whenever `server.json` changes on `main`. Bump `version` in `server.json` to publish an update. Directories such as PulseMCP read from the official registry.

## Sales page and checkout link

Browsers that open `https://agentic.dmglobal.tech/` get the sales page (`specs/07-landing-and-checkout.spec.md`); agents and `curl` keep getting the JSON status. Set two repository **variables** (Settings > Secrets and variables > Actions > Variables), not secrets:

- `CREDITS_CHECKOUT_URL`: the Polar checkout link of the 1000-credit product. It must start with `https://`. The page's buy buttons and the `checkout_url` field of every `402` use it. Without it, the buttons point to dmglobal.tech and `checkout_url` is `null`.
- `CREDITS_PACK_PRICE_USD`: the price shown on the page, e.g. `29`. Empty or `0` hides it. Keep it equal to the real checkout price.

## Selling prepaid credits with Polar

Card payments go through Polar (merchant of record; pays out to Argentina). See `specs/08-polar-license-keys.spec.md`.

1. In Polar, create a one-time product "DM Agentic Credits (1,000)" at the same price as `CREDITS_PACK_PRICE_USD`, with a **License Keys** benefit.
2. Store the organization ID as the repository variable `POLAR_ORGANIZATION_ID` and the benefit ID as `POLAR_BENEFIT_ID`. Both are public identifiers, not secrets.
3. Create a checkout link for the product and store it as `CREDITS_CHECKOUT_URL`. Redeploy.

The buyer's license key is their API key. The first paid call with it is validated against Polar's public validation endpoint and the key is registered with 1000 credits, once. No webhook or secret is needed. Refunds or revocations in Polar do not remove credits already granted.

## Selling prepaid credits with Lemon Squeezy (legacy)

Lemon Squeezy closed new store sign-ups on November 16, 2026 and stops processing payments on March 31, 2027. The webhook below still works for existing stores.


The buyer's API key is the license key that Lemon Squeezy issues and shows on the receipt; the gateway registers it with 1000 credits when it receives the `license_key_created` webhook (see `specs/05-fiat-webhook.spec.md`).

1. In the product, enable license key generation.
2. Create a webhook pointing to `https://agentic.dmglobal.tech/webhooks/payment`, subscribed to `license_key_created`, with a signing secret of your choice.
3. Store that same signing secret as the `LEMON_SQUEEZY_WEBHOOK_SECRET` repository secret and redeploy.
4. Buy the product in test mode and call a paid route with `X-API-Key: <license key>`. A test purchase grants real credits.

Refunds and disabled licenses do not revoke credits, and each purchase creates a separate key instead of topping up an existing one.

## Receiving Crossmint purchases

Crossmint signs its webhooks with Svix. The gateway verifies the `svix-signature` header on `POST /webhooks/payment` and answers `503` until the secret is set.

1. In the Crossmint console (Integrate > Webhooks), create an endpoint pointing to `https://agentic.dmglobal.tech/webhooks/payment`, subscribed to `orders.payment.succeeded`.
2. Copy its signing secret (it starts with `whsec_`) and store it as the `CROSSMINT_WEBHOOK_SECRET` repository secret.
3. Create a Resend account, verify the sending domain `dmglobal.tech` (DNS records from Resend), and create an API key. Store it as the `RESEND_API_KEY` repository secret. Store the sender as `EMAIL_FROM` (e.g. `DM Agentic <no-reply@dmglobal.tech>`).
4. Redeploy.

When a Crossmint order is paid, the gateway checks the order, emails the buyer a new `sk_live_...` key with 1000 credits through Resend, and stores the key hash. Each `orderId` is processed once. If Resend fails, the webhook answers `503` and Crossmint retries. Until `RESEND_API_KEY` is set, paid orders answer `503`.

## Payment alerts by email

Every payment the Hub receives sends a short email to `PAYMENT_ALERT_EMAIL` through Resend and is stored in the `ingresos` table (specs/25-payment-alerts.spec.md). Without `PAYMENT_ALERT_EMAIL` or `RESEND_API_KEY` the payments are still stored, but no email is sent.

| Source | How it arrives | Setup |
|---|---|---|
| x402 in USDC (Base, Solana) | Each settled call | Nothing beyond the two secrets above. Optional repository variable `PAYMENT_ALERT_MIN_USDC` skips emails for smaller payments (they are still stored). |
| Virtuals ACP | `acp-seller` reports each completed paid job to `POST /internal/payment-notice` with `INTERNAL_API_TOKEN` | Nothing extra. |
| Polar | `POST /webhooks/polar`, event `order.paid` | In Polar, Settings > Webhooks, add `https://agentic.dmglobal.tech/webhooks/polar` with the `order.paid` event, format Raw. Store its secret as `POLAR_WEBHOOK_SECRET`. |
| Mercado Pago | `POST /webhooks/mercadopago`, topic `payment` | In Mercado Pago Developers, Your integrations > Webhooks, add `https://agentic.dmglobal.tech/webhooks/mercadopago` with the Payments event. Store the signature secret as `MERCADOPAGO_WEBHOOK_SECRET` and the production access token as `MERCADOPAGO_ACCESS_TOKEN` (the gateway reads the payment to confirm it is approved). |

Store `PAYMENT_ALERT_EMAIL` as a secret, not a variable: the repository is public. Redeploy after adding them.

The SQLite database is kept in the named volume `agentic-data`, mounted at `/data`; `docker-compose.yml` sets `DATABASE_PATH=/data/agentic_gateway.db`. The prepaid API keys and the record of already-used payment proofs survive a redeploy as long as the volume is not removed (`docker compose down -v` or deleting the project's volumes erases them). Back it up with:

```bash
docker run --rm -v dm-agentic_agentic-data:/data -v "$PWD":/backup alpine cp /data/agentic_gateway.db /backup/
```

The volume name carries the Compose project name as a prefix (`dm-agentic` in `deploy.yml`); confirm it with `docker volume ls`.

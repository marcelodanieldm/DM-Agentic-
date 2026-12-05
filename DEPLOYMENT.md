# Deployment

DM Agentic is published behind the Traefik instance already running on VPS `2199232`. The app does not bind ports 80 or 443.

Public domain: `agentic.dmglobal.tech`.

## Required GitHub secrets

- `VPS_HOST`: `179.236.84.75`
- `VPS_USER`: `root`
- `VPS_SSH_KEY`: private deployment key in OpenSSH format.
- `VPS_KNOWN_HOSTS`: output of `ssh-keyscan -H 179.236.84.75`.
- `DOMAIN`: `agentic.dmglobal.tech`
- `TRAEFIK_NETWORK`: Docker network attached to the running Traefik container. Default: `traefik`.
- `TRAEFIK_ENTRYPOINT`: Traefik HTTPS entrypoint. Default: `websecure`.
- `TRAEFIK_CERTRESOLVER`: Traefik certificate resolver. Default: `letsencrypt`.
- `GEMINI_API_KEY`
- `WALLET_USDC_BASE`
- `WALLET_USDC_SOLANA`
- `LEMON_SQUEEZY_WEBHOOK_SECRET`

Confirm the Traefik network before the first deploy:

```bash
docker ps --filter name=traefik --format '{{.Names}}'
docker inspect "$(docker ps -qf name=traefik | head -n 1)" --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}}{{"\n"}}{{end}}'
```

Use that network name as `TRAEFIK_NETWORK`.

## What the image runs

The image contains only `src/` and `llms.txt` and starts the Core Gateway:

```bash
FORWARDED_ALLOW_IPS='*' uvicorn src.gateway:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers
```

`agentic_gateway_starter.py` is no longer deployed. Forwarded headers are trusted because the container publishes no ports and is reachable only through Traefik; the rate limiter needs them to see the real client IP.

Settings are read from environment variables (see `specs/00-core-gateway.spec.md`, section 3.1). If `GEMINI_API_KEY` is empty, `/v1/audit-llm` uses its deterministic engine; if `LEMON_SQUEEZY_WEBHOOK_SECRET` is empty, `/webhooks/payment` answers `503`.

The SQLite database is kept in the named volume `agentic-data`, mounted at `/data`; `docker-compose.yml` sets `DATABASE_PATH=/data/agentic_gateway.db`. The prepaid API keys and the record of already-used payment proofs survive a redeploy as long as the volume is not removed (`docker compose down -v` or deleting the project's volumes erases them). Back it up with:

```bash
docker run --rm -v dm-agentic_agentic-data:/data -v "$PWD":/backup alpine cp /data/agentic_gateway.db /backup/
```

The volume name carries the Compose project name as a prefix (`dm-agentic` in `deploy.yml`); confirm it with `docker volume ls`.

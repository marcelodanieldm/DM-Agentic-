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

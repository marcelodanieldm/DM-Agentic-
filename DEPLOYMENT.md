# Deployment

The application is deployed through GitHub Actions to a Linux VPS.

## Required GitHub secrets

- `VPS_HOST`: VPS IP address or hostname.
- `VPS_USER`: SSH user with Docker and sudo access.
- `VPS_SSH_KEY`: private deployment key in OpenSSH format.
- `VPS_KNOWN_HOSTS`: output of `ssh-keyscan -H <VPS_HOST>`.
- `DOMAIN`: public domain (for example `api.example.ai`) or `localhost`.
- `GEMINI_API_KEY`: Google AI Studio key.
- `WALLET_USDC_BASE`: public Base USDC wallet address.
- `WALLET_USDC_SOLANA`: public Solana USDC wallet address.
- `LEMON_SQUEEZY_WEBHOOK_SECRET`: Lemon Squeezy signing secret.

## VPS prerequisites

- Ubuntu/Debian.
- Docker Engine and Docker Compose plugin.
- TCP ports 80 and 443 open.
- DNS A/AAAA records for `DOMAIN` pointing to the VPS.
- A dedicated unprivileged SSH deployment account.

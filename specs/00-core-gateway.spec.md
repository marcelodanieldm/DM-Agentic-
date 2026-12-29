# Spec 00 — Core Gateway

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Módulo | `core_gateway` |
| Versión | 1.19.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Archivos | `src/config.py`, `src/errors.py`, `src/ledger.py`, `src/gateway.py`, `src/mcp_server.py`, `src/schemas/gateway.py`, `src/schemas/mcp.py`, `src/services/x402_service.py` |
| Pruebas | `tests/test_gateway.py`, `tests/test_mcp_server.py` |

**Propósito de negocio.** Único punto de entrada del Hub. Centraliza autenticación, cobro dual, rate-limiting y telemetría para que ningún módulo implemente lógica de cobro.

**Público consumidor.** Bots M2M que pagan por llamada en USDC, y empresas SaaS con créditos prepagos.

**Alcance.** Solo lo que necesitan los módulos de `/src/modules` (specs 01 a 04) y el webhook de pagos fiat (spec 05).

**Fuera de alcance.** `agentic_gateway_starter.py` no se modifica. Desde la versión 1.1.0 el `Dockerfile` ya no lo despliega: la imagen arranca `src.gateway`.

**Cambios en 1.1.0.** Rutas gratuitas (2.2), método de cobro `free` (3.2), variables de entorno de las specs 02, 03 y 05 (3.1) y arranque en contenedor.

**Cambios en 1.2.0.** Precios y rutas de las specs `02-module-guardrails`, `03-module-oracle-latam` y `04-module-tourism-esports` (2.2); el manifiesto MCP informa el método HTTP de cada herramienta (3.5); nuevas URLs de fuentes y modelo de Gemini por defecto (3.1); se elimina la tabla `auditorias_llm`, que la spec 02 nueva no usa.

**Cambios en 1.3.0.** Fusión con la propuesta "SPEC-00: Core Gateway Hub & Spoke" del usuario (2026-12-05). Se incorporan `GET /health` (2.1, 3.7), la desactivación de API keys con `is_active` (4.1, 4.3, 4.4), el timeout de 4 s para los nodos RPC (4.2) y el servidor MCP real en `POST /mcp` con `GET /.well-known/mcp.json` (sección 7). La sección 8 registra qué partes de la propuesta no se adoptaron y por qué.

**Cambios en 1.4.0.** La capa pública pasa al inglés según `specs/06-public-language.spec.md`: mensajes de error (tabla en la spec 06, sección 3), descripciones MCP, OpenAPI y `llms.txt`. Rutas, códigos `error`, precios y formato de pago no cambian. `SERVICE_VERSION` = `1.4.0`.

**Cambios en 1.5.0.** `GET /` devuelve la página de venta a los navegadores y `PaymentRequiredResponse` suma `checkout_url`, según `specs/07-landing-and-checkout.spec.md`. `SERVICE_VERSION` = `1.5.0`.

**Cambios en 1.6.0.** Una `X-API-Key` desconocida en una ruta paga se valida contra Polar y, si es una license key del producto de créditos, se da de alta con 1000 créditos (`specs/08-polar-license-keys.spec.md`). `SERVICE_VERSION` = `1.6.0`.

**Cambios en 1.7.0.** Rutas `GET /.well-known/agent-registration.json` y `GET /logo.svg` para la identidad ERC-8004 (`specs/09-erc8004-identity.spec.md`). `SERVICE_VERSION` = `1.7.0`.

**Cambios en 1.8.0.** Ruta paga `POST /v1/agent-trust` (0.05 USDC o 1 crédito, `specs/10-agent-trust.spec.md`) y variable `ETHEREUM_RPC_URL`. `SERVICE_VERSION` = `1.8.0`.

**Cambios en 1.9.0.** Autorización interna `X-Internal-Token` / `INTERNAL_API_TOKEN` (método `acp_escrow`) para los trabajos de Virtuals ACP, y servicio `acp-seller` (`specs/11-acp-seller.spec.md`). `SERVICE_VERSION` = `1.9.0`.

**Cambios en 1.10.0.** Rutas pagas `POST /v1/latam/tax-id` (0.02 USDC o 1 crédito), `GET /v1/latam/business-day` (0.01 USDC o 1 crédito) y `POST /v1/latam/counterparty` (0.08 USDC o 2 créditos), `specs/13-latam-verification.spec.md`. El oráculo baja a 0.05 USDC o 1 crédito. `SERVICE_VERSION` = `1.10.0`.

**Cambios en 1.11.0.** Las tres rutas de verificación de la spec 13 suman China (`CN`: Código Unificado de Crédito Social, feriados y días laborables compensatorios) e India (`IN`: GSTIN y PAN, feriados nacionales). Mismos precios. `SERVICE_VERSION` = `1.11.0`.

**Cambios en 1.12.0.** `POST /v1/latam/counterparty` agrega `fx_reference` para China e India (tasa de referencia del BCE vía Frankfurter, caché de una hora) y la variable `FRANKFURTER_BASE_URL`. `SERVICE_VERSION` = `1.12.0`.

**Cambios en 1.13.0.** Ruta paga `POST /v1/agent-ready` (0.10 USDC o 2 créditos, `specs/16-agent-ready.spec.md`). `SafeFetcher` acepta un tope de bytes propio y la opción de truncar en lugar de rechazar. `SERVICE_VERSION` = `1.13.0`.

**Cambios en 1.14.0.** Ruta paga `POST /v1/kya` (0.08 USDC o 2 créditos, spec 18) y suscripciones `POST/GET/DELETE /v1/watches` (100 créditos por vigilancia cada 30 días, solo `X-API-Key`, spec 19) con planificador dentro de la app (`WATCH_SCHEDULER_ENABLED`). Nuevo error `too_many_watches` (409). `SERVICE_VERSION` = `1.14.0`.

**Cambios en 1.15.0.** Rutas pagas `POST /v1/travel/booking-guard` (0.03 USDC o 1 crédito, spec 20) y `POST /v1/localize` (0.03 USDC o 1 crédito, spec 21). `generate_json` acepta `timeout_cap` (la traducción usa hasta 5 s). `SERVICE_VERSION` = `1.15.0`.

**Cambios en 1.16.0.** Ruta paga `POST /v1/spend/check` (0.01 USDC o 1 crédito, spec 22) y `GET /v1/spend/summary` (gratis, solo `X-API-Key`). Tabla `spend_log`. Nuevo error `invalid_query` (422). `SERVICE_VERSION` = `1.16.0`.

**Cambios en 1.17.0.** Ruta paga `POST /v1/commerce/catalog` (0.10 USDC o 2 créditos, spec 23), ruta gratuita `GET /v1/commerce/search` y páginas públicas `/stores/{slug}/llms.txt`, `/products.json` y `/catalog.jsonld`. Tabla `store_catalogs`. Errores nuevos `store_slug_taken` (409) y `no_valid_products` (422). `SERVICE_VERSION` = `1.17.0`.

**Cambios en 1.18.0.** Ruta paga `POST /v1/quality/report` (0.25 USDC o 5 créditos, spec 24). Nuevo error `no_conversations` (422). `SERVICE_VERSION` = `1.18.0`.

**Cambios en 1.19.0.** El pago en USDC pasa al estándar x402 v2 con facilitador y se retira `X-Payment-Tx`, según `specs/26-x402-standard.spec.md`. **Esa spec reemplaza todo lo que este documento dice sobre `X-Payment-Tx`, `invalid_payment_proof`, `payment_not_confirmed`, la verificación on-chain (4.2), la liquidación x402 (4.3), el cuerpo `402` (3.4) y x402 por MCP (7.3, 7.5).** Se elimina `SOLANA_RPC_URL` del gateway (la sigue usando `notifier`) y se agrega `X402_FACILITATOR_URL`. `SERVICE_VERSION` = `1.19.0`.

## 2. Interfaz HTTP & Monetización Dual

**Arranque local:** `uvicorn src.gateway:create_app --factory --port 8000`

**Arranque en el contenedor:** `uvicorn src.gateway:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers`, con la variable `FORWARDED_ALLOW_IPS=*`. La imagen contiene solo `src/` y `llms.txt`. Se confía en los headers de reenvío porque el contenedor no publica puertos: solo recibe tráfico de Traefik.

`create_app(settings=None, *, http_client=None)` crea su propio `httpx.AsyncClient` con `timeout = EXTERNAL_TIMEOUT_SECONDS` y sin seguir redirecciones; las pruebas pueden inyectar uno. Cada llamada externa pasa además el timeout de forma explícita.

### 2.1 Rutas propias (gratuitas, sin rate-limit)

| Método y ruta | Respuesta | Descripción |
|---|---|---|
| `GET /` | `HealthResponse` | Estado del servicio y tabla de precios. |
| `GET /health` | `LivenessResponse` | Comprueba la conexión a SQLite (ver 3.7). |
| `GET /llms.txt` | `text/plain` | Contenido literal del archivo `llms.txt` de la raíz del repositorio. |
| `GET /mcp/tools` | `McpToolsResponse` | Manifiesto de herramientas (ver 3.5). |
| `POST /mcp` | JSON-RPC 2.0 | Servidor MCP (sección 7). No aparece en `openapi.json`. |
| `GET /.well-known/mcp.json` | `McpServerCard` | Descripción del servidor MCP (ver 7.4). |
| `GET /openapi.json` | OpenAPI 3.1 | Generado por FastAPI. |

### 2.2 Cobro dual

Toda ruta bajo `/v1/` declara `Depends(verify_payment_or_credits)`, también las gratuitas. El precio no lo declara el módulo: se lee de la tabla `PRICING` de `src/gateway.py`, indexada por la ruta completa. Los routers de `/src/modules` declaran la ruta completa (`/v1/...`) y se montan sin prefijo.

| Ruta | Precio x402 | Créditos | Spec |
|---|---|---|---|
| `POST /v1/pre-trade` | 0.10 USDC | 2 | 01 |
| `POST /v1/audit-llm` | 0.03 USDC | 1 | `02-module-guardrails` |
| `GET /v1/oracle-latam` | 0.05 USDC | 1 | `03-module-oracle-latam` |
| `POST /v1/tourism/china-adapt` | 0.20 USDC | 4 | `04-module-tourism-esports` |
| `POST /v1/agent-trust` | 0.05 USDC | 1 | `10-agent-trust` |
| `POST /v1/latam/tax-id` | 0.02 USDC | 1 | `13-latam-verification` |
| `GET /v1/latam/business-day` | 0.01 USDC | 1 | `13-latam-verification` |
| `POST /v1/latam/counterparty` | 0.08 USDC | 2 | `13-latam-verification` |
| `POST /v1/agent-ready` | 0.10 USDC | 2 | `16-agent-ready` |
| `POST /v1/kya` | 0.08 USDC | 2 | `18-kya` |
| `POST /v1/travel/booking-guard` | 0.03 USDC | 1 | `20-booking-guard` |
| `POST /v1/localize` | 0.03 USDC | 1 | `21-localize` |
| `POST /v1/spend/check` | 0.01 USDC | 1 | `22-spend-limits` |
| `POST /v1/commerce/catalog` | 0.10 USDC | 2 | `23-agent-commerce` |
| `GET /v1/commerce/search` | Gratis | 0 | `23-agent-commerce` |
| `POST /v1/quality/report` | 0.25 USDC | 5 | `24-agent-quality` |
| `POST /v1/watches` | Solo créditos | 100 cada 30 días | `19-watches` |
| `POST /v1/travel-bridge` | Gratis | 0 | `04-travel-bridge` |

Una ruta que use la dependencia sin entrada en `PRICING` falla con `500 pricing_not_configured` (nunca se sirve gratis por omisión).

**Rutas gratuitas.** Una entrada de `PRICING` con precio `0` y `0` créditos declara la ruta como gratuita: se aplica el rate-limit, se ignoran `X-API-Key` y `X-Payment-Tx`, y no se escribe nada en `cobros`. Una entrada con solo uno de los dos valores en cero, o con algún valor negativo, es inválida y falla al definirla.

| Header | Formato | Uso |
|---|---|---|
| `X-API-Key` | Cadena opaca | Cliente prepago. Descuenta créditos. |
| `X-Payment-Tx` | `<network>:<tx_ref>` | Comprobante de una transferencia USDC ya confirmada. `network` ∈ `base`, `solana`. |

Formato de `tx_ref`:

- `base`: `^0x[0-9a-fA-F]{64}$`. Se normaliza a minúsculas antes de verificar y de registrar.
- `solana`: `^[1-9A-HJ-NP-Za-km-z]{64,88}$`. Sensible a mayúsculas.

Si llegan ambos headers, se usa `X-API-Key` y se ignora `X-Payment-Tx`.

Toda respuesta incluye el header `X-Request-ID`.

## 3. Contrato de Datos (Pydantic v2)

### 3.1 `Settings` (`pydantic-settings`, lee `.env`, ignora variables desconocidas)

| Variable | Tipo | Default | Validación |
|---|---|---|---|
| `WALLET_USDC_BASE` | `str` | `""` | Vacío = red no ofrecida. |
| `WALLET_USDC_SOLANA` | `str` | `""` | Vacío = red no ofrecida. |
| `BASE_RPC_URL` | `str` | `https://mainnet.base.org` | |
| `X402_FACILITATOR_URL` | `str` | `https://facilitator.payai.network` | `https` o vacío = sin x402 (spec 26). |
| `BASE_USDC_CONTRACT` | `str` | `0x833589fCD6eDb6E08f4c7C32D4f71b54bda02913` | |
| `SOLANA_USDC_MINT` | `str` | `EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v` | |
| `GOPLUS_BASE_URL` | `str` | `https://api.gopluslabs.io` | |
| `EXTERNAL_TIMEOUT_SECONDS` | `float` | `5.0` | `0 < x ≤ 5.0` |
| `RATE_LIMIT_PER_MINUTE` | `int` | `60` | `≥ 1` |
| `DATABASE_PATH` | `str` | `agentic_gateway.db` | |
| `GEMINI_API_KEY` | secreto | `""` | Vacío = las rutas que usan Gemini responden `503` sin cobro. |
| `GEMINI_MODEL` | `str` | `gemini-3.1-flash-lite` | `^[A-Za-z0-9._-]+$` |
| `GEMINI_BASE_URL` | `str` | `https://generativelanguage.googleapis.com` | |
| `DOLARAPI_BASE_URL` | `str` | `https://dolarapi.com` | |
| `DOLARAPI_BR_BASE_URL` | `str` | `https://br.dolarapi.com` | |
| `DOLARAPI_MX_BASE_URL` | `str` | `https://mx.dolarapi.com` | |
| `BINANCE_SPOT_BASE_URL` | `str` | `https://data-api.binance.vision` | |
| `LEMON_SQUEEZY_WEBHOOK_SECRET` | secreto | `""` | Vacío = webhook deshabilitado (spec 05). |

Ningún secreto tiene valor por defecto en el código. No existen API keys de demostración. Los secretos se declaran como `SecretStr` para que no aparezcan en representaciones ni en logs.

### 3.2 `PaymentContext` (lo que recibe el módulo)

| Campo | Tipo | Descripción |
|---|---|---|
| `request_id` | `str` | Identificador de la petición. |
| `method` | `"api_key_credits" \| "x402_usdc" \| "free"` | Vía de cobro autorizada. `free` solo en rutas gratuitas. |
| `route` | `str` | Ruta monetizada. |
| `price_usdc` | `Decimal` | Precio x402 de la ruta. |
| `credits` | `int` | Créditos de la ruta. |
| `client` | `str \| None` | Nombre del cliente prepago. |
| `network` | `"base" \| "solana" \| None` | Red del comprobante. |
| `tx_ref` | `str \| None` | Comprobante normalizado. |

`PaymentContext.billing()` devuelve `BillingInfo`:

| Campo | Tipo | Valor |
|---|---|---|
| `method` | `"api_key_credits" \| "x402_usdc" \| "free"` | |
| `amount_usdc` | `Decimal` | Precio si `x402_usdc`; `0` en los demás casos. |
| `credits_charged` | `int` | Créditos si `api_key_credits`; `0` en los demás casos. |

### 3.3 `ErrorResponse`

```json
{"error": "upstream_unavailable", "message": "The external source did not respond. Nothing was charged; try again.", "request_id": "5d0c9f6e2b7a4c1d8e3f0a9b6c5d4e3f"}
```

### 3.4 `PaymentRequiredResponse` (extiende `ErrorResponse`)

Los importes se serializan como cadena decimal exacta. `accepts` solo lista las redes con billetera configurada.

```json
{
  "error": "payment_required",
  "message": "Pay in USDC and retry with X-Payment-Tx, or use X-API-Key.",
  "request_id": "5d0c9f6e2b7a4c1d8e3f0a9b6c5d4e3f",
  "protocol": "x402",
  "currency": "USDC",
  "amount_usdc": "0.10",
  "credits_required": 2,
  "accepts": [
    {"network": "base", "asset": "USDC", "asset_address": "0x833589fCD6eDb6E08f4c7C32D4f71b54bda02913", "pay_to": "0x747d05d1B16c0E17C7A72fE0B4A9b8D67EdaFe2d", "amount_usdc": "0.10"},
    {"network": "solana", "asset": "USDC", "asset_address": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "pay_to": "BKMvxeNb1E1A8tTHddaHaCCYUFbjGNrGbibsGJDjUesb", "amount_usdc": "0.10"}
  ],
  "payment_header": "X-Payment-Tx",
  "payment_header_format": "<network>:<tx_ref>",
  "api_key_header": "X-API-Key"
}
```

### 3.5 `McpToolsResponse`

`src/mcp_server.py` mantiene el registro de herramientas. Cada módulo monetizado registra una; precio y créditos se toman de `PRICING`.

```json
{
  "server_name": "dm-agentic-hub",
  "tools": [
    {
      "name": "scan_pre_trade_risk",
      "description": "…",
      "inputSchema": {"type": "object", "additionalProperties": false, "properties": {}, "required": []},
      "method": "POST",
      "endpoint": "/v1/pre-trade",
      "price_usdc": "0.10",
      "credits": 2,
      "networks": ["base", "solana"]
    }
  ]
}
```

`inputSchema` es el JSON Schema del modelo de entrada del módulo y siempre lleva `additionalProperties: false`. `method` es `POST` o `GET`: con `POST` los argumentos van en el cuerpo JSON; con `GET`, como parámetros de consulta. Una herramienta de una ruta gratuita informa `price_usdc = "0"`, `credits = 0` y `networks = []`.

### 3.6 `HealthResponse`

```json
{
  "status": "online",
  "service": "DM Agentic Hub",
  "version": "1.19.0",
  "timestamp": "2026-12-05T01:00:00Z",
  "endpoints": [{"path": "/v1/pre-trade", "price_usdc": "0.10", "credits": 2}],
  "mcp_manifest": "/mcp/tools",
  "llms_txt": "/llms.txt"
}
```

### 3.7 `LivenessResponse` (`GET /health`)

```json
{"status": "ok", "version": "1.19.0"}
```

Ejecuta una consulta trivial contra SQLite. Si la base no responde, la respuesta es `503 database_unavailable` con `ErrorResponse`. No consulta fuentes externas.

## 4. Lógica de Negocio y Fuentes Externas

### 4.1 Orden de evaluación de `verify_payment_or_credits`

1. **Precio.** Buscar la ruta en `PRICING`. Sin entrada → `500 pricing_not_configured`.
2. **Rate-limit.** Identidad = hash SHA-256 de `X-API-Key` si la clave existe en `api_keys` y está activa; en cualquier otro caso, la IP del cliente (una clave inventada no crea una identidad nueva). Máximo `RATE_LIMIT_PER_MINUTE` peticiones por identidad en una ventana móvil de 60 s, sumando todas las rutas monetizadas. Cuentan todas las peticiones que llegan a este paso, salvo las rechazadas con `429`. Excedido → `429` con `Retry-After` (segundos enteros, mínimo 1).
3. **Ruta gratuita** → autorizar con `method = "free"` y terminar. Los pasos siguientes no se evalúan.
4. **`X-API-Key` presente:**
   1. Clave desconocida o desactivada (`is_active = 0`) → `401 invalid_api_key`. Ambos casos son indistinguibles para el cliente.
   2. Créditos < costo → `402 insufficient_credits`.
   3. Autorizar. No se descuenta todavía.
5. **`X-Payment-Tx` presente (y sin `X-API-Key`):**
   1. Formato inválido, red desconocida o red sin billetera configurada → `402 invalid_payment_proof`.
   2. `tx_ref` ya registrado en `cobros` → `402 payment_already_used`.
   3. Verificación on-chain (4.2). Fallo del RPC → `503 payment_verification_unavailable`. Pago no válido → `402 payment_not_confirmed`.
   4. Autorizar. No se registra todavía.
6. **Sin headers de pago** → `402 payment_required`.

Todas las respuestas `402` usan `PaymentRequiredResponse`.

La validación del cuerpo y de los parámetros de consulta (`422`) ocurre después de este paso: sin credenciales de pago una entrada inválida recibe `402`. Excepción: un cuerpo que no es JSON sintácticamente válido recibe `422` antes.

Las respuestas `422` usan el formato de FastAPI (`{"detail": [...]}`). Un número no finito recibido en la entrada (`NaN`, `Infinity`) se devuelve en `detail` como texto, porque JSON no puede representarlo.

### 4.2 Verificación on-chain

Ambas usan `httpx.AsyncClient` con timeout de 4.0 s (o `EXTERNAL_TIMEOUT_SECONDS`, si es menor), un solo intento y sin fuente alternativa. Importe exigido en unidades mínimas: `price_usdc × 10^6`.

**Base** — `POST BASE_RPC_URL`, método JSON-RPC `eth_getTransactionReceipt`, parámetro `[tx_ref]`. Pago válido si:

- `result` no es `null` y `result.status == "0x1"`, y
- existe un log con `address == BASE_USDC_CONTRACT` (sin distinguir mayúsculas), `topics[0] == 0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef`, `topics[2]` igual a `WALLET_USDC_BASE` rellenada a 32 bytes, y `data` ≥ importe exigido.

**Solana** — `POST SOLANA_RPC_URL`, método `getTransaction`, parámetros `[tx_ref, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0, "commitment": "confirmed"}]`. Pago válido si:

- `result` no es `null` y `result.meta.err` es `null`, y
- la suma de `postTokenBalances` menos la de `preTokenBalances`, filtrando `owner == WALLET_USDC_SOLANA` y `mint == SOLANA_USDC_MINT`, es ≥ importe exigido.

Se considera fallo del RPC (→ `503`): timeout, error de red, HTTP ≠ 200, cuerpo que no es JSON, o respuesta JSON-RPC con campo `error`.

### 4.3 Liquidación (el cobro real)

El cobro se ejecuta en el middleware del gateway **solo después** de que el endpoint responda `2xx`:

- `api_key_credits`: `UPDATE api_keys SET creditos = creditos - :costo WHERE key_hash = :hash AND creditos >= :costo AND is_active = 1` y alta en `cobros`, en la misma transacción. Si no actualiza ninguna fila, la respuesta se reemplaza por `401 invalid_api_key` si la clave fue desactivada mientras corría el endpoint, o por `402 insufficient_credits` en otro caso.
- `x402_usdc`: alta en `cobros` con `tx_ref`. Si viola el índice único, la respuesta se reemplaza por `402 payment_already_used`.

Con cualquier respuesta que no sea `2xx` (`404`, `422`, `503`, `500`) no se escribe nada: ni se descuentan créditos ni se consume el comprobante, que puede reutilizarse en un reintento.

### 4.4 Persistencia (SQLite en `DATABASE_PATH`, compatible con el starter)

```sql
CREATE TABLE IF NOT EXISTS api_keys (
    key_hash TEXT PRIMARY KEY, key_prefix TEXT NOT NULL, cliente TEXT NOT NULL,
    creditos INTEGER NOT NULL, provider TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS cobros (
    id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp_utc TEXT NOT NULL, ruta TEXT NOT NULL,
    metodo TEXT NOT NULL, cliente TEXT, pagado_usd REAL NOT NULL, tx_ref TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS cobros_tx_ref_unique ON cobros(tx_ref) WHERE tx_ref IS NOT NULL AND tx_ref != '';
```

Las API keys se guardan solo como hash SHA-256. `cobros.metodo` ∈ `api_key_credits`, `x402_usdc`; `cobros.pagado_usd` es el precio de lista de la ruta. El acceso se encapsula en `src/ledger.py` (clase `Ledger`), que también da de alta API keys (spec 05). Una tabla `auditorias_llm` creada por versiones anteriores puede seguir existiendo en la base; ya no se lee ni se escribe.

**`is_active`.** Una clave con `is_active = 0` se trata como inexistente: no autentica, no se le descuentan créditos y conserva su saldo. Al arrancar, si la tabla `api_keys` existe sin la columna (bases creadas por versiones anteriores o por el starter), se agrega con valor `1`; las claves existentes quedan activas. No hay endpoint para desactivar una clave: se hace con SQL sobre la base (`UPDATE api_keys SET is_active = 0 WHERE key_prefix = :prefijo`), como documenta `DEPLOYMENT.md`. Una reentrega del webhook no reactiva una clave desactivada.

En el despliegue, `docker-compose.yml` fija `DATABASE_PATH=/data/agentic_gateway.db` y monta el volumen con nombre `agentic-data` en `/data`, para que las API keys y los comprobantes ya usados sobrevivan a un redespliegue. Si el volumen se elimina, se pierden ambos.

### 4.5 Telemetría

Una línea de log por petición con `request_id`, método, ruta, estado HTTP, latencia en ms, vía de cobro y si se liquidó. Nunca se registran valores de `X-API-Key`, `X-Payment-Tx` ni cuerpos.

### 4.6 Errores de los módulos

Los módulos y servicios lanzan excepciones de `src/errors.py`; el gateway las traduce:

| Excepción | HTTP | `error` |
|---|---|---|
| `UpstreamUnavailableError` | `503` | `upstream_unavailable` |
| `ResourceNotFoundError` | `404` | `not_found` |

### 4.7 Limitaciones conocidas

- El rate-limit vive en memoria: se reinicia con el proceso y no se comparte entre réplicas.
- La IP del cliente es la que ve el servidor ASGI. Detrás de Traefik hay que arrancar uvicorn con `--proxy-headers --forwarded-allow-ips` para que no sea la IP del proxy.

## 5. Matriz de Errores HTTP

| HTTP | `error` | Cuándo | ¿Cobra? |
|---|---|---|---|
| `401` | `invalid_api_key` | `X-API-Key` desconocida o desactivada. | No |
| `402` | `payment_required` | Sin `X-API-Key` ni `X-Payment-Tx`. | No |
| `402` | `insufficient_credits` | Créditos menores al costo, al autorizar o al liquidar. | No |
| `402` | `invalid_payment_proof` | `X-Payment-Tx` mal formado, red desconocida o sin billetera. | No |
| `402` | `payment_already_used` | Comprobante ya liquidado. | No |
| `402` | `payment_not_confirmed` | La transacción no existe, falló, o no transfiere el importe a la billetera. | No |
| `404` | `not_found` | El módulo lanzó `ResourceNotFoundError`. | No |
| `422` | — (formato FastAPI) | Cuerpo o parámetros de consulta inválidos. | No |
| `429` | `rate_limit_exceeded` | Más de `RATE_LIMIT_PER_MINUTE` peticiones en 60 s. | No |
| `500` | `pricing_not_configured` | Ruta con la dependencia de cobro pero sin entrada en `PRICING`. | No |
| `500` | `internal_error` | Excepción no controlada. | No |
| `503` | `database_unavailable` | `GET /health` no pudo consultar SQLite. | No |
| `503` | `payment_verification_unavailable` | El RPC de Base o Solana falló o superó el timeout. | No |
| `503` | `upstream_unavailable` | El módulo lanzó `UpstreamUnavailableError`. | No |

## 6. Criterios de Aceptación (Checklist QA)

Los casos que necesitan una ruta monetizada usan una ruta de prueba montada por el test, para no depender de ningún módulo.

- [ ] **G-01** `GET /` responde `200` con `status = "online"` y la tabla de precios de `PRICING`.
- [ ] **G-02** `GET /llms.txt` responde `200`, `text/plain`, con el contenido del archivo `llms.txt`.
- [ ] **G-03** Toda respuesta lleva `X-Request-ID`, y coincide con `request_id` en los cuerpos de error.
- [ ] **G-04** Sin headers de pago → `402 payment_required` con ambas billeteras, `amount_usdc` y `credits_required` de la ruta.
- [ ] **G-05** Con una sola billetera configurada, `accepts` lista solo esa red.
- [ ] **G-06** API key válida y éxito → `200`, se descuenta exactamente el costo en créditos y hay una fila en `cobros`.
- [ ] **G-07** API key desconocida → `401 invalid_api_key`.
- [ ] **G-08** Créditos insuficientes → `402 insufficient_credits`, saldo intacto, el endpoint no se ejecuta.
- [ ] **G-09** El endpoint lanza `UpstreamUnavailableError` → `503`, créditos intactos, sin fila en `cobros`.
- [ ] **G-10** Cuerpo inválido con API key válida → `422`, créditos intactos.
- [ ] **G-11** Comprobante Base válido → `200` y `tx_ref` registrado en minúsculas.
- [ ] **G-12** Comprobante Solana válido → `200` y `tx_ref` registrado.
- [ ] **G-13** Comprobante reutilizado → `402 payment_already_used`, también si cambia mayúsculas en Base o si otra petición lo consume mientras corre el endpoint.
- [ ] **G-14** Transacción Base inexistente, fallida, hacia otra billetera, de otro token o por menor importe → `402 payment_not_confirmed`.
- [ ] **G-15** Transacción Solana inexistente, con error o por menor importe → `402 payment_not_confirmed`.
- [ ] **G-16** `X-Payment-Tx` mal formado o de red desconocida → `402 invalid_payment_proof` sin llamar a ningún RPC.
- [ ] **G-17** RPC con timeout, HTTP 500 o error JSON-RPC → `503 payment_verification_unavailable`.
- [ ] **G-18** Comprobante válido y el endpoint falla con `503` → el comprobante no se consume y sirve en el reintento.
- [ ] **G-19** Con ambos headers se cobra por créditos y no se llama a ningún RPC.
- [ ] **G-20** Superado `RATE_LIMIT_PER_MINUTE` → `429 rate_limit_exceeded` con `Retry-After ≥ 1`; otra identidad no se ve afectada; una API key inventada no evita el límite; el cupo se recupera al vencer la ventana.
- [ ] **G-21** Si los créditos se agotan mientras corre el endpoint, la respuesta es `402 insufficient_credits` y el saldo nunca queda negativo.
- [ ] **G-22** Ruta con la dependencia pero sin entrada en `PRICING` → `500 pricing_not_configured`.
- [ ] **G-23** `EXTERNAL_TIMEOUT_SECONDS > 5.0` es rechazado al construir `Settings`.
- [ ] **G-24** `GET /mcp/tools` responde `200` con `server_name` y una herramienta por cada ruta de `PRICING`.
- [ ] **G-25** El valor de `X-API-Key` y de `X-Payment-Tx` nunca aparece en los logs.
- [ ] **G-26** El archivo `openapi.json` de la raíz coincide con el esquema que genera la aplicación.
- [ ] **G-27** Una excepción no controlada en un endpoint responde `500 internal_error` con `X-Request-ID`, sin traza en el cuerpo y sin cobrar.
- [ ] **G-28** Toda ruta bajo `/v1/` declara la dependencia de cobro, tiene entrada en `PRICING` y está montada sin prefijo; `PRICING` no tiene rutas inexistentes.
- [ ] **G-29** El cliente HTTP compartido se cierra al apagar la aplicación.
- [ ] **G-30** Ruta gratuita: responde `200` sin headers de pago, con una API key inventada y con un comprobante mal formado; no llama a ningún RPC, no descuenta créditos ni escribe en `cobros`; el contexto informa `method = "free"`; y está sujeta al rate-limit.
- [ ] **G-31** Una entrada de `PRICING` con solo uno de los dos valores en cero, o con un valor negativo, es rechazada al definirla.
- [ ] **G-32** Los valores de `GEMINI_API_KEY` y `LEMON_SQUEEZY_WEBHOOK_SECRET` no aparecen en la representación de `Settings`, y `GEMINI_MODEL` con caracteres fuera de `[A-Za-z0-9._-]` es rechazado.
- [ ] **G-33** Un número no finito (`NaN`, `Infinity`, `-Infinity`) en el cuerpo responde `422` con el formato de validación de FastAPI, no `500`, y no cobra.
- [ ] **G-34** `GET /health` responde `200` con `{"status": "ok", "version": <versión>}` sin headers; si SQLite no responde, `503 database_unavailable`.
- [ ] **G-35** Una API key desactivada recibe `401 invalid_api_key`, conserva su saldo, el endpoint no se ejecuta, y su tráfico se limita por IP como el de una clave inventada. Al reactivarla vuelve a funcionar.
- [ ] **G-36** Si la clave se desactiva mientras corre el endpoint, la respuesta es `401 invalid_api_key` y no se descuentan créditos.
- [ ] **G-37** Una base con la tabla `api_keys` sin la columna `is_active` se migra al arrancar: sus claves quedan activas, con su saldo, y siguen funcionando. Arrancar dos veces no falla.
- [ ] **G-38** La verificación on-chain usa un timeout de 4.0 s en Base y en Solana, y nunca mayor que `EXTERNAL_TIMEOUT_SECONDS`.

## 7. Servidor MCP

Expone las herramientas del Hub por el protocolo MCP (Model Context Protocol) para que un cliente MCP pueda conectarse a `POST /mcp`. No reemplaza a `GET /mcp/tools` (3.5), que sigue siendo el manifiesto propio del Hub.

### 7.1 Transporte

- Streamable HTTP de MCP, revisión **`2025-06-18`**. Sin sesiones, sin SSE y sin mensajes iniciados por el servidor: cada petición JSON-RPC recibe una única respuesta `application/json`.
- `GET /mcp` y `DELETE /mcp` responden `405`.
- El cuerpo es un único mensaje JSON-RPC 2.0 (un objeto). Los lotes (listas) no se aceptan.
- Tamaño máximo del cuerpo: 262 144 bytes. Mayor → `413`.
- `Origin`: si el header está presente debe coincidir con el origen del propio servidor; cualquier otro → `403`. Los clientes que no son navegadores no lo envían.
- `MCP-Protocol-Version`: si el header está presente debe ser `2025-06-18`; cualquier otro → `400`.
- Estas rutas no tienen rate-limit propio. Las llamadas a herramientas sí lo tienen (7.3).

### 7.2 Métodos

| Método | Respuesta |
|---|---|
| `initialize` | `protocolVersion = "2025-06-18"` (cualquiera sea la versión pedida; el cliente decide si continúa), `capabilities = {"tools": {"listChanged": false}}`, `serverInfo = {"name": "dm-agentic-hub", "title": "DM Agentic Hub", "version": <versión>}` e `instructions` con la forma de pago. |
| `ping` | `{}` |
| `tools/list` | `tools`: una por cada herramienta de 3.5, con `name`, `description` e `inputSchema`. La descripción termina con el precio (`Precio: 0.10 USDC por llamada (x402) o 2 créditos.`) o con `Gratis.`. Sin paginación. |
| `tools/call` | Ver 7.3. |
| Notificación (mensaje sin `id`) o respuesta del cliente | `202` sin cuerpo. |
| Cualquier otro | Error `-32601`. |

Errores de protocolo (objeto `error` de JSON-RPC):

| Código | HTTP | Cuándo |
|---|---|---|
| `-32700` | `400` | El cuerpo no es JSON. |
| `-32600` | `400` | No es un objeto, `jsonrpc` distinto de `"2.0"`, `method` no textual, `id` que no es texto ni entero, o `MCP-Protocol-Version` no soportada. |
| `-32600` | `403` | `Origin` ajeno. |
| `-32600` | `413` | Cuerpo demasiado grande. |
| `-32601` | `200` | Método desconocido. |
| `-32602` | `200` | `tools/call` sin `name` textual, con herramienta desconocida o con `arguments` que no es un objeto. |

Los errores `400`, `403` y `413` llevan `id: null`.

### 7.3 `tools/call`

- Ejecuta la ruta REST de la herramienta como una petición interna dentro del mismo proceso: `POST` con `arguments` como cuerpo JSON o, si la herramienta es `GET`, con `arguments` como parámetros de consulta (los valores que no son texto se serializan como JSON).
- A la petición interna se le pasan únicamente los headers `X-API-Key` y `X-Payment-Tx` de la petición MCP y la IP del cliente. El cobro, el rate-limit, la validación y la liquidación son por lo tanto los de la ruta REST (sección 4): el servidor MCP no contiene lógica de cobro, y una herramienta solo se cobra si su ruta responde `2xx`.
- Resultado: `content` con un único bloque `{"type": "text", "text": ...}` e `isError`.
  - Ruta `2xx` → `text` es el cuerpo JSON de la ruta; `isError = false`.
  - Cualquier otro estado → `text` es `{"http_status": <estado>, "response": <cuerpo de la ruta>}`; `isError = true`. Sin credenciales de pago, `response` trae las instrucciones `402` con billeteras e importe.
- No se usan `structuredContent` ni `outputSchema`.

### 7.4 `McpServerCard` (`GET /.well-known/mcp.json`)

Documento de descubrimiento. Su formato es propio del Hub: no existe un estándar ratificado para esta ruta.

```json
{
  "name": "dm-agentic-hub",
  "title": "DM Agentic Hub",
  "version": "1.19.0",
  "description": "…",
  "protocol_version": "2025-06-18",
  "transport": "streamable-http",
  "endpoint": "https://agentic.dmglobal.tech/mcp",
  "authentication": {
    "api_key_header": "X-API-Key",
    "payment_header": "X-Payment-Tx",
    "payment_header_format": "<network>:<tx_ref>",
    "networks": ["base", "solana"]
  },
  "tools": [{"name": "scan_pre_trade_risk", "description": "…", "price_usdc": "0.10", "credits": 2}],
  "documentation": {"llms_txt": "https://agentic.dmglobal.tech/llms.txt", "openapi": "https://agentic.dmglobal.tech/openapi.json", "tools_manifest": "https://agentic.dmglobal.tech/mcp/tools"}
}
```

Las URLs absolutas se arman con el esquema y el host con que llegó la petición.

### 7.5 Limitaciones conocidas

- **x402 por MCP.** El comprobante viaja en un header HTTP. La mayoría de los clientes MCP solo permiten headers fijos por conexión, no por llamada, así que en la práctica MCP se usa con `X-API-Key`; un agente con cliente propio sí puede enviar `X-Payment-Tx` en cada `tools/call`.
- Solo se anuncia la revisión `2025-06-18`. Un cliente que no la soporte no puede conectarse.
- No hay `prompts`, `resources`, `logging` ni notificaciones del servidor.
- Los resultados son texto JSON, sin esquema de salida.

### 7.6 Criterios de Aceptación

- [ ] **M-01** `initialize` responde `200`, `application/json`, con el mismo `id` (texto o entero), `protocolVersion = "2025-06-18"`, la capacidad `tools`, `serverInfo` con nombre y versión, e `instructions` que nombran `X-API-Key` y `X-Payment-Tx`.
- [ ] **M-02** `initialize` pidiendo otra versión de protocolo responde igualmente `2025-06-18`.
- [ ] **M-03** `notifications/initialized`, una notificación desconocida y una respuesta del cliente reciben `202` sin cuerpo.
- [ ] **M-04** `ping` responde `{}`.
- [ ] **M-05** `tools/list` devuelve una herramienta por cada ruta de `PRICING`, con los mismos nombres que `GET /mcp/tools`, `inputSchema` de tipo objeto con `additionalProperties = false`, y la descripción termina con el precio o con `Gratis.`.
- [ ] **M-06** `tools/call` de una herramienta paga con API key válida: `isError = false`, el texto es el JSON de la ruta, se descuenta exactamente el costo en créditos y hay una sola fila en `cobros`.
- [ ] **M-07** `tools/call` sin credenciales de pago: HTTP `200`, `isError = true`, `http_status = 402` y las instrucciones de pago con ambas billeteras; no se consulta ninguna fuente externa.
- [ ] **M-08** Fuente externa caída: `isError = true`, `http_status = 503`, créditos intactos.
- [ ] **M-09** Argumentos inválidos: `isError = true`, `http_status = 422`, créditos intactos.
- [ ] **M-10** Herramienta `GET` (`get_latam_fx_oracle`): los argumentos viajan como parámetros de consulta; sin argumentos usa los valores por defecto; un valor no textual o inválido da `http_status = 422`.
- [ ] **M-11** Herramienta gratuita: funciona sin headers.
- [ ] **M-12** Con `X-Payment-Tx` válido la llamada se ejecuta y el comprobante queda registrado; reutilizarlo da `http_status = 402` con `payment_already_used`.
- [ ] **M-13** Herramienta desconocida, `name` faltante o no textual, o `arguments` que no es un objeto → error `-32602`; método desconocido → `-32601`. En ningún caso se cobra.
- [ ] **M-14** Cuerpo no JSON → `400` con `-32700`; lista (lote), valor que no es objeto, `jsonrpc` incorrecto, `method` no textual, `id` nulo, booleano o decimal → `400` con `-32600`. Un JSON anidado en exceso responde `400`, no `500`.
- [ ] **M-15** `MCP-Protocol-Version: 2025-06-18` o ausente → se acepta; otra → `400`.
- [ ] **M-16** `GET /mcp` y `DELETE /mcp` → `405`.
- [ ] **M-17** `Origin` ajeno → `403`; `Origin` igual al del servidor → se acepta.
- [ ] **M-18** Cuerpo de más de 262 144 bytes → `413`.
- [ ] **M-19** Las llamadas a herramientas cuentan para el rate-limit de la identidad real del cliente (su IP o su API key): al superarlo, `http_status = 429`; otro cliente no se ve afectado; `initialize` y `tools/list` no consumen cupo.
- [ ] **M-20** El valor de `X-API-Key` y de `X-Payment-Tx` no aparece en los logs de las llamadas MCP.
- [ ] **M-21** `GET /.well-known/mcp.json` responde `200` con el `endpoint` absoluto del propio servidor, la versión de protocolo, las herramientas con sus precios de `PRICING` y los enlaces de documentación.
- [ ] **M-22** `POST /mcp` no aparece en `openapi.json`; `llms.txt` documenta `/mcp` y `/.well-known/mcp.json`.
- [ ] **M-23** Un cliente MCP real (el SDK oficial de Python) completa `initialize`, lista las herramientas y ejecuta una contra el servidor en marcha. Se verifica a mano; no forma parte de la suite.

## 8. Decisiones sobre la propuesta "SPEC-00" del usuario (2026-12-05)

| Punto de la propuesta | Decisión | Motivo |
|---|---|---|
| `GET /health` | Adoptado (3.7) | |
| `is_active` en `api_keys` | Adoptado (4.4) | |
| Timeout de 4.0 s para los nodos RPC | Adoptado (4.2) | |
| `POST /mcp` y `GET /.well-known/mcp.json` | Adoptado (sección 7) | |
| Anti-replay con rechazo `402` | Ya existía | `402 payment_already_used`; los comprobantes usados se guardan en `cobros`. |
| Descuento de créditos solo tras un `200` | Ya existía (4.3) | |
| Registrar el `tx_hash` al verificarlo, antes de ejecutar el endpoint | No adoptado | Si la fuente externa falla con `503`, el cliente perdería su pago. Contradice la regla de resiliencia financiera de la constitución. El comprobante se consume solo tras un `2xx` (4.3). |
| Webhook que genera una clave `sk_live_` y la devuelve en la respuesta | No adoptado | Esa respuesta la recibe el proveedor de pagos, no el comprador. La API key es la license key que Lemon Squeezy entrega al comprador (spec 05). |
| Variables `BASE_WALLET_ADDRESS`, `SOLANA_WALLET_ADDRESS`, `WEBHOOK_SECRET`, `DATABASE_URL`, `APP_ENV` | No adoptado | `deploy.yml`, los secretos del repositorio y el volumen usan los nombres actuales (3.1). |
| SQLAlchemy asíncrono, tablas `api_keys` y `used_tx_hashes` nuevas | No adoptado | Exige migrar la base desplegada y agrega dependencias sin cambiar el comportamiento. |
| Headers `X-Payment-Tx` + `X-Payment-Network` | No adoptado | Se mantiene `X-Payment-Tx: <network>:<tx_ref>`, ya publicado en `llms.txt`. |
| `verify_payment(usdc_price, credit_cost)` con el precio en cada módulo | No adoptado | Los precios siguen en la tabla única `PRICING` (2.2). |
| Formato del cuerpo `402` (`price_usdc`, `accepted_networks`, `fiat_checkout_url`) | No adoptado | Se mantiene `PaymentRequiredResponse` (3.4). No existe una página de compra a la que apuntar `fiat_checkout_url`. |
| Créditos "comprados" según el importe | No adoptado | Siguen siendo 1000 por license key (spec 05). |
| Soporte de Crossmint | No adoptado | Solo se valida la firma de Lemon Squeezy. |
| `GEMINI_API_KEY` obligatorio en producción | No adoptado | Sin clave, las rutas que usan Gemini responden `503` sin cobro; el resto del Hub sigue funcionando. |

La propuesta no mencionaba el rate-limit ni las rutas gratuitas; ambos se mantienen (2.2, 4.1).

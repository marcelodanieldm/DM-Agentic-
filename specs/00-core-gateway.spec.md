# Spec 00 — Core Gateway

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Módulo | `core_gateway` |
| Versión | 1.2.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Archivos | `src/config.py`, `src/errors.py`, `src/ledger.py`, `src/gateway.py`, `src/mcp_server.py`, `src/schemas/gateway.py`, `src/services/x402_service.py` |
| Pruebas | `tests/test_gateway.py` |

**Propósito de negocio.** Único punto de entrada del Hub. Centraliza autenticación, cobro dual, rate-limiting y telemetría para que ningún módulo implemente lógica de cobro.

**Público consumidor.** Bots M2M que pagan por llamada en USDC, y empresas SaaS con créditos prepagos.

**Alcance.** Solo lo que necesitan los módulos de `/src/modules` (specs 01 a 04) y el webhook de pagos fiat (spec 05).

**Fuera de alcance.** `agentic_gateway_starter.py` no se modifica. Desde la versión 1.1.0 el `Dockerfile` ya no lo despliega: la imagen arranca `src.gateway`.

**Cambios en 1.1.0.** Rutas gratuitas (2.2), método de cobro `free` (3.2), variables de entorno de las specs 02, 03 y 05 (3.1) y arranque en contenedor.

**Cambios en 1.2.0.** Precios y rutas de las specs `02-module-guardrails`, `03-module-oracle-latam` y `04-module-tourism-esports` (2.2); el manifiesto MCP informa el método HTTP de cada herramienta (3.5); nuevas URLs de fuentes y modelo de Gemini por defecto (3.1); se elimina la tabla `auditorias_llm`, que la spec 02 nueva no usa.

## 2. Interfaz HTTP & Monetización Dual

**Arranque local:** `uvicorn src.gateway:create_app --factory --port 8000`

**Arranque en el contenedor:** `uvicorn src.gateway:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers`, con la variable `FORWARDED_ALLOW_IPS=*`. La imagen contiene solo `src/` y `llms.txt`. Se confía en los headers de reenvío porque el contenedor no publica puertos: solo recibe tráfico de Traefik.

`create_app(settings=None, *, http_client=None)` crea su propio `httpx.AsyncClient` con `timeout = EXTERNAL_TIMEOUT_SECONDS` y sin seguir redirecciones; las pruebas pueden inyectar uno. Cada llamada externa pasa además el timeout de forma explícita.

### 2.1 Rutas propias (gratuitas, sin rate-limit)

| Método y ruta | Respuesta | Descripción |
|---|---|---|
| `GET /` | `HealthResponse` | Estado del servicio y tabla de precios. |
| `GET /llms.txt` | `text/plain` | Contenido literal del archivo `llms.txt` de la raíz del repositorio. |
| `GET /mcp/tools` | `McpToolsResponse` | Manifiesto de herramientas (ver 3.5). |
| `GET /openapi.json` | OpenAPI 3.1 | Generado por FastAPI. |

### 2.2 Cobro dual

Toda ruta bajo `/v1/` declara `Depends(verify_payment_or_credits)`, también las gratuitas. El precio no lo declara el módulo: se lee de la tabla `PRICING` de `src/gateway.py`, indexada por la ruta completa. Los routers de `/src/modules` declaran la ruta completa (`/v1/...`) y se montan sin prefijo.

| Ruta | Precio x402 | Créditos | Spec |
|---|---|---|---|
| `POST /v1/pre-trade` | 0.10 USDC | 2 | 01 |
| `POST /v1/audit-llm` | 0.03 USDC | 1 | `02-module-guardrails` |
| `GET /v1/oracle-latam` | 0.15 USDC | 3 | `03-module-oracle-latam` |
| `POST /v1/tourism/china-adapt` | 0.20 USDC | 4 | `04-module-tourism-esports` |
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
| `SOLANA_RPC_URL` | `str` | `https://api.mainnet-beta.solana.com` | |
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
{"error": "upstream_unavailable", "message": "La fuente externa no respondió.", "request_id": "5d0c9f6e2b7a4c1d8e3f0a9b6c5d4e3f"}
```

### 3.4 `PaymentRequiredResponse` (extiende `ErrorResponse`)

Los importes se serializan como cadena decimal exacta. `accepts` solo lista las redes con billetera configurada.

```json
{
  "error": "payment_required",
  "message": "Pague en USDC y reenvíe con X-Payment-Tx, o use X-API-Key.",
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
  "version": "1.2.0",
  "timestamp": "2026-12-05T01:00:00Z",
  "endpoints": [{"path": "/v1/pre-trade", "price_usdc": "0.10", "credits": 2}],
  "mcp_manifest": "/mcp/tools",
  "llms_txt": "/llms.txt"
}
```

## 4. Lógica de Negocio y Fuentes Externas

### 4.1 Orden de evaluación de `verify_payment_or_credits`

1. **Precio.** Buscar la ruta en `PRICING`. Sin entrada → `500 pricing_not_configured`.
2. **Rate-limit.** Identidad = hash SHA-256 de `X-API-Key` si la clave existe en `api_keys`; en cualquier otro caso, la IP del cliente (una clave inventada no crea una identidad nueva). Máximo `RATE_LIMIT_PER_MINUTE` peticiones por identidad en una ventana móvil de 60 s, sumando todas las rutas monetizadas. Cuentan todas las peticiones que llegan a este paso, salvo las rechazadas con `429`. Excedido → `429` con `Retry-After` (segundos enteros, mínimo 1).
3. **Ruta gratuita** → autorizar con `method = "free"` y terminar. Los pasos siguientes no se evalúan.
4. **`X-API-Key` presente:**
   1. Clave desconocida → `401 invalid_api_key`.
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

Ambas usan `httpx.AsyncClient` con `timeout = EXTERNAL_TIMEOUT_SECONDS`, un solo intento y sin fuente alternativa. Importe exigido en unidades mínimas: `price_usdc × 10^6`.

**Base** — `POST BASE_RPC_URL`, método JSON-RPC `eth_getTransactionReceipt`, parámetro `[tx_ref]`. Pago válido si:

- `result` no es `null` y `result.status == "0x1"`, y
- existe un log con `address == BASE_USDC_CONTRACT` (sin distinguir mayúsculas), `topics[0] == 0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef`, `topics[2]` igual a `WALLET_USDC_BASE` rellenada a 32 bytes, y `data` ≥ importe exigido.

**Solana** — `POST SOLANA_RPC_URL`, método `getTransaction`, parámetros `[tx_ref, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0, "commitment": "confirmed"}]`. Pago válido si:

- `result` no es `null` y `result.meta.err` es `null`, y
- la suma de `postTokenBalances` menos la de `preTokenBalances`, filtrando `owner == WALLET_USDC_SOLANA` y `mint == SOLANA_USDC_MINT`, es ≥ importe exigido.

Se considera fallo del RPC (→ `503`): timeout, error de red, HTTP ≠ 200, cuerpo que no es JSON, o respuesta JSON-RPC con campo `error`.

### 4.3 Liquidación (el cobro real)

El cobro se ejecuta en el middleware del gateway **solo después** de que el endpoint responda `2xx`:

- `api_key_credits`: `UPDATE api_keys SET creditos = creditos - :costo WHERE key_hash = :hash AND creditos >= :costo` y alta en `cobros`, en la misma transacción. Si no actualiza ninguna fila, la respuesta se reemplaza por `402 insufficient_credits`.
- `x402_usdc`: alta en `cobros` con `tx_ref`. Si viola el índice único, la respuesta se reemplaza por `402 payment_already_used`.

Con cualquier respuesta que no sea `2xx` (`404`, `422`, `503`, `500`) no se escribe nada: ni se descuentan créditos ni se consume el comprobante, que puede reutilizarse en un reintento.

### 4.4 Persistencia (SQLite en `DATABASE_PATH`, compatible con el starter)

```sql
CREATE TABLE IF NOT EXISTS api_keys (
    key_hash TEXT PRIMARY KEY, key_prefix TEXT NOT NULL, cliente TEXT NOT NULL,
    creditos INTEGER NOT NULL, provider TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cobros (
    id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp_utc TEXT NOT NULL, ruta TEXT NOT NULL,
    metodo TEXT NOT NULL, cliente TEXT, pagado_usd REAL NOT NULL, tx_ref TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS cobros_tx_ref_unique ON cobros(tx_ref) WHERE tx_ref IS NOT NULL AND tx_ref != '';
```

Las API keys se guardan solo como hash SHA-256. `cobros.metodo` ∈ `api_key_credits`, `x402_usdc`; `cobros.pagado_usd` es el precio de lista de la ruta. El acceso se encapsula en `src/ledger.py` (clase `Ledger`), que también da de alta API keys (spec 05). Una tabla `auditorias_llm` creada por versiones anteriores puede seguir existiendo en la base; ya no se lee ni se escribe.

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
- El comprobante es un hash de transacción público, no el flujo con facilitador del estándar x402 de Coinbase. Quien presente primero una transferencia no usada hacia la billetera la consume.
- No se exige antigüedad máxima a la transacción: cualquier transferencia USDC histórica hacia la billetera, por un importe suficiente y todavía no registrada en `cobros`, sirve como comprobante.

## 5. Matriz de Errores HTTP

| HTTP | `error` | Cuándo | ¿Cobra? |
|---|---|---|---|
| `401` | `invalid_api_key` | `X-API-Key` desconocida. | No |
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

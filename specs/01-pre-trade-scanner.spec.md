# Spec 01 — Escáner Pre-Trade

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Módulo | `pre_trade` |
| Versión | 1.0.0 |
| Estado | Aprobada implícitamente al invocar el pipeline `05-full-module-pipeline`; pendiente de revisión manual |
| Depende de | `specs/00-core-gateway.spec.md` |
| Archivos | `src/schemas/pre_trade.py`, `src/services/pre_trade_service.py`, `src/modules/pre_trade.py` |
| Pruebas | `tests/test_pre_trade.py` |

**Propósito de negocio.** Dar a un agente un veredicto determinista (`SAFE`, `CAUTION`, `REJECT`) sobre un token antes de ejecutar una orden, a partir de los datos de seguridad de GoPlus.

**Público consumidor.** Bots M2M de trading y DeFAI que pagan por llamada, y empresas SaaS (wallets, terminales de trading) con créditos prepagos.

**Fuera de alcance.** Otras redes, E-Sports, cualquier dato de precio o liquidez.

## 2. Interfaz HTTP & Monetización Dual

| Concepto | Valor |
|---|---|
| Método y ruta | `POST /v1/pre-trade` |
| Precio M2M (`x402`) | **0.10 USDC**, pagadero en `base` o `solana`, comprobante en `X-Payment-Tx` |
| Clientes con `X-API-Key` | **2 créditos** por llamada exitosa |
| Herramienta MCP | `scan_pre_trade_risk` |
| Descripción MCP | `Scans a Base or Solana token with GoPlus Security and returns a SAFE, CAUTION or REJECT verdict with the risk flags found.` (en inglés desde la spec 06) |

El cobro lo ejecuta el Core Gateway; este módulo no contiene lógica de cobro.

## 3. Contrato de Datos (Pydantic v2)

### 3.1 `PreTradeRequest`

No admite campos adicionales. Se recortan los espacios de los extremos.

| Campo | Tipo | Obligatorio | Validación |
|---|---|---|---|
| `network` | `"base" \| "solana"` | Sí | Solo esos dos valores, en minúsculas. |
| `token_address` | `str` | Sí | Si `network = base`: `^0x[0-9a-fA-F]{40}$`. Si `network = solana`: `^[1-9A-HJ-NP-Za-km-z]{32,44}$`. |

```json
{"network": "base", "token_address": "0x532f27101965dd16442E59d40670FaF5eBB142E4"}
```

```json
{"network": "solana", "token_address": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"}
```

### 3.2 `PreTradeResponse` (`200 OK`)

| Campo | Tipo | Descripción |
|---|---|---|
| `request_id` | `str` | Igual al header `X-Request-ID`. |
| `network` | `"base" \| "solana"` | Eco de la petición. |
| `token_address` | `str` | Eco de la petición. |
| `token_name` | `str \| None` | Nombre según GoPlus. |
| `token_symbol` | `str \| None` | Símbolo según GoPlus. |
| `holder_count` | `int \| None` | Cantidad de holders. |
| `total_supply` | `str \| None` | Suministro total, como cadena decimal. |
| `buy_tax_pct` | `float \| None` | Impuesto de compra en %, 2 decimales. Solo `base`. |
| `sell_tax_pct` | `float \| None` | Impuesto de venta en %, 2 decimales. Solo `base`. |
| `transfer_fee_pct` | `float \| None` | Comisión de transferencia vigente en %, 2 decimales. Solo `solana`. |
| `trusted` | `bool` | GoPlus lo marca como token de confianza. |
| `verdict` | `"SAFE" \| "CAUTION" \| "REJECT"` | Resultado de 4.4. |
| `flags` | `list[RiskFlag]` | Banderas detectadas, en el orden de las tablas de 4.3. |
| `source` | `"goplus"` | Fuente de los datos. |
| `scanned_at` | `datetime` (UTC) | Momento del escaneo. |
| `billing` | `BillingInfo` | Definido en la spec 00. |

`RiskFlag`: `{"code": <código de 4.3>, "severity": "critical" | "warning"}`.

```json
{
  "request_id": "5d0c9f6e2b7a4c1d8e3f0a9b6c5d4e3f",
  "network": "base",
  "token_address": "0x532f27101965dd16442E59d40670FaF5eBB142E4",
  "token_name": "Brett",
  "token_symbol": "BRETT",
  "holder_count": 909959,
  "total_supply": "9999997543.9763262484467729",
  "buy_tax_pct": 0.0,
  "sell_tax_pct": 0.0,
  "transfer_fee_pct": null,
  "trusted": false,
  "verdict": "SAFE",
  "flags": [],
  "source": "goplus",
  "scanned_at": "2026-12-05T01:00:00Z",
  "billing": {"method": "api_key_credits", "amount_usdc": "0", "credits_charged": 2}
}
```

## 4. Lógica de Negocio y Fuentes Externas

### 4.1 Paso a paso

1. El gateway autoriza el cobro (spec 00, 4.1). Nada se descuenta todavía.
2. FastAPI valida el cuerpo contra `PreTradeRequest` (`422` si falla).
3. Una única llamada `GET` a GoPlus (4.2).
4. Interpretar el sobre de GoPlus (4.2). Si no hay datos → `404`; si la fuente falla → `503`.
5. Evaluar las banderas de la red correspondiente, en el orden de 4.3.
6. Calcular el veredicto (4.4).
7. Responder `200`. Recién entonces el gateway liquida el cobro.

### 4.2 Fuente externa: GoPlus Security (API pública, sin credenciales)

| Red | URL |
|---|---|
| `base` | `GET {GOPLUS_BASE_URL}/api/v1/token_security/8453?contract_addresses={token_address}` |
| `solana` | `GET {GOPLUS_BASE_URL}/api/v1/solana/token_security?contract_addresses={token_address}` |

- Cliente: `httpx.AsyncClient` con `timeout = EXTERNAL_TIMEOUT_SECONDS` (máximo 5.0 s).
- **Fallback:** ninguno. Un solo intento, sin reintentos, sin caché y sin fuente alternativa. Si falla se responde `503` sin cobrar y el cliente puede reintentar con el mismo comprobante.

GoPlus responde `{"code": int, "message": str, "result": object | null}` con HTTP 200 aun cuando falla. Interpretación:

| Condición | Resultado |
|---|---|
| `code == 1` y `result` tiene al menos una entrada que es un objeto | Datos del token = primera entrada de `result`. |
| `code == 1` y `result` es `{}` o `null` | `404` (GoPlus no conoce el token). |
| `code == 7012` | `404` (no es un token SPL fungible). |
| Cualquier otro `code` (p. ej. `4029` cuota excedida, `5000` error interno) | `503` |
| Timeout, error de red, HTTP ≠ 200, cuerpo que no es JSON u objeto con forma inesperada | `503` |

### 4.3 Banderas

Lectura de campos de GoPlus:

- **Activo:** el valor es `"1"` o `1`. Ausente, `""`, `"0"` o cualquier otro valor = no activo.
- **Autoridad activa (Solana):** el campo es un objeto cuyo `status` es `"1"`.
- **Tasa:** cadena decimal que expresa una proporción (`"0.05"` = 5 %). Ausente, `""` o no numérica = `null`, y no dispara ninguna bandera.

Clase de cada bandera:

- **Bloqueante:** impide operar. Severidad `critical`. Nunca se ignora.
- **Autoridad:** capacidad que conserva el emisor. Severidad `critical` o `warning`. Se ignora en el veredicto si el token es de confianza.

**Red `base`** — token de confianza si `trust_list` está activo.

| Orden | Código | Condición | Severidad | Clase |
|---|---|---|---|---|
| 1 | `HONEYPOT` | `is_honeypot` activo | critical | Bloqueante |
| 2 | `CANNOT_BUY` | `cannot_buy` activo | critical | Bloqueante |
| 3 | `CANNOT_SELL_ALL` | `cannot_sell_all` activo | critical | Bloqueante |
| 4 | `HIGH_BUY_TAX` | `buy_tax` ≥ 0.10 | critical | Bloqueante |
| 5 | `HIGH_SELL_TAX` | `sell_tax` ≥ 0.10 | critical | Bloqueante |
| 6 | `OWNER_CAN_CHANGE_BALANCE` | `owner_change_balance` activo | critical | Autoridad |
| 7 | `SELF_DESTRUCT` | `selfdestruct` activo | critical | Autoridad |
| 8 | `NOT_OPEN_SOURCE` | `is_open_source` es `"0"` o `0` | warning | Autoridad |
| 9 | `PROXY_CONTRACT` | `is_proxy` activo | warning | Autoridad |
| 10 | `MINTABLE` | `is_mintable` activo | warning | Autoridad |
| 11 | `HIDDEN_OWNER` | `hidden_owner` activo | warning | Autoridad |
| 12 | `CAN_TAKE_BACK_OWNERSHIP` | `can_take_back_ownership` activo | warning | Autoridad |
| 13 | `TRANSFER_PAUSABLE` | `transfer_pausable` activo | warning | Autoridad |
| 14 | `BLACKLIST_FUNCTION` | `is_blacklisted` activo | warning | Autoridad |
| 15 | `TAX_MODIFIABLE` | `slippage_modifiable` activo | warning | Autoridad |

**Red `solana`** — token de confianza si `trusted_token` está activo.

| Orden | Código | Condición | Severidad | Clase |
|---|---|---|---|---|
| 1 | `NON_TRANSFERABLE` | `non_transferable` activo | critical | Bloqueante |
| 2 | `DEFAULT_ACCOUNT_FROZEN` | `default_account_state` es `"2"` o `2` | critical | Bloqueante |
| 3 | `HIGH_TRANSFER_FEE` | `transfer_fee.current_fee_rate.fee_rate` ≥ 0.10 | critical | Bloqueante |
| 4 | `BALANCE_MUTABLE` | `balance_mutable_authority` con autoridad activa | critical | Autoridad |
| 5 | `MINTABLE` | `mintable` con autoridad activa | warning | Autoridad |
| 6 | `FREEZABLE` | `freezable` con autoridad activa | warning | Autoridad |
| 7 | `CLOSABLE` | `closable` con autoridad activa | warning | Autoridad |
| 8 | `TRANSFER_FEE_UPGRADABLE` | `transfer_fee_upgradable` con autoridad activa | warning | Autoridad |
| 9 | `TRANSFER_HOOK` | `transfer_hook` es una lista no vacía | warning | Autoridad |

No se evalúa `metadata_mutable`: es habitual en tokens legítimos.

`flags` siempre lista todas las banderas detectadas, aunque el token sea de confianza.

### 4.4 Veredicto

Banderas efectivas = todas si el token no es de confianza; solo las bloqueantes si lo es.

1. Alguna bandera efectiva `critical` → `REJECT`.
2. Si no, alguna bandera efectiva `warning` → `CAUTION`.
3. Si no → `SAFE`.

### 4.5 Mapeo de campos de salida

| Salida | `base` | `solana` |
|---|---|---|
| `token_name` | `token_name` | `metadata.name` |
| `token_symbol` | `token_symbol` | `metadata.symbol` |
| `holder_count` | `holder_count` | `holder_count` |
| `total_supply` | `total_supply` | `total_supply` |
| `buy_tax_pct` | `buy_tax × 100` | `null` |
| `sell_tax_pct` | `sell_tax × 100` | `null` |
| `transfer_fee_pct` | `null` | `transfer_fee.current_fee_rate.fee_rate × 100` |

Cadenas vacías o campos ausentes se devuelven como `null`. `holder_count` no numérico se devuelve como `null`.

### 4.6 Limitación conocida

La API pública de GoPlus tiene una cuota baja por IP de origen. Al excederla responde `code 4029`, que este módulo traduce a `503` sin cobro.

## 5. Matriz de Errores HTTP

| HTTP | `error` | Cuándo | ¿Cobra? |
|---|---|---|---|
| `401` | `invalid_api_key` | `X-API-Key` desconocida. | No |
| `402` | `payment_required` | Sin `X-API-Key` ni `X-Payment-Tx`. El cuerpo incluye las billeteras USDC de Base y Solana, `amount_usdc = "0.10"` y `credits_required = 2`. | No |
| `402` | `insufficient_credits` | Menos de 2 créditos. | No |
| `402` | `invalid_payment_proof`, `payment_already_used`, `payment_not_confirmed` | Ver spec 00. | No |
| `404` | `not_found` | GoPlus no tiene datos del token. | No |
| `422` | — (formato FastAPI) | Red no soportada, dirección con formato inválido para la red, campo faltante, campo adicional o tipo incorrecto. | No |
| `429` | `rate_limit_exceeded` | Ver spec 00. | No |
| `503` | `upstream_unavailable` | GoPlus falló, superó el timeout o devolvió un `code` de error. | No |
| `503` | `payment_verification_unavailable` | Ver spec 00. | No |

## 6. Criterios de Aceptación (Checklist QA)

- [ ] **PT-01** Camino feliz Base con API key: `200`, `verdict = "SAFE"`, `flags = []`, se descuentan exactamente 2 créditos, una fila en `cobros`, y GoPlus recibe `/api/v1/token_security/8453` con `contract_addresses`.
- [ ] **PT-02** Camino feliz Solana con API key: `200`, GoPlus recibe `/api/v1/solana/token_security`, nombre y símbolo salen de `metadata`.
- [ ] **PT-03** Camino feliz con `X-Payment-Tx` de Base: `200`, `billing = {"method": "x402_usdc", "amount_usdc": "0.10", "credits_charged": 0}`, y el RPC verifica un importe de 100000 unidades.
- [ ] **PT-04** Sin headers de pago: `402 payment_required` con ambas billeteras, `amount_usdc = "0.10"`, `credits_required = 2`; GoPlus no se llama.
- [ ] **PT-05** Con 1 crédito: `402 insufficient_credits`, saldo intacto, GoPlus no se llama.
- [ ] **PT-06** Cuerpos inválidos → `422`, créditos intactos, GoPlus no se llama: red `ethereum`, red en mayúsculas, dirección EVM corta, dirección EVM con `network = solana`, dirección Solana con `network = base`, dirección Solana con caracteres fuera de base58, campo faltante, campo adicional, tipo incorrecto.
- [ ] **PT-07** GoPlus con timeout, error de red, HTTP 500, cuerpo no JSON, `code 4029` o `code 5000` → `503 upstream_unavailable`, créditos intactos, sin fila en `cobros`.
- [ ] **PT-08** Pago x402 válido y GoPlus caído → `503`; el mismo comprobante funciona en el reintento.
- [ ] **PT-09** Token desconocido (`code 1` con `result = {}`, y `code 7012` en Solana) → `404 not_found` sin cobro.
- [ ] **PT-10** `is_honeypot = "1"` → `REJECT` con `HONEYPOT` de severidad `critical`.
- [ ] **PT-11** Umbral de impuestos: `0.0999` no dispara bandera; `0.10` dispara `HIGH_BUY_TAX` / `HIGH_SELL_TAX` y `REJECT`; `buy_tax_pct` y `sell_tax_pct` reflejan el porcentaje.
- [ ] **PT-12** Solo banderas `warning` (`MINTABLE`, `NOT_OPEN_SOURCE`, `PROXY_CONTRACT`) → `CAUTION`, en el orden de la tabla.
- [ ] **PT-13** Token de confianza en Base con banderas de autoridad → `SAFE`, `trusted = true`, y las banderas siguen listadas; con una bloqueante → `REJECT`.
- [ ] **PT-14** Solana: `mintable` y `freezable` activos → `CAUTION`; `balance_mutable_authority` activo → `REJECT`; comisión `0.10` → `REJECT` con `transfer_fee_pct = 10.0`; comisión `0.0269` → sin bandera y `transfer_fee_pct = 2.69`; `non_transferable` → `REJECT`; `default_account_state = "2"` → `REJECT`; `transfer_hook` no vacío → `CAUTION`.
- [ ] **PT-15** Token de confianza en Solana con `balance_mutable_authority`, `mintable` y `freezable` activos → `SAFE`.
- [ ] **PT-16** Respuesta escasa de GoPlus (campos ausentes o `""`) → `200` con `null` en los campos sin dato y sin banderas espurias.
- [ ] **PT-17** `request_id` del cuerpo coincide con el header `X-Request-ID`.
- [ ] **PT-18** `GET /mcp/tools` incluye `scan_pre_trade_risk` con `endpoint = "/v1/pre-trade"`, `price_usdc = "0.10"`, `credits = 2`, redes `base` y `solana`, e `inputSchema` con `additionalProperties = false` y `network` y `token_address` obligatorios.
- [ ] **PT-19** `llms.txt` documenta `POST /v1/pre-trade`, `0.10 USDC`, 2 créditos, `X-Payment-Tx`, `X-API-Key` y un ejemplo de invocación.
- [ ] **PT-20** `GET /openapi.json` documenta la ruta con sus respuestas `200`, `401`, `402`, `404`, `422`, `429` y `503`, y los esquemas `PreTradeRequest`, `PreTradeResponse`, `PaymentRequiredResponse` y `ErrorResponse`.

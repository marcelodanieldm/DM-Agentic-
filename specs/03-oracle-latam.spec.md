# Spec 03 — Oráculo Cambiario LatAm

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Módulo | `oracle_latam` |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | `specs/00-core-gateway.spec.md` |
| Origen | Migración de `POST /v1/oracle-latam` de `agentic_gateway_starter.py` |
| Archivos | `src/schemas/oracle_latam.py`, `src/services/oracle_latam_service.py`, `src/modules/oracle_latam.py` |
| Pruebas | `tests/test_oracle_latam.py` |

**Propósito de negocio.** Entregar a un agente la brecha entre el dólar oficial argentino, el dólar blue y el precio P2P de USDT, con una bandera de ventana de arbitraje.

**Público consumidor.** Bots M2M de arbitraje y tesorería, y fintechs SaaS con exposición a pesos argentinos.

**Fuera de alcance.** Otros países y alertas regulatorias. El starter aceptaba `indicador = "regulatory_alert"` y cualquier país, cobraba, y devolvía los mismos datos cambiarios o un `501`; ambos casos pasan a ser `422` sin cobro.

## 2. Interfaz HTTP & Monetización Dual

| Concepto | Valor |
|---|---|
| Método y ruta | `POST /v1/oracle-latam` |
| Precio M2M (`x402`) | **0.25 USDC**, pagadero en `base` o `solana`, comprobante en `X-Payment-Tx` |
| Clientes con `X-API-Key` | **1 crédito** por llamada exitosa |
| Herramienta MCP | `get_latam_fx_oracle` |
| Descripción MCP | `Devuelve la brecha cambiaria de Argentina entre el dólar oficial, el dólar blue y el precio P2P de USDT, e indica si hay ventana de arbitraje.` |

## 3. Contrato de Datos (Pydantic v2)

### 3.1 `OracleLatamRequest`

No admite campos adicionales. El cuerpo `{}` es válido.

| Campo | Tipo | Default | Validación |
|---|---|---|---|
| `pais` | `"AR"` | `"AR"` | Se acepta en minúsculas y se normaliza a mayúsculas. Cualquier otro valor es inválido. |
| `indicador` | `"fx_arbitrage" \| "p2p_spread"` | `"fx_arbitrage"` | Se devuelve tal cual; ambos valores entregan el mismo bloque `data`. |

```json
{"pais": "AR", "indicador": "fx_arbitrage"}
```

### 3.2 `OracleLatamResponse` (`200 OK`)

| Campo | Tipo | Descripción |
|---|---|---|
| `request_id` | `str` | Igual al header `X-Request-ID`. |
| `timestamp_utc` | `datetime` (UTC) | Momento de la consulta. |
| `pais` | `"AR"` | Eco normalizado. |
| `indicador` | `str` | Eco de la petición. |
| `data` | `FxArbitrageData` | Ver abajo. |
| `billing` | `BillingInfo` | Definido en la spec 00. Reemplaza al campo `facturacion` del starter. |

`FxArbitrageData`:

| Campo | Tipo | Descripción |
|---|---|---|
| `fx_oficial` | `float` | Pesos por dólar, cotización oficial de venta. |
| `fx_blue` | `float` | Pesos por dólar, cotización blue de venta. |
| `usdt_p2p_promedio` | `float` | Pesos por USDT, promedio P2P, 2 decimales. El starter lo llamaba `usdc_p2p_promedio`, pero el activo consultado es USDT. |
| `brecha_blue_porcentual` | `float` | 2 decimales. |
| `brecha_p2p_porcentual` | `float` | 2 decimales. |
| `ventana_arbitraje_detectada` | `bool` | Ver 4.3. |
| `fuentes` | `list[str]` | URLs consultadas. |

```json
{
  "request_id": "5d0c9f6e2b7a4c1d8e3f0a9b6c5d4e3f",
  "timestamp_utc": "2026-12-05T01:00:00Z",
  "pais": "AR",
  "indicador": "fx_arbitrage",
  "data": {
    "fx_oficial": 1645.0,
    "fx_blue": 1660.0,
    "usdt_p2p_promedio": 1765.27,
    "brecha_blue_porcentual": 0.91,
    "brecha_p2p_porcentual": 7.31,
    "ventana_arbitraje_detectada": true,
    "fuentes": [
      "https://dolarapi.com/v1/dolares/oficial",
      "https://dolarapi.com/v1/dolares/blue",
      "https://p2p.binance.com"
    ]
  },
  "billing": {"method": "api_key_credits", "amount_usdc": "0", "credits_charged": 1}
}
```

## 4. Lógica de Negocio y Fuentes Externas

### 4.1 Paso a paso

1. El gateway autoriza el cobro. Nada se descuenta todavía.
2. FastAPI valida el cuerpo (`422` si falla).
3. Consultar las tres fuentes en paralelo (4.2). Si alguna falla → `503`.
4. Calcular brechas y bandera (4.3).
5. Responder `200`. Recién entonces el gateway liquida el cobro.

### 4.2 Fuentes externas (públicas, sin credenciales)

Todas con `httpx.AsyncClient` y `timeout = EXTERNAL_TIMEOUT_SECONDS` (máximo 5.0 s), un solo intento.

| Dato | Petición | Valor leído |
|---|---|---|
| Oficial | `GET {DOLARAPI_BASE_URL}/v1/dolares/oficial` | `venta` |
| Blue | `GET {DOLARAPI_BASE_URL}/v1/dolares/blue` | `venta` |
| P2P | `POST {BINANCE_P2P_BASE_URL}/bapi/c2c/v2/friendly/c2c/adv/search` con cuerpo `{"asset": "USDT", "fiat": "ARS", "tradeType": "BUY", "page": 1, "rows": 10}` | promedio de `data[].adv.price` |

- Un precio es válido si es un número, o un texto numérico, finito, mayor o igual que 10⁻⁹ y menor que 10¹². Un booleano no es válido.
- DolarApi: la respuesta debe ser un objeto JSON con `venta` válido.
- Binance: la respuesta debe ser un objeto JSON con `data` como lista. Los avisos sin `adv.price` válido se descartan; el promedio se calcula sobre los restantes.

**Fallback:** ninguno. No hay caché ni fuente alternativa: si falta cualquiera de los tres datos, la respuesta es `503` sin cobro.

Se considera fallo de una fuente: timeout, error de red, HTTP ≠ 200, cuerpo que no es JSON, forma inesperada, `venta` inválido, o ningún aviso P2P con precio válido.

### 4.3 Reglas de decisión

Los cálculos se hacen con aritmética decimal exacta sobre los valores leídos.

- `brecha_blue = (fx_blue − fx_oficial) / fx_oficial × 100`
- `brecha_p2p = (usdt_p2p_promedio − fx_oficial) / fx_oficial × 100`
- `ventana_arbitraje_detectada = máx(brecha_blue, brecha_p2p) ≥ 3`. La comparación usa los valores sin redondear.
- Los valores de salida se redondean a 2 decimales, mitad hacia arriba.

### 4.4 Limitaciones conocidas

- Los precios P2P son los 10 primeros avisos que devuelve Binance, sin ponderar por volumen ni filtrar por reputación del anunciante.
- `ventana_arbitraje_detectada` es una señal estadística, no una recomendación: no descuenta comisiones, límites de compra ni restricciones cambiarias.

## 5. Matriz de Errores HTTP

| HTTP | `error` | Cuándo | ¿Cobra? |
|---|---|---|---|
| `401` | `invalid_api_key` | `X-API-Key` desconocida. | No |
| `402` | `payment_required` | Sin headers de pago. El cuerpo incluye las billeteras USDC, `amount_usdc = "0.25"` y `credits_required = 1`. | No |
| `402` | `insufficient_credits`, `invalid_payment_proof`, `payment_already_used`, `payment_not_confirmed` | Ver spec 00. | No |
| `422` | — (formato FastAPI) | País distinto de `AR`, indicador no soportado, campo adicional o tipo incorrecto. | No |
| `429` | `rate_limit_exceeded` | Ver spec 00. | No |
| `503` | `upstream_unavailable` | DolarApi o Binance P2P fallaron, superaron el timeout o devolvieron datos inválidos. | No |
| `503` | `payment_verification_unavailable` | Ver spec 00. | No |

## 6. Criterios de Aceptación (Checklist QA)

- [ ] **OL-01** Camino feliz con API key: `200`, valores y brechas correctos, `fuentes` con las tres URLs, se descuenta exactamente 1 crédito y hay una fila en `cobros`.
- [ ] **OL-02** Se hace exactamente una petición a cada fuente, y Binance recibe el cuerpo de 4.2.
- [ ] **OL-03** Camino feliz con `X-Payment-Tx`: el RPC verifica 250000 unidades y `billing.amount_usdc = "0.25"`.
- [ ] **OL-04** Sin headers de pago: `402 payment_required` con `amount_usdc = "0.25"` y `credits_required = 1`; no se consulta ninguna fuente.
- [ ] **OL-05** Cuerpo `{}` usa los valores por defecto; `pais = "ar"` se normaliza a `AR`; `indicador = "p2p_spread"` se devuelve tal cual.
- [ ] **OL-06** Cuerpos inválidos → `422` sin cobro y sin consultar fuentes: `pais = "BR"`, `pais` vacío, `indicador = "regulatory_alert"`, indicador desconocido, campo adicional, tipo incorrecto.
- [ ] **OL-07** Umbral: brecha de exactamente `3.00 %` activa la ventana; `2.999 %` no. Basta con que una de las dos brechas alcance el umbral.
- [ ] **OL-08** Brechas negativas se informan con su signo y no activan la ventana.
- [ ] **OL-09** Cada fuente caída por separado (timeout, error de red, HTTP 500, HTTP 404, cuerpo no JSON, forma inesperada) → `503 upstream_unavailable`, créditos intactos, sin fila en `cobros`.
- [ ] **OL-10** `venta` inválido (ausente, cero, negativo, texto no numérico, booleano, `null`, no finito, o fuera del rango de magnitud) → `503` sin cobro.
- [ ] **OL-11** Binance sin avisos, con `data` nulo o con todos los precios inválidos → `503`; con algunos inválidos promedia solo los válidos.
- [ ] **OL-12** `venta` y precios P2P se aceptan como número o como texto numérico.
- [ ] **OL-13** Pago x402 válido y una fuente caída → `503`; el mismo comprobante funciona en el reintento.
- [ ] **OL-14** `request_id` coincide con `X-Request-ID`; `timestamp_utc` está en UTC.
- [ ] **OL-15** `GET /mcp/tools` incluye `get_latam_fx_oracle` con `endpoint = "/v1/oracle-latam"`, `price_usdc = "0.25"`, `credits = 1` y ningún campo obligatorio; `llms.txt` documenta la ruta, su precio y un ejemplo.

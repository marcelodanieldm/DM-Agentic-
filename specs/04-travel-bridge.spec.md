# Spec 04 — Travel Bridge

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Módulo | `travel_bridge` |
| Versión | 2.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | `specs/00-core-gateway.spec.md` |
| Origen | Migración de `POST /v1/travel-bridge` de `agentic_gateway_starter.py` |
| Archivos | `src/schemas/travel_bridge.py`, `src/services/travel_bridge_service.py`, `src/modules/travel_bridge.py` |
| Pruebas | `tests/test_travel_bridge.py` |

**Propósito de negocio.** Exponer a agentes de viaje un catálogo de paquetes turísticos con título localizado al mandarín y medios de pago habituales del viajero chino. La consulta es gratuita; el modelo previsto es comisión por reserva.

**Público consumidor.** Agentes de viaje y asistentes de compra.

**Estado real del módulo.** Es una migración fiel del starter: el catálogo son dos paquetes fijos en el código. No hay inventario en vivo, no se filtra por destino, pasajeros ni presupuesto, y no existe flujo de reserva ni de cobro de comisión.

## 2. Interfaz HTTP & Monetización Dual

| Concepto | Valor |
|---|---|
| Método y ruta | `POST /v1/travel-bridge` |
| Precio M2M (`x402`) | **Gratis** |
| Clientes con `X-API-Key` | **0 créditos** |
| Herramienta MCP | `search_china_ready_travel` |
| Descripción MCP | `Returns a fixed catalog of travel packages with titles in Mandarin, English or Spanish and the payment methods each accepts, including Alipay and WeChat Pay. Free to call.` |

Es una ruta gratuita según la spec 00: pasa por el rate-limit, ignora los headers de pago y no registra cobros.

## 3. Contrato de Datos (Pydantic v2)

**Cambios en 2.0.0 (2026-12-10).** Por la spec 06, los nombres de campo pasan al inglés y `output_language = "en"` devuelve un título en inglés. Es un cambio incompatible con 1.0.0; se acepta porque la ruta todavía no tiene clientes. `settlement_note` deja de describir una reserva por webhook que no existe.

| 1.0.0 | 2.0.0 |
|---|---|
| `destino` | `destination` |
| `idioma_salida` | `output_language` |
| `pasajeros` | `passengers` |
| `presupuesto_usd` | `budget_usd` |
| `consulta` | `query` |
| `resultados` | `results` |
| `nota_liquidacion` | `settlement_note` |
| `id_paquete` | `package_id` |
| `destino` (paquete) | `destination` |
| `titulo_localizado` | `localized_title` |
| `precio_neto_usd` | `net_price_usd` |
| `comision_plataforma_pct` | `platform_fee_pct` |
| `metodos_pago_habilitados` | `payment_methods` |
| `cupos_disponibles` | `available_slots` |

### 3.1 `TravelSearchRequest`

No admite campos adicionales. Se recortan los espacios de los extremos.

| Campo | Tipo | Default | Validación |
|---|---|---|---|
| `destination` | `str` | — (obligatorio) | 1 a 120 caracteres. |
| `output_language` | `"zh-CN" \| "en" \| "es"` | `"zh-CN"` | |
| `passengers` | `int` | `2` | 1 a 20. |
| `budget_usd` | `float` | `1500.0` | Mayor que 0. |

```json
{"destination": "Patagonia", "output_language": "zh-CN", "passengers": 2, "budget_usd": 1500.0}
```

### 3.2 `TravelSearchResponse` (`200 OK`)

| Campo | Tipo | Descripción |
|---|---|---|
| `query` | `TravelSearchRequest` | Eco de la petición con los valores por defecto aplicados. |
| `results` | `list[TravelPackage]` | Los paquetes del catálogo, en orden fijo. |
| `settlement_note` | `str` | Texto fijo: `Indicative catalog: prices and slots are not live availability, and there is no online booking.` |

`TravelPackage`:

| Campo | Tipo |
|---|---|
| `package_id` | `str` |
| `destination` | `str` |
| `localized_title` | `str` |
| `net_price_usd` | `float` |
| `platform_fee_pct` | `float` |
| `payment_methods` | `list[str]` |
| `available_slots` | `int` |

## 4. Lógica de Negocio y Fuentes Externas

### 4.1 Paso a paso

1. El gateway aplica el rate-limit y autoriza con `method = "free"`.
2. FastAPI valida el cuerpo (`422` si falla).
3. Devolver los dos paquetes del catálogo (4.2) con el título según `output_language`.

No hay fuentes externas, timeouts ni fallback.

### 4.2 Catálogo

| `package_id` | `destination` | `net_price_usd` | `platform_fee_pct` | `payment_methods` | `available_slots` |
|---|---|---|---|---|---|
| `PAT-GLACIER-VIP-01` | `El Calafate & Ushuaia (Patagonia)` | 1420.0 | 15.0 | Alipay, WeChat Pay, USDC, Stripe | 4 |
| `AFR-SAFARI-LUX-02` | `Maasai Mara (Kenya) - Europe connection` | 2150.0 | 14.0 | Alipay, WeChat Pay, USDC | 2 |

`localized_title`:

| `package_id` | `zh-CN` | `en` | `es` |
|---|---|---|---|
| `PAT-GLACIER-VIP-01` | `阿根廷巴塔哥尼亚冰川私人定制摄影之旅 (4天3晚)` | `Private Patagonia Glacier Expedition (4D/3N)` | `Expedición Privada Glaciares Patagonia (4D/3N)` |
| `AFR-SAFARI-LUX-02` | `肯尼亚马赛马拉奢华帐篷野生动物观察之旅` | `Private Photo Safari in the Maasai Mara` | `Safari Fotográfico Privado Masái Mara` |

### 4.3 Reglas de decisión

- `output_language` elige el título: `zh-CN` mandarín, `en` inglés, `es` español.
- `destination`, `passengers` y `budget_usd` se validan y se devuelven en `query`, pero no filtran los resultados.

### 4.4 Limitaciones conocidas

- `available_slots` y los precios son valores fijos, no disponibilidad real.

## 5. Matriz de Errores HTTP

| HTTP | `error` | Cuándo |
|---|---|---|
| `402` | — | Nunca: la ruta es gratuita. |
| `422` | — (formato FastAPI) | `destination` faltante, vacío o demasiado largo; idioma no soportado; `passengers` fuera de 1 a 20; `budget_usd` ≤ 0; campo adicional; tipo incorrecto. |
| `429` | `rate_limit_exceeded` | Ver spec 00. |
| `503` | — | Nunca: no hay fuentes externas. |

## 6. Criterios de Aceptación (Checklist QA)

- [ ] **TB-01** Camino feliz sin headers de pago: `200` con los dos paquetes en orden, títulos en mandarín y `settlement_note` fija.
- [ ] **TB-02** Solo `destination`: `query` muestra los valores por defecto (`zh-CN`, 2, 1500.0).
- [ ] **TB-03** `output_language = "es"` → títulos en español; `"en"` → títulos en inglés.
- [ ] **TB-04** `destination`, `passengers` y `budget_usd` no cambian `results`.
- [ ] **TB-05** Con `X-API-Key` válida no se descuentan créditos ni se escribe en `cobros`; con una API key inventada o un `X-Payment-Tx` cualquiera responde `200` igual y no llama a ningún RPC.
- [ ] **TB-06** Cuerpos inválidos → `422`: sin `destination`, `destination` vacío o de 121 caracteres, idioma `fr`, `passengers` 0 y 21, `budget_usd` 0 y negativo, campo adicional, tipo incorrecto.
- [ ] **TB-07** Límites válidos: `passengers` 1 y 20, `destination` de 120 caracteres.
- [ ] **TB-08** Superado el rate-limit → `429 rate_limit_exceeded`.
- [ ] **TB-10** Los nombres de campo de 1.0.0 (`destino`, `idioma_salida`…) se rechazan con `422`.
- [ ] **TB-09** `GET /mcp/tools` incluye `search_china_ready_travel` con `endpoint = "/v1/travel-bridge"`, `price_usdc = "0"`, `credits = 0`, `networks = []` y `destination` como único campo obligatorio; `llms.txt` documenta la ruta como gratuita.

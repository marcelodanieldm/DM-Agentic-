# Spec 04 — Travel Bridge

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Módulo | `travel_bridge` |
| Versión | 1.0.0 |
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
| Descripción MCP | `Devuelve un catálogo fijo de paquetes turísticos con título en mandarín o español y medios de pago Alipay y WeChat Pay. Consulta gratuita.` |

Es una ruta gratuita según la spec 00: pasa por el rate-limit, ignora los headers de pago y no registra cobros.

## 3. Contrato de Datos (Pydantic v2)

Los nombres de campo son los del starter.

### 3.1 `TravelSearchRequest`

No admite campos adicionales. Se recortan los espacios de los extremos.

| Campo | Tipo | Default | Validación |
|---|---|---|---|
| `destino` | `str` | — (obligatorio) | 1 a 120 caracteres. |
| `idioma_salida` | `"zh-CN" \| "en" \| "es"` | `"zh-CN"` | |
| `pasajeros` | `int` | `2` | 1 a 20. |
| `presupuesto_usd` | `float` | `1500.0` | Mayor que 0. |

```json
{"destino": "Patagonia", "idioma_salida": "zh-CN", "pasajeros": 2, "presupuesto_usd": 1500.0}
```

### 3.2 `TravelSearchResponse` (`200 OK`)

| Campo | Tipo | Descripción |
|---|---|---|
| `consulta` | `TravelSearchRequest` | Eco de la petición con los valores por defecto aplicados. |
| `resultados` | `list[TravelPackage]` | Los paquetes del catálogo, en orden fijo. |
| `nota_liquidacion` | `str` | Texto fijo: `Reserva instantánea vía webhook con retención automática de comisión.` |

`TravelPackage`:

| Campo | Tipo |
|---|---|
| `id_paquete` | `str` |
| `destino` | `str` |
| `titulo_localizado` | `str` |
| `precio_neto_usd` | `float` |
| `comision_plataforma_pct` | `float` |
| `metodos_pago_habilitados` | `list[str]` |
| `cupos_disponibles` | `int` |

## 4. Lógica de Negocio y Fuentes Externas

### 4.1 Paso a paso

1. El gateway aplica el rate-limit y autoriza con `method = "free"`.
2. FastAPI valida el cuerpo (`422` si falla).
3. Devolver los dos paquetes del catálogo (4.2) con el título según `idioma_salida`.

No hay fuentes externas, timeouts ni fallback.

### 4.2 Catálogo

| `id_paquete` | `destino` | `precio_neto_usd` | `comision_plataforma_pct` | `metodos_pago_habilitados` | `cupos_disponibles` |
|---|---|---|---|---|---|
| `PAT-GLACIER-VIP-01` | `El Calafate & Ushuaia (Patagonia)` | 1420.0 | 15.0 | Alipay, WeChat Pay, USDC, Stripe | 4 |
| `AFR-SAFARI-LUX-02` | `Masái Mara (Kenia) - Conexión Europa` | 2150.0 | 14.0 | Alipay, WeChat Pay, USDC | 2 |

`titulo_localizado`:

| `id_paquete` | `zh-CN` | `en` y `es` |
|---|---|---|
| `PAT-GLACIER-VIP-01` | `阿根廷巴塔哥尼亚冰川私人定制摄影之旅 (4天3晚)` | `Expedición Privada Glaciares Patagonia (4D/3N)` |
| `AFR-SAFARI-LUX-02` | `肯尼亚马赛马拉奢华帐篷野生动物观察之旅` | `Safari Fotográfico Privado Masái Mara` |

### 4.3 Reglas de decisión

- `idioma_salida = "zh-CN"` → título en mandarín. Cualquier otro valor aceptado → título en español (no existe traducción al inglés).
- `destino`, `pasajeros` y `presupuesto_usd` se validan y se devuelven en `consulta`, pero no filtran los resultados.

### 4.4 Limitaciones conocidas

- `cupos_disponibles` y los precios son valores fijos, no disponibilidad real.
- `nota_liquidacion` describe una reserva por webhook que no está implementada.

## 5. Matriz de Errores HTTP

| HTTP | `error` | Cuándo |
|---|---|---|
| `402` | — | Nunca: la ruta es gratuita. |
| `422` | — (formato FastAPI) | `destino` faltante, vacío o demasiado largo; idioma no soportado; `pasajeros` fuera de 1 a 20; `presupuesto_usd` ≤ 0; campo adicional; tipo incorrecto. |
| `429` | `rate_limit_exceeded` | Ver spec 00. |
| `503` | — | Nunca: no hay fuentes externas. |

## 6. Criterios de Aceptación (Checklist QA)

- [ ] **TB-01** Camino feliz sin headers de pago: `200` con los dos paquetes en orden, títulos en mandarín y `nota_liquidacion` fija.
- [ ] **TB-02** Solo `destino`: `consulta` muestra los valores por defecto (`zh-CN`, 2, 1500.0).
- [ ] **TB-03** `idioma_salida = "es"` y `"en"` → títulos en español.
- [ ] **TB-04** `destino`, `pasajeros` y `presupuesto_usd` no cambian `resultados`.
- [ ] **TB-05** Con `X-API-Key` válida no se descuentan créditos ni se escribe en `cobros`; con una API key inventada o un `X-Payment-Tx` cualquiera responde `200` igual y no llama a ningún RPC.
- [ ] **TB-06** Cuerpos inválidos → `422`: sin `destino`, `destino` vacío o de 121 caracteres, idioma `fr`, `pasajeros` 0 y 21, `presupuesto_usd` 0 y negativo, campo adicional, tipo incorrecto.
- [ ] **TB-07** Límites válidos: `pasajeros` 1 y 20, `destino` de 120 caracteres.
- [ ] **TB-08** Superado el rate-limit → `429 rate_limit_exceeded`.
- [ ] **TB-09** `GET /mcp/tools` incluye `search_china_ready_travel` con `endpoint = "/v1/travel-bridge"`, `price_usdc = "0"`, `credits = 0`, `networks = []` y `destino` como único campo obligatorio; `llms.txt` documenta la ruta como gratuita.

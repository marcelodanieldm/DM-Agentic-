# SPEC-04: Conector Turístico Global (China-Ready) & Oráculo E-Sports Asia

## 1. Objetivo
Exponer dos sub-servicios de alto margen: (a) adaptación cultural al chino mandarín y cotización de experiencias turísticas para WeChat/Alipay, y (b) validación de telemetría/cuotas en tiempo real para ecosistemas de e-sports asiáticos.

## 2. Interfaz HTTP & Monetización Dual
- **Ruta A:** `POST /v1/tourism/china-adapt` -> `0.20 USDC` (o `4 créditos`) | MCP: `adapt_tourism_for_china`
- **Ruta B:** `POST /v1/esports/match-oracle` -> `0.10 USDC` (o `2 créditos`) | MCP: `verify_esports_telemetry`

## 3. Contrato de Datos (Pydantic v2)
### Ruta A (`POST /v1/tourism/china-adapt`):
- **Request:** `experience_title` (str), `description_es_en` (str), `net_price_usd` (float, gt=0), `destination_region` (Literal["LATAM", "USA", "EUROPE", "AFRICA"]).
- **Response (200 OK):** `title_zh_cn` (str), `xiaohongshu_copy_zh` (str), `suggested_retail_cny` (float, incluye margen 15% + tasa FX), `alipay_wechat_ready` (bool).

### Ruta B (`POST /v1/esports/match-oracle`):
- **Request:** `game` (Literal["LOL", "VALORANT", "CS2", "DOTA2"]), `match_id` (str), `region` (Literal["KR", "CN", "SEA", "GLOBAL"]).
- **Response (200 OK):** `match_id` (str), `status` (Literal["LIVE", "FINISHED", "UNVERIFIED"]), `integrity_score` (float, 0.0 a 1.0), `settlement_ready` (bool).

## 4. Lógica de Negocio
1. En Ruta A, calcular precio final en yuanes (`net_price_usd * 1.15 * 7.25`) y generar ficha optimizada para Xiaohongshu (emojis, etiquetas visuales y énfasis en fotografía/seguridad) en chino simplificado vía Gemini Flash.
2. En Ruta B, validar estructura de `match_id` y consultar fuente de telemetría configurada con timeout de `3.0s`.

## 5. Criterios de Aceptación
- [ ] Cobro dual `402` / `X-API-Key` operativo en ambas rutas.
- [ ] Verificar que `suggested_retail_cny` aplique exactamente el margen comercial del 15%.
- [ ] Verificar rechazo `422` si `net_price_usd <= 0`.

## 6. Aclaraciones de implementación (agregadas por el agente, 2026-12-05)

Las secciones 1 a 5 son el texto original. Estas aclaraciones resuelven lo que ese texto no definía; se propusieron al usuario antes de implementar.

### 6.1 Ruta B: no implementada
`POST /v1/esports/match-oracle` no está publicada y responde `404`. La spec pide "consultar fuente de telemetría configurada", pero no define proveedor, URL ni credencial, ni el formato de `match_id`, ni cómo se calculan `integrity_score` y `settlement_ready`. Devolver esos valores sin una fuente real sería inventarlos. Se implementa cuando el usuario defina el proveedor y las reglas.

### 6.2 Ruta A: contrato
- El request no admite campos adicionales y recorta los espacios de los extremos.
- `experience_title`: 1 a 200 caracteres. `description_es_en`: 1 a 4000 caracteres. Los topes acotan el costo de cada llamada a Gemini.
- `net_price_usd`: finito, mayor que 0 y menor o igual que 1 000 000 000.
- La respuesta tiene exactamente los cuatro campos de la sección 3.

### 6.3 Ruta A: precio
`suggested_retail_cny = net_price_usd × 1.15 × 7.25`, con aritmética decimal exacta y redondeado a 2 decimales, mitad hacia arriba. El tipo de cambio 7.25 es una constante: no se actualiza con el mercado.

### 6.4 Ruta A: ficha
- Mismo modelo que la spec 02 (`GEMINI_MODEL`, por defecto `gemini-3.1-flash-lite`), con timeout de 3.5 s y un solo intento. Medición del 2026-12-05: 1.2 a 1.6 s.
- La petición lleva `systemInstruction`, un único mensaje de usuario con el JSON `{experience_title, description_es_en, destination_region, suggested_retail_cny}` y `generationConfig = {"temperature": 0, "responseMimeType": "application/json"}`.
- Gemini debe devolver un objeto JSON con `title_zh_cn` y `xiaohongshu_copy_zh`, ambos textos no vacíos. Cualquier otra forma es un fallo de la fuente.
- `title_zh_cn` se trunca a 200 caracteres y `xiaohongshu_copy_zh` a 2000.
- `alipay_wechat_ready` es `true` solo si ambos textos contienen al menos un carácter chino.
- Si Gemini falla, supera el timeout, devuelve una forma inválida o falta `GEMINI_API_KEY`: `503 upstream_unavailable` sin cobro.

### 6.5 Matriz de errores (Ruta A)
| HTTP | `error` | Cuándo | ¿Cobra? |
|---|---|---|---|
| `401` | `invalid_api_key` | `X-API-Key` desconocida. | No |
| `402` | `payment_required` y demás de la spec 00 | Falta el pago, es inválido o no alcanzan los créditos. | No |
| `422` | — | `net_price_usd` ≤ 0, campo faltante, vacío, demasiado largo, adicional, de tipo incorrecto, o región fuera de la lista. | No |
| `429` | `rate_limit_exceeded` | Ver spec 00. | No |
| `503` | `upstream_unavailable` | Gemini falló o devolvió una ficha inválida. | No |

### 6.6 Otros
- `/v1/travel-bridge` sigue publicada y se rige por `specs/04-travel-bridge.spec.md`.
- `alipay_wechat_ready` no indica que exista una integración de pago: solo que la ficha está en chino.
- El texto de la experiencia se envía a Google.

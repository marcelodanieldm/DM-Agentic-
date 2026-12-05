# Spec 05 — Webhook de Pagos Fiat

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Módulo | `fiat_webhook` |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | `specs/00-core-gateway.spec.md` |
| Origen | Migración de `POST /webhooks/payment` de `agentic_gateway_starter.py` |
| Archivos | `src/webhooks.py`, `src/schemas/webhooks.py`, `src/ledger.py` (`create_api_key`) |
| Pruebas | `tests/test_fiat_webhook.py` |

**Propósito de negocio.** Convertir una compra en Lemon Squeezy en una API key prepaga con créditos. Es la única vía de alta de API keys del Hub.

**Público consumidor.** Lemon Squeezy (servidor a servidor). No lo llaman clientes ni agentes.

**Ubicación.** Forma parte de la capa de cobro del Core Gateway, no de `/src/modules`: da de alta créditos.

## 2. Interfaz HTTP & Monetización Dual

| Concepto | Valor |
|---|---|
| Método y ruta | `POST /webhooks/payment` |
| Precio / créditos | No aplica: no es una ruta monetizada ni usa `verify_payment_or_credits`. |
| Herramienta MCP | Ninguna. No aparece en `/mcp/tools`, `llms.txt` ni `openapi.json`. |
| Autenticación | Header `X-Signature`: HMAC-SHA256 en hexadecimal del cuerpo crudo, con clave `LEMON_SQUEEZY_WEBHOOK_SECRET`. |
| Rate-limit | No se aplica. |

## 3. Contrato de Datos (Pydantic v2)

### 3.1 Entrada

Cuerpo JSON de Lemon Squeezy. Solo se leen estos campos; el resto se ignora:

| Ruta en el JSON | Uso |
|---|---|
| `meta.event_name` | Tipo de evento. |
| `data.attributes.user_email` | Nombre del cliente. |
| `data.attributes.first_order_item.user_email` | Nombre del cliente si falta el anterior. |

El cuerpo no se valida con un modelo estricto: es un contrato de un tercero y la firma ya garantiza su origen.

### 3.2 `FiatWebhookResponse` (`200 OK`)

| Campo | Tipo | Descripción |
|---|---|---|
| `recibido` | `bool` | Siempre `true`. |
| `procesado` | `bool` | `true` si se dio de alta una API key. |
| `event` | `str` | `meta.event_name`, o `""` si falta. |
| `creditos` | `int \| None` | Créditos otorgados; `null` si no se procesó. |
| `entrega` | `str \| None` | `Pendiente de proveedor de email.` si se procesó; `null` si no. |

```json
{"recibido": true, "procesado": true, "event": "order_created", "creditos": 1000, "entrega": "Pendiente de proveedor de email."}
```

La respuesta no incluye la API key ni el email del cliente.

## 4. Lógica de Negocio y Fuentes Externas

### 4.1 Paso a paso

1. Si `LEMON_SQUEEZY_WEBHOOK_SECRET` está vacío → `503 webhook_not_configured`.
2. Calcular el HMAC-SHA256 del cuerpo crudo y compararlo en tiempo constante con `X-Signature`, sin distinguir mayúsculas. Si falta o no coincide → `401 invalid_signature`.
3. Interpretar el cuerpo como JSON. Si no es un objeto JSON → `400 invalid_payload`.
4. Si `meta.event_name` no es `order_created` ni `subscription_created` → `200` con `procesado = false`. No se escribe nada.
5. Cliente = primer valor que, tras recortarle los espacios de los extremos, sea un texto no vacío entre `data.attributes.user_email` y `data.attributes.first_order_item.user_email`; si ninguno lo es, `Fiat_Customer`. Se trunca a 254 caracteres.
6. Generar una API key `sk_live_` + 32 caracteres hexadecimales aleatorios y dar de alta una fila en `api_keys` con `key_hash` (SHA-256), `key_prefix` (primeros 12 caracteres), `cliente`, `creditos = 1000` y `provider = "lemon_squeezy"`.
7. Responder `200` con `procesado = true`.

No hay fuentes externas, timeouts ni fallback.

### 4.2 Reglas de decisión

- Eventos que otorgan créditos: `order_created`, `subscription_created`.
- Créditos por evento: **1000**, sin importar el producto ni el importe pagado.
- Cualquier campo con un tipo inesperado se trata como ausente.

### 4.3 Privacidad

Ni la API key en claro ni el email del cliente se escriben en los logs. En la base solo queda el hash de la clave.

### 4.4 Limitaciones conocidas (heredadas del starter)

- **La API key no se entrega a nadie.** Se genera, se guarda su hash y se descarta el valor en claro: no hay proveedor de email conectado. Hasta resolverlo, un comprador no puede usar los créditos que pagó.
- **Sin idempotencia.** Cada entrega del webhook crea una clave nueva; si Lemon Squeezy reintenta, quedan claves duplicadas.
- **Créditos fijos.** No se lee el producto ni el importe.
- **Sin renovaciones ni reembolsos.** Los eventos `subscription_payment_success`, `order_refunded` y similares se ignoran.

## 5. Matriz de Errores HTTP

| HTTP | `error` | Cuándo |
|---|---|---|
| `400` | `invalid_payload` | Firma válida, pero el cuerpo no es un objeto JSON. |
| `401` | `invalid_signature` | `X-Signature` falta o no coincide. |
| `402` | — | Nunca. |
| `422` | — | Nunca: el cuerpo no se valida con un modelo. |
| `429` | — | Nunca: sin rate-limit. |
| `503` | `webhook_not_configured` | `LEMON_SQUEEZY_WEBHOOK_SECRET` vacío. |

Los errores usan `ErrorResponse` de la spec 00.

## 6. Criterios de Aceptación (Checklist QA)

- [ ] **FW-01** `order_created` con firma válida: `200`, `procesado = true`, `creditos = 1000`; hay una fila nueva en `api_keys` con `provider = "lemon_squeezy"`, 1000 créditos, el email como `cliente`, `key_prefix` que empieza con `sk_live_` y `key_hash` de 64 caracteres hexadecimales.
- [ ] **FW-02** `subscription_created` también da de alta una clave.
- [ ] **FW-03** La firma se acepta en mayúsculas.
- [ ] **FW-04** Sin `X-Signature`, con firma incorrecta, con firma de otro secreto, con el cuerpo alterado tras firmar o con firma no ASCII → `401 invalid_signature`; no se crea ninguna clave.
- [ ] **FW-05** Secreto sin configurar → `503 webhook_not_configured`, aunque la firma corresponda a un secreto vacío.
- [ ] **FW-06** Otros eventos (`order_refunded`, sin `meta`, `event_name` no textual) → `200` con `procesado = false`, `creditos = null`; no se crea ninguna clave.
- [ ] **FW-07** Firma válida con cuerpo que no es JSON, o que es una lista → `400 invalid_payload`.
- [ ] **FW-08** El email se toma de `first_order_item.user_email` si falta el principal o está vacío; se le recortan los espacios de los extremos; sin ninguno, o con tipos inesperados, el cliente es `Fiat_Customer`; un email de más de 254 caracteres se trunca.
- [ ] **FW-09** Dos entregas iguales crean dos claves distintas.
- [ ] **FW-10** Ni la respuesta ni los logs contienen el email, el secreto ni ninguna API key (`sk_live_`).
- [ ] **FW-11** La ruta no aparece en `openapi.json`, `/mcp/tools` ni `llms.txt`, responde con `X-Request-ID` y no está sujeta al rate-limit.
- [ ] **FW-12** Una clave dada de alta por `Ledger.create_api_key` sirve para pagar una ruta monetizada y su saldo baja de 1000 al costo de la ruta.

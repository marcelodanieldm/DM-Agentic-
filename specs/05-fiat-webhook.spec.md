# Spec 05 — Webhook de Pagos Fiat

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Módulo | `fiat_webhook` |
| Versión | 1.2.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | `specs/00-core-gateway.spec.md` |
| Origen | Migración de `POST /webhooks/payment` de `agentic_gateway_starter.py` |
| Archivos | `src/webhooks.py`, `src/schemas/webhooks.py`, `src/ledger.py` (`register_api_key`) |
| Pruebas | `tests/test_fiat_webhook.py` |

**Propósito de negocio.** Convertir una compra en Lemon Squeezy en una API key prepaga con créditos. Es la única vía de alta de API keys del Hub.

**Público consumidor.** Lemon Squeezy (servidor a servidor). No lo llaman clientes ni agentes.

**Ubicación.** Forma parte de la capa de cobro del Core Gateway, no de `/src/modules`: da de alta créditos.

**Cambios en 1.1.0.** La API key ya no la genera el gateway: es la *license key* que Lemon Squeezy emite y le muestra al comprador en el recibo. Con eso el comprador recibe su clave sin necesidad de un proveedor de email. Los créditos se otorgan con el evento `license_key_created`; `order_created` y `subscription_created` dejan de otorgarlos (Lemon Squeezy envía ambos para una misma suscripción, lo que duplicaba el alta).

**Cambios en 1.2.0.** El email de entrega de Crossmint pasa al inglés, con el texto en español debajo (4.7, spec 06).

**Configuración que requiere en Lemon Squeezy.** El producto debe tener activada la generación de license keys, y el webhook debe estar suscrito al evento `license_key_created`.

## 2. Interfaz HTTP & Monetización Dual

| Concepto | Valor |
|---|---|
| Método y ruta | `POST /webhooks/payment`. Alias equivalente: `POST /webhooks/lemonsqueezy` (mismo handler, para configurar el webhook con ese nombre en Lemon Squeezy o Crossmint). |
| Precio / créditos | No aplica: no es una ruta monetizada ni usa `verify_payment_or_credits`. |
| Herramienta MCP | Ninguna. No aparece en `/mcp/tools`, `llms.txt` ni `openapi.json`. |
| Autenticación | Dos esquemas, elegidos por el header presente. Sin `svix-signature`: header `X-Signature` (Lemon Squeezy), HMAC-SHA256 en hexadecimal del cuerpo crudo con `LEMON_SQUEEZY_WEBHOOK_SECRET`. Con `svix-signature` (Crossmint): ver sección 4.6. |
| Rate-limit | No se aplica. |

## 3. Contrato de Datos (Pydantic v2)

### 3.1 Entrada

Cuerpo JSON de Lemon Squeezy. Para `license_key_created`, `data` es un objeto *License key*. Solo se leen estos campos; el resto se ignora:

| Ruta en el JSON | Uso |
|---|---|
| `meta.event_name` | Tipo de evento. |
| `data.attributes.key` | License key completa. Pasa a ser la API key del comprador. |
| `data.attributes.user_email` | Nombre del cliente. |
| `data.attributes.disabled` | Si es `true`, la licencia no se da de alta. |
| `data.attributes.status` | Si es `expired` o `disabled`, la licencia no se da de alta. |

El cuerpo no se valida con un modelo estricto: es un contrato de un tercero y la firma ya garantiza su origen.

### 3.2 `FiatWebhookResponse` (`200 OK`)

| Campo | Tipo | Descripción |
|---|---|---|
| `recibido` | `bool` | Siempre `true`. |
| `procesado` | `bool` | `true` si se dio de alta una API key. |
| `event` | `str` | `meta.event_name`, o `""` si falta. |
| `creditos` | `int \| None` | Créditos otorgados; `null` si no se procesó. |
| `entrega` | `str \| None` | `La API key es la license key que Lemon Squeezy entrega al comprador.` si se procesó; `null` si no. |

```json
{"recibido": true, "procesado": true, "event": "license_key_created", "creditos": 1000, "entrega": "La API key es la license key que Lemon Squeezy entrega al comprador."}
```

La respuesta no incluye la API key ni el email del cliente.

## 4. Lógica de Negocio y Fuentes Externas

### 4.1 Paso a paso

1. Si `LEMON_SQUEEZY_WEBHOOK_SECRET` está vacío → `503 webhook_not_configured`.
2. Calcular el HMAC-SHA256 del cuerpo crudo y compararlo en tiempo constante con `X-Signature`, sin distinguir mayúsculas. Si falta o no coincide → `401 invalid_signature`.
3. Interpretar el cuerpo como JSON. Si no es un objeto JSON → `400 invalid_payload`.
4. Si `meta.event_name` no es `license_key_created` → `200` con `procesado = false`. No se escribe nada.
5. Si `data.attributes.disabled` es `true`, o `data.attributes.status` es `expired` o `disabled` → `200` con `procesado = false`. No se escribe nada.
6. License key = `data.attributes.key` con los espacios de los extremos recortados. Si no es un texto que cumpla `^[A-Za-z0-9_-]{20,128}$` → `400 invalid_payload`.
7. Cliente = `data.attributes.user_email` con los espacios de los extremos recortados, si es un texto no vacío; si no, `Fiat_Customer`. Se trunca a 254 caracteres.
8. Dar de alta una fila en `api_keys` con `key_hash` (SHA-256 de la license key), `key_prefix` (sus primeros 8 caracteres), `cliente`, `creditos = 1000` y `provider = "lemon_squeezy"`.
   - Si ya existe una fila con ese `key_hash` → `200` con `procesado = false`. No se modifica el saldo.
9. Responder `200` con `procesado = true`.

No hay fuentes externas, timeouts ni fallback.

### 4.2 Reglas de decisión

- Único evento que otorga créditos: `license_key_created`.
- Créditos por license key: **1000**, sin importar el producto ni el importe pagado.
- Una misma license key se da de alta una sola vez: las reentregas del webhook no vuelven a sumar créditos.
- Cualquier campo con un tipo inesperado se trata como ausente.
- Los eventos del modo de prueba de Lemon Squeezy se procesan igual que los reales.

### 4.3 Uso por el comprador

El comprador envía su license key en el header `X-API-Key`. La comparación distingue mayúsculas de minúsculas.

### 4.4 Privacidad

Ni la license key ni el email del cliente se escriben en los logs ni en la respuesta. En la base quedan el hash de la clave y sus primeros 8 caracteres.

### 4.5 Limitaciones conocidas

- **Sin reembolsos ni revocación.** `order_refunded` y `license_key_updated` se ignoran: una licencia reembolsada o deshabilitada después del alta conserva sus créditos.
- **Sin recarga.** Cada compra crea una license key nueva con su propio saldo; no suma créditos a una clave existente. Las renovaciones de una suscripción (`subscription_payment_success`) no otorgan créditos.
- **Créditos fijos.** No se lee el producto ni el importe.
- **Modo de prueba.** Una compra de prueba hecha por el dueño de la tienda otorga créditos reales.

### 4.6 Crossmint (firma Svix)

Se usa cuando el request trae el header `svix-signature`. El handler de Lemon Squeezy no se ejecuta.

1. Si `CROSSMINT_WEBHOOK_SECRET` está vacío → `503 webhook_not_configured`.
2. Leer `svix-id`, `svix-timestamp` y `svix-signature`. Si falta alguno → `401 invalid_signature`.
3. `svix-timestamp` debe ser entero y estar a no más de 300 s de la hora del servidor (en ambos sentidos). Si no → `401`.
4. Calcular `HMAC-SHA256(clave, "{svix-id}.{svix-timestamp}." + cuerpo_crudo)`, con `clave` = base64 decodificado de `CROSSMINT_WEBHOOK_SECRET` sin el prefijo `whsec_`. Comparar en tiempo constante con cada `v1,<base64>` de `svix-signature` (separadas por espacios; basta una coincidencia). Si ninguna coincide → `401`.
5. Cuerpo JSON objeto, si no → `400 invalid_payload`.
6. Si `type` no es `orders.payment.succeeded`, o `data.payment.status` no es `completed` → `200` con `procesado: false` y `event` = `type`. Crossmint reintenta si no recibe 2xx en 15 s.
7. Si `data.orderId` ya está en `fiat_orders` → `200` con `procesado: false` (reintento ya atendido).
8. Si `data.payment.receiptEmail` no es un email válido → `200` con `procesado: false` y se registra un warning sin datos personales. No hay a quién entregar la clave, así que no se crean créditos.
9. Si `RESEND_API_KEY` está vacío → `503 webhook_not_configured`.
10. Derivar la clave: `sk_live_` + 32 hex de `HMAC-SHA256(CROSSMINT_WEBHOOK_SECRET codificado en UTF-8, "dm-agentic-key:" + orderId)`. Es determinista: un reintento produce la misma clave. Ver 4.7.
11. Enviar el email (sección 4.7). Si falla o supera el timeout → `503 upstream_unavailable`, sin persistir nada.
12. Con el email aceptado, en una sola transacción: insertar la clave en `api_keys` (`provider="crossmint"`, `creditos=1000`, `cliente` = email del comprador) y `orderId` en `fiat_orders`.
13. Responder `200` con `procesado: true`, `event`, `creditos: 1000` y `entrega: "Clave enviada por email al comprador."`. Ni el email ni la clave aparecen en la respuesta.

### 4.7 Entrega por email (Resend)

- `POST https://api.resend.com/emails`, con `Authorization: Bearer <RESEND_API_KEY>` y header `Idempotency-Key: <orderId>`.
- Remitente: `EMAIL_FROM` (default `DM Agentic <no-reply@dmglobal.tech>`). El dominio debe estar verificado en Resend.
- Destinatario: `data.payment.receiptEmail`. Asunto fijo en inglés: `Your DM Agentic API key`. Cuerpo de texto plano con la clave y el saldo (1000 créditos), primero en inglés y debajo en español (desde 1.2.0, spec 06).
- Timeout: `min(external_timeout_seconds, 5.0)`. Cualquier error HTTP o timeout → `UpstreamUnavailableError` (503).
- La clave y el email no se escriben en logs.
- Por la clave derivada, un reintento tras un fallo de base de datos reenvía la misma clave, y Resend deduplica el envío por `Idempotency-Key`.

Tabla nueva `fiat_orders(order_id TEXT PRIMARY KEY, key_hash TEXT NOT NULL, created_at TEXT NOT NULL)`.

## 5. Matriz de Errores HTTP

| HTTP | `error` | Cuándo |
|---|---|---|
| `400` | `invalid_payload` | Firma válida, pero el cuerpo no es un objeto JSON, o un evento `license_key_created` no trae una license key válida. |
| `401` | `invalid_signature` | `X-Signature` falta o no coincide. |
| `402` | — | Nunca. |
| `422` | — | Nunca: el cuerpo no se valida con un modelo. |
| `429` | — | Nunca: sin rate-limit. |
| `503` | `webhook_not_configured` | `LEMON_SQUEEZY_WEBHOOK_SECRET` vacío (firma Lemon Squeezy), `CROSSMINT_WEBHOOK_SECRET` vacío (firma Svix) o `RESEND_API_KEY` vacío (pago Crossmint completado). |
| `503` | `upstream_unavailable` | Resend no responde, responde error o supera el timeout. Nada se persiste; Crossmint reintenta. |

Los errores usan `ErrorResponse` de la spec 00.

## 6. Criterios de Aceptación (Checklist QA)

- [ ] **FW-01** `license_key_created` con firma válida: `200`, `procesado = true`, `creditos = 1000`; hay una fila nueva en `api_keys` cuyo `key_hash` es el SHA-256 de la license key, con `key_prefix` igual a sus primeros 8 caracteres, el email como `cliente`, 1000 créditos y `provider = "lemon_squeezy"`.
- [ ] **FW-02** De punta a punta: antes del webhook la license key recibe `401` en una ruta monetizada; después paga la ruta y su saldo baja de 1000 al costo de la ruta.
- [ ] **FW-03** La firma se acepta en mayúsculas.
- [ ] **FW-04** Sin `X-Signature`, con firma incorrecta, con firma de otro secreto, con el cuerpo alterado tras firmar o con firma no ASCII → `401 invalid_signature`; no se crea ninguna clave.
- [ ] **FW-05** Secreto sin configurar → `503 webhook_not_configured`, aunque la firma corresponda a un secreto vacío.
- [ ] **FW-06** Otros eventos (`order_created`, `subscription_created`, `order_refunded`, `license_key_updated`, sin `meta`, `event_name` no textual) → `200` con `procesado = false`, `creditos = null`; no se crea ninguna clave.
- [ ] **FW-07** Firma válida con cuerpo que no es JSON, o que no es un objeto → `400 invalid_payload`.
- [ ] **FW-08** `license_key_created` sin license key válida (ausente, vacía, no textual, de menos de 20 o más de 128 caracteres, con espacios internos o caracteres fuera de `[A-Za-z0-9_-]`) → `400 invalid_payload`; no se crea ninguna clave. Los espacios de los extremos se recortan.
- [ ] **FW-09** Una reentrega de la misma license key responde `200` con `procesado = false`, no crea otra fila y no repone los créditos ya gastados.
- [ ] **FW-10** Una licencia con `disabled = true`, o con `status` `expired` o `disabled`, no se da de alta (`200`, `procesado = false`); con `status` `inactive`, `active` o ausente sí.
- [ ] **FW-11** El cliente es el email con los espacios recortados; sin email, o con un tipo inesperado, es `Fiat_Customer`; un email de más de 254 caracteres se trunca.
- [ ] **FW-12** Ni la respuesta ni los logs contienen el email, el secreto ni la license key.
- [ ] **FW-13** La ruta no aparece en `openapi.json`, `/mcp/tools` ni `llms.txt`, responde con `X-Request-ID` y no está sujeta al rate-limit.
- [ ] **FW-14** Dos license keys distintas crean dos claves independientes, cada una con 1000 créditos.

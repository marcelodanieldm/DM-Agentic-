# Spec 25 — Avisos de cobro por email

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Módulo | `payment_alerts` |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Specs 00, 05 (Resend) y 11 (token interno) |
| Archivos | `src/services/payment_alerts.py`, `src/payment_webhooks.py`, `src/gateway.py`, `src/ledger.py`, `src/config.py`, `acp-seller/src/offerings.mjs`, `acp-seller/src/index.mjs`, `.github/workflows/deploy.yml` |
| Pruebas | `tests/test_payment_alerts.py`, `acp-seller/test/offerings.test.mjs` |
| Versión del servicio | `SERVICE_VERSION` = `1.19.0` |

**Objetivo.** Que el dueño reciba un email por cada cobro que entra en cualquiera de las vías del Hub y de DM Global, y que cada cobro quede registrado en una tabla `ingresos` que alimente el mapa financiero.

**Vías cubiertas.** x402 en USDC (Base y Solana), trabajos pagos de Virtuals ACP, pedidos pagados en Polar y pagos aprobados en Mercado Pago. El consumo de créditos prepagos no es ingreso nuevo: el cobro ya se avisó al comprar el paquete en Polar.

## 2. Configuración

| Variable | Uso |
|---|---|
| `PAYMENT_ALERT_EMAIL` | Destinatario de los avisos. Vacío: no se manda ningún aviso, pero los cobros se registran igual. Se guarda como secreto (el repositorio es público). |
| `PAYMENT_ALERT_MIN_USDC` | Umbral opcional (default 0). Los cobros en USDC menores no generan email; sí se registran. Los cobros en moneda fiat siempre avisan. |
| `RESEND_API_KEY`, `EMAIL_FROM` | Los mismos de la spec 05. |
| `POLAR_WEBHOOK_SECRET` | Secreto `whsec_…` del endpoint de Polar. |
| `MERCADOPAGO_WEBHOOK_SECRET`, `MERCADOPAGO_ACCESS_TOKEN` | Clave secreta de la firma de webhooks y token de producción para leer el pago. |

## 3. Aviso

- `POST https://api.resend.com/emails`, remitente `EMAIL_FROM`, destinatario `PAYMENT_ALERT_EMAIL`, `Idempotency-Key: cobro:<fuente>:<referencia>`.
- Asunto: `Cobro recibido: <monto> <moneda> · <medio> · <concepto>` (máximo 200 caracteres). Montos con al menos 2 decimales y hasta 6 para USDC.
- Cuerpo en texto plano: monto, medio, concepto, cliente (si la fuente lo informa) y referencia.
- Orden: primero el email, después el registro. Si Resend falla en un webhook, se responde `503` sin registrar nada y el proveedor reintenta; Resend descarta el duplicado por la clave de idempotencia.
- Una referencia ya registrada (`fuente`, `referencia`) no vuelve a avisar: responde `procesado: false`.

Tabla nueva `ingresos(id, timestamp_utc, fuente, referencia, monto TEXT, moneda, concepto, UNIQUE(fuente, referencia))`.

## 4. Vías

### 4.1 x402

Al liquidarse un cobro `x402_usdc` en el middleware, se programa el aviso en segundo plano con referencia `<red>:<tx_ref>`, monto = precio de la ruta y concepto `DM Agentic Hub <ruta>`. El aviso nunca demora ni cambia la respuesta: si Resend falla, se registra el ingreso y un warning en el log.

### 4.2 Polar — `POST /webhooks/polar`

1. Sin `POLAR_WEBHOOK_SECRET` → `503 webhook_not_configured`.
2. Firma Standard Webhooks: headers `webhook-id`, `webhook-timestamp` (±300 s) y `webhook-signature` (`v1,<base64>`, puede haber varias). HMAC-SHA256 de `{id}.{timestamp}.{cuerpo crudo}`. Clave: el base64 decodificado del secreto sin `whsec_` (endpoints creados desde el 8/9/2026) o, si no coincide, los bytes UTF-8 del secreto completo (anteriores). Falla → `401 invalid_signature`.
3. Cuerpo que no es objeto JSON → `400 invalid_payload`.
4. `type` distinto de `order.paid` → `200` con `procesado: false`.
5. Del `data` del pedido: `id` (referencia), `total_amount` en centavos, `currency` (en mayúsculas), `product.name` (concepto) y `customer.email`. Sin id o monto → `200` con `procesado: false`.

### 4.3 Mercado Pago — `POST /webhooks/mercadopago`

1. Sin secreto o sin token → `503 webhook_not_configured`.
2. `data.id` del query string o del cuerpo. Firma `x-signature: ts=<ts>,v1=<hex>`: HMAC-SHA256 con el secreto del manifiesto `id:<data.id>;request-id:<x-request-id>;ts:<ts>;` (el id en minúsculas si es alfanumérico; se omiten las partes ausentes). Falla → `401`.
3. Tópico distinto de `payment` → `200` con `procesado: false`. Id no numérico → `400 invalid_payload`.
4. `GET {MERCADOPAGO_API_BASE_URL}/v1/payments/{id}` con el token. Error o timeout → `503 upstream_unavailable` (Mercado Pago reintenta).
5. Solo `status = approved` avisa: monto `transaction_amount`, moneda `currency_id`, concepto `description` o `external_reference`, cliente `payer.email`.

### 4.4 Virtuals ACP — `POST /internal/payment-notice`

`acp-seller` guarda el presupuesto de cada trabajo al fijarlo y, al recibir `job.completed` con presupuesto mayor que cero, llama a esta ruta con `X-Internal-Token` y `{reference: "<chainId>:<jobId>", amount_usdc, concept: "Virtuals ACP <oferta>"}`. Token ausente o incorrecto → `401 invalid_api_key`. Un fallo de Resend no se propaga.

## 5. Criterios de Aceptación

- [ ] **PA-01** Un `order.paid` firmado manda un email y registra el ingreso; su reentrega no repite el aviso.
- [ ] **PA-02** Firma inválida, sin `webhook-id`, timestamp viejo o no numérico → `401`, sin email ni registro.
- [ ] **PA-03** Un pago aprobado de Mercado Pago avisa; uno pendiente, otro tópico o una firma inválida no.
- [ ] **PA-04** Un cobro x402 liquidado avisa en segundo plano; una llamada con créditos no; Resend caído no cambia la respuesta pagada.
- [ ] **PA-05** El umbral en USDC evita el email pero no el registro.
- [ ] **PA-06** El vendedor de ACP avisa solo trabajos completados con presupuesto mayor que cero, y nunca lanza.
- [ ] **PA-07** Las rutas nuevas no aparecen en `openapi.json`, `/mcp/tools` ni `llms.txt`.

## 6. Limitaciones conocidas

- Si Resend falla en un aviso de x402 o ACP, el ingreso queda registrado sin email; no hay reintento.
- El vendedor de ACP guarda los presupuestos en memoria: un trabajo que se completa después de un reinicio no avisa.
- Los cobros fuera del Hub (transferencias, PayPal, efectivo) no pasan por aquí.

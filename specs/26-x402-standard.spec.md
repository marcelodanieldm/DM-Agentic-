# Spec 26 — Cobro con el estándar x402 v2

| Campo | Valor |
|---|---|
| Versión del servicio | `SERVICE_VERSION` = `1.19.0` |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Archivos | `src/services/x402_service.py`, `src/gateway.py`, `src/ledger.py`, `src/mcp_server.py`, `src/schemas/gateway.py`, `src/schemas/mcp.py` |
| Pruebas | `tests/test_x402.py`, `tests/test_gateway.py`, `tests/test_mcp_server.py` |

## 1. Motivo

Hasta la 1.18.0 el pago se probaba con el hash público de una transferencia (`X-Payment-Tx`). Ese comprobante no
estaba ligado a quien pagó, y los clientes x402 estándar no podían usarlo. Esta spec reemplaza las secciones de la
spec 00 que describían ese método (2.2, 3.4, 4.1 paso 5, 4.2, 4.3 y 7.3). Con un conflicto entre ambas, vale esta.

## 2. Protocolo

x402 v2, esquema `exact`, flujo `authorization`: verificar, ejecutar el endpoint, liquidar, responder.

| Header | Sentido | Contenido |
|---|---|---|
| `PAYMENT-REQUIRED` | Respuesta `402` | `PaymentRequired` en JSON base64. Menos de 8190 bytes. |
| `PAYMENT-SIGNATURE` | Petición | `PaymentPayload` en JSON base64, firmado por el cliente. Máximo 16 384 caracteres. |
| `PAYMENT-RESPONSE` | Respuesta | Resultado de la liquidación, con la transacción. |

- Redes: Base `eip155:8453` (EIP-3009, dominio `USD Coin` versión `2`) y Solana `solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp`.
- Solana solo se ofrece si el facilitador informa su `feePayer` en `GET /supported`. Caché de 10 minutos; si la
  consulta falla se conserva el último valor y se reintenta a los 30 segundos.
- El cuerpo del `402` repite `x402Version`, `resource` y `accepts`, y agrega `amount_usdc`, `credits_required`,
  `checkout_url`, `payment_header` y `api_key_header`.
- `X-Payment-Tx` queda retirado: `402 payment_method_retired`, con el aviso de no enviar una transferencia.
- `X-API-Key` no cambia, tiene prioridad y nunca espera al facilitador.

## 3. Facilitador

`X402_FACILITATOR_URL`, `https` o vacío. Por defecto `https://facilitator.payai.network`: opera en Base y Solana sin
cuenta para los primeros 1000 créditos; después exige una clave, que esta versión no soporta. Vacío: `accepts` queda
vacío y solo se cobra con créditos.

El facilitador paga la comisión de red y transmite el pago. No puede cambiar importe ni destinatario, que van
firmados. El Hub no guarda claves privadas. Al facilitador siempre se le envían los requisitos propios, nunca los que
declara el cliente.

Timeouts: `/supported` y `/verify`, 5 s; `/settle`, 20 s. Este último es una **excepción explícita** al tope de 5 s de
la constitución: cortar antes de la confirmación on-chain dejaría dudas sobre un cobro que sí ocurrió.

## 4. Reglas

1. Validación local: base64, JSON, versión 2, `accepted` igual a una opción ofrecida y, en Base, destinatario e
   importe de la autorización. Falla → `402 invalid_payment_proof`, sin llamar al facilitador.
2. **Huella** de la autorización: en Base, red + pagador + nonce; en Solana, SHA-256 del mensaje de la transacción sin
   las firmas. Ya registrada en `x402_pagos` → `402 payment_already_used`.
3. `/verify`: inválido → `402 payment_not_valid`; sin respuesta útil → `503 payment_verification_unavailable`.
4. Se ejecuta el endpoint. Si no responde `2xx`, no se liquida y la misma autorización sirve hasta que venza.
5. `/settle`:

| Resultado | Respuesta al cliente | Registro |
|---|---|---|
| Liquidado | `200` con `PAYMENT-RESPONSE` | `x402_pagos` y `cobros`, en una transacción |
| Rechazado | `402 payment_settlement_failed`, sin el resultado | Nada |
| No se pudo enviar, o `4xx` sin resultado | `503`, sin el resultado | Nada |
| Sin confirmar (timeout, `5xx`, `settlement_pending`) | `200` | Huella y cobro con `tx_ref` nulo, para conciliar |
| Huella o transacción repetida | `402 payment_already_used`, sin el resultado | Nada |

En el caso sin confirmar se entrega la respuesta porque el cliente puede haber pagado. El riesgo es el precio de una
llamada.

Si el cobro se liquidó y falla SQLite, se entrega la respuesta y queda un error en el log.

```sql
CREATE TABLE IF NOT EXISTS x402_pagos (huella TEXT PRIMARY KEY, tx_ref TEXT, created_at TEXT NOT NULL);
```

## 5. MCP

- Pago en `params._meta["x402/payment"]` (objeto) o en el header `PAYMENT-SIGNATURE`.
- Un `402` devuelve `structuredContent` con `PaymentRequired`, el mismo JSON en `content[0]` y el detalle de la ruta
  (`http_status`, `response`) en `content[1]`. `resource.url` es `mcp://tool/<nombre>`.
- Éxito: el recibo va en `_meta["x402/payment-response"]`.

## 6. Otros cambios de 1.19.0

- `GET /robots.txt` y `GET /sitemap.xml`, fuera de OpenAPI.
- Tienda desconocida: `404 store_not_found` en lugar de `not_found`.
- `llms.txt` ya no fija un número de versión.
- El informe de muestra de QA usa una marca secreta, como los informes reales.

## 7. Limitaciones conocidas

- Solo v2 y EIP-3009; no se aceptan `X-PAYMENT` (v1), Permit2 ni pagos desde navegadores (CORS).
- Sin alerta automática para los cobros sin confirmar: se buscan con `tx_ref IS NULL AND metodo = 'x402_usdc'`.
- `mcp-paywall` conserva el método anterior y necesita su propio cambio.

## 8. Criterios de aceptación

`X-01` a `X-22`, en `tests/test_x402.py` y `tests/test_mcp_server.py`. A mano, antes de publicar: una llamada paga
real en Base y otra en Solana con un cliente x402 oficial.

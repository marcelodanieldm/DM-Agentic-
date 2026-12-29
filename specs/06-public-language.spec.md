# Spec 06 — Idioma de la capa pública

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Transversal: Core Gateway, servidor MCP y todos los módulos |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Specs 00, 01, 02, 03, 04-module-tourism-esports, 04-travel-bridge, 05 |
| Versión del servicio | `SERVICE_VERSION` pasa de `1.3.0` a `1.4.0` |

**Problema.** Los clientes que pagan son agentes y desarrolladores de Asia, Europa y EE. UU. El idioma común de ese mercado (protocolo x402, MCP, directorios, documentación de APIs) es el inglés. Hasta la versión 1.3.0, todo lo que lee un cliente externo estaba en español: `llms.txt`, las descripciones de las herramientas MCP, los mensajes de error, la documentación OpenAPI, el email con la API key y los nombres de campo de `/v1/travel-bridge`.

**Objetivo.** Todo lo que lee un cliente externo queda en inglés. El español y el chino se mantienen solo como **datos de salida** de los módulos que los producen a propósito.

## 2. Regla

| Superficie | Idioma |
|---|---|
| Rutas, nombres de campo JSON, códigos `error`, valores enumerados | Inglés (en minúsculas y `snake_case`, como hasta ahora) |
| Campo `message` de `ErrorResponse` y `PaymentRequiredResponse` | Inglés |
| Errores JSON-RPC del servidor MCP (`error.message`) | Inglés |
| Descripción del servidor MCP y de cada herramienta (`/mcp/tools`, `tools/list`, `/.well-known/mcp.json`) | Inglés |
| Sufijo de precio de las herramientas en `tools/list` | Inglés: `Price: <usdc> USDC per call (x402) or <n> credits.` |
| OpenAPI: título, descripción, `summary`, `description`, tags, descripciones de campos y ejemplos | Inglés |
| Mensajes de validación propios (`ValueError` en modelos Pydantic) que llegan al `422` | Inglés |
| `llms.txt` | Inglés |
| Email con la API key (Crossmint, spec 05) | Inglés primero y, debajo, el mismo texto en español |
| Datos de salida de `/v1/tourism/china-adapt` | Chino simplificado (sin cambios) |
| Títulos de `/v1/travel-bridge` | Según `output_language` (spec 04-travel-bridge 2.0.0) |
| Entrada de texto de `/v1/audit-llm` | Cualquier idioma |
| `hallucination_flags` de `/v1/audit-llm` | Inglés, cualquiera sea el idioma del texto auditado |

**Excepción: páginas de servicio humano.** Las páginas de venta de servicios que se contratan con personas (por ejemplo `/qa`, spec 14) se publican en inglés y además en español y portugués en rutas paralelas (`/qa/es`, `/qa/pt`).

**Fuera de alcance.** Quedan como están: los logs del servidor (los lee el operador), los comentarios y docstrings del código, las specs, los tests y la respuesta de `POST /webhooks/payment` (la leen Lemon Squeezy y Crossmint, no un cliente).

## 3. Mensajes de error

`message` por código `error` (el código no cambia):

| `error` | `message` |
|---|---|
| `invalid_api_key` | `The API key does not exist or was revoked.` |
| `payment_required` | `Pay in USDC with x402 (PAYMENT-SIGNATURE header), or use X-API-Key.` |
| `insufficient_credits` | `Not enough credits for this route.` |
| `invalid_payment_proof` | `PAYMENT-SIGNATURE must be a base64 x402 v2 payment for one of the offered options.` |
| `payment_already_used` | `This payment authorization was already used. Sign a new one.` |
| `payment_not_valid` | `The payment authorization is not valid: check its signature, balance and expiry. Not charged.` |
| `payment_settlement_failed` | `The payment could not be settled on-chain. Nothing was charged; sign a new one.` |
| `payment_method_retired` | `X-Payment-Tx is no longer accepted. Do not send a transfer: sign an x402 v2 payment and send it in PAYMENT-SIGNATURE, or use X-API-Key.` |
| `store_not_found` | `No store is published with that slug.` |
| `not_found` | `The external source has no data for the requested resource. Nothing was charged.` |
| `rate_limit_exceeded` | `Too many requests. Try again later.` |
| `pricing_not_configured` | `This route has no price configured.` |
| `internal_error` | `Internal error. Nothing was charged.` |
| `payment_verification_unavailable` | `The payment could not be processed. Nothing was charged; try again.` |
| `upstream_unavailable` | `The external source did not respond. Nothing was charged; try again.` |
| `database_unavailable` | `The database is not responding. Try again later.` |
| `webhook_not_configured` | `The payment webhook is not configured.` |
| `invalid_signature` | `The webhook signature is missing or invalid.` |
| `invalid_payload` | `The webhook body is not valid.` |

Errores JSON-RPC de `POST /mcp`:

| Código | `message` |
|---|---|
| `-32700` | `The body is not valid JSON.` |
| `-32600` (lote o mensaje inválido) | `A single JSON-RPC 2.0 message is required.` |
| `-32600` (versión) | `Unsupported protocol version: <versión>.` |
| `-32601` | `Method not supported: <método>.` |

Los demás mensajes JSON-RPC que hoy existen se traducen con el mismo criterio.

## 4. Criterios de Aceptación (Checklist QA)

- [ ] **L-01** Ningún `message` de un error HTTP ni JSON-RPC contiene caracteres acentuados del español (`á é í ó ú ñ ¿ ¡`).
- [ ] **L-02** Las descripciones de las herramientas en `/mcp/tools`, `tools/list` y `/.well-known/mcp.json`, y la descripción del servidor, no contienen esos caracteres.
- [ ] **L-03** `openapi.json` no contiene esos caracteres fuera de los ejemplos de `/v1/tourism/china-adapt` y del catálogo de travel-bridge.
- [ ] **L-04** `llms.txt` está en inglés y documenta los campos nuevos de `/v1/travel-bridge`.
- [ ] **L-05** El email de Crossmint contiene la clave, los créditos y el texto en inglés antes que en español.
- [ ] **L-06** `GET /health` responde `{"status": "ok", "version": "1.4.0"}`.

## 5. Compatibilidad

- Los cambios de esta spec no cambian rutas, códigos `error`, precios ni el formato de pago.
- El único cambio incompatible es el de `/v1/travel-bridge` (spec 04-travel-bridge 2.0.0). Se acepta porque no hay clientes registrados todavía.

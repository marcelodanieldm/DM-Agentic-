# Spec 19 — Monitoreo por suscripción (`/v1/watches`)

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | `POST /v1/watches`, `GET /v1/watches`, `DELETE /v1/watches/{id}` y el planificador interno |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Spec 00 (créditos), 01 (escáner pre-trade), 10 (puntaje de confianza y reglas SSRF) |
| Versión del servicio | `SERVICE_VERSION` = `1.14.0` |
| Precio | 100 créditos por vigilancia cada 30 días (solo `X-API-Key`) |

**Objetivo.** Puesto 10 del ranking. Pasar de consultas sueltas a ingresos recurrentes: el cliente vigila tokens y agentes y recibe un aviso firmado cuando algo cambia.

## 2. Cobro y límites

- Excepción a la spec 00: estas rutas no usan `verify_payment_or_credits` ni aceptan x402; exigen `X-API-Key` (401 si falta o no existe).
- Crear cuesta 100 créditos por 30 días (402 `insufficient_credits` si no alcanzan). Se cobra solo si la creación termina bien; si la fuente no responde, 503 sin cobro.
- Al vencer, con `auto_renew` y saldo, se cobran otros 100 y se extiende 30 días; si no, pasa a `expired`. Cancelar no reintegra el período en curso.
- Hasta 10 vigilancias activas por clave (409 `too_many_watches`).

## 3. Vigilancia

- `kind: "token"`: `target.network` + `target.token_address`; se guarda `verdict`, `flags`, `buy_tax_pct`, `sell_tax_pct` del escáner pre-trade.
- `kind: "agent"`: `target.chain` + `target.agent_id`; se guarda `verdict`, `score`, `flags` del puntaje de confianza (o `NOT_REGISTERED`).
- La foto inicial se toma al crear. El planificador corre cada 60 s, toma hasta 20 vigilancias vencidas y revisa cada una cada 6 horas. Si la fuente falla, reintenta a los 30 minutos.
- Hay aviso si cambia el `verdict`, cambia el conjunto de `flags` o el `score` se mueve 10 puntos o más.

## 4. Aviso

`POST` a `webhook_url` (https, puerto 443, solo direcciones públicas, sin redirecciones, timeout 5 s) con JSON `watch_id`, `kind`, `target`, `label`, `changed`, `previous`, `current`, `checked_at`, y encabezado `X-DMA-Signature: sha256=<HMAC-SHA256 del cuerpo con el secreto>`. El secreto se muestra una sola vez, al crear. Respuesta 2xx cuenta como entregado; si no, suma un fallo y no se reintenta el mismo aviso.

## 5. Criterios de Aceptación

- [ ] **AC-01** Crear con 250 créditos: 201, foto inicial, secreto de 48 caracteres, quedan 150; `GET` la lista sin el secreto.
- [ ] **AC-02** Sin cambios no hay aviso; un agente que pasa a inactivo genera un aviso con firma HMAC válida y `alerts_sent` = 1.
- [ ] **AC-03** Con saldo se renueva a los 30 días; sin saldo, vence.
- [ ] **AC-04** Sin clave 401; saldo insuficiente 402; webhook `http://` o objetivo mezclado 422; la vigilancia número 11 da 409.
- [ ] **AC-05** Un webhook en un host privado no se llama; `DELETE` cancela; un id ajeno o inexistente da 404.

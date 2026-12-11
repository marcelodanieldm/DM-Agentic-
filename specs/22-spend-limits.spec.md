# Spec 22 — Límites de gasto para agentes (`POST /v1/spend/check`, `GET /v1/spend/summary`)

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Ruta paga `POST /v1/spend/check` (herramienta MCP `check_spend`) y ruta gratuita `GET /v1/spend/summary` |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Spec 00 (cobro), spec 20 (mismo esquema de decisión) |
| Versión del servicio | `SERVICE_VERSION` = `1.16.0` |
| Precio | 0.01 USDC o 1 crédito; el resumen es gratis |

**Objetivo.** Línea 2 del plan «comercio agéntico, límites de gasto y tablero de calidad». Antes de cada pago, un agente consulta y recibe `APPROVE`, `ASK_HUMAN` o `BLOCK` según los límites del cliente. Con `X-API-Key` el Hub lleva la cuenta de lo gastado por agente; DM Global nunca mueve dinero.

## 2. Entrada

`agent_id` (1 a 64 caracteres `[A-Za-z0-9_.:-]`), `amount_usd` (> 0), `merchant` (dominio, normalizado), `category` (por defecto `other`, 1 a 40 caracteres `[a-z0-9_-]`), `policy`, `human_approved` (por defecto `false`), `record` (por defecto `true`), `payment_ref` opcional, `spent_today_usd` y `spent_month_usd` (solo sin clave), `summary_language` (`en`, `es`, `pt`).

`policy`: `auto_approve_up_to_usd` (50), `block_above_usd` (1000), `daily_limit_usd`, `monthly_limit_usd`, `team_monthly_limit_usd`, `category_monthly_limits_usd`, `allowed_merchants`, `blocked_merchants`, `allowed_categories`, `blocked_categories`, `ask_on_new_merchant` (`false`).

## 3. Reglas

1. `BLOCK`, con cada motivo que aplique: vendedor bloqueado (`merchant_blocked`), categoría bloqueada (`category_blocked`), monto mayor a `block_above_usd` (`above_hard_limit`), lo gastado más el monto supera el límite diario (`over_daily_limit`), mensual (`over_monthly_limit`), de la categoría (`over_category_limit`) o del equipo, solo con clave (`over_team_limit`).
2. Sin bloqueo y con `human_approved: true`: `APPROVE`. Los bloqueos no se saltean con aprobación humana.
3. Si no: `ASK_HUMAN` por monto mayor a `auto_approve_up_to_usd` (`above_auto_approve`), vendedor fuera de `allowed_merchants` no vacía (`merchant_not_allowed`), categoría fuera de `allowed_categories` no vacía (`category_not_allowed`), o primer pago del agente a ese vendedor con `ask_on_new_merchant` y clave (`new_merchant`).
4. Si no: `APPROVE`.
5. Días y meses en UTC.

## 4. Estado

- Con `X-API-Key` (pago con créditos): la lectura de totales y el registro ocurren en una sola transacción exclusiva de SQLite (tabla `spend_log`). Se registran solo los `APPROVE` con `record: true`. Un `payment_ref` ya registrado para la clave devuelve `APPROVE`, `already_recorded: true` y el `decision_id` original, sin volver a contarlo.
- Con x402 o con el token interno: no se guarda nada; los totales son `spent_today_usd` y `spent_month_usd` del pedido; no aplican `over_team_limit`, `over_category_limit` ni `new_merchant`.

## 5. Salida

`decision`, `reasons`, `agent_id`, `amount_usd`, `merchant`, `category`, `stateful`, `spent_today_usd` y `spent_month_usd` (antes de este pago), `remaining_month_usd` (null sin límite mensual), `recorded`, `already_recorded`, `approval_message`, `decision_id` (SHA-256 del pedido, la decisión y la hora), `policy`, `billing`, `request_id`, `checked_at`.

`GET /v1/spend/summary?month=YYYY-MM`: solo `X-API-Key` (401 sin ella), gratis, 422 `invalid_query` con un mes inválido. Devuelve `month`, `total_month_usd` y por agente `spent_today_usd`, `spent_month_usd`, `payments_month`, `top_merchants` (hasta 3).

## 6. Criterios de Aceptación

- [ ] **AC-01** 40 USD con la política por defecto: `APPROVE`, registrado, 1 crédito cobrado; el resumen lo muestra.
- [ ] **AC-02** Con límite mensual de 100: 60 aprobado, el segundo de 60 `BLOCK` por `over_monthly_limit`; `human_approved` no lo destraba.
- [ ] **AC-03** 120 USD: `ASK_HUMAN` por `above_auto_approve`, no registrado; repetido con `human_approved: true`: `APPROVE` y registrado.
- [ ] **AC-04** El mismo `payment_ref` dos veces se cuenta una vez; límite de categoría y de equipo bloquean.
- [ ] **AC-05** Sin clave (x402): usa `spent_month_usd` del pedido y no guarda; sin pago: 402 con 0.01 USDC; la herramienta MCP figura con 1 crédito; resumen sin clave: 401.

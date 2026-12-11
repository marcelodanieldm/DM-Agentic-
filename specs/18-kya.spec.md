# Spec 18 — Conocé a tu agente / Know Your Agent (`POST /v1/kya`)

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Ruta paga `POST /v1/kya`, herramienta MCP `know_your_agent` |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Spec 10 (identidad ERC-8004, puntaje de confianza, descarga segura) |
| Versión del servicio | `SERVICE_VERSION` = `1.14.0` |
| Precio | 0.08 USDC o 2 créditos |

**Objetivo.** Puesto 12 del ranking. Antes de que un agente de IA pague o compre, un comercio o una fintech recibe una decisión `ALLOW`, `REVIEW` o `BLOCK` con los motivos, a partir de la identidad ERC-8004, el puntaje de confianza de la spec 10, el monto y la política del comercio.

## 2. Entrada

`chain` (`ethereum` o `base`), `agent_id`, `amount_usd` opcional (0 a 1.000.000) y `policy` opcional: `min_score_allow` (0–100, por defecto 75), `max_unreviewed_usd` (por defecto 50), `require_domain` y `require_wallet` (por defecto `false`). Campos de más o fuera de rango: 422 sin cobro.

## 3. Reglas

1. Agente no registrado (el registro revierte `ownerOf`): `BLOCK`, motivo `not_registered`, `trust: null`. Es una respuesta 200 y se cobra.
2. `BLOCK` si el agente está inactivo (`inactive`), tiene reputación on-chain negativa (`negative_feedback`) o puntaje menor a 45 (`low_trust`). Se listan todos los motivos que apliquen.
3. Si no hay bloqueo, `REVIEW` con cada motivo que aplique: puntaje menor a `min_score_allow` (`trust_below_policy`); `amount_usd` mayor a `max_unreviewed_usd` y puntaje menor a 90 (`amount_above_review_limit`); `require_domain` sin dominio verificado (`domain_unverified`); `require_wallet` sin billetera de pago (`no_wallet`).
4. Si no hay motivos: `ALLOW`, `reasons: []`.
5. RPC caído: 503 sin cobro, como en la spec 10.

## 4. Salida

`chain`, `agent_id`, `decision`, `reasons`, `registered`, `name`, `owner`, `agent_wallet`, `trust` (`score`, `verdict`, `flags`, `domain_verified`, `feedback_count`), `policy` (la aplicada, con los valores por defecto), `billing`, `request_id`, `checked_at`.

## 5. Criterios de Aceptación

- [ ] **AC-01** Agente completo con 25 clientes: puntaje 100, `ALLOW`, 2 créditos cobrados.
- [ ] **AC-02** Agente inexistente: 200, `BLOCK`, `not_registered`, cobrado.
- [ ] **AC-03** Registro con `active: false`: `BLOCK` con `inactive`.
- [ ] **AC-04** Puntaje 90 con `min_score_allow` 95: `REVIEW` por `trust_below_policy`; puntaje 90 y 500 USD: `ALLOW`; puntaje 85 y 500 USD: `REVIEW` por `amount_above_review_limit`.
- [ ] **AC-05** Política inválida: 422 sin cobro; sin pago: 402 con 0.08 USDC; la herramienta MCP figura con 2 créditos.

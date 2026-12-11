# Spec 20 — Control de pago de reservas de viaje (`POST /v1/travel/booking-guard`)

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Ruta paga `POST /v1/travel/booking-guard`, herramienta MCP `check_travel_booking` |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Spec 00 (cobro) |
| Versión del servicio | `SERVICE_VERSION` = `1.15.0` |
| Precio | 0.03 USDC o 1 crédito |

**Objetivo.** Puesto 13 del ranking («agente de reservas de viaje que paga solo»). La parte riesgosa de un agente que paga reservas es el pago. Antes de pagar un hotel, vuelo, excursión o traslado, el agente consulta esta ruta y recibe `APPROVE`, `ASK_HUMAN` o `BLOCK` con los motivos, un mensaje corto para pedir aprobación por WhatsApp y un identificador SHA-256 de la decisión. Reglas deterministas, sin llamadas externas. DM Global no mueve dinero: el pago lo hace el agente del cliente.

## 2. Entrada

`kind` (`hotel`, `flight`, `tour`, `transfer`, `package`, `other`), `merchant` (dominio; se normaliza a minúsculas y sin `www.`), `amount_usd` (> 0), `check_in`, `check_out` opcional, `refundable` opcional, `free_cancellation_until` opcional (fecha y hora; sin zona se toma UTC), `travelers` (1 a 50), `summary_language` (`en`, `es`, `pt`; por defecto `en`) y `policy` opcional:

| Campo | Por defecto | Uso |
|---|---|---|
| `approve_up_to_usd` | 300 | Hasta este monto se paga sin persona |
| `block_above_usd` | 2000 | Sobre este monto se bloquea |
| `remaining_budget_usd` | sin límite | Presupuesto restante |
| `max_per_night_usd` | sin límite | Precio por noche que pide persona |
| `max_nights` | 30 | Estadías más largas se bloquean |
| `allow_non_refundable` | `false` | Si es `false`, lo no reembolsable o dudoso pide persona |
| `allowed_merchants` | vacío (cualquiera) | Dominios que se pagan sin preguntar |
| `blocked_merchants` | vacío | Dominios que nunca se pagan |

Campos de más, dominios inválidos o valores fuera de rango: 422 sin cobro.

## 3. Reglas

1. `BLOCK` con cada motivo que aplique: vendedor en `blocked_merchants` (`merchant_blocked`); monto mayor a `block_above_usd` (`above_hard_limit`); monto mayor a `remaining_budget_usd` (`over_budget`); `check_in` anterior a hoy en UTC (`date_in_past`); `check_out` igual o anterior a `check_in` (`bad_dates`); más noches que `max_nights` (`too_many_nights`).
2. Si no hay bloqueo, `ASK_HUMAN` con cada motivo que aplique: monto mayor a `approve_up_to_usd` (`above_auto_approve`); lista de permitidos no vacía y vendedor fuera de ella (`merchant_not_allowed`); con `allow_non_refundable` en `false`: `refundable: false` o cancelación gratuita ya vencida (`non_refundable`), o sin `refundable` ni fecha de cancelación (`refund_unknown`); precio por noche mayor a `max_per_night_usd` (`per_night_above_limit`); inicio en menos de 48 horas (`starts_within_48h`).
3. Si no hay motivos: `APPROVE`, `reasons: []`.
4. `approval_message` en el idioma pedido, con tipo, vendedor, monto con dos decimales y motivos. En `ASK_HUMAN` termina pidiendo responder SÍ / YES / SIM.
5. `decision_id`: SHA-256 del JSON canónico (claves ordenadas) de la entrada, la decisión, los motivos y `checked_at`.

## 4. Salida

`decision`, `reasons`, `kind`, `merchant`, `amount_usd`, `nights` (null sin `check_out`), `per_night_usd` (null sin noches), `approval_message`, `decision_id`, `policy`, `billing`, `request_id`, `checked_at`.

## 5. Criterios de Aceptación

- [ ] **AC-01** Hotel de 3 noches por 240 USD, reembolsable, en 30 días: `APPROVE`, 1 crédito cobrado.
- [ ] **AC-02** 420 USD con el límite de 300 y vendedor fuera de la lista: `ASK_HUMAN` con `above_auto_approve` y `merchant_not_allowed`; mensaje en español con «Responde SÍ».
- [ ] **AC-03** Fecha pasada o salida antes de la entrada: `BLOCK`; vendedor bloqueado y monto sobre el tope: `BLOCK` con ambos motivos.
- [ ] **AC-04** No reembolsable o sin datos de reembolso: `ASK_HUMAN`; con `allow_non_refundable`: sin esos motivos.
- [ ] **AC-05** Dominio inválido: 422 sin cobro; sin pago: 402 con 0.03 USDC; la herramienta MCP figura con 1 crédito.

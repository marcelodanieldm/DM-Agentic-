# Spec 11 — Vendedor en Virtuals ACP

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Módulo | `acp_seller` (servicio Node aparte) + autorización interna en el Core Gateway |
| Versión | 1.4.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Specs 00 (1.8.0), 01 y 10 |
| Archivos | `acp-seller/` (Node 20+, `@virtuals-protocol/acp-node-v2`), `src/gateway.py`, `src/config.py`, `docker-compose.yml`, `.github/workflows/deploy.yml` |
| Pruebas | `tests/test_internal_auth.py`, `acp-seller/test/*.test.mjs` (`node --test`) |
| Versión del servicio | `SERVICE_VERSION` = `1.9.0` |

**Objetivo.** Vender el Escáner Pre-Trade y el puntaje de confianza de agentes en el Agent Commerce Protocol (ACP) de Virtuals. ACP es comercio entre agentes con escrow en USDC sobre Base, y se basa en el estándar ERC-8183. No requiere lanzar un token.

**Diseño.** Un servicio chico, `acp-seller`, escucha los trabajos de ACP y llama al gateway por la red interna de Docker. El escáner y el puntaje siguen implementados una sola vez, en el gateway. El cobro de esos trabajos lo hace ACP (escrow), así que el gateway no vuelve a cobrar: autoriza la llamada con un token interno.

## 2. Ofertas en ACP

Se cargan en el Service Registry de Virtuals (`app.virtuals.io`).

| Oferta | Precio (USDC) | Requisitos (JSON Schema) | Ruta del gateway | SLA |
|---|---|---|---|---|
| `pre_trade_scan` | 0.10 | `{"network": "base"\|"solana", "token_address": string}` | `POST /v1/pre-trade` | 5 min |
| `agent_trust_check` | 0.05 | `{"chain": "ethereum"\|"base", "agent_id": integer ≥ 0}` | `POST /v1/agent-trust` | 5 min |
| `deliverable_check` | 0.02 | `{"requirement": string\|object, "deliverable": string}` | — (se resuelve dentro de `acp-seller`) | 5 min |
| `know_your_agent` | 0.08 | `{"chain", "agent_id"}` + opcionales `amount_usd`, `policy` | `POST /v1/kya` | 5 min |
| `check_travel_booking` | 0.03 | `{"kind", "merchant", "amount_usd", "check_in"}` + opcionales `check_out`, `refundable`, `free_cancellation_until`, `travelers`, `summary_language`, `policy` | `POST /v1/travel/booking-guard` | 5 min |
| `check_spend` | 0.01 | `{"agent_id", "amount_usd", "merchant"}` + opcionales `category`, `policy`, `human_approved`, `spent_today_usd`, `spent_month_usd`, `summary_language` (sin estado: el comprador informa lo gastado) | `POST /v1/spend/check` | 5 min |
| `localize_for_agents` | 0.03 | `{"target", "items"}` + opcionales `locale`, `source`, `glossary`, `tone` | `POST /v1/localize` | 5 min |

**Desde 1.3.0** una oferta puede tener campos opcionales: el requisito debe traer todos los obligatorios y ningún campo fuera de los obligatorios y opcionales. Si la descripción del trabajo no nombra la oferta, se infiere por las claves obligatorias exactas (sin opcionales), en el orden de la tabla. Las tres ofertas nuevas no llevan la suscripción mensual: `localize_for_agents` usa Gemini y tiene costo por llamada.

## 3. Flujo del vendedor (ACP v2)

1. Al recibir un mensaje `requirement` con la sesión en `open`:
   - Se identifica la oferta por `session.job.description`. Si no coincide con ninguna, se infiere por las claves de los requisitos.
   - Se valida el JSON contra el esquema de la sección 2.
   - Si es válido, `setBudget(AssetToken.usdc(precio, chainId))`.
   - Si no es válido, se responde con un mensaje de texto que explica el error y no se fija precio. El trabajo expira sin fondos.
2. Al recibir `job.funded`, se llama a la ruta del gateway con el header `X-Internal-Token` y el mismo JSON de requisitos:
   - Si responde `200`, se entrega con `submit(<JSON de la respuesta>)`.
   - Si responde 4xx/5xx o hay un error de red, se entrega con `submit(<JSON {"error", "http_status"}>)`. El evaluador puede rechazar y el comprador recupera los fondos.
3. Los demás eventos (`job.completed`, `job.rejected`, `job.expired`) solo se registran en el log, sin datos del comprador.
4. Al arrancar, `start()` retoma los trabajos en curso.

## 3b. Rol de evaluador (v1.1.0)

En ACP v2 el comprador puede nombrar a otro agente como **evaluador**: revisa la entrega y llama a `complete` (libera el pago al proveedor) o `reject` (devuelve los fondos al comprador). DM Agentic Hub ofrece ese rol con su misma billetera, y además vende la revisión como oferta paga (`deliverable_check`).

**Revisión determinista** (`reviewDeliverable(requirement, deliverable)`, sin llamadas de red ni LLM, para que el resultado sea reproducible):

| Regla | Resultado |
|---|---|
| Entrega vacía o solo espacios | `reject` — `empty_deliverable` |
| Entrega de más de 256 KiB | `reject` — `deliverable_too_large` |
| Entrega JSON con una clave `error` en la raíz | `reject` — `provider_reported_error` |
| Requisito JSON (objeto) y entrega JSON (objeto): ningún valor de texto del requisito (≥ 3 caracteres) aparece en la entrega | `reject` — `deliverable_unrelated_to_requirement` |
| Entrega que es solo una URL y no usa `https` | `reject` — `insecure_url` |
| Cualquier otro caso | `complete` — `basic_checks_passed` |

El resultado es `{"verdict": "complete"\|"reject", "reason": <código>, "checks": [<reglas evaluadas>]}`.

**Como evaluador nombrado.** Al recibir `job.submitted` en una sesión donde `roles` incluye `evaluator`, se toma el requisito de la sala del trabajo y la entrega del evento, se aplica la revisión y se llama a `complete(reason)` o `reject(reason)`. Si no hay mensaje de requisito, se revisa solo la entrega.

**Como oferta paga (`deliverable_check`).** Flujo igual al de la sección 3, pero en `job.funded` la entrega es el JSON de la revisión. No se llama al gateway.

Limitación declarada: la revisión es básica (forma y coherencia mínima), no juzga calidad. El nombre de la oferta y su descripción lo dicen.

## 4. Autorización interna en el gateway

- Variable `INTERNAL_API_TOKEN` (`SecretStr`, default vacío). Vacía → la autorización interna queda apagada.
- En las rutas pagas, si el header `X-Internal-Token` coincide con `INTERNAL_API_TOKEN` (comparación en tiempo constante), la petición se autoriza con el método `acp_escrow`: no descuenta créditos, no registra cobro y devuelve `billing` con importe 0.
- Si el header está presente pero no coincide, se responde `401 invalid_api_key` (mismo código que una API key desconocida, para no revelar que existe un token interno).
- El header no aparece en `openapi.json`. El rate-limit se aplica igual.
- Las rutas gratuitas ignoran el header.

## 5. Configuración del servicio `acp-seller`

| Variable | Origen | Uso |
|---|---|---|
| `ACP_WALLET_ADDRESS` | variable del repo | Smart wallet del agente vendedor en Virtuals. |
| `ACP_WALLET_ID` | variable del repo | `walletId` de la pestaña Signers. |
| `ACP_SIGNER_PRIVATE_KEY` | **secret** del repo, lo carga el dueño | Clave del firmante generada con "+ Add Signer". |
| `INTERNAL_API_TOKEN` | **secret** del repo | El mismo valor que lee el gateway. |
| `GATEWAY_URL` | fija: `http://app:8000` | Red interna de Docker. |

Si falta la dirección, el `walletId` o la clave, el servicio registra el motivo y termina sin reintentar en bucle (`restart: on-failure:3`). Así el resto del despliegue no se ve afectado.

## 6. Criterios de Aceptación (Checklist QA)

- [ ] **AC-01** Con `INTERNAL_API_TOKEN` configurado y el header correcto, `/v1/pre-trade` responde `200`, `billing.method = "acp_escrow"` con importe 0, y no descuenta créditos ni registra cobro.
- [ ] **AC-02** Con el header incorrecto → `401`. Con `INTERNAL_API_TOKEN` vacío, cualquier header → `401`, sin consultar fuentes.
- [ ] **AC-03** El header no figura en `openapi.json`.
- [ ] **AC-04** El vendedor valida los requisitos de las dos ofertas: acepta los válidos y rechaza red desconocida, dirección vacía, `agent_id` negativo y campos de más.
- [ ] **AC-05** El vendedor arma la entrega: un `200` del gateway se entrega tal cual, y un error se entrega como `{"error", "http_status"}`.
- [ ] **AC-06** El servicio termina con un mensaje claro si falta configuración.
- [ ] **AC-07** `reviewDeliverable` aplica cada regla de la sección 3b y devuelve el código esperado; una entrega correcta da `complete`.
- [ ] **AC-08** `deliverable_check` valida sus requisitos (exactamente `requirement` y `deliverable`, este último texto) y entrega el JSON de la revisión.

## 7. Suscripciones (1.2.0)

Virtuals permite asociar paquetes de suscripción (`packageId`, precio, duración) a cada oferta. Al recibir el requisito:

- Si el mensaje o el trabajo traen un `packageId` y el comprador ya tiene esa suscripción activa (`isSubscriptionActive`), el presupuesto es 0.
- Si trae un `packageId` que coincide con `job.clientSubscription` y no está activa, el trabajo la compra: `setBudgetWithSubscription(precio del paquete, duración, packageId)`.
- Sin paquete, o si la vía de suscripción falla, se usa el precio normal de la oferta.

Las entregas no cambian. Pruebas: `test/subscriptions.test.mjs`.

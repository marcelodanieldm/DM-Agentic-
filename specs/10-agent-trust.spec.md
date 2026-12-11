# Spec 10 — Puntaje de confianza de agentes ERC-8004

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Módulo | `agent_trust` |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Specs 00 (1.7.0), 06 y 09 |
| Archivos | `src/schemas/agent_trust.py`, `src/services/agent_trust_service.py`, `src/services/safe_fetch.py`, `src/modules/agent_trust.py` |
| Pruebas | `tests/test_agent_trust.py` |
| Versión del servicio | `SERVICE_VERSION` = `1.8.0` |

**Propósito de negocio.** Antes de pagarle a otro agente o de contratarlo, un agente comprador quiere saber si ese agente es confiable. ERC-8004 registra miles de agentes, pero la mayoría son placeholders. Esta ruta junta en un solo puntaje lo que se puede verificar de un agente:
- que esté registrado en la blockchain;
- que su ficha (registration file) esté publicada y sea válida;
- que la ficha apunte de vuelta al registro;
- que su dominio esté verificado;
- que su endpoint responda;
- qué feedback tiene en la blockchain.

**Público consumidor.** Agentes que pagan a otros agentes (x402, ACP) y equipos que arman marketplaces de agentes.

## 2. Interfaz HTTP & Monetización Dual

| Concepto | Valor |
|---|---|
| Método y ruta | `POST /v1/agent-trust` |
| Precio M2M (`x402`) | **0.05 USDC** (redes `base`, `solana`) |
| Clientes con `X-API-Key` | **1 crédito** |
| Herramienta MCP | `check_agent_trust` |
| Descripción MCP | `Checks an ERC-8004 agent on Ethereum or Base: on-chain identity, registration file, back-link, domain verification, endpoint liveness and on-chain feedback. Returns a 0-100 trust score, a verdict and the failed checks.` |

## 3. Contrato de Datos (Pydantic v2)

### 3.1 `AgentTrustRequest`

No admite campos adicionales.

| Campo | Tipo | Validación |
|---|---|---|
| `chain` | `"ethereum" \| "base"` | Obligatorio. |
| `agent_id` | `int` | Obligatorio, de 0 a 2^63 − 1. |

### 3.2 `AgentTrustResponse` (`200 OK`)

| Campo | Tipo | Descripción |
|---|---|---|
| `chain` | `str` | Eco de la petición. |
| `agent_id` | `int` | Eco de la petición. |
| `owner` | `str` | Dueño del NFT (`ownerOf`). |
| `agent_wallet` | `str \| None` | `getAgentWallet`, o `null` si no responde o devuelve la dirección cero. |
| `agent_uri` | `str` | `tokenURI`, truncado a 512 caracteres. |
| `name` | `str \| None` | `name` de la ficha, truncado a 120 caracteres. |
| `score` | `int` | De 0 a 100 (sección 4.3). |
| `verdict` | `"TRUSTED" \| "CAUTION" \| "UNTRUSTED"` | |
| `flags` | `list[str]` | Códigos de los chequeos que fallaron (sección 4.4). |
| `checks` | objeto | `registration_valid`, `back_link`, `domain_verified`, `endpoint_live`, `x402_declared`, `active`: todos booleanos. |
| `reputation` | objeto | `feedback_count` (int), `unique_clients` (int), `average` (float o `null`). |
| `billing` | `BillingInfo` | |
| `request_id` | `str` | |
| `checked_at` | `datetime` | UTC. |

## 4. Lógica de Negocio y Fuentes Externas

### 4.1 Paso a paso

1. El gateway cobra (spec 00).
2. **Lecturas en la blockchain** (`eth_call` al RPC de la red):
   - Ethereum usa `ETHEREUM_RPC_URL` (default `https://ethereum-rpc.publicnode.com`); Base usa `BASE_RPC_URL`.
   - Contratos: Identity Registry `0x8004A169FB4a3325136EB29fA0ceB6D2e539a432` y Reputation Registry `0x8004BAa17C55a88189AE136b182e5fdA19dE9b63`, con la misma dirección en las dos redes.
   - Llamadas, en este orden:
     1. `ownerOf(agentId)`: si revierte, el agente no existe → `404 not_found`, sin cobro.
     2. `tokenURI(agentId)`.
     3. `getAgentWallet(agentId)`: si revierte, `null`.
     4. `getClients(agentId)`.
     5. Si hay clientes, `getSummary(agentId, clientes[:100], "", "")`.
   - Un error de red, un timeout o una respuesta JSON-RPC inválida → `503 upstream_unavailable`, sin cobro.
3. **Ficha.** Si el `agentURI` es `https://`, se descarga con *safe fetch* (4.2). Si es `data:application/json;base64,…`, se decodifica. Cualquier otro esquema (`ipfs://`, `http://`, etc.) cuenta como ficha no válida. La ficha es válida si es un objeto JSON con `type` igual a `https://eips.ethereum.org/EIPS/eip-8004#registration-v1` y con `name` de texto.
4. **Back-link.** `registrations` contiene un elemento con `agentId` igual al consultado y `agentRegistry` igual a `eip155:{chainId}:{IdentityRegistry}`. La dirección del registro se compara sin distinguir mayúsculas.
5. **Dominio verificado.** Se toman hasta 2 hosts distintos de los `endpoint` `https://` de `services`:
   - Si hay back-link, el `agentURI` es `https://` y su host coincide con uno de ellos, el dominio está verificado.
   - Si no, se descarga `https://{host}/.well-known/agent-registration.json` con safe fetch: el dominio está verificado si esa ficha tiene el back-link.
6. **Endpoint vivo.** Se elige el primer servicio `MCP` y, si no hay, el primer `web`. Un `GET` con safe fetch que reciba cualquier respuesta HTTP menor a 500 cuenta como vivo.
7. `x402_declared` = `x402Support` es `true`; `active` = `active` no es `false`.

### 4.2 Safe fetch (protección SSRF)

Toda descarga de una URL que no controlamos cumple estas reglas:
- Solo `https://`, puerto 443 o por defecto, sin usuario ni contraseña en la URL.
- El host se resuelve antes de conectar. Si alguna dirección es privada, de loopback, link-local, multicast, reservada o no especificada, no se descarga.
- No sigue redirecciones.
- Timeout: `min(external_timeout_seconds, 4.0)`. Lee como máximo 64 KiB; si el cuerpo es más grande, la descarga falla.
- Como máximo 4 descargas por consulta.

Una descarga que falla nunca produce un `503`: solo deja en falso el chequeo correspondiente.

### 4.3 Puntaje

| Chequeo | Puntos |
|---|---|
| Identidad en la blockchain (siempre presente si responde `200`) | 20 |
| `registration_valid` | 20 |
| `back_link` | 15 |
| `domain_verified` | 15 |
| `endpoint_live` | 15 |
| Feedback: 1–4 → 5; 5–19 → 10; 20 o más → 15. Promedio negativo → 0. | 0–15 |

`average` = `summaryValue / 10^summaryValueDecimals`, solo si `feedback_count > 0`. Si `active` es falso, el puntaje se limita a 40.

Veredicto: `TRUSTED` si el puntaje es 75 o más; `CAUTION` si está entre 45 y 74; `UNTRUSTED` si es menor que 45.

### 4.4 Flags

`registration_invalid`, `missing_back_link`, `domain_unverified`, `endpoint_unreachable`, `no_feedback`, `negative_feedback`, `x402_not_declared`, `inactive`.

## 5. Matriz de Errores HTTP

| HTTP | `error` | Cuándo | ¿Cobra? |
|---|---|---|---|
| `401`, `402`, `429` | spec 00 | | No |
| `404` | `not_found` | `ownerOf` revierte: el agente no existe en esa red. | No |
| `422` | — | Red no soportada, `agent_id` negativo o demasiado grande, campo adicional. | No |
| `503` | `upstream_unavailable` | El RPC falló o superó el timeout. | No |

## 6. Limitaciones conocidas

- La reputación se suma sobre todos los clientes que devuelve `getClients`. ERC-8004 advierte que ese promedio sin filtrar es vulnerable a ataques Sybil, así que pesa como máximo 15 puntos.
- El chequeo de IP del safe fetch no evita del todo el DNS rebinding entre la resolución y la conexión.
- No se resuelven fichas en `ipfs://`.
- "Endpoint vivo" solo indica que el servidor responde, no que el servicio funcione bien.

## 7. Criterios de Aceptación (Checklist QA)

- [ ] **AT-01** Un agente completo (ficha válida, back-link, dominio, endpoint vivo y 25 feedbacks con promedio 90) da `200` con `score = 100`, veredicto `TRUSTED`, `flags = []` y cobra 1 crédito.
- [ ] **AT-02** Si `ownerOf` revierte, la respuesta es `404 not_found` sin cobro.
- [ ] **AT-03** Si el RPC hace timeout o devuelve un error JSON-RPC, la respuesta es `503` sin cobro.
- [ ] **AT-04** Una ficha inalcanzable o inválida da `registration_invalid` y además `missing_back_link`, `domain_unverified` y `endpoint_unreachable`; el puntaje es 20 + feedback.
- [ ] **AT-05** Un `agentURI` `data:application/json;base64` se decodifica y se evalúa.
- [ ] **AT-06** Safe fetch no descarga `http://`, ni hosts que resuelven a direcciones privadas o de loopback, ni puertos distintos de 443, ni sigue redirecciones; tampoco acepta cuerpos de más de 64 KiB.
- [ ] **AT-07** Un dominio se verifica por su `/.well-known/agent-registration.json` cuando el `agentURI` está en otro host.
- [ ] **AT-08** Las reglas de feedback, el promedio negativo y el tope por `inactive` se aplican como dice 4.3.
- [ ] **AT-09** Una petición sin pago da `402`; los cuerpos inválidos dan `422`.
- [ ] **AT-10** `GET /mcp/tools` incluye `check_agent_trust` con precio `0.05`; `llms.txt` documenta la ruta.

# Spec 09 — Identidad ERC-8004

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Core Gateway (rutas de descubrimiento) |
| Versión | 1.1.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Spec 00 (1.6.0) y spec 07 |
| Archivos | `src/config.py`, `src/identity.py`, `src/schemas/identity.py`, `src/gateway.py` |
| Pruebas | `tests/test_identity.py` |
| Versión del servicio | `SERVICE_VERSION` = `1.7.0` |

**Objetivo.** Registrar DM Agentic Hub como agente en el registro de identidad de ERC-8004 ("Trustless Agents") en Base. Así otros agentes lo encuentran, pueden verificar su dominio y dejarle reputación en la blockchain.

**Reparto de tareas.**
- El gateway publica el *registration file* y el logo.
- El registro en la blockchain (`register(agentURI)`) lo firma el dueño desde su billetera: no lo hace el gateway ni el agente que programa.
- Una vez registrado, el `agentId` se carga en la configuración y el archivo lo incluye.

## 2. Configuración

| Variable | Default | Uso |
|---|---|---|
| `PUBLIC_BASE_URL` | `https://agentic.dmglobal.tech` | Origen fijo de las URLs del archivo. No se deriva del header `Host`. |
| `ERC8004_AGENT_ID` | vacío | `agentId` (entero ≥ 0) asignado por el registro. Vacío → `registrations` es una lista vacía. |
| `ERC8004_CHAIN_ID` | `8453` | Red del registro. Desde 1.1.0 la variable del repo es `1` (Ethereum mainnet): el dueño registró el agente en Ethereum porque la billetera tenía fondos en esa red. El Identity Registry tiene la misma dirección en ambas. Vacía → `8453`. |
| `ERC8004_IDENTITY_REGISTRY` | `0x8004A169FB4a3325136EB29fA0ceB6D2e539a432` | Identity Registry de ERC-8004 en Base mainnet. |

## 3. Rutas nuevas (gratuitas, sin rate-limit, fuera de OpenAPI)

| Ruta | Respuesta |
|---|---|
| `GET /.well-known/agent-registration.json` | `200 application/json`: el registration file (sección 4). Es el `agentURI` y, a la vez, la verificación del dominio del endpoint que define ERC-8004. |
| `GET /logo.svg` | `200 image/svg+xml`: el logo de DM Global. |

## 4. Registration file

```json
{
  "type": "https://eips.ethereum.org/EIPS/eip-8004#registration-v1",
  "name": "DM Agentic Hub",
  "description": "<texto en inglés con servicios, precios y formas de pago>",
  "image": "https://agentic.dmglobal.tech/logo.svg",
  "services": [
    {"name": "web", "endpoint": "https://agentic.dmglobal.tech/"},
    {"name": "MCP", "endpoint": "https://agentic.dmglobal.tech/mcp", "version": "2025-06-18"}
  ],
  "x402Support": true,
  "active": true,
  "registrations": [
    {"agentId": 1234, "agentRegistry": "eip155:8453:0x8004A169FB4a3325136EB29fA0ceB6D2e539a432"}
  ],
  "supportedTrust": ["reputation"]
}
```

- `registrations` tiene un elemento solo si `ERC8004_AGENT_ID` está configurado.
- La descripción se arma desde `PRICING`, así que los precios no pueden quedar desactualizados.
- Todo el texto va en inglés (spec 06).

## 5. Procedimiento de registro (manual, una vez)

1. Desplegar esta versión y verificar que la URL del archivo responda.
2. Desde la billetera de proyecto en Base, llamar a `register(string agentURI)` del Identity Registry con `agentURI = https://agentic.dmglobal.tech/.well-known/agent-registration.json`. El costo es solo el gas.
3. Leer el `agentId` del evento `Registered`, o el `tokenId` del NFT minteado.
4. Cargar `ERC8004_AGENT_ID` como variable del repo y redesplegar.

## 6. Criterios de Aceptación (Checklist QA)

- [ ] **ID-01** El archivo responde `200 application/json` con `type`, `name`, `description`, `image`, `services` (web y MCP), `x402Support: true`, `active: true` y `supportedTrust`.
- [ ] **ID-02** Sin `ERC8004_AGENT_ID`, `registrations` es `[]`. Con `ERC8004_AGENT_ID=42`, contiene `{"agentId": 42, "agentRegistry": "eip155:8453:0x8004A169FB4a3325136EB29fA0ceB6D2e539a432"}`.
- [ ] **ID-03** Las URLs usan `PUBLIC_BASE_URL` aunque el header `Host` sea otro.
- [ ] **ID-04** La descripción menciona el precio de cada ruta paga según `PRICING`.
- [ ] **ID-05** `GET /logo.svg` responde `200 image/svg+xml`.
- [ ] **ID-06** Las dos rutas no aparecen en `openapi.json` y no cobran.
- [ ] **ID-07** Un `ERC8004_AGENT_ID` vacío se trata como no configurado; uno negativo o no numérico no permite arrancar la aplicación.

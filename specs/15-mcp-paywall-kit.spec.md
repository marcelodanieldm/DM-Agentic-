# Spec 15 — Kit de cobro MCP (`dm-paywall`)

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Paquete Python independiente en `mcp-paywall/` (licencia MIT) |
| Versión | 0.1.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Spec 00 (cobro dual), 08 (license keys de Polar) |
| Versión del servicio | Sin cambio: no toca el gateway |

**Objetivo.** Separar la capa de cobro del Hub (x402 en USDC, créditos prepagos, license keys de Polar y registro por herramienta) en un paquete abierto que cualquiera ponga delante de su servidor MCP. Es la puerta de entrada al servicio de instalación (800 USD) y a la analítica mensual.

## 2. Componentes

- `Paywall` / `PaywallConfig` / `Price`: tabla de precios por nombre de herramienta, `authorize()` antes de la llamada y `settle()` después; `call()` hace las dos cosas. Una herramienta fuera de la tabla no se cobra.
- `PaywallMiddleware`: middleware ASGI para servidores MCP Streamable HTTP. Cobra `tools/call` solo si la respuesta trae `result` sin `isError`; agrega el precio a cada descripción en `tools/list`; responde error JSON-RPC `402` con las condiciones en `data`; rechaza herramientas pagas dentro de un lote.
- `Ledger` (SQLite): claves guardadas como hash SHA-256, débito atómico, comprobantes x402 únicos, `usage()` por herramienta.
- CLI `dm-paywall`: `keys issue|add|disable`, `usage`.
- Verificación x402 copiada de `src/services/x402_service.py` (mismo criterio que el gateway).

## 3. Criterios de Aceptación

- [ ] **AC-01** Sin credenciales: `payment_required` con monto, créditos, billeteras y checkout.
- [ ] **AC-02** Créditos: se descuentan solo al liquidar; sin saldo, `insufficient_credits`.
- [ ] **AC-03** x402: pago confirmado una sola vez; pago menor o a otra billetera, `payment_not_confirmed`; RPC caído, `payment_verification_unavailable`.
- [ ] **AC-04** License key de Polar: se valida una vez y se carga con `polar_credits`.
- [ ] **AC-05** Middleware: no cobra errores de la herramienta; funciona con respuestas JSON y SSE; funciona con el SDK oficial `mcp` 2.x.
- [ ] **AC-06** `usage` suma llamadas, USDC y créditos por herramienta.

Pruebas: `cd mcp-paywall && pytest` (fuera de la suite del gateway).

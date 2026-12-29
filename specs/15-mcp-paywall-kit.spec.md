# Spec 15 — Kit de cobro MCP (`dm-paywall`)

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Paquete Python independiente en `mcp-paywall/` (licencia MIT) |
| Versión | 0.3.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Spec 00 (cobro dual), 08 (license keys de Polar) |
| Versión del servicio | Sin cambio: no toca el gateway |

**Objetivo.** Separar la capa de cobro del Hub (x402 en USDC, créditos prepagos, license keys de Polar y registro por herramienta) en un paquete abierto que cualquiera ponga delante de su servidor MCP. Es la puerta de entrada al servicio de instalación (800 USD) y a la analítica mensual.

## 2. Componentes

- `Paywall` / `PaywallConfig` / `Price`: tabla de precios por nombre de herramienta, `authorize()` antes de la llamada y `settle()` después; `call()` hace las dos cosas. Una herramienta fuera de la tabla no se cobra.
- `PaywallMiddleware`: middleware ASGI para servidores MCP Streamable HTTP. Cobra `tools/call` solo si la respuesta trae `result` sin `isError`; agrega el precio a cada descripción en `tools/list`; sin pago, responde según el transporte MCP de x402; rechaza herramientas pagas dentro de un lote.
- `Ledger` (SQLite): claves guardadas como hash SHA-256, débito atómico, autorizaciones x402 y transacciones únicas, `usage()` por herramienta.
- CLI `dm-paywall`: `keys issue|add|disable`, `usage`.
- `PayPerReadMiddleware` (0.2.0, puesto 14 del ranking): pago por lectura para sitios ASGI. Ver sección 4.
- **0.3.0:** x402 v2 con facilitador, con las reglas de `specs/26-x402-standard.spec.md` (huella, liquidación, casos sin confirmar). `X-Payment-Tx` se retira. `settle()` y `terms()` pasan a ser asíncronos. Sin pago, `tools/call` devuelve un resultado `isError` con `PaymentRequired` en `structuredContent`.

## 3. Criterios de Aceptación

- [ ] **AC-01** Sin credenciales: `payment_required` con monto, créditos, billeteras y checkout.
- [ ] **AC-02** Créditos: se descuentan solo al liquidar; sin saldo, `insufficient_credits`.
- [ ] **AC-03** x402: cada autorización paga una sola vez; otro importe o destinatario, `invalid_payment_proof` sin llamar al facilitador; facilitador caído, `payment_verification_unavailable`; un hash de transacción no paga.
- [ ] **AC-04** License key de Polar: se valida una vez y se carga con `polar_credits`.
- [ ] **AC-05** Middleware: no cobra errores de la herramienta; funciona con respuestas JSON y SSE; funciona con el SDK oficial `mcp` 2.x.
- [ ] **AC-06** `usage` suma llamadas, USDC y créditos por herramienta.

## 4. Pago por lectura (0.2.0)

Para medios y creadores que quieren cobrarles a los agentes de IA sin cerrarles el sitio a las personas.

1. Solo `GET` y `HEAD`. El precio sale de `prices_by_prefix` (gana el prefijo más largo; por defecto `{"/": "read"}`); un nombre que no está en la tabla de precios es error al crear el middleware.
2. Rutas siempre gratis: `robots.txt`, `llms.txt`, `llms-full.txt`, `sitemap.xml`, `favicon.ico` (configurable).
3. Es agente quien manda `X-API-Key`, `PAYMENT-SIGNATURE` o `Signature-Agent`, o tiene un User-Agent de la lista (GPTBot, ChatGPT-User, OAI-SearchBot, ClaudeBot, Claude-User, PerplexityBot, CCBot, Bytespider, Amazonbot, meta-externalagent y otros). Las personas y los buscadores comunes (Googlebot, Bingbot) pasan sin cambios.
4. Agente sin credenciales: `402` JSON con las condiciones y el header `PAYMENT-REQUIRED`; clave desconocida: `401`; verificación no disponible: `503`.
5. Agente con credenciales: se sirve la página y se cobra solo si la respuesta es 2xx, con el header `X-Paywall-Charged`.

- [ ] **AC-07** Persona y Googlebot leen gratis; GPTBot sin pago recibe 402 con monto y billetera; `robots.txt` es gratis.
- [ ] **AC-08** Con créditos se cobra la página 200 y no la 404; con x402 la misma autorización no sirve dos veces; precios por prefijo.

Pruebas: `cd mcp-paywall && pytest` (fuera de la suite del gateway).

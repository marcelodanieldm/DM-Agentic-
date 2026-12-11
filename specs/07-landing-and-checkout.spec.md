# Spec 07 — Página de venta y link de compra

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Core Gateway (`GET /`, respuesta `402`) |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Specs 00 (1.4.0), 05 y 06 |
| Archivos | `src/config.py`, `src/gateway.py`, `src/schemas/gateway.py`, `src/landing.py`, `src/static/landing.html` |
| Pruebas | `tests/test_landing.py` |
| Versión del servicio | `SERVICE_VERSION` = `1.5.0` |

**Problema.** Un humano que llega a `agentic.dmglobal.tech` ve un JSON. No hay dónde ver precios ni comprar créditos, y la respuesta `402` no dice cómo comprarlos con tarjeta.

**Objetivo.** Una página de venta en inglés con la identidad de dmglobal.tech, y un link de compra de créditos dentro de cada `402`.

## 2. Configuración

| Variable | Tipo | Default | Uso |
|---|---|---|---|
| `CREDITS_CHECKOUT_URL` | `str` | `""` | URL de compra del paquete de créditos en Crossmint, el proveedor de pago con tarjeta elegido (la clave llega por email, spec 05). Vacía o que no empiece con `https://` → se trata como no configurada. |
| `CREDITS_PACK_PRICE_USD` | `Decimal ≥ 0` | `0` | Precio del paquete que muestra la página. `0` → la página no muestra precio. |

El paquete trae `CREDITS_PER_LICENSE` créditos (1000, spec 05).

## 3. `GET /` con negociación de contenido

| Header `Accept` | Respuesta |
|---|---|
| Contiene `text/html` | `200 text/html; charset=utf-8`: la página de venta (sección 4). |
| Cualquier otro, o ausente | `200 application/json`: `HealthResponse`, sin cambios. |

Los navegadores envían `text/html`; `curl`, `httpx` y los agentes envían `*/*` o `application/json` y siguen recibiendo el JSON. `openapi.json` documenta solo la respuesta JSON.

## 4. Página de venta

Un único HTML sin JavaScript obligatorio, con CSS propio. Solo carga, de afuera, las fuentes de Google Fonts.

**Identidad (tomada de dmglobal.tech el 2026-12-10).**

| Token | Valor |
|---|---|
| Azul marino (texto, botones) | `#1B1F3B` |
| Azul primario | `#2D4BF0` |
| Verde | `#35C79C` |
| Coral | `#FF6B5B` |
| Amarillo (resaltador) | `#FFC23D` |
| Fondo | `#F3F5FA` |
| Texto secundario | `#5C6280` |
| Bordes | `#DFE3EE` |
| Títulos | Bricolage Grotesque 800, tracking negativo |
| Texto | DM Sans 400/500/700 |
| Radio de botones | 6 px |

Recursos gráficos: el logo de DM Global y mosaicos geométricos con los cinco colores.

**Secciones, en orden.**
1. Encabezado: logo, navegación (Services, How to pay, Pricing, For agents) y botón de compra.
2. Portada: título, bajada sobre los dos modos de pago y la regla "only charged on 200", botones de compra y de `llms.txt`, y un mosaico.
3. Services: una tarjeta por ruta de `PRICING`, con precio USDC, créditos, herramienta MCP y una descripción. Se arma desde `PRICING` y `TOOL_DEFINITIONS`, así que no puede quedar desactualizada.
4. How to pay: x402 en tres pasos y créditos en tres pasos, con un ejemplo de `402`.
5. Pricing: el paquete de créditos, cuántas llamadas rinde en cada ruta paga, el precio si está configurado y el botón de compra.
6. For agents: endpoint MCP, `/.well-known/mcp.json`, `/llms.txt`, `/openapi.json` y `/mcp/tools`.
7. Pie: DM Global, versión del servicio y link a `/health`.

**Botón de compra.** Con `CREDITS_CHECKOUT_URL` configurada, todos los botones de compra apuntan a esa URL. Sin ella, dicen `Get credits` y apuntan a `https://dmglobal.tech`.

Todo valor dinámico se escapa como HTML.

## 5. `checkout_url` en el `402`

`PaymentRequiredResponse` suma el campo `checkout_url: str | None`: la URL configurada, o `null` si no lo está. El resto del `402` no cambia. `llms.txt` lo documenta.

## 6. Criterios de Aceptación (Checklist QA)

- [ ] **LP-01** `GET /` con `Accept: text/html` → `200 text/html` con los colores `#2D4BF0` y `#FFC23D`, las fuentes Bricolage Grotesque y DM Sans, y las cinco rutas con su precio.
- [ ] **LP-02** `GET /` sin `Accept` o con `application/json` → el mismo JSON de antes.
- [ ] **LP-03** Con `CREDITS_CHECKOUT_URL` configurada, la página la usa en los botones y el `402` la devuelve en `checkout_url`.
- [ ] **LP-04** Sin URL, o con una URL que no es `https://`, `checkout_url` es `null` y la página apunta a dmglobal.tech.
- [ ] **LP-05** Con `CREDITS_PACK_PRICE_USD = 29` la página muestra `$29`; con `0` no muestra precio.
- [ ] **LP-06** La página no contiene texto en español (spec 06) y no carga scripts.
- [ ] **LP-07** Una URL de compra con `"` o `<` se escapa.

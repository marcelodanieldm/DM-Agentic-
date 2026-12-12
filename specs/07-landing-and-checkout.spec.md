# Spec 07 — Página de venta y link de compra

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Core Gateway (`GET /`, respuesta `402`) |
| Versión | 1.1.0 |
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
| `CREDITS_CHECKOUT_URL` | `str` | `""` | URL de compra del paquete de créditos. Desde la spec 08 es el checkout de Polar: la license key que entrega Polar es la API key. Vacía o que no empiece con `https://` → se trata como no configurada. |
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

**Idiomas (1.1.0).** `GET /` (con `Accept: text/html`) en inglés; `GET /es` en español latino (`es-419`, «tú») y `GET /pt` en portugués de Brasil (`pt-BR`). Los textos viven en `src/landing_i18n.py`; la plantilla `src/static/landing.html` solo tiene marcadores `{{t.clave}}`. Selector EN / ES / PT en el encabezado, como en dmglobal.tech, y `hreflang` para las tres. Los paquetes enlazan a la página de servicio en el mismo idioma (`/kya/es`, `/quality/pt`).

**Secciones, en orden.**
1. Encabezado: logo, navegación (Catalog, For businesses, How to pay, Pricing, For agents), selector de idioma y botón de compra.
2. Portada: título, bajada con la cantidad de servicios y las cuatro áreas, botón al catálogo y de compra, un mosaico y dos caminos: «construyo un agente» (al catálogo) y «tengo un negocio» (a los paquetes).
3. Cuatro áreas, en tarjetas de color pleno como «Three pieces that work together» de dmglobal.tech: Trust and payments (azul), Quality and safety (coral), Commerce and travel (amarillo), LatAm and Asia data (verde). Cada una con el problema, el resultado y un enlace que filtra el catálogo.
4. Catálogo: una tarjeta por ruta de `PRICING`, ordenadas por área, con etiqueta de área, precio USDC y créditos, qué hace, «Use it when», «Returns», método y ruta, herramienta MCP y, si existe, el enlace al paquete hecho con el cliente. Filtro por área con botones de radio y CSS, sin JavaScript. Se arma desde `PRICING` y `TOOL_DEFINITIONS`; cada ruta debe tener su ficha en `SERVICE_COPY`.
5. Por qué una sola puerta: panel comparativo «The usual way» / «With DM Agentic Hub», como «The usual approach / The DM Global method».
6. For businesses: los paquetes agrupados en tres objetivos (vender a agentes, controlar lo que pagan, que los agentes propios trabajen bien), con el precio de entrada calculado de cada página de servicio: el plan más barato que no sea un abono mensual, o el abono si es lo único.
7. How to pay: x402 en tres pasos y créditos en tres pasos, con un ejemplo de `402`.
8. Pricing: el paquete de créditos, cuántas llamadas rinde en cada ruta paga, el precio si está configurado y el botón de compra.
9. For agents: endpoint MCP, `/.well-known/mcp.json`, `/llms.txt`, `/openapi.json` y `/mcp/tools`.
10. Pie: DM Global, versión del servicio y link a `/health`.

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
- [ ] **LP-09** `/es` y `/pt` responden con su idioma, todas las rutas con su precio, sin scripts ni marcadores, y enlazan a las páginas de servicio en su idioma.
- [ ] **LP-10** Toda ruta de `PRICING` tiene ficha en `SERVICE_COPY` y el catálogo trae las cuatro áreas con su filtro.

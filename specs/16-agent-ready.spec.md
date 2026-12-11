# Spec 16 — Sitio listo para agentes (`POST /v1/agent-ready`)

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Ruta paga `POST /v1/agent-ready`, herramienta MCP `check_agent_ready_site` |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Spec 00 (cobro), spec 10 (descarga segura, sección 4.2) |
| Versión del servicio | `SERVICE_VERSION` = `1.13.0` |
| Precio | 0.10 USDC o 2 créditos |

**Objetivo.** Puestos 7 y 9 del ranking: comercios, agencias de viaje y documentación de software «listos para agentes». La ruta mide en una llamada qué tan preparado está un sitio para que un agente de IA lo lea, entienda sus precios y actúe, y dice qué arreglar. Sirve como producto del Hub y como diagnóstico de entrada de la consultoría.

## 2. Entrada

`url` (https, hasta 512 caracteres; si falta el esquema se agrega `https://`) y `profile`: `commerce` (por defecto), `travel` o `docs`. Campos de más, URL no https o con puerto distinto de 443: 422 sin cobro.

## 3. Descargas

Con `SafeFetcher` (reglas de la spec 10: solo https, solo direcciones públicas, sin seguir redirecciones), presupuesto de 6 descargas, timeout por descarga ≤ 4 s, página leída hasta 512 KiB (se trunca, no se rechaza). Orden: la página; en paralelo `/robots.txt`, `/llms.txt` y `/.well-known/mcp.json`; `/sitemap.xml` solo si robots.txt no declara `Sitemap:`; `/llms-full.txt` solo en el perfil `docs`. Si la página no responde 200: 404 `not_found`, sin cobro.

## 4. Chequeos (100 puntos)

| id | Puntos | Pasa si |
|---|---|---|
| `robots_allow_agents` | 15 | robots.txt no prohíbe `/` a GPTBot, ChatGPT-User, OAI-SearchBot, ClaudeBot, Claude-User, Claude-SearchBot, PerplexityBot, Perplexity-User, Google-Extended ni Applebot-Extended (por grupo propio o por `*`). Sin robots.txt, pasa. |
| `llms_txt` | 15 | `/llms.txt` responde 200 y empieza con `# ` (Markdown, no HTML). |
| `structured_data` | 15 | La página tiene JSON-LD con algún tipo del perfil (commerce: Product, Offer, Organization, LocalBusiness, Store…; travel: TouristTrip, Trip, TravelAgency, LodgingBusiness, Hotel, Event, Offer…; docs: TechArticle, SoftwareApplication, WebAPI, HowTo, FAQPage…). |
| `machine_prices` (commerce, travel) | 15 | Un Offer o AggregateOffer con `price`/`lowPrice` y `priceCurrency`, o `priceSpecification` con ambos. |
| `llms_full_or_markdown` (docs) | 15 | `/llms-full.txt` responde 200 y no es HTML. |
| `agent_interface` | 15 | `/.well-known/mcp.json` es un objeto JSON, o la página enlaza un OpenAPI con `rel="service-desc"`. |
| `sitemap` | 10 | robots.txt tiene `Sitemap:` o `/sitemap.xml` es un `urlset` o `sitemapindex`. |
| `page_basics` | 15 | `<title>`, meta description y `lang` en `<html>`. |

Veredicto: `READY` ≥ 75, `PARTIAL` ≥ 45, `NOT_READY` < 45. Cada chequeo fallido trae `fix` en inglés.

## 5. Salida

`url`, `profile`, `score`, `verdict`, `checks[]` (`id`, `passed`, `weight`, `detail`, `fix`), `jsonld_types` (hasta 30), `billing`, `request_id`, `checked_at`.

## 6. Criterios de Aceptación

- [ ] **AC-01** Un sitio de viajes completo (robots abierto, llms.txt, TouristTrip con Offer y precio, mcp.json, Sitemap en robots, title/description/lang) da 100 y `READY`, con 5 descargas.
- [ ] **AC-02** Un sitio vacío (solo HTML sin metadatos, todo lo demás 404) da `NOT_READY` con un `fix` por chequeo fallido.
- [ ] **AC-03** robots.txt con `User-agent: GPTBot / Disallow: /` falla y nombra a GPTBot; `User-agent: * / Disallow: /` bloquea a todos salvo que tengan su propio grupo con `Allow: /`.
- [ ] **AC-04** Perfil `docs` consulta `/llms-full.txt` y no evalúa precios.
- [ ] **AC-05** Página que no responde 200: 404 sin cobro. URL `http://` o a un host privado: 422 o 404 sin cobro. Se cobra 2 créditos solo con 200.
- [ ] **AC-06** Una página de más de 512 KiB se lee truncada sin error.

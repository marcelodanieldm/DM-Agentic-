# Spec 23 — Tienda vendible por agentes (`POST /v1/commerce/catalog`, `GET /v1/commerce/search`)

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Ruta paga `POST /v1/commerce/catalog` (MCP `build_store_catalog`), ruta gratuita `GET /v1/commerce/search` (MCP `search_store_catalog`), páginas públicas `/stores/{slug}/llms.txt`, `/products.json`, `/catalog.jsonld` |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Versión del servicio | `SERVICE_VERSION` = `1.17.0` |
| Precio | 0.10 USDC o 2 créditos; la búsqueda es gratis |

**Objetivo.** Línea 1 del plan «comercio agéntico, límites de gasto y tablero de calidad». Que el catálogo de una pyme (Tiendanube, WooCommerce o una planilla) quede legible para agentes de IA, con precio, disponibilidad y link de compra (por ejemplo, un link de pago de Mercado Pago), y que DM Global pueda alojarlo para que los agentes lo encuentren aunque el sitio del cliente no cambie.

## 2. Entrada

`store_name`, `base_url` (https), `currency` (ISO 4217, `USD` por defecto), `language` (`en`, `es`, `pt`; `es` por defecto), `contact` opcional, exactamente uno de `products` (hasta 500) o `csv` (hasta 500.000 caracteres), `url_pattern` (por defecto `{base_url}/productos/{slug}/`, el formato de Tiendanube), `store_slug` (3 a 40 caracteres `[a-z0-9-]`) y `publish`.

Columnas del CSV reconocidas sin importar mayúsculas ni tildes: id/sku/código, slug/identificador de url/handle, name/nombre/nome/título, description/descripción/descrição, price/precio/preço/valor, currency/moneda, url/link, image/imagen/imagem, category/categoría, stock/estoque, buy_url/link de pago/link de pagamento. Separador `,`, `;` o tabulador. Precios `1.234,56`, `1,234.56`, `$ 5900`. Filas sin nombre (variantes de Tiendanube), con precio inválido o id repetido se informan en `skipped`. HTML de la descripción se limpia.

## 3. Reglas

1. Sin productos válidos: 422 `no_valid_products`, sin cobro.
2. `publish` exige `X-API-Key` (pago con créditos) y `store_slug`; sin clave: 401. Un slug de otra clave: 409 `store_slug_taken`, sin cobro. La misma clave reemplaza su catálogo.
3. `jsonld`: `ItemList` de `Product` con `Offer` (precio con 2 decimales, moneda, disponibilidad schema.org, `url` = link de compra o página).
4. `llms_txt`: título, resumen en el idioma de la tienda, sitio, feed y contacto, y hasta 200 productos con link, precio y estado.
5. `issues` por producto: `missing_description`, `missing_image`, `missing_url`, `price_zero`, `out_of_stock`.
6. Búsqueda: todas las palabras deben aparecer en nombre, descripción o categoría; pesa más el nombre; primero lo disponible y más barato. Sin `q` devuelve los primeros productos.

## 4. Criterios de Aceptación

- [ ] **AC-01** Lista de productos: 200 con `jsonld`, `llms_txt`, `feed` e `issues`; 2 créditos cobrados.
- [ ] **AC-02** CSV de Tiendanube con `;`, precios `1.234,56`, filas de variantes sin nombre y URL armada desde el slug.
- [ ] **AC-03** Publicar con clave: `/stores/{slug}/llms.txt`, `/products.json` y `/catalog.jsonld` responden; otra clave con el mismo slug: 409 sin cobro.
- [ ] **AC-04** Búsqueda gratis encuentra por palabra y responde 404 con un slug desconocido.
- [ ] **AC-05** CSV sin columnas de nombre o precio: 422 sin cobro; sin pago: 402 con 0.10 USDC; las dos herramientas MCP figuran.

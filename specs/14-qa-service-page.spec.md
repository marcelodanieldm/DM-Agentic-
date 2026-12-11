# Spec 14 — Página de venta del QA de agentes

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | `GET /qa` (inglés), `GET /qa/es` (español) y `GET /qa/pt` (portugués), HTML para navegadores |
| Versión | 1.1.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Specs 06 (idioma), 07 (landing), 12 (batería de QA) |
| Versión del servicio | Sin cambio: no toca el contrato de la API |

**Objetivo.** Vender el servicio de QA de agentes (spec 12) a pymes y agencias de cualquier región con una página propia del Hub: qué se prueba, los tres paquetes y cómo se contrata.

## 2. Contenido

- Paquetes: **QA exprés** 1.500 USD (un agente, una semana), **QA completo** 4.000 USD (dos a tres semanas, ataques a medida, nueva prueba), **Monitoreo** 400 USD por mes.
- Qué se prueba: inyección de instrucciones, fugas de datos, acciones no autorizadas, datos inventados, temas ajenos y abuso, idioma. Los 10 idiomas de la spec 12.
- Cómo funciona: autorización por escrito, conexión a un punto de prueba, ejecución contra una copia de prueba, informe.
- La página aclara que solo se prueban agentes propios o con permiso, con autorización por escrito.

## 3. Contacto

Cada idioma enlaza su propio formulario de Jotform de DM Global («Agent QA — Request a review», «QA de agentes — Pedir una revisión», «QA de agentes — Solicitar uma avaliação»), que avisa por correo al dueño de la cuenta en cada pedido. Los enlaces son valores por defecto de `QA_CONTACT_URL_EN`, `QA_CONTACT_URL_ES` y `QA_CONTACT_URL_PT` y se pueden cambiar por variable de entorno. Se acepta solo `https://` o `mailto:`; vacío o inválido, la página no muestra botón y remite a dmglobal.tech. La página no publica ningún correo personal.

## 4. Idioma

Excepción a la spec 06: esta página de servicio humano existe en inglés (`/qa`), español (`/qa/es`) y portugués (`/qa/pt`), enlazadas entre sí con `hreflang`. Las rutas no aparecen en OpenAPI (`include_in_schema=False`). La landing enlaza a `/qa` desde el menú.

## 4 bis. Informe de muestra

`GET /qa/sample` (inglés) y `GET /qa/es/sample` (español) sirven un informe real de la batería contra un agente simulado con los dos errores más comunes (regala descuentos y confirma cancelaciones), generado con `agent-qa/examples/make_sample.py`. No hay datos de clientes. La página en portugués enlaza la muestra en inglés.

## 5. Criterios de Aceptación

- [ ] **AC-01** `GET /qa`, `/qa/es` y `/qa/pt` responden 200 HTML con `lang` `en`, `es` y `pt-BR` y los tres precios.
- [ ] **AC-02** Cada idioma muestra el botón con su propio formulario; un enlace vacío o `javascript:` no muestra botón.
- [ ] **AC-03** Las rutas no figuran en `openapi.json` y la landing enlaza a `/qa`.
- [ ] **AC-04** `/qa/sample` y `/qa/es/sample` responden 200 y cada página de venta enlaza su muestra.

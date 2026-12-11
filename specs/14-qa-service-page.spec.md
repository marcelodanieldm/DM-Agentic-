# Spec 14 — Página de venta del QA de agentes

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | `GET /qa` (inglés) y `GET /qa/es` (español), HTML para navegadores |
| Versión | 1.0.0 |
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

Variable `QA_CONTACT_URL` (variable de repositorio de GitHub, pasa al contenedor en el deploy). Se acepta solo si empieza con `https://` o `mailto:`. Vacía o inválida: la página no muestra botón y dice que se escriba desde dmglobal.tech. La página no publica ningún correo personal.

## 4. Idioma

Excepción a la spec 06: esta página de servicio humano existe en inglés (`/qa`) y en español (`/qa/es`), enlazadas entre sí con `hreflang`. Las rutas no aparecen en OpenAPI (`include_in_schema=False`). La landing enlaza a `/qa` desde el menú.

## 5. Criterios de Aceptación

- [ ] **AC-01** `GET /qa` responde 200 HTML con `lang="en"` y los tres precios; `GET /qa/es` con `lang="es"` y los mismos precios en formato español.
- [ ] **AC-02** Con `QA_CONTACT_URL=https://…` aparece el botón con ese enlace; vacío o `javascript:` no aparece ningún enlace de contacto.
- [ ] **AC-03** Las rutas no figuran en `openapi.json` y la landing enlaza a `/qa`.

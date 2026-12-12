# Spec 17 — Páginas de venta «Listo para agentes» y «Empleados digitales»

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | `GET /ready`, `/staff`, `/kya`, `/travel`, `/publishers`, `/localize`, `/spend`, `/commerce` y `/quality`, cada una con `/es` y `/pt` (HTML, fuera de OpenAPI) |
| Versión | 1.5.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Specs 06 (excepción de páginas de servicio humano), 14 (estilo de /qa), 16 (chequeo) |
| Versión del servicio | Sin cambio de contrato de API |

**Objetivo.** Vender los puestos 7, 8, 9, 12, 13, 14 y 15 del ranking en inglés, español y portugués, con precios fijos y un formulario de contacto por idioma.

## 2. Ofertas y precios

- `/ready` (puestos 7 y 9): diagnóstico gratis; Tienda online 450 USD; Negocio de turismo 700 USD; Documentación de software 900 USD; Seguimiento 29 USD por mes.
- `/staff` (puesto 8): ocho roles armados con los 45 flujos de turismo (recepcionista 2, 4, 5, 8; gerente de ingresos 3, 6, 7, 9; vendedor de excursiones 11, 13, 15, 17, 18; coordinador de salidas 12, 16, 19, 20; anfitrión 23, 26, 28, 30, 31; planificador de cocina 22, 27, 29, 33, 35; despachante de traslados 36, 38, 40, 41, 42, 44; gestor de reputación 10, 14, 24, 39). Un empleado 99 USD por mes; equipo de tres 249 USD por mes; mínimo 3 meses; sin implementación; mensajes de Meta aparte.

- `/kya` (puesto 12, spec 18): pago por consulta 0,08 USD; Plan comercio 49 USD por mes (hasta 1.000 consultas y vigilancia de hasta 10 agentes); Integración 450 USD.
- `/travel` (puesto 13, spec 20): pago por revisión 0,03 USD; Agente de reservas 600 USD pago único (agente conectado al catálogo o proveedores, topes, aprobación por WhatsApp); Operación 49 USD por mes (hasta 2.000 revisiones e informe mensual).
- `/publishers` (puesto 14, spec 15 sección 4): kit abierto 0 USD; Puesta en marcha 350 USD; Informe 19 USD por mes.
- `/quality` (spec 24): Básico 29 USD por mes; Pro 79 USD por mes.
- `/commerce` (spec 23): Tienda 450 USD; Tienda + KYA 650 USD; Turismo 900 USD; Mantenimiento 39 USD por mes.
- `/spend` (spec 22): pago por revisión 0,01 USD; Equipo 49 USD por mes (hasta 20 agentes y 10.000 revisiones); Integración 600 USD.
- `/localize` (puesto 15, spec 21): pago por consulta 0,03 USD (hasta 20 textos); Catálogo 150 USD (hasta 500 productos en 3 idiomas con revisión humana de lo marcado); Actualizaciones 29 USD por mes (hasta 200 textos).

## 3. Contacto

Un formulario de Jotform «Pedir propuesta» por idioma, compartido por todas las páginas, en `PROPOSAL_CONTACT_URL_EN`, `_ES` y `_PT` (valores por defecto en `src/config.py`). Misma regla que la spec 14: solo `https://` o `mailto:`; si no, sin botón.

## 4. Criterios de Aceptación

- [ ] **AC-01** Las veintisiete rutas responden 200 HTML con `lang` `en`, `es` o `pt-BR`, los precios de la sección 2 y enlaces a los otros dos idiomas.
- [ ] **AC-02** Cada idioma enlaza su propio formulario; con un enlace vacío o `javascript:` no hay botón.
- [ ] **AC-03** `/staff` muestra los ocho roles; ninguna ruta figura en OpenAPI; la landing enlaza todas las páginas desde la sección «For businesses» (`#business`), y el menú superior queda en cinco enlaces.

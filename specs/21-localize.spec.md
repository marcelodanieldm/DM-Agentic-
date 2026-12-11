# Spec 21 — Traducción y localización para agentes (`POST /v1/localize`)

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Ruta paga `POST /v1/localize`, herramienta MCP `localize_for_agents` |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | Spec 02 (cliente de Gemini) |
| Versión del servicio | `SERVICE_VERSION` = `1.15.0` |
| Precio | 0.03 USDC o 1 crédito |

**Objetivo.** Puesto 15 del ranking. Los agentes que venden en varios países necesitan textos comerciales en el idioma del comprador sin errores en lo que importa: precios, números, monedas, enlaces y marcas. La ruta traduce con Gemini y verifica cada traducción con reglas deterministas.

## 2. Entrada

`items` (1 a 20; cada uno con `id` único, `text` de hasta 2000 caracteres y `kind` opcional), máximo 3000 caracteres en total; `target` (`en`, `es`, `pt`, `zh`); `locale` opcional que debe empezar con `target` (`es-419`, `es-AR`, `es-MX`, `es-CO`, `es-ES`, `pt-BR`, `pt-PT`, `en-US`, `en-GB`, `zh-CN`, `zh-TW`); `source` opcional; `glossary` (hasta 50 términos de 1 a 80 caracteres); `tone` (`neutral`, `formal`, `friendly`). Sin `locale` se usa `en-US`, `es-419`, `pt-BR` o `zh-CN`. Errores de entrada: 422 sin cobro.

## 3. Reglas

1. Una sola llamada a Gemini con temperatura 0 y salida JSON, con hasta 5 s de espera. Instrucciones: mantener números, códigos de moneda, URL, correos y términos del glosario tal cual; no convertir monedas; español neutro con «tú» salvo `es-AR`.
2. La respuesta debe traer exactamente los mismos `id`; si no, o si Gemini falla: 503 sin cobro.
3. Control por ítem, comparando multiconjuntos entre original y traducción: números (`number_changed`), códigos de moneda ISO de una lista fija y `USDC` (`currency_changed`), URL (`url_changed`), correos (`email_changed`), términos del glosario presentes en el original (`glossary_term_missing`), traducción vacía (`empty`).
4. Con problemas la respuesta sigue siendo 200 y se cobra: cada ítem trae `integrity_ok` y `issues`, y `all_ok` resume.

## 4. Salida

`target`, `locale`, `items` (`id`, `text`, `integrity_ok`, `issues`), `all_ok`, `billing`, `request_id`, `translated_at`.

## 5. Criterios de Aceptación

- [ ] **AC-01** Traducción que conserva precio, moneda y URL: `integrity_ok: true`, 1 crédito cobrado.
- [ ] **AC-02** Traducción que cambia «89» por «98» o quita el término del glosario: `number_changed` o `glossary_term_missing`, `all_ok: false`, se cobra.
- [ ] **AC-03** Gemini devuelve ids distintos o falla: 503 sin cobro.
- [ ] **AC-04** Más de 3000 caracteres, ids repetidos o `locale` que no coincide: 422 sin cobro.
- [ ] **AC-05** Sin pago: 402 con 0.03 USDC; la herramienta MCP figura con 1 crédito.

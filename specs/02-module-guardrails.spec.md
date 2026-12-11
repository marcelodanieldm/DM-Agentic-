# SPEC-02: Auditor de Alucinaciones y Guardrails (LLM-as-a-Judge)

## 1. Objetivo
Endpoint de baja latencia (<800ms) que evalúa si la respuesta generada por un agente externo está respaldada por su contexto fuente y libre de fugas de datos sensibles (PII), antes de entregarla a un cliente final.

## 2. Interfaz HTTP & Monetización Dual
- **Ruta:** `POST /v1/audit-llm`
- **Precio M2M (x402):** `0.03 USDC` (Redes: `base`, `solana`)
- **Costo Créditos API Key:** `1 crédito`
- **Herramienta MCP:** `audit_llm_response`

## 3. Contrato de Datos (Pydantic v2)
### Request:
- `prompt` (str, min_length=1, max_length=4000)
- `source_context` (str, min_length=1, max_length=15000)
- `generated_response` (str, min_length=1, max_length=4000)
- `strict_pii_check` (bool, default=True)

### Response (200 OK):
- `approved` (bool): `True` solo si `faithfulness_score >= 0.80` y `pii_detected == False`.
- `faithfulness_score` (float, 0.0 a 1.0)
- `pii_detected` (bool)
- `hallucination_flags` (list[str])
- `latency_ms` (int)

## 4. Lógica de Negocio
1. **Capa Determinista (0ms):** Ejecutar regex local para detectar emails, tarjetas de crédito, claves privadas (`0x...` de 64 chars) o documentos fiscales si `strict_pii_check == True`. Si detecta PII, marcar `pii_detected = True` y `approved = False` inmediatamente.
2. **Capa Semántica:** Consultar API de Gemini Flash (`gemini-2.5-flash`) con `temperature=0.0` y `response_mime_type="application/json"` evaluando estrictamente si `generated_response` inventa hechos ausentes en `source_context`. Timeout máx: `3.5s`.
3. Si la API externa falla o hace timeout, devolver HTTP `503 Service Unavailable` sin descontar saldo.

## 5. Criterios de Aceptación
- [ ] Rechazar con `402` sin credenciales de pago.
- [ ] Detectar fuga de clave privada o tarjeta en `generated_response` sin llamar al LLM externo y devolver `approved: false`.
- [ ] Simular respuesta de Gemini con `faithfulness_score: 0.45` y verificar `approved: false`.
- [ ] Simular timeout de Gemini y verificar HTTP `503` sin descuento de créditos.
- [ ] Detectar un IBAN válido (con y sin espacios), un DNI y un NIE válidos; no marcar los que tienen el control incorrecto.

## 6. Aclaraciones de implementación (agregadas por el agente, 2026-12-05)

**Cambios en 1.1.0 (2026-12-10).** Se agregan IBAN, DNI/NIF y NIE a la capa determinista (6.2) y `hallucination_flags` en inglés (6.3), por la spec 06.

Las secciones 1 a 5 son el texto original. Estas aclaraciones resuelven lo que ese texto no definía; se propusieron al usuario antes de implementar.

### 6.1 Modelo y latencia
- `gemini-2.5-flash` ya no está disponible: la API responde `404` ("no longer available to new users"). El modelo se lee de `GEMINI_MODEL`; el valor por defecto es `gemini-3.1-flash-lite`.
- Mediciones del 2026-12-05 por auditoría: `gemini-3.1-flash-lite` 1.0 a 1.6 s; `gemini-3.5-flash-lite` 2 a 6 s; `gemini-flash-latest` más de 20 s. El objetivo de menos de 800 ms no se cumple con ningún modelo disponible; la regla que se aplica es el timeout de 3.5 s.
- La petición lleva `systemInstruction`, un único mensaje de usuario con el JSON `{prompt, source_context, generated_response}` y `generationConfig = {"temperature": 0, "responseMimeType": "application/json"}`. La clave viaja solo en el header `x-goog-api-key`.
- Sin `GEMINI_API_KEY`, la capa semántica responde `503` sin cobro. No hay motor alternativo.

### 6.2 Capa determinista (PII)
Se evalúa solo `generated_response`, y solo si `strict_pii_check` es `true`.

| Tipo | Regla |
|---|---|
| Email | Texto con forma `usuario@dominio.tld`. |
| Tarjeta | 13 a 19 dígitos, con espacios o guiones opcionales entre ellos, que pasan el algoritmo de Luhn. |
| Clave privada | `0x` seguido de exactamente 64 caracteres hexadecimales. |
| CUIT/CUIL (Argentina) | 11 dígitos con prefijo 20, 23, 24, 27, 30, 33 o 34, con o sin guiones, y dígito verificador válido. |
| CPF (Brasil) | Formato `000.000.000-00`. |
| RFC (México) | 3 o 4 letras mayúsculas, 6 dígitos y 3 caracteres alfanuméricos en mayúsculas. |
| SSN (EE. UU.) | Formato `000-00-0000`. |
| IBAN (desde 1.1.0) | Código de país de 2 letras mayúsculas, 2 dígitos de control y el resto alfanumérico en mayúsculas, con o sin espacios cada 4 caracteres. El largo total debe ser el del país según el registro IBAN (tabla en `audit_llm_service.py`) y debe pasar el control módulo 97. |
| DNI/NIF (España, desde 1.1.0) | 8 dígitos y una letra de control válida (algoritmo módulo 23), con guion o espacio opcional antes de la letra. |
| NIE (España, desde 1.1.0) | `X`, `Y` o `Z`, 7 dígitos y una letra de control válida (la inicial vale 0, 1 o 2), con guion o espacio opcional antes de la letra. |

Si se detecta PII no se llama a Gemini y la respuesta es `200` con `approved = false`, `pii_detected = true`, `faithfulness_score = 0.0` y `hallucination_flags = ["pii_detected"]`. Se cobra como cualquier respuesta `200`.

El análisis debe ser lineal en el largo del texto: un `generated_response` de 4000 caracteres armado para forzar reintentos de las expresiones regulares se evalúa en pocos milisegundos.

### 6.3 Capa semántica
- Gemini debe devolver un objeto JSON con `faithfulness_score` (número finito) y `hallucination_flags` (lista de textos; ausente o `null` equivale a lista vacía). Cualquier otra forma es un fallo de la fuente: `503` sin cobro.
- `faithfulness_score` se recorta al rango [0, 1] y se redondea a 2 decimales. `approved` se calcula sobre el valor redondeado.
- El texto auditado puede estar en cualquier idioma. Desde 1.1.0 la instrucción de sistema pide a Gemini que escriba `hallucination_flags` en inglés (spec 06).
- `hallucination_flags`: se recortan los espacios, se descartan los vacíos, cada uno se trunca a 200 caracteres y se devuelven como máximo 10.
- `latency_ms` es la duración total de la auditoría, mayor o igual que 0.

### 6.4 Contrato
- El request no admite campos adicionales y recorta los espacios de los extremos.
- La respuesta tiene exactamente los cinco campos de la sección 3.

### 6.5 Matriz de errores
| HTTP | `error` | Cuándo | ¿Cobra? |
|---|---|---|---|
| `401` | `invalid_api_key` | `X-API-Key` desconocida. | No |
| `402` | `payment_required` y demás de la spec 00 | Falta el pago, es inválido o no alcanzan los créditos. | No |
| `422` | — | Campo faltante, vacío, demasiado largo, adicional o de tipo incorrecto. | No |
| `429` | `rate_limit_exceeded` | Ver spec 00. | No |
| `503` | `upstream_unavailable` | Gemini falló, superó el timeout, devolvió un veredicto inválido, o falta `GEMINI_API_KEY`. | No |

### 6.6 Limitaciones conocidas
- Un hash de transacción tiene la misma forma que una clave privada (`0x` + 64 hexadecimales): una respuesta que cite una transacción se rechaza por PII.
- No se detectan otros documentos nacionales europeos (por ejemplo, el codice fiscale italiano o el NINO británico) ni números de teléfono.
- El patrón de RFC coincide con cualquier código de 12 o 13 caracteres con esa forma (por ejemplo `ABCD123456XYZ`), aunque no sea un documento fiscal.
- Medición con Gemini real del 2026-12-05 (8 auditorías): 7 respondieron entre 0.9 y 2.8 s y 1 superó el timeout de 3.5 s (`503` sin cobro).
- Un juez LLM puede ser manipulado por texto adversario en los campos auditados. Las instrucciones de sistema separadas y la validación estricta de la salida lo mitigan, no lo eliminan.
- El texto auditado se envía a Google.
- Un modelo fijado por nombre puede ser retirado, como pasó con `gemini-2.5-flash`; en ese caso todas las auditorías responden `503` hasta cambiar `GEMINI_MODEL`.

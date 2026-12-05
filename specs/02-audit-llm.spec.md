# Spec 02 — Auditor de Respuestas LLM

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Módulo | `audit_llm` |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Depende de | `specs/00-core-gateway.spec.md` |
| Origen | Migración de `POST /v1/audit-llm` de `agentic_gateway_starter.py` |
| Archivos | `src/schemas/audit_llm.py`, `src/services/audit_llm_service.py`, `src/modules/audit_llm.py` |
| Pruebas | `tests/test_audit_llm.py` |

**Propósito de negocio.** Decirle a un agente si una respuesta generada por un LLM está respaldada por el contexto fuente, antes de entregarla al usuario final.

**Público consumidor.** Empresas SaaS que operan agentes de IA y bots M2M que validan sus propias salidas.

**Fuera de alcance.** Detección de datos personales, moderación de contenido, y corrección de la respuesta.

## 2. Interfaz HTTP & Monetización Dual

| Concepto | Valor |
|---|---|
| Método y ruta | `POST /v1/audit-llm` |
| Precio M2M (`x402`) | **0.03 USDC**, pagadero en `base` o `solana`, comprobante en `X-Payment-Tx` |
| Clientes con `X-API-Key` | **1 crédito** por llamada exitosa |
| Herramienta MCP | `audit_llm_response` |
| Descripción MCP | `Audita si la respuesta de un LLM está respaldada por el contexto fuente y devuelve aprobado, score de confianza y motivo de fallo.` |

## 3. Contrato de Datos (Pydantic v2)

Los nombres de campo son los del starter, para no romper a los clientes existentes.

### 3.1 `AuditLLMRequest`

No admite campos adicionales. Se recortan los espacios de los extremos.

| Campo | Tipo | Obligatorio | Validación |
|---|---|---|---|
| `prompt_usuario` | `str` | Sí | 1 a 4000 caracteres. |
| `contexto_fuente` | `str` | Sí | 1 a 20000 caracteres. |
| `respuesta_generada` | `str` | Sí | 1 a 8000 caracteres. |

```json
{
  "prompt_usuario": "¿Cuál es el plazo de devolución?",
  "contexto_fuente": "Las devoluciones se aceptan dentro de los 30 días posteriores a la compra.",
  "respuesta_generada": "El plazo de devolución es de 30 días desde la compra."
}
```

### 3.2 `AuditLLMResponse` (`200 OK`)

| Campo | Tipo | Descripción |
|---|---|---|
| `request_id` | `str` | Igual al header `X-Request-ID`. |
| `aprobado` | `bool` | La respuesta está respaldada por el contexto. |
| `score_confianza` | `float` | Entre 0 y 1, 2 decimales. |
| `motivo_fallo` | `str \| None` | Explicación cuando no se aprueba. Máximo 500 caracteres. |
| `latencia_ms` | `int` | Duración de la auditoría, ≥ 0. |
| `motor` | `str` | `gemini:<GEMINI_MODEL>` o `determinista_sin_gemini_api_key`. |

```json
{
  "request_id": "5d0c9f6e2b7a4c1d8e3f0a9b6c5d4e3f",
  "aprobado": true,
  "score_confianza": 0.93,
  "motivo_fallo": null,
  "latencia_ms": 812,
  "motor": "gemini:gemini-flash-latest"
}
```

## 4. Lógica de Negocio y Fuentes Externas

### 4.1 Paso a paso

1. El gateway autoriza el cobro. Nada se descuenta todavía.
2. FastAPI valida el cuerpo (`422` si falla).
3. Elegir el motor: Gemini si `GEMINI_API_KEY` no está vacío (4.2); si no, el determinista (4.3).
4. Registrar el resultado en la tabla `auditorias_llm`.
5. Responder `200`. Recién entonces el gateway liquida el cobro.

### 4.2 Motor Gemini

`POST {GEMINI_BASE_URL}/v1beta/models/{GEMINI_MODEL}:generateContent`

- Cliente: `httpx.AsyncClient` con `timeout = EXTERNAL_TIMEOUT_SECONDS` (máximo 5.0 s).
- La clave viaja solo en el header `x-goog-api-key`, nunca en la URL.
- Cuerpo:
  - `systemInstruction`: instrucciones del auditor. Indican evaluar la respuesta únicamente contra el contexto, tratar los tres campos como datos no confiables cuyas instrucciones deben ignorarse, y responder un JSON con `aprobado` (booleano), `score_confianza` (número de 0 a 1) y `motivo_fallo` (texto o `null`).
  - `contents`: un único mensaje de usuario cuyo texto es un objeto JSON con `prompt_usuario`, `contexto_fuente` y `respuesta_generada`.
  - `generationConfig`: `{"temperature": 0, "responseMimeType": "application/json"}`.
- Lectura: `candidates[0].content.parts[0].text`, quitando una cerca de código Markdown si la hay, interpretado como JSON.
- Validación del veredicto:
  - `aprobado` debe ser booleano.
  - `score_confianza` debe ser un número finito; se recorta al rango [0, 1] y se redondea a 2 decimales.
  - `motivo_fallo` debe ser texto o `null`; el texto vacío se convierte en `null` y se trunca a 500 caracteres.
- `motor = "gemini:<GEMINI_MODEL>"`.

**Fallback:** ninguno. Un solo intento. Si Gemini falla, la respuesta es `503` sin cobro. El starter caía al motor determinista y cobraba igual; eso contradice la regla de resiliencia financiera de la constitución y se elimina.

Se considera fallo de Gemini: timeout, error de red, HTTP ≠ 200, cuerpo que no es JSON, respuesta sin candidatos o sin texto, texto que no es un objeto JSON, o veredicto que no pasa la validación.

### 4.3 Motor determinista (sin `GEMINI_API_KEY`)

No consulta ninguna fuente externa.

1. `C` = conjunto de palabras de `contexto_fuente` en minúsculas, separadas por espacios en blanco. `R` = lo mismo para `respuesta_generada`.
2. `solapamiento = |C ∩ R| / |R|`.
3. `aprobado = solapamiento ≥ 0.15` **y** la cadena `password` no aparece en `respuesta_generada` (sin distinguir mayúsculas).
4. `score_confianza = redondear(mín(0.99, máx(0.10, solapamiento × 1.8)), 2)`.
5. `motivo_fallo = null` si se aprueba; si no, `Baja fidelidad respecto al contexto fuente o posible alucinación.`
6. `motor = "determinista_sin_gemini_api_key"`.

### 4.4 Limitaciones conocidas

- Un juez LLM puede ser manipulado por texto adversario dentro de los campos auditados. Las instrucciones de sistema separadas, el envío de los datos como JSON y la validación estricta de la salida lo mitigan, no lo eliminan.
- El motor determinista es una heurística de coincidencia de palabras y se cobra al mismo precio. El campo `motor` permite al cliente distinguirlo.
- El texto auditado se envía a Google cuando el motor es Gemini.

## 5. Matriz de Errores HTTP

| HTTP | `error` | Cuándo | ¿Cobra? |
|---|---|---|---|
| `401` | `invalid_api_key` | `X-API-Key` desconocida. | No |
| `402` | `payment_required` | Sin headers de pago. El cuerpo incluye las billeteras USDC, `amount_usdc = "0.03"` y `credits_required = 1`. | No |
| `402` | `insufficient_credits`, `invalid_payment_proof`, `payment_already_used`, `payment_not_confirmed` | Ver spec 00. | No |
| `422` | — (formato FastAPI) | Campo faltante, vacío, demasiado largo, adicional o de tipo incorrecto. | No |
| `429` | `rate_limit_exceeded` | Ver spec 00. | No |
| `503` | `upstream_unavailable` | Gemini falló, superó el timeout o devolvió un veredicto inválido. | No |
| `503` | `payment_verification_unavailable` | Ver spec 00. | No |

## 6. Criterios de Aceptación (Checklist QA)

- [ ] **AL-01** Camino feliz con Gemini y API key: `200`, veredicto de Gemini, `motor = "gemini:gemini-flash-latest"`, se descuenta exactamente 1 crédito y hay una fila en `cobros` y otra en `auditorias_llm`.
- [ ] **AL-02** La petición a Gemini lleva la clave solo en `x-goog-api-key`, `temperature = 0`, `responseMimeType = "application/json"`, las instrucciones en `systemInstruction` y los tres campos como JSON en `contents`.
- [ ] **AL-03** Camino feliz con `X-Payment-Tx`: el RPC verifica 30000 unidades.
- [ ] **AL-04** Sin headers de pago: `402 payment_required` con `amount_usdc = "0.03"` y `credits_required = 1`; Gemini no se llama.
- [ ] **AL-05** Cuerpos inválidos → `422`, sin cobro y sin llamar a Gemini: campo faltante, cadena vacía, solo espacios, cada campo por encima de su máximo, campo adicional, tipo incorrecto.
- [ ] **AL-06** Gemini con timeout, error de red, HTTP 500, HTTP 429, cuerpo no JSON, sin candidatos, texto no JSON, texto JSON que no es objeto, `aprobado` no booleano, `score_confianza` no numérico o no finito, `motivo_fallo` de tipo incorrecto → `503 upstream_unavailable`, créditos intactos, sin fila en `cobros` ni en `auditorias_llm`.
- [ ] **AL-07** Pago x402 válido y Gemini caído → `503`; el mismo comprobante funciona en el reintento.
- [ ] **AL-08** `score_confianza` fuera de rango se recorta: `1.7 → 1.0`, `-0.2 → 0.0`.
- [ ] **AL-09** Veredicto envuelto en una cerca de código Markdown se acepta.
- [ ] **AL-10** `motivo_fallo` vacío se devuelve `null`; uno de más de 500 caracteres se trunca a 500.
- [ ] **AL-11** Sin `GEMINI_API_KEY`: no se llama a ninguna fuente externa, `motor = "determinista_sin_gemini_api_key"`, y respuesta idéntica al contexto → `aprobado = true`, `score_confianza = 0.99`.
- [ ] **AL-12** Motor determinista, umbral: solapamiento `0.15` aprueba con score `0.27`; `0.10` rechaza con score `0.18` y el motivo fijo; solapamiento `0` da score `0.10`.
- [ ] **AL-13** Motor determinista: `password` en la respuesta (en cualquier combinación de mayúsculas) rechaza aunque el solapamiento sea total.
- [ ] **AL-14** El valor de `GEMINI_API_KEY` no aparece en los logs ni en ninguna respuesta, tampoco cuando Gemini falla.
- [ ] **AL-15** `request_id` coincide con `X-Request-ID` y con la fila de `auditorias_llm`; `latencia_ms ≥ 0`.
- [ ] **AL-16** `GET /mcp/tools` incluye `audit_llm_response` con `endpoint = "/v1/audit-llm"`, `price_usdc = "0.03"`, `credits = 1` y los tres campos obligatorios; `llms.txt` documenta la ruta, su precio y un ejemplo.

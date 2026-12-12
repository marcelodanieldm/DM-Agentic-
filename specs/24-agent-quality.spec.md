# Spec 24 — Tablero de calidad del agente (`POST /v1/quality/report`)

## 1. Metadatos y Objetivo

| Campo | Valor |
|---|---|
| Alcance | Ruta paga `POST /v1/quality/report` (MCP `agent_quality_report`) y página de venta `/quality` (spec 17) |
| Versión | 1.0.0 |
| Estado | Redactada por el agente a pedido del usuario; pendiente de revisión manual |
| Versión del servicio | `SERVICE_VERSION` = `1.18.0` |
| Precio | 0.25 USDC o 5 créditos por informe |
| Archivos | `src/schemas/quality.py`, `src/services/quality_service.py`, `src/modules/quality.py` |
| Pruebas | `tests/test_quality.py` |

**Objetivo.** Línea 5 del plan «comercio agéntico, límites de gasto y tablero de calidad». Que la pyme con un agente de ventas o atención (WhatsApp vía Chatwoot, por ejemplo el agente de ventas de los 45 flujos) reciba cada semana un informe simple: cuánto atendió y resolvió el agente, cuánto derivó, cuánto vendió, si inventó datos y qué no supo responder. El informe sale como JSON y como texto listo para WhatsApp o correo; el envío lo hace el flujo de n8n del cliente.

## 2. Entrada

`knowledge_base` (hasta 30.000 caracteres) y exactamente uno de:

- `conversations` (hasta 500): `id`, `status` (`resolved`, `handed_off`, `open`), `outcome` (`none`, `sale`, `booking`) y `messages` (hasta 200, con `role` `customer`, `agent` o `human` y `text`).
- `chatwoot` (hasta 500): objetos de conversación de la API de Chatwoot con `id`, `status`, `labels` y `messages` o `payload`. `message_type` 0 es del cliente; 1 y 3 son salientes, de una persona si `sender.type` (o `sender_type`) es `user` y del agente en otro caso. Se ignoran notas privadas, mensajes de actividad y mensajes vacíos. Una conversación con mensajes de una persona o con etiqueta `handoff`, `derivado`, `humano`, `human`, `transferido` o `escalado` cuenta como derivada. `sale_labels` y `booking_labels` (sin tildes ni mayúsculas) marcan ventas y reservas. Las conversaciones sin mensajes útiles se cuentan en `skipped_conversations`.

Opcionales: `agent_name`, `language` (`es` por defecto, también `pt` y `en`), `period_label`, `audit` (true), `audit_sample` (1 a 40, 20 por defecto) y `previous` (`quality_score`, `invented_rate`, `self_resolved_rate` del informe anterior).

## 3. Reglas

1. Cada respuesta del agente se empareja con el último mensaje del cliente. Si la respuesta dice que no sabe o que deriva (frases en español, portugués e inglés), la pregunta va a `unanswered` con `agent_did_not_know`. La última pregunta antes de que tome la conversación una persona va con `handed_off`. Las respuestas de menos de 15 caracteres no se auditan.
2. La muestra a auditar reparte una respuesta por conversación por vuelta hasta `audit_sample`. Se audita con Gemini en lotes de 10 en paralelo (5 s por lote) contra la base de conocimiento; puntaje menor a 0,80 es respuesta inventada.
3. Si falla un lote, el informe sale con lo auditado y `audit_incomplete` = true. Si fallan todos: 503 sin cobro.
4. `quality_score` de 0 a 100: 60 % respuestas fieles, 25 % conversaciones resueltas sin persona, 15 % preguntas respondidas. Sin auditoría se reparte el peso entre las otras dos partes.
5. Alertas: `quality_drop` (10 puntos menos que `previous`), `invented_up` (5 puntos más de tasa inventada), `resolution_down` (10 puntos menos de resolución propia), `invented_high` (10 % o más de respuestas inventadas). Los textos salen en el idioma pedido.
6. Los extractos enmascaran correos y números de 8 dígitos o más, y se cortan en 300 caracteres. Se listan hasta 50 respuestas marcadas y 50 preguntas.
7. Nada se guarda. Sin conversaciones con mensajes: 422 `no_conversations`, sin cobro.

## 4. Criterios de Aceptación

- [ ] **AC-01** Conversaciones propias: métricas, puntaje, respuestas inventadas y preguntas sin respuesta correctas; 5 créditos cobrados.
- [ ] **AC-02** Exportación de Chatwoot: notas privadas y actividad ignoradas, persona detectada por `sender.type`, ventas por etiqueta, conversación vacía en `skipped_conversations`.
- [ ] **AC-03** Alertas frente a la semana anterior y texto del informe en el idioma pedido, con datos enmascarados.
- [ ] **AC-04** Un lote de Gemini falla: `audit_incomplete`; fallan todos: 503 sin cobro; `audit` false no llama a Gemini.
- [ ] **AC-05** Entrada inválida o sin conversaciones: 422 sin cobro; sin pago: 402 con 0.25 USDC; la herramienta MCP figura.

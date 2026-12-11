# Constitución de Ingeniería: Agentic Hub (Spec-Driven Development)

## 1. Principio Rector
- Las especificaciones en `/specs/*.spec.md` son la **única fuente de verdad**.
- Nunca generes ni modifiques código en `/src` sin una especificación aprobada en `/specs`.
- Si detectas una ambigüedad entre el código y una `.spec.md`, prevalece siempre la especificación.

## 2. Arquitectura Hub & Spoke
- **Core Gateway (`/src/gateway.py`):** Centraliza autenticación, cobro dual (`x402` USDC on-chain o `X-API-Key` prepaga), rate-limiting y telemetría.
- **Módulos (`/src/modules/*.py`):** Routers aislados de FastAPI sin lógica de cobro duplicada; dependen de la inyección de dependencias del Core Gateway.
- **Interfaz Agéntica (`/src/mcp_server.py`):** Todo endpoint monetizado debe exponerse simultáneamente como una `tool` con esquema JSON estricto en el servidor MCP y documentarse en `/llms.txt`.

## 3. Estándares Técnicos Obligatorios
- **Python 3.11+ / FastAPI / Pydantic v2:** Tipado estricto en todos los modelos de Request y Response. Prohibido devolver diccionarios `dict` sin modelo Pydantic.
- **Asincronía:** Todas las llamadas externas (RPC blockchain, GoPlus, Gemini API, DolarApi, pasarelas) deben usar `httpx.AsyncClient` con `timeout` explícito (máx. 5.0s).
- **Resiliencia Financiera:** Si una fuente externa falla o hace timeout, el endpoint debe devolver HTTP `503 Service Unavailable` **sin descontar créditos ni validar el cobro**.
- **Idioma de la capa pública:** Todo lo que lee un cliente externo (mensajes de error, descripciones MCP, OpenAPI, `llms.txt`, emails al comprador, nombres de campo) va en inglés. El español y el chino solo aparecen como datos de salida de los módulos que los generan a propósito. Ver `specs/06-public-language.spec.md`.
- **Seguridad:** Prohibido hardcodear API keys, llaves privadas o secretos. Todo se lee mediante `pydantic-settings` desde `.env`.

## 4. Criterio de Finalización (Definition of Done)
Ninguna tarea se considera terminada hasta que `pytest -v` pase al 100% en la terminal integrada sin warnings críticos.

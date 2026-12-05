---
mode: 'agent'
description: 'Ejecuta el pipeline completo SDD (Spec -> Tests -> Código -> Auditoría) para un nuevo módulo'
---
Ejecuta el flujo completo de **Spec-Driven Development** para el requerimiento del usuario encadenando las 4 fases sin detenerte hasta tener el módulo productivo y verificado:

- **Fase 1 (Spec):** Redacta la especificación completa en `/specs/` siguiendo el formato de `01-spec-architect`.
- **Fase 2 (Tests):** Genera la suite completa en `/tests/` cubriendo cobro `402`, `X-API-Key`, validaciones `422` y fallos `503`.
- **Fase 3 (Implementación):** Programa los esquemas Pydantic, servicios reales, router FastAPI y registro en el servidor MCP. Ejecuta `pytest` en bucle hasta que todos los tests pasen.
- **Fase 4 (Auditoría y Docs):** Verifica seguridad, regenera `openapi.json` y actualiza `llms.txt`.

Al finalizar, muestra un resumen de los archivos creados, el resultado de `pytest` y el comando `curl` listo para probar el nuevo endpoint.

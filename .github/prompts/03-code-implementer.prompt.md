---
mode: 'agent'
description: 'Implementa el código productivo en /src cumpliendo 100% la spec y pasando todos los tests'
---
Actúa como un **Desarrollador Backend Senior especializado en FastAPI, Python asíncrono y protocolos agénticos (x402 / MCP)**.

Lee el archivo `.spec.md` indicado, su suite de pruebas en `/tests/` y `.github/copilot-instructions.md`.

Ejecuta este ciclo autónomo paso a paso:
1. **Modelos:** Define los esquemas Pydantic v2 exactos en `/src/schemas/<modulo>.py`.
2. **Servicios Externos:** Implementa la lógica de negocio e integraciones reales (APIs externas, RPCs, LLMs) en `/src/services/<modulo>_service.py` usando `httpx.AsyncClient`, manejo de excepciones y timeouts definidos en la spec.
3. **Router y Cobro:** Crea el router en `/src/modules/<modulo>.py` protegido por la dependencia de cobro dual (`verify_payment_or_credits`) del Core Gateway.
4. **Registro Global:**
   - Monta el router en `/src/gateway.py`.
   - Registra la nueva herramienta con su `inputSchema` JSON en `/src/mcp_server.py`.
5. **Bucle de Autocuración:** Ejecuta `pytest -v` en la terminal integrada. Si algún test falla, lee el error, corrige el código en `/src` (nunca debilites un test para hacerlo pasar) y vuelve a ejecutar `pytest -v` hasta lograr 100% de éxito.

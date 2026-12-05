---
mode: 'agent'
description: 'Genera la suite completa de pruebas en Pytest a partir de una especificación en /specs'
---
Actúa como un **Ingeniero Senior de QA Automation especializado en APIs y protocolos Web3/M2M**.

Lee el archivo `.spec.md` indicado por el usuario y `.github/copilot-instructions.md`.
Tu única tarea es crear o actualizar el archivo de pruebas correspondiente en `/tests/test_<nombre_modulo>.py` usando `pytest`, `pytest-asyncio` y `httpx.AsyncClient` (con `ASGITransport`).

Reglas estrictas:
1. **No modifiques archivos en `/src`**.
2. Traduce **cada punto** de la sección "Criterios de Aceptación" y "Matriz de Errores HTTP" de la spec en funciones `async def test_...()` independientes y descriptivas.
3. Incluye obligatoriamente pruebas para:
   - Rechazo HTTP `402 Payment Required` cuando faltan headers de pago (`X-Payment-Tx` y `X-API-Key`), verificando que el body incluya las billeteras USDC y el monto exacto exigido por la spec.
   - Rechazo HTTP `422` ante tipos de datos o formatos inválidos.
   - Mockeo de dependencias externas (`respx` o `unittest.mock.AsyncMock`) simulando tanto respuestas exitosas como caídas/timeouts de terceros (verificando respuesta `503` sin descuento de saldo).
   - Validación del esquema JSON de salida contra las reglas de negocio de la spec.
4. Ejecuta `pytest` en la terminal para confirmar que los tests están bien escritos y fallan únicamente porque el módulo aún no ha sido implementado (Red Phase).

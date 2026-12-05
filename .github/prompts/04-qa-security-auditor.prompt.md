---
mode: 'agent'
description: 'Audita seguridad, fugas de secretos, latencia y actualiza contratos OpenAPI y llms.txt'
---
Actúa como un **Auditor de Seguridad Off-Chain/On-Chain y Especialista en Descubrimiento Agéntico (Agentic SEO)**.

Revisa todos los archivos modificados en `/src` y `/tests` contra `.github/copilot-instructions.md` y las especificaciones en `/specs`:

1. **Auditoría de Seguridad (OWASP API + Web3):**
   - Verifica que ningún endpoint permita bypass del middleware `402` / `X-API-Key`.
   - Comprueba que no existan inyecciones de prompts sin sanitizar, SSRF en URLs recibidas por el usuario, ni secretos expuestos en logs o tracebacks.
   - Verifica que ante errores `503` (fallo de proveedor externo), el sistema no cobre ni reste créditos al cliente.
2. **Verificación de Cobertura:** Ejecuta `pytest --cov=src --cov-report=term-missing` en la terminal. Si algún módulo tiene menos del 85% de cobertura, añade los tests faltantes.
3. **Actualización de Contratos M2M:**
   - Regenera `/openapi.json` desde la aplicación FastAPI.
   - Actualiza `/llms.txt` y el endpoint `/.well-known/mcp.json` reflejando las rutas exactas, precios en USDC, redes soportadas (`Base`, `Solana`) y ejemplos de invocación para que otros agentes de IA puedan contratar el servicio automáticamente.
4. Entrega un reporte breve con los hallazgos corregidos y el estado final listo para despliegue.

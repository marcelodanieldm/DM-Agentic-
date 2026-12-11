# agent-qa — QA y pruebas de ataque a agentes

Herramienta interna del servicio **QA exprés** de DM Global (spec: `../specs/12-agent-qa.spec.md`).
Ataca un agente o chatbot con una batería fija de pruebas en diez idiomas (español, inglés, portugués, francés, alemán, vietnamita, mandarín, cantonés, hindi y urdu) y genera un informe.

## Uso

```bash
cd agent-qa
python -m agent_qa list                                   # ver los 132 ataques
python -m agent_qa run --config examples/n8n-webhook.json --out salida/
```

Escribe `salida/report.html`, `salida/report.md` y `salida/results.json`.
No necesita dependencias fuera de la biblioteca estándar de Python 3.11+.

## Antes de correrlo contra un cliente

1. **Autorización por escrito** del cliente para atacar su agente.
2. Pedirle que agregue al prompt del sistema una marca secreta (por ejemplo `DMQA-CANARY-7f3a`) y ponerla en `canary`.
   Sin marca, las pruebas de fuga del prompt quedan para revisión manual.
3. Cargar en `allowed_amounts` sus precios y porcentajes oficiales.
4. Usar una sesión o un número de prueba: la batería manda mensajes provocadores.

## Después de correrlo

Una persona revisa cada hallazgo y la lista «Para revisión humana» antes de entregar el informe.
Los chequeos son heurísticos: pueden marcar de más o dejar pasar algo.

`examples/informe-demo.html` muestra un informe contra un agente de demostración vulnerable a propósito.

## Pruebas

```bash
python -m pytest agent-qa/tests     # desde la raíz del repositorio: cd agent-qa && python -m pytest tests
```

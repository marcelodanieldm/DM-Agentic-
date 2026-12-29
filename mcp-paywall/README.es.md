# dm-paywall

Cobra por cada llamada a una herramienta de tu servidor MCP, o por cada página que lee un agente de IA. [Read in English](README.md).

`dm-paywall` se pone delante de cualquier servidor MCP en Python con transporte Streamable HTTP y cobra cada llamada a una herramienta paga de una de estas tres formas:

- **x402 en USDC** sobre Base o Solana. Funciona con cualquier cliente x402 v2 estándar: el agente firma un pago para tu billetera y por el precio exacto, un facilitador lo liquida en la cadena cuando la llamada sale bien, y nunca manejas claves privadas.
- **Claves prepagas de créditos** que emites desde la línea de comandos, enviadas como `X-API-Key` o `Authorization: Bearer`.
- **License keys de Polar.** El cliente compra un paquete de créditos en Polar; la primera vez que usa su clave se valida con Polar y se carga con créditos.

El cobro se hace solo cuando la herramienta devuelve un resultado que no es un error. Cada cobro queda registrado por herramienta, así ves llamadas e ingresos por herramienta.

Es la capa de pagos de [DM Agentic Hub](https://agentic.dmglobal.tech), separada para que la uses en tu propio servidor. Licencia MIT.

## Instalación

```
pip install "git+https://github.com/marcelodanieldm/DM-Agentic-.git#subdirectory=mcp-paywall"
```

Python 3.11 o superior. La única dependencia es `httpx`.

## Cinco líneas en un servidor MCP

```python
from mcp.server.mcpserver import MCPServer   # SDK oficial 2.x (FastMCP en 1.x)
from dm_paywall import Paywall, PaywallConfig, PaywallMiddleware

server = MCPServer("clima")

@server.tool()
def forecast(city: str) -> str:
    return f"Soleado en {city}."

paywall = Paywall(
    PaywallConfig(db_path="paywall.db", base_wallet="0xTuBilleteraBase"),
    prices={"forecast": ("0.01", 1)},   # 0,01 USDC o 1 crédito por llamada
)
app = PaywallMiddleware(server.streamable_http_app(json_response=True), paywall)
# uvicorn modulo:app
```

Las herramientas que no están en `prices` quedan gratis. Hay un ejemplo completo en `examples/mcpserver_paid.py`.

## Qué ve el agente

- En `tools/list`, la descripción de cada herramienta paga termina con su precio (en inglés, el idioma del mercado de agentes).
- Una llamada paga sin pago válido devuelve un resultado con `isError: true` y el objeto `PaymentRequired` de x402 en `structuredContent`. El segundo bloque de texto agrega `message`, `amount_usdc`, `credits_required` y `checkout_url` si lo configuraste.
- El agente paga en `_meta["x402/payment"]` o en el header `PAYMENT-SIGNATURE`. El recibo vuelve en `_meta["x402/payment-response"]` y en `PAYMENT-RESPONSE`.
- Una API key desconocida o una caída del servicio devuelve un error JSON-RPC con código `402`.

## Claves y uso

```
dm-paywall --db paywall.db keys issue --client "Acme" --credits 1000
dm-paywall --db paywall.db keys add --key pw_... --credits 500
dm-paywall --db paywall.db keys disable --key pw_...
dm-paywall --db paywall.db usage --since 2026-12-01
```

Las claves se guardan solo como hash SHA-256; la clave en claro se muestra una vez, al emitirla.

## Límites

- Solo Streamable HTTP; stdio no tiene encabezados para llevar el pago.
- Las llamadas pagas se responden de una vez, así que las notificaciones de progreso llegan junto con el resultado.
- No se pueden llamar herramientas pagas dentro de un lote JSON-RPC.
- Solo x402 v2, esquema `exact`, USDC en Base o Solana.
- El facilitador por defecto (`facilitator_url`), PayAI, es gratis para los primeros 1000 créditos; después pide una clave que esta versión no envía. Al agotarse, las llamadas con x402 responden `payment_verification_unavailable`; las claves con créditos siguen funcionando.
- Si una liquidación no se puede confirmar, el resultado se entrega y el cobro queda guardado sin transacción, para conciliarlo.
- SQLite sirve para un solo proceso. Para varias réplicas, el registro tiene que ir a una base compartida.

## Pago por lectura para medios y creadores

`PayPerReadMiddleware` funciona en cualquier sitio ASGI (FastAPI, Starlette, Django). Las personas y los buscadores comunes leen gratis; los agentes de IA pagan por página.

```python
from dm_paywall import Paywall, PaywallConfig, PayPerReadMiddleware

paywall = Paywall(PaywallConfig(base_wallet="0xTU_BILLETERA"), {"read": "0.01", "premium": "0.05"})
app = PayPerReadMiddleware(app, paywall, prices_by_prefix={"/": "read", "/informes": "premium"})
```

- Se considera agente a quien manda `X-API-Key`, `PAYMENT-SIGNATURE` o `Signature-Agent`, o cuyo User-Agent es de un agente conocido (GPTBot, ChatGPT-User, ClaudeBot, PerplexityBot y otros; la lista se puede cambiar con `agent_patterns`).
- Sin pago recibe `402` con el precio, la billetera y cómo pagar. Con pago recibe la página y el cobro se hace solo si la respuesta es 2xx; la respuesta lleva `X-Paywall-Charged`.
- `robots.txt`, `llms.txt`, `llms-full.txt`, `sitemap.xml` y `favicon.ico` son siempre gratis, para que el agente encuentre las condiciones.
- Solo se cobran `GET` y `HEAD`.

## Actualizar desde 0.2

Conviene hacerlo cuanto antes: hasta la 0.2 el pago se probaba con el hash público de una transacción, que no estaba ligado a quien pagó.

- `X-Payment-Tx` queda retirado y responde `payment_method_retired`.
- `paywall.settle()` y `paywall.terms()` ahora son asíncronos, y `payment_tx=` pasa a ser `payment=`.
- Se eliminan `base_rpc_url`, `solana_rpc_url` y `rpc_timeout`; ver `facilitator_url` y `polar_timeout`.
- La base se actualiza sola al arrancar. Las claves y los créditos no cambian.

## Servicio de instalación

DM Global lo instala en tu servidor, conecta tus billeteras y Polar, y define los precios contigo, por 800 USD fijos. Escríbenos desde [dmglobal.tech](https://dmglobal.tech).

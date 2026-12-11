# dm-paywall

Cobra por cada llamada a una herramienta de tu servidor MCP, o por cada página que lee un agente de IA. [Read in English](README.md).

`dm-paywall` se pone delante de cualquier servidor MCP en Python con transporte Streamable HTTP y cobra cada llamada a una herramienta paga de una de estas tres formas:

- **x402 en USDC** sobre Base o Solana. El agente paga a tu billetera y manda la transacción como `X-Payment-Tx: base:<hash>` o `solana:<firma>`. El pago se verifica en la cadena y cada comprobante sirve una sola vez.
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
- Una llamada paga sin pago válido devuelve un error JSON-RPC con código `402`. Su `data` trae las condiciones: `error`, `message`, `amount_usdc`, `credits_required`, `accepts` (red, contrato USDC, billetera, monto) y `checkout_url` si lo configuraste.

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
- Un pago mayor al precio se acepta y la diferencia no se devuelve.
- SQLite sirve para un solo proceso. Para varias réplicas, el registro tiene que ir a una base compartida.

## Pago por lectura para medios y creadores

`PayPerReadMiddleware` funciona en cualquier sitio ASGI (FastAPI, Starlette, Django). Las personas y los buscadores comunes leen gratis; los agentes de IA pagan por página.

```python
from dm_paywall import Paywall, PaywallConfig, PayPerReadMiddleware

paywall = Paywall(PaywallConfig(base_wallet="0xTU_BILLETERA"), {"read": "0.01", "premium": "0.05"})
app = PayPerReadMiddleware(app, paywall, prices_by_prefix={"/": "read", "/informes": "premium"})
```

- Se considera agente a quien manda `X-API-Key`, `X-Payment-Tx` o `Signature-Agent`, o cuyo User-Agent es de un agente conocido (GPTBot, ChatGPT-User, ClaudeBot, PerplexityBot y otros; la lista se puede cambiar con `agent_patterns`).
- Sin pago recibe `402` con el precio, la billetera y cómo pagar. Con pago recibe la página y el cobro se hace solo si la respuesta es 2xx; la respuesta lleva `X-Paywall-Charged`.
- `robots.txt`, `llms.txt`, `llms-full.txt`, `sitemap.xml` y `favicon.ico` son siempre gratis, para que el agente encuentre las condiciones.
- Solo se cobran `GET` y `HEAD`.

## Servicio de instalación

DM Global lo instala en tu servidor, conecta tus billeteras y Polar, y define los precios contigo, por 800 USD fijos. Escríbenos desde [dmglobal.tech](https://dmglobal.tech).

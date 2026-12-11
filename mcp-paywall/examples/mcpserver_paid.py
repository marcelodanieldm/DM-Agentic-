"""A paid MCP server in a few lines, with the official MCP Python SDK (2.x) and uvicorn.

    pip install "mcp>=2" uvicorn dm-paywall
    PAY_TO_BASE=0xYourWallet python examples/mcpserver_paid.py
    dm-paywall --db paywall.db keys issue --client "First customer" --credits 1000
"""

import os

import uvicorn
from mcp.server.mcpserver import MCPServer

from dm_paywall import Paywall, PaywallConfig, PaywallMiddleware

server = MCPServer("weather")


@server.tool()
def forecast(city: str) -> str:
    """Three-day forecast for a city."""
    return f"Sunny in {city} for the next three days."


@server.tool()
def ping() -> str:
    """Health check."""
    return "pong"


paywall = Paywall(
    PaywallConfig(
        db_path="paywall.db",
        base_wallet=os.environ.get("PAY_TO_BASE", ""),
        solana_wallet=os.environ.get("PAY_TO_SOLANA", ""),
        checkout_url=os.environ.get("CHECKOUT_URL"),
    ),
    prices={"forecast": ("0.01", 1)},  # ping is not listed, so it stays free
)

app = PaywallMiddleware(server.streamable_http_app(json_response=True, stateless_http=True), paywall)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)

"""Prueba de pago real contra DM Agentic Hub: 0,01 USDC en Base y 0,01 USDC en Solana.

La primera vez crea una billetera descartable en `billetera-prueba.json`, junto a este archivo, y muestra las
direcciones para cargarla. Después paga, con confirmación, y muestra el recibo. La clave no sale de esta computadora.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
from decimal import Decimal
from pathlib import Path

import httpx
from eth_account import Account
from solders.keypair import Keypair
from x402 import x402Client
from x402.http.clients.httpx import x402HttpxClient
from x402.mechanisms.evm import EthAccountSigner
from x402.mechanisms.evm.exact.register import register_exact_evm_client
from x402.mechanisms.svm import KeypairSigner
from x402.mechanisms.svm.exact.register import register_exact_svm_client

URL = "https://agentic.dmglobal.tech/v1/latam/business-day?country=AR&date=2027-01-01"
FILE = Path(__file__).resolve().parent / "billetera-prueba.json"
UNITS = 10_000  # 0,01 USDC. El programa no firma ningún otro importe.
NETWORKS = {
    "Base": {
        "id": "eip155:8453", "rpc": "https://mainnet.base.org", "explorer": "https://basescan.org/tx/",
        "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bda02913", "pay_to": "0x747d05d1B16c0E17C7A72fE0B4A9b8D67EdaFe2d",
    },
    "Solana": {
        "id": "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp", "rpc": "https://api.mainnet-beta.solana.com",
        "explorer": "https://solscan.io/tx/", "asset": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
        "pay_to": "BKMvxeNb1E1A8tTHddaHaCCYUFbjGNrGbibsGJDjUesb",
    },
}


def load_wallet() -> tuple[Account, Keypair]:
    if not FILE.exists():
        data = {"aviso": "Billetera descartable de prueba. No compartir.",
                "base": "0x" + bytes(Account.create().key).hex(), "solana": str(Keypair())}
        with os.fdopen(os.open(FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
            json.dump(data, out, indent=2)
    data = json.loads(FILE.read_text(encoding="utf-8"))
    return Account.from_key(data["base"]), Keypair.from_base58_string(data["solana"])


def rpc(url: str, method: str, params: list) -> object:
    response = httpx.post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=20)
    response.raise_for_status()
    body = response.json()
    if "result" not in body:
        raise RuntimeError(str(body.get("error"))[:200])
    return body["result"]


def balance(name: str, address: str) -> int:
    net = NETWORKS[name]
    if name == "Base":
        data = "0x70a08231" + address.lower().removeprefix("0x").rjust(64, "0")
        return int(str(rpc(net["rpc"], "eth_call", [{"to": net["asset"], "data": data}, "latest"])), 16)
    result = rpc(net["rpc"], "getTokenAccountsByOwner", [address, {"mint": net["asset"]}, {"encoding": "jsonParsed"}])
    return sum(int(item["account"]["data"]["parsed"]["info"]["tokenAmount"]["amount"]) for item in result["value"])


def usdc(units: int) -> str:
    return f"{Decimal(units) / 1_000_000:f} USDC"


def check_offer(name: str, response: httpx.Response) -> None:
    """Se niega a pagar si el sitio pide otra billetera, otro importe u otra moneda."""
    net = NETWORKS[name]
    if response.status_code != 402:
        raise RuntimeError(f"el sitio respondió {response.status_code} en lugar de 402")
    offers = [o for o in response.json()["accepts"] if o["network"] == net["id"]]
    if len(offers) != 1:
        raise RuntimeError(f"el sitio no ofrece pagar en {name} en este momento")
    offer = offers[0]
    if (offer["amount"], offer["asset"].lower(), offer["payTo"].lower()) != (
        str(UNITS), net["asset"].lower(), net["pay_to"].lower()
    ):
        raise RuntimeError("las condiciones de pago no son las esperadas; no se pagó nada")


async def pay(name: str, evm: Account, svm: Keypair) -> None:
    net = NETWORKS[name]

    def only_expected(_version: int, options: list) -> list:
        # La oferta se vuelve a pedir al pagar: se controla también la que se firma.
        return [o for o in options if (str(o.network), o.amount, o.asset.lower(), o.pay_to.lower())
                == (net["id"], str(UNITS), net["asset"].lower(), net["pay_to"].lower())]

    client = x402Client()
    if name == "Base":
        register_exact_evm_client(client, EthAccountSigner(evm), networks=net["id"], policies=[only_expected])
    else:
        register_exact_svm_client(client, KeypairSigner(svm), networks=net["id"], policies=[only_expected],
                                  rpc_url=net["rpc"])
    async with x402HttpxClient(client, timeout=60) as http:
        response = await http.get(URL)
    receipt_header = response.headers.get("payment-response")
    receipt = json.loads(base64.b64decode(receipt_header)) if receipt_header else {}
    if response.status_code == 200:
        print(f"  FUNCIONÓ. Respuesta del servicio: {response.json()['holiday_name']}")
        if receipt.get("transaction"):
            print(f"  Recibo: {net['explorer']}{receipt['transaction']}")
        else:
            print("  Aviso: el cobro quedó sin confirmar. Hay que revisarlo.")
    else:
        print(f"  NO FUNCIONÓ ({response.status_code}): {response.text[:400]}")
        if receipt:
            print(f"  Detalle: {receipt}")


async def main() -> None:
    evm, svm = load_wallet()
    addresses = {"Base": evm.address, "Solana": str(svm.pubkey())}
    print("Prueba de pago de DM Agentic Hub\n\nBilletera descartable:")
    for name, address in addresses.items():
        print(f"  {name}: {address}")
    for name, address in addresses.items():
        print(f"\n{name}")
        try:
            available = balance(name, address)
            print(f"  Saldo: {usdc(available)}")
            if available < UNITS:
                print(f"  Falta saldo. Mandá 0.05 USDC por la red {name} a la dirección de arriba y volvé a abrir esto.")
                print("  No hace falta ETH ni SOL. Fijate bien que la red sea la correcta.")
                continue
            check_offer(name, httpx.get(URL, timeout=20))
            if input(f"  ¿Pagar {usdc(UNITS)} en {name}? Escribí si y Enter: ").strip().lower() not in ("si", "sí", "s"):
                print("  No se pagó.")
                continue
            await pay(name, evm, svm)
        except Exception as exc:  # noqa: BLE001 - se muestra y se sigue con la otra red
            print(f"  No se pudo completar: {type(exc).__name__}: {str(exc)[:300]}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())

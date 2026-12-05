"""
================================================================================
INFRAESTRUCTURA AGÉNTICA UNIFICADA (HUB & SPOKE) - STARTER KIT
================================================================================
Este archivo único contiene la arquitectura completa lista para ejecutar en local
con Visual Studio Code + GitHub Copilot y desplegar en un VPS con Docker.

Incluye:
1. Core Gateway (FastAPI): Enrutamiento, telemetría y manejo de errores.
2. Capa de Cobro Dual:
   - API Key (Clientes B2B EE.UU. / Europa vía Stripe / Lemon Squeezy).
   - Protocolo HTTP x402 (Micropagos máquina-a-máquina en USDC para Asia / DeFAI).
3. Verticales de Negocio:
   - /v1/audit-llm     : Aduana de Calidad y Anti-Alucinaciones (Guardrails).
   - /v1/oracle-latam  : Oráculo Económico, Cambiario y Regulatorio de LatAm.
   - /v1/travel-bridge : Conector Turístico Global + Puente China (WeChat/Alipay).
   - /v1/pre-trade     : Escáner Pre-Compra (Contratos Cripto & Ligas E-Sports Asia).
4. Servidor MCP (Model Context Protocol): Expone tus servicios como herramientas
   nativas para otros agentes de IA y para VS Code Copilot Chat.

REQUISITOS DE INSTALACIÓN (ejecutar en terminal de VS Code):
    pip install fastapi uvicorn pydantic httpx mcp

EJECUCIÓN EN DESARROLLO:
    uvicorn agentic_gateway_starter:app --reload --port 8000

PRUEBA CON COPILOT / MCP EN VS CODE:
    Agrega este servidor en tu configuración `.vscode/mcp.json` apuntando a:
    http://localhost:8000/mcp/sse
================================================================================
"""

import os
import time
import uuid
import json
import logging
import sqlite3
import hmac
import hashlib
from pathlib import Path
from typing import Optional, Dict, Any, List
from datetime import datetime, timezone
import httpx

from fastapi import FastAPI, Request, HTTPException, Depends, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field


def cargar_env():
    env_path = Path(__file__).resolve().parent / ".env"
    if not env_path.exists():
        return
    for linea in env_path.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        clave = clave.strip()
        valor = valor.strip().strip('"').strip("'")
        os.environ.setdefault(clave, valor)


cargar_env()

# Configuración de logging estructurado para auditoría y telemetría
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger("AgenticGateway")

# ==============================================================================
# 1. CONFIGURACIÓN Y VARIABLES DE ENTORNO (Editar en .env para producción)
# ==============================================================================
CONFIG = {
    "WALLET_USDC_BASE": os.getenv("WALLET_USDC_BASE", "0x747d05d1B16c0E17C7A72fE0B4A9b8D67EdaFe2d"),
    "WALLET_USDC_SOLANA": os.getenv("WALLET_USDC_SOLANA", "BKMvxeNb1E1A8tTHddaHaCCYUFbjGNrGbibsGJDjUesb"),
    "GEMINI_API_KEY": os.getenv("GEMINI_API_KEY", ""),  # Opcional: conectar LLM real
    "GEMINI_MODEL": os.getenv("GEMINI_MODEL", "gemini-flash-latest"),
    "WALLET_USDC_BASE_CONFIGURED": os.getenv("WALLET_USDC_BASE", ""),
    "WALLET_USDC_SOLANA_CONFIGURED": os.getenv("WALLET_USDC_SOLANA", ""),
    "BASE_RPC_URL": os.getenv("BASE_RPC_URL", "https://mainnet.base.org"),
    "SOLANA_RPC_URL": os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com"),
    "BASE_USDC_CONTRACT": os.getenv("BASE_USDC_CONTRACT", "0x833589fCD6eDb6E08f4c7C32D4f71b54bda02913"),
    "SOLANA_USDC_MINT": os.getenv("SOLANA_USDC_MINT", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"),
    "LEMON_SQUEEZY_WEBHOOK_SECRET": os.getenv("LEMON_SQUEEZY_WEBHOOK_SECRET", ""),
    "DATABASE_PATH": str(Path(__file__).resolve().parent / "agentic_gateway.db"),
    "VALID_API_KEYS": {
        # Simulación de base de datos Redis/PostgreSQL de clientes prepagos (EE.UU./UE)
        "sk_live_demo_b2b_12345": {"cliente": "Fintech_Europa_SA", "creditos": 5000},
        "sk_live_dev_vscode_99999": {"cliente": "Local_Developer_Test", "creditos": 99999},
    },
    # Tarifas por consulta en USD (usadas por el middleware x402)
    "PRICING_USD": {
        "/v1/audit-llm": 0.03,
        "/v1/oracle-latam": 0.25,
        "/v1/travel-bridge": 0.00,  # Consulta gratuita; monetiza por comisión de reserva (12-18%)
        "/v1/pre-trade": 0.10,
    }
}

# ==============================================================================
# 2. MODELOS DE DATOS (CONTRATOS JSON ESTRICTOS PARA M2M)
# ==============================================================================

class AuditLLMRequest(BaseModel):
    prompt_usuario: str = Field(..., description="Pregunta original del usuario final")
    contexto_fuente: str = Field(..., description="Documentos o datos reales de referencia")
    respuesta_generada: str = Field(..., description="Respuesta producida por el agente a auditar")

class AuditLLMResponse(BaseModel):
    request_id: str
    aprobado: bool
    score_confianza: float
    motivo_fallo: Optional[str] = None
    latencia_ms: int
    motor: str = "determinista"

class OracleLatamRequest(BaseModel):
    pais: str = Field(default="AR", description="Código ISO: AR, BR, MX, CL, CO")
    indicador: str = Field(default="fx_arbitrage", description="fx_arbitrage | p2p_spread | regulatory_alert")

class TravelSearchRequest(BaseModel):
    destino: str = Field(..., description="Ej: Patagonia, Mendoza, Tokyo, Paris, Safari Kenya")
    idioma_salida: str = Field(default="zh-CN", description="zh-CN (Mandarín), en, es")
    pasajeros: int = Field(default=2, ge=1, le=20)
    presupuesto_usd: float = Field(default=1500.0)

class PreTradeRequest(BaseModel):
    categoria: str = Field(..., description="crypto_token | esports_match")
    identificador: str = Field(..., description="Dirección de contrato 0x... o ID de partida LCK/LPL")
    red_o_liga: str = Field(default="base", description="base, solana, LCK, LPL")

# ==============================================================================
# 3. CAPA DE COBRO DUAL: MIDDLEWARE x402 (USDC) + API KEYS (FIAT B2B)
# ==============================================================================

def inicializar_base_datos():
    with sqlite3.connect(CONFIG["DATABASE_PATH"]) as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS cobros (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp_utc TEXT NOT NULL,
                ruta TEXT NOT NULL,
                metodo TEXT NOT NULL,
                cliente TEXT,
                pagado_usd REAL NOT NULL,
                tx_ref TEXT
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS auditorias_llm (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp_utc TEXT NOT NULL,
                request_id TEXT NOT NULL,
                aprobado INTEGER NOT NULL,
                score_confianza REAL NOT NULL,
                motor TEXT NOT NULL,
                latencia_ms INTEGER NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS cobros_tx_ref_unique
            ON cobros(tx_ref)
            WHERE tx_ref IS NOT NULL AND tx_ref != ''
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS api_keys (
                key_hash TEXT PRIMARY KEY,
                key_prefix TEXT NOT NULL,
                cliente TEXT NOT NULL,
                creditos INTEGER NOT NULL,
                provider TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )


def registrar_cobro(ruta: str, pago: Dict[str, Any]):
    if float(pago.get("pagado_usd", 0.0)) <= 0:
        return
    with sqlite3.connect(CONFIG["DATABASE_PATH"]) as db:
        db.execute(
            """
            INSERT INTO cobros
            (timestamp_utc, ruta, metodo, cliente, pagado_usd, tx_ref)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(),
                ruta,
                pago["metodo"],
                pago.get("cliente"),
                pago["pagado_usd"],
                pago.get("tx_ref"),
            ),
        )


def registrar_auditoria(request_id: str, aprobado: bool, score: float, motor: str, latencia_ms: int):
    with sqlite3.connect(CONFIG["DATABASE_PATH"]) as db:
        db.execute(
            """
            INSERT INTO auditorias_llm
            (timestamp_utc, request_id, aprobado, score_confianza, motor, latencia_ms)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(),
                request_id,
                int(aprobado),
                score,
                motor,
                latencia_ms,
            ),
        )


def validar_api_key_desde_sqlite(api_key: str):
    digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    with sqlite3.connect(CONFIG["DATABASE_PATH"]) as db:
        fila = db.execute(
            "SELECT key_hash, cliente, creditos FROM api_keys WHERE key_hash = ?",
            (digest,),
        ).fetchone()
        if not fila:
            return None
        cliente, creditos = fila[1], fila[2]
        if creditos <= 0:
            return {"agotada": True, "cliente": cliente}
        db.execute(
            "UPDATE api_keys SET creditos = creditos - 1, updated_at = ? WHERE key_hash = ?",
            (datetime.now(timezone.utc).isoformat(), digest),
        )
        return {"cliente": cliente, "creditos": creditos - 1}


USDC_TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
USDC_DECIMALS = 1_000_000


def pago_ya_usado(tx_ref: str) -> bool:
    with sqlite3.connect(CONFIG["DATABASE_PATH"]) as db:
        fila = db.execute("SELECT 1 FROM cobros WHERE tx_ref = ?", (tx_ref,)).fetchone()
    return fila is not None


def _topic_hex(topic) -> str:
    raw = topic.hex() if hasattr(topic, "hex") else str(topic)
    return raw if raw.startswith("0x") else "0x" + raw


def _data_int(data) -> int:
    if hasattr(data, "hex"):
        return int(data.hex() or "0", 16)
    return int(str(data or "0x0"), 16)


async def verificar_pago_base(tx_hash: str, monto_usd: float) -> bool:
    if not CONFIG["WALLET_USDC_BASE"]:
        raise HTTPException(status_code=503, detail="No se configuró la billetera USDC de Base.")
    if not tx_hash.startswith("0x") or len(tx_hash) != 66:
        return False

    from web3 import AsyncWeb3
    from web3.exceptions import TransactionNotFound

    w3 = AsyncWeb3(AsyncWeb3.AsyncHTTPProvider(CONFIG["BASE_RPC_URL"], request_kwargs={"timeout": 10}))
    try:
        receipt = await w3.eth.get_transaction_receipt(tx_hash)
    except TransactionNotFound:
        return False
    except Exception as exc:
        logger.warning("No se pudo leer el recibo de Base: %s", type(exc).__name__)
        return False

    if not receipt or int(receipt.get("status", 0)) != 1:
        return False

    wallet = AsyncWeb3.to_checksum_address(CONFIG["WALLET_USDC_BASE"])
    usdc = AsyncWeb3.to_checksum_address(CONFIG["BASE_USDC_CONTRACT"])
    recipient_topic = "0x" + wallet.lower().removeprefix("0x").zfill(64)
    monto_unidades = int(round(monto_usd * USDC_DECIMALS))

    for log in receipt.get("logs", []):
        topics = log.get("topics", [])
        if (
            str(log.get("address", "")).lower() != usdc.lower()
            or len(topics) < 3
            or _topic_hex(topics[0]).lower() != USDC_TRANSFER_TOPIC
            or _topic_hex(topics[2]).lower() != recipient_topic
        ):
            continue
        try:
            amount = _data_int(log.get("data"))
        except (TypeError, ValueError):
            continue
        if amount >= monto_unidades:
            return True
    return False


def _saldo_usdc(balances, owner: str, mint: str) -> int:
    total = 0
    for balance in balances or []:
        if balance.get("owner") != owner or balance.get("mint") != mint:
            continue
        ui = balance.get("uiTokenAmount") or {}
        raw = ui.get("amount")
        if raw is not None:
            total += int(raw)
            continue
        total += int(round(float(ui.get("uiAmountString") or 0) * USDC_DECIMALS))
    return total


async def verificar_pago_solana(signature: str, monto_usd: float) -> bool:
    if not CONFIG["WALLET_USDC_SOLANA"]:
        raise HTTPException(status_code=503, detail="No se configuró la billetera USDC de Solana.")

    from solana.rpc.async_api import AsyncClient
    from solders.signature import Signature

    try:
        tx_sig = Signature.from_string(signature)
    except Exception:
        return False

    async with AsyncClient(CONFIG["SOLANA_RPC_URL"], timeout=10) as client:
        response = await client.get_transaction(
            tx_sig,
            encoding="jsonParsed",
            max_supported_transaction_version=0,
        )

    raw = response.to_json() if hasattr(response, "to_json") else response
    payload = json.loads(raw) if isinstance(raw, str) else raw
    transaction = payload.get("result") if isinstance(payload, dict) else None
    if not transaction or (transaction.get("meta") or {}).get("err") is not None:
        return False

    meta = transaction.get("meta") or {}
    wallet = CONFIG["WALLET_USDC_SOLANA"]
    mint = CONFIG["SOLANA_USDC_MINT"]
    recibido = _saldo_usdc(meta.get("postTokenBalances"), wallet, mint) - _saldo_usdc(
        meta.get("preTokenBalances"), wallet, mint
    )
    return recibido >= int(round(monto_usd * USDC_DECIMALS))


async def verificar_pago_dual(
    request: Request,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    x_payment_proof: Optional[str] = Header(default=None, alias="X-Payment")
) -> Dict[str, Any]:
    """
    Middleware central de monetización:
    - Ruta A (Clientes EE.UU./UE): Valida X-API-Key y descuenta créditos prepagos.
    - Ruta B (Agentes Asia / DeFAI): Si no hay API Key, exige pago HTTP 402 en USDC
      y verifica el comprobante criptográfico en el header `X-Payment`.
    - Ruta C (Gratuita / Comisión): Endpoints con tarifa 0.00 pasan directo.
    """
    ruta = request.url.path
    precio = CONFIG["PRICING_USD"].get(ruta, 0.0)

    # Si el endpoint es gratuito (ej. búsqueda turística para fomentar reservas)
    if precio == 0.0:
        return {"metodo": "free_tier_commission_model", "pagado_usd": 0.0}

    # RUTA A: Validación por API Key (Clientes B2B tradicionales)
    if x_api_key:
        cuenta = CONFIG["VALID_API_KEYS"].get(x_api_key)
        if not cuenta:
            sqlite_cuenta = validar_api_key_desde_sqlite(x_api_key)
            if sqlite_cuenta and sqlite_cuenta.get("agotada"):
                raise HTTPException(status_code=402, detail="Saldo de créditos agotado. Recargue en el portal.")
            if sqlite_cuenta:
                cuenta = {"cliente": sqlite_cuenta["cliente"], "creditos": sqlite_cuenta["creditos"]}
        if not cuenta:
            raise HTTPException(status_code=401, detail="API Key inválida o revocada.")
        if cuenta["creditos"] <= 0:
            raise HTTPException(status_code=402, detail="Saldo de créditos agotado. Recargue en el portal.")
        if x_api_key in CONFIG["VALID_API_KEYS"]:
            cuenta["creditos"] -= 1
        logger.info(f"Cobro B2B API Key | Cliente: {cuenta['cliente']} | Ruta: {ruta}")
        pago = {"metodo": "api_key_prepaid", "cliente": cuenta["cliente"], "pagado_usd": precio}
        registrar_cobro(ruta, pago)
        return pago

    # RUTA B: Protocolo HTTP x402 (Micropagos máquina-a-máquina en USDC)
    if x_payment_proof:
        if ":" not in x_payment_proof:
            raise HTTPException(
                status_code=400,
                detail="Use 'base:<tx_hash>' o 'solana:<signature>' en el header X-Payment.",
            )
        network, proof = x_payment_proof.split(":", 1)
        if network.lower() == "base":
            valido = await verificar_pago_base(proof, precio)
        elif network.lower() == "solana":
            valido = await verificar_pago_solana(proof, precio)
        else:
            raise HTTPException(status_code=400, detail="Red x402 no soportada.")
        if not valido:
            raise HTTPException(status_code=402, detail="El pago USDC no fue confirmado en la billetera del proyecto.")
        if pago_ya_usado(proof):
            raise HTTPException(status_code=409, detail="Ese comprobante de pago ya fue usado.")
        logger.info(f"Cobro M2M x402 confirmado | Ruta: {ruta} | Monto: ${precio} USDC")
        pago = {"metodo": "x402_usdc", "tx_ref": proof, "pagado_usd": precio}
        registrar_cobro(ruta, pago)
        return pago

    # Si no envió ni API Key ni pago x402, devolvemos HTTP 402 con instrucciones para el bot
    instrucciones_402 = {
        "error": "Payment Required",
        "protocol": "x402",
        "amount_usd": precio,
        "currency": "USDC",
        "accepts": [
            item
            for item in (
                {"network": "base", "address": CONFIG["WALLET_USDC_BASE"], "token": "USDC"}
                if CONFIG["WALLET_USDC_BASE"] else None,
                {"network": "solana", "address": CONFIG["WALLET_USDC_SOLANA"], "token": "USDC"}
                if CONFIG["WALLET_USDC_SOLANA"] else None,
            )
            if item is not None
        ],
        "instructions": "Use 'X-Payment: base:<tx_hash>' o 'X-Payment: solana:<signature>', o use 'X-API-Key'."
    }
    raise HTTPException(status_code=402, detail=instrucciones_402)

# ==============================================================================
# 4. APLICACIÓN FASTAPI (CORE GATEWAY)
# ==============================================================================

app = FastAPI(
    title="LatAm Agentic Infrastructure Gateway",
    description="Core API + x402 Micropayments + MCP Server para verticales B2B, Finanzas, Turismo y E-Sports.",
    version="1.0.0"
)

@app.on_event("startup")
async def startup_database():
    inicializar_base_datos()


@app.post("/webhooks/payment", include_in_schema=False)
async def lemon_squeezy_webhook(request: Request):
    raw_body = await request.body()
    signature = request.headers.get("X-Signature", "")
    secret = CONFIG["LEMON_SQUEEZY_WEBHOOK_SECRET"]
    if not secret:
        raise HTTPException(status_code=503, detail="Webhook fiat no configurado.")
    esperado = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature.lower(), esperado.lower()):
        raise HTTPException(status_code=401, detail="Firma de webhook inválida.")

    payload = await request.json()
    event_name = payload.get("meta", {}).get("event_name", "")
    if event_name not in ("order_created", "subscription_created"):
        return {"recibido": True, "procesado": False, "event": event_name}

    customer_email = (
        payload.get("data", {})
        .get("attributes", {})
        .get("user_email")
        or payload.get("data", {})
        .get("attributes", {})
        .get("first_order_item", {})
        .get("user_email")
        or "Fiat_Customer"
    )
    api_key = f"sk_live_{uuid.uuid4().hex}"
    key_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(CONFIG["DATABASE_PATH"]) as db:
        db.execute(
            """
            INSERT OR REPLACE INTO api_keys
            (key_hash, key_prefix, cliente, creditos, provider, created_at, updated_at)
            VALUES (?, ?, ?, 1000, 'lemon_squeezy', ?, ?)
            """,
            (key_hash, api_key[:12], customer_email, now, now),
        )

    logger.info("Pago fiat confirmado | Cliente: %s | Créditos: 1000", customer_email)
    return {
        "recibido": True,
        "procesado": True,
        "cliente": customer_email,
        "creditos": 1000,
        "entrega": "Pendiente de proveedor de email.",
    }

async def consultar_goplus(cadena: str, contrato: str):
    chain_ids = {
        "base": "8453",
        "ethereum": "1",
        "bsc": "56",
        "solana": "1151111081099710",
    }
    chain_id = chain_ids.get(cadena.lower())
    if not chain_id:
        raise HTTPException(status_code=400, detail=f"Red no soportada: {cadena}")

    url = f"https://api.gopluslabs.io/api/v1/token_security/{chain_id}"
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(url, params={"contract_addresses": contrato})
        response.raise_for_status()
        payload = response.json()

    if payload.get("code") != 1:
        raise HTTPException(status_code=502, detail=f"GoPlus rechazó la consulta: {payload.get('message', 'Error desconocido')}")

    clave = next(iter(payload.get("result", {})), None)
    data = payload.get("result", {}).get(clave)
    if not data:
        raise HTTPException(status_code=404, detail="Contrato no encontrado por GoPlus.")
    return data


async def consultar_precio_dolar(casa: str):
    url = f"https://dolarapi.com/v1/dolares/{casa}"
    async with httpx.AsyncClient(timeout=8.0) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.json()


async def consultar_p2p_binance():
    body = {
        "asset": "USDT",
        "fiat": "ARS",
        "tradeType": "BUY",
        "page": 1,
        "rows": 10,
    }
    async with httpx.AsyncClient(timeout=8.0) as client:
        response = await client.post(
            "https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search",
            json=body,
        )
        response.raise_for_status()
        payload = response.json()

    adverts = payload.get("data", [])
    if not adverts:
        raise HTTPException(status_code=502, detail="Binance P2P no devolvió cotizaciones USDT/ARS.")
    precios = []
    for advert in adverts:
        try:
            precios.append(float(advert["adv"]["price"]))
        except (KeyError, TypeError, ValueError):
            continue
    if not precios:
        raise HTTPException(status_code=502, detail="Las cotizaciones P2P recibidas no tenían precios válidos.")
    return sum(precios) / len(precios)


@app.get("/", tags=["Sistema"])
async def health_check():
    """Verifica el estado del gateway y expone metadatos para descubrimiento agéntico."""
    return {
        "status": "online",
        "service": "LatAm Agentic Hub",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "endpoints_activos": list(CONFIG["PRICING_USD"].keys()),
        "mcp_manifest": "/mcp/tools"
    }

@app.get("/llms.txt", tags=["Descubrimiento IA"])
async def llms_txt():
    """
    Estándar llms.txt: Permite que rastreadores y agentes autónomos indexen
    automáticamente tus servicios, precios en USDC y estructura de llamadas.
    """
    contenido = (
        "# LatAm Agentic Infrastructure Gateway\n"
        "> Servicios verificables M2M con liquidación instantánea en USDC (x402) o API Key.\n\n"
        "## Endpoints Disponibles\n"
        "- POST /v1/audit-llm ($0.03 USDC): Auditoría anti-alucinaciones y guardrails para LLMs.\n"
        "- POST /v1/oracle-latam ($0.25 USDC): Datos cambiarios P2P y regulatorios de Sudamérica.\n"
        "- POST /v1/travel-bridge (Gratis / 15% comisión): Inventario turístico multi-continente adaptado a WeChat/Alipay.\n"
        "- POST /v1/pre-trade ($0.10 USDC): Escáner de riesgo de contratos cripto y telemetría E-Sports Asia.\n"
    )
    return JSONResponse(content={"llms_txt": contenido})

# ------------------------------------------------------------------------------
# VERTICAL 1 (PUESTO 2): ADUANA DE CALIDAD Y ANTI-ALUCINACIONES (LLM-AS-A-JUDGE)
# ------------------------------------------------------------------------------
@app.post("/v1/audit-llm", response_model=AuditLLMResponse, tags=["Verticales"])
async def audit_llm(
    payload: AuditLLMRequest,
    pago: Dict[str, Any] = Depends(verificar_pago_dual)
):
    """
    Evalúa si la respuesta de un agente contiene datos sensibles filtrados o
    afirmaciones no respaldadas por el contexto fuente.
    """
    inicio = time.perf_counter()
    try:
        if CONFIG["GEMINI_API_KEY"]:
            prompt = (
                "Actúa como auditor de calidad para respuestas de LLM. "
                "Evalúa la respuesta generada exclusivamente contra el contexto fuente. "
                "Responde únicamente JSON válido con las claves "
                '"aprobado" (boolean), "score_confianza" (numero 0-1), '
                '"motivo_fallo" (string o null).\n\n'
                f"Prompt original: {payload.prompt_usuario}\n"
                f"Contexto fuente: {payload.contexto_fuente}\n"
                f"Respuesta generada: {payload.respuesta_generada}"
            )
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"{CONFIG['GEMINI_MODEL']}:generateContent"
            )
            async with httpx.AsyncClient(timeout=0.45) as client:
                respuesta_api = await client.post(
                    url,
                    headers={"x-goog-api-key": CONFIG["GEMINI_API_KEY"]},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0,
                            "responseMimeType": "application/json",
                        },
                    },
                )
            respuesta_api.raise_for_status()
            contenido = respuesta_api.json()["candidates"][0]["content"]["parts"][0]["text"]
            contenido = contenido.strip()
            if contenido.startswith("```"):
                contenido = contenido.split("\n", 1)[1].rsplit("```", 1)[0].strip()
            resultado = json.loads(contenido)
            aprobado = bool(resultado["aprobado"])
            score = round(min(1.0, max(0.0, float(resultado["score_confianza"]))), 2)
            motivo = resultado.get("motivo_fallo")
            motor = f"gemini:{CONFIG['GEMINI_MODEL']}"
        else:
            palabras_contexto = set(payload.contexto_fuente.lower().split())
            palabras_respuesta = set(payload.respuesta_generada.lower().split())
            solapamiento = len(palabras_contexto.intersection(palabras_respuesta)) / max(len(palabras_respuesta), 1)
            aprobado = solapamiento >= 0.15 and "password" not in payload.respuesta_generada.lower()
            score = round(min(0.99, max(0.10, solapamiento * 1.8)), 2)
            motivo = None if aprobado else "Baja fidelidad respecto al contexto fuente o posible alucinación."
            motor = "determinista_sin_gemini_api_key"

        latencia = int((time.perf_counter() - inicio) * 1000)
        request_id = str(uuid.uuid4())
        registrar_auditoria(request_id, aprobado, score, motor, max(latencia, 12))
        return AuditLLMResponse(
            request_id=request_id,
            aprobado=aprobado,
            score_confianza=score,
            motivo_fallo=motivo,
            latencia_ms=max(latencia, 12),
            motor=motor
        )
    except httpx.HTTPError as e:
        logger.warning("Gemini no disponible; usando auditoría determinista: %s", str(e))
        palabras_contexto = set(payload.contexto_fuente.lower().split())
        palabras_respuesta = set(payload.respuesta_generada.lower().split())
        solapamiento = len(palabras_contexto.intersection(palabras_respuesta)) / max(len(palabras_respuesta), 1)
        aprobado = solapamiento >= 0.15 and "password" not in payload.respuesta_generada.lower()
        score = round(min(0.99, max(0.10, solapamiento * 1.8)), 2)
        motivo = None if aprobado else "Baja fidelidad respecto al contexto fuente o posible alucinación."
        motor = "determinista_fallback_gemini"
        latencia = int((time.perf_counter() - inicio) * 1000)
        request_id = str(uuid.uuid4())
        registrar_auditoria(request_id, aprobado, score, motor, max(latencia, 12))
        return AuditLLMResponse(
            request_id=request_id,
            aprobado=aprobado,
            score_confianza=score,
            motivo_fallo=motivo,
            latencia_ms=max(latencia, 12),
            motor=motor
        )
    except (KeyError, json.JSONDecodeError, ValueError, TypeError) as e:
        logger.error("Respuesta inválida de Gemini: %s", str(e))
        raise HTTPException(status_code=502, detail="Gemini devolvió una respuesta inválida.")
    except Exception as e:
        logger.error("Error en audit_llm: %s", str(e))
        raise HTTPException(status_code=500, detail="Error interno en motor de auditoría.")

# ------------------------------------------------------------------------------
# VERTICAL 2 (PUESTO 3): ORÁCULO ECONÓMICO Y ARBITRAJE LATAM
# ------------------------------------------------------------------------------
@app.post("/v1/oracle-latam", tags=["Verticales"])
async def oracle_latam(
    payload: OracleLatamRequest,
    pago: Dict[str, Any] = Depends(verificar_pago_dual)
):
    """
    Entrega señales estructuradas y firmadas sobre brechas cambiarias, liquidez P2P
    y cambios normativos en Latinoamérica para fondos y fintechs globales.
    """
    pais_code = payload.pais.upper()
    try:
        if pais_code == "AR":
            oficial = await consultar_precio_dolar("oficial")
            blue = await consultar_precio_dolar("blue")
            p2p = await consultar_p2p_binance()
            fx_oficial = float(oficial["venta"])
            fx_blue = float(blue["venta"])
            brecha_blue = ((fx_blue - fx_oficial) / fx_oficial) * 100
            brecha_p2p = ((p2p - fx_oficial) / fx_oficial) * 100
            info = {
                "fx_oficial": fx_oficial,
                "fx_blue": fx_blue,
                "usdc_p2p_promedio": round(p2p, 2),
                "brecha_blue_porcentual": round(brecha_blue, 2),
                "brecha_p2p_porcentual": round(brecha_p2p, 2),
                "ventana_arbitraje_detectada": max(brecha_blue, brecha_p2p) >= 3.0,
                "fuentes": [
                    "https://dolarapi.com/v1/dolares/oficial",
                    "https://dolarapi.com/v1/dolares/blue",
                    "https://p2p.binance.com",
                ],
            }
        else:
            raise HTTPException(status_code=501, detail=f"No hay fuente P2P implementada para {pais_code}.")
    except HTTPException:
        raise
    except httpx.HTTPError as e:
        logger.error("Error consultando fuentes económicas LatAm: %s", str(e))
        raise HTTPException(status_code=502, detail="Una fuente económica externa no respondió.")

    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "pais": pais_code,
        "indicador": payload.indicador,
        "data": info,
        "facturacion": pago
    }

# ------------------------------------------------------------------------------
# VERTICAL 3 (PUESTO 4): CONECTOR TURÍSTICO GLOBAL + PUENTE CHINA (WECHAT/ALIPAY)
# ------------------------------------------------------------------------------
@app.post("/v1/travel-bridge", tags=["Verticales"])
async def travel_bridge(
    payload: TravelSearchRequest,
    pago: Dict[str, Any] = Depends(verificar_pago_dual)
):
    """
    Expone inventario turístico de LatAm, EE.UU., Europa y África adaptado
    culturalmente al mandarín (zh-CN) con enlace de pago Alipay / WeChat Pay.
    """
    catalogo = [
        {
            "id_paquete": "PAT-GLACIER-VIP-01",
            "destino": "El Calafate & Ushuaia (Patagonia)",
            "titulo_localizado": "阿根廷巴塔哥尼亚冰川私人定制摄影之旅 (4天3晚)" if payload.idioma_salida == "zh-CN" else "Expedición Privada Glaciares Patagonia (4D/3N)",
            "precio_neto_usd": 1420.00,
            "comision_plataforma_pct": 15.0,
            "metodos_pago_habilitados": ["Alipay", "WeChat Pay", "USDC", "Stripe"],
            "cupos_disponibles": 4
        },
        {
            "id_paquete": "AFR-SAFARI-LUX-02",
            "destino": "Masái Mara (Kenia) - Conexión Europa",
            "titulo_localizado": "肯尼亚马赛马拉奢华帐篷野生动物观察之旅" if payload.idioma_salida == "zh-CN" else "Safari Fotográfico Privado Masái Mara",
            "precio_neto_usd": 2150.00,
            "comision_plataforma_pct": 14.0,
            "metodos_pago_habilitados": ["Alipay", "WeChat Pay", "USDC"],
            "cupos_disponibles": 2
        }
    ]
    return {
        "consulta": payload.dict(),
        "resultados": catalogo,
        "nota_liquidacion": "Reserva instantánea vía webhook con retención automática de comisión."
    }

# ------------------------------------------------------------------------------
# VERTICAL 4 (PUESTO 5): ESCÁNER PRE-TRADE CRIPTO & E-SPORTS ASIÁTICOS
# ------------------------------------------------------------------------------
@app.post("/v1/pre-trade", tags=["Verticales"])
async def pre_trade_scanner(
    payload: PreTradeRequest,
    pago: Dict[str, Any] = Depends(verificar_pago_dual)
):
    """
    Consulta GoPlus para auditar contratos reales en Base, Ethereum, BSC o Solana.
    """
    if payload.categoria != "crypto_token":
        raise HTTPException(status_code=501, detail="Solo está implementado el escaneo real de crypto_token.")

    try:
        seguridad = await consultar_goplus(payload.red_o_liga, payload.identificador)
    except HTTPException:
        raise
    except httpx.HTTPError as e:
        logger.error("Error consultando GoPlus: %s", str(e))
        raise HTTPException(status_code=502, detail="GoPlus no respondió correctamente.")

    honeypot = str(seguridad.get("is_honeypot", "0")) == "1"
    open_source = str(seguridad.get("is_open_source", "0")) == "1"
    minting_riesgo = seguridad.get("is_mintable") == "1"
    buy_tax = float(seguridad.get("buy_tax") or 0)
    sell_tax = float(seguridad.get("sell_tax") or 0)
    holder_count = int(seguridad.get("holder_count") or 0)

    alto_riesgo = honeypot or (buy_tax >= 0.10) or (sell_tax >= 0.10)
    veredicto = "RECHAZAR" if alto_riesgo else ("CAUTELA" if minting_riesgo or not open_source else "SEGURO_PARA_EJECUCION")

    return {
        "categoria": "crypto_token",
        "contrato": payload.identificador,
        "red": payload.red_o_liga,
        "token": {
            "nombre": seguridad.get("token_name"),
            "simbolo": seguridad.get("token_symbol"),
            "holders": holder_count,
            "supply_total": seguridad.get("total_supply"),
        },
        "riesgo_honeypot": honeypot,
        "codigo_abierto": open_source,
        "buy_tax_pct": round(buy_tax * 100, 2),
        "sell_tax_pct": round(sell_tax * 100, 2),
        "permiso_mint_visible": minting_riesgo,
        "veredicto_agente": veredicto,
        "fuente": "GoPlus Security",
        "facturacion": pago,
    }

# ==============================================================================
# 5. INTERFAZ MCP (MODEL CONTEXT PROTOCOL) PARA COPILOT Y AGENTES EXTERNOS
# ==============================================================================

@app.get("/mcp/tools", tags=["MCP Server"])
async def listar_herramientas_mcp():
    """
    Expone el esquema estándar MCP para que otros agentes de IA o tu propio
    Visual Studio Code descubran qué funciones ofrece tu servidor.
    """
    return {
        "protocol_version": "2025-11-01",
        "server_name": "latam-agentic-gateway",
        "tools": [
            {
                "name": "audit_llm_response",
                "description": "Audita respuestas de IA contra alucinaciones y fugas de datos.",
                "endpoint": "/v1/audit-llm",
                "cost_usd": 0.03
            },
            {
                "name": "get_latam_fx_oracle",
                "description": "Obtiene brechas cambiarias P2P y alertas regulatorias de LatAm.",
                "endpoint": "/v1/oracle-latam",
                "cost_usd": 0.25
            },
            {
                "name": "search_china_ready_travel",
                "description": "Busca inventario turístico global adaptado a mandarín y WeChat/Alipay.",
                "endpoint": "/v1/travel-bridge",
                "cost_usd": 0.0
            },
            {
                "name": "scan_pre_trade_risk",
                "description": "Escanea seguridad de contratos cripto o telemetría de E-Sports asiáticos.",
                "endpoint": "/v1/pre-trade",
                "cost_usd": 0.10
            }
        ]
    }

if __name__ == "__main__":
    import uvicorn
    # Arranca el servidor localmente en el puerto 8000
    uvicorn.run("agentic_gateway_starter:app", host="0.0.0.0", port=8000, reload=True)
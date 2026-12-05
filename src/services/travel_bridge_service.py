"""Catálogo fijo de paquetes turísticos (specs/04-travel-bridge.spec.md, 4.2)."""

from __future__ import annotations

from dataclasses import dataclass

from src.schemas.travel_bridge import Language, TravelPackage

SETTLEMENT_NOTE = "Reserva instantánea vía webhook con retención automática de comisión."


@dataclass(frozen=True)
class CatalogEntry:
    id_paquete: str
    destino: str
    titulo_zh: str
    titulo_es: str
    precio_neto_usd: float
    comision_plataforma_pct: float
    metodos_pago_habilitados: tuple[str, ...]
    cupos_disponibles: int


CATALOG: tuple[CatalogEntry, ...] = (
    CatalogEntry(
        id_paquete="PAT-GLACIER-VIP-01",
        destino="El Calafate & Ushuaia (Patagonia)",
        titulo_zh="阿根廷巴塔哥尼亚冰川私人定制摄影之旅 (4天3晚)",
        titulo_es="Expedición Privada Glaciares Patagonia (4D/3N)",
        precio_neto_usd=1420.0,
        comision_plataforma_pct=15.0,
        metodos_pago_habilitados=("Alipay", "WeChat Pay", "USDC", "Stripe"),
        cupos_disponibles=4,
    ),
    CatalogEntry(
        id_paquete="AFR-SAFARI-LUX-02",
        destino="Masái Mara (Kenia) - Conexión Europa",
        titulo_zh="肯尼亚马赛马拉奢华帐篷野生动物观察之旅",
        titulo_es="Safari Fotográfico Privado Masái Mara",
        precio_neto_usd=2150.0,
        comision_plataforma_pct=14.0,
        metodos_pago_habilitados=("Alipay", "WeChat Pay", "USDC"),
        cupos_disponibles=2,
    ),
)


def list_packages(language: Language) -> list[TravelPackage]:
    """Devuelve el catálogo completo; solo el título depende del idioma."""
    return [
        TravelPackage(
            id_paquete=entry.id_paquete,
            destino=entry.destino,
            titulo_localizado=entry.titulo_zh if language == "zh-CN" else entry.titulo_es,
            precio_neto_usd=entry.precio_neto_usd,
            comision_plataforma_pct=entry.comision_plataforma_pct,
            metodos_pago_habilitados=list(entry.metodos_pago_habilitados),
            cupos_disponibles=entry.cupos_disponibles,
        )
        for entry in CATALOG
    ]

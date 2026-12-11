"""Catálogo fijo de paquetes turísticos (specs/04-travel-bridge.spec.md, 4.2)."""

from __future__ import annotations

from dataclasses import dataclass

from src.schemas.travel_bridge import Language, TravelPackage

SETTLEMENT_NOTE = (
    "Indicative catalog: prices and slots are not live availability, and there is no online booking."
)


@dataclass(frozen=True)
class CatalogEntry:
    package_id: str
    destination: str
    titles: dict[str, str]
    net_price_usd: float
    platform_fee_pct: float
    payment_methods: tuple[str, ...]
    available_slots: int


CATALOG: tuple[CatalogEntry, ...] = (
    CatalogEntry(
        package_id="PAT-GLACIER-VIP-01",
        destination="El Calafate & Ushuaia (Patagonia)",
        titles={
            "zh-CN": "阿根廷巴塔哥尼亚冰川私人定制摄影之旅 (4天3晚)",
            "en": "Private Patagonia Glacier Expedition (4D/3N)",
            "es": "Expedición Privada Glaciares Patagonia (4D/3N)",
        },
        net_price_usd=1420.0,
        platform_fee_pct=15.0,
        payment_methods=("Alipay", "WeChat Pay", "USDC", "Stripe"),
        available_slots=4,
    ),
    CatalogEntry(
        package_id="AFR-SAFARI-LUX-02",
        destination="Maasai Mara (Kenya) - Europe connection",
        titles={
            "zh-CN": "肯尼亚马赛马拉奢华帐篷野生动物观察之旅",
            "en": "Private Photo Safari in the Maasai Mara",
            "es": "Safari Fotográfico Privado Masái Mara",
        },
        net_price_usd=2150.0,
        platform_fee_pct=14.0,
        payment_methods=("Alipay", "WeChat Pay", "USDC"),
        available_slots=2,
    ),
)


def list_packages(language: Language) -> list[TravelPackage]:
    """Devuelve el catálogo completo; solo el título depende del idioma."""
    return [
        TravelPackage(
            package_id=entry.package_id,
            destination=entry.destination,
            localized_title=entry.titles[language],
            net_price_usd=entry.net_price_usd,
            platform_fee_pct=entry.platform_fee_pct,
            payment_methods=list(entry.payment_methods),
            available_slots=entry.available_slots,
        )
        for entry in CATALOG
    ]

"""Configuración del Hub, leída de variables de entorno y de `.env`."""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MAX_EXTERNAL_TIMEOUT_SECONDS = 5.0


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        str_strip_whitespace=True,
    )

    wallet_usdc_base: str = ""
    wallet_usdc_solana: str = ""
    base_rpc_url: str = "https://mainnet.base.org"
    ethereum_rpc_url: str = "https://ethereum-rpc.publicnode.com"
    solana_rpc_url: str = "https://api.mainnet-beta.solana.com"
    base_usdc_contract: str = "0x833589fCD6eDb6E08f4c7C32D4f71b54bda02913"
    solana_usdc_mint: str = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
    goplus_base_url: str = "https://api.gopluslabs.io"
    external_timeout_seconds: float = Field(default=5.0, gt=0, le=MAX_EXTERNAL_TIMEOUT_SECONDS)
    rate_limit_per_minute: int = Field(default=60, ge=1)
    database_path: str = "agentic_gateway.db"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = Field(default="gemini-3.1-flash-lite", pattern=r"^[A-Za-z0-9._-]+$")
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    dolarapi_base_url: str = "https://dolarapi.com"
    dolarapi_br_base_url: str = "https://br.dolarapi.com"
    dolarapi_mx_base_url: str = "https://mx.dolarapi.com"
    frankfurter_base_url: str = "https://api.frankfurter.dev"
    binance_spot_base_url: str = "https://data-api.binance.vision"
    lemon_squeezy_webhook_secret: SecretStr = SecretStr("")
    crossmint_webhook_secret: SecretStr = SecretStr("")
    resend_api_key: SecretStr = SecretStr("")
    email_from: str = "DM Agentic <no-reply@dmglobal.tech>"
    # Avisos de cobro (spec 25). Sin email de destino no se manda ningún aviso.
    payment_alert_email: str = ""
    payment_alert_min_usdc: Decimal = Field(default=Decimal("0"), ge=0)
    polar_webhook_secret: SecretStr = SecretStr("")
    mercadopago_webhook_secret: SecretStr = SecretStr("")
    mercadopago_access_token: SecretStr = SecretStr("")
    mercadopago_api_base_url: str = "https://api.mercadopago.com"
    credits_checkout_url: str = ""
    # Formularios de pedido de QA por idioma (spec 14). Vacío: la página no muestra botón.
    watch_scheduler_enabled: bool = True
    qa_contact_url_en: str = "https://form.jotform.com/263444679460062"
    qa_contact_url_es: str = "https://form.jotform.com/263444923513053"
    qa_contact_url_pt: str = "https://form.jotform.com/263444502940050"
    # Formularios «Pedir propuesta» de /ready y /staff (spec 17).
    proposal_contact_url_en: str = "https://form.jotform.com/263445156182054"
    proposal_contact_url_es: str = "https://form.jotform.com/263445442234050"
    proposal_contact_url_pt: str = "https://form.jotform.com/263445101361043"
    internal_api_token: SecretStr = SecretStr("")
    polar_organization_id: str = ""
    polar_benefit_id: str = ""
    polar_api_base_url: str = "https://api.polar.sh"
    public_base_url: str = "https://agentic.dmglobal.tech"
    erc8004_agent_id: int | None = Field(default=None, ge=0)
    erc8004_chain_id: int = 8453
    erc8004_identity_registry: str = Field(
        default="0x8004A169FB4a3325136EB29fA0ceB6D2e539a432", pattern=r"^0x[0-9a-fA-F]{40}$"
    )
    credits_pack_price_usd: Decimal = Field(default=Decimal("0"), ge=0)

    @field_validator("erc8004_agent_id", mode="before")
    @classmethod
    def _empty_agent_id_is_none(cls, value: object) -> object:
        # deploy.yml pasa la variable vacía hasta que el agente se registre.
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("erc8004_chain_id", mode="before")
    @classmethod
    def _empty_chain_id_is_base(cls, value: object) -> object:
        return 8453 if isinstance(value, str) and not value.strip() else value

    @field_validator("credits_pack_price_usd", "payment_alert_min_usdc", mode="before")
    @classmethod
    def _empty_price_is_zero(cls, value: object) -> object:
        # deploy.yml pasa la variable vacía si no está definida en GitHub.
        return "0" if isinstance(value, str) and not value.strip() else value

    @property
    def checkout_url(self) -> str | None:
        """URL de compra de créditos, solo si es https (specs/07-landing-and-checkout.spec.md)."""
        url = self.credits_checkout_url
        return url if url.startswith("https://") and len(url) > len("https://") else None


@lru_cache
def get_settings() -> Settings:
    return Settings()

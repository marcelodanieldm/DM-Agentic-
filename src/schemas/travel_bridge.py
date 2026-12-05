"""Contratos de datos de Travel Bridge (specs/04-travel-bridge.spec.md)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Language = Literal["zh-CN", "en", "es"]


class TravelSearchRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [{"destino": "Patagonia", "idioma_salida": "zh-CN", "pasajeros": 2, "presupuesto_usd": 1500.0}]
        },
    )

    destino: str = Field(min_length=1, max_length=120, description="Destino buscado. Ej.: Patagonia, Kenia.")
    idioma_salida: Language = Field(
        default="zh-CN",
        description="Idioma del título: 'zh-CN' devuelve mandarín; 'en' y 'es' devuelven español.",
    )
    pasajeros: int = Field(default=2, ge=1, le=20, description="Cantidad de pasajeros.")
    presupuesto_usd: float = Field(default=1500.0, gt=0, description="Presupuesto total en dólares.")


class TravelPackage(BaseModel):
    id_paquete: str
    destino: str
    titulo_localizado: str
    precio_neto_usd: float
    comision_plataforma_pct: float
    metodos_pago_habilitados: list[str]
    cupos_disponibles: int


class TravelSearchResponse(BaseModel):
    consulta: TravelSearchRequest
    resultados: list[TravelPackage]
    nota_liquidacion: str

"""Contratos de datos del Auditor de Respuestas LLM (specs/02-audit-llm.spec.md)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class AuditLLMRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {
                    "prompt_usuario": "¿Cuál es el plazo de devolución?",
                    "contexto_fuente": "Las devoluciones se aceptan dentro de los 30 días posteriores a la compra.",
                    "respuesta_generada": "El plazo de devolución es de 30 días desde la compra.",
                }
            ]
        },
    )

    prompt_usuario: str = Field(min_length=1, max_length=4000, description="Pregunta original del usuario final.")
    contexto_fuente: str = Field(
        min_length=1,
        max_length=20000,
        description="Documentos o datos reales contra los que se audita la respuesta.",
    )
    respuesta_generada: str = Field(
        min_length=1,
        max_length=8000,
        description="Respuesta producida por el agente que se quiere auditar.",
    )


class AuditVerdict(BaseModel):
    """Resultado de un motor de auditoría, sin datos de la petición."""

    aprobado: bool
    score_confianza: float = Field(ge=0, le=1)
    motivo_fallo: str | None
    motor: str


class AuditLLMResponse(BaseModel):
    request_id: str
    aprobado: bool
    score_confianza: float = Field(ge=0, le=1)
    motivo_fallo: str | None
    latencia_ms: int = Field(ge=0)
    motor: str

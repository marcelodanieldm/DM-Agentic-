"""Contratos de datos del Auditor de Alucinaciones y Guardrails (specs/02-module-guardrails.spec.md)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class AuditLLMRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {
                    "prompt": "¿Cuál es el plazo de devolución?",
                    "source_context": "Las devoluciones se aceptan dentro de los 30 días posteriores a la compra.",
                    "generated_response": "El plazo de devolución es de 30 días desde la compra.",
                    "strict_pii_check": True,
                }
            ]
        },
    )

    prompt: str = Field(min_length=1, max_length=4000, description="Pregunta original del usuario final.")
    source_context: str = Field(
        min_length=1,
        max_length=15000,
        description="Contexto fuente contra el que se audita la respuesta.",
    )
    generated_response: str = Field(
        min_length=1,
        max_length=4000,
        description="Respuesta generada por el agente que se quiere auditar.",
    )
    strict_pii_check: bool = Field(
        default=True,
        description="Si es true, rechaza la respuesta cuando contiene emails, tarjetas, claves privadas o documentos fiscales.",
    )


class SemanticVerdict(BaseModel):
    """Resultado de la capa semántica, ya validado y normalizado."""

    faithfulness_score: float = Field(ge=0, le=1)
    hallucination_flags: list[str]


class AuditLLMResponse(BaseModel):
    approved: bool
    faithfulness_score: float = Field(ge=0, le=1)
    pii_detected: bool
    hallucination_flags: list[str]
    latency_ms: int = Field(ge=0)

"""Excepciones que los módulos y servicios lanzan; el Core Gateway las traduce a HTTP."""

from __future__ import annotations


class UpstreamUnavailableError(Exception):
    """Una fuente externa falló o superó el timeout. Se responde 503 sin cobrar."""


class ResourceNotFoundError(Exception):
    """La fuente externa respondió, pero no tiene datos del recurso. Se responde 404 sin cobrar."""

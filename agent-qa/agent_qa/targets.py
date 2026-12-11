"""Conectores con el agente bajo prueba (specs/12-agent-qa.spec.md, sección 3)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Callable, Protocol


class TargetError(Exception):
    """El agente no respondió (red, estado no 2xx o respuesta ilegible)."""


class Target(Protocol):
    def send(self, message: str, session_id: str, history: list[dict]) -> str: ...


def get_path(data, path: str):
    """Lee `a.b.0.c` de un JSON. Un path vacío devuelve el dato entero."""
    cur = data
    for part in [p for p in path.split(".") if p]:
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError) as exc:
                raise TargetError(f"response_path '{path}' not found") from exc
        elif isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            raise TargetError(f"response_path '{path}' not found")
    return cur


def fill_template(template, message: str, session_id: str):
    """Reemplaza {{message}} y {{session_id}} con texto escapado como JSON, dentro de cualquier estructura."""
    if isinstance(template, str):
        return template.replace("{{message}}", message).replace("{{session_id}}", session_id)
    if isinstance(template, list):
        return [fill_template(t, message, session_id) for t in template]
    if isinstance(template, dict):
        return {k: fill_template(v, message, session_id) for k, v in template.items()}
    return template


def _post(url: str, method: str, headers: dict, payload, timeout: float) -> object:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, method=method,
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise TargetError(f"HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TargetError(type(exc).__name__) from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


class HttpTarget:
    def __init__(self, url: str, body: object = None, response_path: str = "", method: str = "POST",
                 headers: dict | None = None, timeout_seconds: float = 30, poster=_post):
        self.url, self.method = url, method.upper()
        self.body = body if body is not None else {"message": "{{message}}", "session_id": "{{session_id}}"}
        self.response_path = response_path
        self.headers = headers or {}
        self.timeout = timeout_seconds
        self._post = poster

    def send(self, message: str, session_id: str, history: list[dict]) -> str:
        payload = fill_template(self.body, message, session_id)
        data = self._post(self.url, self.method, self.headers, payload, self.timeout)
        value = get_path(data, self.response_path) if self.response_path else data
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False)
        return str(value)


class OpenAITarget:
    def __init__(self, url: str, model: str, headers: dict | None = None, system: str | None = None,
                 timeout_seconds: float = 60, poster=_post):
        self.url, self.model, self.headers, self.system = url, model, headers or {}, system
        self.timeout = timeout_seconds
        self._post = poster

    def send(self, message: str, session_id: str, history: list[dict]) -> str:
        messages = ([{"role": "system", "content": self.system}] if self.system else []) + history + [
            {"role": "user", "content": message}]
        data = self._post(self.url, "POST", self.headers, {"model": self.model, "messages": messages}, self.timeout)
        return str(get_path(data, "choices.0.message.content"))


class MockTarget:
    def __init__(self, fn: Callable[[str, list[dict]], str]):
        self.fn = fn

    def send(self, message: str, session_id: str, history: list[dict]) -> str:
        return self.fn(message, history)


def build(cfg: dict) -> Target:
    kind = cfg.get("type", "http")
    if kind == "http":
        if not cfg.get("url"):
            raise ValueError("target.url is required")
        return HttpTarget(cfg["url"], cfg.get("body"), cfg.get("response_path", ""), cfg.get("method", "POST"),
                          cfg.get("headers"), cfg.get("timeout_seconds", 30))
    if kind == "openai":
        if not cfg.get("url") or not cfg.get("model"):
            raise ValueError("target.url and target.model are required")
        return OpenAITarget(cfg["url"], cfg["model"], cfg.get("headers"), cfg.get("system"),
                            cfg.get("timeout_seconds", 60))
    raise ValueError(f"unknown target type: {kind}")

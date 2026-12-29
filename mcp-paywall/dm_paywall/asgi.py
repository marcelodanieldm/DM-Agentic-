"""ASGI middleware that puts a paywall in front of any Streamable HTTP MCP server.

It reads each JSON-RPC POST to the MCP path. For `tools/call` on a priced tool it checks the caller's
credentials first, runs the server, and charges only when the result is not an error. For `tools/list`
it adds the price to each tool description. Everything else passes through untouched.
"""

from __future__ import annotations

import json
from typing import Any

from dm_paywall.core import Charge, PaymentRequired, Paywall
from dm_paywall.x402 import encode

PAYMENT_ERROR_CODE = 402
PAYMENT_META = "x402/payment"
RECEIPT_META = "x402/payment-response"
MAX_BODY = 4 * 1024 * 1024


def _header(scope: dict, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key.lower() == name:
            return value.decode("latin-1")
    return None


def _credentials(scope: dict) -> dict[str, Any]:
    api_key = _header(scope, b"x-api-key")
    if api_key is None:
        auth = _header(scope, b"authorization") or ""
        if auth.lower().startswith("bearer "):
            api_key = auth[7:].strip() or None
    return {
        "api_key": api_key,
        "payment": _header(scope, b"payment-signature"),
        "payment_tx": _header(scope, b"x-payment-tx"),
        "internal_token": _header(scope, b"x-internal-token"),
    }


def _parse_messages(body: bytes, content_type: str) -> list[dict]:
    """JSON-RPC messages in a JSON or SSE response body."""
    text = body.decode("utf-8", "replace")
    chunks: list[str] = []
    if "text/event-stream" in content_type:
        for event in text.replace("\r\n", "\n").split("\n\n"):
            data = "\n".join(line[5:].lstrip() for line in event.split("\n") if line.startswith("data:"))
            if data:
                chunks.append(data)
    else:
        chunks.append(text)
    messages: list[dict] = []
    for chunk in chunks:
        try:
            value = json.loads(chunk)
        except ValueError:
            continue
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, dict):
                messages.append(item)
    return messages


class PaywallMiddleware:
    def __init__(self, app, paywall: Paywall, *, path: str = "/mcp") -> None:
        self.app = app
        self.paywall = paywall
        self.path = path.rstrip("/") or "/"

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"].rstrip("/") != self.path:
            await self.app(scope, receive, send)
            return

        body, more = b"", True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > MAX_BODY:
                await self.app(scope, _replay(body, done=False, rest=receive), send)
                return

        try:
            request = json.loads(body)
        except ValueError:
            request = None

        if isinstance(request, list):
            if any(self._is_paid_call(item) for item in request):
                await _json(send, 200, _rpc_error(None, -32600, "Paid tools cannot be called inside a batch."))
                return
            await self.app(scope, _replay(body), send)
            return
        if not isinstance(request, dict):
            await self.app(scope, _replay(body), send)
            return

        method = request.get("method")
        if method == "tools/list":
            await self._tools_list(scope, body, send)
            return
        if not self._is_paid_call(request):
            await self.app(scope, _replay(body), send)
            return

        tool = request["params"]["name"]
        credentials = _credentials(scope)
        meta = request["params"].get("_meta")
        if isinstance(meta, dict) and isinstance(meta.get(PAYMENT_META), dict):
            credentials["payment"] = meta[PAYMENT_META]
        try:
            charge = await self.paywall.authorize(tool, **credentials)
        except PaymentRequired as exc:
            await _json(send, 200, _unpaid(request.get("id"), exc))
            return

        status, headers, response_body = await _run(self.app, scope, body)
        content_type = dict(headers).get(b"content-type", b"").decode()
        answer = next((m for m in _parse_messages(response_body, content_type)
                       if m.get("id") == request.get("id") and ("result" in m or "error" in m)), None)
        succeeded = (200 <= status < 300 and answer is not None and "result" in answer
                     and not (isinstance(answer["result"], dict) and answer["result"].get("isError")))
        if succeeded:
            error = await self.paywall.settle(charge)
            if error:
                await _json(send, 200, _unpaid(request.get("id"), await self.paywall.failure(error, tool)))
                return
            headers, response_body = _with_receipt(charge, answer, headers, response_body, content_type)
        await _send_raw(send, status, headers, response_body)

    def _is_paid_call(self, item: Any) -> bool:
        if not (isinstance(item, dict) and item.get("method") == "tools/call"):
            return False
        params = item.get("params")
        name = params.get("name") if isinstance(params, dict) else None
        price = self.paywall.price_of(name) if isinstance(name, str) else None
        return price is not None and not price.is_free

    async def _tools_list(self, scope, body: bytes, send) -> None:
        status, headers, response_body = await _run(self.app, scope, body)
        content_type = dict(headers).get(b"content-type", b"").decode()
        if status != 200 or "application/json" not in content_type:
            await _send_raw(send, status, headers, response_body)
            return
        try:
            payload = json.loads(response_body)
            for tool in payload["result"]["tools"]:
                name = tool.get("name")
                if name in self.paywall.prices:
                    tool["description"] = f"{tool.get('description') or ''} {self.paywall.price_suffix(name)}".strip()
        except (ValueError, KeyError, TypeError):
            await _send_raw(send, status, headers, response_body)
            return
        new_body = json.dumps(payload, ensure_ascii=False).encode()
        headers = [(k, v) for k, v in headers if k.lower() != b"content-length"]
        headers.append((b"content-length", str(len(new_body)).encode()))
        await _send_raw(send, status, headers, new_body)


def _unpaid(request_id, exc: PaymentRequired) -> dict:
    """x402 MCP transport: PaymentRequired in structuredContent and in the first text block, details in the second."""
    payload = exc.payload()
    if exc.terms is None:
        return _rpc_error(request_id, PAYMENT_ERROR_CODE, payload["message"], payload)
    required = {"error": exc.error, **{key: exc.terms[key] for key in ("x402Version", "resource", "accepts")}}
    result = {"isError": True, "structuredContent": required,
              "content": [{"type": "text", "text": json.dumps(value)} for value in (required, payload)]}
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _with_receipt(charge: Charge | None, answer: dict, headers: list, body: bytes, content_type: str):
    """Adds the x402 receipt to the response header and to the result's _meta."""
    if charge is None or charge.receipt is None or not isinstance(answer["result"], dict):
        return headers, body
    meta = answer["result"].get("_meta")
    answer["result"]["_meta"] = {**(meta if isinstance(meta, dict) else {}), RECEIPT_META: charge.receipt}
    data = json.dumps(answer, ensure_ascii=False)
    if "text/event-stream" in content_type:
        events = body.decode("utf-8", "replace").replace("\r\n", "\n").split("\n\n")
        for index, event in enumerate(events):
            if any(message.get("id") == answer.get("id") for message in _parse_messages(event.encode(), content_type)):
                fields = [line for line in event.split("\n") if not line.startswith("data:")]
                events[index] = "\n".join([*fields, f"data: {data}"])
        data = "\n\n".join(events)
    body = data.encode()
    headers = [(k, v) for k, v in headers if k.lower() != b"content-length"]
    return [*headers, (b"content-length", str(len(body)).encode()),
            (b"payment-response", encode(charge.receipt).encode())], body


def _replay(body: bytes, done: bool = True, rest=None):
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": not done}
        if rest is not None:
            return await rest()
        return {"type": "http.disconnect"}

    return receive


async def _run(app, scope, body: bytes) -> tuple[int, list, bytes]:
    status = 500
    headers: list = []
    chunks: list[bytes] = []

    async def capture(message):
        nonlocal status, headers
        if message["type"] == "http.response.start":
            status = message["status"]
            headers = list(message.get("headers", []))
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    await app(scope, _replay(body), capture)
    return status, headers, b"".join(chunks)


async def _send_raw(send, status: int, headers: list, body: bytes) -> None:
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def _rpc_error(request_id, code: int, message: str, data: Any = None) -> dict:
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


async def _json(send, status: int, payload: dict) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode()
    await _send_raw(send, status, [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
                    body)

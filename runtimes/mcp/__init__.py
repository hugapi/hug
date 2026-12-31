"""Explicit local tools over newline-delimited MCP stdio."""

import os
import re
import sys
from contextlib import contextmanager, redirect_stdout

from hug_core import Busy, InputError, require
from hug_core.binding import Binding
from hug_core.wire import LIMIT, decode, encoder, execute

require("@VERSION@")
__all__ = ["Busy", "InputError", "serve"]


@contextmanager
def _stdio():
    """Reserve both descriptors so child processes cannot consume or corrupt frames."""
    original = sys.stdout
    original.flush()
    with (
        os.fdopen(os.dup(0), "rb") as source,
        os.fdopen(os.dup(1), "wb") as sink,
        open(os.devnull, "rb") as empty,
    ):
        try:
            os.dup2(empty.fileno(), 0)
            os.dup2(2, 1)
            with redirect_stdout(sys.stderr):
                yield source, sink
        finally:
            try:
                original.flush()
                if sys.__stdout__ is not None and sys.__stdout__ is not original:
                    sys.__stdout__.flush()
            finally:
                os.dup2(source.fileno(), 0)
                os.dup2(sink.fileno(), 1)


def serve(function, *, authorize, fast=False):
    """One tool per process. Keep application prints out of the protocol stream."""
    binding = Binding(function)
    name = function.__name__
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", name):
        raise ValueError("Choose a public MCP tool name.")
    encode = encoder(fast)
    phase = "new"

    def send(identifier, **payload):
        sink.write(encode({"jsonrpc": "2.0", "id": identifier, **payload}) + b"\n")
        sink.flush()

    def error(identifier, code, message):
        send(identifier, error={"code": code, "message": message})

    with _stdio() as (source, sink):
        while line := source.readline(LIMIT + 1):
            if len(line) > LIMIT:
                error(None, -32700, "Frame too large")
                return
            try:
                message = decode(line)
            except (ValueError, RecursionError):
                error(None, -32700, "Parse error")
                continue
            if (
                type(message) is not dict
                or message.get("jsonrpc") != "2.0"
                or type(message.get("method")) is not str
            ):
                error(None, -32600, "Invalid request")
                continue
            method = message["method"]
            params = message.get("params", {})
            if "id" not in message:
                if (
                    phase == "starting"
                    and method == "notifications/initialized"
                    and type(params) is dict
                ):
                    phase = "ready"
                continue
            identifier = message["id"]
            if type(identifier) not in (str, int):
                error(None, -32600, "Invalid id")
            elif type(params) is not dict:
                error(identifier, -32602, "Invalid params")
            elif method == "initialize" and phase == "new":
                if (
                    type(params.get("protocolVersion")) is not str
                    or type(params.get("capabilities")) is not dict
                    or type(params.get("clientInfo")) is not dict
                ):
                    error(identifier, -32602, "Invalid initialization")
                    continue
                phase = "starting"
                send(
                    identifier,
                    result={
                        "protocolVersion": "2025-06-18",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "hug-mcp", "version": "@VERSION@"},
                    },
                )
            elif method == "ping":
                send(identifier, result={})
            elif phase != "ready":
                error(identifier, -32600, "Initialize first")
            elif method == "tools/list":
                try:
                    allowed = authorize() is True
                except Exception:  # noqa: BLE001 - never expose private handler details
                    allowed = False
                send(
                    identifier,
                    result={
                        "tools": [{"name": name, "inputSchema": binding.schema}]
                        if allowed
                        else []
                    },
                )
            elif method == "tools/call":
                if params.get("name") != name or params.keys() - {
                    "name",
                    "arguments",
                    "_meta",
                }:
                    error(identifier, -32602, "Invalid tool")
                    continue
                status, result = execute(
                    binding, params.get("arguments", {}), authorize
                )
                text = result if type(result) is str else encode(result).decode()
                send(
                    identifier,
                    result={
                        "content": [{"type": "text", "text": text}],
                        "isError": status != 200,
                    },
                )
            else:
                error(identifier, -32601, "Method not found")

#!/usr/bin/env python3
"""clash-alive MCP server: let AI agents probe proxy nodes directly.

Zero dependencies, stdio JSON-RPC (Model Context Protocol). Run it with:

    python3 mcp_server.py

Tools exposed:
  - probe_subscription: parse + probe, return only the alive nodes as
    Clash YAML plus a latency-sorted summary.
  - parse_subscription: parse only, list node name/type/server/port
    (no credentials are echoed back).
"""
from __future__ import annotations

import json
import sys

import clash_alive as ca

SERVER_INFO = {"name": "clash-alive", "version": ca.__version__}
DEFAULT_PROTOCOL = "2024-11-05"

TOOLS = [
    {
        "name": "probe_subscription",
        "annotations": {
            "title": "Probe subscription nodes",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
        "description": (
            "Probe every proxy node in a subscription (Clash YAML, share "
            "links, or base64) with a real TCP connect, optionally a TLS "
            "handshake, and return only the alive nodes as Clash YAML, "
            "sorted by latency. Use before handing any subscription to a "
            "user: never deliver untested nodes."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_text": {
                    "type": "string",
                    "description": "Subscription content: Clash YAML, share-link list, or base64 subscription.",
                },
                "input_url": {
                    "type": "string",
                    "description": "Subscription URL to fetch instead of input_text. May contain a token; it is fetched locally and never logged.",
                },
                "tls": {
                    "type": "boolean",
                    "description": "Also require a TLS handshake (stricter). Default false.",
                },
                "timeout": {
                    "type": "number",
                    "description": "Per-node probe timeout in seconds. Default 5, max 30.",
                },
                "workers": {
                    "type": "integer",
                    "description": "Parallel probes. Default 64, max 256.",
                },
                "retries": {
                    "type": "integer",
                    "description": "Extra rounds re-probing only failed nodes, so one dropped packet does not kill a good node. Default 0, max 3.",
                },
                "max_latency_ms": {
                    "type": "number",
                    "description": "Only keep alive nodes at or under this latency in ms.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Only keep the fastest N alive nodes.",
                },
            },
        },
    },
    {
        "name": "parse_subscription",
        "annotations": {
            "title": "Parse subscription",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
        "description": (
            "Parse a subscription (Clash YAML, share links, or base64) "
            "without probing. Returns node count and each node's "
            "name/type/server/port. Credentials are not echoed."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_text": {"type": "string", "description": "Subscription content."},
                "input_url": {"type": "string", "description": "Subscription URL to fetch instead of input_text."},
            },
        },
    },
]


def _load(args: dict) -> str:
    if args.get("input_url"):
        return ca.load_input(str(args["input_url"]))
    if args.get("input_text"):
        return str(args["input_text"])
    raise ValueError("provide input_text or input_url")


def call_tool(name: str, args: dict) -> str:
    if name == "parse_subscription":
        nodes = ca.parse_input(_load(args))
        lines = [f"{len(nodes)} node(s) parsed"]
        lines += [f"- {n.name} ({n.type} {n.server}:{n.port})" for n in nodes]
        return "\n".join(lines)
    if name == "probe_subscription":
        nodes = ca.parse_input(_load(args))
        if not nodes:
            return "0 nodes parsed — check the input format."
        timeout = min(max(float(args.get("timeout", 5)), 0.5), 30.0)
        workers = min(max(int(args.get("workers", 64)), 1), 256)
        retries = min(max(int(args.get("retries", 0)), 0), 3)
        probed = ca.probe_all(nodes, timeout, workers,
                              bool(args.get("tls", False)), retries)
        max_latency = args.get("max_latency_ms")
        limit = args.get("limit")
        alive = ca.select_alive(
            probed,
            float(max_latency) if max_latency is not None else None,
            int(limit) if limit is not None else None)
        lines = [f"{len(alive)}/{len(probed)} alive"]
        lines += [f"    {n.latency_ms:6.1f} ms  {n.name} ({n.type} {n.server}:{n.port})"
                  for n in alive]
        if alive:
            lines += ["", "```yaml", ca.to_clash_yaml(alive).rstrip(), "```"]
        lines += ["", "Note: a TCP/TLS probe proves the server answers, not "
                      "that credentials pass traffic; final check is the "
                      "client's own latency test after import."]
        return "\n".join(lines)
    raise ValueError(f"unknown tool: {name}")


def handle(msg: dict) -> dict | None:
    method = msg.get("method", "")
    msg_id = msg.get("id")
    if method.startswith("notifications/"):
        return None
    try:
        if method == "initialize":
            params = msg.get("params") or {}
            result = {
                "protocolVersion": params.get("protocolVersion", DEFAULT_PROTOCOL),
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = msg.get("params") or {}
            try:
                text = call_tool(params.get("name", ""), params.get("arguments") or {})
                result = {"content": [{"type": "text", "text": text}], "isError": False}
            except Exception as exc:  # tool errors are reported, not fatal
                result = {"content": [{"type": "text", "text": f"error: {exc}"}],
                          "isError": True}
        else:
            return {"jsonrpc": "2.0", "id": msg_id,
                    "error": {"code": -32601, "message": f"method not found: {method}"}}
    except Exception as exc:
        return {"jsonrpc": "2.0", "id": msg_id,
                "error": {"code": -32603, "message": str(exc)}}
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

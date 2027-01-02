#!/usr/bin/env python3
"""clash-alive: test proxy nodes, keep only the ones that actually answer.

Parses Clash YAML, share links (vless/trojan/ss/vmess/hysteria2/tuic)
and base64 subscriptions, probes every node with a real TCP connect
(optionally a TLS handshake), then writes back a Clash config containing
only the alive nodes, sorted by latency.

Zero dependencies. Python 3.9+ standard library only.
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures
import json
import re
import socket
import ssl
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

__version__ = "0.2.0"


@dataclass
class Node:
    name: str
    type: str
    server: str
    port: int
    raw: dict = field(default_factory=dict)  # original Clash fields, preserved on output
    alive: bool = False
    latency_ms: float | None = None
    error: str = ""


# ---------------------------------------------------------------- parsing

def _b64decode(text: str) -> bytes:
    text = text.strip().replace("-", "+").replace("_", "/")
    text += "=" * (-len(text) % 4)
    return base64.b64decode(text)


def parse_share_link(link: str) -> Node | None:
    link = link.strip()
    if "://" not in link:
        return None
    scheme, rest = link.split("://", 1)
    scheme = scheme.lower()
    try:
        if scheme == "vmess":
            data = json.loads(_b64decode(rest.split("#")[0]))
            return Node(
                name=str(data.get("ps") or data.get("add")),
                type="vmess",
                server=str(data["add"]),
                port=int(data["port"]),
                raw={"name": str(data.get("ps") or data.get("add")), "type": "vmess",
                     "server": str(data["add"]), "port": int(data["port"]),
                     "uuid": data.get("id", ""), "alterId": int(data.get("aid") or 0),
                     "cipher": data.get("scy") or "auto", "udp": True},
            )
        if scheme == "ss":
            body, _, frag = rest.partition("#")
            name = urllib.parse.unquote(frag) or "ss"
            if "@" not in body:  # fully base64-encoded form
                body = _b64decode(body).decode()
            userinfo, _, hostport = body.rpartition("@")
            if ":" not in userinfo:
                userinfo = _b64decode(userinfo).decode()
            cipher, _, password = userinfo.partition(":")
            host, _, port = hostport.rpartition(":")
            host = host.strip("[]")
            return Node(name, "ss", host, int(port),
                        {"name": name, "type": "ss", "server": host, "port": int(port),
                         "cipher": cipher, "password": password, "udp": True})
        # vless / trojan / hysteria2 / hy2 / tuic share the userinfo@host:port shape
        parsed = urllib.parse.urlparse(link)
        if not parsed.hostname or not parsed.port:
            return None
        name = urllib.parse.unquote(parsed.fragment) or parsed.hostname
        typ = {"hy2": "hysteria2"}.get(scheme, scheme)
        raw = {"name": name, "type": typ, "server": parsed.hostname,
               "port": parsed.port, "udp": True}
        user = urllib.parse.unquote(parsed.username or "")
        if typ == "vless":
            raw["uuid"] = user
        elif typ in ("trojan", "hysteria2"):
            raw["password"] = user
        elif typ == "tuic":
            raw["uuid"] = user
            raw["password"] = urllib.parse.unquote(parsed.password or "")
        qs = urllib.parse.parse_qs(parsed.query)
        if qs.get("sni"):
            raw["sni"] = qs["sni"][0]
        if qs.get("security", [""])[0] == "tls" or typ in ("trojan", "hysteria2", "tuic"):
            raw["tls"] = True
        return Node(name, typ, parsed.hostname, parsed.port, raw)
    except Exception:
        return None


_SCALAR = re.compile(r"^([^:\s][^:]*):\s*(.*)$")


def _scalar(value: str):
    value = value.strip().strip("'\"")
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    try:
        return int(value)
    except ValueError:
        return value


def parse_clash_yaml(text: str) -> list[Node]:
    """Minimal Clash `proxies:` parser (flow style + block style, flat fields)."""
    nodes: list[Node] = []
    lines = text.splitlines()
    in_proxies = False
    current: dict | None = None

    def flush():
        if current and current.get("server") and current.get("port"):
            try:
                nodes.append(Node(
                    name=str(current.get("name") or current["server"]),
                    type=str(current.get("type") or "unknown"),
                    server=str(current["server"]),
                    port=int(current["port"]),
                    raw=dict(current),
                ))
            except (TypeError, ValueError):
                pass

    for line in lines:
        if re.match(r"^proxies\s*:", line):
            in_proxies = True
            continue
        if in_proxies and re.match(r"^[A-Za-z_-]+\s*:", line):
            break
        if not in_proxies:
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- "):
            flush()
            current = {}
            stripped = stripped[2:].strip()
            if stripped.startswith("{"):  # flow style: - {name: x, type: ss, ...}
                for pair in stripped.strip("{}").split(","):
                    m = _SCALAR.match(pair.strip())
                    if m:
                        current[m.group(1).strip()] = _scalar(m.group(2))
                continue
            if not stripped:
                continue
        if current is None:
            continue
        m = _SCALAR.match(stripped)
        if m and not stripped.startswith("-"):
            current[m.group(1).strip()] = _scalar(m.group(2))
    flush()
    return nodes


def dedupe(nodes: list[Node]) -> list[Node]:
    """Drop exact duplicates (same type/server/port) and make names unique.

    Subscriptions routinely repeat nodes; probing duplicates wastes time,
    and Clash rejects configs whose proxy names collide.
    """
    seen: set[tuple[str, str, int]] = set()
    used_names: set[str] = set()
    out: list[Node] = []
    for node in nodes:
        key = (node.type, node.server.lower(), node.port)
        if key in seen:
            continue
        seen.add(key)
        name, suffix = node.name, 2
        while name in used_names:
            name = f"{node.name}-{suffix}"
            suffix += 1
        if name != node.name:
            node.name = name
            if node.raw:
                node.raw["name"] = name
        used_names.add(name)
        out.append(node)
    return out


def filter_nodes(nodes: list[Node], include: str | None = None,
                 exclude: str | None = None) -> list[Node]:
    """Keep nodes whose name matches ``include`` and not ``exclude``.

    Both are case-insensitive regular expressions matched against the node
    name. Subscriptions often carry non-node entries ("剩余流量", "到期时间",
    "官网", …); ``--exclude`` drops them before probing so they never waste
    a probe or leak into the output config. Raises ``re.error`` on a bad
    pattern so the CLI can report it instead of crashing.
    """
    inc = re.compile(include, re.IGNORECASE) if include else None
    exc = re.compile(exclude, re.IGNORECASE) if exclude else None
    return [n for n in nodes
            if (inc is None or inc.search(n.name))
            and (exc is None or not exc.search(n.name))]


def parse_input(text: str) -> list[Node]:
    text = text.strip()
    if not text:
        return []
    if "proxies:" in text:
        nodes = parse_clash_yaml(text)
        if nodes:
            return dedupe(nodes)
    # share-link list, possibly base64-wrapped subscription
    candidates = [ln.strip() for ln in text.splitlines() if "://" in ln]
    if not candidates:
        try:
            decoded = _b64decode(re.sub(r"\s+", "", text)).decode(errors="ignore")
            candidates = [ln.strip() for ln in decoded.splitlines() if "://" in ln]
        except Exception:
            candidates = []
    return dedupe([n for n in (parse_share_link(c) for c in candidates) if n])


def load_input(source: str, stdin=None) -> str:
    """Read subscription text from a file, a URL, or stdin (``-``).

    Stdin lets pipelines like ``curl -fsSL "$SUB_URL" | clash-alive -``
    probe a subscription without ever writing the token-bearing URL or
    its contents to a temp file.
    """
    if source == "-":
        return (stdin if stdin is not None else sys.stdin).read()
    if source.startswith(("http://", "https://")):
        req = urllib.request.Request(source, headers={"User-Agent": "clash-alive/" + __version__})
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read().decode(errors="ignore")
    with open(source, encoding="utf-8", errors="ignore") as fh:
        return fh.read()


# ---------------------------------------------------------------- probing

def probe(node: Node, timeout: float, use_tls: bool) -> Node:
    start = time.monotonic()
    try:
        with socket.create_connection((node.server, node.port), timeout=timeout) as sock:
            if use_tls:
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                sni = node.raw.get("sni") or (node.server if not _is_ip(node.server) else None)
                with ctx.wrap_socket(sock, server_hostname=sni):
                    pass
        node.alive = True
        node.latency_ms = round((time.monotonic() - start) * 1000, 1)
    except Exception as exc:  # DNS, refused, timeout, TLS failure...
        node.alive = False
        node.error = type(exc).__name__
    return node


def _is_ip(host: str) -> bool:
    try:
        socket.inet_aton(host)
        return True
    except OSError:
        return ":" in host


def select_alive(nodes: list[Node], max_latency_ms: float | None = None,
                 limit: int | None = None) -> list[Node]:
    """Alive nodes sorted by latency, optionally capped.

    ``max_latency_ms`` drops nodes that answered but too slowly to be
    usable; ``limit`` keeps only the fastest N so a huge pool does not
    produce an unwieldy config. Both must be positive when given.
    """
    if max_latency_ms is not None and max_latency_ms <= 0:
        raise ValueError("--max-latency must be > 0")
    if limit is not None and limit <= 0:
        raise ValueError("--limit must be > 0")
    alive = sorted((n for n in nodes if n.alive),
                   key=lambda n: n.latency_ms if n.latency_ms is not None else 1e9)
    if max_latency_ms is not None:
        alive = [n for n in alive
                 if n.latency_ms is not None and n.latency_ms <= max_latency_ms]
    if limit is not None:
        alive = alive[:limit]
    return alive


def probe_all(nodes: list[Node], timeout: float, workers: int, use_tls: bool,
              retries: int = 0) -> list[Node]:
    """Probe every node, then re-probe only the failures ``retries`` times.

    A single dropped SYN or a momentarily overloaded server should not
    kill an otherwise good node: each retry round re-tests just the
    nodes still dead, and stops early once everything is alive. A node
    that answers on a retry keeps that attempt's latency; one that
    never answers keeps the last error.
    """
    if retries < 0:
        raise ValueError("--retries must be >= 0")
    pending = list(nodes)
    for _ in range(retries + 1):
        if not pending:
            break
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(lambda n: probe(n, timeout, use_tls), pending))
        pending = [n for n in pending if not n.alive]
    return nodes


# ---------------------------------------------------------------- output

def _yaml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    return json.dumps(str(v), ensure_ascii=False)


def to_clash_yaml(nodes: list[Node]) -> str:
    lines = ["# Generated by clash-alive: only nodes that answered a real probe.",
             "proxies:"]
    for n in nodes:
        raw = n.raw or {"name": n.name, "type": n.type, "server": n.server, "port": n.port}
        lines.append(f"  - name: {_yaml_value(raw.get('name', n.name))}")
        for key, value in raw.items():
            if key == "name" or isinstance(value, (dict, list)):
                continue
            lines.append(f"    {key}: {_yaml_value(value)}")
    names = ", ".join(_yaml_value(n.name) for n in nodes)
    lines += ["proxy-groups:",
              "  - name: PROXY",
              "    type: select",
              f"    proxies: [{names}]",
              "rules:",
              "  - MATCH,PROXY", ""]
    return "\n".join(lines)


def to_markdown(nodes: list[Node]) -> str:
    alive = [n for n in nodes if n.alive]
    lines = [f"# clash-alive report", "",
             f"**{len(alive)}/{len(nodes)} alive**", "",
             "| Node | Type | Server | Latency |", "|---|---|---|---|"]
    for n in sorted(alive, key=lambda x: x.latency_ms or 1e9):
        lines.append(f"| {n.name} | {n.type} | {n.server}:{n.port} | {n.latency_ms} ms |")
    dead = [n for n in nodes if not n.alive]
    if dead:
        lines += ["", "## Dead", ""]
        lines += [f"- {n.name} ({n.server}:{n.port}) — {n.error}" for n in dead]
    return "\n".join(lines) + "\n"


def _write_output(path: str, text: str) -> None:
    """Write ``text`` to ``path``, or to stdout when ``path`` is ``-``.

    Stdout output keeps pipelines composable end to end:
    ``curl -fsSL "$SUB_URL" | clash-alive - -o - > alive.yaml``.
    The human summary already goes to stderr, so stdout stays clean YAML.
    """
    if path == "-":
        sys.stdout.write(text)
    else:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)


# ---------------------------------------------------------------- cli

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="clash-alive",
        description="Test proxy nodes and keep only the ones that actually answer.")
    ap.add_argument("input", help="Clash YAML file, share-link list, base64 subscription file, subscription URL, or '-' to read stdin")
    ap.add_argument("-o", "--out", default="alive.yaml",
                    help="output Clash YAML, or '-' for stdout (default: alive.yaml)")
    ap.add_argument("--report", help="also write a Markdown report to this path ('-' for stdout)")
    ap.add_argument("--json", action="store_true", help="print JSON results to stdout")
    ap.add_argument("--timeout", type=float, default=5.0, help="per-node timeout seconds (default: 5)")
    ap.add_argument("--workers", type=int, default=64, help="concurrent probes (default: 64)")
    ap.add_argument("--tls", action="store_true", help="also require a TLS handshake to succeed")
    ap.add_argument("--retries", type=int, default=0, metavar="N",
                    help="re-probe failed nodes up to N extra rounds (default: 0)")
    ap.add_argument("--include", metavar="REGEX",
                    help="only probe nodes whose name matches this regex (case-insensitive)")
    ap.add_argument("--exclude", metavar="REGEX",
                    help="skip nodes whose name matches this regex, e.g. '剩余|到期|官网'")
    ap.add_argument("--max-latency", type=float, metavar="MS",
                    help="only keep alive nodes at or under this latency in ms")
    ap.add_argument("--limit", type=int, metavar="N",
                    help="only keep the fastest N alive nodes")
    ap.add_argument("--version", action="version", version="clash-alive " + __version__)
    args = ap.parse_args(argv)

    # stdout can carry only one payload: YAML, the report, or JSON.
    stdout_users = [name for name, used in
                    (("-o -", args.out == "-"), ("--report -", args.report == "-"),
                     ("--json", args.json)) if used]
    if len(stdout_users) > 1:
        print(f"Conflicting stdout outputs: {', '.join(stdout_users)}; pick one.",
              file=sys.stderr)
        return 2

    nodes = parse_input(load_input(args.input))
    if not nodes:
        print("No nodes parsed from input.", file=sys.stderr)
        return 2
    try:
        nodes = filter_nodes(nodes, args.include, args.exclude)
    except re.error as exc:
        print(f"Bad --include/--exclude regex: {exc}", file=sys.stderr)
        return 2
    if not nodes:
        print("No nodes left after --include/--exclude filters.", file=sys.stderr)
        return 2
    try:
        # validate caps before spending time probing
        select_alive([], args.max_latency, args.limit)
        if args.retries < 0:
            raise ValueError("--retries must be >= 0")
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    probe_all(nodes, args.timeout, args.workers, args.tls, args.retries)
    alive = select_alive(nodes, args.max_latency, args.limit)

    _write_output(args.out, to_clash_yaml(alive))
    if args.report:
        _write_output(args.report, to_markdown(nodes))
    if args.json:
        print(json.dumps([{"name": n.name, "type": n.type, "server": n.server,
                           "port": n.port, "alive": n.alive,
                           "latency_ms": n.latency_ms, "error": n.error}
                          for n in nodes], ensure_ascii=False, indent=2))
    dest = "stdout" if args.out == "-" else args.out
    print(f"{len(alive)}/{len(nodes)} alive -> {dest}", file=sys.stderr)
    for n in alive:
        print(f"  {n.latency_ms:>7} ms  {n.name} ({n.type} {n.server}:{n.port})", file=sys.stderr)
    return 0 if alive else 1


if __name__ == "__main__":
    raise SystemExit(main())

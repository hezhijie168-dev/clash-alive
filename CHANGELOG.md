# Changelog

## Unreleased

- `--retries N`: re-probe only the nodes that failed, up to N extra
  rounds, so one dropped packet or a momentarily overloaded server
  does not kill an otherwise good node. Alive nodes are never
  re-probed, rounds stop early once everything answers, and a node
  revived on a retry keeps that attempt's latency. Also exposed as
  `retries` (max 3) on the MCP `probe_subscription` tool. Negative
  values exit with code 2 before probing.

- MCP tool annotations: both tools now declare `title`, `readOnlyHint`,
  `destructiveHint`, `idempotentHint`, and `openWorldHint`, so MCP
  clients and registries can tell at a glance that probing/parsing never
  modifies anything, while still reaching external node servers (and,
  for `input_url`, an external subscription URL).

- Stdout output: `-o -` writes the alive-node YAML to stdout (the human
  summary already goes to stderr, so stdout stays clean), and
  `--report -` does the same for the Markdown report. Only one of
  `-o -`, `--report -`, `--json` may claim stdout; combining them is
  rejected with exit code 2 before probing.

- Stdin input: `clash-alive -` reads the subscription from stdin, so
  `curl -fsSL "$SUB_URL" | clash-alive -` probes without writing the
  token-bearing subscription to a temp file.

- `--max-latency MS` / `--limit N`: keep only alive nodes at or under a
  latency cap and/or the fastest N, so large pools produce a usable
  config instead of hundreds of slow nodes. Also exposed as
  `max_latency_ms` / `limit` on the MCP `probe_subscription` tool.
  Non-positive values exit with code 2 before probing.

- `--include` / `--exclude` name-regex filters (case-insensitive), applied
  before probing: drop subscription info entries ("剩余流量", "到期时间", …)
  or probe only one region. A bad regex exits with code 2 and a clear
  message instead of a traceback.
- Dedupe parsed nodes (same type/server/port probed once) and make
  duplicate names unique (`HK`, `HK-2`, …) so Clash never rejects the
  output for colliding proxy names.

## v0.2.0 — 2026-12-27

- **MCP server** (`mcp_server.py`): zero-dependency stdio MCP server so
  AI agents (Claude Code, Codex, Cursor, …) can probe subscriptions
  directly via `probe_subscription` / `parse_subscription` tools.
- README rebuilt: logo, badges, demo, one-line install, agent setup.
- CI matrix moved to Python 3.10 + 3.12 (3.9 is no longer available on
  `ubuntu-latest` runners; the code itself still runs on 3.9+).

## v0.1.0 — 2026-12-27

- First release: parse Clash YAML / share links / base64 subscriptions /
  subscription URLs, probe every node (TCP, optional TLS), write back
  only the alive nodes sorted by latency.
- Agent Skill (`SKILL.md`): never hand the user an untested subscription.
- 6 unit tests, zero dependencies, Python 3.9+ standard library only.

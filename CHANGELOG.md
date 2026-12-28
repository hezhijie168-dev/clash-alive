# Changelog

## Unreleased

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

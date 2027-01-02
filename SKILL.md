---
name: clash-alive
description: Probe proxy nodes (Clash YAML / share links / subscription) and keep only the alive ones. Use before delivering any node subscription to the user, when a subscription "doesn't work", or when filtering a large node pool. Triggers: 测活, 节点测活, 订阅用不了, alive nodes, test proxy nodes.
---

# clash-alive — 节点测活，只留活的

## Iron rule

**Never hand the user an untested subscription.** A list of 900 dead
nodes is worse than 3 alive ones. Probe first, deliver only nodes that
answered, and say how many survived (e.g. "3/931 alive").

## Workflow

1. Save the candidate nodes (Clash YAML, share-link list, or base64
   subscription) to a file, or keep the subscription URL.
2. Run the probe:

   ```bash
   python3 clash_alive.py <input> -o alive.yaml --report report.md
   ```

   Add `--tls` when nodes are TLS-based and you want a stricter check.
   Tune `--timeout` (default 5s) and `--workers` (default 64) for
   large pools. Add `--retries 2` when the network is lossy, so one
   dropped packet does not kill a good node (only failures re-probe).
3. Read the result honestly:
   - Exit `0`: at least one alive — deliver `alive.yaml`, report the
     alive/total count and the fastest nodes with latency.
   - Exit `1`: everything is dead — say so plainly, do not deliver
     the dead list as if it worked; go find another source and retest.
   - Exit `2`: nothing parsed — check the input format before retrying.
4. Remind the user that a TCP/TLS probe proves the server answers, not
   that credentials pass traffic; final check is the client's own
   latency test after import.

## MCP alternative

If your agent supports MCP, run `python3 mcp_server.py` (stdio, zero
dependencies) and call the `probe_subscription` tool instead of the CLI;
`parse_subscription` lists nodes without probing or echoing credentials.

## Notes

- Zero dependencies, Python 3.9+ stdlib only; safe to run anywhere.
- Only probe nodes the user owns or is allowed to use.
- Subscription URLs often contain tokens: never paste them into
  public places, reports, or commit them to a repo.

# clash-alive

**Test your proxy nodes. Keep only the ones that actually answer.**
**节点测活，只留活的。**

A subscription with 900 nodes where 0 work is worth less than 3 nodes that
connect. `clash-alive` parses your Clash YAML / share links / base64
subscription, probes every node with a real TCP connect (optionally a TLS
handshake), and writes back a clean Clash config with only the alive nodes,
sorted by latency.

一份 900 个节点全灭的订阅，不如 3 个能连上的。`clash-alive` 解析你的
Clash YAML / 分享链接 / base64 订阅，逐个真实 TCP 探活（可选 TLS 握手），
只把活节点按延迟排序写回一份干净的 Clash 配置。

Zero dependencies — Python 3.9+ standard library only. 零依赖，单文件。

## Usage / 用法

```bash
# Clash YAML in, alive-only YAML out
python3 clash_alive.py subscription.yaml -o alive.yaml

# Share-link list or base64 subscription
python3 clash_alive.py links.txt -o alive.yaml --report report.md

# Subscription URL directly
python3 clash_alive.py "https://example.com/sub?token=..." -o alive.yaml

# Stricter: node must also complete a TLS handshake
python3 clash_alive.py subscription.yaml --tls --timeout 3 --workers 128
```

Example output / 输出示例：

```
3/931 alive -> alive.yaml
    268.0 ms  HK-01 (vless hk.example.com:443)
    357.1 ms  JP-02 (trojan jp.example.com:443)
    424.8 ms  SG-03 (hysteria2 sg.example.com:443)
```

Exit code is `0` when at least one node is alive, `1` when none are,
`2` when no nodes could be parsed — so it drops straight into scripts
and cron jobs. 退出码：有活节点 `0`，全灭 `1`，解析不到节点 `2`。

## Supported input / 支持的输入

| Format | Notes |
|---|---|
| Clash YAML | `proxies:` block style and flow style; original fields preserved |
| Share links | `vless://` `trojan://` `ss://` `vmess://` `hysteria2://` `tuic://` |
| Base64 subscription | auto-detected and decoded |
| Subscription URL | fetched with a plain GET |

## As an Agent Skill / 作为 Agent 技能

This repo ships a `SKILL.md`. Drop the folder into your agent's skills
directory and your agent will learn the rule that matters:

> **Never hand the user an untested subscription. Probe first, deliver
> only nodes that answered.**
>
> **绝不把没测活的订阅发给用户。先测活，只交活的。**

Works with any agent that reads the Agent Skills format (Claude Code,
Codex, Cursor, Muse, …).

## Honest limits / 说清边界

- A TCP/TLS probe proves the server answers; it does not prove the
  credentials are valid or that traffic passes end-to-end. For that,
  import `alive.yaml` into your client and run its own latency test.
- TCP/TLS 探活只证明服务器有响应，不证明账号密码有效、流量能通；
  最终以客户端内测速为准。
- Only test nodes you own or are allowed to use.
  只测你自己有权使用的节点。

## Tests / 测试

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT

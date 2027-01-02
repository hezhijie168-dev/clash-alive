<div align="center">

<picture>
  <img src="assets/logo.svg" width="360" alt="clash-alive">
</picture>

### 节点测活，只留活的 · Test your proxy nodes. Keep only the ones that actually answer.

<p>
  <a href="https://github.com/hezhijie168-dev/clash-alive/releases"><img src="https://img.shields.io/badge/Release-v0.2.0-2563eb?style=flat-square" alt="Release v0.2.0"></a>
  <a href="https://github.com/hezhijie168-dev/clash-alive/actions/workflows/test.yml"><img src="https://img.shields.io/github/actions/workflow/status/hezhijie168-dev/clash-alive/test.yml?style=flat-square&label=tests" alt="Tests"></a>
  <img src="https://img.shields.io/badge/Python-3.9%2B-475569?style=flat-square" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/Dependencies-Zero-16a34a?style=flat-square" alt="Zero dependencies">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-16a34a?style=flat-square" alt="MIT License"></a>
</p>

**永久免费 · MIT 开源 · 无账号无内购 · 本地运行，订阅不上传**
**Free forever · MIT · no account, no upsell · runs locally, your subscription never leaves your machine**

<img src="assets/demo.svg" width="100%" alt="clash-alive demo: 3/931 alive">

</div>

一份 900 个节点全灭的订阅，不如 3 个能连上的。`clash-alive` 解析你的
Clash YAML / 分享链接 / base64 订阅，逐个真实 TCP 探活（可选 TLS 握手），
只把活节点按延迟排序写回一份干净的 Clash 配置。

A subscription with 900 nodes where 0 work is worth less than 3 nodes that
connect. `clash-alive` probes every node for real and writes back only the
ones that answered, sorted by latency.

## Features / 特性

- **真探活，不是看延迟数字** — 每个节点真实 TCP 连接（`--tls` 再加 TLS
  握手），连不上的一律丢弃，活的按延迟排序。
- **什么格式都吃** — Clash YAML（块式 + 流式，原始字段保留）、分享链接
  （vless / trojan / ss / vmess / hysteria2 / tuic）、base64 订阅、订阅 URL。
- **自动去重** — 同类型/地址/端口的重复节点只测一次；同名节点自动加
  后缀，避免 Clash 因代理名冲突拒载。
- **延迟封顶** — `--max-latency 500 --limit 20` 只留 500ms 内最快的 20 个，
  大池子不再生成塞满慢节点的配置。Cap by latency / keep fastest N.
- **管道输入** — `curl -fsSL "$SUB_URL" | python3 clash_alive.py -` 直接测，
  带 token 的订阅不落临时文件。Pipe a subscription via stdin (`-`).
- **管道输出** — `-o -` 把活节点 YAML 写到 stdout（汇总走 stderr 不污染），
  `--report -` 同理；与 `--json` 三选一。Write YAML/report to stdout with `-`.
- **名称过滤** — `--include` / `--exclude` 按节点名正则筛选（不分大小写），
  订阅里「剩余流量 / 到期时间 / 官网」这类信息条目探活前就丢掉，
  不浪费探测、也不进输出配置。Filter by name regex before probing.
- **失败重测** — `--retries 2` 只对没连上的节点再测两轮，一次丢包或
  服务器瞬间过载不误杀好节点；活节点不重复测。Re-probe only failures
  with `--retries N` so one dropped packet does not kill a good node.
- **零依赖单文件** — Python 3.9+ 标准库，下载一个 `.py` 就能跑，
  Windows / macOS / Linux / 路由器 / 容器都行。
- **本地优先，隐私干净** — 没有账号、没有遥测、没有云端；订阅和节点
  只在你自己机器上处理，带 token 的订阅链接不会被记录或外发。
- **为脚本和定时任务而生** — 退出码 `0` 有活节点 / `1` 全灭 /
  `2` 解析不到节点，`--report` 输出 Markdown 报告，直接进 cron。
- **AI Agent 原生** — 自带 Agent Skill（`SKILL.md`）和零依赖 MCP
  服务器，Claude Code / Codex / Cursor 里的 Agent 能直接调用测活。

## 30 秒上手 / Quick start

一行下载，零安装：

```bash
curl -fsSL https://raw.githubusercontent.com/hezhijie168-dev/clash-alive/main/clash_alive.py -o clash_alive.py
python3 clash_alive.py subscription.yaml -o alive.yaml
```

或者克隆仓库（带 MCP 服务器和测试）：

```bash
git clone https://github.com/hezhijie168-dev/clash-alive.git
cd clash-alive
python3 clash_alive.py subscription.yaml -o alive.yaml --report report.md
```

更多用法：

```bash
# 分享链接列表 / base64 订阅
python3 clash_alive.py links.txt -o alive.yaml --report report.md

# 管道输入：订阅不落文件
curl -fsSL "$SUB_URL" | python3 clash_alive.py - -o alive.yaml

# 管道全程：输入输出都不落临时文件
curl -fsSL "$SUB_URL" | python3 clash_alive.py - -o - > alive.yaml

# 直接测订阅 URL
python3 clash_alive.py "https://example.com/sub?token=<redacted>" -o alive.yaml

# 更严格：必须完成 TLS 握手才算活
python3 clash_alive.py subscription.yaml --tls --timeout 3 --workers 128

# 只留 500ms 内最快的 20 个
python3 clash_alive.py subscription.yaml --max-latency 500 --limit 20

# 只测香港/日本，丢掉信息条目
python3 clash_alive.py subscription.yaml --include 'HK|JP|香港|日本' --exclude '剩余|到期|官网'

# 失败重测两轮，防丢包误杀
python3 clash_alive.py subscription.yaml --retries 2
```

## AI Agents：Skill + MCP

这个仓库同时是一个 Agent Skill 和一个 MCP 服务器，核心规矩只有一条：

> **绝不把没测活的订阅发给用户。先测活，只交活的。**
> **Never hand the user an untested subscription. Probe first, deliver
> only nodes that answered.**

**Skill**：把仓库文件夹放进你的 Agent 技能目录即可（Claude Code、Codex、
Cursor、Muse 等支持 Agent Skills 格式的工具）。

**MCP 服务器**（零依赖，stdio）：

```json
{
  "mcpServers": {
    "clash-alive": {
      "command": "python3",
      "args": ["/path/to/clash-alive/mcp_server.py"]
    }
  }
}
```

| MCP 工具 | 作用 |
|---|---|
| `probe_subscription` | 解析 + 探活，返回活节点 Clash YAML 和延迟排序摘要 |
| `parse_subscription` | 只解析，列出节点名/类型/地址/端口（不回显凭据） |

两个工具都声明了 MCP annotations（只读、非破坏；探活会连接外部节点
服务器），客户端可据此自动放行。Both tools declare MCP annotations
(read-only, non-destructive; probing reaches external node servers).

## 支持的输入 / Supported input

| Format | Notes |
|---|---|
| Clash YAML | `proxies:` block style and flow style; original fields preserved |
| Share links | `vless://` `trojan://` `ss://` `vmess://` `hysteria2://` `tuic://` |
| Base64 subscription | auto-detected and decoded |
| Subscription URL | fetched with a plain GET, locally only |

## 说清边界 / Honest limits

- TCP/TLS 探活只证明服务器有响应，不证明账号密码有效、流量能通；
  最终以客户端导入后的内测速为准。
- A TCP/TLS probe proves the server answers; it does not prove the
  credentials are valid or that traffic passes end-to-end.
- 只测你自己有权使用的节点。Only test nodes you own or are allowed to use.

## Tests / 测试

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — free forever. 永久免费，拿去用，觉得好用点个 Star 就是最好的支持。

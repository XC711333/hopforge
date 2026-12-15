# HopForge

**Persistent two-hop chains for Mihomo (Clash.Meta) configs.**

You have fast transit nodes that change all the time, and one exit node whose
IP must never change. Wiring them together by hand means editing YAML, and
the next subscription update wipes it out. HopForge does that wiring for you,
locally and offline:

```
device ──► HopForge-Transit (url-test group, auto-failover) ──► your exit node ──► target
```

The exit node gets `dialer-proxy: HopForge-Transit`, so the transit hop can
be swapped or auto-tested at any time while the exit IP stays put.

**Try it in your browser (no install): https://xc711333.github.io/hopforge/** — paste your exit node, get a Merge snippet that survives subscription updates. Runs 100% locally, nothing is uploaded.

## Quick start

```bash
pip install hopforge

# Full merged config
hopforge build base.yaml --exit exit.yaml \
  --transit-filter '^(HK|JP)-' \
  --route-domain claude.ai \
  -o chained.yaml

# Or a merge snippet that survives subscription updates
# (Clash Verge Rev / Mihomo Party "merge" override)
hopforge build base.yaml --exit exit.yaml --format verge-merge -o merge.yaml

# Check any config for broken chain references before the core rejects it
hopforge validate chained.yaml
```

`base.yaml` is a Mihomo config you already have (e.g. an exported
subscription). `exit.yaml` is your own exit node. See `examples/`.

## What it checks for you

- `dialer-proxy` pointing at a node/group that no longer exists (renamed by a
  subscription update — the classic silent break)
- `dialer-proxy` cycles
- duplicate proxy / group names, empty groups, dangling group members
- UDP-based exit nodes (Hysteria2 / TUIC / WireGuard) behind a transit hop
  that may not forward UDP
- rules placed after `MATCH`, which can never match

Re-running `build` on its own output is idempotent: HopForge-managed entries
are replaced, never duplicated.

## Scope

HopForge is a config tool. It provides no nodes, no subscriptions, and no
servers; it never fetches your subscription URL and never uploads anything.
Your exit credentials stay in your own files.

## 中文说明

HopForge 把「前置（快、可换）→ 落地（IP 不变）」的链式代理写进 Mihomo
配置：落地节点自动挂 `dialer-proxy` 指向前置测速组，前置随便切换、落地
IP 纹丝不动。`--format verge-merge` 输出覆写片段，订阅更新不会冲掉链式
配置。`validate` 提前查出引用失效、循环、UDP 落地等常见坑。全程本地
运行，不拉订阅、不上传任何内容，也不提供节点。

## License

MIT

"""Core transform + validation logic.

HopForge does one narrow job: take a Mihomo (Clash.Meta) config you already
have, plus your own exit node(s), and wire a persistent two-hop chain

    device -> transit group (fast, replaceable) -> exit node (stable identity)

The exit node gets ``dialer-proxy: HopForge-Transit`` so the transit hop can
be auto-tested / swapped without ever changing the exit IP. Two output modes:

* ``full``        -- a complete merged config.
* ``verge-merge`` -- a Clash Verge Rev / Mihomo Party style merge snippet
  (prepend-proxies / prepend-proxy-groups / prepend-rules) that survives
  subscription updates, because the subscription file itself is never edited.

Everything is local and offline: no subscription URL is fetched, no node is
provided, nothing is uploaded.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field

TRANSIT_GROUP = "HopForge-Transit"
EXIT_GROUP = "HopForge-Exit"
MANAGED_GROUPS = {TRANSIT_GROUP, EXIT_GROUP}

# UDP-based protocols make unreliable exit hops: many transit nodes cannot
# forward UDP, so the chain silently dies. Warn, don't block.
UDP_EXIT_TYPES = {"hysteria", "hysteria2", "tuic", "wireguard"}


@dataclass
class Issue:
    level: str  # "error" | "warning"
    message: str

    def __str__(self) -> str:
        return f"[{self.level}] {self.message}"


@dataclass
class ChainSpec:
    exit_proxies: list[dict]
    transit_filter: str | None = None
    transit_names: list[str] = field(default_factory=list)
    transit_group_type: str = "url-test"
    health_url: str = "http://www.gstatic.com/generate_204"
    health_interval: int = 300
    route_domains: list[str] = field(default_factory=list)


def _proxies(config: dict) -> list[dict]:
    return config.get("proxies") or []


def _groups(config: dict) -> list[dict]:
    return config.get("proxy-groups") or []


def select_transit(config: dict, spec: ChainSpec) -> list[str]:
    """Names of existing proxies that should form the transit hop."""
    names = [p["name"] for p in _proxies(config) if isinstance(p, dict) and p.get("name")]
    exit_names = {p.get("name") for p in spec.exit_proxies}
    names = [n for n in names if n not in exit_names]
    if spec.transit_names:
        missing = [n for n in spec.transit_names if n not in names]
        if missing:
            raise ValueError(f"transit node(s) not found in config: {', '.join(missing)}")
        return list(spec.transit_names)
    if spec.transit_filter:
        pattern = re.compile(spec.transit_filter)
        picked = [n for n in names if pattern.search(n)]
        if not picked:
            raise ValueError(f"transit filter {spec.transit_filter!r} matched no proxies")
        return picked
    if not names:
        raise ValueError("config has no proxies to use as the transit hop")
    return names


def build_chain(config: dict, spec: ChainSpec) -> tuple[list[dict], list[dict], list[str]]:
    """Return (exit proxies with dialer-proxy, managed groups, prepend rules)."""
    if not spec.exit_proxies:
        raise ValueError("at least one exit proxy is required")
    transit = select_transit(config, spec)

    exits: list[dict] = []
    for raw in spec.exit_proxies:
        if not isinstance(raw, dict) or not raw.get("name") or not raw.get("type"):
            raise ValueError(f"exit proxy needs at least name and type: {raw!r}")
        node = copy.deepcopy(raw)
        node["dialer-proxy"] = TRANSIT_GROUP
        exits.append(node)

    groups = [
        {
            "name": TRANSIT_GROUP,
            "type": spec.transit_group_type,
            "proxies": transit,
            "url": spec.health_url,
            "interval": spec.health_interval,
        },
        {
            "name": EXIT_GROUP,
            "type": "select",
            "proxies": [n["name"] for n in exits],
        },
    ]
    rules = [f"DOMAIN-SUFFIX,{d.strip().lstrip('.')},{EXIT_GROUP}" for d in spec.route_domains if d.strip()]
    return exits, groups, rules


def apply_full(config: dict, spec: ChainSpec) -> dict:
    """Merge the chain into a copy of ``config``. Idempotent: re-running
    replaces HopForge-managed entries instead of duplicating them."""
    exits, groups, rules = build_chain(config, spec)
    exit_names = {n["name"] for n in exits}
    out = copy.deepcopy(config)

    kept = [p for p in _proxies(out) if p.get("name") not in exit_names]
    out["proxies"] = exits + kept

    kept_groups = [g for g in _groups(out) if g.get("name") not in MANAGED_GROUPS]
    out["proxy-groups"] = groups + kept_groups

    if rules:
        existing = [r for r in (out.get("rules") or []) if r not in rules]
        out["rules"] = rules + existing
    return out


def apply_verge_merge(config: dict, spec: ChainSpec) -> dict:
    """Emit a merge/override snippet instead of a full config, so the chain
    is re-applied on every subscription update and never overwritten by it."""
    exits, groups, rules = build_chain(config, spec)
    snippet: dict = {
        "prepend-proxies": exits,
        "prepend-proxy-groups": groups,
    }
    if rules:
        snippet["prepend-rules"] = rules
    return snippet


def validate(config: dict) -> list[Issue]:
    """Static checks Mihomo users usually only discover at load time."""
    issues: list[Issue] = []
    proxies = _proxies(config)
    groups = _groups(config)

    proxy_names = [p.get("name") for p in proxies if isinstance(p, dict)]
    group_names = [g.get("name") for g in groups if isinstance(g, dict)]
    for label, names in (("proxy", proxy_names), ("proxy-group", group_names)):
        seen: set[str] = set()
        for name in names:
            if name in seen:
                issues.append(Issue("error", f"duplicate {label} name: {name!r}"))
            seen.add(name)

    known = set(proxy_names) | set(group_names) | {"DIRECT", "REJECT", "PASS"}

    # dialer-proxy references must exist and must not form a cycle.
    edges: dict[str, str] = {}
    for p in proxies:
        target = p.get("dialer-proxy") if isinstance(p, dict) else None
        if not target:
            continue
        edges[p["name"]] = target
        if target not in known:
            issues.append(
                Issue("error", f"{p['name']!r} dialer-proxy points at missing {target!r}")
            )
        if (p.get("type") or "").lower() in UDP_EXIT_TYPES:
            issues.append(
                Issue(
                    "warning",
                    f"{p['name']!r} is {p['type']}: UDP-based exits often fail "
                    "behind a transit hop that cannot forward UDP",
                )
            )
    for start in edges:
        path, node = [], start
        while node in edges:
            if node in path:
                issues.append(
                    Issue("error", "dialer-proxy cycle: " + " -> ".join(path + [node]))
                )
                break
            path.append(node)
            node = edges[node]

    for g in groups:
        members = g.get("proxies") or []
        if not members and not g.get("use"):
            issues.append(Issue("error", f"proxy-group {g.get('name')!r} is empty"))
        for member in members:
            if member not in known:
                issues.append(
                    Issue(
                        "error",
                        f"proxy-group {g.get('name')!r} references missing {member!r}",
                    )
                )

    rules = config.get("rules") or []
    for i, rule in enumerate(rules):
        if isinstance(rule, str) and rule.strip().upper().startswith("MATCH,") and i != len(rules) - 1:
            issues.append(
                Issue(
                    "warning",
                    f"rule #{i + 1} is MATCH but {len(rules) - i - 1} rule(s) follow it; "
                    "they can never match",
                )
            )
            break
    return issues
